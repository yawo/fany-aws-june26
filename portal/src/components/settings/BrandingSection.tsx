// BrandingSection (AGENTS_19): white-label brand configuration, custom
// domains, and email templates. All actions go through /bff/branding/*; the
// BFF resolves the principal and forwards it as X-User-Id/X-User-Role/
// X-User-Org so the branding service enforces RBAC server-side.
import { useEffect, useState } from "react";
import {
  BffError,
  createDomain,
  deleteDomain,
  deleteLogo,
  getBrandConfig,
  getDomainTlsStatus,
  listDomains,
  updateBrandConfig,
  uploadLogo,
  verifyDomain,
  type BrandConfig,
  type DomainListItem,
  type TlsStatusResponse,
} from "../../lib/bff";
import { useToast } from "../../hooks/useToast";

export function BrandingSection() {
  const [brand, setBrand] = useState<BrandConfig | null>(null);
  const [domains, setDomains] = useState<DomainListItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const load = async () => {
    setError(null);
    try {
      const [b, d] = await Promise.all([getBrandConfig(), listDomains()]);
      setBrand(b);
      setDomains(d.domains);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to manage branding.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load branding");
      }
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const save = async (body: BrandConfig) => {
    setBusy(true);
    try {
      await updateBrandConfig({
        primary_color: body.primary_color,
        secondary_color: body.secondary_color,
        accent_color: body.accent_color,
        font_family: body.font_family,
        custom_css: body.custom_css,
        report_footer_text: body.report_footer_text,
        email_from_name: body.email_from_name,
        email_reply_to: body.email_reply_to,
      });
      push("success", "Branding saved");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusy(false);
    }
  };

  const onUploadLogo = async (assetKind: "logo" | "logo-dark", file: File) => {
    setBusy(true);
    try {
      await uploadLogo(assetKind, file);
      push("success", `${assetKind} uploaded`);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  const onDeleteLogo = async (assetKind: "logo" | "logo-dark") => {
    setBusy(true);
    try {
      await deleteLogo(assetKind);
      push("success", `${assetKind} removed`);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Remove failed");
    } finally {
      setBusy(false);
    }
  };

  const onAddDomain = async (domain: string) => {
    setBusy(true);
    try {
      await createDomain(domain);
      push("success", "Domain added — publish the DNS records to verify");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Add domain failed");
    } finally {
      setBusy(false);
    }
  };

  const onVerifyDomain = async (domainId: string) => {
    setBusy(true);
    try {
      const result = await verifyDomain(domainId);
      if (result.verified) {
        push("success", "Domain verified — TLS provisioned");
      } else {
        push("error", result.next_step ?? "DNS records not found yet");
      }
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Verify failed");
    } finally {
      setBusy(false);
    }
  };

  const onDeleteDomain = async (domainId: string) => {
    setBusy(true);
    try {
      await deleteDomain(domainId);
      push("success", "Domain removed");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Remove failed");
    } finally {
      setBusy(false);
    }
  };

  if (error) {
    return <p role="alert" className="text-red-600">{error}</p>;
  }
  if (!brand) {
    return <p className="text-gray-500">Loading branding…</p>;
  }

  return (
    <div className="space-y-8">
      <BrandConfigForm brand={brand} busy={busy} onSave={save} />
      <LogoUploader
        logoUrl={brand.logo_url}
        logoUrlDark={brand.logo_url_dark}
        busy={busy}
        onUpload={onUploadLogo}
        onDelete={onDeleteLogo}
      />
      <DomainList
        domains={domains}
        busy={busy}
        onAdd={onAddDomain}
        onVerify={onVerifyDomain}
        onDelete={onDeleteDomain}
      />
      <PreviewCard brand={brand} />
    </div>
  );
}

function BrandConfigForm({
  brand,
  busy,
  onSave,
}: {
  brand: BrandConfig;
  busy: boolean;
  onSave: (body: BrandConfig) => void;
}) {
  const [form, setForm] = useState<BrandConfig>(brand);
  useEffect(() => setForm(brand), [brand]);
  return (
    <form
      aria-label="Brand configuration"
      className="space-y-4 border rounded p-4"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(form);
      }}
    >
      <h3 className="font-semibold">Colors & font</h3>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <ColorPicker label="Primary" value={form.primary_color} onChange={(v) => setForm({ ...form, primary_color: v })} />
        <ColorPicker label="Secondary" value={form.secondary_color} onChange={(v) => setForm({ ...form, secondary_color: v })} />
        <ColorPicker label="Accent" value={form.accent_color} onChange={(v) => setForm({ ...form, accent_color: v })} />
        <label className="text-sm">
          <span className="block text-gray-700">Font family</span>
          <input
            className="border rounded px-2 py-1 w-full"
            value={form.font_family}
            onChange={(e) => setForm({ ...form, font_family: e.target.value })}
          />
        </label>
      </div>
      <label className="text-sm block">
        <span className="block text-gray-700">Report footer text</span>
        <input
          className="border rounded px-2 py-1 w-full"
          value={form.report_footer_text ?? ""}
          onChange={(e) => setForm({ ...form, report_footer_text: e.target.value || null })}
        />
      </label>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <label className="text-sm">
          <span className="block text-gray-700">Email from name</span>
          <input
            className="border rounded px-2 py-1 w-full"
            value={form.email_from_name ?? ""}
            onChange={(e) => setForm({ ...form, email_from_name: e.target.value || null })}
          />
        </label>
        <label className="text-sm">
          <span className="block text-gray-700">Email reply-to</span>
          <input
            className="border rounded px-2 py-1 w-full"
            value={form.email_reply_to ?? ""}
            onChange={(e) => setForm({ ...form, email_reply_to: e.target.value || null })}
          />
        </label>
      </div>
      <CssEditor value={form.custom_css ?? ""} onChange={(v) => setForm({ ...form, custom_css: v || null })} />
      <button type="submit" disabled={busy} className="bg-blue-600 text-white px-3 py-1 rounded disabled:opacity-50">
        Save branding
      </button>
    </form>
  );
}

function ColorPicker({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="text-sm">
      <span className="block text-gray-700">{label}</span>
      <input type="color" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} />
      <input
        className="border rounded px-2 py-1 ml-2 w-28"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={`${label} hex`}
      />
    </label>
  );
}

