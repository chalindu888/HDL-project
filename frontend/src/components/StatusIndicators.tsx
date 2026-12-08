import type { ConnectionState } from "../api/client";
import type { StatusEvent } from "../api/types";
import { FPGA_PROTOCOL_VERSION } from "../api/types";

/**
 * Contract §7: in hardware mode the FPGA must report protocol_version 3. `null` means "not known
 * yet" (no heartbeat received) and is not treated as a mismatch.
 */
export function protocolMismatch(status: StatusEvent | null): boolean {
  return !!status && status.mode === "hardware" && status.protocol_version !== null && status.protocol_version !== FPGA_PROTOCOL_VERSION;
}

/** Persistent, unmistakable simulation banner. Shown only when status.mode === "simulation". */
export function SimulationBanner({ status }: { status: StatusEvent | null }) {
  if (status?.mode !== "simulation") return null;
  return (
    <div className="sim-banner" role="note" data-testid="sim-banner">
      <strong>SIMULATION</strong>
      <span> — not real FPGA input. The switch is simulated with the keyboard or mouse.</span>
    </div>
  );
}

function Pill({ tone, label, value }: { tone: "ok" | "warn" | "bad" | "info"; label: string; value: string }) {
  return (
    <span className={`pill pill--${tone}`}>
      <span className="pill__dot" aria-hidden="true" />
      <span className="pill__label">{label}:</span> <span className="pill__value">{value}</span>
    </span>
  );
}

/** Compact hardware connection status (mode, FPGA, port, protocol, speech). */
export function ConnectionStatus({ connection, status }: { connection: ConnectionState; status: StatusEvent | null }) {
  const backend = connection === "open" ? "connected" : connection === "connecting" ? "connecting…" : "offline";
  return (
    <div className="status-pills" aria-label="System status" role="group" data-testid="connection-status">
      <Pill tone={connection === "open" ? "ok" : "bad"} label="Backend" value={backend} />
      {status && (
        <>
          <Pill tone={status.mode === "simulation" ? "warn" : "info"} label="Mode" value={status.mode === "simulation" ? "Simulation" : "Hardware"} />
          <Pill
            tone={status.fpga_connected ? "ok" : "bad"}
            label={status.mode === "simulation" ? "Mock FPGA" : "FPGA"}
            value={`${status.fpga_connected ? "connected" : "disconnected"}${status.port ? ` (${status.port})` : ""}`}
          />
          <Pill
            tone={protocolMismatch(status) ? "bad" : "info"}
            label="Protocol"
            value={status.protocol_version === null ? "—" : `v${status.protocol_version}`}
          />
          <Pill
            tone={status.speech_available && status.speech_enabled ? "ok" : "warn"}
            label="Speech"
            value={!status.speech_available ? "unavailable" : status.speech_enabled ? "on" : "off"}
          />
          {status.paused && <Pill tone="warn" label="Scanning" value="paused" />}
        </>
      )}
    </div>
  );
}

/** Big warning when the backend or the FPGA is not connected. */
export function ConnectionWarning({ connection, status, url }: { connection: ConnectionState; status: StatusEvent | null; url: string }) {
  let msg: string | null = null;
  let detail: string | null = null;
  if (connection !== "open") {
    msg = "Not connected to the IntelliComm backend";
    detail = `Trying to reach ${url}. Retrying automatically. Start the backend, then wait a moment.`;
  } else if (status && !status.fpga_connected) {
    msg = status.mode === "hardware" ? "FPGA disconnected — the switch cannot be used" : "Mock FPGA not running";
    detail = status.mode === "hardware" ? `Check the USB cable${status.port ? ` on ${status.port}` : ""}.` : "Restart the backend with --simulate.";
  } else if (protocolMismatch(status)) {
    msg = `FPGA protocol mismatch: the board reports v${status!.protocol_version}, this app needs v${FPGA_PROTOCOL_VERSION}`;
    detail = "Board buttons and scanning may not work correctly. Program the FPGA with the current IntelliComm bitstream.";
  }
  if (!msg) return null;
  return (
    <div className="conn-warning" role="alert" data-testid="connection-warning">
      <span className="conn-warning__icon" aria-hidden="true">
        ⚠
      </span>
      <div>
        <strong>{msg}</strong>
        {detail && <p>{detail}</p>}
      </div>
    </div>
  );
}
