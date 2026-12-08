import { useEffect, useRef } from "react";
import type { SendCommand, SimButton } from "../api/types";

/** True when a key event comes from somewhere the caregiver is typing (or a form control). */
export function isEditableTarget(target: EventTarget | null): boolean {
  if (!target || !(target instanceof Element)) return false;
  const el = target as HTMLElement;
  if (el.isContentEditable) return true;
  const tag = el.tagName;
  if (tag === "TEXTAREA" || tag === "SELECT") return true;
  if (tag === "INPUT") return (el as HTMLInputElement).type !== "hidden";
  return !!el.closest("[contenteditable='true'], form");
}

/**
 * Targets whose own keyboard behaviour must win: links (Enter follows them) and controls marked
 * `data-native-keys` (the on-screen board-button pad, so Enter/Space press the focused pad button).
 */
function hasNativeKeys(target: EventTarget | null): boolean {
  return target instanceof Element && !!target.closest("a[href], [data-native-keys]");
}

/** Contract §7 simulation key mapping (board buttons). Emergency deliberately has no key. */
export const KEY_TO_BUTTON: Readonly<Record<string, SimButton>> = {
  ArrowDown: "down",
  ArrowRight: "down",
  ArrowUp: "up",
  ArrowLeft: "up",
  Enter: "select",
  NumpadEnter: "select",
  Escape: "back",
  Backspace: "back",
};

function isSpace(e: KeyboardEvent): boolean {
  return e.code === "Space" || e.key === " " || e.key === "Spacebar";
}

function buttonFor(e: KeyboardEvent): SimButton | undefined {
  return KEY_TO_BUTTON[e.code] ?? KEY_TO_BUTTON[e.key];
}

/**
 * Simulation keyboard input (contract §7). Only active while `enabled`
 * (simulation mode, communication view visible, backend connected).
 *
 * - Space keydown/keyup → `sim_switch` down/up (the external single switch).
 * - Arrows / Enter / Escape / Backspace → exactly one `sim_button` per physical press, on keydown.
 * - Auto-repeat is ignored, keys with Ctrl/Alt/Meta are left to the browser, and nothing is sent
 *   while typing in a field.
 *
 * The hook never moves the highlight: the backend's mock FPGA does, and reports `cursor` events.
 */
export function useSimInput(enabled: boolean, send: SendCommand): void {
  const switchDown = useRef(false);
  const held = useRef(new Set<string>());
  const sendRef = useRef(send);
  sendRef.current = send;

  useEffect(() => {
    if (!enabled) return;
    const heldKeys = held.current;

    const releaseSwitch = () => {
      if (!switchDown.current) return;
      switchDown.current = false;
      void sendRef.current("sim_switch", { action: "up" });
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey) return;
      if (isSpace(e)) {
        if (isEditableTarget(e.target)) return;
        e.preventDefault(); // no page scroll, no button activation
        if (e.repeat || switchDown.current) return;
        switchDown.current = true;
        void sendRef.current("sim_switch", { action: "down" });
        return;
      }
      const button = buttonFor(e);
      if (!button) return;
      if (isEditableTarget(e.target) || hasNativeKeys(e.target)) return;
      e.preventDefault();
      const id = e.code || e.key;
      if (e.repeat || heldKeys.has(id)) return; // one action per physical press
      heldKeys.add(id);
      void sendRef.current("sim_button", { button });
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (isSpace(e)) {
        if (!switchDown.current) return;
        e.preventDefault();
        releaseSwitch();
        return;
      }
      heldKeys.delete(e.code || e.key);
    };

    const onBlur = () => {
      heldKeys.clear();
      releaseSwitch();
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
      heldKeys.clear();
      releaseSwitch(); // never leave the simulated switch stuck down
    };
  }, [enabled]);
}
