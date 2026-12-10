import { useMemo, useState } from "react";
import { useApp } from "../../api/AppContext";
import type { Category, Phrase, Word, WordType } from "../../api/types";
import { WORD_TYPES } from "../../api/types";
import { categoryLabel, ConfirmButton, Field, PanelHeader, sortByOrder, Toggle } from "./ui";

type Mode = "words" | "phrases";

const MAX_ROWS = 120;

export function AddWordForm({ wordGroups }: { wordGroups: Category[] }) {
  const { send } = useApp();
  const [text, setText] = useState("");
  const [speech, setSpeech] = useState("");
  const [category, setCategory] = useState(wordGroups[0]?.id ?? "");
  const [type, setType] = useState<WordType>((wordGroups[0]?.default_type as WordType) ?? "noun");
  const [icon, setIcon] = useState("");
  const [errors, setErrors] = useState<{ text?: string; category?: string }>({});
  const [status, setStatus] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: typeof errors = {};
    if (!text.trim()) errs.text = "Enter the word or short phrase to show.";
    else if (text.trim().length > 40) errs.text = "Keep it under 40 characters so it fits on a tile.";
    if (!category) errs.category = "Choose a word group.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const item: { text: string; speech?: string; type: WordType; category: string; icon?: string } = {
      text: text.trim(),
      type,
      category,
    };
    if (speech.trim()) item.speech = speech.trim();
    if (icon.trim()) item.icon = icon.trim();
    const r = await send("vocab_add", { item });
    if (r.ok) {
      const id = (r.result as { id?: string } | null)?.id;
      setStatus(`Added “${item.text}”${id ? ` (${id})` : ""}.`);
      setText("");
      setSpeech("");
      setIcon("");
    }
  };

  return (
    <form className="cg-form" onSubmit={submit} aria-label="Add a word">
      <h3 className="cg-subtitle">Add a word</h3>
      <div className="cg-form__grid">
        <Field label="Text on tile" error={errors.text}>
          {(p) => <input {...p} type="text" value={text} onChange={(e) => setText(e.target.value)} autoComplete="off" />}
        </Field>
        <Field label="Spoken as (optional)" hint="Leave empty to speak the text.">
          {(p) => <input {...p} type="text" value={speech} onChange={(e) => setSpeech(e.target.value)} autoComplete="off" />}
        </Field>
        <Field label="Word type">
          {(p) => (
            <select {...p} value={type} onChange={(e) => setType(e.target.value as WordType)}>
              {WORD_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Word group" error={errors.category}>
          {(p) => (
            <select
              {...p}
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                const dt = wordGroups.find((g) => g.id === e.target.value)?.default_type;
                if (dt) setType(dt);
              }}
            >
              {wordGroups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Icon (optional)" hint="One emoji.">
          {(p) => <input {...p} type="text" value={icon} onChange={(e) => setIcon(e.target.value)} maxLength={8} autoComplete="off" />}
        </Field>
      </div>
      <div className="cg-form__actions">
        <button type="submit" className="btn btn--primary">
          Add word
        </button>
        <span role="status" className="muted">
          {status}
        </span>
      </div>
    </form>
  );
}

function EditRow({ item, isWord, cats, onDone }: { item: Word | Phrase; isWord: boolean; cats: Category[]; onDone: () => void }) {
  const { send } = useApp();
  const [text, setText] = useState(item.text);
  const [speech, setSpeech] = useState(item.speech);
  const [icon, setIcon] = useState(item.icon);
  const [category, setCategory] = useState(item.category);
  const [type, setType] = useState<WordType>(isWord ? (item as Word).type : "noun");
  const [priority, setPriority] = useState(item.priority);
  const [error, setError] = useState<string | undefined>();

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) {
      setError("Text cannot be empty.");
      return;
    }
    if (!(priority >= 0 && priority <= 100)) {
      setError("Priority must be between 0 and 100.");
      return;
    }
    const changes: Record<string, unknown> = {};
    if (text.trim() !== item.text) changes.text = text.trim();
    if (speech.trim() !== item.speech) changes.speech = speech.trim();
    if (icon !== item.icon) changes.icon = icon;
    if (category !== item.category) changes.category = category;
    if (isWord && type !== (item as Word).type) changes.type = type;
    if (priority !== item.priority) changes.priority = priority;
    if (Object.keys(changes).length === 0) return onDone();
    const r = await send("vocab_update", { id: item.id, changes });
    if (r.ok) onDone();
  };

  return (
    <form className="cg-form cg-form--edit" onSubmit={save} aria-label={`Edit ${item.text}`}>
      <div className="cg-form__grid">
        <Field label="Text" error={error}>
          {(p) => <input {...p} type="text" value={text} onChange={(e) => setText(e.target.value)} />}
        </Field>
        <Field label="Spoken as">
          {(p) => <input {...p} type="text" value={speech} onChange={(e) => setSpeech(e.target.value)} />}
        </Field>
        <Field label="Icon">
          {(p) => <input {...p} type="text" value={icon} maxLength={8} onChange={(e) => setIcon(e.target.value)} />}
        </Field>
        <Field label={isWord ? "Word group" : "Category"}>
          {(p) => (
            <select {...p} value={category} onChange={(e) => setCategory(e.target.value)}>
              {cats.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
              {!cats.some((c) => c.id === item.category) && <option value={item.category}>{item.category}</option>}
            </select>
          )}
        </Field>
        {isWord && (
          <Field label="Word type">
            {(p) => (
              <select {...p} value={type} onChange={(e) => setType(e.target.value as WordType)}>
                {WORD_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            )}
          </Field>
        )}
        <Field label="Priority (0–100)" hint="Higher is shown earlier.">
          {(p) => <input {...p} type="number" min={0} max={100} step={1} value={priority} onChange={(e) => setPriority(Number(e.target.value))} />}
        </Field>
      </div>
      <div className="cg-form__actions">
        <button type="submit" className="btn btn--primary">
          Save changes
        </button>
        <button type="button" className="btn btn--ghost" onClick={onDone}>
          Cancel
        </button>
        <span className="muted">ID {item.id} never changes.</span>
      </div>
    </form>
  );
}

export function VocabularyPanel() {
  const { state, send } = useApp();
  const vocab = state.vocabulary;
  const [mode, setMode] = useState<Mode>("words");
  const [filterCat, setFilterCat] = useState("");
  const [query, setQuery] = useState("");
  const [showHidden, setShowHidden] = useState(true);
  const [editing, setEditing] = useState<string | null>(null);

  const wordGroups = useMemo(() => sortByOrder(vocab?.word_groups ?? [], state.settings?.word_group_order), [vocab, state.settings]);
  const phraseCats = useMemo(() => sortByOrder(vocab?.categories ?? [], state.settings?.category_order), [vocab, state.settings]);
  const cats = mode === "words" ? wordGroups : phraseCats;

  const rows = useMemo(() => {
    const list: (Word | Phrase)[] = mode === "words" ? (vocab?.words ?? []) : (vocab?.phrases ?? []);
    const q = query.trim().toLowerCase();
    return list
      .filter((i) => (!filterCat || i.category === filterCat) && (showHidden || !i.hidden) && (!q || i.text.toLowerCase().includes(q) || i.id.includes(q)))
      .sort((a, b) => Number(b.user_defined) - Number(a.user_defined) || b.priority - a.priority || a.text.localeCompare(b.text));
  }, [vocab, mode, filterCat, query, showHidden]);

  if (!vocab) return <p className="muted">Waiting for vocabulary from the backend…</p>;

  return (
    <section className="cg-panel">
      <PanelHeader title="Vocabulary" />
      <AddWordForm wordGroups={wordGroups} />

      <div className="cg-toolbar" role="group" aria-label="Filter vocabulary">
        <div className="seg" role="radiogroup" aria-label="Show">
          {(["words", "phrases"] as const).map((m) => (
            <button
              key={m}
              type="button"
              role="radio"
              aria-checked={mode === m}
              className={`seg__btn ${mode === m ? "is-on" : ""}`}
              onClick={() => {
                setMode(m);
                setFilterCat("");
                setEditing(null);
              }}
            >
              {m === "words" ? `Words (${vocab.words.length})` : `Phrases (${vocab.phrases.length})`}
            </button>
          ))}
        </div>
        <Field label={mode === "words" ? "Word group" : "Category"}>
          {(p) => (
            <select {...p} value={filterCat} onChange={(e) => setFilterCat(e.target.value)}>
              <option value="">All</option>
              {cats.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Search">
          {(p) => <input {...p} type="search" value={query} onChange={(e) => setQuery(e.target.value)} />}
        </Field>
        <Toggle label="Show hidden items" checked={showHidden} onChange={setShowHidden} />
      </div>

      <p className="muted" role="status">
        {rows.length} {mode}
        {rows.length > MAX_ROWS ? `, showing the first ${MAX_ROWS} — narrow with the filters` : ""}.
      </p>
      <ul className="cg-list" aria-label={mode === "words" ? "Words" : "Phrases"}>
        {rows.slice(0, MAX_ROWS).map((item) =>
          editing === item.id ? (
            <li key={item.id} className="cg-row cg-row--editing">
              <EditRow item={item} isWord={mode === "words"} cats={cats} onDone={() => setEditing(null)} />
            </li>
          ) : (
            <li key={item.id} className={`cg-row ${item.hidden ? "is-hidden" : ""}`}>
              <span className="cg-row__main">
                {item.icon && <span aria-hidden="true">{item.icon} </span>}
                {item.text}
                {item.hidden && <span className="tag tag--muted">hidden</span>}
                {item.user_defined && <span className="tag">personal</span>}
              </span>
              <span className="cg-row__meta">
                {categoryLabel(cats, item.category)}
                {mode === "words" ? ` · ${(item as Word).type}` : ""} · {item.priority}
              </span>
              <span className="cg-row__actions">
                <button type="button" className="btn btn--small" onClick={() => setEditing(item.id)} aria-label={`Edit ${item.text}`}>
                  Edit
                </button>
                <button
                  type="button"
                  className="btn btn--small"
                  aria-pressed={item.hidden}
                  onClick={() => void send("vocab_set_hidden", { id: item.id, hidden: !item.hidden })}
                  aria-label={`${item.hidden ? "Unhide" : "Hide"} ${item.text}`}
                >
                  {item.hidden ? "Unhide" : "Hide"}
                </button>
                {item.user_defined && (
                  <ConfirmButton label="Delete" confirmLabel={`Delete “${item.text}”`} onConfirm={() => void send("vocab_delete", { id: item.id })} />
                )}
              </span>
            </li>
          ),
        )}
      </ul>
    </section>
  );
}
