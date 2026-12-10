import { act, render } from "@testing-library/react";
import { useReducer, type ReactNode } from "react";
import { vi } from "vitest";
import { App } from "../App";
import { AppContext } from "../api/AppContext";
import { initialState, reducer, type Action, type AppState } from "../api/store";
import type { AckResult, ServerEvent } from "../api/types";

export type SendMock = ReturnType<typeof makeSend>;

export function makeSend() {
  return vi.fn((..._args: unknown[]): Promise<AckResult> => Promise.resolve({ ok: true, error: null, result: { id: "u.test" } }));
}

export function stateFrom(events: ServerEvent[], connection: AppState["connection"] = "open"): AppState {
  let s = reducer(initialState, { type: "connection", state: connection });
  for (const e of events) s = reducer(s, { type: "event", event: e });
  return s;
}

/**
 * Renders children inside a real reducer-backed AppContext (no WebSocket).
 * `push(event)` feeds backend events; `send` is a vi.fn spy for commands.
 */
export function renderWithStore(ui: ReactNode, events: ServerEvent[] = [], connection: AppState["connection"] = "open") {
  const send = makeSend();
  let dispatchRef: (a: Action) => void = () => {};
  function Harness() {
    const [state, dispatch] = useReducer(reducer, stateFrom(events, connection));
    dispatchRef = dispatch;
    return <AppContext.Provider value={{ state, send: send as never, dispatch }}>{ui}</AppContext.Provider>;
  }
  const utils = render(<Harness />);
  const push = (...evs: ServerEvent[]) =>
    act(() => {
      for (const e of evs) dispatchRef({ type: "event", event: e });
    });
  return { ...utils, send, push };
}

export function renderApp(events: ServerEvent[] = [], connection: AppState["connection"] = "open") {
  return renderWithStore(<App />, events, connection);
}

/** Calls of `send` as [command, args] pairs. */
export function commands(send: SendMock): [string, unknown][] {
  return send.mock.calls.map((c) => [c[0] as string, c[1]]);
}
