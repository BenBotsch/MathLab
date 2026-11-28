import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";
import { applyPreference, installTokens, loadPreference } from "./theme/theme";

installTokens(document);
applyPreference(loadPreference(), document.documentElement);

const root = document.getElementById("root");
if (root === null) throw new Error("missing #root element");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
