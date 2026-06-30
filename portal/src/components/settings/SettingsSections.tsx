// Settings page (AGENTS_13): per-user preferences for notifications, analysis
// defaults, export formats, appearance, and integrations (placeholder).
// Each section loads + saves through /bff/settings/*; the BFF resolves the
// principal from the bearer token and forwards it as X-User-Id.
import { useEffect, useState } from "react";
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
      // Apply the appearance theme immediately so the settings page itself
      // reflects the user's choice (AGENTS_13: "Theme toggle changes UI
      // immediately").
      applyTheme(p.appearance.theme);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to manage your settings.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      }
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const saveNotifications = async (body: Notifications) => {
    try {
      await updateNotifications(body);
      push("success", "Notifications saved");
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Save failed");
    }
  };

  const saveAnalysis = async (body: AnalysisDefaults) => {
    try {
      await updateAnalysis(body);
      push("success", "Analysis defaults saved");
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Save failed");
    }
  };

  const saveExports = async (body: ExportFormats) => {
    try {
      await updateExports(body);
      push("success", "Export formats saved");
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Save failed");
    }
  };

  const saveAppearance = async (body: Appearance) => {
    try {
      await updateAppearance(body);
      applyTheme(body.theme);
      push("success", "Appearance saved");
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Save failed");
    }
  };

  if (error) {
    return (
      <section aria-label="Settings" className="space-y-4">
        <p role="alert" className="text-red-600">{error}</p>
      </section>
    );
  }

  if (!prefs) {
    return (
      <section aria-label="Settings" className="space-y-4">
        <p className="text-gray-500">Loading settings…</p>
      </section>
    );
  }

  return (
    <section aria-label="Settings" className="grid grid-cols-1 md:grid-cols-[200px_1fr] gap-6">
      <nav role="tablist" aria-label="Settings sections" className="flex md:flex-col flex-wrap gap-2">
        {NAV.map((n) => (
          <button
            key={n.id}
            role="tab"
            aria-selected={section === n.id}
            onClick={() => setSection(n.id)}
            className={
              "px-3 py-1 rounded border text-sm text-left " +
              (section === n.id
                ? "bg-blue-600 text-white border-blue-600"
                : "bg-white border-gray-300 hover:bg-gray-50")
            }
          >
            {n.label}
          </button>
        ))}
      </nav>
      <div role="tabpanel" aria-label={section} className="space-y-4">
        {section === "notifications" && (
          <NotificationsSection
            value={prefs.notifications}
            onSave={saveNotifications}
          />
        )}
        {section === "analysis" && (
          <AnalysisDefaultsSection
            value={prefs.analysis_defaults}
            onSave={saveAnalysis}
          />
        )}
        {section === "exports" && (
          <ExportFormatsSection
            value={prefs.export_formats}
            onSave={saveExports}
          />
        )}
        {section === "appearance" && (
          <AppearanceSection
            value={prefs.appearance}
            onSave={saveAppearance}
          />
        )}
        {section === "billing" && <BillingSection />}
        {section === "security" && <SecuritySection />}
        {section === "integrations" && <IntegrationsSection />}
        {section === "branding" && <BrandingSection />}
      </div>
    </section>
  );
}
