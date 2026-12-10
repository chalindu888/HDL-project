import type { ConnectionState } from "./client";
import type {
  CursorEvent,
  EmergencySource,
  ErrorEvent,
  HistoryEntry,
  PageEvent,
  ProfilesEvent,
  SentenceEvent,
  ServerEvent,
  SettingsEvent,
  SpokenEvent,
  StatusEvent,
  SuggestionsEvent,
  SwitchEvent,
  VocabularyEvent,
} from "./types";

export interface Notice {
  id: number;
  kind: "error" | "info";
  text: string;
}

export interface AppState {
  connection: ConnectionState;
  status: StatusEvent | null;
  vocabulary: VocabularyEvent | null;
  settings: SettingsEvent | null;
  profiles: ProfilesEvent | null;
  page: PageEvent | null;
  cursor: CursorEvent | null;
  sentence: SentenceEvent | null;
  suggestions: SuggestionsEvent | null;
  history: HistoryEntry[];
  lastSpoken: SpokenEvent | null;
  lastSwitch: SwitchEvent | null;
  /** Increments on every switch event so the UI can restart CSS animations. */
  switchSeq: number;
  emergency: { active: boolean; source: EmergencySource | null };
  lastError: ErrorEvent | null;
  notices: Notice[];
  noticeSeq: number;
}

export const initialState: AppState = {
  connection: "connecting",
  status: null,
  vocabulary: null,
  settings: null,
  profiles: null,
  page: null,
  cursor: null,
  sentence: null,
  suggestions: null,
  history: [],
  lastSpoken: null,
  lastSwitch: null,
  switchSeq: 0,
  emergency: { active: false, source: null },
  lastError: null,
  notices: [],
  noticeSeq: 0,
};

export type Action =
  | { type: "event"; event: ServerEvent }
  | { type: "connection"; state: ConnectionState }
  | { type: "notice"; kind: Notice["kind"]; text: string }
  | { type: "dismiss_notice"; id: number };

const MAX_NOTICES = 4;

function pushNotice(state: AppState, kind: Notice["kind"], text: string): AppState {
  const id = state.noticeSeq + 1;
  return { ...state, noticeSeq: id, notices: [...state.notices, { id, kind, text }].slice(-MAX_NOTICES) };
}

export function reducer(state: AppState, action: Action): AppState {
  switch (action.type) {
    case "connection": {
      const next = { ...state, connection: action.state };
      // While disconnected the cursor can no longer be trusted: drop the highlight.
      if (action.state !== "open") next.cursor = null;
      return next;
    }
    case "notice":
      return pushNotice(state, action.kind, action.text);
    case "dismiss_notice":
      return { ...state, notices: state.notices.filter((n) => n.id !== action.id) };
    case "event":
      return applyEvent(state, action.event);
  }
}

export function applyEvent(state: AppState, ev: ServerEvent): AppState {
  switch (ev.type) {
    case "status":
      return { ...state, status: ev, emergency: ev.emergency_active === state.emergency.active ? state.emergency : { active: ev.emergency_active, source: state.emergency.source } };
    case "page":
      // A new page invalidates the previous cursor unless it already refers to this token.
      return { ...state, page: ev, cursor: state.cursor && state.cursor.token === ev.token ? state.cursor : null };
    case "cursor":
      return { ...state, cursor: ev };
    case "switch":
      return { ...state, lastSwitch: ev, switchSeq: state.switchSeq + 1 };
    case "sentence":
      return { ...state, sentence: ev };
    case "suggestions":
      return { ...state, suggestions: ev };
    case "spoken":
      return { ...state, lastSpoken: ev };
    case "emergency":
      return {
        ...state,
        emergency: { active: ev.active, source: ev.source },
        status: state.status ? { ...state.status, emergency_active: ev.active } : state.status,
      };
    case "history":
      return { ...state, history: ev.entries };
    case "vocabulary":
      return { ...state, vocabulary: ev };
    case "settings":
      return { ...state, settings: ev };
    case "profiles":
      return { ...state, profiles: ev };
    case "ack":
      return state; // acks are routed to the waiting promise by the client
    case "error":
      return pushNotice({ ...state, lastError: ev }, "error", `${ev.code}: ${ev.message}`);
  }
}

/** Index of the highlighted group and item for the current page, from the latest cursor only. */
export interface Highlight {
  groupIndex: number | null;
  itemIndex: number | null;
}

export function getHighlight(page: PageEvent | null, cursor: CursorEvent | null): Highlight {
  if (!page || !cursor || cursor.token !== page.token) return { groupIndex: null, itemIndex: null };
  if (cursor.level === "group") {
    return cursor.index >= 0 && cursor.index < page.groups.length
      ? { groupIndex: cursor.index, itemIndex: null }
      : { groupIndex: null, itemIndex: null };
  }
  if (cursor.index < 0 || cursor.index >= page.items.length) return { groupIndex: null, itemIndex: null };
  return { groupIndex: null, itemIndex: cursor.index };
}

/** Group that contains the item (used to scroll and to mark the active row at item level). */
export function groupOfItem(page: PageEvent, itemIndex: number): number {
  return page.groups.findIndex((g) => itemIndex >= g.start && itemIndex < g.start + g.length);
}
