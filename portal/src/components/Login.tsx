import { useState } from "react";
import { login } from "../lib/bff";
import { ThemeToggle } from "./ThemeToggle";

interface Props {
  onLoggedIn: (userId: string, clientId: string) => void;
}

export function Login({ onLoggedIn }: Props) {
  const [userId, setUserId] = useState("");
  const [clientId, setClientId] = useState("");
  const [dealIds, setDealIds] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const deals = dealIds.split(",").map((s) => s.trim()).filter(Boolean);
      await login(userId, clientId, deals);
      onLoggedIn(userId, clientId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="fany-login">
      <div className="fany-login__card fade-in">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "1.5rem" }}>
          <div>
            <h1 className="fany-login__title">Fany</h1>
            <p className="fany-login__subtitle">Sign in to your deal workspace</p>
          </div>
          <ThemeToggle />
        </div>

        <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <div>
            <label className="fany-label">User ID</label>
            <input required value={userId} onChange={(e) => setUserId(e.target.value)} className="fany-input" />
          </div>
          <div>
            <label className="fany-label">Client ID</label>
            <input required value={clientId} onChange={(e) => setClientId(e.target.value)} className="fany-input" />
          </div>
          <div>
            <label className="fany-label">Deal IDs (comma-separated, optional)</label>
            <input value={dealIds} onChange={(e) => setDealIds(e.target.value)} className="fany-input fany-input--mono" />
          </div>

          {error && (
            <p style={{ color: "var(--text-danger)", fontSize: "0.82rem", margin: 0 }}>{error}</p>
          )}

          <button type="submit" disabled={loading} className="fany-btn fany-btn--primary" style={{ width: "100%", justifyContent: "center", padding: "0.7rem" }}>
            {loading ? "Signing in…" : "Sign in"}
          </button>

          <div className="fany-login__divider"><span>or</span></div>

          <a href="/auth/google" className="fany-btn fany-btn--secondary" style={{ width: "100%", justifyContent: "center", textDecoration: "none" }}>
            Sign in with Google
          </a>

          <p style={{ fontSize: "0.7rem", color: "var(--text-tertiary)", textAlign: "center", margin: 0 }}>
            v1 uses a signed bearer token · OIDC is the production path
          </p>
        </form>
      </div>
    </main>
  );
}
