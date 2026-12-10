import { useEffect, useMemo, useRef } from "react";
import { getHighlight, groupOfItem } from "../api/store";
import type { CursorEvent, PageEvent, PageGroup } from "../api/types";
import { Tile } from "./Tile";

export interface PageViewProps {
  page: PageEvent;
  cursor: CursorEvent | null;
  showIcons: boolean;
  /** Simulation + mouse mode only: clicking a tile sends sim_select. */
  onSelect?: (index: number) => void;
}

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
}

/**
 * Generic page renderer. Renders `page.groups` as rows and their items as tiles.
 * The highlight is derived ONLY from the latest `cursor` event whose token matches the page.
 * There is deliberately no timer here.
 */
export function PageView({ page, cursor, showIcons, onSelect }: PageViewProps) {
  const { groupIndex, itemIndex } = getHighlight(page, cursor);

  // A page with no groups (or a flat page) is rendered as one implicit row.
  const groups: PageGroup[] = useMemo(
    () => (page.groups.length > 0 ? page.groups : [{ label: "", start: 0, length: page.items.length }]),
    [page.groups, page.items.length],
  );
  const implicit = page.groups.length === 0;

  const activeGroup =
    groupIndex !== null ? groupIndex : itemIndex !== null ? (implicit ? 0 : groupOfItem(page, itemIndex)) : -1;

  const groupRefs = useRef<(HTMLElement | null)[]>([]);
  useEffect(() => {
    if (activeGroup < 0) return;
    const el = groupRefs.current[activeGroup];
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "nearest", behavior: prefersReducedMotion() ? "auto" : "smooth" });
    }
  }, [activeGroup, page.token]);

  const groupLevel = groupIndex !== null;

  return (
    <div className={`page page--${page.kind}`} data-page-id={page.page_id} data-token={page.token}>
      {groups.map((g, gi) => {
        const items = page.items.slice(g.start, g.start + g.length);
        const isActive = gi === activeGroup;
        const isScanGroup = groupLevel && gi === groupIndex;
        const headingId = `grp-${page.token}-${gi}`;
        return (
          <section
            key={`${page.token}-${gi}`}
            ref={(el) => {
              groupRefs.current[gi] = el;
            }}
            className={["group", isScanGroup ? "is-scan" : "", isActive ? "is-active" : ""].filter(Boolean).join(" ")}
            aria-labelledby={g.label ? headingId : undefined}
            aria-label={g.label ? undefined : "Choices"}
            data-group-index={gi}
            data-highlighted={isScanGroup ? "true" : "false"}
            aria-current={isScanGroup ? "true" : undefined}
          >
            {g.label && (
              <h3 className="group__label" id={headingId}>
                <span className="group__marker" aria-hidden="true">
                  ▶
                </span>
                {g.label}
                {isScanGroup && <span className="sr-only"> (highlighted)</span>}
              </h3>
            )}
            <div className="group__grid" role="list">
              {items.map((item) => (
                <div role="listitem" className="tile-slot" key={item.index}>
                  <Tile
                    item={item}
                    highlighted={itemIndex === item.index}
                    inActiveGroup={isScanGroup}
                    showIcons={showIcons}
                    onSelect={onSelect}
                  />
                </div>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
