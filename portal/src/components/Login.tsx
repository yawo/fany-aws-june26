// Login (AGENTS_10 v1): email magic-link is heavier than the MVP needs, so v1
// takes a user_id + client_id and exchanges them for a BFF bearer token. See
// docs/portal_auth.md for the OIDC upgrade path.
import { useState } from "react";
import { login } from "../lib/bff";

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
      const deals = dealIds
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      await login(userId, clientId, deals);
      onLoggedIn(userId, clientId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <form
      onSubmit={submit}
      className="max-w-sm mx-auto space-y-3 p-6 border border-gray-200 rounded"
    >
      <h1 className="text-xl font-semibold">Fany — sign in</h1>
      <label className="block text-sm">
        User id
        <input
          required
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          className="block w-full border border-gray-300 rounded px-2 py-1"
        />
      </label>
      <label className="block text-sm">
        Client id
        <input
          required
          value={clientId}
          onChange={(e) => setClientId(e.target.value)}
          className="block w-full border border-gray-300 rounded px-2 py-1"
        />
      </label>
      <label className="block text-sm">
        Deal ids (comma-separated, optional)
        <input
          value={dealIds}
          onChange={(e) => setDealIds(e.target.value)}
          className="block w-full border border-gray-300 rounded px-2 py-1"
        />
      </label>
      {error && <p className="text-red-600 text-sm">{error}</p>}
      <button
        type="submit"
        disabled={loading}
        className="w-full px-3 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
      >
        {loading ? "Signing in…" : "Sign in"}
      </button>
      <div className="relative py-1">
        <div className="absolute inset-0 flex items-center" aria-hidden="true">
          <div className="w-full border-t border-gray-200" />
        </div>
        <div className="relative flex justify-center">
          <span className="bg-white px-2 text-xs text-gray-400">or</span>
        </div>
      </div>
      <a
        href="/auth/google"
        className="block w-full px-3 py-2 text-center border border-gray-300 rounded hover:bg-gray-50 text-sm"
      >
        Sign in with Google
      </a>
      <p className="text-xs text-gray-400">
        v1 uses a signed bearer token; OIDC is the documented production path.
      </p>
    </form>
  );
}
