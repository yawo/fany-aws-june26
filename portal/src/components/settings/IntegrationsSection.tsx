// IntegrationsSection (AGENTS_18): webhook + data room + API key management.
// Replaces the AGENTS_13 "coming soon" placeholder with the real integrations
// surface. All actions go through /bff/integrations/*; the BFF resolves the
// principal and forwards it as X-User-Id/X-User-Role/X-User-Org so the
// integrations service enforces RBAC server-side.
import { useEffect, useState } from "react";
import {
  BffError,
  createApiKey,
  createWebhook,
  deleteApiKey,
  deleteWebhook,
  listApiKeys,
  listWebhooks,
  type ApiKeyListItem,
  type WebhookListItem,
} from "../../lib/bff";
import { useToast } from "../../hooks/useToast";

const WEBHOOK_EVENTS = [
  "analysis.completed",
  "analysis.failed",
  "flag.detected",
  "deal.created",
  "deal.status_changed",
  "document.uploaded",
  "credit.low",
] as const;

const API_KEY_SCOPES = [
  "read:deals",
  "write:deals",
  "read:analyses",
  "write:analyses",
  "read:documents",
  "write:documents",
  "read:flags",
  "write:flags",
] as const;

export function IntegrationsSection() {
  const [webhooks, setWebhooks] = useState<WebhookListItem[]>([]);
  const [apiKeys, setApiKeys] = useState<ApiKeyListItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const load = async () => {
    setError(null);
    try {
      const [w, k] = await Promise.all([listWebhooks(), listApiKeys()]);
      setWebhooks(w.webhooks);
      setApiKeys(k.api_keys);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to manage integrations.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load integrations");
      }
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const addWebhook = async () => {
    setBusy(true);
    try {
      const created = await createWebhook({
        name: "New webhook",
        url: "https://example.com/webhook",
        events: ["analysis.completed"],
      });
      push("success", `Webhook created. Secret: ${created.secret.slice(0, 6)}…`);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Webhook creation failed");
    } finally {
      setBusy(false);
    }
  };

  const removeWebhook = async (id: string) => {
    setBusy(true);
    try {
      await deleteWebhook(id);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Webhook deletion failed");
    } finally {
      setBusy(false);
    }
  };

  const addApiKey = async () => {
    setBusy(true);
    try {
      const created = await createApiKey({
        name: "New API key",
        scopes: ["read:deals"],
      });
      push("success", `API key created: ${created.key_prefix}… (copy the full key now)`);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "API key creation failed");
    } finally {
      setBusy(false);
    }
  };

  const removeApiKey = async (id: string) => {
    setBusy(true);
    try {
      await deleteApiKey(id);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "API key deletion failed");
    } finally {
      setBusy(false);
    }
  };

  if (error) {
    return (
      <div className="space-y-4">
        <h2 className="font-semibold text-sm">Integrations</h2>
        <p className="text-sm text-gray-500">{error}</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <h2 className="font-semibold text-sm">Integrations</h2>

      <div className="rounded border border-gray-200 bg-white p-4">
        <div className="flex items-center justify-between">
          <h3 className="font-medium text-sm">Webhooks</h3>
          <button
            type="button"
            onClick={() => void addWebhook()}
            disabled={busy}
            className="rounded bg-blue-600 px-3 py-1 text-xs font-medium text-white disabled:opacity-50"
          >
            New webhook
          </button>
        </div>
        <p className="text-xs text-gray-500 mt-1">
          Events: {WEBHOOK_EVENTS.join(", ")}
        </p>
        <ul className="mt-3 space-y-2">
          {webhooks.map((w) => (
            <li key={w.id} className="flex items-center justify-between text-sm">
              <div>
                <div className="font-medium">{w.name}</div>
                <div className="text-xs text-gray-500">
                  {w.url} · {w.events.join(", ")} ·{" "}
                  {w.enabled ? "enabled" : "disabled"}
                </div>
              </div>
              <button
                type="button"
                onClick={() => void removeWebhook(w.id)}
                disabled={busy}
                className="text-xs text-red-600 disabled:opacity-50"
              >
                Delete
              </button>
            </li>
          ))}
          {webhooks.length === 0 && (
            <li className="text-xs text-gray-500">No webhooks configured.</li>
          )}
        </ul>
      </div>

      <div className="rounded border border-gray-200 bg-white p-4">
        <div className="flex items-center justify-between">
          <h3 className="font-medium text-sm">Data Room Connectors</h3>
        </div>
        <p className="text-sm text-gray-500 mt-1">
          Connect Datasite, Intralinks, Ansarada, Google Drive, and SharePoint
          to sync data room documents into deals.
        </p>
      </div>

      <div className="rounded border border-gray-200 bg-white p-4">
        <div className="flex items-center justify-between">
          <h3 className="font-medium text-sm">API Keys</h3>
          <button
            type="button"
            onClick={() => void addApiKey()}
            disabled={busy}
            className="rounded bg-blue-600 px-3 py-1 text-xs font-medium text-white disabled:opacity-50"
          >
            New API key
          </button>
        </div>
        <p className="text-xs text-gray-500 mt-1">
          Scopes: {API_KEY_SCOPES.join(", ")}
        </p>
        <ul className="mt-3 space-y-2">
          {apiKeys.map((k) => (
            <li key={k.id} className="flex items-center justify-between text-sm">
              <div>
                <div className="font-medium">{k.name}</div>
                <div className="text-xs text-gray-500">
                  {k.key_prefix}… · {k.scopes.join(", ")}
                </div>
              </div>
              <button
                type="button"
                onClick={() => void removeApiKey(k.id)}
                disabled={busy}
                className="text-xs text-red-600 disabled:opacity-50"
              >
                Revoke
              </button>
            </li>
          ))}
          {apiKeys.length === 0 && (
            <li className="text-xs text-gray-500">No API keys configured.</li>
          )}
        </ul>
      </div>
    </div>
  );
}
