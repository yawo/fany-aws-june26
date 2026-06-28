// Sensitivity simulator (AGENTS_10). Loads the embeddable spec from AGENTS_09
// (GET /output/{deal_id}/simulator) and re-calls the AGENTS_07 model endpoint
// on knob change. Debounced (useDebouncedValue) so dragging a slider does not
// spam the model API; the spec + model version + assumption sources are
// surfaced so the analyst can defend the number (PRD: "show model version +
// assumption sources").
import { useEffect, useState } from "react";
import {
  BffError,
  getAccessToken,
  simulatorSpec,
  type SimulatorKnob,
  type SimulatorSpec,
} from "../lib/bff";
import { useDebouncedValue } from "../hooks/useDebouncedValue";

interface Props {
  dealId: string;
  model?: "dcf" | "lbo";
}

interface RecomputeResult {
  values: Record<string, number>;
  runId?: string;
  snapshotVersion?: string;
}

export function Simulator({ dealId, model = "dcf" }: Props) {
  const [spec, setSpec] = useState<SimulatorSpec | null>(null);
  const [values, setValues] = useState<Record<string, number>>({});
  const [result, setResult] = useState<RecomputeResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    simulatorSpec(dealId, model)
      .then((s) => {
        setSpec(s);
        setValues(Object.fromEntries(s.knobs.map((k) => [k.key, k.default])));
      })
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load simulator"),
      )
      .finally(() => setLoading(false));
  }, [dealId, model]);

  const debounced = useDebouncedValue(values, 400);

  // Recompute when the debounced knob values change.
  useEffect(() => {
    if (!spec) return;
    let cancelled = false;
    const endpoint = spec.recompute_endpoint;
    void (async () => {
      try {
        const resp = await fetch(endpoint, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(getAccessToken()
              ? { Authorization: `Bearer ${getAccessToken()}` }
              : {}),
          },
          body: JSON.stringify({ overrides: debounced }),
        });
        if (!resp.ok) throw new Error(`recompute failed (${resp.status})`);
        const json = (await resp.json()) as Record<string, unknown>;
        if (cancelled) return;
        const out: Record<string, number> = {};
        for (const key of spec.output_keys) {
          const v = json[key];
          if (typeof v === "number") out[key] = v;
        }
        setResult({
          values: out,
          runId: typeof json.run_id === "string" ? json.run_id : undefined,
          snapshotVersion:
            typeof json.snapshot_version === "string"
              ? json.snapshot_version
              : undefined,
        });
        setError(null);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof BffError && err.status === 401) {
          setError("Sign in to run the simulator.");
        } else {
          setError(err instanceof Error ? err.message : "Recompute failed");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [debounced, spec]);

  const onKnobChange = (knob: SimulatorKnob, raw: number) => {
    const clamped = Math.min(knob.max, Math.max(knob.min, raw));
    setValues((prev) => ({ ...prev, [knob.key]: clamped }));
  };

  if (loading) return <p className="text-gray-500">Loading simulator…</p>;
  if (error) return <p className="text-red-600">{error}</p>;
  if (!spec) return null;

  return (
    <section
      aria-label="Sensitivity simulator"
      className="space-y-4 border border-gray-200 rounded p-4"
    >
      <header className="flex items-center justify-between">
        <h2 className="font-semibold">Sensitivity simulator</h2>
        <span className="text-xs text-gray-500">
          model: {spec.model} · template {spec.template_version}
        </span>
      </header>
      <div className="grid sm:grid-cols-2 gap-4">
        {spec.knobs.map((knob) => (
          <div key={knob.key}>
            <label
              htmlFor={`knob-${knob.key}`}
              className="flex justify-between text-sm"
            >
              <span>{knob.label}</span>
              <span className="font-mono">
                {(values[knob.key] ?? knob.default).toFixed(3)}
                {knob.unit ?? ""}
              </span>
            </label>
            <input
              id={`knob-${knob.key}`}
              type="range"
              min={knob.min}
              max={knob.max}
              step={knob.step}
              value={values[knob.key] ?? knob.default}
              onChange={(e) =>
                onKnobChange(knob, Number(e.target.value))
              }
              className="w-full"
            />
            <p className="text-xs text-gray-400">source: {knob.source}</p>
          </div>
        ))}
      </div>
      <div className="border-t pt-3">
        <h3 className="font-semibold text-sm mb-1">Recomputed outputs</h3>
        {!result && <p className="text-gray-500">Recomputing…</p>}
        {result && (
          <dl className="grid grid-cols-2 gap-2 text-sm">
            {spec.output_keys.map((key) => (
              <div key={key}>
                <dt className="text-gray-500 font-mono">{key}</dt>
                <dd className="font-mono text-lg">
                  {result.values[key] != null
                    ? formatNumber(result.values[key])
                    : "—"}
                </dd>
              </div>
            ))}
          </dl>
        )}
        {result?.snapshotVersion && (
          <p className="text-xs text-gray-400 mt-2">
            Damodaran snapshot: {result.snapshotVersion}
          </p>
        )}
      </div>
    </section>
  );
}

function formatNumber(n: number): string {
  if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (Math.abs(n) >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return n.toFixed(2);
}
