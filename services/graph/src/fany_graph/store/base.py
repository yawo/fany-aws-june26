"""Graph store protocol + in-memory + FalkorDB backends (AGENTS_02).

The store is storage-agnostic: an in-memory backend keeps unit tests hermetic
(no live FalkorDB), and a FalkorDB backend (redis-protocol via redis-py) is
constructed lazily so the service boots even when FalkorDB is not reachable.
Both backends implement the same `GraphStore` protocol.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Protocol, runtime_checkable

from fany_graph.schema import EdgeType, NodeProps, validate_edge, validate_node

log = logging.getLogger("fany_graph.store")

REQUIRES_FALKORDB = os.environ.get("REQUIRES_FALKORDB", "").lower() in ("1", "true", "yes")


@runtime_checkable
class GraphStore(Protocol):
    """Minimal graph store contract (nodes + edges + traversal)."""

    def write_node(self, node: NodeProps) -> str: ...

    def get_node(self, ulid: str) -> NodeProps | None: ...

    def update_node_extra(self, ulid: str, extra: dict[str, Any]) -> bool: ...

    def node_exists(self, ulid: str) -> bool: ...

    def write_edge(
        self,
        from_ulid: str,
        to_ulid: str,
        edge_type: EdgeType,
        props: dict[str, Any] | None = None,
    ) -> str: ...

    def edges_from(self, ulid: str, edge_type: EdgeType | None = None) -> list[dict[str, Any]]: ...

    def query(
        self,
        *,
        deal_id: str | None = None,
        node_label: str | None = None,
        depth: int = 1,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]: ...

    def count(self) -> int: ...

    def close(self) -> None: ...


class InMemoryGraphStore:
    """Process-local graph store for tests + dev without live FalkorDB.

    Stores nodes by ULID and edges as a list of dicts. Traversal is BFS up to
    ``depth`` hops. This mirrors the FalkorDB contract closely enough that the
    read API behaves identically against either backend.
    """

    def __init__(self) -> None:
        self._nodes: dict[str, NodeProps] = {}
        self._edges: list[dict[str, Any]] = []

    def write_node(self, node: NodeProps) -> str:
        self._nodes[node.ulid] = node
        return node.ulid

    def get_node(self, ulid: str) -> NodeProps | None:
        return self._nodes.get(ulid)

    def update_node_extra(self, ulid: str, extra: dict[str, Any]) -> bool:
        node = self._nodes.get(ulid)
        if node is None:
            return False
        if not extra:
            return True
        # Merge additively; never overwrite a key already present so the
        # AGENTS_03 enrichment pass stays idempotent on resumed runs.
        current = dict(node.extra)
        for key, value in extra.items():
            current.setdefault(key, value)
        node.extra = current
        return True

    def node_exists(self, ulid: str) -> bool:
        return ulid in self._nodes

    def write_edge(
        self,
        from_ulid: str,
        to_ulid: str,
        edge_type: EdgeType,
        props: dict[str, Any] | None = None,
    ) -> str:
        if from_ulid not in self._nodes:
            raise KeyError(f"source node {from_ulid} not found")
        if to_ulid not in self._nodes:
            raise KeyError(f"target node {to_ulid} not found")
        edge_type_value = validate_edge(edge_type.value).value
        # Idempotent on (from, to, type): re-linking the same pair with the
        # same relation is a no-op (AGENTS_03 resumability). New props merge.
        for existing in self._edges:
            if (
                existing["from"] == from_ulid
                and existing["to"] == to_ulid
                and existing["type"] == edge_type_value
            ):
                if props:
                    existing.update(props)
                return f"{from_ulid}->{to_ulid}:{edge_type_value}"
        edge = {
            "from": from_ulid,
            "to": to_ulid,
            "type": edge_type_value,
            **(props or {}),
        }
        self._edges.append(edge)
        return f"{from_ulid}->{to_ulid}:{edge_type_value}"

    def edges_from(self, ulid: str, edge_type: EdgeType | None = None) -> list[dict[str, Any]]:
        return [
            e
            for e in self._edges
            if e["from"] == ulid and (edge_type is None or e["type"] == edge_type.value)
        ]

    def query(
        self,
        *,
        deal_id: str | None = None,
        node_label: str | None = None,
        depth: int = 1,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        roots = [
            n
            for n in self._nodes.values()
            if (deal_id is None or n.deal_id == deal_id)
            and (node_label is None or n.label.value == node_label)
        ]
        visited: dict[str, int] = {}
        frontier: list[tuple[str, int]] = [(n.ulid, 0) for n in roots]
        while frontier:
            ulid, hop = frontier.pop(0)
            if ulid in visited and visited[ulid] <= hop:
                continue
            visited[ulid] = hop
            if hop >= max(depth, 0):
                continue
            for edge in self._edges:
                if edge["from"] == ulid and edge["to"] not in visited:
                    frontier.append((edge["to"], hop + 1))
        nodes = [self._nodes[u] for u in visited]
        edges = [e for e in self._edges if e["from"] in visited and e["to"] in visited]
        total = len(nodes)
        paged = nodes[offset : offset + limit]
        return {
            "nodes": [n.to_dict() for n in paged],
            "edges": [e for e in edges],
            "count": len(paged),
            "total": total,
            "depth": depth,
            "limit": limit,
            "offset": offset,
        }

    def count(self) -> int:
        return len(self._nodes)

    def close(self) -> None:
        self._nodes.clear()
        self._edges.clear()


def _to_falkor(props: dict[str, Any]) -> dict[str, Any]:
    """FalkorDB property values must be primitives or arrays of them: maps
    (``extra``: comparatives, prior values, scale) are stored as JSON text."""
    return {k: json.dumps(v) if isinstance(v, dict) else v for k, v in props.items()}


def _from_falkor(props: dict[str, Any]) -> dict[str, Any]:
    extra = props.get("extra")
    if isinstance(extra, str):
        props["extra"] = json.loads(extra)
    return props


class FalkorDBGraphStore:
    """FalkorDB-backed graph store (redis-protocol via redis-py).

    Constructed lazily: the graph service boots even when FalkorDB is not
    reachable, and the first write/query attempts the connection. Tests use
    `InMemoryGraphStore`; integration tests gate this backend behind
    `REQUIRES_INFRA=1`.

    Graceful degradation: if REQUIRES_FALKORDB is not set and connection fails,
    the store runs in degraded mode (no cross-document edges, statement parsing
    proceeds). Use `is_available()` to check connection status.
    """

    def __init__(self, falkordb_url: str, graph_name: str = "fany") -> None:
        self._url = falkordb_url
        self._graph_name = graph_name
        self._graph: Any = None
        self._connection_error: Exception | None = None
        self._attempted_connection = False

    def is_available(self) -> bool:
        """Return True if FalkorDB connection is healthy."""
        return self._graph is not None and self._connection_error is None

    def _log_degraded_mode(self) -> None:
        log.warning(
            "FalkorDB unavailable - running in degraded mode. "
            "Functionality lost: cross-document edges, graph traversal queries, "
            "edge writes. Statement parsing will proceed normally. "
            "Set REQUIRES_FALKORDB=1 to enforce connection at startup."
        )

    def _connect(self) -> Any:
        if self._graph is not None:
            return self._graph
        if self._attempted_connection and self._connection_error is not None:
            return None
        self._attempted_connection = True
        try:
            from falkordb import FalkorDB
        except ImportError as exc:
            self._connection_error = exc
            if REQUIRES_FALKORDB:
                raise RuntimeError(
                    "falkordb package not installed; install with "
                    "`uv sync --extra falkordb --package fany-graph`"
                ) from exc
            self._log_degraded_mode()
            return None
        try:
            client = (
                FalkorDB.from_url(self._url) if "://" in self._url else FalkorDB(host=self._url)
            )
            self._graph = client.select_graph(self._graph_name)
            log.info("connected to FalkorDB at %s graph=%s", self._url, self._graph_name)
            return self._graph
        except Exception as exc:
            self._connection_error = exc
            if REQUIRES_FALKORDB:
                raise
            self._log_degraded_mode()
            return None

    def write_node(self, node: NodeProps) -> str:
        graph = self._connect()
        if graph is None:
            log.debug("write_node skipped (degraded mode): ulid=%s", node.ulid)
            return node.ulid
        props = _to_falkor(node.to_dict())
        # Cypher MERGE on ulid (idempotent write).
        set_clause = ", ".join(f"n.{k} = ${k}" for k in props)
        graph.query(f"MERGE (n:{node.label.value} {{ulid: $ulid}}) SET {set_clause}", params=props)
        return node.ulid

    def get_node(self, ulid: str) -> NodeProps | None:
        graph = self._connect()
        if graph is None:
            return None
        result = graph.query("MATCH (n {ulid: $ulid}) RETURN n", params={"ulid": ulid})
        if not result.result_set:
            return None
        row = result.result_set[0][0]
        props = _from_falkor(dict(row.properties) if hasattr(row, "properties") else dict(row))
        label = props.pop("labels", None)
        if label is None and hasattr(row, "labels"):
            label = row.labels[0] if row.labels else None
        return validate_node(label, props) if label else None

    def update_node_extra(self, ulid: str, extra: dict[str, Any]) -> bool:  # pragma: no cover
        """Merge ``extra`` additively into the node\'s ``extra`` map.

        FULL_REVIEW_1 C2: the previous implementation used ``apoc.map.mergeList``
        (an APOC procedure that FalkorDB does not ship by default), so every
        enrichment write failed against live FalkorDB. Replaced with a
        read-modify-write inside a MERGE that FalkorDB\'s Cypher supports
        natively (``coalesce`` + ``apoc.map.merge`` is also unavailable; we
        merge on the client side so the only server-side op is a flat SET).

        Idempotent: existing keys are kept (``setdefault`` semantics), so the
        AGENTS_03 enrichment pass is a no-op on a resumed run.
        """
        if not extra:
            return True
        graph = self._connect()
        if graph is None:
            return False
        # Read the current extra (may be missing/None), merge additively, write back.
        result = graph.query(
            "MATCH (n {ulid: $ulid}) RETURN n.extra AS extra", params={"ulid": ulid}
        )
        rows = result.result_set
        if not rows:
            return False
        current = rows[0][0]
        if isinstance(current, str):
            current = json.loads(current)
        if not isinstance(current, dict):
            current = {}
        merged: dict[str, Any] = dict(current)
        for key, value in extra.items():
            merged.setdefault(key, value)
        graph.query(
            "MATCH (n {ulid: $ulid}) SET n.extra = $extra",
            params={"ulid": ulid, "extra": json.dumps(merged)},
        )
        return True

    def node_exists(self, ulid: str) -> bool:
        return self.get_node(ulid) is not None

    def write_edge(
        self,
        from_ulid: str,
        to_ulid: str,
        edge_type: EdgeType,
        props: dict[str, Any] | None = None,
    ) -> str:
        graph = self._connect()
        if graph is None:
            log.debug("write_edge skipped (degraded mode): %s->%s", from_ulid, to_ulid)
            return f"{from_ulid}->{to_ulid}:{edge_type.value}"
        edge = validate_edge(edge_type.value).value
        set_props = props or {}
        set_clause = ", ".join(f"r.{k} = ${k}" for k in set_props) if set_props else ""
        set_stmt = f" SET {set_clause}" if set_clause else ""
        graph.query(
            f"MATCH (a {{ulid: $from}}), (b {{ulid: $to}}) " f"MERGE (a)-[r:{edge}]->(b){set_stmt}",
            params={"from": from_ulid, "to": to_ulid, **set_props},
        )
        return f"{from_ulid}->{to_ulid}:{edge}"

    def edges_from(self, ulid: str, edge_type: EdgeType | None = None) -> list[dict[str, Any]]:
        graph = self._connect()
        if graph is None:
            return []
        edge_clause = f":{edge_type.value}" if edge_type else ""
        result = graph.query(
            f"MATCH (a {{ulid: $ulid}})-[r{edge_clause}]->(b) "
            "RETURN type(r), properties(r), b.ulid",
            params={"ulid": ulid},
        )
        out: list[dict[str, Any]] = []
        for row in result.result_set:
            out.append({"from": ulid, "to": row[2], "type": row[0], **dict(row[1])})
        return out

    def query(
        self,
        *,
        deal_id: str | None = None,
        node_label: str | None = None,
        depth: int = 1,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        graph = self._connect()
        if graph is None:
            return {
                "nodes": [],
                "edges": [],
                "count": 0,
                "total": 0,
                "depth": depth,
                "limit": limit,
                "offset": offset,
            }
        match = "MATCH (n)"
        where: list[str] = []
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if node_label:
            from fany_graph.schema import NODE_LABELS

            if node_label not in NODE_LABELS:
                raise ValueError(f"invalid node_label: {node_label!r}")
            match = f"MATCH (n:`{node_label}`)"
        if deal_id:
            where.append("n.deal_id = $deal_id")
            params["deal_id"] = deal_id
        where_clause = (" WHERE " + " AND ".join(where)) if where else ""
        cypher = (
            f"{match}{where_clause} WITH n SKIP $offset LIMIT $limit "
            # Directed, like the in-memory store: specialists follow edge direction.
            # ponytail: one hop from the deal's own nodes; `depth` is ignored
            # here (every engine node carries deal_id), BFS if that changes.
            "OPTIONAL MATCH (n)-[r]->(m) "
            "RETURN n, type(r), coalesce(m.ulid, null) AS m_ulid"
        )
        result = graph.query(cypher, params=params)
        nodes: dict[str, dict[str, Any]] = {}
        edges: list[dict[str, Any]] = []
        for row in result.result_set:
            node_row = row[0]
            props = _from_falkor(
                dict(node_row.properties) if hasattr(node_row, "properties") else dict(node_row)
            )
            ulid = props.get("ulid", "")
            if ulid and ulid not in nodes:
                nodes[ulid] = props
            if row[1]:
                target = row[2]
                edges.append({"from": ulid, "to": target, "type": row[1]})
        return {
            "nodes": list(nodes.values()),
            "edges": edges,
            "count": len(nodes),
            "total": len(nodes),
            "depth": depth,
            "limit": limit,
            "offset": offset,
        }

    def count(self) -> int:
        graph = self._connect()
        if graph is None:
            return 0
        result = graph.query("MATCH (n) RETURN count(n) AS c")
        if result.result_set:
            return int(result.result_set[0][0])
        return 0

    def close(self) -> None:
        self._graph = None
        self._connection_error = None
        self._attempted_connection = False


def build_store(*, falkordb_url: str | None = None, use_memory: bool = False) -> GraphStore:
    """Factory used by the FastAPI app.

    Defaults to the in-memory backend when ``use_memory`` is set (tests) or when
    FalkorDB is not configured/unreachable at boot. The live FalkorDB backend
    is constructed lazily so the service stays healthy without the container.
    """
    if use_memory or not falkordb_url:
        return InMemoryGraphStore()
    return FalkorDBGraphStore(falkordb_url)
