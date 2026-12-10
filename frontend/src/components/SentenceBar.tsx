import type { SentenceEvent } from "../api/types";

/** Always-visible sentence bar: display_text large, token chips, undo availability. */
export function SentenceBar({ sentence }: { sentence: SentenceEvent | null }) {
  const tokens = sentence?.tokens ?? [];
  const empty = tokens.length === 0;
  return (
    <section className="sentence" aria-labelledby="sentence-heading">
      <h2 id="sentence-heading" className="sr-only">
        Sentence
      </h2>
      <div className="sentence__text" aria-live="polite" aria-atomic="true" data-testid="sentence-text">
        {empty ? <span className="sentence__placeholder">Your sentence will appear here</span> : sentence!.display_text}
      </div>
      <div className="sentence__meta">
        <ol className="sentence__chips" aria-label="Words in the sentence">
          {tokens.map((t, i) => (
            <li key={`${t.id}-${i}`} className={`chip${t.id.startsWith("u.") ? " chip--personal" : ""}`}>
              {t.text}
            </li>
          ))}
        </ol>
        <span
          className={`sentence__undo ${sentence?.can_undo ? "is-on" : "is-off"}`}
          data-testid="undo-indicator"
        >
          <span aria-hidden="true">↶</span> {sentence?.can_undo ? "Undo available" : "Nothing to undo"}
        </span>
      </div>
    </section>
  );
}
