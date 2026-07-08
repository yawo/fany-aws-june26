// Admin panel (AGENTS_14): manage users, organizations, licenses, feature
// flags, audit logs, and system configuration. Pure presentation over the
// /bff/admin/* endpoints; the BFF resolves the principal's role from the
// admin service and forwards it as X-User-Role so the admin service enforces
// RBAC server-side. Non-admin callers get 403 from the admin service.
//
// The panel is one screen with a sub-section nav (mirrors the Settings page
// layout) so an admin can move between users / orgs / licenses / features /
// audit / system without a full router. Each section loads through the BFF and
// degrades to a clear error message on 401/403 (sign in / not an admin).
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  adminAdjustCredits,
  adminAuditLogs,
  adminFeatures,
  adminGetMaintenance,
  adminInviteUser,
  adminLicenseTiers,
  adminLLMProviders,
  adminOrganizations,
  adminSetMaintenance,
  adminSetFeatureOverride,
  adminSystemStatus,
  adminUpdateFeature,
  adminUpdateUserRole,
  adminUpdateUserStatus,
  adminUsers,
  adminMetrics,
  adminQuote,
  adminBillingAccounts,
  adminCreateSso,
  adminDeleteSso,
  adminListSso,
  adminUpdateSso,
  type AdminAuditLog,
  type AdminBillingAccounts,
  type AdminFeatureFlag,
  type AdminLicenseTier,
  type AdminLLMProvider,
  type AdminMaintenanceState,
  type AdminMetrics,
  type AdminOrganization,
  type AdminQuote,
  type AdminServiceHealth,
  type AdminSsoList,
  type AdminUser,
} from "../../lib/bff";
import { useToast } from "../../hooks/useToast";

type Section =
  | "users"
  | "organizations"
  | "licenses"
  | "features"
  | "audit"
  | "billing"
  | "sso"
  | "system"
  | "metrics";

const NAV: { id: Section; label: string }[] = [
  { id: "users", label: "Users" },
  { id: "organizations", label: "Organizations" },
  { id: "licenses", label: "Licenses" },
  { id: "features", label: "Feature flags" },
  { id: "audit", label: "Audit logs" },
  { id: "billing", label: "Billing" },
  { id: "sso", label: "SSO" },
  { id: "system", label: "System" },
  { id: "metrics", label: "Metrics" },
];

function ErrorBanner({ error }: { error: string }) {
  return <p role="alert" className="text-red-600">{error}</p>;
}

