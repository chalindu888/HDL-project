import type { SuggestionsEvent } from "../api/types";

function ScoreBar({ score }: { score: number }) {
  const pct = Math.round(Math.max(0, Math.min(1, score)) * 100);
  return (
    <span className="score" role="img" aria-label={`strength ${pct} percent`}>
      <span className="score__fill" style={{ width: `${pct}%` }} />
    </span>
  );
}

/**
 * Display-only view of the latest `suggestions` event.
 * Predictions are never inserted or spoken from here; the user selects them on the board by scanning.
 * This component intentionally renders no buttons and has no event handlers.
 */
export function SuggestionsPanel({ suggestions }: { suggestions: SuggestionsEvent | null }) {
  const words = suggestions?.words ?? [];
  const phrases = suggestions?.phrases ?? [];
  return (
    <section className="panel panel--suggestions" aria-labelledby="sugg-heading" data-testid="suggestions-panel">
      <h2 id="sugg-heading" className="panel__title">
        Suggestions
      </h2>
      {words.length === 0 && phrases.length === 0 ? (
        <p className="muted">No suggestions right now.</p>
      ) : (
        <>
          {words.length > 0 && (
            <ul className="sugg-list" aria-label="Next word suggestions">
              {words.map((w) => (
                <li key={w.id} className="sugg">
                  <span className="sugg__text">{w.text}</span>
                  <ScoreBar score={w.score} />
                </li>
              ))}
            </ul>
          )}
          {phrases.length > 0 && (
            <ul className="sugg-list sugg-list--phrases" aria-label="Phrase completions">
              {phrases.map((p) => (
                <li key={p.id} className="sugg sugg--phrase">
                  <span className="sugg__text">{p.text}</span>
                  <ScoreBar score={p.score} />
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <p className="panel__foot">
        Shown only — choose a suggestion by scanning to it.
        {suggestions?.model && (
          <>
            {" "}
            Model: {suggestions.model.name}
            {suggestions.model.synthetic ? " (trained on synthetic data)" : ""}.
          </>
        )}
      </p>
    </section>
  );
}
