import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import * as fx from "./fixtures";
import { commands, renderApp } from "./harness";

beforeEach(() => {
  window.location.hash = "";
  localStorage.clear();
});

const simSnapshot = () => [...fx.snapshot(fx.status()), fx.cursor(1, "item", 0)];
const hwSnapshot = () => [...fx.snapshot(fx.hardwareStatus()), fx.cursor(1, "item", 0)];

describe("simulation banner", () => {
  it("is shown in simulation mode", () => {
    renderApp(simSnapshot());
    expect(screen.getByTestId("sim-banner")).toHaveTextContent(/SIMULATION\s*— not real FPGA input/);
  });
  it("is not shown in hardware mode, and sim controls are hidden", () => {
    renderApp(hwSnapshot());
    expect(screen.queryByTestId("sim-banner")).toBeNull();
    expect(screen.queryByTestId("sim-controls")).toBeNull();
  });
  it("is not shown before any status arrives", () => {
    renderApp([]);
    expect(screen.queryByTestId("sim-banner")).toBeNull();
  });
});

describe("Space key switch", () => {
  it("sends exactly one down and one up per press, ignoring auto-repeat", () => {
    const { send } = renderApp(simSnapshot());
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    fireEvent.keyDown(window, { key: " ", code: "Space", repeat: true });
    fireEvent.keyDown(window, { key: " ", code: "Space", repeat: true });
    fireEvent.keyUp(window, { key: " ", code: "Space" });
    expect(commands(send)).toEqual([
      ["sim_switch", { action: "down" }],
      ["sim_switch", { action: "up" }],
    ]);
  });

  it("ignores unmapped keys", () => {
    const { send } = renderApp(simSnapshot());
    fireEvent.keyDown(window, { key: "a", code: "KeyA" });
    fireEvent.keyUp(window, { key: "a", code: "KeyA" });
    fireEvent.keyDown(window, { key: "Tab", code: "Tab" });
    expect(send).not.toHaveBeenCalled();
  });

  it("is ignored in hardware mode", () => {
    const { send } = renderApp(hwSnapshot());
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    fireEvent.keyUp(window, { key: " ", code: "Space" });
    expect(send).not.toHaveBeenCalled();
  });

  it("is ignored while typing in an input field", () => {
    const { send } = renderApp(simSnapshot());
    const input = document.createElement("input");
    document.body.appendChild(input);
    fireEvent.keyDown(input, { key: " ", code: "Space" });
    fireEvent.keyUp(input, { key: " ", code: "Space" });
    expect(send).not.toHaveBeenCalled();
    input.remove();
  });

  it("is ignored in the caregiver view", () => {
    window.location.hash = "#/caregiver";
    const { send } = renderApp(simSnapshot());
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    fireEvent.keyUp(window, { key: " ", code: "Space" });
    expect(send).not.toHaveBeenCalled();
  });

  it("releases the switch if the window loses focus while held", () => {
    const { send } = renderApp(simSnapshot());
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    fireEvent.blur(window);
    expect(commands(send)).toEqual([
      ["sim_switch", { action: "down" }],
      ["sim_switch", { action: "up" }],
    ]);
  });

  it("stops when mode switches from simulation to hardware", () => {
    const { send, push } = renderApp(simSnapshot());
    push(fx.hardwareStatus());
    fireEvent.keyDown(window, { key: " ", code: "Space" });
    expect(send).not.toHaveBeenCalled();
  });
});

