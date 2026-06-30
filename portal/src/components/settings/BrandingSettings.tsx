// BrandingSettings (AGENTS_19): top-level white-label settings surface that
// groups the brand config / domains + the email template editor under tabs.
// Mounted as a settings section; all actions go through /bff/branding/*.
import { useState } from "react";
import { BrandingSection } from "./BrandingSection";
import { EmailTemplatesSection } from "./EmailTemplatesSection";

type Tab = "branding" | "email-templates";

export function BrandingSettings() {
  const [tab, setTab] = useState<Tab>("branding");
  return (
    <div className="space-y-4">
      <div className="flex gap-2 border-b">
        <button
          type="button"
          onClick={() => setTab("branding")}
          className={
            "px-3 py-1 text-sm border-b-2 " +
            (tab === "branding" ? "border-blue-600 text-blue-600" : "border-transparent text-gray-600")
          }
        >
          Brand & domains
        </button>
        <button
          type="button"
          onClick={() => setTab("email-templates")}
          className={
            "px-3 py-1 text-sm border-b-2 " +
            (tab === "email-templates" ? "border-blue-600 text-blue-600" : "border-transparent text-gray-600")
          }
        >
          Email templates
        </button>
      </div>
      {tab === "branding" ? <BrandingSection /> : <EmailTemplatesSection />}
    </div>
  );
}
