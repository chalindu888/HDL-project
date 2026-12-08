import { describe, expect, it } from "vitest";
import { parseServerMessage } from "../api/parse";
import * as fx from "./fixtures";

describe("parseServerMessage (contract v2)", () => {
  const valid = [
    ...fx.snapshot(),
    fx.builderPage(),
    fx.wordsPage(),
    fx.confirmPage(),
    fx.emergencyPage(),
    fx.maxPage(),
    fx.spoken(),
    fx.emergency(true),
    fx.switchEv("long_reached", 1000),
    { v: 2, type: "ack", ts: fx.TS, request_id: "r1", ok: true, error: null, result: { id: "u.x" } },
    { v: 2, type: "error", ts: fx.TS, code: "serial_lost", message: "USB unplugged" },
  ];

  it.each(valid.map((e) => [e.type, e]))("accepts a valid %s event (string and object)", (_t, ev) => {
    expect(parseServerMessage(JSON.stringify(ev))).toEqual({ ok: true, event: ev });
    expect(parseServerMessage(ev).ok).toBe(true);
  });

  it("covers every backend → frontend event type", () => {
    const types = new Set(valid.map((e) => e.type));
    for (const t of ["status", "page", "cursor", "switch", "sentence", "suggestions", "spoken", "emergency", "history", "vocabulary", "settings", "profiles", "ack", "error"]) {
      expect(types.has(t)).toBe(true);
    }
  });

  it("rejects invalid JSON, wrong envelope version and unknown types", () => {
    expect(parseServerMessage("{nope").ok).toBe(false);
    expect(parseServerMessage(JSON.stringify({ ...fx.status(), v: 1 })).ok).toBe(false);
    expect(parseServerMessage(JSON.stringify({ v: 2, type: "teleport", ts: fx.TS })).ok).toBe(false);
    expect(parseServerMessage("[1,2]").ok).toBe(false);
  });

  it("rejects missing or mistyped fields", () => {
    const { mode: _m, ...noMode } = fx.status();
    expect(parseServerMessage(noMode).ok).toBe(false);
    expect(parseServerMessage({ ...fx.cursor(1, "group", 0), level: "row" }).ok).toBe(false);
    expect(parseServerMessage({ ...fx.cursor(1, "item", 0), index: "0" }).ok).toBe(false);
    expect(parseServerMessage({ ...fx.switchEv("down"), event: "tap" }).ok).toBe(false);
    expect(parseServerMessage({ ...fx.spoken(), source: "ui" }).ok).toBe(false);
  });

  it("rejects pages that break the page-model limits", () => {
    const p = fx.homePage();
    expect(parseServerMessage({ ...p, groups: [...p.groups, { label: "x", start: 10, length: 50 }] }).ok).toBe(false);
    const big = fx.maxPage();
    expect(parseServerMessage({ ...big, items: [...big.items, { ...big.items[0], index: 255 }] }).ok).toBe(false);
    expect(parseServerMessage({ ...big, groups: [...big.groups, { label: "17", start: 0, length: 1 }] }).ok).toBe(false);
    expect(parseServerMessage({ ...p, items: [{ ...p.items[0], kind: "button" }] }).ok).toBe(false);
  });
});
