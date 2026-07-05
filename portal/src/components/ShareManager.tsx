// IC-grade distribution (AGENTS_26): create + manage expiring, watermarked
// share links, and see the access log ("the lender opened the pack 14 times").
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  createShare,
  listShares,
  revokeShare,
  type ShareLinkRow,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";

interface Props {
  dealId: string;
}

export function ShareManager({ dealId }: Props) {
  const [shares, setShares] = useState<ShareLinkRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [artifact, setArtifact] = useState("one_page");
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const load = useCallback(async () => {
    try {
      const body = await listShares(dealId);
      setShares(body.shares);
      setError(null);
    } catch (err) {
      setError(
        err instanceof BffError && err.status === 401
          ? "Sign in to manage shares."
          : err instanceof Error
            ? err.message
            : "Failed to load shares",
      );
    }
  }, [dealId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function create() {
    if (!email.trim()) {
      push("error", "Recipient email is required");
      return;
    }
    setBusy(true);
    try {
      await createShare(dealId, { artifact, recipient_email: email.trim() });
      push("success", "Share link created");
      setEmail("");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Could not create share");
    } finally {
      setBusy(false);
    }
  }

  async function revoke(share: ShareLinkRow) {
    setBusy(true);
    try {
      await revokeShare(dealId, share.id);
      push("success", "Share revoked");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Could not revoke");
    } finally {
      setBusy(false);
    }
  }

  if (error) return <p role="alert">{error}</p>;

  return (
    <div className="share-manager" aria-label="Share manager">
      <div className="share-manager__create">
        <input
          type="email"
          aria-label="Recipient email"
          placeholder="recipient@lender.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <select
          aria-label="Artifact"
          value={artifact}
          onChange={(e) => setArtifact(e.target.value)}
        >
          <option value="one_page">One-pager</option>
          <option value="analysis_pack">Analysis pack</option>
        </select>
        <button type="button" disabled={busy} onClick={() => void create()}>
          Create share link
        </button>
      </div>

      {shares.length === 0 ? (
        <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>No share links yet.</p>
      ) : (
        <table className="share-manager__table">
          <thead>
            <tr>
              <th>Recipient</th>
              <th>Artifact</th>
              <th>Opened</th>
              <th>Last access</th>
              <th>Expires</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {shares.map((s) => (
              <tr key={s.id} className={s.revoked ? "share-manager__row--revoked" : undefined}>
                <td>{s.recipient_email}</td>
                <td>{s.artifact}</td>
                <td>{s.access_count}×</td>
                <td>{s.last_access ? s.last_access.slice(0, 16).replace("T", " ") : "—"}</td>
                <td>{s.expires_at.slice(0, 10)}</td>
                <td>
                  {s.revoked ? (
                    <span className="fany-badge fany-badge--neutral">revoked</span>
                  ) : (
                    <button type="button" disabled={busy} onClick={() => void revoke(s)}>
                      Revoke
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
