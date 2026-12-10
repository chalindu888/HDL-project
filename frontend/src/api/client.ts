import { parseServerMessage } from "./parse";
import type { AckResult, CommandArgs, CommandName, ServerEvent } from "./types";
import { ENVELOPE_VERSION } from "./types";

export type ConnectionState = "connecting" | "open" | "closed";

export interface WsLike {
  readyState: number;
  onopen: ((ev: unknown) => void) | null;
  onclose: ((ev: unknown) => void) | null;
  onerror: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: unknown }) => void) | null;
  send(data: string): void;
  close(): void;
}

export type WsFactory = (url: string) => WsLike;

export interface ClientOptions {
  url: string;
  onEvent: (event: ServerEvent) => void;
  onConnection: (state: ConnectionState) => void;
  onProtocolError?: (message: string) => void;
  /** Injected for tests. Defaults to the browser WebSocket. */
  factory?: WsFactory;
  /** Milliseconds before an unanswered command resolves as failed. */
  ackTimeoutMs?: number;
  maxBackoffMs?: number;
}

const OPEN = 1;

function makeRequestId(): string {
  const c = globalThis.crypto as Crypto | undefined;
  if (c && typeof c.randomUUID === "function") return c.randomUUID();
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

interface Pending {
  resolve: (r: AckResult) => void;
  timer: ReturnType<typeof setTimeout>;
}

/**
 * WebSocket client for the IntelliComm backend.
 * - Auto-reconnects with exponential backoff (1 s → maxBackoffMs).
 * - Every command carries a `request_id`; the returned promise resolves with the matching `ack`
 *   (or with ok:false on timeout / disconnect). Commands are never queued while offline: the
 *   communication state must always come from the backend, so a stale queued switch press
 *   would be dangerous.
 *
 * Note: the reconnect timer is a transport concern only. Nothing here ever touches the scan cursor.
 */
export class IntelliCommClient {
  private ws: WsLike | null = null;
  private pending = new Map<string, Pending>();
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private attempt = 0;
  private stopped = false;
  private readonly opts: Required<Omit<ClientOptions, "onProtocolError">> & Pick<ClientOptions, "onProtocolError">;

  constructor(opts: ClientOptions) {
    // Callers may pass optional fields explicitly as `undefined` (AppProvider
    // does), so defaults are applied with `??` rather than by object spread,
    // which would overwrite a default with `undefined`.
    this.opts = {
      ...opts,
      ackTimeoutMs: opts.ackTimeoutMs ?? 8000,
      maxBackoffMs: opts.maxBackoffMs ?? 10000,
      factory: opts.factory ?? ((url) => new WebSocket(url) as unknown as WsLike),
    };
  }

  connect(): void {
    this.stopped = false;
    this.open();
  }

  close(): void {
    this.stopped = true;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    const ws = this.ws;
    this.ws = null;
    if (ws) {
      ws.onclose = null;
      ws.close();
    }
    this.failAllPending("connection closed");
    this.opts.onConnection("closed");
  }

  get isOpen(): boolean {
    return !!this.ws && this.ws.readyState === OPEN;
  }

  send<N extends CommandName>(command: N, args: CommandArgs[N]): Promise<AckResult> {
    if (!this.ws || this.ws.readyState !== OPEN) {
      return Promise.resolve({ ok: false, error: "not_connected", result: null });
    }
    const request_id = makeRequestId();
    const msg = { v: ENVELOPE_VERSION, type: "command", command, request_id, ...args };
    return new Promise<AckResult>((resolve) => {
      const timer = setTimeout(() => {
        this.pending.delete(request_id);
        resolve({ ok: false, error: "ack_timeout", result: null });
      }, this.opts.ackTimeoutMs);
      this.pending.set(request_id, { resolve, timer });
      try {
        this.ws!.send(JSON.stringify(msg));
      } catch (e) {
        clearTimeout(timer);
        this.pending.delete(request_id);
        resolve({ ok: false, error: `send_failed: ${String(e)}`, result: null });
      }
    });
  }

  private open(): void {
    this.opts.onConnection("connecting");
    let ws: WsLike;
    try {
      ws = this.opts.factory(this.opts.url);
    } catch (e) {
      console.error("[IntelliComm] could not create WebSocket:", e);
      this.scheduleReconnect();
      return;
    }
    this.ws = ws;
    ws.onopen = () => {
      this.attempt = 0;
      this.opts.onConnection("open");
    };
    ws.onmessage = (ev) => this.handleMessage(ev.data);
    ws.onerror = () => {
      /* onclose follows and handles reconnect */
    };
    ws.onclose = () => {
      if (this.ws === ws) this.ws = null;
      this.failAllPending("connection lost");
      this.opts.onConnection("closed");
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (this.stopped || this.reconnectTimer) return;
    const delay = Math.min(this.opts.maxBackoffMs, 1000 * 2 ** this.attempt);
    this.attempt += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.stopped) this.open();
    }, delay);
  }

  private failAllPending(reason: string): void {
    for (const [id, p] of this.pending) {
      clearTimeout(p.timer);
      p.resolve({ ok: false, error: reason, result: null });
      this.pending.delete(id);
    }
  }

  /** Exposed for tests. */
  handleMessage(data: unknown): void {
    const parsed = parseServerMessage(typeof data === "string" ? data : String(data));
    if (!parsed.ok) {
      this.opts.onProtocolError?.(parsed.error);
      return;
    }
    const ev = parsed.event;
    if (ev.type === "ack") {
      const p = this.pending.get(ev.request_id);
      if (p) {
        clearTimeout(p.timer);
        this.pending.delete(ev.request_id);
        p.resolve({ ok: ev.ok, error: ev.error, result: ev.result ?? null });
      }
    }
    this.opts.onEvent(ev);
  }
}
