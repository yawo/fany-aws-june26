"""Production network isolation (FULL_REVIEW_1 I2).

The dev compose publishes host ports on the data stores + every internal
service for local development. The PRD's "well-architected: secure" mandate +
EU AI Act Art. 15 (cybersecurity) require that, in production, only the
portal BFF is reachable from outside `fany.internal`. This test asserts the
`docker-compose.prod.yml` override drops every internal host port binding so a
misconfigured ingress cannot reach `POST /rules/feedback` or
`POST /audit/events` without crossing the BFF.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = REPO_ROOT / "infra" / "docker-compose.yml"
PROD = REPO_ROOT / "infra" / "docker-compose.prod.yml"

#: Services that must remain reachable from the host in production. Only the
#: portal BFF is browser-facing; everything else is internal-only.
_EDGE_SERVICES = {"app"}


def _compose_config() -> dict:
    """Render the merged base + prod compose config as a dict."""
    import yaml

    # The prod override declares `env_file: .env` (fail-fast in production);
    # compose refuses to even render the config when that file is absent, as
    # in CI. Provide an empty placeholder for the render only, and remove it
    # afterwards if we created it — never touch a real local .env.
    env_file = PROD.parent / ".env"
    created = False
    if not env_file.exists():
        env_file.write_text("")
        created = True
    try:
        result = subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(BASE),
                "-f",
                str(PROD),
                "config",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        if created:
            env_file.unlink(missing_ok=True)
    return yaml.safe_load(result.stdout)


@pytest.mark.skipif(
    subprocess.run(["which", "docker"], capture_output=True).returncode != 0,
    reason="docker is required to render the merged compose config",
)
def test_prod_override_drops_internal_host_ports() -> None:
    config = _compose_config()
    services = config.get("services", {})
    exposed = {name for name, svc in services.items() if svc.get("ports")}
    # Only the portal BFF (the browser ingress) may carry a host port binding.
    extra = exposed - _EDGE_SERVICES
    assert not extra, (
        "production compose must not publish host ports for internal services; "
        f"found ports on: {sorted(extra)} (only {_EDGE_SERVICES} may be exposed)"
    )


def test_prod_override_file_declares_the_edge_network() -> None:
    """The prod override relies on the `fany.edge` network from the base file."""
    import yaml

    base = yaml.safe_load(BASE.read_text())
    assert "fany.edge" in base.get("networks", {}), (
        "base compose must declare the fany.edge network so the prod override "
        "can attach portal as the sole browser ingress"
    )


def test_portal_is_attached_to_both_networks() -> None:
    """The portal BFF is the sole service on both fany.internal + fany.edge."""
    import yaml

    base = yaml.safe_load(BASE.read_text())
    portal = base["services"]["app"]
    nets = portal.get("networks", [])
    assert (
        "fany.internal" in nets and "fany.edge" in nets
    ), "portal must be on both networks so it is the sole browser ingress"
    # No other service is on the edge network.
    for name, svc in base["services"].items():
        if name == "app":
            continue
        svc_nets = svc.get("networks", [])
        assert (
            "fany.edge" not in svc_nets
        ), f"{name} must not be on fany.edge (portal is the sole ingress)"
