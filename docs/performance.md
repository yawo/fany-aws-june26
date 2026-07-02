# Fany — Performance Baselines

> Load test placeholders (AGENTS_01 integration). Run via `make load-test`.

## Ingestion (tests/infra/test_load_ingestion.py)

- Fixture: 50-page PDF.
- Threshold: extraction completes within 60s.
- Memory: p95 < 1 GB resident.
- CPU: bounded to a single worker in v1.

Document observed baselines here as the ingestion pipeline matures.

## Dashboard summary cache — deviation (FABLE_REVIEW_1 P3-2)

PLAN_ADDITION_1 §9.3 specifies a Redis-cached dashboard summary (5-minute TTL,
invalidated on deal status change). **Not implemented in v1.** The dashboard
service (`services/dashboard`) computes `/bff/dashboard/summary` by fanning out
to ~4 upstream services per request.

Signed-off deviation because it is a latency optimisation, not a correctness
gap: at demo deal counts the fan-out is well within budget, and a stale cache
carries its own correctness risk (the invalidation-on-status-change hook is the
tricky part). The upgrade is mechanical when deal counts grow — compose already
runs Redis; add `REDIS_URL` to the `dashboard` service, wrap `summary()` in a
`get/set` with a 5-min TTL keyed on `(principal_id, client_id, deal_ids)`, and
delete the key from the deal-status-change path. Track as a month-N task.
