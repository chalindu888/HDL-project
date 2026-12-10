/**
 * Contract-exact fixtures (docs/contracts-events.md v2), composed from the real shared vocabulary
 * where useful. Pages follow the "Standard pages" table in §5.
 */
import categoriesJson from "../../../../shared/vocabulary/categories.json";
import coreJson from "../../../../shared/vocabulary/core.json";
import extendedJson from "../../../../shared/vocabulary/extended.json";
import phrasesJson from "../../../../shared/vocabulary/phrases.json";
import profileJson from "../../../../shared/profiles/sample/profile.json";
import personalJson from "../../../../shared/profiles/sample/personal.json";
import savedJson from "../../../../shared/profiles/sample/saved_phrases.json";
import type {
  Category,
  CursorEvent,
  EmergencyEvent,
  HistoryEvent,
  PageEvent,
  PageGroup,
  PageItem,
  Phrase,
  ProfilesEvent,
  SentenceEvent,
  ServerEvent,
  Settings,
  SettingsEvent,
  SpokenEvent,
  StatusEvent,
  SuggestionsEvent,
  SwitchEvent,
  VocabularyEvent,
  Word,
} from "../../api/types";

export const TS = "2026-12-08T10:00:00Z";
const env = { v: 2 as const, ts: TS };

export const categories = categoriesJson.phrase_categories as Category[];
export const wordGroups = categoriesJson.word_groups as Category[];
export const words = [...coreJson.items, ...extendedJson.items, ...personalJson.items] as Word[];
export const phrases = phrasesJson.items as Phrase[];
export const saved = savedJson.items as Phrase[];
export const sampleSettings = profileJson.settings as Settings;

export function status(over: Partial<StatusEvent> = {}): StatusEvent {
  return {
    ...env,
    type: "status",
    mode: "simulation",
    fpga_connected: true,
    port: null,
    fpga_host_mode: true,
    protocol_version: 3,
    speech_available: true,
    speech_enabled: true,
    profile_id: "sample",
    emergency_active: false,
    paused: false,
    ...over,
  };
}

export const hardwareStatus = (over: Partial<StatusEvent> = {}) => status({ mode: "hardware", port: "COM5", ...over });

export const vocabulary: VocabularyEvent = {
  ...env,
  type: "vocabulary",
  categories,
  word_groups: wordGroups,
  words,
  phrases,
  saved,
};

export function settingsEvent(over: Partial<Settings> = {}): SettingsEvent {
  return {
    ...env,
    type: "settings",
    settings: { ...JSON.parse(JSON.stringify(sampleSettings)), ...over },
    consent: { ...profileJson.consent },
    category_order: [...profileJson.category_order],
    word_group_order: [...profileJson.word_group_order],
  };
}

export const profiles: ProfilesEvent = {
  ...env,
  type: "profiles",
  profiles: [
    { id: "sample", display_name: "Alex (sample profile)" },
    { id: "test", display_name: "Test profile" },
  ],
  active: "sample",
};

/** Lay items out in groups (label, items) and assign absolute indices. */
export function buildPage(token: number, page_id: string, kind: string, title: string, breadcrumb: string[], groups: [string, Omit<PageItem, "index">[]][]): PageEvent {
  const items: PageItem[] = [];
  const gs: PageGroup[] = [];
  for (const [label, list] of groups) {
    gs.push({ label, start: items.length, length: list.length });
    for (const it of list) items.push({ ...it, index: items.length });
  }
  return { ...env, type: "page", token, page_id, kind, title, breadcrumb, groups: gs, items };
}

const act = (ref_id: string, label: string, color = "#475569"): Omit<PageItem, "index"> => ({ kind: "action", ref_id, label, icon: "", color });
const cat = (c: Category): Omit<PageItem, "index"> => ({ kind: "category", ref_id: c.id, label: c.label, icon: c.icon, color: c.color });

export function homePage(token = 1): PageEvent {
  const ordered = profileJson.category_order.map((id) => categories.find((c) => c.id === id)!).filter((c) => !c.hidden);
  return buildPage(token, "home", "home", "Home", ["Home"], [
    ["Quick", [act("act.emergency", "Emergency", "#DC2626"), act("act.builder", "Build a sentence"), act("act.saved", "Saved phrases"), act("act.history", "Recent")]],
    ["Talk", ordered.slice(0, 4).map(cat)],
    ["More", ordered.slice(4).map(cat)],
  ]);
}

const wordItem = (w: Word): Omit<PageItem, "index"> => {
  const g = wordGroups.find((x) => x.id === w.category);
  return { kind: "word", ref_id: w.id, label: w.text, icon: w.icon, color: g?.color ?? "#475569" };
};

export function builderPage(token = 2): PageEvent {
  const ordered = profileJson.word_group_order.map((id) => wordGroups.find((g) => g.id === id)!);
  const wgItems = ordered.map((g) => ({ kind: "word_group" as const, ref_id: g.id, label: g.label, icon: g.icon, color: g.color }));
  const wordRows: [string, Omit<PageItem, "index">[]][] = [];
  for (let i = 0; i < wgItems.length; i += 6) wordRows.push([`Words ${i / 6 + 1}`, wgItems.slice(i, i + 6)]);
  return buildPage(token, "builder", "builder", "Build a sentence", ["Home", "Build a sentence"], [
    [
      "Suggestions",
      [
        { kind: "prediction", ref_id: "w.want", label: "want", icon: "🤲", color: "#059669", score: 0.41 },
        { kind: "prediction", ref_id: "w.need", label: "need", icon: "", color: "#059669", score: 0.33 },
        { kind: "prediction", ref_id: "w.am", label: "am", icon: "", color: "#059669", score: 0.26 },
        { kind: "phrase_prediction", ref_id: "p.i_need_water", label: "I need water.", icon: "💧", color: "#2563EB", score: 0.6 },
      ],
    ],
    ["Actions", [act("act.speak", "Speak"), act("act.undo", "Undo"), act("act.delete_word", "Delete word"), act("act.clear", "Clear"), act("act.save_phrase", "Save phrase"), act("act.home", "Home")]],
    ...wordRows,
  ]);
}

