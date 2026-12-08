import { useState } from "react";
import { useApp } from "../../api/AppContext";
import { categoryLabel, ConfirmButton, Field, PanelHeader, sortByOrder } from "./ui";

export function SavedPhrasesPanel() {
  const { state, send } = useApp();
  const saved = state.vocabulary?.saved ?? [];
  const cats = sortByOrder(state.vocabulary?.categories ?? [], state.settings?.category_order);
  const [text, setText] = useState("");
  const [category, setCategory] = useState("");
  const [error, setError] = useState<string | undefined>();
  const sentence = state.sentence;
  const hasSentence = !!sentence && sentence.tokens.length > 0;

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t) {
      setError("Type the phrase first.");
      return;
    }
    if (t.length > 200) {
      setError("Keep phrases under 200 characters.");
      return;
    }
    setError(undefined);
    const r = await send("phrase_add", category ? { text: t, category } : { text: t });
    if (r.ok) setText("");
  };

  return (
    <section className="cg-panel">
      <PanelHeader title="Saved phrases">
        <button type="button" className="btn" disabled={!hasSentence} onClick={() => void send("phrase_save_current", {})}>
          Save current sentence
        </button>
      </PanelHeader>
      {hasSentence && (
        <p className="muted">
          Current sentence: <strong>{sentence!.display_text}</strong>
        </p>
      )}

      <form className="cg-form cg-form--inline" onSubmit={add} aria-label="Add a saved phrase">
        <Field label="New phrase" error={error} hint="Typed by the caregiver. It is stored as a saved phrase.">
          {(p) => <input {...p} type="text" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" />}
        </Field>
        <Field label="Category (optional)">
          {(p) => (
            <select {...p} value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">Saved phrases</option>
              {cats.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <button type="submit" className="btn btn--primary">
          Add phrase
        </button>
      </form>

      {saved.length === 0 ? (
        <p className="muted">No saved phrases yet.</p>
      ) : (
        <ul className="cg-list" aria-label="Saved phrases">
          {saved.map((p) => (
            <li key={p.id} className="cg-row">
              <span className="cg-row__main">
                {p.icon && <span aria-hidden="true">{p.icon} </span>}
                {p.text}
              </span>
              <span className="cg-row__meta">{categoryLabel(cats, p.category)}</span>
              <ConfirmButton label="Delete" confirmLabel={`Delete “${p.text.slice(0, 30)}”`} onConfirm={() => void send("phrase_delete", { id: p.id })} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
