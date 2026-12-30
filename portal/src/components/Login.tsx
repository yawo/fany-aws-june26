import { useState } from "react";
import { login } from "../lib/bff";
import { ThemeToggle } from "./ThemeToggle";

interface Props {
  onLoggedIn: () => void;
}

export function Login({ onLoggedIn }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await login(email, password);
      onLoggedIn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="fany-login">
      <div className="fany-login__layout fade-in">
        <section className="fany-login__cover" aria-hidden="true">
          <span className="fany-login__cover-brand">
            <svg width="40" height="40" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="rgba(253,251,245,0.16)"/><path d="M10 8h12M10 8v16M10 16h9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" fill="none"/></svg>
            Fany
          </span>
          <p className="fany-login__cover-line">
            Every adjusted number, traced back to its evidence.
          </p>
          <ul className="fany-login__cover-list">
            <li>Adjusted financials &amp; EBITDA bridge</li>
            <li>Five diligence workstreams, cited findings</li>
            <li>Documents you can read, not just store</li>
          </ul>
        </section>
        <div className="fany-login__card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "1.75rem" }}>
            <div>
              <h1 className="fany-login__title">Welcome back</h1>
              <p className="fany-login__subtitle">Sign in to your deal workspace</p>
            </div>
            <ThemeToggle />
          </div>

          <form onSubmit={submit} className="fany-stack" style={{ gap: "1rem" }}>
            <div>
              <label className="fany-label" htmlFor="login-email">Email</label>
              <input id="login-email" required type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} className="fany-input" />
            </div>
            <div>
              <label className="fany-label" htmlFor="login-password">Password</label>
              <input id="login-password" required type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className="fany-input" />
            </div>

            {error && (
              <p role="alert" style={{ color: "var(--text-danger)", background: "var(--bg-danger-subtle)", border: "1px solid var(--bg-danger)", borderRadius: "var(--radius-md)", padding: "0.6rem 0.8rem", fontSize: "0.85rem", margin: 0 }}>{error}</p>
            )}

            <button type="submit" disabled={loading} className="fany-btn fany-btn--primary" style={{ width: "100%", justifyContent: "center", padding: "0.72rem" }}>
              {loading ? "Signing in…" : "Sign in"}
            </button>

            <div className="fany-login__divider"><span>or</span></div>

            <a href="/auth/google" className="fany-btn fany-btn--secondary" style={{ width: "100%", justifyContent: "center", textDecoration: "none", padding: "0.72rem" }}>
              Sign in with Google
            </a>
          </form>
        </div>
      </div>
    </main>
  );
}
