import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { AppProvider } from "./api/AppContext";
import { DEFAULT_WS_URL } from "./api/types";
import "./styles/tokens.css";
import "./styles/app.css";

function wsUrl(): string {
  const q = new URLSearchParams(window.location.search).get("ws");
  return q && /^wss?:\/\//.test(q) ? q : DEFAULT_WS_URL;
}

const url = wsUrl();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AppProvider url={url}>
      <App url={url} />
    </AppProvider>
  </StrictMode>,
);
