// AnalysisDefaultsSection (AGENTS_13): radio buttons for analysis depth with
// descriptions, currency dropdown, confidence threshold slider with labels,
// and checkboxes for auto_excel + include_management_agent. These defaults
// are applied to every new POST /bff/agents/run (see AGENTS_13 §3.1).
import { useState } from "react";
import type {
  AnalysisDefaults,
  AnalysisDepth,
  ConfidenceThreshold,
  Currency,
} from "../../lib/bff";

interface Props {
  value: AnalysisDefaults;
  onSave: (body: AnalysisDefaults) => Promise<void>;
}

const DEPTHS: { value: AnalysisDepth; label: string; desc: string }[] = [
  { value: "standard", label: "Standard", desc: "Quick analysis, 24h turnaround" },
  { value: "deep", label: "Deep", desc: "Comprehensive review, 48h turnaround" },
  { value: "comprehensive", label: "Comprehensive", desc: "Full due diligence, 72h turnaround" },
];

const CURRENCIES: Currency[] = ["EUR", "USD", "GBP"];
const THRESHOLDS: ConfidenceThreshold[] = ["low", "medium", "high"];

export function AnalysisDefaultsSection({ value, onSave }: Props) {
  const [draft, setDraft] = useState<AnalysisDefaults>(value);
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof AnalysisDefaults>(key: K, v: AnalysisDefaults[K]) =>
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
      <h2 className="font-semibold text-sm">Analysis defaults</h2>

      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">Analysis depth</legend>
        {DEPTHS.map((d) => (
          <label key={d.value} className="flex items-start gap-2 text-sm">
            <input
              type="radio"
              name="depth"
              checked={draft.depth === d.value}
              onChange={() => set("depth", d.value)}
              className="mt-1 h-4 w-4"
            />
            <span>
              <strong>{d.label}</strong> — {d.desc}
            </span>
          </label>
        ))}
      </fieldset>

      <label className="block text-sm">
        Currency
        <select
          value={draft.currency}
          onChange={(e) => set("currency", e.target.value as Currency)}
          className="block w-full max-w-md border border-gray-300 rounded px-2 py-1"
        >
          {CURRENCIES.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
      </label>

      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">Confidence threshold</legend>
        <input
          type="range"
          min={0}
          max={2}
          step={1}
          value={THRESHOLDS.indexOf(draft.confidence_threshold)}
          onChange={(e) =>
            set("confidence_threshold", THRESHOLDS[Number(e.target.value)])
          }
          className="w-full max-w-md"
        />
        <div className="flex justify-between text-xs text-gray-500">
          {THRESHOLDS.map((t) => (
            <span key={t}>{t[0].toUpperCase() + t.slice(1)}</span>
          ))}
        </div>
      </fieldset>

      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={draft.auto_excel}
          onChange={(e) => set("auto_excel", e.target.checked)}
          className="h-4 w-4"
        />
        Auto-generate Excel workbook
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={draft.include_management_agent}
          onChange={(e) => set("include_management_agent", e.target.checked)}
          className="h-4 w-4"
        />
        Include management agent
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
