# Fany — Performance Baselines

> Load test placeholders (AGENTS_01 integration). Run via `make load-test`.

## Ingestion (tests/infra/test_load_ingestion.py)

- Fixture: 50-page PDF.
- Threshold: extraction completes within 60s.
- Memory: p95 < 1 GB resident.
- CPU: bounded to a single worker in v1.

Document observed baselines here as the ingestion pipeline matures.
