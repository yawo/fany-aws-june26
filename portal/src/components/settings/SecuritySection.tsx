// SecuritySection (AGENTS_16): MFA settings UI. Shows the MFA status card,
// the setup flow (secret + QR URL + backup codes), and the disable form.
// All actions go through /auth/mfa/* (the auth service issues the JWT the
// BFF verifies); the BFF forwards the principal as X-User-Id/X-User-Role.
//
// v1: the SPA calls /auth/mfa/* directly on the auth service origin because
// the BFF does not proxy MFA (the auth service is the IdP). The documented
// production upgrade routes MFA through /bff/auth/mfa/* so the browser only
// sees one origin; the contract is stable.
import { useState } from "react";
import { BffError, getAccessToken } from "../../lib/bff";
import { useToast } from "../../hooks/useToast";

interface MfaSetup {
  secret: string;
  qr_code_url: string;
  backup_codes: string[];
}

const AUTH_BASE = (import.meta as unknown as { env?: Record<string, string> }).env
  ?.VITE_AUTH_BASE_URL;

function authUrl(path: string): string {
  if (AUTH_BASE) return AUTH_BASE.replace(/\/$/, "") + path;
  // Dev fallback: same origin (vite dev proxy) — the BFF proxy mounts /auth/*.
  return path;
}

async function authRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getAccessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(authUrl(path), { ...init, headers });
  if (!resp.ok) {
    let detail = `${resp.status}`;
    try {
      const body = await resp.json();
      detail = body.detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new BffError(detail, resp.status);
  }
  return (await resp.json()) as T;
}

export function SecuritySection() {
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [code, setCode] = useState("");
  const [disableCode, setDisableCode] = useState("");
  const [disablePassword, setDisablePassword] = useState("");
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const enable = async () => {
    setBusy(true);
    try {
      const s = await authRequest<MfaSetup>("/auth/mfa/enable", { method: "POST" });
      setSetup(s);
      setEnabled(false);
    } catch (err) {
      push("error", err instanceof Error ? err.message : "MFA enable failed");
    } finally {
      setBusy(false);
    }
  };

  const verify = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await authRequest<{ verified: boolean; recovery_codes_remaining: number }>(
        "/auth/mfa/verify",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code }),
        },
      );
      setEnabled(r.verified);
      if (r.verified) push("success", "MFA enabled");
      setCode("");
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Verify failed");
    } finally {
      setBusy(false);
    }
  };

  const disable = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await authRequest("/auth/mfa/disable", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: disablePassword, code: disableCode }),
      });
      setEnabled(false);
      setSetup(null);
      push("success", "MFA disabled");
      setDisableCode("");
      setDisablePassword("");
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Disable failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Security" className="space-y-4">
      <MfaStatusCard enabled={enabled} />
      {setup ? (
        <MfaSetupFlow
          setup={setup}
          code={code}
          onCode={setCode}
          onVerify={verify}
          busy={busy}
        />
      ) : (
        <div className="rounded border border-gray-200 bg-white p-4">
          <button
            type="button"
            onClick={enable}
            disabled={busy}
            className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50"
          >
            {enabled ? "Reset MFA" : "Enable MFA"}
          </button>
        </div>
      )}
      {enabled && (
        <form onSubmit={disable} className="rounded border border-gray-200 bg-white p-4 space-y-3">
          <h2 className="font-semibold text-sm">Disable MFA</h2>
          <label className="block text-sm">
            Current password
            <input
              type="password"
              value={disablePassword}
              onChange={(e) => setDisablePassword(e.target.value)}
              required
              className="block w-full max-w-md border border-gray-300 rounded px-2 py-1"
            />
          </label>
          <label className="block text-sm">
            TOTP code or backup code
            <input
              type="text"
              value={disableCode}
              onChange={(e) => setDisableCode(e.target.value)}
              required
              className="block w-full max-w-md border border-gray-300 rounded px-2 py-1"
            />
          </label>
          <button
            type="submit"
            disabled={busy}
            className="px-3 py-1.5 rounded border border-red-300 text-red-700 text-sm hover:bg-red-50 disabled:opacity-50"
          >
            Disable MFA
          </button>
        </form>
      )}
    </section>
  );
}

function MfaStatusCard({ enabled }: { enabled: boolean | null }) {
  const label =
    enabled === null ? "Not set up" : enabled ? "Enabled" : "Pending verification";
  return (
    <div className="rounded border border-gray-200 bg-white p-4">
      <div className="flex items-baseline justify-between">
        <h2 className="font-semibold text-sm">Multi-factor authentication</h2>
        <span className="text-xs uppercase tracking-wide text-gray-500">{label}</span>
      </div>
      <p className="text-sm text-gray-500 mt-1">
        Add a TOTP authenticator (Google Authenticator, 1Password, …) so a stolen
        password alone cannot sign in.
      </p>
    </div>
  );
}

function MfaSetupFlow({
  setup,
  code,
  onCode,
  onVerify,
  busy,
}: {
  setup: MfaSetup;
  code: string;
  onCode: (v: string) => void;
  onVerify: (e: React.FormEvent) => void;
  busy: boolean;
}) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="rounded border border-gray-200 bg-white p-4 space-y-3">
      <h2 className="font-semibold text-sm">Set up MFA</h2>
      <ol className="text-sm text-gray-700 list-decimal pl-5 space-y-1">
        <li>Scan the QR code below with your authenticator app.</li>
        <li>Enter the 6-digit code the app shows to confirm.</li>
        <li>Save the backup codes — they are shown once.</li>
      </ol>
      <div className="rounded border border-gray-100 bg-gray-50 p-2 break-all text-xs font-mono">
        {setup.qr_code_url}
      </div>
      <details className="text-xs">
        <summary className="cursor-pointer text-blue-600">Show secret</summary>
        <div className="mt-1 flex items-center gap-2">
          <code className="font-mono">{setup.secret}</code>
          <button
            type="button"
            onClick={() => {
              navigator.clipboard.writeText(setup.secret).then(
                () => {
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1500);
                },
                () => undefined,
              );
            }}
            className="px-2 py-0.5 rounded border border-gray-300"
          >
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      </details>
      <form onSubmit={onVerify} className="flex items-end gap-2">
        <label className="block text-sm flex-1">
          Verification code
          <input
            type="text"
            inputMode="numeric"
            value={code}
            onChange={(e) => onCode(e.target.value)}
            required
            pattern="[0-9]{6}"
            className="block w-full max-w-xs border border-gray-300 rounded px-2 py-1"
          />
        </label>
        <button
          type="submit"
          disabled={busy}
          className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50"
        >
          {busy ? "Verifying…" : "Verify"}
        </button>
      </form>
      <BackupCodesDisplay codes={setup.backup_codes} />
    </div>
  );
}

function BackupCodesDisplay({ codes }: { codes: string[] }) {
  return (
    <div className="rounded border border-amber-200 bg-amber-50 p-3">
      <h3 className="font-medium text-sm">Backup codes</h3>
      <p className="text-xs text-gray-600 mt-1">
        Each code works once. Store them somewhere safe.
      </p>
      <ul className="mt-2 grid grid-cols-2 gap-1 text-xs font-mono">
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
    </div>
  );
}
