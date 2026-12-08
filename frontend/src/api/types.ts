/**
 * Typed mirror of docs/contracts-events.md (Event Contract v2) and
 * docs/vocabulary-model.md. Keep in sync with those documents; they are normative.
 */

/** WebSocket envelope version (`"v"` field), contract §1. */
export const ENVELOPE_VERSION = 2 as const;
/** FPGA UART protocol version expected in `status.protocol_version` (contract §7: must be 3). */
export const FPGA_PROTOCOL_VERSION = 3 as const;
export const DEFAULT_WS_URL = "ws://127.0.0.1:8765";

/* ---------------------------------------------------------------- vocabulary */

export type WordType =
  | "pronoun"
  | "verb"
  | "noun"
  | "adjective"
  | "adverb"
  | "connector"
  | "negation"
  | "question"
  | "time"
  | "interjection"
  | "name";

export const WORD_TYPES: readonly WordType[] = [
  "pronoun",
  "verb",
  "noun",
  "adjective",
  "adverb",
  "connector",
  "negation",
  "question",
  "time",
  "interjection",
  "name",
];

export interface Word {
  id: string;
  text: string;
  speech: string;
  category: string;
  type: WordType;
  icon: string;
  priority: number;
  grammar?: { aux?: boolean; person?: 1 | 2 | 3 };
  user_defined: boolean;
  hidden: boolean;
}

export interface Phrase {
  id: string;
  text: string;
  speech: string;
  category: string;
  icon: string;
  priority: number;
  tokens: string[] | null;
  legacy_id?: number | null;
  urgent?: boolean;
  user_defined: boolean;
  hidden: boolean;
  created?: string;
}

export type CategoryKind = "phrases" | "words";

export interface Category {
  id: string;
  label: string;
  icon: string;
  color: string;
  order: number;
  kind: CategoryKind;
  default_type?: WordType;
  user_defined: boolean;
  hidden: boolean;
}

/* ------------------------------------------------------------------ settings */

export interface ScanningSettings {
  scan_period_ms: number;
  first_item_dwell_ms: number;
  max_loops: number;
  accept_ms: number;
  long_press_ms: number;
  very_long_press_ms: number;
  /** v3: false → the FPGA never auto-advances; the highlight moves only on button presses. */
  auto_advance: boolean;
}

export type Theme = "dark-high-contrast" | "light-high-contrast";

export interface Settings {
  scanning: ScanningSettings;
  selection: { confirm_before_speak: boolean; return_to_builder_after_word: boolean; show_suggestions: boolean };
  voice: { enabled: boolean; rate: number; volume: number; voice_id: string | null };
  visual: { theme: Theme; font_scale: number; show_icons: boolean };
  emergency: { hold_speaks: boolean };
}

export interface Consent {
  store_history: boolean;
  learn_from_history: boolean;
}

/* ---------------------------------------------------------------------- page */

export type ItemKind =
  | "word"
  | "phrase"
  | "category"
  | "word_group"
  | "action"
  | "prediction"
  | "phrase_prediction";

export const ITEM_KINDS: readonly ItemKind[] = [
  "word",
  "phrase",
  "category",
  "word_group",
  "action",
  "prediction",
  "phrase_prediction",
];

export interface PageItem {
  index: number;
  kind: ItemKind;
  ref_id: string;
  label: string;
  icon: string;
  color: string;
  score?: number;
}

export interface PageGroup {
  label: string;
  start: number;
  length: number;
}

export type CursorLevel = "group" | "item";
export type SwitchEventName = "down" | "short" | "long" | "very_long" | "rejected" | "long_reached";
export type SpokenSource = "sentence" | "phrase" | "saved" | "history" | "emergency" | "legacy" | "test";
export type EmergencySource = "switch" | "button" | "ui" | "cleared";

/* -------------------------------------------------------- backend → frontend */

interface Envelope<T extends string> {
  v: 2;
  type: T;
  ts: string;
}

export interface StatusEvent extends Envelope<"status"> {
  mode: "hardware" | "simulation";
  fpga_connected: boolean;
  port: string | null;
  fpga_host_mode: boolean;
  protocol_version: number | null;
  speech_available: boolean;
  speech_enabled: boolean;
  profile_id: string;
  emergency_active: boolean;
  paused: boolean;
}

export interface PageEvent extends Envelope<"page"> {
  token: number;
  page_id: string;
  kind: string;
  title: string;
  breadcrumb: string[];
  groups: PageGroup[];
  items: PageItem[];
}

