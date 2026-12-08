import { useApp } from "../../api/AppContext";
import { ConfirmButton, PanelHeader } from "./ui";

function fmt(ts: string): string {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function HistoryPanel() {
  const { state, send } = useApp();
  const entries = state.history;
  const storing = state.settings?.consent.store_history;
  return (
    <section className="cg-panel">
      <PanelHeader title="History">
        <ConfirmButton label="Clear history" confirmLabel="Yes, clear all history" onConfirm={() => void send("history_clear", {})} disabled={entries.length === 0} />
      </PanelHeader>
      {storing === false && <p className="callout">History storage is turned off in Consent. New sentences are not saved.</p>}
      {entries.length === 0 ? (
        <p className="muted">Nothing has been spoken yet.</p>
      ) : (
        <ol className="cg-list" aria-label="Spoken sentences, newest first">
          {entries.map((e) => (
            <li key={e.id} className="cg-row">
              <span className="cg-row__main">{e.text}</span>
              <span className="cg-row__meta">
                {e.source} · <time dateTime={e.ts}>{fmt(e.ts)}</time>
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
