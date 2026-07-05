"""POST /output/pack returns all URLs; PDFs open (AGENTS_09)."""

from __future__ import annotations

import io

from fany_output.api import create_app
from fastapi.testclient import TestClient
from openpyxl import load_workbook  # noqa: F401  (sanity that the dep is present)
from pypdf import PdfReader


def _client(pack_service, pack_store) -> TestClient:
    return TestClient(create_app(service=pack_service, store=pack_store))


def test_post_output_pack_returns_all_urls(pack_service, pack_store) -> None:
    client = _client(pack_service, pack_store)
    resp = client.post("/output/pack?deal_id=01J0DEAL000000000000000001")
    assert resp.status_code == 201
    body = resp.json()
    for key in (
        "one_page_pdf_url",
        "analysis_pack_pdf_url",
        "audit_json_url",
        "excel_url",
        "generated_at",
        "template_version",
    ):
        assert key in body, f"missing {key}"
    assert body["template_version"]
    assert body["excel_url"]


def test_pdfs_open_after_pack_build(pack_service, pack_store) -> None:
    client = _client(pack_service, pack_store)
    body = client.post("/output/pack?deal_id=01J0DEAL000000000000000001").json()
    one = pack_store.get(body["one_page_pdf_url"])
    pack = pack_store.get(body["analysis_pack_pdf_url"])
    assert one and one[:4] == b"%PDF"
    assert pack and pack[:4] == b"%PDF"
    assert len(PdfReader(io.BytesIO(one)).pages) == 1
    assert len(PdfReader(io.BytesIO(pack)).pages) >= 1


def test_download_endpoint_serves_pdf(pack_service, pack_store) -> None:
    client = _client(pack_service, pack_store)
    client.post("/output/pack?deal_id=01J0DEAL000000000000000001")
    r = client.get("/output/01J0DEAL000000000000000001/one_page.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"


def test_download_unknown_kind_404(pack_service, pack_store) -> None:
    client = _client(pack_service, pack_store)
    r = client.get("/output/01J0DEAL000000000000000001/does_not_exist.pdf")
    assert r.status_code == 404


def test_simulator_spec_endpoint(pack_service, pack_store) -> None:
    client = _client(pack_service, pack_store)
    r = client.get("/output/01J0DEAL000000000000000001/simulator?model=dcf")
    assert r.status_code == 200
    spec = r.json()
    assert spec["model"] == "dcf"
    assert spec["recompute_endpoint"].endswith("/models/dcf?deal_id=01J0DEAL000000000000000001")
    assert any(k["key"] == "growth" for k in spec["knobs"])


def test_ebitda_bridge_steps_carry_adjustment_ids(pack_service, pack_store) -> None:
    """AGENTS_20 headline interaction: each adjustment step is clickable through
    to evidence (carries adjustment_id); the anchor steps are not."""
    client = _client(pack_service, pack_store)
    r = client.get("/output/ebitda-bridge/01J0DEAL000000000000000001")
    assert r.status_code == 200
    steps = r.json()["steps"]
    assert steps[0]["label"] == "Reported EBITDA" and steps[0]["adjustment_id"] is None
    assert steps[-1]["label"] == "Adjusted EBITDA" and steps[-1]["adjustment_id"] is None
    adjustment_steps = [s for s in steps[1:-1] if s["adjustment_id"] is not None]
    assert adjustment_steps, "expected at least one clickable adjustment step"
    # The clickable id resolves via GET /evidence/{id} — i.e. it is a ULID.
    assert all(len(s["adjustment_id"]) == 26 for s in adjustment_steps)


def test_simulator_invalid_model_400(pack_service, pack_store) -> None:
    client = _client(pack_service, pack_store)
    r = client.get("/output/01J0DEAL000000000000000001/simulator?model=bogus")
    assert r.status_code == 400


def test_health_endpoints(pack_service, pack_store) -> None:
    client = _client(pack_service, pack_store)
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_pack_upstream_failure_returns_502(pack_store) -> None:
    """A failing upstream loader surfaces as a 502, not a silent empty pack."""
    from fany_output.pack_service import OutputPackService

    class BoomAF:
        def load(self, deal_id: str):  # type: ignore[no-untyped-def]
            raise ValueError("agents service unreachable")

    svc = OutputPackService(
        af_loader=BoomAF(),
        models_loader=_NullModels(),
        coverage_loader=_NullCoverage(),
        audit_loader=_NullAudit(),
    )
    client = TestClient(create_app(service=svc, store=pack_store))
    r = client.post("/output/pack?deal_id=01J0DEAL000000000000000001")
    assert r.status_code == 502
    assert "unreachable" in r.json()["detail"]


class _NullModels:
    def load_dcf(self, deal_id: str):  # type: ignore[no-untyped-def]
        return None

    def load_lbo(self, deal_id: str):  # type: ignore[no-untyped-def]
        return None


class _NullCoverage:
    def load(self, deal_id: str):  # type: ignore[no-untyped-def]
        return {}


class _NullAudit:
    def load(self, deal_id: str):  # type: ignore[no-untyped-def]
        return {}
