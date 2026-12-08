import { act, fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { diffSettings, validateSettings } from "../api/validation";
import { CategoriesPanel } from "../screens/caregiver/CategoriesPanel";
import { HistoryPanel } from "../screens/caregiver/HistoryPanel";
import { ProfilePanel } from "../screens/caregiver/ProfilePanel";
import { SavedPhrasesPanel } from "../screens/caregiver/SavedPhrasesPanel";
import { SettingsPanel } from "../screens/caregiver/SettingsPanel";
import { VocabularyPanel } from "../screens/caregiver/VocabularyPanel";
import * as fx from "./fixtures";
import { commands, renderWithStore } from "./harness";

const base = () => [fx.status(), fx.vocabulary, fx.settingsEvent(), fx.profiles, fx.history, fx.sentence()];

async function submit(el: HTMLElement) {
  await act(async () => {
    fireEvent.click(el);
  });
}

describe("settings validation helpers", () => {
  it("accepts the sample profile settings", () => {
    expect(validateSettings(fx.sampleSettings)).toEqual({});
  });
  it("enforces protocol ranges", () => {
    const s = structuredClone(fx.sampleSettings);
    s.scanning.scan_period_ms = 200;
    s.scanning.max_loops = 10;
    s.scanning.accept_ms = 5;
    s.scanning.first_item_dwell_ms = 50000;
    const e = validateSettings(s);
    expect(Object.keys(e).sort()).toEqual(["accept_ms", "first_item_dwell_ms", "max_loops", "scan_period_ms"]);
  });
  it("requires very long ≥ long + 500 ms", () => {
    const s = structuredClone(fx.sampleSettings);
    s.scanning.long_press_ms = 2000;
    s.scanning.very_long_press_ms = 2400;
    expect(validateSettings(s).very_long_press_ms).toMatch(/at least 500 ms/);
    s.scanning.very_long_press_ms = 2500;
    expect(validateSettings(s).very_long_press_ms).toBeUndefined();
  });
  it("diffSettings returns only changed leaves", () => {
    const after = structuredClone(fx.sampleSettings);
    after.scanning.scan_period_ms = 2000;
    after.visual.theme = "light-high-contrast";
    expect(diffSettings(fx.sampleSettings, after)).toEqual({ scanning: { scan_period_ms: 2000 }, visual: { theme: "light-high-contrast" } });
  });
});

describe("SettingsPanel", () => {
  it("sends settings_update with a minimal patch", async () => {
    const { send } = renderWithStore(<SettingsPanel />, base());
    fireEvent.change(screen.getByLabelText("Auto-advance time (ms)"), { target: { value: "2000" } });
    fireEvent.click(screen.getByLabelText("Ask before speaking a phrase (confirm page)"));
    fireEvent.change(screen.getByLabelText("Theme"), { target: { value: "light-high-contrast" } });
    await submit(screen.getByRole("button", { name: "Save settings" }));
    expect(commands(send)).toEqual([
      [
        "settings_update",
        {
          patch: {
            scanning: { scan_period_ms: 2000 },
            selection: { confirm_before_speak: false },
            visual: { theme: "light-high-contrast" },
          },
        },
      ],
    ]);
    expect(screen.getByTestId("settings-status")).toHaveTextContent("Saved.");
  });

  it("validates ranges and does not send invalid settings", async () => {
    const { send } = renderWithStore(<SettingsPanel />, base());
    fireEvent.change(screen.getByLabelText("Auto-advance time (ms)"), { target: { value: "100" } });
    fireEvent.change(screen.getByLabelText("Very long press (ms)"), { target: { value: "1200" } });
    await submit(screen.getByRole("button", { name: "Save settings" }));
    expect(send).not.toHaveBeenCalled();
    expect(screen.getByText(/Auto-advance time must be between 500 and 30000 ms/)).toBeInTheDocument();
    expect(screen.getByText(/Very long press must be at least 500 ms longer/)).toBeInTheDocument();
    expect(screen.getByLabelText("Auto-advance time (ms)")).toHaveAttribute("aria-invalid", "true");
  });

  it("test voice sends speak_test", async () => {
    const { send } = renderWithStore(<SettingsPanel />, base());
    await submit(screen.getByRole("button", { name: /Test voice/ }));
    expect(commands(send)).toEqual([["speak_test", { text: "Hello, this is my voice." }]]);
  });
});

describe("VocabularyPanel", () => {
  it("add word sends vocab_add with the item", async () => {
    const { send } = renderWithStore(<VocabularyPanel />, base());
    const form = screen.getByRole("form", { name: "Add a word" });
    fireEvent.change(within(form).getByLabelText("Text on tile"), { target: { value: "guitar" } });
    fireEvent.change(within(form).getByLabelText("Word group"), { target: { value: "wg.interests" } });
    fireEvent.change(within(form).getByLabelText("Icon (optional)"), { target: { value: "🎸" } });
    await submit(within(form).getByRole("button", { name: "Add word" }));
    expect(commands(send)).toEqual([["vocab_add", { item: { text: "guitar", type: "noun", category: "wg.interests", icon: "🎸" } }]]);
    expect(within(form).getByText(/Added “guitar” \(u.test\)/)).toBeInTheDocument();
  });

  it("does not send vocab_add without text", async () => {
    const { send } = renderWithStore(<VocabularyPanel />, base());
    const form = screen.getByRole("form", { name: "Add a word" });
    await submit(within(form).getByRole("button", { name: "Add word" }));
    expect(send).not.toHaveBeenCalled();
    expect(within(form).getByText(/Enter the word/)).toBeInTheDocument();
  });

  it("hide and delete send the right commands; delete only for user items", async () => {
    const { send } = renderWithStore(<VocabularyPanel />, base());
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "chess" } });
    const list = screen.getByRole("list", { name: "Words" });
    const row = within(list).getAllByRole("listitem")[0];
    fireEvent.click(within(row).getByRole("button", { name: /Hide/ }));
    fireEvent.click(within(row).getByRole("button", { name: "Delete" }));
    fireEvent.click(within(row).getByRole("button", { name: /Delete “chess”/ }));
    expect(commands(send)).toEqual([
      ["vocab_set_hidden", { id: "u.chess", hidden: true }],
      ["vocab_delete", { id: "u.chess" }],
    ]);
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "w.want" } });
    const coreRow = within(screen.getByRole("list", { name: "Words" })).getAllByRole("listitem")[0];
    expect(within(coreRow).queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("edit sends vocab_update with only the changed fields", async () => {
    const { send } = renderWithStore(<VocabularyPanel />, base());
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "u.sam" } });
    fireEvent.click(screen.getByRole("button", { name: /Edit Sam/ }));
    const form = screen.getByRole("form", { name: "Edit Sam" });
    fireEvent.change(within(form).getByLabelText("Spoken as"), { target: { value: "Samuel" } });
    await submit(within(form).getByRole("button", { name: "Save changes" }));
    expect(commands(send)).toEqual([["vocab_update", { id: "u.sam", changes: { speech: "Samuel" } }]]);
  });
});

