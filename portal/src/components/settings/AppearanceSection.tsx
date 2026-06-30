// AppearanceSection (AGENTS_13): theme radio buttons with preview swatches,
// date format radio buttons with example dates, number format radio buttons
// with example numbers. The theme toggle applies immediately (AGENTS_13).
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
    if (key === "theme") {
      // Apply immediately so the swatch/preview reflects the choice live.
      applyTheme(v as Theme);
    }
  };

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
      <h2 className="font-semibold text-sm">Appearance</h2>

      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">Theme</legend>
        <div className="flex gap-3">
          {THEMES.map((t) => (
            <label
              key={t}
              className={
                "flex flex-col items-center gap-1 rounded border p-2 text-xs " +
                (draft.theme === t
                  ? "border-blue-600 bg-blue-50"
                  : "border-gray-200")
              }
            >
              <span
                className={
                  "h-8 w-8 rounded border " +
                  (t === "dark"
                    ? "bg-gray-900 border-gray-700"
                    : t === "light"
                      ? "bg-white border-gray-300"
                      : "bg-gradient-to-br from-white to-gray-900 border-gray-400")
                }
                aria-hidden
              />
              <input
                type="radio"
                name="theme"
                checked={draft.theme === t}
                onChange={() => set("theme", t)}
                className="sr-only"
              />
              {t[0].toUpperCase() + t.slice(1)}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">Date format</legend>
        {DATE_FORMATS.map((f) => (
          <label key={f} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="date_format"
              checked={draft.date_format === f}
              onChange={() => set("date_format", f)}
              className="h-4 w-4"
            />
            {f} (e.g. {formatDate(EXAMPLE_DATE, f)})
          </label>
        ))}
      </fieldset>

      <fieldset className="space-y-1">
        <legend className="text-sm font-medium">Number format</legend>
        {NUMBER_FORMATS.map((f) => (
          <label key={f} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="number_format"
              checked={draft.number_format === f}
              onChange={() => set("number_format", f)}
              className="h-4 w-4"
            />
            {f[0].toUpperCase() + f.slice(1)} (e.g. {formatNumber(EXAMPLE_NUMBER, f)})
          </label>
        ))}
      </fieldset>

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
