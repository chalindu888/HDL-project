import { useState } from "react";
import { useApp } from "../../api/AppContext";
import { Field, PanelHeader, Toggle } from "./ui";

export function ProfilePanel() {
  const { state, send } = useApp();
  const consent = state.settings?.consent;
  const profiles = state.profiles;
  const [name, setName] = useState("");
  const [copyFrom, setCopyFrom] = useState("");
  const [error, setError] = useState<string | undefined>();

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError("Enter a name for the new profile.");
      return;
    }
    setError(undefined);
    const r = await send("profile_create", copyFrom ? { display_name: name.trim(), copy_from: copyFrom } : { display_name: name.trim() });
    if (r.ok) setName("");
  };

  return (
    <section className="cg-panel">
      <PanelHeader title="Profile and consent" />

      <fieldset className="cg-fieldset">
        <legend>Consent</legend>
        {consent ? (
          <>
            <Toggle
              label="Store spoken sentences in history"
              checked={consent.store_history}
              onChange={(v) => void send("consent_update", { store_history: v })}
              hint="History stays on this laptop."
            />
            <Toggle
              label="Learn from history to improve suggestions"
              checked={consent.learn_from_history}
              onChange={(v) => void send("consent_update", { learn_from_history: v })}
              hint="Off by default. Updates personal word counts only when sentences are spoken."
            />
          </>
        ) : (
          <p className="muted">Waiting for settings…</p>
        )}
      </fieldset>

      <fieldset className="cg-fieldset">
        <legend>Profiles</legend>
        {profiles ? (
          <ul className="cg-list" aria-label="Profiles">
            {profiles.profiles.map((p) => {
              const active = p.id === profiles.active;
              return (
                <li key={p.id} className={`cg-row ${active ? "is-active" : ""}`}>
                  <span className="cg-row__main">
                    {p.display_name}
                    {active && <span className="tag">active</span>}
                  </span>
                  <span className="cg-row__meta">{p.id}</span>
                  <button
                    type="button"
                    className="btn btn--small"
                    disabled={active}
                    onClick={() => void send("profile_select", { id: p.id })}
                    aria-label={active ? `${p.display_name} is in use` : `Use profile ${p.display_name}`}
                  >
                    {active ? "In use" : "Use this profile"}
                  </button>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="muted">Waiting for profiles…</p>
        )}
        <form className="cg-form cg-form--inline" onSubmit={create} aria-label="Create a profile">
          <Field label="New profile name" error={error}>
            {(p) => <input {...p} type="text" value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" />}
          </Field>
          <Field label="Copy settings from (optional)">
            {(p) => (
              <select {...p} value={copyFrom} onChange={(e) => setCopyFrom(e.target.value)}>
                <option value="">Start fresh</option>
                {profiles?.profiles.map((pr) => (
                  <option key={pr.id} value={pr.id}>
                    {pr.display_name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <button type="submit" className="btn btn--primary">
            Create profile
          </button>
        </form>
      </fieldset>
    </section>
  );
}
