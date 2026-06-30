"""Damodaran dataset loader (AGENTS_07).

Ingests Damodaran public datasets (risk-free rate, ERP, sector betas) into a
versioned local cache under ``data/datasets/damodaran/vYYYYMMDD/`` so every
model assumption can cite a frozen snapshot (PRD: "license Damodaran public
datasets initially for WACC inputs; free and intellectually defensible").

The loader is HTTP-driven against the public Damodaran spreadsheets (no API
key). It records a ``manifest.json`` per snapshot with source URLs, fetch
timestamps, and per-file SHA-256 checksums so the refresh job can detect
content changes and a model run can cite the exact version it used.

Hermetic by default: ``load_snapshot`` never hits the network. When no
snapshot exists on disk it seeds a fixture-based snapshot (``used_fixtures``
flag in the manifest) so model runs have defensible inputs in CI. The network
fetch only runs in ``refresh`` (called by the arq refresh job or an operator).

Contracts published (AGENTS_07):
    DamodaranSnapshot  — versioned dataset cache + manifest.
    WaccComponents     — risk-free rate, ERP, beta -> the inputs DCF needs.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("fany_models.damodaran")


#: Default source URLs (Damodaran public spreadsheets on his NYU pages).
DEFAULT_RISK_FREE_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/waccdata.xls"
DEFAULT_ERP_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/totalbeta.xls"
DEFAULT_BETAS_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/beta.xls"

#: Fixture fallback files (committed; used when no snapshot exists or fetch fails).
FIXTURE_FILES = {
    "risk_free_rates.csv": "risk_free_rates.csv",
    "equity_risk_premiums.csv": "equity_risk_premiums.csv",
    "betas.csv": "betas.csv",
}


def _now_date() -> str:
    return datetime.now(UTC).strftime("%Y%m%d")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def default_datasets_root() -> Path:
    """Return the repo's ``data/datasets/damodaran`` root.

    ``damodaran_loader.py`` lives at
    ``<repo>/services/models/src/fany_models/damodaran_loader.py``, so
    ``parents[4]`` is the repo root. Overridable via ``FANY_DAMODARAN_DATA_ROOT``.
    """
    env_root = os.environ.get("FANY_DAMODARAN_DATA_ROOT", "")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[4] / "data" / "datasets" / "damodaran"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _looks_binary(data: bytes) -> bool:
    """Heuristic: Damodaran .xls URLs return OLE containers, not CSV.

    Detects the OLE2 magic (``\xd0\xcf\x11\xe0``) or a high NUL-byte ratio
    so the loader falls back to the CSV fixture instead of poisoning the
    snapshot with garbage rows.
    """
    if data[:4] == b"\xd0\xcf\x11\xe0":
        return True
    if not data:
        return False
    # A real CSV has ~0 NUL bytes; a binary container is full of them.
    sample = data[:1024]
    nul = sample.count(0)
    return nul / len(sample) > 0.05


def _decode_csv(data: bytes) -> list[dict[str, str]]:
    """Decode bytes to CSV rows, tolerating latin-1 (Damodaran sheets)."""
    text = data.decode("utf-8", errors="replace")
    # Damodaran .xls URLs return binary OLE containers; we only ingest the
    # plain-CSV fixture rows here. If the decode looks binary, fall back.
    if "\x00" in text:
        text = data.decode("latin-1", errors="replace")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    return list(reader)


@dataclass
class DamodaranSnapshot:
    """A versioned Damodaran dataset snapshot on disk.

    ``version`` is ``vYYYYMMDD``; ``manifest`` records source URLs, fetch
    timestamps, and per-file checksums. Assumption records cite ``version`` so
    a DCF/LBO run is reproducible (EU AI Act record-keeping).
    """

    version: str
    root: Path
    manifest: dict[str, Any] = field(default_factory=dict)

    @property
    def path(self) -> Path:
        return self.root / self.version

    def file(self, name: str) -> Path:
        return self.path / name

    def checksum(self, name: str) -> str | None:
        files = self.manifest.get("files", {})
        meta = files.get(name, {}) if isinstance(files, dict) else {}
        val = meta.get("sha256") if isinstance(meta, dict) else None
        return str(val) if val is not None else None

    def is_complete(self) -> bool:
        return all(self.path.joinpath(name).exists() for name in FIXTURE_FILES)


def _fetch(url: str, *, timeout: float) -> bytes:
    """Fetch bytes from ``url`` (no API key for Damodaran public sheets)."""
    req = urllib.request.Request(url, headers={"User-Agent": "fany-models/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data: bytes = resp.read()
        return data


class DamodaranLoader:
    """Fetch + version Damodaran datasets into a local cache.

    Construction is cheap; the network fetch is lazy (only ``refresh`` hits the
    network). ``load_snapshot`` reads from disk only; when no snapshot exists
    it seeds a fixture-based snapshot so model runs stay hermetic in CI.
    """

    def __init__(
        self,
        *,
        datasets_root: Path | str | None = None,
        risk_free_url: str = DEFAULT_RISK_FREE_URL,
        erp_url: str = DEFAULT_ERP_URL,
        betas_url: str = DEFAULT_BETAS_URL,
        timeout: float = 30.0,
        fixture_fallback: bool = True,
        fixture_root: Path | str | None = None,
    ) -> None:
        self.datasets_root = Path(datasets_root) if datasets_root else default_datasets_root()
        self.risk_free_url = risk_free_url
        self.erp_url = erp_url
        self.betas_url = betas_url
        self.timeout = timeout
        self.fixture_fallback = fixture_fallback
        self.fixture_root = (
            Path(fixture_root) if fixture_root is not None else self.datasets_root / "fixtures"
        )

    # ----------------------------------------------------------- snapshots
    def latest_snapshot(self) -> DamodaranSnapshot | None:
        """Return the most recent complete versioned snapshot, or None."""
        if not self.datasets_root.exists():
            return None
        versions = sorted(
            d.name
            for d in self.datasets_root.iterdir()
            if d.is_dir() and d.name.startswith("v") and d.name[1:].isdigit()
        )
        for version in reversed(versions):
            snap = DamodaranSnapshot(
                version=version, root=self.datasets_root, manifest=self._read_manifest(version)
            )
            if snap.is_complete():
                return snap
        return None

    def load_snapshot(self, version: str | None = None) -> DamodaranSnapshot:
        """Return a snapshot for ``version`` (or the latest) from disk.

        Never hits the network. When no snapshot exists, seeds a fixture-based
        snapshot so model runs have defensible inputs without network access.
        """
        if version is not None:
            snap = DamodaranSnapshot(
                version=version, root=self.datasets_root, manifest=self._read_manifest(version)
            )
            if snap.is_complete():
                return snap
        latest = self.latest_snapshot()
        if latest is not None:
            return latest
        return self._seed_fixture_snapshot()

    def _seed_fixture_snapshot(self) -> DamodaranSnapshot:
        """Copy fixtures into a versioned snapshot (no network; hermetic)."""
        if not self.fixture_fallback:
            raise RuntimeError(
                "no Damodaran snapshot on disk and fixture_fallback disabled; "
                "run the damodaran_refresh job"
            )
        version = f"v{_now_date()}"
        snap = DamodaranSnapshot(version=version, root=self.datasets_root)
        snap.path.mkdir(parents=True, exist_ok=True)
        files: dict[str, Any] = {}
        for name, fixture_name in FIXTURE_FILES.items():
            src = self.fixture_root / fixture_name
            if not src.exists():
                raise FileNotFoundError(f"damodaran fixture missing: {src}")
            data = src.read_bytes()
            snap.file(name).write_bytes(data)
            files[name] = {"sha256": _sha256(data), "bytes": len(data), "fetched_at": _now_iso()}
        snap.manifest = {
            "version": version,
            "fetched_at": _now_iso(),
            "sources": {},
            "used_fixtures": True,
            "files": files,
        }
        snap.path.joinpath("manifest.json").write_text(
            json.dumps(snap.manifest, indent=2, sort_keys=True), encoding="utf-8"
        )
        return snap

    # ----------------------------------------------------------- refresh
    def refresh(self, *, force: bool = False) -> tuple[DamodaranSnapshot, bool]:
        """Re-fetch Damodaran datasets into a versioned snapshot (network).

        Detects content changes via SHA-256: when the fetched bytes match the
        latest snapshot's checksums and ``force`` is False, the existing
        snapshot is reused (no new version created) and ``changed`` is False.
        When content changed (or ``force=True``), a new ``vYYYYMMDD`` snapshot
        is written and ``changed`` is True. Returns ``(snapshot, changed)``.

        On transient fetch failure the loader retries once then falls back to
        fixtures so the refresh job does not crash the schedule (PRD:
        "retry on transient failure").
        """
        sources = {
            "risk_free_rates.csv": self.risk_free_url,
            "equity_risk_premiums.csv": self.erp_url,
            "betas.csv": self.betas_url,
        }
        fetched, used_fixtures = self._fetch_with_retry(sources)
        checksums = {name: _sha256(data) for name, data in fetched.items()}
        latest = self.latest_snapshot()
        if latest is not None and not force:
            if all(latest.checksum(name) == checksums.get(name) for name in checksums):
                log.info("damodaran unchanged; reusing snapshot %s", latest.version)
                return latest, False

        version = f"v{_now_date()}"
        snap = DamodaranSnapshot(version=version, root=self.datasets_root)
        snap.path.mkdir(parents=True, exist_ok=True)
        for name, data in fetched.items():
            snap.file(name).write_bytes(data)
        snap.manifest = {
            "version": version,
            "fetched_at": _now_iso(),
            "sources": dict(sources),
            "used_fixtures": used_fixtures,
            "files": {
                name: {
                    "sha256": checksums[name],
                    "bytes": len(data),
                    "fetched_at": _now_iso(),
                }
                for name, data in fetched.items()
            },
        }
        snap.path.joinpath("manifest.json").write_text(
            json.dumps(snap.manifest, indent=2, sort_keys=True), encoding="utf-8"
        )
        return snap, True

    def _fetch_with_retry(self, sources: dict[str, str]) -> tuple[dict[str, bytes], bool]:
        """Fetch each source, retrying once on transient failure.

        Falls back to fixtures per-file when a URL is unreachable, so the
        refresh job records a snapshot (flagged ``used_fixtures``) rather than
        crashing the schedule. Returns ``(fetched_bytes, used_fixtures)``.
        """
        fetched: dict[str, bytes] = {}
        used_fixtures = False
        for name, url in sources.items():
            data: bytes | None = None
            for attempt in (1, 2):
                try:
                    data = _fetch(url, timeout=self.timeout)
                    break
                except (urllib.error.URLError, OSError, TimeoutError) as exc:
                    log.warning("damodaran fetch %s attempt %d failed: %s", name, attempt, exc)
                    if attempt == 2:
                        break
            if data is None and self.fixture_fallback:
                fixture_path = self.fixture_root / FIXTURE_FILES[name]
                if fixture_path.exists():
                    data = fixture_path.read_bytes()
                    used_fixtures = True
                    log.warning("damodaran %s: using fixture fallback", name)
            if data is None:
                raise RuntimeError(f"damodaran fetch {name} failed and no fixture available")
            # FULL_REVIEW_1 F1: the Damodaran .xls URLs return binary OLE
            # containers, not CSV. A "successful" fetch that decodes to a
            # binary blob (NUL bytes / OLE magic) would poison the snapshot with
            # garbage rows. Detect that and fall back to the CSV fixture so the
            # committed snapshot is always plain CSV (the loader only ingests
            # CSV; a real .xls->CSV conversion is a future enhancement).
            if _looks_binary(data):
                log.warning(
                    "damodaran %s: fetched bytes look binary (OLE .xls, not CSV); "
                    "using fixture fallback",
                    name,
                )
                if self.fixture_fallback:
                    fixture_path = self.fixture_root / FIXTURE_FILES[name]
                    if fixture_path.exists():
                        data = fixture_path.read_bytes()
                        used_fixtures = True
                else:
                    raise RuntimeError(
                        f"damodaran fetch {name} returned binary .xls, not CSV "
                        "(enable fixture_fallback or point the URL at a CSV source)"
                    )
            fetched[name] = data
        return fetched, used_fixtures

    # ----------------------------------------------------------- reads
    def wacc_components(
        self,
        snapshot: DamodaranSnapshot,
        *,
        country: str = "Germany",
        region: str = "Europe",
        sector: str = "Technology",
    ) -> WaccComponents:
        """Resolve the three WACC inputs from a frozen snapshot.

        ``country``/``region`` select risk-free rate + ERP; ``sector`` selects
        the beta. Falls back to the first available row when an exact match is
        absent so a model run still produces a defensible WACC rather than
        erroring on a missing Damodaran row (PRD: degrade gracefully).
        """
        rf = self._risk_free_rate(snapshot, country=country)
        erp = self._equity_risk_premium(snapshot, country=country, region=region)
        beta = self._beta(snapshot, sector=sector)
        if rf is None or erp is None or beta is None:
            raise ValueError(
                f"could not resolve WACC components from snapshot {snapshot.version} "
                f"(rf={rf}, erp={erp}, beta={beta})"
            )
        return WaccComponents(
            risk_free_rate=rf,
            equity_risk_premium=erp,
            beta=beta,
            snapshot_version=snapshot.version,
            country=country,
            region=region,
            sector=sector,
        )

    # ----------------------------------------------------------- internals
    def _read_manifest(self, version: str) -> dict[str, Any]:
        path = self.datasets_root / version / "manifest.json"
        if not path.exists():
            return {}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return loaded if isinstance(loaded, dict) else {}

    def _rows(self, snapshot: DamodaranSnapshot, name: str) -> list[dict[str, str]]:
        path = snapshot.file(name)
        if not path.exists():
            return []
        return _decode_csv(path.read_bytes())

    def _risk_free_rate(self, snapshot: DamodaranSnapshot, *, country: str) -> float | None:
        rows = self._rows(snapshot, "risk_free_rates.csv")
        for row in rows:
            if str(row.get("country", "")).strip().lower() == country.lower():
                rate = _coerce_rate(row.get("rate"))
                if rate is not None:
                    return rate
        for row in rows:
            rate = _coerce_rate(row.get("rate"))
            if rate is not None:
                return rate
        return None

    def _equity_risk_premium(
        self, snapshot: DamodaranSnapshot, *, country: str, region: str
    ) -> float | None:
        rows = self._rows(snapshot, "equity_risk_premiums.csv")
        for row in rows:
            c = str(row.get("country", "")).strip().lower()
            r = str(row.get("region", "")).strip().lower()
            if c == country.lower() or r == region.lower():
                erp = _coerce_rate(row.get("implied_erp"))
                if erp is not None:
                    return erp
        for row in rows:
            erp = _coerce_rate(row.get("implied_erp"))
            if erp is not None:
                return erp
        return None

    def _beta(self, snapshot: DamodaranSnapshot, *, sector: str) -> float | None:
        rows = self._rows(snapshot, "betas.csv")
        for row in rows:
            if str(row.get("sector", "")).strip().lower() == sector.lower():
                return _coerce_beta(row.get("unlevered_beta"))
        for row in rows:
            beta = _coerce_beta(row.get("unlevered_beta"))
            if beta is not None:
                return beta
        return None


def _coerce_rate(raw: str | None) -> float | None:
    if raw is None or raw == "":
        return None
    try:
        val = float(str(raw).strip().replace("%", ""))
        return val / 100.0 if abs(val) > 1.0 else val
    except (TypeError, ValueError):
        return None


def _coerce_beta(raw: str | None) -> float | None:
    """Parse a Damodaran beta (a multiplier, not a percentage)."""
    if raw is None or raw == "":
        return None
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return None


@dataclass
class WaccComponents:
    """The three WACC inputs traceable to a Damodaran snapshot version."""

    risk_free_rate: float
    equity_risk_premium: float
    beta: float
    snapshot_version: str
    country: str
    region: str
    sector: str

    @property
    def cost_of_equity(self) -> float:
        return self.risk_free_rate + self.beta * self.equity_risk_premium


__all__ = [
    "DamodaranLoader",
    "DamodaranSnapshot",
    "WaccComponents",
    "default_datasets_root",
]