function CssEditor({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <label className="text-sm block">
      <span className="block text-gray-700">Custom CSS (applied to report PDFs)</span>
      <textarea
        className="border rounded px-2 py-1 w-full font-mono text-xs"
        rows={4}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="/* e.g. .report-header { font-weight: 700; } */"
      />
    </label>
  );
}

function LogoUploader({
  logoUrl,
  logoUrlDark,
  busy,
  onUpload,
  onDelete,
}: {
  logoUrl: string | null;
  logoUrlDark: string | null;
  busy: boolean;
  onUpload: (assetKind: "logo" | "logo-dark", file: File) => void;
  onDelete: (assetKind: "logo" | "logo-dark") => void;
}) {
  return (
    <div className="space-y-3 border rounded p-4">
      <h3 className="font-semibold">Logos</h3>
      <LogoSlot
        label="Light logo"
        url={logoUrl}
        busy={busy}
        onUpload={(f) => onUpload("logo", f)}
        onDelete={() => onDelete("logo")}
      />
      <LogoSlot
        label="Dark logo"
        url={logoUrlDark}
        busy={busy}
        onUpload={(f) => onUpload("logo-dark", f)}
        onDelete={() => onDelete("logo-dark")}
      />
    </div>
  );
}

function LogoSlot({
  label,
  url,
  busy,
  onUpload,
  onDelete,
}: {
  label: string;
  url: string | null;
  busy: boolean;
  onUpload: (f: File) => void;
  onDelete: () => void;
}) {
  return (
    <div className="flex items-center gap-3">
      {url ? <img src={url} alt={label} height={32} /> : <span className="text-gray-400 text-sm">No {label.toLowerCase()}</span>}
      <input
        type="file"
        accept="image/png,image/svg+xml,image/webp"
        disabled={busy}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onUpload(f);
          e.currentTarget.value = "";
        }}
      />
      {url && (
        <button type="button" onClick={onDelete} disabled={busy} className="text-red-600 text-sm">
          Remove
        </button>
      )}
    </div>
  );
}

