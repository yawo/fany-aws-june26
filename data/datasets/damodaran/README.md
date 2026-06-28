# Damodaran datasets cache

`damodaran_loader.py` (AGENTS_07) re-fetches Damodaran public datasets here into
versioned snapshots under `vYYYYMMDD/`. The loader is HTTP-driven against the
public Damodaran spreadsheets; no API key required.

Each snapshot contains:
- `risk_free_rates.csv`  — sovereign 10y yields / T-bill proxies (Damodaran).
- `equity_risk_premiums.csv` — implied + historical ERP by region/country.
- `betas.csv` — sector unlevered/relevered betas (industry-level).

A `manifest.json` records the snapshot version, source URLs, fetch timestamps,
and per-file SHA-256 checksums so assumptions can cite a frozen snapshot.
