// Knowledge-graph explorer (AGENTS_10). Renders the nodes + edges returned by
// the BFF -> AGENTS_02 GET /graph/query. v1 uses a lightweight SVG force-free
// layout (no react-flow dependency) so the bundle stays lean (PRD: "Keep
// bundle lean; no heavyweight UI frameworks"). Clicking a node opens its
// provenance trace via AGENTS_08.
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  BffError,
  queryGraph,
  traceProvenance,
  type GraphEdge,
  type GraphNode,
  type ProvenanceTrace,
} from "../lib/bff";

interface Props {
  dealId: string;
}

interface PositionedNode extends GraphNode {
  x: number;
  y: number;
}

const VIEW_W = 640;
const VIEW_H = 420;

export function GraphExplorer({ dealId }: Props) {
  const [nodes, setNodes] = useState<GraphNode[]>([]);
  const [edges, setEdges] = useState<GraphEdge[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [trace, setTrace] = useState<ProvenanceTrace | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await queryGraph({ dealId, depth: 3, limit: 200 });
      setNodes(data.nodes);
      setEdges(data.edges);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load graph");
    } finally {
      setLoading(false);
    }
  }, [dealId]);

  useEffect(() => {
    void load();
  }, [load]);

  // Deterministic circular layout (no physics dep; stable across renders).
  const positioned: PositionedNode[] = useMemo(() => {
    const n = nodes.length;
    const cx = VIEW_W / 2;
    const cy = VIEW_H / 2;
    const radius = Math.min(VIEW_W, VIEW_H) / 2 - 50;
    return nodes.map((node, i) => {
      const angle = (i / Math.max(n, 1)) * 2 * Math.PI;
      return { ...node, x: cx + radius * Math.cos(angle), y: cy + radius * Math.sin(angle) };
    });
  }, [nodes]);

  const openTrace = useCallback(async (ulid: string) => {
    setSelected(ulid);
    setTrace(null);
    try {
      setTrace(await traceProvenance(ulid));
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to view provenance.");
      } else {
        setError(err instanceof Error ? err.message : "Trace failed");
      }
    }
  }, []);

  if (loading) return <p className="text-gray-500">Loading graph…</p>;
  if (error) return <p className="text-red-600">{error}</p>;
  if (!nodes.length)
    return <p className="text-gray-500">No graph entities for this deal yet.</p>;

  return (
    <section aria-label="Knowledge graph explorer" className="grid md:grid-cols-2 gap-4">
      <div>
        <svg
          viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
          className="w-full h-auto border border-gray-200 rounded bg-white"
          role="img"
          aria-label="Deal knowledge graph"
        >
          {edges.map((e, i) => {
            const from = positioned.find((n) => n.ulid === e.from);
            const to = positioned.find((n) => n.ulid === e.to);
            if (!from || !to) return null;
            return (
              <line
                key={i}
                x1={from.x}
                y1={from.y}
                x2={to.x}
                y2={to.y}
                stroke="#cbd5e1"
                strokeWidth={1.5}
              />
            );
          })}
          {positioned.map((node) => (
            <g
              key={node.ulid}
              transform={`translate(${node.x}, ${node.y})`}
              onClick={() => void openTrace(node.ulid)}
              className="cursor-pointer"
            >
              <circle
                r={8}
                fill={selected === node.ulid ? "#2563eb" : "#64748b"}
              />
              <text
                y={-14}
                textAnchor="middle"
                className="fill-gray-700 text-[10px]"
              >
                {node.name ?? node.label}
              </text>
            </g>
          ))}
        </svg>
        <p className="text-xs text-gray-500 mt-1">
          Click a node to open its provenance trace.
        </p>
      </div>
      <div className="border border-gray-200 rounded p-3 bg-gray-50">
        <h3 className="font-semibold mb-2">Provenance</h3>
        {!selected && <p className="text-gray-500">Select a node.</p>}
        {selected && !trace && <p className="text-gray-500">Loading…</p>}
        {trace && (
          <ol className="space-y-2 list-decimal list-inside text-sm">
            {trace.chain.length === 0 && (
              <li className="text-gray-500">No provenance chain recorded.</li>
            )}
            {trace.chain.map((hop) => (
              <li key={hop.ulid}>
                <span className="font-mono">{hop.kind}</span>{" "}
                <span className="text-gray-500">via {hop.via}</span>
                {hop.quote && (
                  <blockquote className="border-l-2 pl-2 italic text-gray-600">
                    “{hop.quote}”
                  </blockquote>
                )}
                {hop.page && (
                  <span className="text-gray-500"> · p.{hop.page}</span>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
