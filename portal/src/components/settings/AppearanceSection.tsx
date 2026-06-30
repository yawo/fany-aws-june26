import { useState } from "react";
import {
  applyTheme,
  formatDate,
  formatNumber,
  type Appearance,
  type DateFormat,
  type NumberFormat,
  type Theme,
} from "../../lib/bff";

interface Props {
  value: Appearance;
  onSave: (body: Appearance) => Promise<void>;
}

const THEMES: Theme[] = ["light", "dark", "system"];
const DATE_FORMATS: DateFormat[] = ["DD/MM/YYYY", "MM/DD/YYYY"];
const NUMBER_FORMATS: NumberFormat[] = ["european", "us"];

const EXAMPLE_DATE = "2026-06-28T12:00:00Z";
const EXAMPLE_NUMBER = 1234567.89;

export function AppearanceSection({ value, onSave }: Props) {
  const [draft, setDraft] = useState<Appearance>(value);
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof Appearance>(key: K, v: Appearance[K]) => {
    setDraft((d) => ({ ...d, [key]: v }));
    if (key === "theme") applyTheme(v as Theme);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try { await onSave(draft); }
    finally { setSaving(false); }
  };

  return (
    <form onSubmit={submit} className="fany-card" style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <h2 className="fany-section-title">Appearance</h2>

      <fieldset style={{ border: "none", padding: 0, margin: 0 }}>
        <legend className="fany-label" style={{ marginBottom: "0.5rem" }}>Theme</legend>
        <div style={{ display: "flex", gap: "0.75rem" }}>
          {THEMES.map((t) => (
            <label
              key={t}
              style={{
                display: "flex", flexDirection: "column", alignItems: "center", gap: "0.4rem",
                padding: "0.6rem", borderRadius: "var(--radius-md)",
                border: `1px solid ${draft.theme === t ? "var(--border-accent)" : "var(--border-default)"}`,
                background: draft.theme === t ? "var(--bg-accent-subtle)" : "transparent",
                cursor: "pointer", transition: "all var(--transition-fast)", fontSize: "0.75rem", fontWeight: 500,
              }}
            >
              <span
                style={{
                  width: "2rem", height: "2rem", borderRadius: "var(--radius-sm)",
                  border: "1px solid var(--border-default)",
                  background: t === "dark" ? "#1c2033" : t === "light" ? "#ffffff" : "linear-gradient(135deg, #fff 50%, #1c2033 50%)",
                }}
              />
              <input type="radio" name="theme" checked={draft.theme === t} onChange={() => set("theme", t)} className="sr-only" />
              {t[0].toUpperCase() + t.slice(1)}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset style={{ border: "none", padding: 0, margin: 0 }}>
        <legend className="fany-label" style={{ marginBottom: "0.4rem" }}>Date format</legend>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
          {DATE_FORMATS.map((f) => (
            <label key={f} style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.82rem", cursor: "pointer", color: "var(--text-secondary)" }}>
              <input type="radio" name="date_format" checked={draft.date_format === f} onChange={() => set("date_format", f)} style={{ accentColor: "var(--bg-accent)" }} />
              {f} <span style={{ color: "var(--text-tertiary)" }}>(e.g. {formatDate(EXAMPLE_DATE, f)})</span>
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset style={{ border: "none", padding: 0, margin: 0 }}>
        <legend className="fany-label" style={{ marginBottom: "0.4rem" }}>Number format</legend>
        <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
          {NUMBER_FORMATS.map((f) => (
            <label key={f} style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.82rem", cursor: "pointer", color: "var(--text-secondary)" }}>
              <input type="radio" name="number_format" checked={draft.number_format === f} onChange={() => set("number_format", f)} style={{ accentColor: "var(--bg-accent)" }} />
              {f[0].toUpperCase() + f.slice(1)} <span style={{ color: "var(--text-tertiary)" }}>(e.g. {formatNumber(EXAMPLE_NUMBER, f)})</span>
            </label>
          ))}
        </div>
      </fieldset>

      <button type="submit" disabled={saving} className="fany-btn fany-btn--primary" style={{ alignSelf: "flex-start" }}>
        {saving ? "Saving…" : "Save"}
      </button>
    </form>
  );
}
