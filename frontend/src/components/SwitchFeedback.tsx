import { useRef } from "react";
import type { ScanningSettings, SwitchEvent } from "../api/types";

const RESULT_TEXT: Record<Exclude<SwitchEvent["event"], "down" | "long_reached">, string> = {
  short: "Short press — select",
  long: "Long press — back",
  very_long: "Very long press — emergency",
  rejected: "Too short — ignored",
};

/**
 * Switch feedback from `switch` events. While held, a CSS-only bar fills over very_long_press_ms with
 * a marker at long_press_ms. The bar is purely visual: it reports, it never decides anything.
 */
export function SwitchFeedback({
  lastSwitch,
  seq,
  scanning,
}: {
  lastSwitch: SwitchEvent | null;
  seq: number;
  scanning: ScanningSettings | null;
}) {
  const downSeq = useRef(0);
  if (lastSwitch?.event === "down") downSeq.current = seq;

  const holding = lastSwitch?.event === "down" || lastSwitch?.event === "long_reached";
  const longMs = scanning?.long_press_ms ?? 1000;
  const veryLongMs = scanning?.very_long_press_ms ?? 3000;
  const longPct = Math.round((longMs / veryLongMs) * 100);

  let text = "Switch released";
  let phase = "idle";
  if (lastSwitch) {
    if (lastSwitch.event === "down") {
      text = "Switch held — release soon to select";
      phase = "down";
    } else if (lastSwitch.event === "long_reached") {
      text = "Release now = Back · Keep holding = Emergency";
      phase = "long";
    } else {
      text = `${RESULT_TEXT[lastSwitch.event]} (${(lastSwitch.held_ms / 1000).toFixed(1)} s)`;
      phase = lastSwitch.event;
    }
  }

  return (
    <section className={`panel panel--switch phase-${phase}`} aria-labelledby="switch-heading" data-testid="switch-feedback">
      <h2 id="switch-heading" className="panel__title">
        Switch
      </h2>
      <p className="switch__text" aria-live="polite">
        {text}
      </p>
      <div className={`hold ${holding ? "is-holding" : ""}`} aria-hidden="true">
        <div
          key={downSeq.current}
          className="hold__fill"
          style={{ animationDuration: `${veryLongMs}ms` }}
        />
        <span className="hold__mark" style={{ left: `${longPct}%` }} />
        <span className="hold__legend hold__legend--select">Select</span>
        <span className="hold__legend hold__legend--back" style={{ left: `${longPct}%` }}>
          Back
        </span>
        <span className="hold__legend hold__legend--sos">Emergency</span>
      </div>
    </section>
  );
}
