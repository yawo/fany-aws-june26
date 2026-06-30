// Team detail page (AGENTS_17 §2.6): members table, deals table, role
// management, deal assignment, and permission-gated actions. Pure presentation
// over /bff/teams/{id}/*; the BFF forwards the principal so the teams service
// enforces RBAC server-side (non-members get 403).
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  addTeamMember,
  assignTeamDeals,
  getTeam,
  hasPermission,
  listTeamDeals,
  removeTeamMember,
  updateTeamMemberRole,
  type TeamDealSummary,
  type TeamDetail as TeamDetailType,
  type TeamRole,
} from "../../lib/bff";
import { useToast } from "../../hooks/useToast";

interface Props {
  teamId: string;
  onBack: () => void;
}

export function TeamDetail({ teamId, onBack }: Props) {
  const [team, setTeam] = useState<TeamDetailType | null>(null);
  const [deals, setDeals] = useState<TeamDealSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [newMemberId, setNewMemberId] = useState("");
  const [newDealIds, setNewDealIds] = useState("");
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const [t, d] = await Promise.all([getTeam(teamId), listTeamDeals(teamId)]);
      setTeam(t);
      setDeals(d.deals);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to view this team.");
      } else if (err instanceof BffError && err.status === 403) {
        setError("You are not a member of this team.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load team");
      }
    }
  }, [teamId]);

  useEffect(() => {
    void load();
  }, [load]);

  const canInvite = team ? hasPermission(team.my_permissions, "members.invite") : false;
  const canManageRole = team ? hasPermission(team.my_permissions, "members.manage_role") : false;
  const canRemove = team ? hasPermission(team.my_permissions, "members.remove") : false;
  const canAssignDeals = team ? hasPermission(team.my_permissions, "deals.write") : false;

  const addMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newMemberId.trim()) return;
    try {
      await addTeamMember(teamId, { user_id: newMemberId.trim(), role: "member" });
      setNewMemberId("");
      push("success", "Member added");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Failed to add member");
    }
  };

  const changeRole = async (userId: string, role: TeamRole) => {
    try {
      await updateTeamMemberRole(teamId, userId, role);
      push("success", "Role updated");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Failed to update role");
    }
  };

  const removeMember = async (userId: string) => {
    try {
      await removeTeamMember(teamId, userId);
      push("success", "Member removed");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Failed to remove member");
    }
  };

  const assignDeals = async (e: React.FormEvent) => {
    e.preventDefault();
    const ids = newDealIds
      .split(/[\s,]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (ids.length === 0) return;
    try {
      const resp = await assignTeamDeals(teamId, ids);
      setNewDealIds("");
      push("success", `Assigned ${resp.assigned_count} deal(s)`);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Failed to assign deals");
    }
  };

  if (error) {
    return (
      <section aria-label="Team detail" className="space-y-4">
        <button onClick={onBack} className="text-blue-600 hover:underline text-sm">
          ← Back to teams
        </button>
        <p role="alert" className="text-red-600">{error}</p>
      </section>
    );
  }

  if (!team) {
    return (
      <section aria-label="Team detail" className="space-y-4">
        <button onClick={onBack} className="text-blue-600 hover:underline text-sm">
          ← Back to teams
        </button>
        <p className="text-gray-500">Loading team…</p>
      </section>
    );
  }

  return (
    <section aria-label="Team detail" className="space-y-6">
      <button onClick={onBack} className="text-blue-600 hover:underline text-sm">
        ← Back to teams
      </button>
      <header className="space-y-1">
        <h2 className="font-semibold text-lg">{team.name}</h2>
        {team.description ? <p className="text-gray-600">{team.description}</p> : null}
        <p className="text-sm text-gray-500">
          {team.members.length} members · {team.deal_count} deals
          {team.my_role ? ` · you: ${team.my_role}` : ""}
        </p>
      </header>

      <div className="space-y-3">
        <h3 className="font-medium">Members</h3>
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">User</th>
              <th className="text-left p-2">Role</th>
              <th className="text-left p-2">Joined</th>
              <th className="text-left p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {team.members.map((m) => (
              <tr key={m.user_id} className="border-t border-gray-100">
                <td className="p-2">
                  {m.name ?? m.email ?? m.user_id}
                  {m.email ? <span className="text-gray-500"> · {m.email}</span> : null}
                </td>
                <td className="p-2">
                  {canManageRole ? (
                    <select
                      value={m.role}
                      onChange={(e) => changeRole(m.user_id, e.target.value as TeamRole)}
                      className="border border-gray-300 rounded px-1 py-0.5"
                    >
                      <option value="member">member</option>
                      <option value="lead">lead</option>
                    </select>
                  ) : (
                    m.role
                  )}
                </td>
                <td className="p-2">{m.joined_at}</td>
                <td className="p-2">
                  {canRemove ? (
                    <button
                      onClick={() => removeMember(m.user_id)}
                      className="text-red-600 hover:underline text-sm"
                    >
                      Remove
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
            {team.members.length === 0 && (
              <tr>
                <td colSpan={4} className="p-2 text-gray-500">No members yet.</td>
              </tr>
            )}
          </tbody>
        </table>
        {canInvite ? (
          <form onSubmit={addMember} className="flex gap-2 items-end">
            <label className="block text-sm flex-1">
              Add member (user ULID)
              <input
                value={newMemberId}
                onChange={(e) => setNewMemberId(e.target.value)}
                className="block w-full border border-gray-300 rounded px-2 py-1 font-mono"
                placeholder="01HK153X000000000000000010"
              />
            </label>
            <button
              type="submit"
              disabled={!newMemberId.trim()}
              className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50"
            >
              Add
            </button>
          </form>
        ) : null}
      </div>

      <div className="space-y-3">
        <h3 className="font-medium">Deals</h3>
        <table className="w-full text-sm border border-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="text-left p-2">Deal</th>
              <th className="text-left p-2">Status</th>
              <th className="text-left p-2">Analyses</th>
            </tr>
          </thead>
          <tbody>
            {deals.map((d) => (
              <tr key={d.id} className="border-t border-gray-100">
                <td className="p-2 font-mono">{d.id}</td>
                <td className="p-2">{d.status ?? "—"}</td>
                <td className="p-2">{d.analysis_count}</td>
              </tr>
            ))}
            {deals.length === 0 && (
              <tr>
                <td colSpan={3} className="p-2 text-gray-500">No deals assigned.</td>
              </tr>
            )}
          </tbody>
        </table>
        {canAssignDeals ? (
          <form onSubmit={assignDeals} className="flex gap-2 items-end">
            <label className="block text-sm flex-1">
              Assign deals (comma-separated ULIDs)
              <input
                value={newDealIds}
                onChange={(e) => setNewDealIds(e.target.value)}
                className="block w-full border border-gray-300 rounded px-2 py-1 font-mono"
                placeholder="01J0DEAL000000000000000001, 01J0DEAL000000000000000002"
              />
            </label>
            <button
              type="submit"
              disabled={!newDealIds.trim()}
              className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700 disabled:opacity-50"
            >
              Assign
            </button>
          </form>
        ) : null}
      </div>
    </section>
  );
}
