"""SSO routes (AGENTS_16 §2.5).

``GET  /auth/sso/{org_slug}``         — redirect to the IdP (SAML/OIDC).
``GET  /auth/sso/{org_slug}/callback`` — complete the flow + issue tokens.
``POST /admin/sso``                    — create an SSO configuration.
``PUT  /admin/sso/{id}``               — update an SSO configuration.
``DELETE /admin/sso/{id}``             — delete an SSO configuration.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse

from fany_auth.middleware.auth_middleware import CurrentUser
from fany_auth.middleware.rbac_middleware import require_permission
from fany_auth.models.sso import (
    CreateSsoRequest,
    SsoConfiguration,
    UpdateSsoRequest,
)
from fany_auth.services import AuthService
from fany_auth.services.auth_service import AuthError
from fany_auth.services.oidc_service import OidcError
from fany_auth.services.saml_service import SamlError


def _encrypt_sso_config(service: AuthService, payload: dict[str, Any]) -> str:
    import json

    from fany_auth.services.crypto import encrypt

    plaintext = json.dumps(payload)
    return encrypt(
        plaintext,
        key=service.settings.sso_encryption_key,
        salt=b"fany-auth-sso-salt",
    )


def build_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth-sso"])

    @router.get("/sso/{org_slug}")
    async def sso_login(
        org_slug: str,
        relay_state: Annotated[str | None, Query()] = None,
    ) -> RedirectResponse:
        try:
            url = service.sso_login_url(org_slug=org_slug, relay_state=relay_state)
        except (AuthError, SamlError, OidcError) as exc:
            status = exc.status if isinstance(exc, AuthError) else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        return RedirectResponse(url=url, status_code=302)

    @router.get("/sso/{org_slug}/callback")
    async def sso_callback(
        org_slug: str,
        samlresponse: Annotated[str | None, Query(alias="SAMLResponse")] = None,
        code: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        try:
            pair = service.sso_callback(
                org_slug=org_slug,
                saml_response_b64=samlresponse,
                oidc_code=code,
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
        except (SamlError, OidcError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        out: dict[str, Any] = {
            "access_token": pair.access_token,
            "refresh_token": pair.refresh_token,
            "token_type": pair.token_type,
            "expires_in": pair.expires_in,
            "is_new_user": pair.is_new_user,
        }
        if pair.user is not None:
            out["user"] = pair.user.model_dump(mode="json")
        return out

    return router


def build_admin_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/admin/sso", tags=["admin-sso"])

    @router.get("")
    async def list_sso(
        admin: Annotated[CurrentUser, Depends(require_permission("manage:system"))],
        organization_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        """List SSO configurations (AGENTS_16 §2.5 + §2.9 admin UI).

        Optional ``organization_id`` filters; without it the admin sees every
        configuration (mirrors the admin users list). The encrypted config blob
        is never returned (the admin UI only needs the metadata).
        """
        if service._mfa_store is None:
            raise HTTPException(status_code=503, detail="SSO store not available")
        configs = (
            service._mfa_store.list_sso_configurations(organization_id=organization_id)
            if organization_id
            else service._mfa_store.list_all_sso_configurations()
        )
        rows: list[dict[str, Any]] = []
        for row in configs:
            rows.append(
                {
                    "id": row.id,
                    "organization_id": row.organization_id,
                    "provider_type": row.provider_type,
                    "name": row.name,
                    "attribute_mapping": row.attribute_mapping.model_dump(),
                    "enabled": row.enabled,
                    "created_at": row.created_at,
                    "updated_at": row.updated_at,
                }
            )
        return {"configurations": rows}

    @router.post("")
    async def create_sso(
        body: CreateSsoRequest,
        admin: Annotated[CurrentUser, Depends(require_permission("manage:system"))],
    ) -> dict[str, str]:
        if service._mfa_store is None:
            raise HTTPException(status_code=503, detail="SSO store not available")
        encrypted = _encrypt_sso_config(service, body.config.model_dump(exclude_none=True))
        try:
            row = service._mfa_store.create_sso_configuration(
                organization_id=str(body.organization_id),
                provider_type=body.provider_type,
                name=body.name,
                config_encrypted=encrypted,
                attribute_mapping=body.attribute_mapping,
                enabled=body.enabled,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"id": row.id}

    @router.put("/{configuration_id}")
    async def update_sso(
        configuration_id: str,
        body: UpdateSsoRequest,
        admin: Annotated[CurrentUser, Depends(require_permission("manage:system"))],
    ) -> dict[str, bool]:
        if service._mfa_store is None:
            raise HTTPException(status_code=503, detail="SSO store not available")
        config_encrypted: str | None = None
        if body.config is not None:
            config_encrypted = _encrypt_sso_config(
                service, body.config.model_dump(exclude_none=True)
            )
        try:
            service._mfa_store.update_sso_configuration(
                configuration_id,
                provider_type=body.provider_type,
                name=body.name,
                config_encrypted=config_encrypted,
                attribute_mapping=body.attribute_mapping,
                enabled=body.enabled,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"success": True}

    @router.delete("/{configuration_id}")
    async def delete_sso(
        configuration_id: str,
        admin: Annotated[CurrentUser, Depends(require_permission("manage:system"))],
    ) -> dict[str, bool]:
        if service._mfa_store is None:
            raise HTTPException(status_code=503, detail="SSO store not available")
        ok = service._mfa_store.delete_sso_configuration(configuration_id)
        if not ok:
            raise HTTPException(status_code=404, detail="SSO configuration not found")
        return {"success": True}

    # Re-export so the type-checker keeps the import.
    _ = SsoConfiguration
    return router


__all__ = ["build_admin_router", "build_router"]
