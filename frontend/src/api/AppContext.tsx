import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, type ReactNode } from "react";
import { IntelliCommClient, type WsFactory } from "./client";
import { initialState, reducer, type Action, type AppState } from "./store";
import type { AckResult, CommandArgs, CommandName, SendCommand } from "./types";
import { DEFAULT_WS_URL } from "./types";

export interface AppContextValue {
  state: AppState;
  send: SendCommand;
  dispatch: (a: Action) => void;
}

export const AppContext = createContext<AppContextValue | null>(null);

export function useApp(): AppContextValue {
  const v = useContext(AppContext);
  if (!v) throw new Error("useApp must be used inside <AppProvider>");
  return v;
}

function resolveUrl(): string {
  try {
    const q = new URLSearchParams(window.location.search).get("ws");
    if (q && /^wss?:\/\//.test(q)) return q;
  } catch {
    /* ignore */
  }
  return DEFAULT_WS_URL;
}

interface ProviderProps {
  children: ReactNode;
  url?: string;
  factory?: WsFactory;
}

/** Owns the single WebSocket connection and the reducer-backed app state. */
export function AppProvider({ children, url, factory }: ProviderProps) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const clientRef = useRef<IntelliCommClient | null>(null);

  useEffect(() => {
    const client = new IntelliCommClient({
      url: url ?? resolveUrl(),
      factory,
      onEvent: (event) => dispatch({ type: "event", event }),
      onConnection: (s) => dispatch({ type: "connection", state: s }),
      onProtocolError: (msg) => {
        // Bad frames are logged, not shown to the AAC user.
        console.warn("[IntelliComm] dropped message:", msg);
      },
    });
    clientRef.current = client;
    client.connect();
    return () => client.close();
  }, [url, factory]);

  const send = useCallback(<N extends CommandName>(command: N, args: CommandArgs[N]): Promise<AckResult> => {
    const c = clientRef.current;
    if (!c) return Promise.resolve({ ok: false, error: "not_connected", result: null });
    return c.send(command, args).then((r) => {
      if (!r.ok && command !== "sim_switch") {
        dispatch({ type: "notice", kind: "error", text: `${command} failed: ${r.error ?? "unknown error"}` });
      }
      return r;
    });
  }, []) as SendCommand;

  const value = useMemo(() => ({ state, send, dispatch }), [state, send]);
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}