export interface CursorEvent extends Envelope<"cursor"> {
  token: number;
  level: CursorLevel;
  index: number;
}

export interface SwitchEvent extends Envelope<"switch"> {
  event: SwitchEventName;
  held_ms: number;
}

export interface SentenceToken {
  id: string;
  text: string;
}

export interface SentenceEvent extends Envelope<"sentence"> {
  tokens: SentenceToken[];
  raw_text: string;
  display_text: string;
  can_undo: boolean;
}

export interface WordSuggestion {
  id: string;
  text: string;
  score: number;
  source: string;
}

export interface PhraseSuggestion {
  id: string;
  text: string;
  score: number;
}

export interface SuggestionsEvent extends Envelope<"suggestions"> {
  words: WordSuggestion[];
  phrases: PhraseSuggestion[];
  model: { name: string; synthetic: boolean };
}

export interface SpokenEvent extends Envelope<"spoken"> {
  text: string;
  source: SpokenSource;
  ref_id: string | null;
  history_id: string | null;
}

export interface EmergencyEvent extends Envelope<"emergency"> {
  active: boolean;
  source: EmergencySource;
}

export interface HistoryEntry {
  id: string;
  text: string;
  source: string;
  ts: string;
}

export interface HistoryEvent extends Envelope<"history"> {
  entries: HistoryEntry[];
}

export interface VocabularyEvent extends Envelope<"vocabulary"> {
  categories: Category[];
  word_groups: Category[];
  words: Word[];
  phrases: Phrase[];
  saved: Phrase[];
}

export interface SettingsEvent extends Envelope<"settings"> {
  settings: Settings;
  consent: Consent;
  category_order: string[];
  word_group_order: string[];
}

export interface ProfilesEvent extends Envelope<"profiles"> {
  profiles: { id: string; display_name: string }[];
  active: string;
}

export interface AckEvent extends Envelope<"ack"> {
  request_id: string;
  ok: boolean;
  error: string | null;
  result: unknown;
}

export interface ErrorEvent extends Envelope<"error"> {
  code: string;
  message: string;
}

export type ServerEvent =
  | StatusEvent
  | PageEvent
  | CursorEvent
  | SwitchEvent
  | SentenceEvent
  | SuggestionsEvent
  | SpokenEvent
  | EmergencyEvent
  | HistoryEvent
  | VocabularyEvent
  | SettingsEvent
  | ProfilesEvent
  | AckEvent
  | ErrorEvent;

export type ServerEventType = ServerEvent["type"];

/* -------------------------------------------------------- frontend → backend */

/** Deep-partial helper for `settings_update.patch`. */
export type DeepPartial<T> = { [K in keyof T]?: T[K] extends object ? DeepPartial<T[K]> : T[K] };

/** Simulated Nexys A7 board buttons (v3): BTNU, BTND, BTNC, BTNL, BTNR. */
export type SimButton = "up" | "down" | "select" | "back" | "emergency";

export interface CommandArgs {
  sim_switch: { action: "down" | "up" };
  sim_button: { button: SimButton };
  sim_select: { index: number };
  get_state: Record<string, never>;
  settings_update: { patch: DeepPartial<Settings> };
  consent_update: { store_history?: boolean; learn_from_history?: boolean };
  vocab_add: { item: { text: string; speech?: string; type: WordType; category: string; icon?: string } };
  vocab_update: {
    id: string;
    changes: { text?: string; speech?: string; icon?: string; category?: string; type?: WordType; priority?: number };
  };
  vocab_set_hidden: { id: string; hidden: boolean };
  vocab_delete: { id: string };
  category_add: { label: string; kind: CategoryKind; icon?: string; color?: string };
  category_reorder: { kind: CategoryKind; order: string[] };
  category_set_hidden: { id: string; hidden: boolean };
  phrase_add: { text: string; category?: string };
  phrase_save_current: Record<string, never>;
  phrase_delete: { id: string };
  history_clear: Record<string, never>;
  speak_test: { text?: string };
  emergency_clear: Record<string, never>;
  profile_select: { id: string };
  profile_create: { display_name: string; copy_from?: string };
}

export type CommandName = keyof CommandArgs;

export type CommandMessage<N extends CommandName = CommandName> = {
  v: 2;
  type: "command";
  command: N;
  request_id: string;
} & CommandArgs[N];

export interface AckResult {
  ok: boolean;
  error: string | null;
  result: unknown;
}

/** The function shape components use to talk to the backend. */
export type SendCommand = <N extends CommandName>(command: N, args: CommandArgs[N]) => Promise<AckResult>;
