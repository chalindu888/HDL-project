import type { ServerEvent, ServerEventType } from "./types";
import { ENVELOPE_VERSION } from "./types";

export type ParseResult = { ok: true; event: ServerEvent } | { ok: false; error: string };

type Check = (o: Record<string, unknown>) => string | null;

const isObj = (x: unknown): x is Record<string, unknown> => typeof x === "object" && x !== null && !Array.isArray(x);
const isStr = (x: unknown): x is string => typeof x === "string";
const isNum = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const isBool = (x: unknown): x is boolean => typeof x === "boolean";
const isInt = (x: unknown): x is number => isNum(x) && Number.isInteger(x);

function fields(spec: Record<string, (x: unknown) => boolean>): Check {
  return (o) => {
    for (const [k, test] of Object.entries(spec)) {
      if (!test(o[k])) return `field "${k}" is missing or has the wrong type`;
    }
    return null;
  };
}

const strOrNull = (x: unknown) => x === null || isStr(x);
const intOrNull = (x: unknown) => x === null || isInt(x);
const arrOf = (test: (x: unknown) => boolean) => (x: unknown) => Array.isArray(x) && x.every(test);
const oneOf = (...vals: string[]) => (x: unknown) => isStr(x) && vals.includes(x);

const pageItem = (x: unknown) =>
  isObj(x) &&
  isInt(x.index) &&
  oneOf("word", "phrase", "category", "word_group", "action", "prediction", "phrase_prediction")(x.kind) &&
  isStr(x.ref_id) &&
  isStr(x.label) &&
  (x.icon === undefined || isStr(x.icon)) &&
  (x.color === undefined || isStr(x.color)) &&
  (x.score === undefined || x.score === null || isNum(x.score));

const pageGroup = (x: unknown) => isObj(x) && isStr(x.label) && isInt(x.start) && isInt(x.length);

const CHECKS: Record<ServerEventType, Check> = {
  status: fields({
    mode: oneOf("hardware", "simulation"),
    fpga_connected: isBool,
    port: strOrNull,
    fpga_host_mode: isBool,
    protocol_version: intOrNull,
    speech_available: isBool,
    speech_enabled: isBool,
    profile_id: isStr,
    emergency_active: isBool,
    paused: isBool,
  }),
  page: (o) => {
    const base = fields({
      token: isInt,
      page_id: isStr,
      kind: isStr,
      title: isStr,
      breadcrumb: arrOf(isStr),
      groups: arrOf(pageGroup),
      items: arrOf(pageItem),
    })(o);
    if (base) return base;
    const items = o.items as { index: number }[];
    const groups = o.groups as { start: number; length: number }[];
    if (items.length > 255) return "page has more than 255 items";
    if (groups.length > 16) return "page has more than 16 groups";
    for (const g of groups) {
      if (g.start < 0 || g.length < 1 || g.start + g.length > items.length) return "group range outside items";
    }
    return null;
  },
  cursor: fields({ token: isInt, level: oneOf("group", "item"), index: isInt }),
  switch: fields({
    event: oneOf("down", "short", "long", "very_long", "rejected", "long_reached"),
    held_ms: isNum,
  }),
  sentence: fields({
    tokens: arrOf((t) => isObj(t) && isStr(t.id) && isStr(t.text)),
    raw_text: isStr,
    display_text: isStr,
    can_undo: isBool,
  }),
  suggestions: fields({
    words: arrOf((w) => isObj(w) && isStr(w.id) && isStr(w.text) && isNum(w.score)),
    phrases: arrOf((p) => isObj(p) && isStr(p.id) && isStr(p.text) && isNum(p.score)),
    model: (m) => isObj(m) && isStr(m.name) && isBool(m.synthetic),
  }),
  spoken: fields({
    text: isStr,
    source: oneOf("sentence", "phrase", "saved", "history", "emergency", "legacy", "test"),
    ref_id: strOrNull,
    history_id: strOrNull,
  }),
  emergency: fields({ active: isBool, source: oneOf("switch", "button", "ui", "cleared") }),
  history: fields({
    entries: arrOf((e) => isObj(e) && isStr(e.id) && isStr(e.text) && isStr(e.source) && isStr(e.ts)),
  }),
  vocabulary: fields({
    categories: arrOf(isObj),
    word_groups: arrOf(isObj),
    words: arrOf(isObj),
    phrases: arrOf(isObj),
    saved: arrOf(isObj),
  }),
  settings: fields({
    settings: isObj,
    consent: isObj,
    category_order: arrOf(isStr),
    word_group_order: arrOf(isStr),
  }),
  profiles: fields({
    profiles: arrOf((p) => isObj(p) && isStr(p.id) && isStr(p.display_name)),
    active: isStr,
  }),
  ack: fields({ request_id: isStr, ok: isBool, error: strOrNull }),
  error: fields({ code: isStr, message: isStr }),
};

/** Parse and validate one backend → frontend message (a JSON string or already-parsed value). */
export function parseServerMessage(raw: unknown): ParseResult {
  let data: unknown = raw;
  if (typeof raw === "string") {
    try {
      data = JSON.parse(raw);
    } catch {
      return { ok: false, error: "message is not valid JSON" };
    }
  }
  if (!isObj(data)) return { ok: false, error: "message is not a JSON object" };
  if (data.v !== ENVELOPE_VERSION) return { ok: false, error: `unsupported envelope version ${String(data.v)}` };
  if (!isStr(data.type)) return { ok: false, error: "missing type" };
  const check = (CHECKS as Record<string, Check | undefined>)[data.type];
  if (!check) return { ok: false, error: `unknown event type "${data.type}"` };
  const problem = check(data);
  if (problem) return { ok: false, error: `${data.type}: ${problem}` };
  return { ok: true, event: data as unknown as ServerEvent };
}
