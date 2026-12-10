import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { IntelliCommClient, type WsLike } from "../api/client";
import * as fx from "./fixtures";

class FakeWs implements WsLike {
  static all: FakeWs[] = [];
  readyState = 0;
  sent: string[] = [];
  onopen: WsLike["onopen"] = null;
  onclose: WsLike["onclose"] = null;
  onerror: WsLike["onerror"] = null;
  onmessage: WsLike["onmessage"] = null;
  constructor(public url: string) {
    FakeWs.all.push(this);
  }
  send(d: string) {
    this.sent.push(d);
  }
  close() {
    this.readyState = 3;
  }
  open() {
    this.readyState = 1;
    this.onopen?.({});
  }
  drop() {
    this.readyState = 3;
    this.onclose?.({});
  }
  receive(obj: unknown) {
    this.onmessage?.({ data: JSON.stringify(obj) });
  }
}

function setup() {
  const events: unknown[] = [];
  const conn: string[] = [];
  const client = new IntelliCommClient({
    url: "ws://127.0.0.1:8765",
    factory: (u) => new FakeWs(u),
    onEvent: (e) => events.push(e),
    onConnection: (s) => conn.push(s),
    ackTimeoutMs: 1000,
    maxBackoffMs: 4000,
  });
  return { client, events, conn };
}

describe("IntelliCommClient", () => {
  beforeEach(() => {
    FakeWs.all = [];
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("sends commands in the v2 envelope with a request_id and resolves on the matching ack", async () => {
    const { client, events } = setup();
    client.connect();
    const ws = FakeWs.all[0];
    expect(ws.url).toBe("ws://127.0.0.1:8765");
    ws.open();
    const p = client.send("vocab_add", { item: { text: "chess", type: "noun", category: "wg.interests" } });
    const msg = JSON.parse(ws.sent[0]);
    expect(msg).toMatchObject({ v: 2, type: "command", command: "vocab_add", item: { text: "chess" } });
    expect(typeof msg.request_id).toBe("string");
    ws.receive({ v: 2, type: "ack", ts: fx.TS, request_id: "other", ok: false, error: "x", result: null });
    ws.receive({ v: 2, type: "ack", ts: fx.TS, request_id: msg.request_id, ok: true, error: null, result: { id: "u.chess" } });
    await expect(p).resolves.toEqual({ ok: true, error: null, result: { id: "u.chess" } });
    expect(events).toHaveLength(2);
  });

  it("times out unanswered commands", async () => {
    const { client } = setup();
    client.connect();
    FakeWs.all[0].open();
    const p = client.send("get_state", {});
    vi.advanceTimersByTime(1001);
    await expect(p).resolves.toMatchObject({ ok: false, error: "ack_timeout" });
  });

  it("does not queue commands while offline", async () => {
    const { client } = setup();
    client.connect();
    await expect(client.send("sim_switch", { action: "down" })).resolves.toMatchObject({ ok: false, error: "not_connected" });
    expect(FakeWs.all[0].sent).toEqual([]);
  });

  it("drops malformed messages and forwards valid events", () => {
    const { client, events } = setup();
    client.connect();
    const ws = FakeWs.all[0];
    ws.open();
    ws.onmessage?.({ data: "garbage" });
    ws.receive({ ...fx.status(), v: 1 });
    ws.receive(fx.status());
    expect(events).toHaveLength(1);
  });

  it("reconnects with backoff after the socket closes and fails pending commands", async () => {
    const { client, conn } = setup();
    client.connect();
    FakeWs.all[0].open();
    const p = client.send("get_state", {});
    FakeWs.all[0].drop();
    await expect(p).resolves.toMatchObject({ ok: false });
    expect(conn).toEqual(["connecting", "open", "closed"]);
    vi.advanceTimersByTime(999);
    expect(FakeWs.all).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeWs.all).toHaveLength(2);
    FakeWs.all[1].drop();
    vi.advanceTimersByTime(2000);
    expect(FakeWs.all).toHaveLength(3);
    client.close();
    vi.advanceTimersByTime(60000);
    expect(FakeWs.all).toHaveLength(3);
  });
});

describe("IntelliCommClient default factory (regression)", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    FakeWs.all = [];
  });

  // AppProvider passes `factory: undefined` explicitly. The client must still
  // fall back to the global WebSocket instead of failing silently forever.
  it("uses the global WebSocket when factory is passed as undefined", () => {
    FakeWs.all = [];
    vi.stubGlobal("WebSocket", FakeWs);
    const conn: string[] = [];
    const client = new IntelliCommClient({
      url: "ws://127.0.0.1:8765",
      factory: undefined,
      ackTimeoutMs: undefined,
      maxBackoffMs: undefined,
      onEvent: () => {},
      onConnection: (s) => conn.push(s),
    });
    client.connect();
    expect(FakeWs.all).toHaveLength(1);
    expect(FakeWs.all[0].url).toBe("ws://127.0.0.1:8765");
    FakeWs.all[0].open();
    expect(conn).toEqual(["connecting", "open"]);
    client.close();
  });
});
