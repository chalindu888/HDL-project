import { act, fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { validateSettings } from "../api/validation";
import { protocolMismatch } from "../components/StatusIndicators";
import { KEY_TO_BUTTON } from "../components/useSimSwitch";
import { SettingsPanel } from "../screens/caregiver/SettingsPanel";
import * as fx from "./fixtures";
import { commands, renderApp, renderWithStore } from "./harness";

beforeEach(() => {
  window.location.hash = "";
  localStorage.clear();
});

const sim = () => [...fx.snapshot(fx.status()), fx.cursor(1, "item", 0)];
const hw = () => [...fx.snapshot(fx.hardwareStatus()), fx.cursor(1, "item", 0)];

function press(key: string, code = key, target: Window | Element = window) {
  fireEvent.keyDown(target, { key, code });
  fireEvent.keyUp(target, { key, code });
}

describe("simulation key mapping (contract §7)", () => {
  it.each([
    ["ArrowDown", "down"],
    ["ArrowRight", "down"],
    ["ArrowUp", "up"],
    ["ArrowLeft", "up"],
    ["Enter", "select"],
    ["Escape", "back"],
    ["Backspace", "back"],
  ])("%s sends exactly one sim_button %s per press", (key, button) => {
    const { send } = renderApp(sim());
    press(key);
    expect(commands(send)).toEqual([["sim_button", { button }]]);
  });

  it("ignores auto-repeat and a held key; a new press sends again", () => {
    const { send } = renderApp(sim());
    fireEvent.keyDown(window, { key: "ArrowDown", code: "ArrowDown" });
    fireEvent.keyDown(window, { key: "ArrowDown", code: "ArrowDown", repeat: true });
    fireEvent.keyDown(window, { key: "ArrowDown", code: "ArrowDown" }); // held, repeat flag missing
    fireEvent.keyUp(window, { key: "ArrowDown", code: "ArrowDown" });
    press("ArrowDown");
    expect(commands(send)).toEqual([
      ["sim_button", { button: "down" }],
      ["sim_button", { button: "down" }],
    ]);
  });

  it("no key maps to emergency", () => {
    expect(Object.values(KEY_TO_BUTTON)).not.toContain("emergency");
  });

  it("is ignored while typing in a field", () => {
    const { send } = renderApp(sim());
    const input = document.createElement("input");
    document.body.appendChild(input);
    for (const k of ["ArrowDown", "ArrowUp", "Enter", "Escape", "Backspace"]) press(k, k, input);
    expect(send).not.toHaveBeenCalled();
    input.remove();
  });

  it("is ignored in hardware mode", () => {
    const { send } = renderApp(hw());
    for (const k of ["ArrowDown", "ArrowRight", "ArrowUp", "ArrowLeft", "Enter", "Escape", "Backspace", " "]) press(k, k === " " ? "Space" : k);
    expect(send).not.toHaveBeenCalled();
  });

  it("leaves browser shortcuts with modifiers alone", () => {
    const { send } = renderApp(sim());
    fireEvent.keyDown(window, { key: "ArrowLeft", code: "ArrowLeft", altKey: true });
    fireEvent.keyDown(window, { key: "Enter", code: "Enter", ctrlKey: true });
    expect(send).not.toHaveBeenCalled();
  });

  it("does not hijack Enter on links", () => {
    const { send } = renderApp(sim());
    press("Enter", "Enter", screen.getByRole("link", { name: "Caregiver" }));
    expect(send).not.toHaveBeenCalled();
  });

  it("Space is still the single switch, alongside the buttons", () => {
    const { send } = renderApp(sim());
    press(" ", "Space");
    press("Enter");
    expect(commands(send)).toEqual([
      ["sim_switch", { action: "down" }],
      ["sim_switch", { action: "up" }],
      ["sim_button", { button: "select" }],
    ]);
  });
});

describe("on-screen board-button pad", () => {
  it("mirrors the Nexys A7 buttons and sends one sim_button per click", () => {
    const { send } = renderApp(sim());
    const pad = screen.getByTestId("board-pad");
    expect(within(pad).getByRole("button", { name: "Previous (BTNU)" })).toBeInTheDocument();
    expect(within(pad).getByRole("button", { name: "Back (BTNL)" })).toBeInTheDocument();
    expect(within(pad).getByRole("button", { name: "Select (BTNC)" })).toBeInTheDocument();
    expect(within(pad).getByRole("button", { name: "Emergency (BTNR)" })).toBeInTheDocument();
    expect(within(pad).getByRole("button", { name: "Next (BTND)" })).toBeInTheDocument();
    for (const b of ["up", "down", "select", "back", "emergency"]) fireEvent.click(screen.getByTestId(`pad-${b}`));
    expect(commands(send)).toEqual(["up", "down", "select", "back", "emergency"].map((button) => ["sim_button", { button }]));
  });

  it("Enter on a focused pad button is left to the button (no extra global select)", () => {
    const { send } = renderApp(sim());
    press("Enter", "Enter", screen.getByTestId("pad-back"));
    expect(send).not.toHaveBeenCalled();
  });

  it("is not rendered in hardware mode", () => {
    renderApp(hw());
    expect(screen.queryByTestId("board-pad")).toBeNull();
  });

  it("is available in the emergency view in simulation", () => {
    const { push, send } = renderApp(sim());
    push(fx.emergency(true, "button"), fx.emergencyPage(5));
    fireEvent.click(within(screen.getByTestId("emergency-view")).getByTestId("pad-back"));
    expect(commands(send)).toEqual([["sim_button", { button: "back" }]]);
  });
});

describe("board-button legend", () => {
  it("is shown in hardware mode too, without simulation key hints", () => {
    renderApp(hw());
    const legend = screen.getByTestId("board-legend");
    expect(legend).toHaveTextContent(/Board buttons:.*previous.*next.*select.*back.*emergency/);
    expect(legend.querySelectorAll("kbd")).toHaveLength(0);
    expect(screen.getByTestId("auto-advance-state")).toHaveTextContent("Auto-advance every 30 s");
  });
  it("shows key hints in simulation and 'Auto-advance off' when disabled", () => {
    const s = fx.settingsEvent();
    s.settings.scanning.auto_advance = false;
    renderApp([...sim(), s]);
    expect(screen.getByTestId("board-legend").querySelectorAll("kbd").length).toBeGreaterThan(0);
    expect(screen.getByTestId("auto-advance-state")).toHaveTextContent("Auto-advance off");
  });
});

describe("protocol version 3", () => {
  it("protocolMismatch only flags a known, non-3 version in hardware mode", () => {
    expect(protocolMismatch(fx.hardwareStatus({ protocol_version: 3 }))).toBe(false);
    expect(protocolMismatch(fx.hardwareStatus({ protocol_version: 2 }))).toBe(true);
    expect(protocolMismatch(fx.hardwareStatus({ protocol_version: null }))).toBe(false);
    expect(protocolMismatch(fx.status({ protocol_version: 2 }))).toBe(false);
    expect(protocolMismatch(null)).toBe(false);
  });
  it("shows the warning banner for a v2 board and none for v3", () => {
    const { push } = renderApp(hw());
    expect(screen.queryByTestId("connection-warning")).toBeNull();
    push(fx.hardwareStatus({ protocol_version: 2 }));
    expect(screen.getByTestId("connection-warning")).toHaveTextContent("FPGA protocol mismatch: the board reports v2, this app needs v3");
  });
});

describe("suggestions are optional", () => {
  it("panel is hidden when show_suggestions is off", () => {
    const s = fx.settingsEvent();
    s.settings.selection.show_suggestions = false;
    const { push } = renderApp([...hw(), s]);
    push(fx.builderPage(2), { ...fx.suggestions, words: [], phrases: [] });
    expect(screen.queryByTestId("suggestions-panel")).toBeNull();
    expect(screen.getByRole("heading", { name: "Build a sentence" })).toBeInTheDocument();
  });
  it("empty suggestions render a calm empty state", () => {
    const { push } = renderApp(hw());
    push(fx.builderPage(2), { ...fx.suggestions, words: [], phrases: [] });
    expect(screen.getByTestId("suggestions-panel")).toHaveTextContent("No suggestions right now.");
  });
});

describe("v3 settings", () => {
  const base = () => [fx.status(), fx.vocabulary, fx.settingsEvent(), fx.profiles];

  it("validates the new ranges: 30000 ok, 30100 rejected, step 100", () => {
    const s = structuredClone(fx.sampleSettings);
    s.scanning.scan_period_ms = 30000;
    s.scanning.first_item_dwell_ms = 45000;
    expect(validateSettings(s)).toEqual({});
    s.scanning.scan_period_ms = 30100;
    s.scanning.first_item_dwell_ms = 45100;
    expect(Object.keys(validateSettings(s)).sort()).toEqual(["first_item_dwell_ms", "scan_period_ms"]);
    s.scanning.scan_period_ms = 500;
    s.scanning.first_item_dwell_ms = 500;
    expect(validateSettings(s)).toEqual({});
    s.scanning.scan_period_ms = 400;
    s.scanning.first_item_dwell_ms = 750;
    expect(validateSettings(s).scan_period_ms).toMatch(/between 500 and 30000/);
    expect(validateSettings(s).first_item_dwell_ms).toMatch(/multiple of 100/);
  });

  it("auto-advance off skips the timing checks", () => {
    const s = structuredClone(fx.sampleSettings);
    s.scanning.auto_advance = false;
    s.scanning.scan_period_ms = 99999;
    expect(validateSettings(s)).toEqual({});
  });

  it("turning auto-advance off disables the period field, explains it, and sends the patch", async () => {
    const { send } = renderWithStore(<SettingsPanel />, base());
    const period = screen.getByLabelText("Auto-advance time (ms)");
    expect(period).toBeEnabled();
    fireEvent.click(screen.getByLabelText("Auto-advance the highlight"));
    expect(period).toBeDisabled();
    expect(screen.getByLabelText("First-position time (ms)")).toBeDisabled();
    expect(screen.getByTestId("auto-advance-off-note")).toHaveTextContent("stays where it is until the user presses a board button");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    });
    expect(commands(send)).toEqual([["settings_update", { patch: { scanning: { auto_advance: false } } }]]);
  });

  it("show suggestions toggle sends selection.show_suggestions", async () => {
    const { send } = renderWithStore(<SettingsPanel />, base());
    fireEvent.click(screen.getByLabelText("Show word suggestions (optional helper)"));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    });
    expect(commands(send)).toEqual([["settings_update", { patch: { selection: { show_suggestions: false } } }]]);
  });

  it("30100 ms is rejected in the form and nothing is sent; 30000 is accepted", async () => {
    const { send } = renderWithStore(<SettingsPanel />, base());
    const period = screen.getByLabelText("Auto-advance time (ms)");
    fireEvent.change(period, { target: { value: "30100" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    });
    expect(send).not.toHaveBeenCalled();
    expect(screen.getByText(/Auto-advance time must be between 500 and 30000 ms/)).toBeInTheDocument();
    fireEvent.change(period, { target: { value: "30000" } }); // the maximum is valid (equal to the saved value)
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    });
    expect(screen.queryByText(/Auto-advance time must be/)).toBeNull();
    expect(send).not.toHaveBeenCalled();
    fireEvent.change(period, { target: { value: "20000" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    });
    expect(commands(send)).toEqual([["settings_update", { patch: { scanning: { scan_period_ms: 20000 } } }]]);
  });
});
