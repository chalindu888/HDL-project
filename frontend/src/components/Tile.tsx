import { memo } from "react";
import type { PageItem } from "../api/types";

/** UI glyphs for the fixed action set (contract §5). These are UI chrome, not vocabulary. */
const ACTION_GLYPHS: Record<string, string> = {
  "act.back": "←",
  "act.home": "⌂",
  "act.builder": "✎",
  "act.saved": "★",
  "act.history": "↺",
  "act.emergency": "!",
  "act.speak": "🔊",
  "act.undo": "↶",
  "act.delete_word": "⌫",
  "act.clear": "✕",
  "act.save_phrase": "☆",
  "act.confirm_speak": "🔊",
  "act.add_to_sentence": "+",
  "act.cancel": "✕",
  "act.emergency_clear": "✓",
};

const KIND_LABEL: Record<PageItem["kind"], string> = {
  word: "Word",
  phrase: "Phrase",
  category: "Category",
  word_group: "Word group",
  action: "Action",
  prediction: "Suggestion",
  phrase_prediction: "Phrase suggestion",
};

export function actionTone(refId: string): string {
  if (refId === "act.emergency") return "danger";
  if (refId === "act.speak" || refId === "act.confirm_speak") return "speak";
  if (refId === "act.emergency_clear") return "ok";
  return "neutral";
}

export interface TileProps {
  item: PageItem;
  highlighted: boolean;
  inActiveGroup: boolean;
  showIcons: boolean;
  /** Only provided in simulation + mouse input mode. */
  onSelect?: (index: number) => void;
}

function TileInner({ item, highlighted, inActiveGroup, showIcons, onSelect }: TileProps) {
  const glyph = item.kind === "action" ? item.icon || ACTION_GLYPHS[item.ref_id] || "•" : item.icon;
  const isPrediction = item.kind === "prediction" || item.kind === "phrase_prediction";
  const score = typeof item.score === "number" ? Math.max(0, Math.min(1, item.score)) : null;
  const classes = [
    "tile",
    `tile--${item.kind}`,
    item.kind === "action" ? `tile--tone-${actionTone(item.ref_id)}` : "",
    highlighted ? "is-scan" : "",
    inActiveGroup ? "in-active-group" : "",
    onSelect ? "is-clickable" : "",
  ]
    .filter(Boolean)
    .join(" ");

  const style = item.color ? ({ "--accent": item.color } as React.CSSProperties) : undefined;

  const body = (
    <>
      <span className="tile__marker" aria-hidden="true">
        ▶
      </span>
      {(isPrediction || item.kind === "category" || item.kind === "word_group") && (
        <span className="tile__kind">{KIND_LABEL[item.kind]}</span>
      )}
      {showIcons && glyph ? (
        <span className="tile__icon" aria-hidden="true">
          {glyph}
        </span>
      ) : null}
      <span className="tile__label">{item.label}</span>
      {isPrediction && score !== null && (
        <span className="tile__score" aria-label={`Suggestion strength ${Math.round(score * 100)} percent`}>
          <span className="tile__score-fill" style={{ width: `${Math.round(score * 100)}%` }} />
        </span>
      )}
      {(item.kind === "category" || item.kind === "word_group") && (
        <span className="tile__chevron" aria-hidden="true">
          ›
        </span>
      )}
    </>
  );

  const common = {
    className: classes,
    style,
    "data-index": item.index,
    "data-kind": item.kind,
    "data-highlighted": highlighted ? "true" : "false",
    "aria-current": highlighted ? ("true" as const) : undefined,
  };

  if (onSelect) {
    return (
      <button type="button" {...common} onClick={() => onSelect(item.index)} aria-label={`${item.label}, ${KIND_LABEL[item.kind]}`}>
        {body}
      </button>
    );
  }
  return (
    <div {...common}>
      {body}
      <span className="sr-only">{highlighted ? " (highlighted)" : ""}</span>
    </div>
  );
}

export const Tile = memo(TileInner);
