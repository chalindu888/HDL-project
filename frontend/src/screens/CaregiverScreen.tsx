import { useState } from "react";
import { CategoriesPanel } from "./caregiver/CategoriesPanel";
import { HistoryPanel } from "./caregiver/HistoryPanel";
import { ProfilePanel } from "./caregiver/ProfilePanel";
import { SavedPhrasesPanel } from "./caregiver/SavedPhrasesPanel";
import { SettingsPanel } from "./caregiver/SettingsPanel";
import { StatusPanel } from "./caregiver/StatusPanel";
import { VocabularyPanel } from "./caregiver/VocabularyPanel";

export const CAREGIVER_TABS = [
  { id: "history", label: "History" },
  { id: "saved", label: "Saved phrases" },
  { id: "vocabulary", label: "Vocabulary" },
  { id: "categories", label: "Categories" },
  { id: "settings", label: "Settings" },
  { id: "profile", label: "Profile & consent" },
  { id: "status", label: "Connection" },
] as const;

export type CaregiverTab = (typeof CAREGIVER_TABS)[number]["id"];

/** Caregiver tools: operated with a mouse and keyboard, separate from the user's scanning view. */
export function CaregiverScreen({ url, initialTab = "history" }: { url: string; initialTab?: CaregiverTab }) {
  const [tab, setTab] = useState<CaregiverTab>(initialTab);

  const onKey = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft" && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    const i = CAREGIVER_TABS.findIndex((t) => t.id === tab);
    const n = CAREGIVER_TABS.length;
    const next = e.key === "Home" ? 0 : e.key === "End" ? n - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + n) % n;
    setTab(CAREGIVER_TABS[next].id);
    document.getElementById(`cg-tab-${CAREGIVER_TABS[next].id}`)?.focus();
  };

  return (
    <div className="caregiver">
      <div className="cg-intro">
        <h1 className="cg-intro__title">Caregiver tools</h1>
        <p className="muted">Changes are sent to the backend and saved in the active profile. The user’s board updates automatically.</p>
      </div>
      <div className="cg-tabs" role="tablist" aria-label="Caregiver sections" onKeyDown={onKey}>
        {CAREGIVER_TABS.map((t) => (
          <button
            key={t.id}
            id={`cg-tab-${t.id}`}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            aria-controls={`cg-panel-${t.id}`}
            tabIndex={tab === t.id ? 0 : -1}
            className={`cg-tab ${tab === t.id ? "is-on" : ""}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`cg-panel-${tab}`} aria-labelledby={`cg-tab-${tab}`} className="cg-tabpanel">
        {tab === "history" && <HistoryPanel />}
        {tab === "saved" && <SavedPhrasesPanel />}
        {tab === "vocabulary" && <VocabularyPanel />}
        {tab === "categories" && <CategoriesPanel />}
        {tab === "settings" && <SettingsPanel />}
        {tab === "profile" && <ProfilePanel />}
        {tab === "status" && <StatusPanel url={url} />}
      </div>
    </div>
  );
}