function UsersSection() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await adminUsers(1, 50);
      setUsers(resp.users);
    } catch (err) {
      setError(err instanceof BffError && err.status === 403
        ? "Admin role required to manage users."
        : err instanceof Error ? err.message : "Failed to load users");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const invite = async () => {
    const email = window.prompt("Email of the new user");
    if (!email) return;
    const name = window.prompt("Name") ?? "";
    const role = window.prompt("Role (analyst|admin)", "analyst") === "admin"
      ? "admin" : "analyst";
    const organization_id = window.prompt("Organization ULID") ?? "";
    try {
      await adminInviteUser({ email, name, role, organization_id });
      push("success", `Invited ${email}`);
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Invite failed");
    }
  };

  const toggleRole = async (u: AdminUser) => {
    const newRole = u.role === "admin" ? "analyst" : "admin";
    try {
      await adminUpdateUserRole(u.id, newRole);
      push("success", `${u.email} is now ${newRole}`);
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Role change failed");
    }
  };

  const toggleStatus = async (u: AdminUser) => {
    const status = u.status === "active" ? "inactive" : "active";
    try {
      await adminUpdateUserStatus(u.id, status);
      push("success", `${u.email} ${status}`);
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Status change failed");
    }
  };

  return (
    <section aria-label="Admin users" className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Users ({users.length})</h2>
        <button onClick={invite}
          className="px-3 py-1 bg-blue-600 text-white rounded text-sm">
          Invite user
        </button>
      </div>
      {error ? <ErrorBanner error={error} /> : (
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">Email</th>
              <th className="text-left p-2">Role</th>
              <th className="text-left p-2">Status</th>
              <th className="text-left p-2">Org</th>
              <th className="text-left p-2">Created</th>
              <th className="text-left p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-t border-gray-100">
                <td className="p-2">{u.email}</td>
                <td className="p-2">{u.role}</td>
                <td className="p-2">{u.status}</td>
                <td className="p-2">{u.organization_name ?? u.organization_id ?? "—"}</td>
                <td className="p-2">{u.created_at.slice(0, 10)}</td>
                <td className="p-2 space-x-2">
                  <button onClick={() => void toggleRole(u)}
                    className="text-blue-600 hover:underline">
                    {u.role === "admin" ? "Make analyst" : "Make admin"}
                  </button>
                  <button onClick={() => void toggleStatus(u)}
                    className="text-blue-600 hover:underline">
                    {u.status === "active" ? "Deactivate" : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function OrganizationsSection() {
  const [orgs, setOrgs] = useState<AdminOrganization[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await adminOrganizations(1, 50);
      setOrgs(resp.organizations);
    } catch (err) {
      setError(err instanceof BffError && err.status === 403
        ? "Admin role required to manage organizations."
        : err instanceof Error ? err.message : "Failed to load organizations");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const adjust = async (o: AdminOrganization) => {
    const amountStr = window.prompt(`Add how many credits to ${o.name}?`, "5");
    if (!amountStr) return;
    const amount = Number(amountStr);
    if (Number.isNaN(amount)) return;
    const reason = window.prompt("Reason", "Promotional credit") ?? "";
    try {
      await adminAdjustCredits(o.id, { operation: "add", amount, reason });
      push("success", `Adjusted credits for ${o.name}`);
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Credit adjust failed");
    }
  };

  return (
    <section aria-label="Admin organizations" className="space-y-3">
      <h2 className="font-semibold">Organizations ({orgs.length})</h2>
      {error ? <ErrorBanner error={error} /> : (
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">Name</th>
              <th className="text-left p-2">Tier</th>
              <th className="text-left p-2">Credits</th>
              <th className="text-left p-2">Users</th>
              <th className="text-left p-2">Created</th>
              <th className="text-left p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {orgs.map((o) => (
              <tr key={o.id} className="border-t border-gray-100">
                <td className="p-2">{o.name}</td>
                <td className="p-2">{o.license_tier}</td>
                <td className="p-2">{o.deal_credits_remaining}</td>
                <td className="p-2">{o.user_count}</td>
                <td className="p-2">{o.created_at.slice(0, 10)}</td>
                <td className="p-2">
                  <button onClick={() => void adjust(o)}
                    className="text-blue-600 hover:underline">
                    Adjust credits
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function LicensesSection() {
  const [tiers, setTiers] = useState<AdminLicenseTier[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void adminLicenseTiers()
      .then((r) => setTiers(r.tiers))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed"));
  }, []);

  return (
    <section aria-label="Admin license tiers" className="space-y-3">
      <h2 className="font-semibold">License tiers</h2>
      {error ? <ErrorBanner error={error} /> : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {tiers.map((t) => (
            <div key={t.id} className="border border-gray-200 rounded p-4">
              <h3 className="font-semibold capitalize">{t.name}</h3>
              <p className="text-sm text-gray-600">
                €{(t.monthly_price_cents / 100).toLocaleString()}/mo
              </p>
              <p className="text-sm">{t.included_deals} deals included</p>
              <p className="text-sm">
                €{(t.overage_price_cents / 100).toLocaleString()}/deal overage
              </p>
              <ul className="text-xs text-gray-500 mt-2">
                <li>portfolio_monitoring: {String(t.features.portfolio_monitoring)}</li>
                <li>dcf_model: {String(t.features.dcf_model)}</li>
                <li>lbo_model: {String(t.features.lbo_model)}</li>
                <li>sso: {String(t.features.sso)}</li>
                <li>max_users: {t.features.max_users}</li>
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function FeaturesSection() {
  const [features, setFeatures] = useState<AdminFeatureFlag[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await adminFeatures();
      setFeatures(resp.features);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load features");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const toggleGlobal = async (f: AdminFeatureFlag) => {
    try {
      await adminUpdateFeature(f.id, {
        enabled_globally: !f.enabled_globally,
        rollout_percentage: f.rollout_percentage,
      });
      push("success", `${f.name} ${f.enabled_globally ? "disabled" : "enabled"} globally`);
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Feature toggle failed");
    }
  };

  const setOverride = async (f: AdminFeatureFlag) => {
    const orgId = window.prompt("Organization ULID to override for");
    if (!orgId) return;
    const enabled = window.prompt("enabled? (true|false)", "true") === "true";
    try {
      await adminSetFeatureOverride(f.id, orgId, enabled);
      push("success", `Override set for ${f.name}`);
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Override failed");
    }
  };

  return (
    <section aria-label="Admin feature flags" className="space-y-3">
      <h2 className="font-semibold">Feature flags</h2>
      {error ? <ErrorBanner error={error} /> : (
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">Name</th>
              <th className="text-left p-2">Global</th>
              <th className="text-left p-2">Rollout %</th>
              <th className="text-left p-2">Overrides</th>
              <th className="text-left p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {features.map((f) => (
              <tr key={f.id} className="border-t border-gray-100">
                <td className="p-2">{f.name}</td>
                <td className="p-2">{String(f.enabled_globally)}</td>
                <td className="p-2">{f.rollout_percentage}</td>
                <td className="p-2">{f.override_count}</td>
                <td className="p-2 space-x-2">
                  <button onClick={() => void toggleGlobal(f)}
                    className="text-blue-600 hover:underline">
                    {f.enabled_globally ? "Disable global" : "Enable global"}
                  </button>
                  <button onClick={() => void setOverride(f)}
                    className="text-blue-600 hover:underline">
                    Set org override
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function AuditSection() {
  const [logs, setLogs] = useState<AdminAuditLog[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void adminAuditLogs({ limit: 50 })
      .then((r) => setLogs(r.logs))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed"));
  }, []);

  return (
    <section aria-label="Admin audit logs" className="space-y-3">
      <h2 className="font-semibold">Audit logs ({logs.length})</h2>
      {error ? <ErrorBanner error={error} /> : (
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">When</th>
              <th className="text-left p-2">Actor</th>
              <th className="text-left p-2">Action</th>
              <th className="text-left p-2">Resource</th>
            </tr>
          </thead>
          <tbody>
            {logs.map((l) => (
              <tr key={l.id} className="border-t border-gray-100">
                <td className="p-2">{l.created_at.slice(0, 19).replace("T", " ")}</td>
                <td className="p-2">{l.user_email ?? l.user_id ?? "—"}</td>
                <td className="p-2">{l.action}</td>
                <td className="p-2">{l.resource_type}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function SystemSection() {
  const [services, setServices] = useState<AdminServiceHealth[]>([]);
  const [providers, setProviders] = useState<AdminLLMProvider[]>([]);
  const [maintenance, setMaintenance] = useState<AdminMaintenanceState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const [s, p, m] = await Promise.all([
        adminSystemStatus(),
        adminLLMProviders(),
        adminGetMaintenance(),
      ]);
      setServices(s.services);
      setProviders(p.providers);
      setMaintenance(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load system");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const toggleMaintenance = async () => {
    if (!maintenance) return;
    try {
      await adminSetMaintenance({
        enabled: !maintenance.enabled,
        message: maintenance.enabled ? "" : "Scheduled maintenance",
        estimated_duration_minutes: 0,
      });
      push("success", `Maintenance ${maintenance.enabled ? "disabled" : "enabled"}`);
      void load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Maintenance toggle failed");
    }
  };

  return (
    <section aria-label="Admin system" className="space-y-4">
      <h2 className="font-semibold">System configuration</h2>
      {error ? <ErrorBanner error={error} /> : (
        <>
          <div>
            <h3 className="text-sm font-semibold">Service health</h3>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-2 mt-2">
              {services.map((s) => (
                <div key={s.name} className="border border-gray-200 rounded p-2 text-sm">
                  <span className="font-medium">{s.name}</span>
                  <span className={"ml-2 px-1.5 py-0.5 rounded text-xs " +
                    (s.status === "healthy" ? "bg-green-100 text-green-800"
                      : s.status === "degraded" ? "bg-amber-100 text-amber-800"
                      : "bg-red-100 text-red-800")}>
                    {s.status}
                  </span>
                </div>
              ))}
            </div>
          </div>
          <div>
            <h3 className="text-sm font-semibold">LLM providers</h3>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-2 mt-2">
              {providers.map((p) => (
                <div key={`${p.name}-${p.category}`}
                  className="border border-gray-200 rounded p-2 text-sm">
                  <span className="font-medium">{p.name}</span>
                  <span className="text-gray-500"> ({p.category})</span>
                  <span className="ml-2 text-xs">{p.status}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="border border-gray-200 rounded p-3">
            <h3 className="text-sm font-semibold">Maintenance mode</h3>
            <p className="text-sm text-gray-600">
              {maintenance?.enabled ? "Enabled" : "Disabled"}
              {maintenance?.message ? ` — ${maintenance.message}` : ""}
            </p>
            <button onClick={() => void toggleMaintenance()}
              className="mt-2 px-3 py-1 bg-blue-600 text-white rounded text-sm">
              {maintenance?.enabled ? "Disable" : "Enable"} maintenance
            </button>
          </div>
        </>
      )}
    </section>
  );
}

export function AdminPanel() {
  const [section, setSection] = useState<Section>("users");

  return (
    <div className="space-y-4">
      <nav role="tablist" aria-label="Admin sections"
        className="flex flex-wrap gap-2">
        {NAV.map((n) => (
          <button key={n.id} role="tab" aria-selected={section === n.id}
            onClick={() => setSection(n.id)}
            className={"px-3 py-1 rounded border text-sm " +
              (section === n.id
                ? "bg-blue-600 text-white border-blue-600"
                : "bg-white border-gray-300 hover:bg-gray-50")}>
            {n.label}
          </button>
        ))}
      </nav>
      {section === "users" && <UsersSection />}
      {section === "organizations" && <OrganizationsSection />}
      {section === "licenses" && <LicensesSection />}
      {section === "features" && <FeaturesSection />}
      {section === "audit" && <AuditSection />}
      {section === "billing" && <AdminBillingSection />}
      {section === "sso" && <AdminSsoSection />}
      {section === "system" && <SystemSection />}
      {section === "metrics" && <MetricsSection />}
    </div>
  );
}


function AdminSsoSection() {
  const [list, setList] = useState<AdminSsoList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      setList(await adminListSso());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const create = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const providerType = String(form.get("provider_type") || "saml") as "saml" | "oidc";
    const body = {
      organization_id: String(form.get("organization_id") || ""),
      provider_type: providerType,
      name: String(form.get("name") || ""),
      enabled: form.get("enabled") === "on",
      config:
        providerType === "saml"
          ? {
              entry_point: String(form.get("entry_point") || ""),
              certificate: String(form.get("certificate") || ""),
              issuer: String(form.get("issuer") || ""),
            }
          : {
              discovery_url: String(form.get("discovery_url") || ""),
              client_id: String(form.get("client_id") || ""),
              client_secret: String(form.get("client_secret") || ""),
            },
      attribute_mapping: { email: "email", name: "name", groups: "groups" },
    };
    setBusy(true);
    try {
      await adminCreateSso(body);
      push("success", "SSO configuration created");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Create failed");
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (id: string, enabled: boolean) => {
    setBusy(true);
    try {
      await adminUpdateSso(id, { enabled: !enabled });
      push("success", enabled ? "SSO disabled" : "SSO enabled");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    if (!window.confirm("Delete this SSO configuration?")) return;
    setBusy(true);
    try {
      await adminDeleteSso(id);
      push("success", "SSO configuration deleted");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Admin SSO" className="space-y-4">
      <h2 className="font-semibold">SSO configurations</h2>
      {error ? <ErrorBanner error={error} /> : !list ? (
        <p className="text-gray-500">Loading…</p>
      ) : (
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">Name</th>
              <th className="text-left p-2">Provider</th>
              <th className="text-left p-2">Org</th>
              <th className="text-left p-2">Enabled</th>
              <th className="text-left p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {list.configurations.map((c) => (
              <tr key={c.id} className="border-t border-gray-100">
                <td className="p-2">{c.name}</td>
                <td className="p-2 uppercase">{c.provider_type}</td>
                <td className="p-2 font-mono text-xs">{c.organization_id}</td>
                <td className="p-2">{c.enabled ? "Yes" : "No"}</td>
                <td className="p-2 space-x-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => toggle(c.id, c.enabled)}
                    className="px-2 py-0.5 rounded border border-gray-300 text-xs disabled:opacity-50"
                  >
                    {c.enabled ? "Disable" : "Enable"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => remove(c.id)}
                    className="px-2 py-0.5 rounded border border-red-300 text-red-700 text-xs disabled:opacity-50"
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {list.configurations.length === 0 && (
              <tr><td colSpan={5} className="p-2 text-gray-500">No SSO configurations yet.</td></tr>
            )}
          </tbody>
        </table>
      )}

      <details className="rounded border border-gray-200 bg-white p-4">
        <summary className="cursor-pointer font-medium text-sm">Add SSO configuration</summary>
        <form onSubmit={create} className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
          <label className="block">
            Organization id
            <input name="organization_id" required
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <label className="block">
            Name
            <input name="name" required
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <label className="block">
            Provider
            <select name="provider_type" defaultValue="saml"
              className="block w-full border border-gray-300 rounded px-2 py-1">
              <option value="saml">SAML</option>
              <option value="oidc">OIDC</option>
            </select>
          </label>
          <label className="block flex items-center gap-2 mt-6">
            <input type="checkbox" name="enabled" defaultChecked /> Enabled
          </label>
          <label className="block md:col-span-2">
            SAML entry_point
            <input name="entry_point"
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <label className="block">
            SAML certificate
            <input name="certificate"
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <label className="block">
            SAML issuer
            <input name="issuer"
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <label className="block md:col-span-2">
            OIDC discovery_url
            <input name="discovery_url"
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <label className="block">
            OIDC client_id
            <input name="client_id"
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <label className="block">
            OIDC client_secret
            <input name="client_secret"
              className="block w-full border border-gray-300 rounded px-2 py-1" />
          </label>
          <div className="md:col-span-2">
            <button type="submit" disabled={busy}
              className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50">
              Create
            </button>
          </div>
        </form>
      </details>
    </section>
  );
}

function MetricsSection() {
  // AGENTS_24/25: the screened→full conversion funnel (the sales metric) and
  // benchmark corpus growth (the moat metric). Each stat is null when its
  // service was unreachable — render the one that loaded.
  const [metrics, setMetrics] = useState<AdminMetrics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void adminMetrics()
      .then(setMetrics)
      .catch((err) => setError(err instanceof BffError && err.status === 403
        ? "Admin role required to view metrics."
        : err instanceof Error ? err.message : "Failed to load metrics"));
  }, []);

  return (
    <section aria-label="Admin metrics" className="space-y-4">
      <h2 className="font-semibold">Growth metrics</h2>
      {error ? <ErrorBanner error={error} /> : !metrics ? (
        <p className="text-gray-500">Loading…</p>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="border border-gray-200 rounded p-4">
            <h3 className="text-sm font-semibold">Screening → full conversion</h3>
            {metrics.conversion ? (
              <>
                <p className="text-3xl font-bold mt-2">
                  {Math.round(metrics.conversion.conversion_rate * 100)}%
                </p>
                <p className="text-sm text-gray-600">
                  {metrics.conversion.converted} of {metrics.conversion.screened} screened
                  deals upgraded to full diligence
                </p>
              </>
            ) : (
              <p className="text-sm text-gray-500 mt-2">Unavailable (agents service unreachable)</p>
            )}
          </div>
          <div className="border border-gray-200 rounded p-4">
            <h3 className="text-sm font-semibold">Benchmark corpus</h3>
            {metrics.corpus ? (
              <>
                <p className="text-3xl font-bold mt-2">
                  {metrics.corpus.total_observations.toLocaleString()}
                </p>
                <p className="text-sm text-gray-600">
                  anonymous observations across {metrics.corpus.buckets} sector buckets
                </p>
                <ul className="text-xs text-gray-500 mt-2">
                  {Object.entries(metrics.corpus.by_source).map(([source, n]) => (
                    <li key={source}>{source}: {n}</li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="text-sm text-gray-500 mt-2">Unavailable (rules service unreachable)</p>
            )}
          </div>
          <div className="border border-gray-200 rounded p-4 md:col-span-2">
            <h3 className="text-sm font-semibold">Usage (renewal view)</h3>
            {metrics.usage ? (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-2 text-sm">
                <div>
                  <p className="text-2xl font-bold">{metrics.usage.deals}</p>
                  <p className="text-gray-600">deals touched</p>
                </div>
                <div>
                  <p className="text-2xl font-bold">{metrics.usage.runs}</p>
                  <p className="text-gray-600">
                    runs ({metrics.usage.screening_runs} screening / {metrics.usage.full_runs} full)
                  </p>
                </div>
                <div>
                  <p className="text-2xl font-bold">{metrics.usage.runs_this_quarter}</p>
                  <p className="text-gray-600">runs this quarter</p>
                </div>
                <div>
                  <p className={"text-2xl font-bold " +
                    (metrics.usage.qoq_delta >= 0 ? "text-green-700" : "text-red-700")}>
                    {metrics.usage.qoq_delta >= 0 ? "+" : ""}{metrics.usage.qoq_delta}
                  </p>
                  <p className="text-gray-600">
                    QoQ (prev: {metrics.usage.runs_prev_quarter})
                  </p>
                </div>
              </div>
            ) : (
              <p className="text-sm text-gray-500 mt-2">Unavailable (agents service unreachable)</p>
            )}
          </div>
          <div className="border border-gray-200 rounded p-4 md:col-span-2">
            <QuoteTool />
          </div>
          <div className="border border-gray-200 rounded p-4 md:col-span-2">
            <h3 className="text-sm font-semibold">Unit economics (gross margin per product)</h3>
            {metrics.economics && Object.keys(metrics.economics.products).length > 0 ? (
              <table className="w-full text-sm mt-2">
                <thead>
                  <tr className="text-left text-gray-500 text-xs">
                    <th>Product</th>
                    <th>Runs</th>
                    <th>Mean cost</th>
                    <th>Price</th>
                    <th>Gross margin</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(metrics.economics.products).map(([product, p]) => (
                    <tr key={product} className="border-t border-gray-100">
                      <td className="capitalize">{product}</td>
                      <td>{p.runs}</td>
                      <td>{eurCents(p.mean_cost_eur_cents)}</td>
                      <td>{p.price_eur_cents != null ? eurCents(p.price_eur_cents) : "—"}</td>
                      <td className="font-semibold">
                        {p.gross_margin_pct != null ? `${Math.round(p.gross_margin_pct * 100)}%` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="text-sm text-gray-500 mt-2">
                Unavailable (no runs recorded yet, or agents service unreachable)
              </p>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function QuoteTool() {
  // AGENTS_28.4: revenue band × doc volume × depth → the deterministic quote
  // (clamped to the PRD's published EUR 4.5–38k band). A sales call tool.
  const [band, setBand] = useState("10-50m");
  const [docs, setDocs] = useState(12);
  const [depth, setDepth] = useState("standard");
  const [quote, setQuote] = useState<AdminQuote | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    try {
      setQuote(await adminQuote(band, docs, depth));
    } catch (err) {
      setQuote(null);
      setError(err instanceof Error ? err.message : "Quote failed");
    }
  };

  return (
    <>
      <h3 className="text-sm font-semibold">Engagement quote (sales tool)</h3>
      <form onSubmit={run} className="flex flex-wrap items-end gap-3 mt-2 text-sm">
        <label className="block">
          Target revenue
          <select value={band} onChange={(e) => setBand(e.target.value)}
            className="block border border-gray-300 rounded px-2 py-1">
            <option value="<10m">&lt; EUR 10m</option>
            <option value="10-50m">EUR 10–50m</option>
            <option value="50-250m">EUR 50–250m</option>
            <option value=">250m">&gt; EUR 250m</option>
          </select>
        </label>
        <label className="block">
          Documents
          <input type="number" min={0} value={docs}
            onChange={(e) => setDocs(Number(e.target.value))}
            className="block w-24 border border-gray-300 rounded px-2 py-1" />
        </label>
        <label className="block">
          Depth
          <select value={depth} onChange={(e) => setDepth(e.target.value)}
            className="block border border-gray-300 rounded px-2 py-1">
            <option value="screening">Screening</option>
            <option value="standard">Standard</option>
            <option value="deep">Deep</option>
          </select>
        </label>
        <button type="submit"
          className="px-3 py-1 bg-blue-600 text-white rounded text-sm">
          Quote
        </button>
        {quote && (
          <p className="text-2xl font-bold ml-2" data-testid="quote-result">
            {eurCents(quote.quote_cents)}
          </p>
        )}
      </form>
      {error && <ErrorBanner error={error} />}
    </>
  );
}

function eurCents(cents: number): string {
  return (cents / 100).toLocaleString("en", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 2,
  });
}

function AdminBillingSection() {
  const [accounts, setAccounts] = useState<AdminBillingAccounts | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void adminBillingAccounts({ limit: 50 })
      .then(setAccounts)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed"));
  }, []);

  return (
    <section aria-label="Admin billing" className="space-y-3">
      <h2 className="font-semibold">Billing accounts</h2>
      {error ? <ErrorBanner error={error} /> : !accounts ? (
        <p className="text-gray-500">Loading…</p>
      ) : (
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">Org</th>
              <th className="text-left p-2">Tier</th>
              <th className="text-left p-2">Status</th>
              <th className="text-left p-2">Revenue (cents)</th>
            </tr>
          </thead>
          <tbody>
            {accounts.accounts.map((a) => (
              <tr key={a.id} className="border-t border-gray-100">
                <td className="p-2">{a.organization_name ?? a.organization_id}</td>
                <td className="p-2 capitalize">{a.tier}</td>
                <td className="p-2">{a.subscription_status}</td>
                <td className="p-2">{a.total_revenue_cents}</td>
              </tr>
            ))}
            {accounts.accounts.length === 0 && (
              <tr><td colSpan={4} className="p-2 text-gray-500">No billing accounts yet.</td></tr>
            )}
          </tbody>
        </table>
      )}
    </section>
  );
}
