import { useState } from "react";
import type { CursorEvent, EmergencySource, PageEvent, SendCommand } from "../api/types";
import { PageView } from "./PageView";

const SOURCE_TEXT: Record<EmergencySource, string> = {
  switch: "raised with the switch (very long press)",
  button: "raised with the button on the FPGA board",
  ui: "raised from the screen",
  cleared: "",
};

/**
 * Full-screen, high-visibility emergency view. Shown whenever emergency is active.
 * The user can still scan the emergency page (phrases, Clear emergency, Back) inside it.
 */
export function EmergencyView({
  source,
  page,
  cursor,
  showIcons,
  onSelect,
  send,
  simControls,
}: {
  source: EmergencySource | null;
  page: PageEvent | null;
  cursor: CursorEvent | null;
  showIcons: boolean;
  onSelect?: (index: number) => void;
  send: SendCommand;
  /** Simulation-only switch controls, so the simulated user can still operate the emergency page. */
  simControls?: React.ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const clear = async () => {
    setBusy(true);
    await send("emergency_clear", {});
    setBusy(false);
  };
  return (
    <div className="emergency" data-testid="emergency-view" role="region" aria-labelledby="emg-title">
      <div className="emergency__head">
        <div role="alert" aria-live="assertive" className="emergency__alert">
          <span className="emergency__icon" aria-hidden="true">
            !
          </span>
          <div>
            <h1 id="emg-title" className="emergency__title">
              EMERGENCY — HELP NEEDED
            </h1>
            {source && SOURCE_TEXT[source] && <p className="emergency__sub">Emergency {SOURCE_TEXT[source]}.</p>}
          </div>
        </div>
        <button type="button" className="btn btn--emg-clear" onClick={clear} disabled={busy}>
          {busy ? "Clearing…" : "Clear emergency"}
          <span className="btn__sub">for the caregiver</span>
        </button>
      </div>
      {page && (
        <div className="emergency__page">
          <PageView page={page} cursor={cursor} showIcons={showIcons} onSelect={onSelect} />
        </div>
      )}
      {simControls && <div className="emergency__sim">{simControls}</div>}
    </div>
  );
}
