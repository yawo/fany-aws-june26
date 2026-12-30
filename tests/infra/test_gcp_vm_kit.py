"""GCP VM deploy kit (infra/gcp-vm): static guards.

The kit is what Lu pastes into Cloud Shell once; the startup script does
the rest on the VM. These tests pin the safety properties that matter:
secrets are generated on the VM (never committed), the diligence opt-in
is explicit, only Caddy faces the internet, and .env generation is
idempotent (never overwritten on reboot).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
KIT = REPO_ROOT / "infra" / "gcp-vm"
SCRIPT = KIT / "startup-script.sh"
OVERRIDE = KIT / "docker-compose.gcp.yml"
README = KIT / "README.md"


def test_kit_files_exist() -> None:
    for path in (SCRIPT, OVERRIDE, README):
        assert path.is_file(), f"missing deploy kit file: {path}"


def test_startup_script_is_valid_bash() -> None:
    result = subprocess.run(
        ["bash", "-n", str(SCRIPT)], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_secrets_generated_on_vm_never_committed() -> None:
    script = SCRIPT.read_text()
    # Random generation on the VM, env written once and locked down.
    assert "openssl rand" in script
    assert 'if [ ! -f infra/.env ]' in script, ".env must never be overwritten"
    assert "chmod 600 infra/.env" in script
    # No dev placeholder secret may survive into the generated env path:
    # the script replaces the dev password in every DSN.
    assert "fany_dev_password" in script  # the sed that scrubs it
    for text in (script, OVERRIDE.read_text(), README.read_text()):
        assert "dummy-" not in text or "LLM" in text


def test_opt_in_all_five_workstreams_external_research_off() -> None:
    expected = "data_room,financial_dd,commercial_dd,lbo_review,spa_review"
    assert expected in SCRIPT.read_text()
    assert expected in OVERRIDE.read_text()
    assert 'FANY_DILIGENCE_EXTERNAL_RESEARCH_ENABLED: "false"' in OVERRIDE.read_text()


def test_only_caddy_faces_the_internet() -> None:
    override = OVERRIDE.read_text()
    # BFF bound to localhost; Caddy owns 80/443.
    assert '"127.0.0.1:8089:8089"' in override
    assert '"80:80"' in override and '"443:443"' in override
    # Portal SPA is mounted so the BFF serves the UI, not the placeholder.
    assert "FANY_PORTAL_DIST: /app/portal-dist" in override


@pytest.mark.skipif(
    subprocess.run(["which", "docker"], capture_output=True).returncode != 0,
    reason="docker is required to render the merged compose config",
)
def test_merged_compose_renders() -> None:
    import yaml

    env_file = REPO_ROOT / "infra" / ".env"
    created = False
    if not env_file.exists():
        env_file.write_text("")
        created = True
    caddyfile = KIT / "Caddyfile"
    created_caddy = False
    if not caddyfile.exists():
        caddyfile.write_text(":80 {\n\treverse_proxy app:8089\n}\n")
        created_caddy = True
    try:
        result = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(REPO_ROOT / "infra" / "docker-compose.yml"),
                "-f",
                str(REPO_ROOT / "infra" / "docker-compose.prod.yml"),
                "-f",
                str(OVERRIDE),
                "config",
            ],
            capture_output=True,
            text=True,
            check=True,
            env={
                **os.environ,
                "FANY_PORTAL_DIST_HOST": str(REPO_ROOT / "portal" / "dist"),
            },
        )
    finally:
        if created:
            env_file.unlink(missing_ok=True)
        if created_caddy:
            caddyfile.unlink(missing_ok=True)
    services = yaml.safe_load(result.stdout).get("services", {})
    assert "caddy" in services and "app" in services
    app_ports = services["app"].get("ports", [])
    assert app_ports and all(
        str(p.get("host_ip")) == "127.0.0.1" for p in app_ports
    ), f"app must bind localhost only, got {app_ports}"
    assert services["worker"].get("pull_policy") == "never"
    # Extraction worker must fit Docling/torch: the old prod limit
    # (0.5 CPU / 512M) OOM-killed every extraction job live
    # (30 Dec 2026), leaving documents `uploaded` + extraction 404.
    limits = (
        services["worker"].get("deploy", {}).get("resources", {}).get("limits", {})
    )
    memory = limits.get("memory")
    memory_bytes = int(memory) if str(memory).isdigit() else None
    assert memory in ("4G", "4294967296") or (
        memory_bytes is not None and memory_bytes >= 4 * 1024**3
    ), f"worker memory limit too small for Docling: {memory!r}"
    assert float(limits.get("cpus", 0)) >= 2.0
    assert services["minio"]["image"] == "pgsty/silo:latest"
    # Reboot healthcheck windows: base compose gives ~60s total and
    # TimescaleDB recovery overran it live (30 Dec 2026), aborting
    # `compose up` before app started. Rendered config must carry
    # the widened start_period/retries from the GCP override.
    pg_health = services["postgres"].get("healthcheck", {})
    assert pg_health.get("start_period") in ("1m0s", "60s", 60_000_000_000)
    assert pg_health.get("retries") == 36
    for svc in ("falkordb", "redis", "minio"):
        health = services[svc].get("healthcheck", {})
        assert health.get("start_period") in ("30s", 30_000_000_000), svc
        assert health.get("retries") == 24, svc
    # Portal SPA bind mount must land on <checkout>/portal/dist.
    # Regression: ../../portal/dist resolved from the project dir
    # (infra/) to /opt/portal/dist on the VM (empty) and / was 404.
    app_vols = services["app"].get("volumes", [])
    assert any(
        str(v.get("source", "")) == str(REPO_ROOT / "portal" / "dist")
        and str(v.get("target", "")) == "/app/portal-dist"
        for v in app_vols
        if isinstance(v, dict)
    ), f"app must mount portal/dist at /app/portal-dist, got {app_vols}"
    caddy_vols = services["caddy"].get("volumes", [])
    assert any(
        str(v.get("source", "")).endswith("infra/gcp-vm/Caddyfile")
        for v in caddy_vols
        if isinstance(v, dict)
    ), f"caddy must mount the generated Caddyfile, got {caddy_vols}"


def test_first_boot_pull_failures_fixed() -> None:
    override = OVERRIDE.read_text()
    script = SCRIPT.read_text()
    # worker reuses the locally built app image; never pull fany/app.
    assert "pull_policy: never" in override
    # MinIO community images are no longer public (quay 401 / Hub 404);
    # the kit pins the drop-in silo fork instead.
    assert "image: pgsty/silo:latest" in override
    assert "quay.io/minio" not in override
    # Build app explicitly before up; no `up --build` pull race.
    assert '"${COMPOSE[@]}" build app' in script
    assert "up -d --build" not in script
    # Marker only after full success, so a failed first boot retries.
    assert script.rindex('touch "$MARKER"') > script.index("alembic upgrade head done")


def test_caddyfile_path_aligned_and_self_healing() -> None:
    override = OVERRIDE.read_text()
    script = SCRIPT.read_text()
    # Compose resolves relative mounts from the project dir (infra/),
    # so the override must point into gcp-vm/ where the script writes.
    assert "./gcp-vm/Caddyfile:/etc/caddy/Caddyfile:ro" in override
    assert "- ./Caddyfile:" not in override
    assert "infra/gcp-vm/Caddyfile" in script
    # Self-heal the directory docker auto-created at the wrong path.
    assert "infra/Caddyfile" in script and "rm -rf" in script
    # Every boot updates the checkout so metadata script fixes land;
    # untracked .env/dist/Caddyfile survive reset --hard.
    assert 'git reset --hard "origin/$BRANCH"' in script


def test_portal_dist_mount_path_aligned_and_self_healing() -> None:
    override = OVERRIDE.read_text()
    script = SCRIPT.read_text()
    # Host path comes from the script-exported absolute path, with the
    # correct relative default from the project dir (infra/) for
    # manual runs. The old ../../ form escaped the checkout.
    assert "${FANY_PORTAL_DIST_HOST:-../portal/dist}:/app/portal-dist:ro" in override
    assert "- ../../portal/dist" not in override
    assert 'export FANY_PORTAL_DIST_HOST="$APP_DIR/portal/dist"' in script
    # .env carries the container path, never the example's empty value;
    # pre-fix .env files are healed in place (empty value only).
    assert 'set_env FANY_PORTAL_DIST "/app/portal-dist"' in script
    assert "s|^FANY_PORTAL_DIST=$|FANY_PORTAL_DIST=/app/portal-dist|" in script
    # Stray empty dir docker created at the wrong mount source is
    # removed with rmdir (empty-only, never recursive).
    assert "rmdir /opt/portal/dist /opt/portal" in script


def test_reboot_healthcheck_windows_and_up_retry() -> None:
    override = OVERRIDE.read_text()
    script = SCRIPT.read_text()
    # Postgres: 60s grace (failures uncounted) + 36 counted retries.
    assert "retries: 36" in override
    assert "start_period: 60s" in override
    # Lighter stores widened too; they gate app/worker the same way.
    assert override.count("start_period: 30s") == 4  # 3 stores + worker
    assert override.count("retries: 24") == 3
    # Startup script retries compose up once instead of dying on a
    # dependency that turns healthy seconds after its window closes.
    assert "retrying once in 30s" in script
    assert script.count('"${COMPOSE[@]}" up -d') == 2


def test_rebuild_when_checkout_changed() -> None:
    script = SCRIPT.read_text()
    # Builds must not be gated on the first-boot marker alone: a reset
    # pulls new master, and without a rebuild the old image keeps
    # running merged-away code (observed live 30 Dec 2026, PR #32).
    assert '[ ! -f "$MARKER" ] && NEED_BUILD=1' in script
    assert '[ "$HEAD_SHA" != "$BUILT_SHA" ] && NEED_BUILD=1' in script
    assert 'if [ "$NEED_BUILD" = 1 ]; then' in script
    assert 'if [ ! -f portal/dist/index.html ] || [ "$NEED_BUILD" = 1 ]' in script
    # Built SHA recorded only at the end (after build + up + health),
    # so a failed build retries next boot despite unchanged HEAD.
    assert script.index(".deploy-built-sha") < script.index("building app image")
    assert script.rindex(".deploy-built-sha") > script.index("app healthy")

# ci retrigger: known flakes (EvidencePanel, duplicate-workbook)


def test_worker_extraction_capacity() -> None:
    prod = (REPO_ROOT / "infra" / "docker-compose.prod.yml").read_text()
    assert "memory: 512M" not in prod
    arq = (REPO_ROOT / "infra" / "arq_worker.py").read_text()
    assert "ingestion_extract_document" in arq
    assert "max_jobs" in arq and "job_timeout" in arq


def test_redis_url_uses_container_name_alias() -> None:
    """Live 30 Dec 2026: 'connecting to redis:6379 Name or service not
    known' in app logs; pin redis URLs to the fany-redis container_name
    alias in the GCP override (app + worker) and generated .env."""
    override = OVERRIDE.read_text()
    assert override.count("redis://fany-redis:6379/0") >= 6
    assert "redis://redis:6379" not in override
    script = SCRIPT.read_text()
    assert 'set_env REDIS_URL "redis://fany-redis:6379/0"' in script
    assert 'set_env FANY_REDIS_URL "redis://fany-redis:6379/0"' in script
