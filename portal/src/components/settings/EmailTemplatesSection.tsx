// EmailTemplatesSection (AGENTS_19): custom email template editor + preview.
// All actions go through /bff/branding/email-templates/*.
import { useEffect, useState } from "react";

// ponytail: strip scripts/event handlers from preview HTML — no lib needed
function sanitizeHtml(html: string): string {
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("script,iframe,object,embed,link[rel=import]").forEach((el) => el.remove());
  doc.querySelectorAll("*").forEach((el) => {
    for (const attr of [...el.attributes]) {
      if (attr.name.startsWith("on") || attr.value.trim().startsWith("javascript:")) {
        el.removeAttribute(attr.name);
      }
    }
  });
  return doc.body.innerHTML;
}
import {
  BffError,
  deleteEmailTemplate,
  getEmailTemplate,
  listEmailTemplates,
  previewEmailTemplate,
  updateEmailTemplate,
  type EmailTemplateListItem,
  type EmailTemplateResponse,
  type EmailTemplateType,
  type PreviewEmailTemplateResponse,
} from "../../lib/bff";
import { useToast } from "../../hooks/useToast";

const TEMPLATE_TYPES: EmailTemplateType[] = [
  "analysis_complete",
  "invite",
  "alert",
  "password_reset",
];

export function EmailTemplatesSection() {
  const [types, setTypes] = useState<EmailTemplateListItem[]>([]);
  const [selected, setSelected] = useState<EmailTemplateType>("analysis_complete");
  const [error, setError] = useState<string | null>(null);
  const { push } = useToast();

  const load = async () => {
    setError(null);
    try {
      const list = await listEmailTemplates();
      setTypes(list.templates);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to manage email templates.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load templates");
      }
    }
  };

  useEffect(() => {
    void load();
  }, []);

  if (error) return <p role="alert" className="text-red-600">{error}</p>;

  return (
    <div className="space-y-4">
      <h3 className="font-semibold">Email templates</h3>
      <div className="flex flex-wrap gap-2">
        {TEMPLATE_TYPES.map((t) => {
          const item = types.find((x) => x.type === t);
          return (
            <button
              key={t}
              type="button"
              onClick={() => setSelected(t)}
              className={
                "px-3 py-1 rounded border text-sm " +
                (selected === t ? "bg-blue-600 text-white border-blue-600" : "bg-white border-gray-300")
              }
            >
              {t}
              {item?.has_custom ? " •" : ""}
            </button>
          );
        })}
      </div>
      <TemplateEditor key={selected} type={selected} onSaved={load} push={push} />
    </div>
  );
}

function TemplateEditor({
  type,
  onSaved,
  push,
}: {
  type: EmailTemplateType;
  onSaved: () => void;
  push: (kind: "success" | "error", msg: string) => void;
}) {
  const [template, setTemplate] = useState<EmailTemplateResponse | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [sample, setSample] = useState("{}");
  const [preview, setPreview] = useState<PreviewEmailTemplateResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setPreview(null);
    setError(null);
    void getEmailTemplate(type)
      .then((t) => {
        if (cancelled) return;
        setTemplate(t);
        setSubject(t.subject_template);
        setBody(t.body_template);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load template");
      });
    return () => {
      cancelled = true;
    };
  }, [type]);

  const save = async () => {
    setBusy(true);
    try {
      await updateEmailTemplate(type, { subject_template: subject, body_template: body });
      push("success", "Template saved");
      await onSaved();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusy(false);
    }
  };

  const reset = async () => {
    setBusy(true);
    try {
      await deleteEmailTemplate(type);
      push("success", "Reverted to default");
      const t = await getEmailTemplate(type);
      setTemplate(t);
      setSubject(t.subject_template);
      setBody(t.body_template);
      await onSaved();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Reset failed");
    } finally {
      setBusy(false);
    }
  };

  const doPreview = async () => {
    setBusy(true);
    try {
      const sampleData = JSON.parse(sample || "{}");
      const result = await previewEmailTemplate(type, {
        subject_template: subject,
        body_template: body,
        sample_data: sampleData,
      });
      setPreview(result);
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Preview failed");
    } finally {
      setBusy(false);
    }
  };

  if (error) return <p role="alert" className="text-red-600">{error}</p>;
  if (!template) return <p className="text-gray-500">Loading template…</p>;

  return (
    <div className="space-y-3 border rounded p-4">
      <div className="flex flex-wrap gap-2 text-xs text-gray-600">
        <span>Variables:</span>
        {template.variables.map((v) => (
          <code key={v} className="bg-gray-100 px-1 rounded">{`{{ ${v} }}`}</code>
        ))}
      </div>
      <label className="text-sm block">
        <span className="block text-gray-700">Subject template</span>
        <input
          className="border rounded px-2 py-1 w-full font-mono text-xs"
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
        />
      </label>
      <label className="text-sm block">
        <span className="block text-gray-700">Body template (HTML)</span>
        <textarea
          className="border rounded px-2 py-1 w-full font-mono text-xs"
          rows={6}
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      <label className="text-sm block">
        <span className="block text-gray-700">Sample data (JSON)</span>
        <textarea
          className="border rounded px-2 py-1 w-full font-mono text-xs"
          rows={3}
          value={sample}
          onChange={(e) => setSample(e.target.value)}
        />
      </label>
      <div className="flex gap-2">
        <button type="button" onClick={save} disabled={busy} className="bg-blue-600 text-white px-3 py-1 rounded disabled:opacity-50">
          Save
        </button>
        <button type="button" onClick={doPreview} disabled={busy} className="border px-3 py-1 rounded">
          Preview
        </button>
        <button type="button" onClick={reset} disabled={busy} className="text-red-600 text-sm">
          Revert to default
        </button>
      </div>
      {preview && (
        <div className="border rounded p-3 space-y-1">
          <div className="text-xs text-gray-500">Subject</div>
          <div className="font-semibold">{preview.subject}</div>
          <div className="text-xs text-gray-500 mt-2">Body</div>
          <div className="prose prose-sm max-w-none" dangerouslySetInnerHTML={{ __html: sanitizeHtml(preview.body_html) }} />
        </div>
      )}
    </div>
  );
}
