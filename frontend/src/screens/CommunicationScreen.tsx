import { useApp } from "../api/AppContext";
import { PageView } from "../components/PageView";
import { SentenceBar } from "../components/SentenceBar";
import { BoardButtonLegend } from "../components/BoardButtons";
import { SimControls } from "../components/SimControls";
import { SpokenFeedback } from "../components/SpokenFeedback";
import { SuggestionsPanel } from "../components/SuggestionsPanel";
import { SwitchFeedback } from "../components/SwitchFeedback";

export function pageShowsSuggestions(pageId: string | undefined): boolean {
  return !!pageId && (pageId === "builder" || pageId.startsWith("words:"));
}

/**
 * The user's communication view. Everything shown comes from backend events:
 * page + cursor (scan highlight), sentence, suggestions, spoken, switch.
 */
export function CommunicationScreen({
  tileClick,
  onTileClick,
}: {
  tileClick: boolean;
  onTileClick: (on: boolean) => void;
}) {
  const { state, send } = useApp();
  const { page, cursor, status, settings } = state;
  const isSim = status?.mode === "simulation";
  const showIcons = settings?.settings.visual.show_icons ?? true;
  const onSelect = isSim && tileClick ? (index: number) => void send("sim_select", { index }) : undefined;
  // Suggestions are an optional helper (contract §7 selection.show_suggestions); missing = on.
  const suggestionsOn = settings?.settings.selection.show_suggestions !== false;
  const isConfirm = page?.page_id === "confirm" || page?.kind === "confirm";

  return (
    <div className="comm">
      <div className="comm__main">
        <SentenceBar sentence={state.sentence} />
        <BoardButtonLegend simulation={isSim} scanning={settings?.settings.scanning ?? null} />
        <section className="board" aria-labelledby="board-title">
          {page ? (
            <>
              <header className="board__head">
                {page.breadcrumb.length > 1 && (
                  <nav aria-label="Where you are" className="crumbs">
                    <ol>
                      {page.breadcrumb.map((b, i) => (
                        <li key={`${b}-${i}`} aria-current={i === page.breadcrumb.length - 1 ? "location" : undefined}>
                          {b}
                        </li>
                      ))}
                    </ol>
                  </nav>
                )}
                <h2 id="board-title" className={isConfirm ? "board__title board__title--confirm" : "board__title"}>
                  {page.title}
                </h2>
                {status?.paused && <p className="board__paused">Paused: buttons are ignored for now. Emergency (BTNR) still works.</p>}
              </header>
              <PageView page={page} cursor={cursor} showIcons={showIcons} onSelect={onSelect} />
            </>
          ) : (
            <div className="board__empty">
              <h2 id="board-title" className="board__title">
                Waiting for the board…
              </h2>
              <p className="muted">The communication board appears as soon as the backend sends a page.</p>
            </div>
          )}
        </section>
      </div>
      <aside className="comm__side" aria-label="Feedback">
        <SpokenFeedback spoken={state.lastSpoken} status={status} />
        {suggestionsOn && pageShowsSuggestions(page?.page_id) && <SuggestionsPanel suggestions={state.suggestions} />}
        <SwitchFeedback lastSwitch={state.lastSwitch} seq={state.switchSeq} scanning={settings?.settings.scanning ?? null} />
        {isSim && <SimControls tileClick={tileClick} onTileClick={onTileClick} send={send} />}
      </aside>
    </div>
  );
}
