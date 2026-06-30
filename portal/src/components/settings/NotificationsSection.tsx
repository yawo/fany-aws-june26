// NotificationsSection (AGENTS_13): toggles for each boolean option + a flag
// threshold dropdown. Save button has a loading state; success/error toast.
import { useState } from "react";
import type { Notifications, FlagThreshold } from "../../lib/bff";

interface Props {
  value: Notifications;
  onSave: (body: Notifications) => Promise<void>;
}

const THRESHOLDS: FlagThreshold[] = ["low", "medium", "high"];

export function NotificationsSection({ value, onSave }: Props) {
  const [draft, setDraft] = useState<Notifications>(value);
  const [saving, setSaving] = useState(false);

  const set = <K extends keyof Notifications>(key: K, v: Notifications[K]) =>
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
      <h2 className="font-semibold text-sm">Notifications</h2>
      <Toggle
        label="Email on analysis complete"
        checked={draft.email_on_complete}
        onChange={(v) => set("email_on_complete", v)}
      />
      <Toggle
        label="Email when a flag is raised"
        checked={draft.email_on_flag}
        onChange={(v) => set("email_on_flag", v)}
      />
      <Toggle
        label="Weekly digest"
        checked={draft.weekly_digest}
        onChange={(v) => set("weekly_digest", v)}
      />
      <Toggle
        label="Deal status change"
        checked={draft.deal_status_change}
        onChange={(v) => set("deal_status_change", v)}
      />
      <label className="block text-sm">
        Flag threshold
        <select
          value={draft.flag_threshold}
          onChange={(e) => set("flag_threshold", e.target.value as FlagThreshold)}
          className="block w-full max-w-md border border-gray-300 rounded px-2 py-1"
        >
          {THRESHOLDS.map((t) => (
            <option key={t} value={t}>
              {t[0].toUpperCase() + t.slice(1)}
            </option>
          ))}
        </select>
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

function Toggle({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="h-4 w-4"
      />
      {label}
    </label>
  );
}
