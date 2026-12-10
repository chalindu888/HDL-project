import { useState } from "react";
import { useApp } from "../../api/AppContext";
import type { Category, CategoryKind } from "../../api/types";
import { Field, PanelHeader, sortByOrder } from "./ui";

function OrderList({ kind, items, title }: { kind: CategoryKind; items: Category[]; title: string }) {
  const { send } = useApp();
  const move = (i: number, dir: -1 | 1) => {
    const j = i + dir;
    if (j < 0 || j >= items.length) return;
    const order = items.map((c) => c.id);
    [order[i], order[j]] = [order[j], order[i]];
    void send("category_reorder", { kind, order });
  };
  return (
    <div className="order-list">
      <h3 className="cg-subtitle">{title}</h3>
      <ol className="cg-list">
        {items.map((c, i) => (
          <li key={c.id} className={`cg-row ${c.hidden ? "is-hidden" : ""}`} style={{ "--accent": c.color } as React.CSSProperties}>
            <span className="cg-row__main">
              <span className="swatch" aria-hidden="true" />
              <span aria-hidden="true">{c.icon} </span>
              {c.label}
              {c.hidden && <span className="tag tag--muted">hidden</span>}
              {c.user_defined && <span className="tag">custom</span>}
            </span>
            <span className="cg-row__actions">
              <button type="button" className="btn btn--small btn--icon" onClick={() => move(i, -1)} disabled={i === 0} aria-label={`Move ${c.label} up`}>
                ↑
              </button>
              <button
                type="button"
                className="btn btn--small btn--icon"
                onClick={() => move(i, 1)}
                disabled={i === items.length - 1}
                aria-label={`Move ${c.label} down`}
              >
                ↓
              </button>
              <button
                type="button"
                className="btn btn--small"
                aria-pressed={c.hidden}
                onClick={() => void send("category_set_hidden", { id: c.id, hidden: !c.hidden })}
                aria-label={`${c.hidden ? "Unhide" : "Hide"} ${c.label}`}
              >
                {c.hidden ? "Unhide" : "Hide"}
              </button>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

const SWATCHES = ["#2563EB", "#DB2777", "#7C3AED", "#0891B2", "#059669", "#D97706", "#EA580C", "#4F46E5"];

function AddCategoryForm() {
  const { send } = useApp();
  const [label, setLabel] = useState("");
  const [kind, setKind] = useState<CategoryKind>("phrases");
  const [icon, setIcon] = useState("");
  const [color, setColor] = useState(SWATCHES[0]);
  const [error, setError] = useState<string | undefined>();
  const [status, setStatus] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!label.trim()) {
      setError("Enter a name for the category.");
      return;
    }
    if (label.trim().length > 30) {
      setError("Keep the name under 30 characters.");
      return;
    }
    setError(undefined);
    const args: { label: string; kind: CategoryKind; icon?: string; color?: string } = { label: label.trim(), kind, color };
    if (icon.trim()) args.icon = icon.trim();
    const r = await send("category_add", args);
    if (r.ok) {
      setStatus(`Added “${args.label}”.`);
      setLabel("");
      setIcon("");
    }
  };

  return (
    <form className="cg-form" onSubmit={submit} aria-label="Add a category">
      <h3 className="cg-subtitle">Add a custom category</h3>
      <div className="cg-form__grid">
        <Field label="Name" error={error}>
          {(p) => <input {...p} type="text" value={label} onChange={(e) => setLabel(e.target.value)} autoComplete="off" />}
        </Field>
        <Field label="Holds">
          {(p) => (
            <select {...p} value={kind} onChange={(e) => setKind(e.target.value as CategoryKind)}>
              <option value="phrases">Phrases (home screen category)</option>
              <option value="words">Words (sentence builder group)</option>
            </select>
          )}
        </Field>
        <Field label="Icon (optional)" hint="One emoji.">
          {(p) => <input {...p} type="text" value={icon} maxLength={8} onChange={(e) => setIcon(e.target.value)} autoComplete="off" />}
        </Field>
        <Field label="Colour">
          {(p) => <input {...p} type="color" value={color} onChange={(e) => setColor(e.target.value.toUpperCase())} />}
        </Field>
      </div>
      <div className="cg-form__actions">
        <button type="submit" className="btn btn--primary">
          Add category
        </button>
        <span role="status" className="muted">
          {status}
        </span>
      </div>
    </form>
  );
}

export function CategoriesPanel() {
  const { state } = useApp();
  const vocab = state.vocabulary;
  if (!vocab) return <p className="muted">Waiting for vocabulary from the backend…</p>;
  const phraseCats = sortByOrder(vocab.categories, state.settings?.category_order);
  const wordGroups = sortByOrder(vocab.word_groups, state.settings?.word_group_order);
  return (
    <section className="cg-panel">
      <PanelHeader title="Categories and word groups" />
      <p className="muted">The order here is the scan order on the board. Hidden categories are skipped while scanning.</p>
      <div className="cg-columns">
        <OrderList kind="phrases" items={phraseCats} title="Phrase categories (home)" />
        <OrderList kind="words" items={wordGroups} title="Word groups (sentence builder)" />
      </div>
      <AddCategoryForm />
    </section>
  );
}
