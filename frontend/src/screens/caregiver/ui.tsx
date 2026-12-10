import { useId, useState, type ReactNode } from "react";
import type { Category } from "../../api/types";

export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode;
}) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errId = error ? `${id}-err` : undefined;
  const describedBy = [hintId, errId].filter(Boolean).join(" ") || undefined;
  return (
    <div className={`field ${error ? "has-error" : ""}`}>
      <label htmlFor={id} className="field__label">
        {label}
      </label>
      {children({ id, "aria-describedby": describedBy, "aria-invalid": error ? true : undefined })}
      {hint && (
        <p id={hintId} className="field__hint">
          {hint}
        </p>
      )}
      {error && (
        <p id={errId} className="field__error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function Toggle({
  label,
  checked,
  onChange,
  hint,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
  hint?: string;
}) {
  const id = useId();
  return (
    <div className="toggle">
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} aria-describedby={hint ? `${id}-h` : undefined} />
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p id={`${id}-h`} className="field__hint">
          {hint}
        </p>
      )}
    </div>
  );
}

/** A button that asks for a second click before doing something destructive. */
export function ConfirmButton({ label, confirmLabel, onConfirm, disabled }: { label: string; confirmLabel: string; onConfirm: () => void; disabled?: boolean }) {
  const [armed, setArmed] = useState(false);
  if (!armed) {
    return (
      <button type="button" className="btn btn--danger-ghost" onClick={() => setArmed(true)} disabled={disabled}>
        {label}
      </button>
    );
  }
  return (
    <span className="confirm-pair">
      <button
        type="button"
        className="btn btn--danger"
        onClick={() => {
          setArmed(false);
          onConfirm();
        }}
      >
        {confirmLabel}
      </button>
      <button type="button" className="btn btn--ghost" onClick={() => setArmed(false)}>
        Keep
      </button>
    </span>
  );
}

export function categoryLabel(cats: Category[], id: string): string {
  return cats.find((c) => c.id === id)?.label ?? id;
}

/** Categories sorted by the profile order list; unknown ones follow by their `order` field. */
export function sortByOrder(cats: Category[], order: string[] | undefined): Category[] {
  const pos = new Map((order ?? []).map((id, i) => [id, i]));
  return [...cats].sort((a, b) => {
    const pa = pos.has(a.id) ? pos.get(a.id)! : 1000 + a.order;
    const pb = pos.has(b.id) ? pos.get(b.id)! : 1000 + b.order;
    return pa - pb;
  });
}

export function PanelHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="cg-head">
      <h2 className="cg-title">{title}</h2>
      {children && <div className="cg-head__actions">{children}</div>}
    </div>
  );
}
