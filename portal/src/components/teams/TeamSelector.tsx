// Team selector component (AGENTS_17 §2.7): dropdown for filtering deals by
// team or assigning a deal to a team at creation time. Loads the caller's
// teams via /bff/teams; "All deals" maps to a null team id.
import { useEffect, useState } from "react";
import { BffError, listTeams, type TeamListItem } from "../../lib/bff";

interface Props {
  selectedTeamId: string | null;
  onChange: (teamId: string | null) => void;
  label?: string;
}

export function TeamSelector({ selectedTeamId, onChange, label }: Props) {
  const [teams, setTeams] = useState<TeamListItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const resp = await listTeams();
        if (!cancelled) setTeams(resp.teams);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof BffError && err.status === 401) {
          setError("Sign in to pick a team.");
        } else {
          setError(err instanceof Error ? err.message : "Failed to load teams");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) {
    return <p className="text-sm text-red-600">{error}</p>;
  }

  return (
    <label className="block text-sm">
      {label ?? "Team"}
      <select
        value={selectedTeamId ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
        className="block w-full border border-gray-300 rounded px-2 py-1"
      >
        <option value="">All deals</option>
        {teams.map((t) => (
          <option key={t.id} value={t.id}>
            {t.name} ({t.member_count} members)
          </option>
        ))}
      </select>
    </label>
  );
}
