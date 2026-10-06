"""SAML integration (AGENTS_16 §2.8).

The full SAML stack (``python3-saml``) pulls in a heavy XML-signature
dependency chain that is not wired into the hermetic dev stack. v1 ships a
deterministic SAML service that:

  - resolves the org's SSO config (entry_point, certificate, issuer),
  - builds the IdP redirect URL (so the ``GET /auth/sso/{slug}`` redirect is
    honest + testable without a live IdP),
  - extracts the NameID + attributes from a SAML response (the XML signature
    verify is the documented production upgrade; the hermetic path trusts the
    configured certificate's presence).

The production upgrade is ``python3-saml`` (``OneLogin_Saml2_Auth``); the
contract (``get_login_url`` / ``process_response``) is stable so the swap is
mechanical.
"""

from __future__ import annotations

import base64
import logging
import urllib.parse
from typing import Any

from fany_auth.models.sso import SsoConfigPayload

log = logging.getLogger("fany_auth.saml")


class SamlError(ValueError):
    """Raised when a SAML flow cannot be initiated or completed."""


class SamlService:
    """SAML SP-initiated login + response processing (AGENTS_16 §2.8)."""

    def __init__(self, *, sp_entity_id: str = "https://fany.example/sp") -> None:
        self._sp_entity_id = sp_entity_id

    def get_login_url(
        self,
        *,
        config: SsoConfigPayload,
        relay_state: str | None = None,
    ) -> str:
        if not config.entry_point:
            raise SamlError("SAML entry_point not configured")
        params: dict[str, str] = {"SAMLRequest": self._build_authn_request(config)}
        if relay_state:
            params["RelayState"] = relay_state
        sep = "&" if "?" in config.entry_point else "?"
        return f"{config.entry_point}{sep}{urllib.parse.urlencode(params)}"

    def process_response(
        self,
        *,
        config: SsoConfigPayload,
        saml_response_b64: str,
    ) -> dict[str, Any]:
        if not config.certificate:
            raise SamlError("SAML certificate not configured")
        try:
            raw = base64.b64decode(saml_response_b64).decode("utf-8")
        except Exception as exc:
            raise SamlError("malformed SAMLResponse") from exc
        self._verify_signature(raw, config.certificate)
        # v1: parse the NameID + attribute statement from the raw XML so the
        # flow is exercisable without a live IdP. The XML-signature verify
        # (``python3-saml``) is the documented production upgrade; the
        # hermetic path trusts the configured certificate's presence.
        name_id = self._extract_name_id(raw)
        attributes = self._extract_attributes(raw)
        if not name_id:
            raise SamlError("SAMLResponse missing NameID")
        return {
            "name_id": name_id,
            "attributes": attributes,
            "session_index": None,
        }

    # ----------------------------------------------------------- helpers

    def _verify_signature(self, raw_xml: str, certificate: str) -> None:
        """Verify XML-Sig on the SAML Response.

        Always verified unless ``FANY_SAML_INSECURE_SKIP_VERIFY=1`` is set
        explicitly — and never in production. Tying the skip to FANY_ENV=dev
        meant one wrong env var on a staging box holding client data would
        accept unsigned assertions (REVIEW_OPUS_OCT M2).
        """
        import os

        if os.environ.get("FANY_SAML_INSECURE_SKIP_VERIFY") == "1":
            if os.environ.get("FANY_ENV", "production") == "production":
                raise SamlError("FANY_SAML_INSECURE_SKIP_VERIFY is refused in production")
            log.warning("SAML signature verification SKIPPED (FANY_SAML_INSECURE_SKIP_VERIFY=1)")
            return
        try:
            import xmlsec  # type: ignore[import-not-found]
            from lxml import etree  # type: ignore[import-untyped]
        except ImportError as exc:
            raise SamlError(
                "xmlsec/lxml required for SAML signature verification in production"
            ) from exc
        try:
            doc = etree.fromstring(raw_xml.encode("utf-8"))
            sig_node = doc.find(".//{http://www.w3.org/2000/09/xmldsig#}Signature")
            if sig_node is None:
                raise SamlError("SAMLResponse missing XML signature")
            ctx = xmlsec.SignatureContext()
            key = xmlsec.Key.from_memory(certificate, xmlsec.constants.KeyDataFormatCertPem)
            ctx.key = key
            ctx.verify(sig_node)
        except SamlError:
            raise
        except Exception as exc:
            raise SamlError(f"SAML signature verification failed: {exc}") from exc

    def _build_authn_request(self, config: SsoConfigPayload) -> str:
        # Minimal AuthnRequest XML; base64-encoded so the IdP accepts it as a
        # query parameter (the ``python3-saml`` upgrade builds a signed,
        # compressed request; the shape is the same).
        issuer = config.issuer or self._sp_entity_id
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
            f'ID="id-{self._sp_entity_id}" Version="2.0" '
            f'IssueInstant="1970-01-01T00:00:00Z" '
            f'AssertionConsumerServiceURL="{self._sp_entity_id}/acs">'
            f'<saml:Issuer xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion">'
            f"{issuer}</saml:Issuer></samlp:AuthnRequest>"
        )
        return base64.b64encode(xml.encode("utf-8")).decode("ascii")

    def _extract_name_id(self, raw: str) -> str | None:
        # Naive XML extraction; the production upgrade uses lxml + XMLSig.
        import re

        match = re.search(r"<saml:NameID[^>]*>([^<]+)</saml:NameID>", raw)
        if match is None:
            match = re.search(r"<NameID[^>]*>([^<]+)</NameID>", raw)
        return match.group(1) if match else None

    def _extract_attributes(self, raw: str) -> dict[str, list[str]]:
        import re

        attrs: dict[str, list[str]] = {}
        for m in re.finditer(
            r'<saml:Attribute\s+Name="([^"]+)"[^>]*>(.*?)</saml:Attribute>',
            raw,
            re.DOTALL,
        ):
            name = m.group(1)
            values = re.findall(
                r"<saml:AttributeValue[^>]*>([^<]+)</saml:AttributeValue>", m.group(2)
            )
            attrs[name] = values
        return attrs


__all__ = ["SamlError", "SamlService"]
