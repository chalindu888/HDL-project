import { useRef } from "react";
import type { SendCommand } from "../api/types";
import { BoardButtonPad } from "./BoardButtons";

/**
 * Simulation-only input controls (contract §7). Rendered only when status.mode === "simulation".
 * - On-screen Nexys A7 button pad → `sim_button` (the main input).
 * - SWITCH → `sim_switch` down/up (the external single switch).
 * - Optional "click tiles to select" → `sim_select`.
 * Keyboard mapping is handled globally by `useSimInput`.
 */
export function SimControls({
  tileClick,
  onTileClick,
  send,
}: {
  tileClick: boolean;
  onTileClick: (on: boolean) => void;
  send: SendCommand;
}) {
  const down = useRef(false);
  const press = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0 || down.current) return;
    down.current = true;
    try {
      e.currentTarget.setPointerCapture?.(e.pointerId);
    } catch {
      /* jsdom / old browsers */
    }
    void send("sim_switch", { action: "down" });
  };
  const release = () => {
    if (!down.current) return;
    down.current = false;
    void send("sim_switch", { action: "up" });
  };

  return (
    <section className="panel panel--sim" aria-labelledby="sim-heading" data-testid="sim-controls">
      <h2 id="sim-heading" className="panel__title">
        Simulated board
      </h2>
      <BoardButtonPad send={send} />
      <p className="sim__hint">
        Keys: <kbd>↑</kbd>/<kbd>←</kbd> previous · <kbd>↓</kbd>/<kbd>→</kbd> next · <kbd>Enter</kbd> select · <kbd>Esc</kbd> back. Emergency: on-screen
        button only.
      </p>

      <h3 className="panel__title">External switch</h3>
      <button
        type="button"
        className="switch-btn"
        data-testid="sim-switch-button"
        onPointerDown={press}
        onPointerUp={release}
        onPointerCancel={release}
        onLostPointerCapture={release}
        onContextMenu={(e) => e.preventDefault()}
      >
        SWITCH
      </button>
      <p className="sim__hint">
        Or hold <kbd>Space</kbd>: tap to select, hold to go back, keep holding for emergency.
      </p>

      <div className="toggle">
        <input id="sim-tile-click" type="checkbox" checked={tileClick} onChange={(e) => onTileClick(e.target.checked)} />
        <label htmlFor="sim-tile-click">Click tiles to select them (testing shortcut)</label>
      </div>
    </section>
  );
}
