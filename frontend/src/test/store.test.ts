import { describe, expect, it } from "vitest";
import { applyEvent, getHighlight, initialState, reducer } from "../api/store";
import * as fx from "./fixtures";
import { stateFrom } from "./harness";

describe("reducer", () => {
  it("applies the full on-connect snapshot", () => {
    const s = stateFrom(fx.snapshot());
    expect(s.connection).toBe("open");
    expect(s.status?.mode).toBe("simulation");
    expect(s.vocabulary?.words.length).toBeGreaterThan(300);
    expect(s.settings?.settings.scanning.scan_period_ms).toBe(30000);
    expect(s.profiles?.active).toBe("sample");
    expect(s.page?.page_id).toBe("home");
    expect(s.cursor).toMatchObject({ level: "group", index: 0 });
    expect(s.sentence?.tokens).toEqual([]);
    expect(s.suggestions?.words).toHaveLength(4);
    expect(s.history).toHaveLength(2);
  });

  it("status / sentence / suggestions / spoken / history / profiles / vocabulary / settings replace state", () => {
    let s = initialState;
    s = applyEvent(s, fx.hardwareStatus({ fpga_connected: false }));
    expect(s.status).toMatchObject({ mode: "hardware", fpga_connected: false, port: "COM5" });
    s = applyEvent(s, fx.sentence());
    expect(s.sentence?.display_text).toBe("I want.");
    s = applyEvent(s, fx.suggestions);
    expect(s.suggestions?.model.synthetic).toBe(true);
    s = applyEvent(s, fx.spoken("Hello.", "phrase"));
    expect(s.lastSpoken).toMatchObject({ text: "Hello.", source: "phrase" });
    s = applyEvent(s, { ...fx.history, entries: [] });
    expect(s.history).toEqual([]);
    s = applyEvent(s, fx.profiles);
    expect(s.profiles?.profiles).toHaveLength(2);
    s = applyEvent(s, fx.vocabulary);
    expect(s.vocabulary?.saved.length).toBeGreaterThan(0);
    s = applyEvent(s, fx.settingsEvent());
    expect(s.settings?.consent.learn_from_history).toBe(false);
  });

  it("page invalidates a cursor from another token; cursor is stored as sent", () => {
    let s = stateFrom([fx.homePage(1), fx.cursor(1, "item", 2)]);
    expect(s.cursor?.index).toBe(2);
    s = applyEvent(s, fx.builderPage(2));
    expect(s.cursor).toBeNull();
    s = applyEvent(s, fx.cursor(2, "group", 1));
    expect(s.cursor).toMatchObject({ token: 2, level: "group", index: 1 });
  });

  it("switch events are stored with an increasing sequence", () => {
    let s = applyEvent(initialState, fx.switchEv("down"));
    s = applyEvent(s, fx.switchEv("long_reached", 1000));
    expect(s.lastSwitch?.event).toBe("long_reached");
    expect(s.switchSeq).toBe(2);
  });

  it("emergency events set and clear the emergency state, and keep status in sync", () => {
    let s = stateFrom([fx.status()]);
    s = applyEvent(s, fx.emergency(true, "switch"));
    expect(s.emergency).toEqual({ active: true, source: "switch" });
    expect(s.status?.emergency_active).toBe(true);
    s = applyEvent(s, fx.emergency(false, "cleared"));
    expect(s.emergency.active).toBe(false);
    // status.emergency_active alone also raises it (e.g. on reconnect)
    s = applyEvent(s, fx.status({ emergency_active: true }));
    expect(s.emergency.active).toBe(true);
  });

  it("ack is a no-op for state; error adds a notice", () => {
    const s0 = stateFrom([]);
    expect(applyEvent(s0, { v: 2, ts: fx.TS, type: "ack", request_id: "x", ok: true, error: null, result: null })).toBe(s0);
    const s1 = applyEvent(s0, { v: 2, ts: fx.TS, type: "error", code: "serial_lost", message: "lost" });
    expect(s1.lastError?.code).toBe("serial_lost");
    expect(s1.notices[0].text).toContain("serial_lost");
    expect(reducer(s1, { type: "dismiss_notice", id: s1.notices[0].id }).notices).toEqual([]);
  });

  it("losing the connection drops the highlight", () => {
    const s = stateFrom([fx.homePage(1), fx.cursor(1, "group", 0)]);
    expect(reducer(s, { type: "connection", state: "closed" }).cursor).toBeNull();
  });
});

describe("getHighlight", () => {
  const page = fx.homePage(7);
  it("group level highlights only the group", () => {
    expect(getHighlight(page, fx.cursor(7, "group", 1))).toEqual({ groupIndex: 1, itemIndex: null });
  });
  it("item level highlights the absolute item index", () => {
    expect(getHighlight(page, fx.cursor(7, "item", 5))).toEqual({ groupIndex: null, itemIndex: 5 });
  });
  it("ignores stale tokens and out-of-range indices", () => {
    expect(getHighlight(page, fx.cursor(6, "item", 0))).toEqual({ groupIndex: null, itemIndex: null });
    expect(getHighlight(page, fx.cursor(7, "group", 99))).toEqual({ groupIndex: null, itemIndex: null });
    expect(getHighlight(page, fx.cursor(7, "item", 999))).toEqual({ groupIndex: null, itemIndex: null });
  });
});