describe("CategoriesPanel", () => {
  it("moving a category down sends category_reorder with the new order", () => {
    const { send } = renderWithStore(<CategoriesPanel />, base());
    fireEvent.click(screen.getByRole("button", { name: "Move Needs down" }));
    const order = (commands(send)[0][1] as { order: string[] }).order;
    expect(commands(send)[0][0]).toBe("category_reorder");
    expect((commands(send)[0][1] as { kind: string }).kind).toBe("phrases");
    expect(order.slice(0, 3)).toEqual(["cat.feelings", "cat.needs", "cat.social"]);
  });
  it("hiding a word group sends category_set_hidden", () => {
    const { send } = renderWithStore(<CategoriesPanel />, base());
    fireEvent.click(screen.getByRole("button", { name: "Hide Body" }));
    expect(commands(send)).toEqual([["category_set_hidden", { id: "wg.body", hidden: true }]]);
  });
  it("adds a custom category", async () => {
    const { send } = renderWithStore(<CategoriesPanel />, base());
    const form = screen.getByRole("form", { name: "Add a category" });
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "School" } });
    await submit(within(form).getByRole("button", { name: "Add category" }));
    expect(commands(send)).toEqual([["category_add", { label: "School", kind: "phrases", color: "#2563EB" }]]);
  });
});

describe("History, saved phrases, profile", () => {
  it("history clear needs a confirmation click", () => {
    const { send } = renderWithStore(<HistoryPanel />, base());
    expect(screen.getByText("I want water.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear history" }));
    expect(send).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Yes, clear all history" }));
    expect(commands(send)).toEqual([["history_clear", {}]]);
  });
  it("saved phrases: add typed phrase, save current sentence, delete", async () => {
    const { send } = renderWithStore(<SavedPhrasesPanel />, base());
    fireEvent.change(screen.getByLabelText("New phrase"), { target: { value: "Please open the window." } });
    await submit(screen.getByRole("button", { name: "Add phrase" }));
    fireEvent.click(screen.getByRole("button", { name: "Save current sentence" }));
    const first = within(screen.getByRole("list", { name: "Saved phrases" })).getAllByRole("listitem")[0];
    fireEvent.click(within(first).getByRole("button", { name: "Delete" }));
    fireEvent.click(within(first).getByRole("button", { name: /Delete “/ }));
    expect(commands(send)).toEqual([
      ["phrase_add", { text: "Please open the window." }],
      ["phrase_save_current", {}],
      ["phrase_delete", { id: "s.sample_1" }],
    ]);
  });
  it("consent and profile commands", async () => {
    const { send } = renderWithStore(<ProfilePanel />, base());
    fireEvent.click(screen.getByLabelText("Learn from history to improve suggestions"));
    fireEvent.click(screen.getByRole("button", { name: "Use profile Test profile" }));
    fireEvent.change(screen.getByLabelText("New profile name"), { target: { value: "Jo" } });
    await submit(screen.getByRole("button", { name: "Create profile" }));
    expect(commands(send)).toEqual([
      ["consent_update", { learn_from_history: true }],
      ["profile_select", { id: "test" }],
      ["profile_create", { display_name: "Jo" }],
    ]);
  });
});
