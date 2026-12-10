import { useEffect, useMemo, useState } from "react";
import { useApp } from "../../api/AppContext";
import type { Settings } from "../../api/types";
import { diffSettings, RANGES, validateSettings, VERY_LONG_MIN_GAP_MS } from "../../api/validation";
import { Field, PanelHeader, Toggle } from "./ui";

type NumKey = keyof typeof RANGES;

function clone(s: Settings): Settings {
  return JSON.parse(JSON.stringify(s)) as Settings;
}

function NumberField({
  label,
  rangeKey,
  value,
  onChange,
  error,
  hint,
  min,
  disabled,
  showSeconds,
}: {
  label: string;
  rangeKey: NumKey;
  value: number;
  onChange: (v: number) => void;
  error?: string;
  hint?: string;
  min?: number;
  disabled?: boolean;
  showSeconds?: boolean;
}) {
  const r = RANGES[rangeKey];
  const lo = min ?? r.min;
  const rangeText = `${lo}–${r.max}${r.unit ? ` ${r.unit}` : ""}${r.step >= 100 && r.unit === "ms" ? `, steps of ${r.step}` : ""}`;
  const secs = showSeconds && Number.isFinite(value) ? ` Now ${(value / 1000).toFixed(1)} s.` : "";
  return (
    <Field label={`${label}`} error={error} hint={`${hint ? hint + " " : ""}Allowed: ${rangeText}.${secs}`}>
      {(p) => (
        <input
          {...p}
          type="number"
          inputMode="decimal"
          min={lo}
          max={r.max}
          step={r.step}
          disabled={disabled}
          value={Number.isFinite(value) ? value : ""}
          onChange={(e) => onChange(e.target.value === "" ? Number.NaN : Number(e.target.value))}
        />
      )}
    </Field>
  );
}

