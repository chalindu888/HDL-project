import type { DeepPartial, Settings } from "./types";

/**
 * Ranges from docs/contracts-events.md §7 (v3: scan period 500–30000 ms, dwell 500–45000 ms, step 100)
 * and docs/protocol-uart.md §5 (SET_PRESS), in milliseconds.
 * Voice and visual ranges are NOT specified by the contract; the values below are UI-side
 * sanity limits (documented in docs/frontend.md) and the backend remains the authority.
 */
export const RANGES = {
  scan_period_ms: { min: 500, max: 30000, step: 100, unit: "ms" },
  first_item_dwell_ms: { min: 500, max: 45000, step: 100, unit: "ms" },
  max_loops: { min: 1, max: 9, step: 1, unit: "" },
  accept_ms: { min: 10, max: 500, step: 10, unit: "ms" },
  long_press_ms: { min: 300, max: 3000, step: 100, unit: "ms" },
  very_long_press_ms: { min: 800, max: 10000, step: 100, unit: "ms" },
  voice_rate: { min: 80, max: 300, step: 5, unit: "wpm" },
  voice_volume: { min: 0, max: 1, step: 0.05, unit: "" },
  font_scale: { min: 1, max: 2, step: 0.05, unit: "×" },
} as const;

/** very_long must be ≥ long + 500 ms (protocol: ≥ long+5 in 100 ms units). */
export const VERY_LONG_MIN_GAP_MS = 500;

export type SettingsErrors = Partial<Record<string, string>>;

function inRange(errors: SettingsErrors, key: keyof typeof RANGES, value: number, label: string, enforceStep = false) {
  const r = RANGES[key];
  if (!Number.isFinite(value)) errors[key] = `${label} must be a number.`;
  else if (value < r.min || value > r.max) errors[key] = `${label} must be between ${r.min} and ${r.max}${r.unit ? " " + r.unit : ""}.`;
  else if (enforceStep && value % r.step !== 0) errors[key] = `${label} must be a multiple of ${r.step}${r.unit ? " " + r.unit : ""}.`;
}

export function validateSettings(s: Settings): SettingsErrors {
  const e: SettingsErrors = {};
  const sc = s.scanning;
  // When auto-advance is off, period and dwell are not used (SET_SCAN carries period 0). Their fields are
  // disabled in the form, so they are not validated (an old out-of-range value must not block saving).
  if (sc.auto_advance !== false) {
    inRange(e, "scan_period_ms", sc.scan_period_ms, "Auto-advance time", true);
    inRange(e, "first_item_dwell_ms", sc.first_item_dwell_ms, "First-position time", true);
  }
  inRange(e, "max_loops", sc.max_loops, "Maximum loops");
  if (!e.max_loops && !Number.isInteger(sc.max_loops)) e.max_loops = "Maximum loops must be a whole number.";
  inRange(e, "accept_ms", sc.accept_ms, "Accept time");
  inRange(e, "long_press_ms", sc.long_press_ms, "Long press");
  inRange(e, "very_long_press_ms", sc.very_long_press_ms, "Very long press");
  if (!e.very_long_press_ms && !e.long_press_ms && sc.very_long_press_ms < sc.long_press_ms + VERY_LONG_MIN_GAP_MS) {
    e.very_long_press_ms = `Very long press must be at least ${VERY_LONG_MIN_GAP_MS} ms longer than long press (≥ ${sc.long_press_ms + VERY_LONG_MIN_GAP_MS} ms).`;
  }
  if (!e.accept_ms && !e.long_press_ms && sc.accept_ms >= sc.long_press_ms) {
    e.accept_ms = "Accept time must be shorter than long press.";
  }
  inRange(e, "voice_rate", s.voice.rate, "Speech rate");
  inRange(e, "voice_volume", s.voice.volume, "Volume");
  inRange(e, "font_scale", s.visual.font_scale, "Text size");
  return e;
}

/** Minimal deep patch: only leaves that differ between `before` and `after`. */
export function diffSettings(before: Settings, after: Settings): DeepPartial<Settings> {
  return diffObj(before as unknown as Record<string, unknown>, after as unknown as Record<string, unknown>) as DeepPartial<Settings>;
}

function diffObj(a: Record<string, unknown>, b: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of Object.keys(b)) {
    const av = a?.[k];
    const bv = b[k];
    if (bv && typeof bv === "object" && !Array.isArray(bv)) {
      const sub = diffObj((av as Record<string, unknown>) ?? {}, bv as Record<string, unknown>);
      if (Object.keys(sub).length) out[k] = sub;
    } else if (av !== bv) {
      out[k] = bv;
    }
  }
  return out;
}
