"""Custom domain routes (AGENTS_19 §2.3)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from fany_branding.auth import BrandingPrincipal, require_principal
from fany_branding.errors import BrandingError, DuplicateDomainError
from fany_branding.models import (
    CreateDomainRequest,
    CreateDomainResponse,
    DomainListResponse,
    TlsStatusResponse,
    VerifyDomainResponse,
)
from fany_branding.models.custom_domain import TXT_PREFIX
from fany_branding.services.domain_verifier import DomainVerifier
from fany_branding.services.tls_provisioner import TLSProvisioner
from fany_branding.storage import BrandingStore


def build_router(
    *,
    store: BrandingStore,
    verifier: DomainVerifier,
    tls_provisioner: TLSProvisioner,
) -> APIRouter:
    router = APIRouter(prefix="/settings/domains", tags=["domains"])

    @router.get("", response_model=DomainListResponse)
    async def list_domains(
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.org_or_user
        domains = store.list_custom_domains(organization_id=org_id)
        items: list[dict[str, Any]] = []
        for d in domains:
            items.append(
                {
                    "id": d.id,
                    "domain": d.domain,
                    "status": d.status,
                    "verified_at": d.verified_at,
                    "tls_provisioned_at": d.tls_provisioned_at,
                    "dns_instructions": {
                        "type": "CNAME",
                        "name": d.domain,
                        "value": d.cname_target,
                    },
                }
            )
        return {"domains": items}

    @router.post("", response_model=CreateDomainResponse, status_code=201)
    async def create_domain(
        body: CreateDomainRequest,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        org_id = principal.org_or_user
        try:
            custom_domain, dns_instructions, cname_target = verifier.create_verification(
                organization_id=org_id, domain=body.domain
            )
        except DuplicateDomainError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        return {
            "id": custom_domain.id,
            "domain": custom_domain.domain,
            "verification_token": custom_domain.verification_token,
            "dns_instructions": {
                "type": "TXT",
                "name": TXT_PREFIX,
                "value": custom_domain.verification_token,
            },
            "cname_target": cname_target,
        }

    @router.post("/{domain_id}/verify", response_model=VerifyDomainResponse)
    async def verify_domain(
        domain_id: str,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        _enforce_org_scope(store, principal, domain_id)
        try:
            result = verifier.verify(domain_id)
        except BrandingError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        # Verified domains trigger TLS provisioning automatically (AGENTS_19
        # §2.5 + §6: "TLS certificate provisions automatically"). Re-read the
        # domain so the response reflects the post-provision status (verified ->
        # active) rather than the pre-provision snapshot.
        if result["verified"]:
            try:
                tls_provisioner.provision(domain_id)
            except Exception as exc:
                # Provisioning failure does not undo the verification; the
                # domain stays ``verified`` so the analyst can retry.
                result["next_step"] = (
                    f"Verified, but TLS provisioning failed: {exc}. Retry via the "
                    f"TLS status endpoint."
                )
            updated = store.get_custom_domain(domain_id)
            if updated is not None:
                result["status"] = updated.status
        return result

    @router.delete("/{domain_id}")
    async def delete_domain(
        domain_id: str,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, bool]:
        _enforce_org_scope(store, principal, domain_id)
        store.delete_custom_domain(domain_id)
        return {"success": True}

    @router.get("/{domain_id}/tls-status", response_model=TlsStatusResponse)
    async def tls_status(
        domain_id: str,
        principal: Annotated[BrandingPrincipal, Depends(require_principal)],
    ) -> dict[str, Any]:
        _enforce_org_scope(store, principal, domain_id)
        try:
            return tls_provisioner.tls_status(domain_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return router


def _enforce_org_scope(store: BrandingStore, principal: BrandingPrincipal, domain_id: str) -> None:
    """404 a domain that does not belong to the principal's org (no leak)."""
    custom_domain = store.get_custom_domain(domain_id)
    if custom_domain is None or custom_domain.organization_id != principal.org_or_user:
        raise HTTPException(status_code=404, detail=f"domain {domain_id!r} not found")


__all__ = ["build_router"]
