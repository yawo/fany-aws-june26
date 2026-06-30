import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles.css";
import { applyTheme, type Theme } from "./lib/bff";

// ponytail: apply stored theme before first paint to avoid flash
let stored: Theme | null = null;
try { stored = localStorage.getItem("fany.theme") as Theme | null; } catch { /* private mode */ }
applyTheme(stored ?? "system");

const root = document.getElementById("root");
if (!root) throw new Error("missing #root");

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
