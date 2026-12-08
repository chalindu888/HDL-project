import { useApp } from "../api/AppContext";

/** Caregiver-facing command errors and backend `error` events. Dismissed by hand (no timers). */
export function Notices() {
  const { state, dispatch } = useApp();
  if (state.notices.length === 0) return null;
  return (
    <div className="notices" role="status" aria-live="polite">
      {state.notices.map((n) => (
        <div key={n.id} className={`notice notice--${n.kind}`}>
          <span>{n.text}</span>
          <button type="button" className="btn btn--small btn--ghost" onClick={() => dispatch({ type: "dismiss_notice", id: n.id })}>
            Dismiss
          </button>
        </div>
      ))}
    </div>
  );
}
