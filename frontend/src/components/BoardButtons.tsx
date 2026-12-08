import type { ScanningSettings, SendCommand, SimButton } from "../api/types";

/** Nexys A7 board buttons, contract §7 / protocol §3.2. BTNL is Back, BTNR is Emergency. */
export const BOARD_BUTTONS: readonly { button: SimButton; btn: string; glyph: string; label: string; keys: string }[] = [
  { button: "up", btn: "BTNU", glyph: "▲", label: "Previous", keys: "↑ or ←" },
  { button: "back", btn: "BTNL", glyph: "◀", label: "Back", keys: "Esc or Backspace" },
  { button: "select", btn: "BTNC", glyph: "●", label: "Select", keys: "Enter" },
  { button: "emergency", btn: "BTNR", glyph: "▶", label: "Emergency", keys: "no key" },
  { button: "down", btn: "BTND", glyph: "▼", label: "Next", keys: "↓ or →" },
];

/**
 * Compact legend so it is obvious that the board buttons drive the board. Shown in both modes:
 * in hardware mode the user presses the real buttons on the Nexys A7.
 */
export function BoardButtonLegend({ simulation, scanning }: { simulation: boolean; scanning: ScanningSettings | null }) {
  const order: SimButton[] = ["up", "down", "select", "back", "emergency"];
  const auto = scanning ? scanning.auto_advance !== false : null;
  return (
    <div className="legend" data-testid="board-legend">
      <span className="legend__title">Board buttons:</span>
      <ul className="legend__list">
        {order.map((b) => {
          const d = BOARD_BUTTONS.find((x) => x.button === b)!;
          return (
            <li key={b} className={`legend__item legend__item--${b}`}>
              <span className="legend__glyph" aria-hidden="true">
                {d.glyph}
              </span>{" "}
              {d.label.toLowerCase()}
              <span className="sr-only"> ({d.btn})</span>
              {simulation && d.keys !== "no key" && <kbd className="legend__key">{d.keys}</kbd>}
            </li>
          );
        })}
      </ul>
      {auto !== null && (
        <span className="legend__auto" data-testid="auto-advance-state">
          {auto && scanning ? `Auto-advance every ${(scanning.scan_period_ms / 1000).toFixed(scanning.scan_period_ms % 1000 ? 1 : 0)} s` : "Auto-advance off"}
        </span>
      )}
    </div>
  );
}

/**
 * On-screen copy of the five Nexys A7 buttons (simulation only), laid out like the board:
 *        BTNU
 *  BTNL  BTNC  BTNR
 *        BTND
 * Each click sends exactly one `sim_button`. Marked `data-native-keys` so Enter on a focused pad
 * button presses that button rather than the global Enter → select mapping.
 */
export function BoardButtonPad({ send }: { send: SendCommand }) {
  return (
    <div className="pad" role="group" aria-label="Simulated board buttons" data-native-keys data-testid="board-pad">
      {BOARD_BUTTONS.map((b) => (
        <button
          key={b.button}
          type="button"
          className={`pad__btn pad__btn--${b.button}`}
          onClick={() => void send("sim_button", { button: b.button })}
          aria-label={`${b.label} (${b.btn})`}
          data-testid={`pad-${b.button}`}
        >
          <span className="pad__glyph" aria-hidden="true">
            {b.glyph}
          </span>
          <span className="pad__label">{b.label}</span>
          <span className="pad__btnname">{b.btn}</span>
        </button>
      ))}
    </div>
  );
}
