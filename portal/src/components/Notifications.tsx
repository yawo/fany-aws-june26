// Notification inbox (PLAN_ADDITION_1 §15): lists the principal's in-app
// notifications, surfaces the unread count, and lets them mark items (or all)
// as read. Pure presentation over /bff/notifications/*; the BFF resolves the
// authenticated principal and scopes every call.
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
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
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

  useEffect(() => {
    void load();
  }, [load]);

  const markOne = async (id: string) => {
    try {
      await markNotificationRead(id);
      setItems((prev) =>
        prev.map((n) => (n.id === id ? { ...n, read_at: new Date().toISOString() } : n)),
      );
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
    <section className="space-y-4 rounded border border-gray-200 bg-white p-4">
      <header className="flex items-center justify-between">
        <h2 className="font-semibold text-sm">
          Notifications
          {unread > 0 && (
            <span className="ml-2 rounded-full bg-blue-600 text-white text-xs px-2 py-0.5">
              {unread} unread
            </span>
          )}
        </h2>
        {unread > 0 && (
          <button
            onClick={markAll}
            className="text-xs text-blue-600 hover:underline"
          >
            Mark all read
          </button>
        )}
      </header>

      {error && <p className="text-sm text-red-700">{error}</p>}
      {loading && <p className="text-sm text-gray-500">Loading…</p>}
      {!loading && !error && items.length === 0 && (
        <p className="text-sm text-gray-500">No notifications.</p>
      )}

      <ul className="space-y-2">
        {items.map((n) => {
          const isUnread = n.read_at === null;
          return (
            <li
              key={n.id}
              className={
                "rounded border p-3 text-sm " +
                (isUnread
                  ? "border-blue-200 bg-blue-50"
                  : "border-gray-200 bg-white")
              }
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs px-1.5 py-0.5 rounded bg-gray-100 text-gray-700">
                      {TYPE_LABEL[n.type] ?? n.type}
                    </span>
                    <span className="font-medium">{n.title}</span>
                  </div>
                  <p className="mt-1 text-gray-700">{n.body}</p>
                  <p className="mt-1 text-xs text-gray-400">{timeLabel(n.created_at)}</p>
                </div>
                {isUnread && (
                  <button
                    onClick={() => markOne(n.id)}
                    className="text-xs text-blue-600 hover:underline"
                  >
                    Mark read
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
