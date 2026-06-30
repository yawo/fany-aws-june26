// ExportFormatsSection (AGENTS_13): PDF layout radio buttons, Excel template
// dropdown (Custom upload disabled until M11), and an audit-JSON checkbox.
import { useState } from "react";
import type { ExportFormats, PdfLayout, ExcelTemplate } from "../../lib/bff";

interface Props {
  value: ExportFormats;
  onSave: (body: ExportFormats) => Promise<void>;
}

const LAYOUTS: PdfLayout[] = ["compact", "full"];
const TEMPLATES: ExcelTemplate[] = ["standard", "custom"];

export function ExportFormatsSection({ value, onSave }: Props) {
  const [draft, setDraft] = useState<ExportFormats>(value);
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof ExportFormats>(key: K, v: ExportFormats[K]) =>
    setDraft((d) => ({ ...d, [key]: v }));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onSave(draft);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4 rounded border border-gray-200 bg-white p-4">
      <h2 className="font-semibold text-sm">Export formats</h2>

      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">PDF layout</legend>
        {LAYOUTS.map((l) => (
          <label key={l} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="pdf_layout"
              checked={draft.pdf_layout === l}
              onChange={() => set("pdf_layout", l)}
              className="h-4 w-4"
            />
            {l[0].toUpperCase() + l.slice(1)}
          </label>
        ))}
      </fieldset>

      <label className="block text-sm">
        Excel template
        <select
          value={draft.excel_template}
          onChange={(e) => set("excel_template", e.target.value as ExcelTemplate)}
          className="block w-full max-w-md border border-gray-300 rounded px-2 py-1"
        >
          {TEMPLATES.map((t) => (
            <option key={t} value={t}>
              {t[0].toUpperCase() + t.slice(1)}
            </option>
          ))}
        </select>
      </label>
      <p className="text-xs text-gray-400">
        Custom template upload is disabled until M11.
      </p>

      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={draft.include_audit_json}
          onChange={(e) => set("include_audit_json", e.target.checked)}
          className="h-4 w-4"
        />
        Include audit JSON in export
      </label>

      <button
        type="submit"
        disabled={saving}
        className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50"
      >
        {saving ? "Saving…" : "Save"}
      </button>
    </form>
  );
}
