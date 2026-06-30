"""API key authentication middleware (AGENTS_18 §2.6).

Validates a ``Bearer fany_...`` API key against the API key service, checks
the route's required scope (``@require_scope("read:deals")`` decorator), and
logs usage. Wires the validated key onto ``request.state.api_key`` so routes
can read the principal without re-validating.

The middleware is the single auth path on the public API surface
(``/api/v1/*``); the settings surface (``/settings/*``) is browser-only behind
the BFF (mirrors the AGENTS_16/17 posture).
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import HTTPException, Request, Response

from fany_integrations.auth import IntegrationsPrincipal
from fany_integrations.services import APIKeyService


def require_scope(scope: str) -> Callable[..., Any]:
    """Decorator that marks a route as requiring ``scope``.

    Stashes ``required_scope`` on the route function so the middleware can
    read it after authentication. The decorator does not enforce the scope
    itself (the middleware does, after validating the key) so the route stays
    a plain async function.
    """

    def _decorator(func: Any) -> Any:
        func.required_scope = scope
        return func

    return _decorator


def _resolve_required_scope(request: Request) -> str | None:
    """Resolve the route's required scope, walking FastAPI's router tree.

    FastAPI 0.115+ mounts included routers as ``_IncludedRouter`` entries on
    ``app.router.routes``; the matched route's endpoint (with the
    ``required_scope`` attribute set by :func:`require_scope`) lives on the
    inner ``APIRoute``. ``request.scope["route"]`` is not populated until after
    routing completes, so the middleware resolves it itself by matching the
    request path + method against the app's router tree.
    """
    path = request.url.path
    method = request.method
    app = request.app
    for route in app.router.routes:
        route_path = getattr(route, "path", None)
        if route_path is not None:
            # Direct APIRoute match.
            if route_path == path and method in getattr(route, "methods", set()):
                ep = getattr(route, "endpoint", None)
                return getattr(ep, "required_scope", None) if ep else None
            continue
        # _IncludedRouter: walk the inner router's routes.
        inner = getattr(route, "original_router", None)
        if inner is None:
            continue
        for sub in getattr(inner, "routes", []):
            sub_path = getattr(sub, "path", None)
            if sub_path is None:
                continue
            try:
                from starlette.routing import compile_path

                match = compile_path(sub_path)[0].match(path)
            except Exception:
                match = None
            if not match:
                continue
            if method not in getattr(sub, "methods", set()):
                continue
            ep = getattr(sub, "endpoint", None)
            return getattr(ep, "required_scope", None) if ep else None
    return None


async def authenticate_api_key(
    request: Request,
    key_service: APIKeyService,
) -> dict[str, Any]:
    """Validate the request's API key + enforce the route's required scope.

    Returns the validated key row as a dict (``{id, user_id, scopes, ...}``).
    Raises 401 on a missing/invalid key, 403 on a scope mismatch. Logs usage
    for both success + failure (AGENTS_18 §6: usage logging records requests).
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        _log_usage(key_service, request, api_key_id=None, status_code=401)
        raise HTTPException(401, "Missing or invalid Authorization header")
    raw_key = auth_header[7:]
    api_key = key_service.validate(raw_key)
    if api_key is None:
        _log_usage(key_service, request, api_key_id=None, status_code=401)
        raise HTTPException(401, "Invalid API key")
    required_scope = _resolve_required_scope(request)
    if required_scope and not key_service.has_scope(api_key, required_scope):
        _log_usage(key_service, request, api_key_id=api_key.id, status_code=403)
        raise HTTPException(403, f"Missing required scope: {required_scope}")
    request.state.api_key = api_key
    request.state.principal = IntegrationsPrincipal(
        user_id=api_key.user_id,
        role="api_key",
        organization_id=None,
        ip_address=request.client.host if request.client else None,
    )
    return api_key.model_dump(mode="json")


def _log_usage(
    key_service: APIKeyService,
    request: Request,
    *,
    api_key_id: str | None,
    status_code: int,
) -> None:
    """Record a usage row. Best-effort (never raises)."""
    if api_key_id is None:
        return
    try:
        key_service.log_usage(
            api_key_id=api_key_id,
            endpoint=request.url.path,
            method=request.method,
            status_code=status_code,
            response_time_ms=None,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    except Exception:
        pass


def build_api_key_middleware(
    key_service: APIKeyService,
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Build a Starlette middleware that authenticates ``/api/v1/*`` requests.

    The middleware runs the API key auth, measures the response time, and
    logs the usage row after the response completes (so the response_time_ms
    field is populated). Settings routes (``/settings/*``) + health routes
    (``/healthz``, ``/readyz``) bypass the middleware.
    """

    async def _middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        path = request.url.path
        if not path.startswith("/api/v1") or path in ("/api/v1", "/api/v1/"):
            return await call_next(request)
        start = time.monotonic()
        api_key_id: str | None = None
        try:
            api_key = await authenticate_api_key(request, key_service)
            api_key_id = api_key.get("id")
        except HTTPException as exc:
            response = Response(
                content=f'{{"detail":"{exc.detail}"}}',
                status_code=exc.status_code,
                media_type="application/json",
            )
            elapsed_ms = int((time.monotonic() - start) * 1000)
            _log_usage_with_time(
                key_service,
                request,
                api_key_id=api_key_id,
                status_code=exc.status_code,
                response_time_ms=elapsed_ms,
            )
            return response
        response = await call_next(request)
        elapsed_ms = int((time.monotonic() - start) * 1000)
        _log_usage_with_time(
            key_service,
            request,
            api_key_id=api_key_id,
            status_code=response.status_code,
            response_time_ms=elapsed_ms,
        )
        return response

    return _middleware


def _log_usage_with_time(
    key_service: APIKeyService,
    request: Request,
    *,
    api_key_id: str | None,
    status_code: int,
    response_time_ms: int,
) -> None:
    if api_key_id is None:
        return
    try:
        key_service.log_usage(
            api_key_id=api_key_id,
            endpoint=request.url.path,
            method=request.method,
            status_code=status_code,
            response_time_ms=response_time_ms,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    except Exception:
        pass


__all__ = [
    "authenticate_api_key",
    "build_api_key_middleware",
    "require_scope",
]
