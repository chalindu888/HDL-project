import { useApp } from "../../api/AppContext";
import { FPGA_PROTOCOL_VERSION } from "../../api/types";
import { PanelHeader } from "./ui";

function yesNo(v: boolean | undefined) {
  return v === undefined ? "—" : v ? "Yes" : "No";
}

/** Hardware connection details for the caregiver / technician. */
export function StatusPanel({ url }: { url: string }) {
  const { state, send } = useApp();
  const s = state.status;
  const rows: [string, string][] = [
    ["Backend address", url],
    ["Backend connection", state.connection],
    ["Mode", s ? (s.mode === "simulation" ? "Simulation (mock FPGA in the backend)" : "Hardware (FPGA scans)") : "—"],
    ["FPGA connected", yesNo(s?.fpga_connected)],
    ["Serial port", s?.port ?? "—"],
    ["FPGA host mode", yesNo(s?.fpga_host_mode)],
    ["FPGA protocol version", s?.protocol_version != null ? `${s.protocol_version} (this app needs ${FPGA_PROTOCOL_VERSION})` : "—"],
    ["Auto-advance", state.settings ? (state.settings.settings.scanning.auto_advance === false ? "Off (buttons only)" : `Every ${state.settings.settings.scanning.scan_period_ms} ms`) : "—"],
    ["Speech available", yesNo(s?.speech_available)],
    ["Speech enabled", yesNo(s?.speech_enabled)],
    ["Scanning paused", yesNo(s?.paused)],
    ["Emergency active", yesNo(state.emergency.active)],
    ["Active profile", s?.profile_id ?? "—"],
    ["Current page", state.page ? `${state.page.page_id} (token ${state.page.token})` : "—"],
  ];
  return (
    <section className="cg-panel">
      <PanelHeader title="Connection status">
        <button type="button" className="btn" onClick={() => void send("get_state", {})} disabled={state.connection !== "open"}>
          Refresh state
        </button>
      </PanelHeader>
      <dl className="kv">
        {rows.map(([k, v]) => (
          <div key={k} className="kv__row">
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      {state.lastError && (
        <p className="callout callout--error">
          Last backend error: <strong>{state.lastError.code}</strong> — {state.lastError.message}
        </p>
      )}
    </section>
  );
}
