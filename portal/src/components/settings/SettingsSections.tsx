import { useEffect, useState, type KeyboardEvent } from "react";
import {
  BffError,
  applyTheme,
  getSettings,
  updateAnalysis,
  updateAppearance,
  updateExports,
  updateNotifications,
  type AnalysisDefaults,
  type Appearance,
  type ExportFormats,
  type Notifications,
  type Preferences,
} from "../../lib/bff";
import { useToast } from "../../hooks/useToast";
import { NotificationsSection } from "./NotificationsSection";
import { AnalysisDefaultsSection } from "./AnalysisDefaultsSection";
import { ExportFormatsSection } from "./ExportFormatsSection";
import { AppearanceSection } from "./AppearanceSection";
import { BillingSection } from "./BillingSection";
import { IntegrationsSection } from "./IntegrationsSection";
import { SecuritySection } from "./SecuritySection";
import { BrandingSection } from "./BrandingSection";

type Section =
  | "notifications"
  | "analysis"
  | "exports"
  | "appearance"
  | "integrations"
  | "billing"
  | "security"
  | "branding";

const NAV: { id: Section; label: string }[] = [
  { id: "notifications", label: "Notifications" },
  { id: "analysis", label: "Analysis" },
  { id: "exports", label: "Exports" },
  { id: "appearance", label: "Appearance" },
  { id: "billing", label: "Billing" },
  { id: "security", label: "Security" },
  { id: "integrations", label: "Integrations" },
  { id: "branding", label: "Branding" },
];

export function SettingsSections() {
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [section, setSection] = useState<Section>("notifications");
  const { push } = useToast();

  const load = async () => {
    setError(null);
    try {
      const p = await getSettings();
      setPrefs(p);
      applyTheme(p.appearance.theme);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to manage your settings.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      }
    }
  };

  useEffect(() => { void load(); }, []);

  const saveNotifications = async (body: Notifications) => {
    try { await updateNotifications(body); push("success", "Notifications saved"); void load(); }
    catch (err) { push("error", err instanceof Error ? err.message : "Save failed"); }
  };
  const saveAnalysis = async (body: AnalysisDefaults) => {
    try { await updateAnalysis(body); push("success", "Analysis defaults saved"); void load(); }
    catch (err) { push("error", err instanceof Error ? err.message : "Save failed"); }
  };
  const saveExports = async (body: ExportFormats) => {
    try { await updateExports(body); push("success", "Export formats saved"); void load(); }
    catch (err) { push("error", err instanceof Error ? err.message : "Save failed"); }
  };
  const saveAppearance = async (body: Appearance) => {
    try { await updateAppearance(body); applyTheme(body.theme); push("success", "Appearance saved"); void load(); }
    catch (err) { push("error", err instanceof Error ? err.message : "Save failed"); }
  };

  const navIds = NAV.map((n) => n.id);
  const handleNavKeyDown = (e: KeyboardEvent<HTMLButtonElement>, currentId: Section) => {
    const idx = navIds.indexOf(currentId);
    let nextIdx: number | null = null;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") nextIdx = (idx + 1) % navIds.length;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") nextIdx = (idx - 1 + navIds.length) % navIds.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = navIds.length - 1;
    if (nextIdx === null) return;
    e.preventDefault();
    const nextId = navIds[nextIdx];
    setSection(nextId);
    document.getElementById(`settings-tab-${nextId}`)?.focus();
  };

  if (error) {
    return (
      <section aria-label="Settings">
        <p role="alert" style={{ color: "var(--text-danger)" }}>{error}</p>
      </section>
    );
  }

  if (!prefs) {
    return (
      <section aria-label="Settings">
        <div className="fany-loading">
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span style={{ marginLeft: "0.5rem" }}>Loading settings…</span>
        </div>
      </section>
    );
  }

  return (
    <section aria-label="Settings" className="fany-settings-layout">
      <nav role="tablist" aria-label="Settings sections" className="fany-settings-nav">
        {NAV.map((n) => (
          <button
            key={n.id}
            id={`settings-tab-${n.id}`}
            role="tab"
            aria-selected={section === n.id}
            aria-controls={`settings-panel-${n.id}`}
            tabIndex={section === n.id ? 0 : -1}
            onClick={() => setSection(n.id)}
            onKeyDown={(e) => handleNavKeyDown(e, n.id)}
            className="fany-settings-nav__item"
          >
            {n.label}
          </button>
        ))}
      </nav>
      <div role="tabpanel" id={`settings-panel-${section}`} aria-labelledby={`settings-tab-${section}`} aria-label={section}>
        {section === "notifications" && <NotificationsSection value={prefs.notifications} onSave={saveNotifications} />}
        {section === "analysis" && <AnalysisDefaultsSection value={prefs.analysis_defaults} onSave={saveAnalysis} />}
        {section === "exports" && <ExportFormatsSection value={prefs.export_formats} onSave={saveExports} />}
        {section === "appearance" && <AppearanceSection value={prefs.appearance} onSave={saveAppearance} />}
        {section === "billing" && <BillingSection />}
        {section === "security" && <SecuritySection />}
        {section === "integrations" && <IntegrationsSection />}
        {section === "branding" && <BrandingSection />}
      </div>
    </section>
  );
}