export function SettingsPanel() {
  const { state, send } = useApp();
  const server = state.settings?.settings ?? null;
  const [draft, setDraft] = useState<Settings | null>(server ? clone(server) : null);
  const [dirty, setDirty] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [saveStatus, setSaveStatus] = useState("");
  const [testText, setTestText] = useState("Hello, this is my voice.");

  // Follow backend updates while the caregiver has no unsaved edits.
  useEffect(() => {
    if (server && !dirty) setDraft(clone(server));
  }, [server, dirty]);

  const errors = useMemo(() => (draft ? validateSettings(draft) : {}), [draft]);
  const hasErrors = Object.keys(errors).length > 0;

  if (!draft || !server) return <p className="muted">Waiting for settings from the backend…</p>;

  const update = <S extends keyof Settings, K extends keyof Settings[S]>(section: S, key: K, value: Settings[S][K]) => {
    setDraft((d) => (d ? { ...d, [section]: { ...d[section], [key]: value } } : d));
    setDirty(true);
    setSaveStatus("");
  };

  const shownErr = (k: string) => (submitted || dirty ? errors[k] : undefined);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitted(true);
    if (hasErrors) {
      setSaveStatus("Fix the highlighted values first.");
      return;
    }
    const patch = diffSettings(server, draft);
    if (Object.keys(patch).length === 0) {
      setDirty(false);
      setSaveStatus("No changes to save.");
      return;
    }
    setSaveStatus("Saving…");
    const r = await send("settings_update", { patch });
    if (r.ok) {
      setDirty(false);
      setSubmitted(false);
      setSaveStatus("Saved.");
    } else {
      setSaveStatus(`Not saved: ${r.error ?? "unknown error"}`);
    }
  };

  const sc = draft.scanning;
  const autoOn = sc.auto_advance !== false; // missing (older backend) is treated as the default, true
  return (
    <section className="cg-panel">
      <PanelHeader title="Settings" />
      <form className="cg-form cg-form--settings" onSubmit={save} noValidate aria-label="Settings">
        <fieldset>
          <legend>Highlight movement (sent to the FPGA)</legend>
          <p className="field__hint">
            The user moves the highlight with the board buttons (BTNU previous, BTND next). Auto-advance is an optional, slow extra that
            moves the highlight by itself.
          </p>
          <Toggle
            label="Auto-advance the highlight"
            checked={autoOn}
            onChange={(v) => update("scanning", "auto_advance", v)}
            hint="Off: the highlight moves only when a board button is pressed."
          />
          {!autoOn && (
            <p className="callout" data-testid="auto-advance-off-note">
              Auto-advance is off, so the timing fields below are not used. The highlight stays where it is until the user presses a board button.
            </p>
          )}
          <div className="cg-form__grid">
            <NumberField
              label="Auto-advance time (ms)"
              rangeKey="scan_period_ms"
              value={sc.scan_period_ms}
              onChange={(v) => update("scanning", "scan_period_ms", v)}
              error={shownErr("scan_period_ms")}
              hint="How long each option stays highlighted before moving on."
              disabled={!autoOn}
              showSeconds
            />
            <NumberField
              label="First-position time (ms)"
              rangeKey="first_item_dwell_ms"
              value={sc.first_item_dwell_ms}
              onChange={(v) => update("scanning", "first_item_dwell_ms", v)}
              error={shownErr("first_item_dwell_ms")}
              hint="Time on the first option of a row or page."
              disabled={!autoOn}
              showSeconds
            />
            <NumberField label="Maximum loops" rangeKey="max_loops" value={sc.max_loops} onChange={(v) => update("scanning", "max_loops", v)} error={shownErr("max_loops")} hint="Full passes before stepping out." />
          </div>
        </fieldset>
        <fieldset>
          <legend>External switch timing (sent to the FPGA)</legend>
          <div className="cg-form__grid">
            <NumberField label="Accept time (ms)" rangeKey="accept_ms" value={sc.accept_ms} onChange={(v) => update("scanning", "accept_ms", v)} error={shownErr("accept_ms")} hint="Shorter presses are ignored." />
            <NumberField label="Long press (ms)" rangeKey="long_press_ms" value={sc.long_press_ms} onChange={(v) => update("scanning", "long_press_ms", v)} error={shownErr("long_press_ms")} hint="Hold this long to go back." />
            <NumberField
              label="Very long press (ms)"
              rangeKey="very_long_press_ms"
              min={Number.isFinite(sc.long_press_ms) ? sc.long_press_ms + VERY_LONG_MIN_GAP_MS : undefined}
              value={sc.very_long_press_ms}
              onChange={(v) => update("scanning", "very_long_press_ms", v)}
              error={shownErr("very_long_press_ms")}
              hint="Hold this long for emergency."
            />
          </div>
        </fieldset>
        <fieldset>
          <legend>Selection</legend>
          <Toggle label="Ask before speaking a phrase (confirm page)" checked={draft.selection.confirm_before_speak} onChange={(v) => update("selection", "confirm_before_speak", v)} />
          <Toggle label="Return to the sentence after choosing a word" checked={draft.selection.return_to_builder_after_word} onChange={(v) => update("selection", "return_to_builder_after_word", v)} />
          <Toggle
            label="Show word suggestions (optional helper)"
            checked={draft.selection.show_suggestions !== false}
            onChange={(v) => update("selection", "show_suggestions", v)}
            hint="Suggested next words appear on the board as an extra row. They are never added or spoken automatically. Turn off for a simpler board."
          />
        </fieldset>
        <fieldset>
          <legend>Voice</legend>
          <Toggle label="Voice enabled" checked={draft.voice.enabled} onChange={(v) => update("voice", "enabled", v)} />
          <div className="cg-form__grid">
            <NumberField label="Speech rate (words per minute)" rangeKey="voice_rate" value={draft.voice.rate} onChange={(v) => update("voice", "rate", v)} error={shownErr("voice_rate")} />
            <NumberField label="Volume (0–1)" rangeKey="voice_volume" value={draft.voice.volume} onChange={(v) => update("voice", "volume", v)} error={shownErr("voice_volume")} />
          </div>
        </fieldset>
        <fieldset>
          <legend>Display</legend>
          <div className="cg-form__grid">
            <Field label="Theme">
              {(p) => (
                <select {...p} value={draft.visual.theme} onChange={(e) => update("visual", "theme", e.target.value as Settings["visual"]["theme"])}>
                  <option value="dark-high-contrast">Dark, high contrast</option>
                  <option value="light-high-contrast">Light, high contrast</option>
                </select>
              )}
            </Field>
            <NumberField label="Text size (×)" rangeKey="font_scale" value={draft.visual.font_scale} onChange={(v) => update("visual", "font_scale", v)} error={shownErr("font_scale")} />
          </div>
          <Toggle label="Show icons on tiles" checked={draft.visual.show_icons} onChange={(v) => update("visual", "show_icons", v)} />
        </fieldset>
        <fieldset>
          <legend>Emergency</legend>
          <Toggle
            label="Speak “I need help now” when emergency is held"
            checked={draft.emergency.hold_speaks}
            onChange={(v) => update("emergency", "hold_speaks", v)}
          />
        </fieldset>
        <div className="cg-form__actions cg-form__actions--sticky">
          <button type="submit" className="btn btn--primary" disabled={!dirty}>
            Save settings
          </button>
          <button
            type="button"
            className="btn btn--ghost"
            disabled={!dirty}
            onClick={() => {
              setDraft(clone(server));
              setDirty(false);
              setSubmitted(false);
              setSaveStatus("Changes discarded.");
            }}
          >
            Discard changes
          </button>
          <span role="status" className="muted" data-testid="settings-status">
            {saveStatus}
          </span>
        </div>
      </form>

      <form
        className="cg-form cg-form--inline"
        aria-label="Test the voice"
        onSubmit={(e) => {
          e.preventDefault();
          void send("speak_test", testText.trim() ? { text: testText.trim() } : {});
        }}
      >
        <Field label="Test sentence" hint="Uses the saved voice settings.">
          {(p) => <input {...p} type="text" value={testText} onChange={(e) => setTestText(e.target.value)} />}
        </Field>
        <button type="submit" className="btn">
          <span aria-hidden="true">🔊</span> Test voice
        </button>
      </form>
    </section>
  );
}