export function wordsPage(token = 3, wg = "wg.verbs"): PageEvent {
  const g = wordGroups.find((x) => x.id === wg)!;
  const list = words.filter((w) => w.category === wg && !w.hidden).sort((a, b) => Number(b.user_defined) - Number(a.user_defined) || b.priority - a.priority);
  const rows: [string, Omit<PageItem, "index">[]][] = [["Nav", [act("act.back", "Back to sentence")]]];
  for (let i = 0; i < list.length && rows.length < 16; i += 6) rows.push([`${g.label} ${i / 6 + 1}`, list.slice(i, i + 6).map(wordItem)]);
  return buildPage(token, `words:${wg}`, "words", g.label, ["Home", "Build a sentence", g.label], rows);
}

export function confirmPage(token = 4, text = "I need water."): PageEvent {
  // "one flat group" (§5): a single group, so the engine scans items directly.
  return buildPage(token, "confirm", "confirm", text, ["Home", "Needs", "Confirm"], [
    ["Confirm", [act("act.confirm_speak", "Speak it"), act("act.add_to_sentence", "Add to sentence"), act("act.cancel", "Cancel")]],
  ]);
}

export function emergencyPage(token = 5): PageEvent {
  const urgent = phrases.filter((p) => p.category === "cat.emergency").slice(0, 4);
  return buildPage(token, "emergency", "emergency", "Emergency", ["Emergency"], [
    [
      "Emergency",
      [
        ...urgent.map((p) => ({ kind: "phrase" as const, ref_id: p.id, label: p.text, icon: p.icon, color: "#DC2626" })),
        act("act.emergency_clear", "Clear emergency"),
        act("act.back", "Back"),
      ],
    ],
  ]);
}

/** Stress page: 255 items in 16 groups (the contract maximum). */
export function maxPage(token = 9): PageEvent {
  const groups: [string, Omit<PageItem, "index">[]][] = [];
  let n = 0;
  for (let g = 0; g < 16; g++) {
    const size = g < 15 ? 16 : 255 - 15 * 16;
    const list: Omit<PageItem, "index">[] = [];
    for (let i = 0; i < size; i++, n++) list.push(wordItem(words[n % words.length]));
    groups.push([`Group ${g + 1}`, list]);
  }
  return buildPage(token, "words:wg.things", "words", "Big page", ["Home", "Big page"], groups);
}

export const cursor = (token: number, level: "group" | "item", index: number): CursorEvent => ({ ...env, type: "cursor", token, level, index });

export const sentence = (texts: [string, string][] = [["w.i", "I"], ["w.want", "want"]], can_undo = true): SentenceEvent => ({
  ...env,
  type: "sentence",
  tokens: texts.map(([id, text]) => ({ id, text })),
  raw_text: texts.map(([, t]) => t).join(" "),
  display_text: texts.length ? texts.map(([, t]) => t).join(" ").replace(/^./, (c) => c.toUpperCase()) + "." : "",
  can_undo,
});

export const suggestions: SuggestionsEvent = {
  ...env,
  type: "suggestions",
  words: [
    { id: "w.to", text: "to", score: 0.41, source: "bigram" },
    { id: "w.water", text: "water", score: 0.27, source: "trigram" },
    { id: "w.go", text: "go", score: 0.2, source: "unigram" },
    { id: "u.chess", text: "chess", score: 0.12, source: "user" },
  ],
  phrases: [{ id: "p.i_want_to_go_outside", text: "I want to go outside.", score: 0.55 }],
  model: { name: "ngram-v1", synthetic: true },
};

export const spoken = (text = "I want water.", source: SpokenEvent["source"] = "sentence"): SpokenEvent => ({
  ...env,
  type: "spoken",
  text,
  source,
  ref_id: null,
  history_id: "h.1",
});

export const emergency = (active: boolean, source: EmergencyEvent["source"] = "switch"): EmergencyEvent => ({ ...env, type: "emergency", active, source });

export const switchEv = (event: SwitchEvent["event"], held_ms = 0): SwitchEvent => ({ ...env, type: "switch", event, held_ms });

export const history: HistoryEvent = {
  ...env,
  type: "history",
  entries: [
    { id: "h.2", text: "I want water.", source: "sentence", ts: "2026-12-08T09:59:00Z" },
    { id: "h.1", text: "Hello.", source: "phrase", ts: "2026-12-08T09:50:00Z" },
  ],
};

/** The on-connect snapshot, in the contract's order (§1). */
export function snapshot(st: StatusEvent = status()): ServerEvent[] {
  const page = homePage(1);
  return [st, vocabulary, settingsEvent(), profiles, page, cursor(page.token, "group", 0), sentence([], false), suggestions, history];
}
