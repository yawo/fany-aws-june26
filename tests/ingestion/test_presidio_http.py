"""Real Presidio HTTP client (AGENTS_01 → AGENTS_08 contract).

Covers the round-2 review finding NEW-GAP-3: when ``PRESIDIO_ENABLED=true``
the ingestion client now POSTs to ``{presidio_endpoint}/anonymise`` instead of
raising ``NotImplementedError``. The live Presidio service is owned by
AGENTS_08; here we exercise the HTTP path against an in-process stub that
honours the published :class:`fany_config.AnonymiseResponse` contract so the
wiring is verified hermetically.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from fany_config.presidio_fixture import DEFAULT_ENTITIES
from fany_ingestion.presidio import AnonymiseResult, anonymise

_PII_TEXT = "Settlement contact: marcus.k@wirecard.example IBAN DE89370400440532013000."


class _PresidioStubHandler(BaseHTTPRequestHandler):
    """Minimal Presidio-compatible anonymiser honouring the AGENTS_08 contract."""

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            req = json.loads(raw)
        except ValueError:
            req = {}
        text = str(req.get("text") or "")
        entities = req.get("entities") or list(DEFAULT_ENTITIES)
        # Reuse the mock fixture's redaction so the stub honours the same
        # entity roster + response shape the real Presidio backend must.
        from fany_config.presidio_fixture import anonymise as mock_anonymise

        out = mock_anonymise(text, entities)
        findings = [
            {
                "entity_type": f["entity_type"],
                "start": f["start"],
                "end": f["end"],
                "text": f["text"],
                "replacement": f"<{f['entity_type']}>",
            }
            for f in out["findings"]
        ]
        body: dict[str, Any] = {
            "anonymised": out["anonymised"],
            "findings": findings,
            "skipped": False,
            "entities": entities,
        }
        payload = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        return


@pytest.fixture
def presidio_endpoint() -> str:
    server = HTTPServer(("127.0.0.1", 0), _PresidioStubHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_real_presidio_http_redacts_pii(presidio_endpoint: str) -> None:
    result = anonymise(
        _PII_TEXT,
        presidio_enabled=True,
        presidio_endpoint=presidio_endpoint,
    )
    assert isinstance(result, AnonymiseResult)
    assert result.skipped is False
    assert "marcus.k@wirecard.example" not in result.anonymised
    assert "DE89370400440532013000" not in result.anonymised
    assert any(f["entity_type"] == "EMAIL_ADDRESS" for f in result.findings)
    assert any(f["entity_type"] == "IBAN_CODE" for f in result.findings)


def test_real_presidio_failure_fails_closed() -> None:
    """A dead Presidio endpoint surfaces as RuntimeError, never silent passthrough."""
    with pytest.raises(RuntimeError):
        anonymise(
            _PII_TEXT,
            presidio_enabled=True,
            presidio_endpoint="http://127.0.0.1:1",  # nothing listening
            timeout=0.5,
        )


def test_real_presidio_requires_endpoint_when_enabled() -> None:
    with pytest.raises(RuntimeError):
        anonymise(_PII_TEXT, presidio_enabled=True, presidio_endpoint=None)


def test_disabled_path_still_uses_mock_fixture() -> None:
    result = anonymise(_PII_TEXT, presidio_enabled=False)
    assert result.skipped is True
    assert "marcus.k@wirecard.example" not in result.anonymised
