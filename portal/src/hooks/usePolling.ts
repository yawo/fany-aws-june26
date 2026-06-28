// usePolling: poll an async function on a fixed interval until unmounted.
// Used by the deal workspace to refresh run status (AGENTS_10: "status of run
// (AGENTS_05), polling or websocket"). v1 ships polling; a websocket upgrade
// is a drop-in replacement here.
import { useEffect, useRef, useState } from "react";

export type PollingState<T> = {
  data: T | null;
  loading: boolean;
  error: Error | null;
};

export function usePolling<T>(
  fn: () => Promise<T>,
  intervalMs: number,
  deps: ReadonlyArray<unknown> = [],
): PollingState<T> {
  const [state, setState] = useState<PollingState<T>>({
    data: null,
    loading: true,
    error: null,
  });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelled = useRef(false);

  useEffect(() => {
    cancelled.current = false;
    setState({ data: null, loading: true, error: null });

    const tick = async () => {
      try {
        const data = await fn();
        if (!cancelled.current) {
          setState({ data, loading: false, error: null });
        }
      } catch (err) {
        if (!cancelled.current) {
          setState({ data: null, loading: false, error: err as Error });
        }
      } finally {
        if (!cancelled.current) {
          timer.current = setTimeout(tick, intervalMs);
        }
      }
    };
    void tick();
    return () => {
      cancelled.current = true;
      if (timer.current) clearTimeout(timer.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return state;
}
