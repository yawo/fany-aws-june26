// Audit trail browser (AGENTS_10): paginated events + per-entity trace.
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  listAuditEvents,
  type AuditEvent,
} from "../lib/bff";

interface Props {
  dealId: string;
}

const PAGE_SIZE = 20;

export function AuditTrail({ dealId }: Props) {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [eventType, setEventType] = useState<string>("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await listAuditEvents(dealId, {
        limit: PAGE_SIZE,
        offset,
        eventType: eventType || undefined,
      });
      setEvents(body.events);
      setTotal(body.count + offset);
      setError(null);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to view the audit trail.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load audit trail");
      }
    } finally {
      setLoading(false);
    }
  }, [dealId, offset, eventType]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section aria-label="Audit trail" className="space-y-3">
      <header className="flex items-center justify-between flex-wrap gap-2">
        <h2 className="font-semibold">Audit trail</h2>
        <input
          type="text"
          placeholder="filter by event type (e.g. rule.fired)"
          value={eventType}
          onChange={(e) => {
            setEventType(e.target.value);
            setOffset(0);
          }}
          className="border border-gray-300 rounded px-2 py-1 text-sm"
        />
      </header>
      {loading && <p className="text-gray-500">Loading…</p>}
      {error && <p className="text-red-600">{error}</p>}
      {!loading && !error && events.length === 0 && (
        <p className="text-gray-500">No audit events.</p>
      )}
      <ul className="divide-y divide-gray-100 border border-gray-200 rounded">
        {events.map((e) => (
          <li key={e.ulid} className="px-3 py-2 text-sm">
            <div className="flex justify-between">
              <span className="font-mono">{e.event}</span>
              <time className="text-gray-500 text-xs">{e.ts}</time>
            </div>
            <div className="text-xs text-gray-500">
              actor: {e.actor}
              {e.confidence != null && ` · confidence ${(e.confidence * 100).toFixed(0)}%`}
            </div>
          </li>
        ))}
      </ul>
      <nav className="flex items-center justify-between text-sm">
        <button
          disabled={offset === 0}
          onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          className="px-2 py-1 border border-gray-300 rounded disabled:opacity-50"
        >
          Prev
        </button>
        <span className="text-gray-500">
          {offset + 1}–{offset + events.length} of {total}
        </span>
        <button
          disabled={events.length < PAGE_SIZE}
          onClick={() => setOffset(offset + PAGE_SIZE)}
          className="px-2 py-1 border border-gray-300 rounded disabled:opacity-50"
        >
          Next
        </button>
      </nav>
    </section>
  );
}