function DomainList({
  domains,
  busy,
  onAdd,
  onVerify,
  onDelete,
}: {
  domains: DomainListItem[];
  busy: boolean;
  onAdd: (domain: string) => void;
  onVerify: (domainId: string) => void;
  onDelete: (domainId: string) => void;
}) {
  const [draft, setDraft] = useState("");
  return (
    <div className="space-y-3 border rounded p-4">
      <h3 className="font-semibold">Custom domains</h3>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (draft.trim()) onAdd(draft.trim());
          setDraft("");
        }}
      >
        <input
          className="border rounded px-2 py-1 flex-1"
          placeholder="deals.mycompany.com"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button type="submit" disabled={busy || !draft.trim()} className="bg-blue-600 text-white px-3 py-1 rounded disabled:opacity-50">
          Add domain
        </button>
      </form>
      {domains.length === 0 ? (
        <p className="text-gray-500 text-sm">No custom domains yet.</p>
      ) : (
        <ul className="space-y-2">
          {domains.map((d) => (
            <DomainRow key={d.id} domain={d} busy={busy} onVerify={onVerify} onDelete={onDelete} />
          ))}
        </ul>
      )}
    </div>
  );
}

function DomainRow({
  domain,
  busy,
  onVerify,
  onDelete,
}: {
  domain: DomainListItem;
  busy: boolean;
  onVerify: (domainId: string) => void;
  onDelete: (domainId: string) => void;
}) {
  const [tls, setTls] = useState<TlsStatusResponse | null>(null);
  useEffect(() => {
    void getDomainTlsStatus(domain.id).then(setTls).catch(() => setTls(null));
  }, [domain.id, domain.status]);
  return (
    <li className="border rounded p-3 space-y-1">
      <div className="flex items-center justify-between">
        <span className="font-mono text-sm">{domain.domain}</span>
        <TlsStatusBadge status={domain.status} tls={tls} />
      </div>
      <DnsInstructions instructions={domain.dns_instructions} />
      <div className="flex gap-2">
        <button type="button" onClick={() => onVerify(domain.id)} disabled={busy} className="text-sm text-blue-600">
          Verify
        </button>
        <button type="button" onClick={() => onDelete(domain.id)} disabled={busy} className="text-sm text-red-600">
          Remove
        </button>
      </div>
    </li>
  );
}

function TlsStatusBadge({ status, tls }: { status: string; tls: TlsStatusResponse | null }) {
  const color =
    status === "active"
      ? "bg-green-100 text-green-800"
      : status === "verified"
        ? "bg-blue-100 text-blue-800"
        : status === "failed"
          ? "bg-red-100 text-red-800"
          : "bg-gray-100 text-gray-800";
  const label = status === "active" && tls?.provisioned ? "Active · TLS" : status;
  return <span className={`px-2 py-0.5 rounded text-xs ${color}`}>{label}</span>;
}

function DnsInstructions({ instructions }: { instructions: { type: string; name: string; value: string } }) {
  return (
    <div className="text-xs text-gray-600 bg-gray-50 rounded p-2">
      <div><span className="font-mono">{instructions.type}</span> {instructions.name} → {instructions.value}</div>
    </div>
  );
}

function PreviewCard({ brand }: { brand: BrandConfig }) {
  return (
    <div
      className="border rounded p-4 space-y-2"
      style={{
        // Apply the brand colors so the preview reflects the live config
        // (AGENTS_19 §6: "Brand colors update portal theme").
        ["--primary" as string]: brand.primary_color,
        ["--secondary" as string]: brand.secondary_color,
        fontFamily: brand.font_family,
      }}
    >
      <h3 className="font-semibold">Preview</h3>
      <header className="flex items-center gap-2">
        {brand.logo_url ? (
          <img src={brand.logo_url} alt="Logo" height={32} />
        ) : (
          <span className="font-bold">Fany</span>
        )}
      </header>
      <main>
        <h4 className="text-lg" style={{ color: brand.primary_color }}>Sample Deal Report</h4>
        <span className="inline-block px-2 py-0.5 rounded text-white text-sm" style={{ background: brand.secondary_color }}>
          Proceed
        </span>
      </main>
      {brand.report_footer_text && <footer className="text-xs text-gray-500">{brand.report_footer_text}</footer>}
    </div>
  );
}