describe("mouse simulation", () => {
  it("SWITCH button sends down on pointerdown and up on pointerup", () => {
    const { send } = renderApp(simSnapshot());
    const btn = screen.getByTestId("sim-switch-button");
    fireEvent.pointerDown(btn, { button: 0, pointerId: 1 });
    fireEvent.pointerUp(btn, { button: 0, pointerId: 1 });
    expect(commands(send)).toEqual([
      ["sim_switch", { action: "down" }],
      ["sim_switch", { action: "up" }],
    ]);
  });

  it("clicking a tile sends sim_select with its index (simulation + tile clicking on)", () => {
    localStorage.setItem("intellicomm.simTileClick", "1");
    const { send, container } = renderApp(simSnapshot());
    const tile = container.querySelector('.tile[data-index="5"]') as HTMLElement;
    expect(tile.tagName).toBe("BUTTON");
    fireEvent.click(tile);
    expect(commands(send)).toEqual([["sim_select", { index: 5 }]]);
  });

  it("tiles are not clickable while tile clicking is off (default), and the toggle turns it on", () => {
    const { send, container } = renderApp(simSnapshot());
    const tile = container.querySelector('.tile[data-index="5"]') as HTMLElement;
    expect(tile.tagName).toBe("DIV");
    fireEvent.click(tile);
    expect(send).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText(/Click tiles to select them/));
    fireEvent.click(container.querySelector('.tile[data-index="5"]') as HTMLElement);
    expect(commands(send)).toEqual([["sim_select", { index: 5 }]]);
  });

  it("tiles are never clickable in hardware mode", () => {
    localStorage.setItem("intellicomm.simTileClick", "1");
    const { send, container } = renderApp(hwSnapshot());
    expect(container.querySelectorAll("main .tile")).not.toHaveLength(0);
    expect(container.querySelectorAll("main button.tile")).toHaveLength(0);
    fireEvent.click(container.querySelector('.tile[data-index="5"]') as HTMLElement);
    expect(screen.queryByTestId("sim-switch-button")).toBeNull();
    expect(send).not.toHaveBeenCalled();
  });
});

describe("suggestions", () => {
  it("are displayed only and never send commands", () => {
    const { send, push } = renderApp(hwSnapshot());
    push(fx.builderPage(2), fx.cursor(2, "group", 0), fx.suggestions);
    const panel = screen.getByTestId("suggestions-panel");
    expect(within(panel).getByText("water")).toBeInTheDocument();
    expect(within(panel).queryAllByRole("button")).toHaveLength(0);
    for (const el of Array.from(panel.querySelectorAll("*"))) fireEvent.click(el);
    fireEvent.click(panel);
    expect(send).not.toHaveBeenCalled();
  });
});

describe("communication display", () => {
  it("shows the sentence text, chips and undo state from the sentence event", () => {
    const { push } = renderApp(hwSnapshot());
    expect(screen.getByTestId("sentence-text")).toHaveTextContent("Your sentence will appear here");
    push(fx.sentence([["w.i", "I"], ["w.want", "want"], ["u.chess", "chess"]], true));
    expect(screen.getByTestId("sentence-text")).toHaveTextContent("I want chess.");
    expect(screen.getByRole("list", { name: "Words in the sentence" }).querySelectorAll("li")).toHaveLength(3);
    expect(screen.getByTestId("undo-indicator")).toHaveTextContent("Undo available");
  });

  it("shows the last spoken text in a live region", () => {
    const { push } = renderApp(hwSnapshot());
    push(fx.spoken("I need water.", "phrase"));
    const live = screen.getByTestId("spoken-text");
    expect(live).toHaveTextContent("I need water.");
    expect(live).toHaveAttribute("aria-live", "polite");
  });

  it("shows hold feedback for long_reached", () => {
    const { push } = renderApp(hwSnapshot());
    push(fx.switchEv("down"), fx.switchEv("long_reached", 1000));
    expect(screen.getByTestId("switch-feedback")).toHaveTextContent("Release now = Back · Keep holding = Emergency");
  });

  it("shows a big warning when the FPGA is disconnected", () => {
    renderApp([...hwSnapshot(), fx.hardwareStatus({ fpga_connected: false })]);
    expect(screen.getByTestId("connection-warning")).toHaveTextContent("FPGA disconnected");
  });

  it("shows a warning when the backend is not connected", () => {
    renderApp([], "closed");
    expect(screen.getByTestId("connection-warning")).toHaveTextContent("Not connected to the IntelliComm backend");
  });
});

describe("emergency", () => {
  it("full-screen emergency view appears on emergency event and the clear action sends emergency_clear", () => {
    const { push, send } = renderApp(hwSnapshot());
    expect(screen.queryByTestId("emergency-view")).toBeNull();
    push(fx.emergency(true, "switch"), fx.emergencyPage(5), fx.cursor(5, "item", 0));
    const view = screen.getByTestId("emergency-view");
    expect(within(view).getByRole("alert")).toHaveTextContent("EMERGENCY");
    expect(view.querySelector('.tile[data-highlighted="true"]')).not.toBeNull();
    fireEvent.click(within(view).getByRole("button", { name: /Clear emergency/ }));
    expect(commands(send)).toEqual([["emergency_clear", {}]]);
    push(fx.emergency(false, "cleared"), fx.homePage(6));
    expect(screen.queryByTestId("emergency-view")).toBeNull();
  });
});
