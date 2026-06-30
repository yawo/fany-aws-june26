// Teams page (AGENTS_17): team list + create-team prompt. Pure presentation
// over /bff/teams/*; the BFF resolves the principal and forwards it as
// X-User-Id/X-User-Role/X-User-Org so the teams service enforces RBAC
// server-side. Non-admin callers get 403 on create; members only see their own
// teams (the service scopes list_teams to membership for non-admins).
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  createTeam,
  listTeams,
  type TeamListItem,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";
import { TeamDetail } from "./teams/TeamDetail";

export function Teams() {
  const [teams, setTeams] = useState<TeamListItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const resp = await listTeams();
      setTeams(resp.teams);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to manage teams.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load teams");
      }
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      await createTeam({ name: name.trim(), description: description.trim() || null });
      setName("");
      setDescription("");
      push("success", "Team created");
      await load();
    } catch (err) {
      if (err instanceof BffError && err.status === 403) {
        push("error", "Only admins can create teams.");
      } else {
        push("error", err instanceof Error ? err.message : "Failed to create team");
      }
    } finally {
      setBusy(false);
    }
  };

  if (selectedId) {
    return (
      <TeamDetail
        teamId={selectedId}
        onBack={() => {
          setSelectedId(null);
          void load();
        }}
      />
    );
  }

  return (
    <section aria-label="Teams" className="space-y-6">
      <h2 className="font-semibold text-lg">Teams</h2>
      {error ? (
        <p role="alert" className="text-red-600">{error}</p>
      ) : teams.length === 0 ? (
        <p className="text-gray-500">No teams yet. Create one to assign deals + members.</p>
      ) : (
        <ul className="divide-y divide-gray-200 border border-gray-200 rounded">
          {teams.map((t) => (
            <li key={t.id}>
              <button
                onClick={() => setSelectedId(t.id)}
                className="w-full text-left p-3 hover:bg-gray-50 flex items-center justify-between"
              >
                <span>
                  <span className="font-medium">{t.name}</span>
                  {t.description ? (
                    <span className="text-gray-500"> — {t.description}</span>
                  ) : null}
                </span>
                <span className="text-sm text-gray-500">
                  {t.member_count} members · {t.deal_count} deals
                  {t.my_role ? ` · ${t.my_role}` : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <details className="border border-gray-200 rounded p-3">
        <summary className="cursor-pointer font-medium">Create team (admin)</summary>
        <form onSubmit={create} className="mt-3 space-y-2">
          <label className="block text-sm">
            Name
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="block w-full border border-gray-300 rounded px-2 py-1"
              placeholder="M&A Team"
            />
          </label>
          <label className="block text-sm">
            Description
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="block w-full border border-gray-300 rounded px-2 py-1"
              placeholder="Mergers and acquisitions focus"
            />
          </label>
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50"
          >
            {busy ? "Creating…" : "Create"}
          </button>
        </form>
      </details>
    </section>
  );
}
