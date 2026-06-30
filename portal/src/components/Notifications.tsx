import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  type Notification,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";

function timeLabel(iso: string): string {
  try { return new Date(iso).toLocaleString(); }
  catch { return iso; }
}

const TYPE_LABEL: Record<string, string> = {
  "analysis.completed": "Analysis",
  "flag.detected": "Flag",
  "deal.invited": "Deal",
  "team.invited": "Team",
  "credit.low": "Credits",
  "billing.renewal": "Billing",
  "system.maintenance": "System",
};

export function Notifications() {
  const [items, setItems] = useState<Notification[]>([]);
  const [unread, setUnread] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const { push } = useToast();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const body = await listNotifications(1, 50);
      setItems(body.notifications);
      setUnread(body.unread);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to view notifications.");
      } else {
        setError(err instanceof Error ? err.message : "Could not load notifications");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const markOne = async (id: string) => {
    try {
      await markNotificationRead(id);
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)));
      setUnread((u) => Math.max(0, u - 1));
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Could not mark as read");
    }
  };

  const markAll = async () => {
    try {
      const res = await markAllNotificationsRead();
      setItems((prev) => prev.map((n) => ({ ...n, read_at: n.read_at ?? new Date().toISOString() })));
      setUnread(0);
      push("success", `Marked ${res.marked} as read`);
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Could not mark all as read");
    }
  };

  return (
    <section className="fany-card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      <header style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <h2 className="fany-section-title">
          Notifications
          {unread > 0 && (
            <span className="fany-badge fany-badge--info" style={{ marginLeft: "0.5rem" }}>
              {unread} unread
            </span>
          )}
        </h2>
        {unread > 0 && (
          <button onClick={markAll} className="fany-btn fany-btn--ghost fany-btn--sm">
            Mark all read
          </button>
        )}
      </header>

      {error && <p role="alert" style={{ color: "var(--text-danger)", fontSize: "0.82rem" }}>{error}</p>}
      {loading && (
        <div className="fany-loading">
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span style={{ marginLeft: "0.5rem" }}>Loading…</span>
        </div>
      )}
      {!loading && !error && items.length === 0 && (
        <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>No notifications.</p>
      )}

      {items.length > 0 && (
        <div className="fany-list">
          {items.map((n) => {
            const isUnread = n.read_at === null;
            return (
              <div
                key={n.id}
                className="fany-list__item"
                style={{
                  background: isUnread ? "var(--bg-accent-subtle)" : undefined,
                  borderLeft: isUnread ? "3px solid var(--bg-accent)" : "3px solid transparent",
                }}
              >
                <div style={{ flex: 1 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.25rem" }}>
                    <span className="fany-badge fany-badge--neutral">{TYPE_LABEL[n.type] ?? n.type}</span>
                    <span style={{ fontWeight: 600, fontSize: "0.85rem" }}>{n.title}</span>
                  </div>
                  <p style={{ color: "var(--text-secondary)", fontSize: "0.82rem", margin: "0.2rem 0" }}>{n.body}</p>
                  <p style={{ color: "var(--text-tertiary)", fontSize: "0.7rem", margin: 0 }}>{timeLabel(n.created_at)}</p>
                </div>
                {isUnread && (
                  <button onClick={() => markOne(n.id)} className="fany-btn fany-btn--ghost fany-btn--sm">
                    Mark read
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
