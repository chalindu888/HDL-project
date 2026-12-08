import type { SpokenEvent, StatusEvent } from "../api/types";

const SOURCE_LABEL: Record<SpokenEvent["source"], string> = {
  sentence: "Sentence",
  phrase: "Phrase",
  saved: "Saved phrase",
  history: "From history",
  emergency: "Emergency",
  legacy: "FPGA standalone message",
  test: "Voice test",
};

/** TTS feedback. The UI never speaks itself; this only shows what the backend spoke. */
export function SpokenFeedback({ spoken, status }: { spoken: SpokenEvent | null; status: StatusEvent | null }) {
  const speechOff = status && (!status.speech_available || !status.speech_enabled);
  return (
    <section className="panel panel--spoken" aria-labelledby="spoken-heading">
      <h2 id="spoken-heading" className="panel__title">
        <span aria-hidden="true">🔊</span> Last spoken
      </h2>
      <div role="status" aria-live="polite" aria-atomic="true" className="spoken__text" data-testid="spoken-text">
        {spoken ? spoken.text : <span className="muted">Nothing spoken yet.</span>}
      </div>
      {spoken && <p className="spoken__source">{SOURCE_LABEL[spoken.source] ?? spoken.source}</p>}
      {speechOff && (
        <p className="spoken__warn">
          {!status!.speech_available ? "Speech output is not available on this laptop." : "Voice is turned off in settings."} Text is shown
          only.
        </p>
      )}
    </section>
  );
}
