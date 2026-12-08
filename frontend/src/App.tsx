import { useCallback, useEffect, useState } from "react";
import { useApp } from "./api/AppContext";
import { DEFAULT_WS_URL } from "./api/types";
import { EmergencyView } from "./components/EmergencyView";
import { Notices } from "./components/Notices";
import { SimControls } from "./components/SimControls";
import { ConnectionStatus, ConnectionWarning, SimulationBanner } from "./components/StatusIndicators";
import { useSimInput } from "./components/useSimSwitch";
import { CaregiverScreen } from "./screens/CaregiverScreen";
import { CommunicationScreen } from "./screens/CommunicationScreen";

export type Route = "communicate" | "caregiver";

function routeFromHash(): Route {
  return typeof window !== "undefined" && window.location.hash.startsWith("#/caregiver") ? "caregiver" : "communicate";
}

function loadTileClick(): boolean {
  try {
    return localStorage.getItem("intellicomm.simTileClick") === "1";
  } catch {
    return false;
  }
}

export function App({ url = DEFAULT_WS_URL }: { url?: string }) {
  const { state, send } = useApp();
  const [route, setRoute] = useState<Route>(routeFromHash);
  const [tileClick, setTileClickState] = useState<boolean>(loadTileClick);

  useEffect(() => {
    const onHash = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const setTileClick = useCallback((on: boolean) => {
    setTileClickState(on);
    try {
      localStorage.setItem("intellicomm.simTileClick", on ? "1" : "0");
    } catch {
      /* private mode */
    }
  }, []);

  // Theme and text size come from the profile (settings.visual).
  const visual = state.settings?.settings.visual;
  useEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = visual?.theme ?? "dark-high-contrast";
    const scale = visual && Number.isFinite(visual.font_scale) ? Math.min(2, Math.max(1, visual.font_scale)) : 1.25;
    root.style.setProperty("--font-scale", String(scale));
  }, [visual]);

  const isSim = state.status?.mode === "simulation";
  const emergencyActive = state.emergency.active;
  const commVisible = route === "communicate" || emergencyActive;

  // Simulation keyboard input (Space switch + board-button keys), only while the user's view is shown.
  useSimInput(isSim && commVisible && state.connection === "open", send);

  const go = (r: Route) => {
    window.location.hash = r === "caregiver" ? "#/caregiver" : "#/";
    setRoute(r);
  };

  const onSelect = isSim && tileClick ? (index: number) => void send("sim_select", { index }) : undefined;

  return (
    <div className={`app ${isSim ? "is-sim" : ""} ${emergencyActive ? "is-emergency" : ""}`}>
      <a href="#main" className="skip-link">
        Skip to main content
      </a>
      <header className="topbar">
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">
            IC
          </span>
          <span className="brand__name">
            IntelliComm <span className="brand__ver">2.0</span>
          </span>
        </div>
        <nav className="topnav" aria-label="Views">
          <a
            href="#/"
            className={`topnav__link ${route === "communicate" ? "is-on" : ""}`}
            aria-current={route === "communicate" ? "page" : undefined}
            onClick={(e) => {
              e.preventDefault();
              go("communicate");
            }}
          >
            Communicate
          </a>
          <a
            href="#/caregiver"
            className={`topnav__link ${route === "caregiver" ? "is-on" : ""}`}
            aria-current={route === "caregiver" ? "page" : undefined}
            onClick={(e) => {
              e.preventDefault();
              go("caregiver");
            }}
          >
            Caregiver
          </a>
        </nav>
        <ConnectionStatus connection={state.connection} status={state.status} />
      </header>
      <SimulationBanner status={state.status} />
      <ConnectionWarning connection={state.connection} status={state.status} url={url} />
      <Notices />
      <main id="main" className="main" tabIndex={-1}>
        {emergencyActive ? (
          <EmergencyView
            source={state.emergency.source}
            page={state.page}
            cursor={state.cursor}
            showIcons={state.settings?.settings.visual.show_icons ?? true}
            onSelect={onSelect}
            send={send}
            simControls={isSim ? <SimControls tileClick={tileClick} onTileClick={setTileClick} send={send} /> : null}
          />
        ) : route === "communicate" ? (
          <CommunicationScreen tileClick={tileClick} onTileClick={setTileClick} />
        ) : (
          <CaregiverScreen url={url} />
        )}
      </main>
    </div>
  );
}
