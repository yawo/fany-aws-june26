"""FastAPI BFF for the client portal (AGENTS_10).

Browser-facing endpoints (all under ``/bff/*``): auth-aware, deal-scoped
wrappers around the internal services. The browser never sees an internal
base URL or a service-to-service key; it only ever sees short-lived bearer
tokens issued by ``POST /bff/auth/token`` and ``/bff/*`` paths.

Mounted on top of the fany_obs health app so ``/healthz`` + ``/readyz`` behave
like every other fany service.

Auth model (see ``docs/portal_auth.md``):
    * ``POST /bff/auth/token`` issues a signed bearer token for a principal.
    * Every other ``/bff/*`` route requires a valid bearer; 401 otherwise.
    * Cross-deal access (principal allow-list) returns 403.

v1 ships the simpler signed-token mode (PRD: "pick the simpler for v1,
justify in docs/portal_auth.md"); OIDC is the documented upgrade path.
"""

import asyncio
import logging
import os
from collections import deque
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar, cast

import httpx
from fany_config import AuditEvent, AuditEventType, DealMode, FindingStatus, ScreeningPolicy
from fany_settings.models import (
    AnalysisDefaults,
    Appearance,
    ExportFormats,
    Notifications,
)
from fastapi import (
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.middleware.base import RequestResponseEndpoint

from fany_portal.auth import (
    Principal,
    TokenError,
    issue_token,
    verify_token,
)
from fany_portal.clients import (
    AdminClient,
    AgentsClient,
    AuditClient,
    AuthClient,
    BillingClient,
    BrandingClient,
    DashboardClient,
    GraphClient,
    IngestionClient,
    IntegrationsClient,
    ModelsClient,
    NotificationsClient,
    OutputClient,
    RulesClient,
    SettingsClient,
    TeamsClient,
)
from fany_portal.settings import PortalSettings

log = logging.getLogger("fany_portal.api")

# --------------------------------------------------------------------------- models


class TokenRequest(BaseModel):
    """Issue a BFF bearer token.

    v1 accepts an explicit ``client_id`` + ``user_id`` (the portal has no IdP
    wired in yet). Production OIDC replaces this with an authorization-code
    exchange; see ``docs/portal_auth.md``.
    """

    user_id: str = Field(..., min_length=1)
    client_id: str = Field(..., min_length=1)
    #: None = every deal of the client; [] = none (REVIEW_OPUS_OCT M1).
    deal_ids: list[str] | None = None


class PortfolioCompanyCreate(BaseModel):
    """Register a portfolio company (AGENTS_27). fund_id is derived server-side
    from the principal, never trusted from the browser."""

    name: str = Field(..., min_length=1)
    status: str = "active"


class PortfolioSnapshotCreate(BaseModel):
    """A quarterly monitoring snapshot (AGENTS_27, REVIEW_OPUS_OCT H1).

    Two shapes, both assembled server-side:

    * ``run_id``: the engine path. The quarterly filing was uploaded to the
      company's monitoring deal and run (AGENTS_23 incremental run); the BFF
      reads that run's ``AdjustedFinancials`` from the agents service. This is
      the Fany-normalised baseline monitoring is sold on.
    * ``ebitda``[, ``revenue``]: the manual form, stored with status
      ``unverified``, shown as such, and never billed.

    The browser never supplies an ``AdjustedFinancials`` payload itself.
    """

    period: str = Field(..., min_length=1)
    run_id: str | None = None
    ebitda: float | None = None
    revenue: float | None = None
    deal_id: str | None = None

    @model_validator(mode="after")
    def _run_or_numbers(self) -> "PortfolioSnapshotCreate":
        if self.run_id is None and self.ebitda is None:
            raise ValueError("either run_id (engine) or ebitda (manual, unverified) is required")
        return self


class LoginRequest(BaseModel):
    """Email + password login (P1-1/P1-2).

    Proxied to the AGENTS_15 auth service; the BFF principal is derived from
    the verified login response, not from these fields.
    """

    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int


class FindingReviewRequest(BaseModel):
    """DD M5 browser review body: status + note only.

    Reviewer identity comes from the authenticated principal, never the
    browser; generated facts cannot be edited through review
    (extra="forbid" rejects amount/source_refs/reviewer/... with 422).
    ``reviewer_note`` omitted keeps the note; explicit null clears it.
    """

    model_config = ConfigDict(extra="forbid")

    status: FindingStatus
    reviewer_note: str | None = None


class FeedbackRequest(BaseModel):
    """BFF view of AGENTS_08 ``POST /feedback``.

    Validates the modified-payload rule locally so a 400 reaches the analyst
    before the upstream call (mirrors the fany_config.FeedbackRequest
    contract: decision=modified requires modified_payload).
    """

    target_ulid: str
    decision: str
    reason: str
    analyst_id: str
    deal_id: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    modified_payload: dict[str, Any] | None = None
    rejection_reason: Literal["extraction_error", "judgment_disagreement"] | None = None

    @model_validator(mode="after")
    def _modified_requires_payload(self) -> "FeedbackRequest":
        if self.decision == "modified" and not self.modified_payload:
            raise ValueError("decision=modified requires modified_payload")
        if self.decision == "rejected" and self.rejection_reason is None:
            raise ValueError("decision=rejected requires rejection_reason")
        return self


class DocumentMetadataPatch(BaseModel):
    """DD M6 browser body for inventory-metadata edits.

    ``extra="forbid"`` and deliberately no ``actor`` field: the actor is the
    authenticated principal, injected server-side as ``X-Actor-Id`` so a
    browser can never attribute an edit (or a reconciliation) to someone
    else. Fields mirror ingestion's allow-list; ingestion validates values.
    """

    model_config = ConfigDict(extra="forbid")

    entity_name: str | None = Field(default=None, max_length=256)
    perimeter: str | None = Field(default=None, max_length=128)
    reporting_period: str | None = Field(default=None, max_length=32)
    currency: str | None = Field(default=None, max_length=3)
    units: str | None = Field(default=None, max_length=32)
    language: str | None = Field(default=None, max_length=16)
    information_status: str | None = Field(default=None, max_length=32)
    version_label: str | None = Field(default=None, max_length=64)
    superseded_by_ulid: str | None = Field(default=None, max_length=26)
    corrected_kind: str | None = Field(default=None, max_length=32)
    status: str | None = Field(default=None, max_length=32)
    reason: str | None = Field(default=None, max_length=200)


# --------------------------------------------------------------------------- app


def _annex_body_from_trail(trail: dict[str, Any]) -> dict[str, Any]:
    """Assemble the AI-disclosure-annex body from the deal's own audit trail.

    ``trail`` is the ``GET /audit/events`` response (``{events: [...]}``) —
    NOT the export manifest, which carries a signature but no event rows.
    ``rule_versions`` are the distinct rule versions that actually fed the run.
    ``models_by_category`` prefers the run's real LLM model IDs when the trail
    carries them — the harness records them post-run (AGENTS_30) as either an
    ``extra.models_by_category`` dict or per-call ``{model, llm_category}`` rows.
    It falls back to the versioned components the trail always records when cost
    tracking was off and no model strings were captured.
    """
    events = trail.get("events", [])
    rule_versions = sorted({e["rules_version"] for e in events if e.get("rules_version")})
    models: dict[str, str] = {}
    for e in events:
        extra = e.get("extra") or {}
        # AGENTS_30: the harness records the run's real models here per category.
        by_cat = extra.get("models_by_category")
        if isinstance(by_cat, dict):
            models.update({str(k): str(v) for k, v in by_cat.items() if v})
        if extra.get("model") and extra.get("llm_category"):
            models[str(extra["llm_category"])] = str(extra["model"])
    if not models:
        for e in events:
            if e.get("extractor_version"):
                models.setdefault("extraction", str(e["extractor_version"]))
            if e.get("agent_version"):
                models.setdefault("analysis", str(e["agent_version"]))
    return {"models_by_category": models, "rule_versions": rule_versions}


def create_app(
    *,
    settings: PortalSettings | None = None,
    ingestion: IngestionClient | None = None,
    graph: GraphClient | None = None,
    agents: AgentsClient | None = None,
    models: ModelsClient | None = None,
    audit: AuditClient | None = None,
    output: OutputClient | None = None,
    dashboard: DashboardClient | None = None,
    settings_client: SettingsClient | None = None,
    admin_client: AdminClient | None = None,
    auth_client: AuthClient | None = None,
    billing_client: BillingClient | None = None,
    teams_client: TeamsClient | None = None,
    integrations_client: IntegrationsClient | None = None,
    branding_client: BrandingClient | None = None,
    notifications_client: NotificationsClient | None = None,
    rules_client: RulesClient | None = None,
) -> FastAPI:
    from fany_obs import API_VERSION, build_health_app

    base = build_health_app("portal", ready_fn=lambda: True)
    app = base
    app.state.settings = settings or PortalSettings()

    # Q6: deprecation header middleware for unversioned /bff/ routes
    @app.middleware("http")
    async def deprecation_header_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Add Deprecation header to unversioned BFF routes (Q6)."""
        response = await call_next(request)
        path = request.url.path
        # ponytail: only tag old /bff/ routes that lack /v1/ prefix
        if path.startswith("/bff/") and f"/{API_VERSION}/" not in path:
            response.headers["Deprecation"] = "true"
            response.headers["Sunset"] = "2027-06-30"
        return response

    # Q7: general rate limiter for all BFF endpoints (100 req/min)
    _portal_rl_enabled = os.environ.get("PORTAL_RATE_LIMIT_ENABLED", "1") == "1"
    _portal_rl_max = int(os.environ.get("PORTAL_RATE_LIMIT_MAX", "100"))
    _portal_rl_hits: dict[str, deque[float]] = {}

    @app.middleware("http")
    async def portal_rate_limit_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Per-IP rate limiting on BFF routes (Q7, 100 req/min default)."""
        if not _portal_rl_enabled:
            return await call_next(request)
        path = request.url.path
        # ponytail: only rate-limit BFF routes, not health/metrics/SPA
        if not path.startswith("/bff/") and not path.startswith(f"/{API_VERSION}/"):
            return await call_next(request)
        import time as _time

        ip = request.client.host if request.client else "unknown"
        now = _time.monotonic()
        q = _portal_rl_hits.setdefault(ip, deque())
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= _portal_rl_max:
            return JSONResponse(
                status_code=429,
                content={"detail": "rate limit exceeded"},
                headers={"Retry-After": "60"},
            )
        q.append(now)
        # P3-6: evict idle IPs so a scanner cycling source IPs can't grow the
        # map without bound. When the map gets large, drop every key whose most
        # recent hit has aged out of the 60s window.
        if len(_portal_rl_hits) > 10_000:
            for k in [k for k, v in _portal_rl_hits.items() if not v or now - v[-1] > 60]:
                del _portal_rl_hits[k]
        return await call_next(request)

    @app.on_event("startup")
    def _validate_secrets() -> None:
        app.state.settings.validate_production()

    app.state.ingestion = ingestion
    app.state.graph = graph
    app.state.agents = agents
    app.state.models = models
    app.state.audit = audit
    app.state.output = output
    app.state.dashboard = dashboard
    app.state.settings_client = settings_client
    app.state.admin_client = admin_client
    app.state.auth_client = auth_client
    app.state.billing_client = billing_client
    app.state.teams_client = teams_client
    app.state.integrations_client = integrations_client
    app.state.branding_client = branding_client
    app.state.notifications_client = notifications_client
    app.state.rules_client = rules_client

    def _settings() -> PortalSettings:
        return app.state.settings  # type: ignore[no-any-return]

    def _ingestion() -> IngestionClient:
        if app.state.ingestion is None:
            app.state.ingestion = IngestionClient(_settings().ingestion_base_url)
        return app.state.ingestion  # type: ignore[no-any-return]

    def _graph() -> GraphClient:
        if app.state.graph is None:
            app.state.graph = GraphClient(_settings().graph_base_url)
        return app.state.graph  # type: ignore[no-any-return]

    def _agents() -> AgentsClient:
        if app.state.agents is None:
            app.state.agents = AgentsClient(_settings().agents_base_url)
        return app.state.agents  # type: ignore[no-any-return]

    def _models() -> ModelsClient:
        if app.state.models is None:
            app.state.models = ModelsClient(_settings().models_base_url)
        return app.state.models  # type: ignore[no-any-return]

    def _audit() -> AuditClient:
        if app.state.audit is None:
            app.state.audit = AuditClient(_settings().audit_base_url)
        return app.state.audit  # type: ignore[no-any-return]

    def _output() -> OutputClient:
        if app.state.output is None:
            app.state.output = OutputClient(_settings().output_base_url)
        return app.state.output  # type: ignore[no-any-return]

    def _dashboard() -> DashboardClient:
        if app.state.dashboard is None:
            app.state.dashboard = DashboardClient(_settings().dashboard_base_url)
        return app.state.dashboard  # type: ignore[no-any-return]

    def _settings_client() -> SettingsClient:
        if app.state.settings_client is None:
            app.state.settings_client = SettingsClient(_settings().settings_base_url)
        return app.state.settings_client  # type: ignore[no-any-return]

    def _admin() -> AdminClient:
        if app.state.admin_client is None:
            app.state.admin_client = AdminClient(_settings().admin_base_url)
        return app.state.admin_client  # type: ignore[no-any-return]

    def _auth() -> AuthClient:
        if app.state.auth_client is None:
            app.state.auth_client = AuthClient(_settings().auth_base_url)
        return app.state.auth_client  # type: ignore[no-any-return]

    _T = TypeVar("_T")

    def _auth_call(fn: Callable[[], _T]) -> _T:
        """Auth upstream unreachable -> clean 503, never a bare 500."""
        try:
            return fn()
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise HTTPException(status_code=503, detail="auth service unavailable") from exc

    def _billing() -> BillingClient:
        if app.state.billing_client is None:
            app.state.billing_client = BillingClient(_settings().billing_base_url)
        return app.state.billing_client  # type: ignore[no-any-return]

    def _teams() -> TeamsClient:
        if app.state.teams_client is None:
            app.state.teams_client = TeamsClient(_settings().teams_base_url)
        return app.state.teams_client  # type: ignore[no-any-return]

    def _integrations() -> IntegrationsClient:
        if app.state.integrations_client is None:
            app.state.integrations_client = IntegrationsClient(_settings().integrations_base_url)
        return app.state.integrations_client  # type: ignore[no-any-return]

    def _branding() -> BrandingClient:
        if app.state.branding_client is None:
            app.state.branding_client = BrandingClient(_settings().branding_base_url)
        return app.state.branding_client  # type: ignore[no-any-return]

    def _notifications() -> NotificationsClient:
        if app.state.notifications_client is None:
            app.state.notifications_client = NotificationsClient(_settings().notifications_base_url)
        return app.state.notifications_client  # type: ignore[no-any-return]

    def _rules() -> RulesClient:
        if app.state.rules_client is None:
            app.state.rules_client = RulesClient(_settings().rules_base_url)
        return app.state.rules_client  # type: ignore[no-any-return]

    def _admin_role(principal: Principal) -> str:
        """Resolve the principal's role from the admin store (AGENTS_14 §3).

        The BFF resolves the bearer token to a principal, then looks up the
        user's role from the admin service and forwards it as ``X-User-Role``
        so the admin service enforces RBAC server-side (mirrors the
        AGENTS_12/13 scoping pattern). A lookup failure defaults to
        ``"analyst"`` so a non-admin caller is rejected with 403 (never 500).
        """
        # P1-2/P3-3: a principal minted from a verified AGENTS_15 login carries
        # the authoritative role on the token — trust it. Dev-token principals
        # are always "analyst" (never self-assert admin), so fall back to the
        # admin store lookup for those (keeps seeded-admin dev flows working).
        if principal.role == "admin":
            return "admin"
        try:
            return _admin().get_user_role(principal.user_id)
        except Exception as exc:
            log.warning("admin role lookup failed for %s: %s", principal.user_id, exc)
            return "analyst"

    def _org_id_for(principal: Principal) -> str | None:
        # P2-2: bill/scope against the organisation, not the user. Real logins
        # carry ``org_id`` from the verified AGENTS_15 JWT; dev tokens have no
        # org, so fall back to the user id (dev seeds an org keyed on it).
        return principal.org_id or principal.user_id

    def _benchmark_dims_for(principal: Principal) -> tuple[str | None, str | None]:
        """AGENTS_25: the deal's anonymised sector/size_band from analysis
        defaults — the same source the run reads. A settings fan-out failure
        degrades to the output service's env-var default, not an error."""
        try:
            defaults = _settings_client().analysis_defaults(user_id=principal.user_id)
        except Exception as exc:  # pragma: no cover - network degradation
            log.warning("settings fan-out failed for benchmark dims: %s", exc)
            return None, None
        sector = defaults.get("sector")
        size_band = defaults.get("size_band")
        return (
            sector if isinstance(sector, str) and sector else None,
            size_band if isinstance(size_band, str) and size_band else None,
        )

    def _principal(
        authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    ) -> Principal:
        """Resolve the bearer token to a Principal; 401 on any auth failure.

        Implemented as a dependency so per-route ``Annotated[Principal,
        Depends(_principal)]`` is explicit about which routes require auth,
        and so FastAPI maps failures to a 401 JSON response.
        """
        if not authorization:
            raise HTTPException(status_code=401, detail="missing Authorization header")
        parts = authorization.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(status_code=401, detail="invalid Authorization scheme")
        token = parts[1].strip()
        if not token:
            raise HTTPException(status_code=401, detail="empty bearer token")
        try:
            return verify_token(token, key=_settings().auth_key)
        except TokenError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

    def _deal_scoped(principal: Principal, deal_id: str) -> Principal:
        if not principal.can_access_deal(deal_id):
            raise HTTPException(status_code=403, detail="principal may not access this deal")
        return principal

    def _pdf_attachment(content: bytes, filename: str) -> Response:
        """One home for the PDF download response (headers change once, not 6×)."""
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    def _org_deal_ids(principal: Principal) -> list[str]:
        """The org's deal scope as a concrete list.

        An explicit allow-list wins (empty = no deals); ``None`` means all the
        org's deals and is resolved from ingestion's document index.
        """
        if principal.deal_ids is not None:
            return sorted(principal.deal_ids)
        return _ingestion().deal_ids_for_client(principal.client_id)

    # ------------------------------------------------------------- auth

    def _principal_from_login(pair: dict[str, Any]) -> Principal:
        """Derive the BFF principal from an authoritative auth-service login.

        Identity (user id, org, role) comes from the login response — never
        from a browser-supplied body — so it cannot be self-asserted (P1-2/
        P2-1/P2-2). Deal scoping is not carried on the JWT, so a real login
        is explicitly unrestricted within its org (``deal_ids=None``); per-deal
        ACLs are the documented follow-up (see docs/portal_auth.md).
        """
        user = pair.get("user") or {}
        org_id = str(user.get("organization_id") or "")
        return Principal(
            user_id=str(user.get("id", "")),
            client_id=org_id or str(user.get("id", "")),
            deal_ids=None,
            org_id=org_id,
            role=str(user.get("role", "analyst")),
        )

    @app.post("/bff/auth/token", response_model=TokenResponse)
    async def issue_bearer(body: TokenRequest) -> dict[str, Any]:
        # P1-1: the self-asserted token mint is a DEV convenience only. In
        # every other environment it is disabled — real callers must go through
        # ``POST /bff/auth/login`` (verified credentials → derived principal),
        # so a browser can never mint a principal it chose itself.
        if os.environ.get("FANY_ENV", "production") != "dev":
            raise HTTPException(status_code=404, detail="use POST /bff/auth/login")
        principal = Principal(
            user_id=body.user_id,
            client_id=body.client_id,
            deal_ids=None if body.deal_ids is None else frozenset(body.deal_ids),
        )
        token = issue_token(principal, key=_settings().auth_key)
        return {"access_token": token, "token_type": "Bearer", "expires_in": 3600}

    @app.post("/bff/auth/login", response_model=TokenResponse)
    async def login(body: LoginRequest) -> dict[str, Any]:
        # P1-1/P1-2: verify email+password at the auth service, then mint the
        # BFF principal from its authoritative response.
        pair = _auth_call(lambda: _auth().login(email=body.email, password=body.password))
        if pair.get("mfa_required"):
            raise HTTPException(status_code=401, detail="mfa_required")
        principal = _principal_from_login(pair)
        if not principal.user_id:
            raise HTTPException(status_code=401, detail="authentication failed")
        token = issue_token(principal, key=_settings().auth_key)
        return {"access_token": token, "token_type": "Bearer", "expires_in": 3600}

    @app.get("/bff/auth/whoami")
    async def whoami(principal: Annotated[Principal, Depends(_principal)]) -> dict[str, Any]:
        return {
            "user_id": principal.user_id,
            "client_id": principal.client_id,
            "deal_ids": principal.deal_list(),
            # P3-3: surface org + role so the SPA can gate the Admin tab.
            "org_id": principal.org_id,
            "role": principal.role,
        }

    # ------------------------------------------------------------- google oauth
    # P1-2: portal-origin passthrough so the documented §10.1 Google flow
    # resolves. The redirect URI (GOOGLE_REDIRECT_URI) points at these routes;
    # the browser never touches the internal auth origin.

    @app.get("/auth/google")
    async def google_login(state: Annotated[str | None, Query()] = None) -> Response:
        from fastapi.responses import RedirectResponse

        location = _auth_call(lambda: _auth().google_authorize_location(state=state))
        return RedirectResponse(url=location, status_code=302)

    @app.get("/auth/google/callback")
    async def google_callback(
        code: Annotated[str | None, Query()] = None,
        state: Annotated[str | None, Query()] = None,
        error: Annotated[str | None, Query()] = None,
    ) -> Response:
        if error:
            raise HTTPException(status_code=400, detail=f"google oauth error: {error}")
        if not code:
            raise HTTPException(status_code=400, detail="missing authorization code")
        pair = _auth_call(lambda: _auth().google_callback(code=code, state=state))
        principal = _principal_from_login(pair)
        if not principal.user_id:
            raise HTTPException(status_code=401, detail="authentication failed")
        token = issue_token(principal, key=_settings().auth_key)
        # Hand the BFF token to the SPA (sessionStorage) and bounce to the app.
        # A tiny inline script keeps the token out of the URL / browser history.
        # json.dumps escapes the value correctly for a JS string literal.
        import json as _json

        token_js = _json.dumps(token)
        html = (
            "<!doctype html><meta charset=utf-8><title>Signing in…</title>"
            "<script>try{sessionStorage.setItem('fany.bff.token',"
            f"{token_js});}}catch(e){{}}location.replace('/');</script>"
            "Signing you in…"
        )
        return Response(content=html, media_type="text/html")

    # ------------------------------------------------------------- upload

    @app.post("/bff/documents", status_code=201)
    async def upload_document(
        request: Request,
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str | None, Header(alias="X-Deal-Id")] = None,
    ) -> dict[str, Any]:
        form = await request.form()
        upload = form.get("file")
        # Starlette's UploadFile is the multipart form value; treat any object
        # with a readable file attribute as an upload (resilient across
        # Starlette versions that tweak the UploadFile type hierarchy).
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(400, "file is required")
        filename = getattr(upload, "filename", None) or "upload"
        content_type = getattr(upload, "content_type", None) or "application/octet-stream"
        # SEC-6: 50 MB upload cap to prevent memory exhaustion.
        _MAX_UPLOAD = 50 * 1024 * 1024
        data = await upload.read(_MAX_UPLOAD + 1)
        if len(data) > _MAX_UPLOAD:
            raise HTTPException(413, "file exceeds 50 MB limit")
        if deal_id:
            _deal_scoped(principal, deal_id)
        return _ingestion().upload(
            filename=filename,
            content=data,
            mime=content_type,
            client_id=principal.client_id,
            deal_id=deal_id,
        )

    @app.get("/bff/documents")
    async def list_documents(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _ingestion().list_documents(deal_id)

    @app.get("/bff/documents/{document_ulid}")
    async def get_document(
        principal: Annotated[Principal, Depends(_principal)],
        document_ulid: str,
        deal_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        doc = _ingestion().get_document(document_ulid)
        if deal_id and doc.get("deal_id") and doc["deal_id"] != deal_id:
            raise HTTPException(404, "document not found for this deal")
        if deal_id:
            _deal_scoped(principal, deal_id)
        elif doc.get("deal_id"):
            _deal_scoped(principal, doc["deal_id"])
        return doc

    @app.get("/bff/documents/{document_ulid}/extraction")
    async def get_document_extraction(
        principal: Annotated[Principal, Depends(_principal)],
        document_ulid: str,
        deal_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        """Extraction payload (text blocks/tables) for document detail view."""
        doc = _ingestion().get_document(document_ulid)
        real_deal = doc.get("deal_id")
        if deal_id and real_deal and real_deal != deal_id:
            raise HTTPException(404, "document not found for this deal")
        if real_deal:
            _deal_scoped(principal, str(real_deal))
        try:
            return _ingestion().get_extraction(document_ulid)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(404, "extraction not found") from exc

    # ------------------------------------------------------------- checklist

    @app.post("/bff/documents/{deal_id}/checklist", status_code=201)
    async def set_checklist(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _ingestion().set_checklist(deal_id, list(body.get("types", [])))

    @app.patch("/bff/documents/{deal_id}/checklist/{kind}")
    async def patch_checklist(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        kind: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _ingestion().patch_checklist(deal_id, kind, str(body.get("status", "")))

    @app.get("/bff/documents/{deal_id}/coverage")
    async def coverage(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _ingestion().coverage(deal_id)

    @app.get("/bff/documents/{deal_id}/readiness")
    async def readiness(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        template: Annotated[str, Query()] = "financial_dd",
        periods: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        """DD M6: data-room readiness (groups, unknowns, missing periods)."""
        _deal_scoped(principal, deal_id)
        period_list = (
            [p.strip() for p in periods.split(",") if p.strip()] if periods else None
        )
        return _ingestion().readiness(deal_id, template=template, periods=period_list)

    @app.patch("/bff/documents/{document_ulid}/metadata")
    async def patch_document_metadata(
        principal: Annotated[Principal, Depends(_principal)],
        document_ulid: str,
        body: DocumentMetadataPatch,
    ) -> dict[str, Any]:
        """DD M6: inventory-metadata edit, scoped via the document's deal.

        The document is fetched first so deal scoping uses its real
        ``deal_id`` (never a browser-supplied one); the actor forwarded to
        ingestion is the authenticated principal.
        """
        doc = _ingestion().get_document(document_ulid)
        deal_id = doc.get("deal_id")
        if not deal_id:
            raise HTTPException(403, "document is not scoped to a deal")
        _deal_scoped(principal, str(deal_id))
        fields = body.model_dump(exclude_unset=True)
        if not fields:
            raise HTTPException(400, "no metadata fields provided")
        return _ingestion().patch_document_metadata(
            document_ulid, fields, actor=principal.user_id
        )

    @app.get("/bff/documents/{deal_id}/request-list")
    async def request_list(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        language: Annotated[str, Query()] = "en",
    ) -> dict[str, Any]:
        """AGENTS_31: ranked document request list for the checklist download."""
        _deal_scoped(principal, deal_id)
        return _ingestion().request_list(deal_id, language=language)

    @app.get("/bff/documents/{deal_id}/request-list.pdf")
    async def request_list_pdf(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        language: Annotated[str, Query()] = "en",
    ) -> Response:
        """AGENTS_31: the same request list as a letterhead PDF for the seller's
        advisor. The items come from ingestion (the derived list); the output
        service renders them under the org's brand."""
        _deal_scoped(principal, deal_id)
        items = _ingestion().request_list(deal_id, language=language).get("items", [])
        content = _output().request_list_pdf(
            deal_id, items, language=language, organization_id=_org_id_for(principal)
        )
        return _pdf_attachment(content, f"fany_{deal_id}_request_list.pdf")

    # ------------------------------------------------------------- graph

    @app.get("/bff/graph")
    async def graph_query(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str | None, Query()] = None,
        node_type: Annotated[str | None, Query()] = None,
        depth: Annotated[int, Query(ge=0, le=5)] = 1,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        if deal_id:
            _deal_scoped(principal, deal_id)
        return _graph().query(
            deal_id=deal_id,
            node_type=node_type,
            depth=depth,
            limit=limit,
            offset=offset,
        )

    # ------------------------------------------------------------- runs

    @app.post("/bff/agents/run", status_code=201)
    async def start_run(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        # AGENTS_13 §3.1: apply the user's analysis defaults to every new
        # analysis, then let the per-analysis body override individual fields.
        # The settings service is the source of truth; the agents harness
        # receives the merged envelope and ignores fields it does not consume
        # yet (a clean seam for AGENTS_06 to read depth/currency/...).
        defaults: dict[str, Any] = {}
        try:
            defaults = _settings_client().analysis_defaults(user_id=principal.user_id)
        except Exception as exc:
            log.warning("settings fan-out failed for analysis_defaults: %s", exc)
        merged = {**defaults, **(body or {})}
        # DD M2: an explicit per-run diligence object is the run's snapshot;
        # settings defaults must never overwrite or partially merge into it.
        if body and "diligence" in body:
            merged["diligence"] = body["diligence"]
        return _agents().start_run(deal_id, body=merged or None)

    @app.get("/bff/agents/runs/{run_id}")
    async def get_run(
        principal: Annotated[Principal, Depends(_principal)],
        run_id: str,
        deal_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        run = _agents().get_run(run_id)
        if deal_id:
            _deal_scoped(principal, deal_id)
        elif run.get("deal_id"):
            _deal_scoped(principal, run["deal_id"])
        return run

    @app.get("/bff/deals/{deal_id}/runs/{run_id}/progress")
    async def run_progress(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        run_id: str,
    ) -> dict[str, Any]:
        """AGENTS_23 stage tracker: which pipeline stages have advanced +
        preliminary flags. Deal-scoped like every other deal surface."""
        _deal_scoped(principal, deal_id)
        return _agents().run_progress(deal_id, run_id)

    @app.get("/bff/deals/{deal_id}/runs/{run_id}/diligence")
    async def get_diligence(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        run_id: str,
    ) -> dict[str, Any]:
        """DD M5: deal-scoped diligence result + finding register."""
        _deal_scoped(principal, deal_id)
        return _agents().get_diligence(deal_id, run_id)

    @app.patch("/bff/deals/{deal_id}/runs/{run_id}/diligence/findings/{finding_id}")
    async def review_finding(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        run_id: str,
        finding_id: str,
        body: FindingReviewRequest,
    ) -> dict[str, Any]:
        """DD M5: record one finding review decision + audit event.

        Agents owns the persisted mutation; this BFF authorizes the deal,
        stamps the reviewer from the principal and appends the audit event
        (actor, run, finding, previous/new status, timestamp; no document
        excerpts). Duplicate submissions are idempotent upstream
        (``changed=false``) and append no second audit event. If the audit
        append itself fails the error surfaces; the mutation stands and a
        retry will not re-append (documented M5 gap, flag-lifecycle
        precedent) — the reviewed state remains in the run payload.
        """
        _deal_scoped(principal, deal_id)
        payload: dict[str, Any] = {
            "status": body.status.value,
            "reviewer": principal.user_id,
        }
        if "reviewer_note" in body.model_fields_set:
            payload["reviewer_note"] = body.reviewer_note
        result = _agents().patch_finding_review(deal_id, run_id, finding_id, body=payload)
        if result.get("changed"):
            finding = result.get("finding") or {}
            source_refs = [
                str(ref.get("document_id"))
                for ref in finding.get("source_refs", [])
                if isinstance(ref, dict) and ref.get("document_id")
            ]
            source_refs += [str(u) for u in finding.get("related_adjustment_ulids", [])]
            source_refs += [str(u) for u in finding.get("related_flag_ulids", [])]
            event = AuditEvent(
                ts=str(finding.get("reviewed_at") or ""),
                event=AuditEventType.DILIGENCE_FINDING_REVIEWED,
                actor=principal.user_id,
                deal_id=deal_id,
                input_ref=finding_id,
                output_ref=finding_id,
                source_refs=source_refs,
                extra={
                    "run_id": run_id,
                    "finding_id": finding_id,
                    "previous_status": result.get("previous_status"),
                    "new_status": finding.get("status"),
                    "reviewer_note": finding.get("reviewer_note"),
                },
            )
            _audit().append_event(event.model_dump(mode="json"))
        return result

    @app.get("/bff/agents/runs")
    async def list_runs(principal: Annotated[Principal, Depends(_principal)]) -> dict[str, Any]:
        # P2-1: never hand a principal another tenant's runs. Filter the
        # upstream list by the principal's deal allow-list (a deal-scoped
        # principal only sees its own runs; an unscoped principal sees the
        # org's). Deal-level ACLs from an org's deal registry are the
        # documented follow-up in docs/portal_auth.md.
        result = _agents().list_runs()
        runs = result.get("runs", [])
        scoped = [
            r for r in runs if not r.get("deal_id") or principal.can_access_deal(str(r["deal_id"]))
        ]
        return {**result, "runs": scoped, "count": len(scoped)}

    # ------------------------------------------------------------- models / simulator

    def _require_models_allowed(deal_id: str) -> None:
        """AGENTS_24: screening is a red-flag scan, not a valuation — DCF/LBO are
        a full-deal capability. Enforce ``ScreeningPolicy.run_financial_models``
        at the point the user triggers a model, reading the deal's mode from its
        version log (the system-of-record). A mode fan-out failure fails open
        (models run) rather than blocking a legitimate full deal."""
        try:
            mode = _agents().deal_mode(deal_id)
        except Exception as exc:  # pragma: no cover - network degradation
            log.warning("deal-mode fan-out failed, allowing model run: %s", exc)
            return
        if not ScreeningPolicy(DealMode(mode)).run_financial_models:
            raise HTTPException(
                status_code=409,
                detail="Screening deals do not run DCF/LBO — upgrade to full first.",
            )

    @app.post("/bff/models/dcf", status_code=201)
    async def run_dcf(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        _require_models_allowed(deal_id)
        return _models().run_dcf(deal_id)

    @app.post("/bff/models/lbo", status_code=201)
    async def run_lbo(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        _require_models_allowed(deal_id)
        return _models().run_lbo(deal_id)

    @app.get("/bff/models/{run_id}/excel")
    async def excel(
        principal: Annotated[Principal, Depends(_principal)],
        run_id: str,
    ) -> Response:
        content = _models().excel(run_id)
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="fany_model_{run_id}.xlsx"'},
        )

    @app.get("/bff/output/{deal_id}/simulator")
    async def simulator_spec(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        model: Annotated[str, Query()] = "dcf",
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _output().simulator_spec(deal_id, model=model)

    @app.post("/bff/output/pack", status_code=201)
    async def build_pack(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        # Forward the org id so the output service resolves the white-label
        # brand for the rendered PDFs (AGENTS_19 §2.9), plus THIS deal's
        # anonymised benchmark dims (AGENTS_25) from the same analysis-defaults
        # source the run reads — so the pack's benchmark chip reflects the deal's
        # sector, not the output service's env-var fallback.
        sector, size_band = _benchmark_dims_for(principal)
        return _output().build_pack(
            deal_id,
            organization_id=_org_id_for(principal),
            sector=sector,
            size_band=size_band,
        )

    @app.get("/bff/output/{deal_id}/ebitda-bridge")
    async def ebitda_bridge(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
    ) -> dict[str, Any]:
        """AGENTS_20 headline interaction: the EBITDA bridge, each adjustment
        step carrying its ``adjustment_id`` so the portal clicks it through to
        the evidence panel. Deal-scoped like every other deal surface."""
        _deal_scoped(principal, deal_id)
        return _output().ebitda_bridge(deal_id)

    @app.post("/bff/deals/{deal_id}/meeting-pack")
    async def meeting_pack(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        language: Annotated[str, Query()] = "en",
    ) -> Response:
        """AGENTS_22: the materiality-ranked management-meeting pack PDF."""
        _deal_scoped(principal, deal_id)
        content = _output().meeting_pack(
            deal_id, language=language, organization_id=_org_id_for(principal)
        )
        return _pdf_attachment(content, f"fany_{deal_id}_meeting_pack.pdf")

    @app.post("/bff/deals/{deal_id}/shares", status_code=201)
    async def create_share(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        """AGENTS_26: mint an expiring, watermarked share link for a deal PDF."""
        _deal_scoped(principal, deal_id)
        return _output().create_share(deal_id, body)

    @app.get("/bff/deals/{deal_id}/shares")
    async def list_shares(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
    ) -> dict[str, Any]:
        """AGENTS_26: the deal's share links + access log ("opened 14 times")."""
        _deal_scoped(principal, deal_id)
        return {"deal_id": deal_id, "shares": _output().list_shares(deal_id)}

    @app.delete("/bff/deals/{deal_id}/shares/{share_id}", status_code=204)
    async def revoke_share(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        share_id: str,
    ) -> Response:
        _deal_scoped(principal, deal_id)
        _output().revoke_share(deal_id, share_id)
        return Response(status_code=204)

    @app.get("/bff/output/{deal_id}/{kind}.pdf")
    async def download_pdf(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        kind: str,
    ) -> Response:
        _deal_scoped(principal, deal_id)
        content = _output().fetch_pdf(deal_id, kind)
        return _pdf_attachment(content, f"fany_{deal_id}_{kind}.pdf")

    # ------------------------------------------------------------- compliance (AGENTS_30)

    @app.post("/bff/deals/{deal_id}/disclosure-annex")
    async def disclosure_annex(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        language: Annotated[str, Query()] = "en",
    ) -> Response:
        """AGENTS_30: assemble the EU AI Act Art. 13 disclosure body from the
        deal's own audit trail, then render the annex PDF."""
        _deal_scoped(principal, deal_id)
        # The event ROWS, not the export manifest (which carries a signature
        # and download URL but no events — the annex would always be empty).
        body = _annex_body_from_trail(_audit().events(deal_id=deal_id, limit=1000))
        content = _output().disclosure_annex(
            deal_id, body, language=language, organization_id=_org_id_for(principal)
        )
        return _pdf_attachment(content, f"fany_{deal_id}_disclosure_annex.pdf")

    @app.get("/bff/compliance/vendor-security-pack.pdf")
    async def vendor_security_pack(
        principal: Annotated[Principal, Depends(_principal)],
        language: Annotated[str, Query()] = "en",
    ) -> Response:
        """AGENTS_30: the static CISO/DORA answers as a PDF (org-wide)."""
        content = _output().vendor_security_pack(
            language=language, organization_id=_org_id_for(principal)
        )
        return _pdf_attachment(content, "fany_vendor_security_pack.pdf")

    @app.post("/bff/deals/{deal_id}/offboard")
    async def offboard_deal(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
    ) -> dict[str, Any]:
        """AGENTS_30: purge the deal's raw documents (audit + benchmark retained).

        Destructive and irreversible, so it takes the admin role on top of deal
        scope — an analyst on the deal must not be able to purge the data room.
        """
        _deal_scoped(principal, deal_id)
        if _admin_role(principal) != "admin":
            raise HTTPException(status_code=403, detail="offboarding requires the admin role")
        return _ingestion().offboard(deal_id)

    # ------------------------------------------------------------- red flags / feedback

    @app.get("/bff/flags")
    async def flags(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        """Rank red flags for a deal via the audit trail.

        The portal surfaces flags from the most recent run's audit events
        (``rule.fired`` / ``agent.completed`` carrying flag payloads). The
        authoritative flag list lives in the run's ``AdjustedFinancials``;
        the BFF falls back to audit events so the portal stays useful even
        when the run detail has aged out of the in-process store.
        """
        _deal_scoped(principal, deal_id)
        events = _audit().events(deal_id=deal_id, event_type="rule.fired", limit=200)
        return {"deal_id": deal_id, "flags": events.get("events", [])}

    # ------------------------------------------------------- deal Q&A (AGENTS_21)

    @app.post("/bff/deals/{deal_id}/qa")
    async def deal_qa(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        """Ask the data room. Deal-scoped: cannot surface another deal's chunks."""
        _deal_scoped(principal, deal_id)
        question = str(body.get("question", "")).strip()
        if not question:
            raise HTTPException(422, "question is required")
        return _graph().deal_qa(deal_id, question)

    @app.get("/bff/deals/{deal_id}/qa/history")
    async def deal_qa_history(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return {"deal_id": deal_id, "history": _graph().deal_qa_history(deal_id)}

    # ------------------------------------------------------- evidence (AGENTS_20)

    @app.get("/bff/evidence/{adjustment_id}")
    async def evidence(
        principal: Annotated[Principal, Depends(_principal)],
        adjustment_id: str,
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        """AGENTS_20 "Show Me Why": rule + version + confidence + source refs."""
        _deal_scoped(principal, deal_id)
        return _audit().evidence(adjustment_id)

    @app.get("/bff/evidence/document/{document_id}/page/{page}")
    async def evidence_page(
        principal: Annotated[Principal, Depends(_principal)],
        document_id: str,
        page: int,
        deal_id: Annotated[str, Query()],
        adjustment_id: Annotated[str | None, Query()] = None,
    ) -> Response:
        """AGENTS_20: the source page rendered as a PNG with the cited region highlighted."""
        _deal_scoped(principal, deal_id)
        png = _audit().evidence_page(document_id, page, adjustment_id=adjustment_id)
        return Response(content=png, media_type="image/png")

    # ------------------------------------------------ flag lifecycle (AGENTS_22)

    @app.get("/bff/deals/{deal_id}/flag-board")
    async def flag_board(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        status: Annotated[str | None, Query()] = None,
        assignee: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return {"deal_id": deal_id, "flags": _audit().flags_lifecycle(
            deal_id, status=status, assignee=assignee)}

    @app.get("/bff/flags/open")
    async def open_flags_across_deals(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        """AGENTS_22 partner's Monday-morning view: open flags across MY deals.

        Aggregates the open flag count per deal from the audit lifecycle store,
        scoped to the principal's deals — the dashboard widget's data source.
        """
        deals: list[dict[str, Any]] = []
        total = 0
        for deal_id in _org_deal_ids(principal):
            try:
                flags = _audit().flags_lifecycle(deal_id, status="open")
            except Exception:
                flags = []  # one deal's audit hiccup must not blank the widget
            if flags:
                deals.append({"deal_id": deal_id, "open_count": len(flags), "flags": flags})
                total += len(flags)
        deals.sort(key=lambda d: d["open_count"], reverse=True)
        return {"total_open": total, "deals": deals}

    @app.put("/bff/deals/{deal_id}/flags/{flag_id}/status")
    async def set_flag_status(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        flag_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        # The analyst is the authenticated principal — never trust a client value.
        payload = {**body, "analyst_id": principal.user_id}
        return _audit().set_flag_status(deal_id, flag_id, payload)

    @app.post("/bff/feedback", status_code=201)
    async def submit_feedback(
        principal: Annotated[Principal, Depends(_principal)],
        body: FeedbackRequest,
    ) -> dict[str, Any]:
        if body.deal_id:
            _deal_scoped(principal, body.deal_id)
        payload = body.model_dump(exclude_none=True)
        return _audit().submit_feedback(payload)

    # ------------------------------------------------------------- audit

    @app.get("/bff/audit/events")
    async def audit_events(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str | None, Query()] = None,
        since: Annotated[str | None, Query()] = None,
        event_type: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        if deal_id:
            _deal_scoped(principal, deal_id)
        return _audit().events(
            deal_id=deal_id,
            since=since,
            event_type=event_type,
            limit=limit,
            offset=offset,
        )

    @app.get("/bff/audit/trace/{entity_ulid}")
    async def audit_trace(
        principal: Annotated[Principal, Depends(_principal)],
        entity_ulid: str,
        deal_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        trace = _audit().trace(entity_ulid)
        if deal_id:
            _deal_scoped(principal, deal_id)
        elif trace.get("deal_id"):
            _deal_scoped(principal, trace["deal_id"])
        return trace

    @app.post("/bff/audit/export", status_code=201)
    async def audit_export(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _audit().export(deal_id)

    # ------------------------------------------------------------- dashboard (AGENTS_12)

    @app.get("/bff/dashboard/summary")
    async def dashboard_summary(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _dashboard().summary(
            principal_id=principal.user_id,
            client_id=principal.client_id,
            deal_ids=principal.deal_list(),
        )

    @app.get("/bff/dashboard/pipeline")
    async def dashboard_pipeline(
        principal: Annotated[Principal, Depends(_principal)],
        team_id: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        return _dashboard().pipeline(
            principal_id=principal.user_id,
            client_id=principal.client_id,
            deal_ids=principal.deal_list(),
            team_id=team_id,
        )

    @app.get("/bff/dashboard/recent-analyses")
    async def dashboard_recent(
        principal: Annotated[Principal, Depends(_principal)],
        limit: Annotated[int, Query(ge=1, le=100)] = 10,
    ) -> dict[str, Any]:
        return _dashboard().recent_analyses(
            principal_id=principal.user_id,
            client_id=principal.client_id,
            deal_ids=principal.deal_list(),
            limit=limit,
        )

    @app.get("/bff/dashboard/usage")
    async def dashboard_usage(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _dashboard().usage(
            principal_id=principal.user_id,
            client_id=principal.client_id,
            deal_ids=principal.deal_list(),
        )

    @app.get("/bff/rules/changelog")
    async def rules_changelog(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        """AGENTS_29.3: client-facing rules changelog. The BFF passes the org's
        own deals so the fund sees its own contribution count ("4 from you")."""
        return _rules().changelog(deal_ids=_org_deal_ids(principal))

    # ------------------------------------------------------------- portfolio (AGENTS_27)

    @app.get("/bff/portfolio")
    async def portfolio_companies(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        # fund_id = the principal's org; the browser never supplies it.
        return _dashboard().portfolio_companies(fund_id=principal.client_id)

    @app.get("/bff/portfolio/billing")
    async def portfolio_billing(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _dashboard().portfolio_billing(fund_id=principal.client_id)

    @app.post("/bff/portfolio/companies", status_code=201)
    async def register_portfolio_company(
        principal: Annotated[Principal, Depends(_principal)],
        body: PortfolioCompanyCreate,
    ) -> dict[str, Any]:
        return _dashboard().register_portfolio_company(
            fund_id=principal.client_id, name=body.name, status=body.status
        )

    @app.post("/bff/portfolio/companies/{company_id}/snapshot", status_code=201)
    async def portfolio_snapshot(
        principal: Annotated[Principal, Depends(_principal)],
        company_id: str,
        body: PortfolioSnapshotCreate,
    ) -> dict[str, Any]:
        """AGENTS_27: upload a quarterly monitoring snapshot for a company.

        The dashboard store enforces the fund boundary (404 outside the fund);
        the BFF only supplies the principal's fund id.
        """
        deal_id = body.deal_id
        if body.run_id is not None:
            run = _agents().get_run(body.run_id)
            deal_id = str(run.get("deal_id") or "")
            _deal_scoped(principal, deal_id)  # a run outside my deals is a 403
            financials = run.get("adjusted_financials")
            if not isinstance(financials, dict) or run.get("status") not in {
                "completed",
                "partial",
            }:
                raise HTTPException(409, "run has not produced adjusted financials yet")
        else:
            # Manual form path: the BFF owns the canonical payload shape and
            # marks it unverified (MANUAL_STATUS) so it is labelled and unbilled.
            reported = {"deal_id": company_id, "ebitda": body.ebitda, "revenue": body.revenue}
            financials = {
                "deal_id": company_id,
                "run_id": f"manual-{body.period}",
                "status": "unverified",
                "reported": reported,
                "adjusted": dict(reported),
                "adjustments": [],
                "flags": [],
                "confidence": 0.0,
            }
        try:
            return _dashboard().record_snapshot(
                company_id,
                fund_id=principal.client_id,
                period=body.period,
                adjusted_financials=financials,
                deal_id=deal_id,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (404, 422):
                raise HTTPException(
                    status_code=exc.response.status_code, detail=exc.response.text
                ) from exc
            raise

    @app.get("/bff/portfolio/companies/{company_id}/delta-memo.pdf")
    async def portfolio_delta_memo(
        principal: Annotated[Principal, Depends(_principal)],
        company_id: str,
        language: Annotated[str, Query()] = "en",
    ) -> Response:
        """AGENTS_27: quarterly delta-memo PDF between a company's two most recent
        snapshots. Assembled here from the snapshots the dashboard holds (which
        enforces the fund boundary itself — 404 outside the principal's fund)."""
        try:
            snaps = _dashboard().list_snapshots(
                company_id, fund_id=principal.client_id
            ).get("snapshots", [])
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise HTTPException(404, "portfolio company not found") from exc
            raise
        if len(snaps) < 2:
            raise HTTPException(404, "need at least two snapshots for a delta memo")
        before, after = snaps[-2], snaps[-1]
        content = _output().delta_memo(
            company_id,
            before=before["adjusted_financials"],
            after=after["adjusted_financials"],
            from_version=len(snaps) - 1,
            to_version=len(snaps),
            language=language,
            organization_id=_org_id_for(principal),
        )
        return _pdf_attachment(content, f"fany_{company_id}_delta_memo.pdf")

    # ------------------------------------------------------------- settings (AGENTS_13)

    @app.get("/bff/settings")
    async def get_settings(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        # The settings service is never exposed to the browser; the BFF resolves
        # the principal from the bearer token and forwards the user id.
        return _settings_client().get(user_id=principal.user_id)

    @app.put("/bff/settings/notifications")
    async def update_notifications(
        principal: Annotated[Principal, Depends(_principal)],
        body: Notifications,
    ) -> dict[str, Any]:
        return _settings_client().update_notifications(
            user_id=principal.user_id, body=body.model_dump()
        )

    @app.put("/bff/settings/analysis")
    async def update_analysis(
        principal: Annotated[Principal, Depends(_principal)],
        body: AnalysisDefaults,
    ) -> dict[str, Any]:
        return _settings_client().update_analysis(user_id=principal.user_id, body=body.model_dump())

    @app.put("/bff/settings/exports")
    async def update_exports(
        principal: Annotated[Principal, Depends(_principal)],
        body: ExportFormats,
    ) -> dict[str, Any]:
        return _settings_client().update_exports(user_id=principal.user_id, body=body.model_dump())

    @app.put("/bff/settings/appearance")
    async def update_appearance(
        principal: Annotated[Principal, Depends(_principal)],
        body: Appearance,
    ) -> dict[str, Any]:
        return _settings_client().update_appearance(
            user_id=principal.user_id, body=body.model_dump()
        )

    # ------------------------------------------------------------- admin (AGENTS_14)
    # The BFF resolves the principal's role from the admin service and forwards
    # it as X-User-Role so the admin service enforces RBAC server-side (the
    # admin service is never exposed to the browser). Non-admin callers get 403
    # from the admin service; the BFF returns that 403 to the browser.

    @app.get("/bff/admin/metrics")
    async def admin_metrics(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        """AGENTS_24/25 admin dashboard: screened→full conversion + benchmark
        corpus growth. Gated at the BFF (agents/rules enforce no roles); each
        metric degrades to null on a fan-out failure so one service's hiccup
        never blanks the other."""
        if _admin_role(principal) != "admin":
            raise HTTPException(status_code=403, detail="admin role required")

        def _fetch(name: str, fn: Any) -> dict[str, Any] | None:
            try:
                return cast("dict[str, Any]", fn())
            except Exception as exc:
                log.warning("%s fetch failed: %s", name, exc)
                return None

        # AGENTS_29.1 renewal view: runs by mode + QoQ over the org's deals
        # (the agents service owns no deal→org map, so the BFF scopes; an
        # empty allow-list resolves to ALL the org's deals, never to zero).
        def _usage() -> dict[str, Any]:
            return _agents().usage_rollup(_org_deal_ids(principal))

        # Four independent upstream reads, concurrently and off the event loop
        # (the clients are sync httpx; serialized they'd sum four timeouts).
        conversion, corpus, economics, usage = await asyncio.gather(
            asyncio.to_thread(_fetch, "screening-conversion", _agents().screening_conversion),
            asyncio.to_thread(_fetch, "benchmark corpus", _rules().corpus_summary),
            asyncio.to_thread(_fetch, "unit-economics", _agents().unit_economics),
            asyncio.to_thread(_fetch, "usage-rollup", _usage),
        )
        if economics is not None:
            # Tenant boundary: the admin role is org-scoped, so per-org spend
            # and per-run costs for OTHER tenants must not leave the BFF.
            org = principal.client_id
            spend = economics.get("spend_by_org_eur_cents") or {}
            economics = {
                **economics,
                "spend_by_org_eur_cents": {k: v for k, v in spend.items() if k == org},
                "cost_by_run_eur_cents": {},  # run ids aren't org-attributable here
            }
        return {
            "conversion": conversion,
            "corpus": corpus,
            "economics": economics,
            "usage": usage,
        }

    @app.get("/bff/admin/quote")
    async def admin_quote(
        principal: Annotated[Principal, Depends(_principal)],
        revenue_band: Annotated[str, Query()],
        doc_count: Annotated[int, Query()] = 0,
        depth: Annotated[str, Query()] = "standard",
    ) -> dict[str, Any]:
        """AGENTS_28.4: the deterministic engagement quote (sales tool).

        Admin-gated like the metrics page — pricing scopes are internal.
        ``quote_cents`` is a pure fany_config function, so the BFF computes it
        directly instead of proxying an HTTP hop through the agents service."""
        if _admin_role(principal) != "admin":
            raise HTTPException(status_code=403, detail="admin role required")
        from fany_config import quote_cents

        try:
            price = quote_cents(revenue_band, doc_count, depth)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "revenue_band": revenue_band,
            "doc_count": doc_count,
            "depth": depth,
            "quote_cents": price,
        }

    @app.get("/bff/admin/users")
    async def admin_users(
        principal: Annotated[Principal, Depends(_principal)],
        page: int = 1,
        limit: int = 50,
        role: str | None = None,
        status: str | None = None,
        org_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page": page, "limit": limit}
        if role:
            params["role"] = role
        if status:
            params["status"] = status
        if org_id:
            params["org_id"] = org_id
        return _admin().list_users(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            page=page,
            limit=limit,
        )

    @app.post("/bff/admin/users/invite", status_code=201)
    async def admin_invite(
        principal: Annotated[Principal, Depends(_principal)],
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().invite_user(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            body=body,
        )

    @app.put("/bff/admin/users/{user_id}/role")
    async def admin_role(
        principal: Annotated[Principal, Depends(_principal)],
        user_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().update_user_role(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            user_id=user_id,
            new_role=body.get("role", "analyst"),
        )

    @app.put("/bff/admin/users/{user_id}/status")
    async def admin_status(
        principal: Annotated[Principal, Depends(_principal)],
        user_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().update_user_status(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            user_id=user_id,
            status=body.get("status", "inactive"),
        )

    @app.post("/bff/admin/users/bulk-deactivate")
    async def admin_bulk_deactivate(
        principal: Annotated[Principal, Depends(_principal)],
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().bulk_deactivate(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            user_ids=body.get("user_ids", []),
        )

    @app.get("/bff/admin/organizations")
    async def admin_orgs(
        principal: Annotated[Principal, Depends(_principal)],
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> dict[str, Any]:
        return _admin().list_organizations(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            page=page,
            limit=limit,
            tier=tier,
        )

    @app.post("/bff/admin/organizations", status_code=201)
    async def admin_create_org(
        principal: Annotated[Principal, Depends(_principal)],
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().create_organization(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            body=body,
        )

    @app.put("/bff/admin/organizations/{org_id}/credits")
    async def admin_credits(
        principal: Annotated[Principal, Depends(_principal)],
        org_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().adjust_credits(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=org_id,
            body=body,
        )

    @app.put("/bff/admin/organizations/{org_id}/tier")
    async def admin_org_tier(
        principal: Annotated[Principal, Depends(_principal)],
        org_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().update_org_tier(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=org_id,
            tier=body.get("tier", "starter"),
        )

    @app.get("/bff/admin/licenses/tiers")
    async def admin_tiers(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _admin().list_license_tiers(
            principal_id=principal.user_id,
            role=_admin_role(principal),
        )

    @app.get("/bff/admin/features")
    async def admin_features(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _admin().list_features(
            principal_id=principal.user_id,
            role=_admin_role(principal),
        )

    @app.put("/bff/admin/features/{feature_id}")
    async def admin_feature_update(
        principal: Annotated[Principal, Depends(_principal)],
        feature_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().update_feature(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            feature_id=feature_id,
            body=body,
        )

    @app.put("/bff/admin/features/{feature_id}/orgs/{org_id}")
    async def admin_feature_override(
        principal: Annotated[Principal, Depends(_principal)],
        feature_id: str,
        org_id: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().set_feature_override(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            feature_id=feature_id,
            org_id=org_id,
            enabled=bool(body.get("enabled")),
        )

    @app.get("/bff/admin/audit-logs")
    async def admin_audit_logs(
        principal: Annotated[Principal, Depends(_principal)],
        page: int = 1,
        limit: int = 100,
        user_id: str | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        from_ts: str | None = None,
        to_ts: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"page": page, "limit": limit}
        if user_id:
            params["user_id"] = user_id
        if action:
            params["action"] = action
        if resource_type:
            params["resource_type"] = resource_type
        if from_ts:
            params["from"] = from_ts
        if to_ts:
            params["to"] = to_ts
        return _admin().list_audit_logs(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            **params,
        )

    @app.get("/bff/admin/system/status")
    async def admin_system_status(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _admin().system_status(
            principal_id=principal.user_id,
            role=_admin_role(principal),
        )

    @app.put("/bff/admin/system/maintenance")
    async def admin_maintenance(
        principal: Annotated[Principal, Depends(_principal)],
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _admin().set_maintenance(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            body=body,
        )

    @app.get("/bff/admin/system/maintenance")
    async def admin_get_maintenance(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _admin().get_maintenance(
            principal_id=principal.user_id,
            role=_admin_role(principal),
        )

    @app.get("/bff/admin/system/llm-providers")
    async def admin_llm_providers(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _admin().llm_providers(
            principal_id=principal.user_id,
            role=_admin_role(principal),
        )

    # --------------------------------------------------- billing (AGENTS_16)

    @app.get("/bff/billing/subscription")
    async def billing_subscription(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _billing().get_subscription(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/billing/checkout")
    async def billing_checkout(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _billing().create_checkout(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    @app.post("/bff/billing/portal")
    async def billing_portal(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _billing().create_portal(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.get("/bff/billing/history")
    async def billing_history(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _billing().list_history(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.get("/bff/admin/billing/accounts")
    async def admin_billing_accounts(
        principal: Annotated[Principal, Depends(_principal)],
        page: int = 1,
        limit: int = 50,
        tier: str | None = None,
    ) -> dict[str, Any]:
        return _billing().list_accounts(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            page=page,
            limit=limit,
            tier=tier,
        )

    @app.put("/bff/admin/billing/tiers/{tier_name}")
    async def admin_billing_update_tier(
        principal: Annotated[Principal, Depends(_principal)],
        tier_name: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _billing().update_tier(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            tier_name=tier_name,
            body=body,
        )

    @app.post("/bff/admin/billing/refund")
    async def admin_billing_refund(
        principal: Annotated[Principal, Depends(_principal)],
        body: dict[str, Any],
    ) -> dict[str, Any]:
        return _billing().refund(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            body=body,
        )

    # --------------------------------------------------- teams (AGENTS_17)

    @app.get("/bff/teams")
    async def teams_list(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().list_teams(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/teams")
    async def teams_create(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().create_team(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    @app.get("/bff/teams/{team_id}")
    async def teams_detail(
        team_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().get_team(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
        )

    @app.put("/bff/teams/{team_id}")
    async def teams_update(
        team_id: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().update_team(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
            body=body,
        )

    @app.delete("/bff/teams/{team_id}")
    async def teams_delete(
        team_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().delete_team(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
        )

    @app.get("/bff/teams/{team_id}/members")
    async def teams_members(
        team_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().list_members(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
        )

    @app.post("/bff/teams/{team_id}/members")
    async def teams_add_member(
        team_id: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().add_member(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
            body=body,
        )

    @app.put("/bff/teams/{team_id}/members/{user_id}")
    async def teams_update_member(
        team_id: str,
        user_id: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().update_member_role(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
            user_id=user_id,
            body=body,
        )

    @app.delete("/bff/teams/{team_id}/members/{user_id}")
    async def teams_remove_member(
        team_id: str,
        user_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().remove_member(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
            user_id=user_id,
        )

    @app.get("/bff/teams/{team_id}/members/available")
    async def teams_available_members(
        team_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().list_available_members(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
        )

    @app.get("/bff/teams/{team_id}/deals")
    async def teams_deals(
        team_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().list_team_deals(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
        )

    @app.post("/bff/teams/{team_id}/deals")
    async def teams_assign_deals(
        team_id: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().assign_deals(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
            body=body,
        )

    @app.delete("/bff/teams/{team_id}/deals/{deal_id}")
    async def teams_unassign_deal(
        team_id: str,
        deal_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _teams().unassign_deal(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            team_id=team_id,
            deal_id=deal_id,
        )

    # ----------------------------------------------- integrations (AGENTS_18)

    @app.get("/bff/integrations/webhooks")
    async def integrations_list_webhooks(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().list_webhooks(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/integrations/webhooks", status_code=201)
    async def integrations_create_webhook(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().create_webhook(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    @app.put("/bff/integrations/webhooks/{webhook_id}")
    async def integrations_update_webhook(
        webhook_id: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().update_webhook(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            webhook_id=webhook_id,
            body=body,
        )

    @app.delete("/bff/integrations/webhooks/{webhook_id}")
    async def integrations_delete_webhook(
        webhook_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().delete_webhook(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            webhook_id=webhook_id,
        )

    @app.get("/bff/integrations/webhooks/{webhook_id}/deliveries")
    async def integrations_webhook_deliveries(
        webhook_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().list_webhook_deliveries(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            webhook_id=webhook_id,
        )

    @app.post("/bff/integrations/webhooks/{webhook_id}/test")
    async def integrations_test_webhook(
        webhook_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().test_webhook(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            webhook_id=webhook_id,
        )

    @app.get("/bff/integrations/data-rooms")
    async def integrations_list_data_rooms(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().list_data_rooms(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/integrations/data-rooms", status_code=201)
    async def integrations_create_data_room(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().create_data_room(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    @app.get("/bff/integrations/data-rooms/{connection_id}")
    async def integrations_get_data_room(
        connection_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().get_data_room(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            connection_id=connection_id,
        )

    @app.delete("/bff/integrations/data-rooms/{connection_id}")
    async def integrations_delete_data_room(
        connection_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().delete_data_room(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            connection_id=connection_id,
        )

    @app.post("/bff/integrations/data-rooms/{connection_id}/sync")
    async def integrations_sync_data_room(
        connection_id: str,
        principal: Annotated[Principal, Depends(_principal)],
        folder: str | None = None,
    ) -> dict[str, Any]:
        return _integrations().sync_data_room(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            connection_id=connection_id,
            folder=folder,
        )

    @app.get("/bff/integrations/data-rooms/{connection_id}/documents")
    async def integrations_list_data_room_documents(
        connection_id: str,
        principal: Annotated[Principal, Depends(_principal)],
        synced: bool | None = None,
        folder: str | None = None,
    ) -> dict[str, Any]:
        return _integrations().list_data_room_documents(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            connection_id=connection_id,
            synced=synced,
            folder=folder,
        )

    @app.post("/bff/integrations/data-rooms/{connection_id}/documents/import")
    async def integrations_import_data_room_documents(
        connection_id: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().import_data_room_documents(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            connection_id=connection_id,
            body=body,
        )

    @app.get("/bff/integrations/api-keys")
    async def integrations_list_api_keys(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().list_api_keys(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/integrations/api-keys", status_code=201)
    async def integrations_create_api_key(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().create_api_key(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    @app.delete("/bff/integrations/api-keys/{api_key_id}")
    async def integrations_delete_api_key(
        api_key_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _integrations().delete_api_key(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            api_key_id=api_key_id,
        )

    @app.get("/bff/integrations/api-keys/{api_key_id}/usage")
    async def integrations_api_key_usage(
        api_key_id: str,
        principal: Annotated[Principal, Depends(_principal)],
        from_ts: str | None = None,
        to_ts: str | None = None,
    ) -> dict[str, Any]:
        return _integrations().get_api_key_usage(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            api_key_id=api_key_id,
            from_ts=from_ts,
            to_ts=to_ts,
        )

    # -------------------------------------------------- branding (AGENTS_19)

    @app.get("/bff/branding")
    async def branding_get(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().get_branding(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.put("/bff/branding")
    async def branding_update(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().update_branding(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    @app.post("/bff/branding/{asset_kind}")
    async def branding_upload_logo(
        asset_kind: str,
        principal: Annotated[Principal, Depends(_principal)],
        file: Annotated[UploadFile, File(description="The logo image")],
    ) -> dict[str, Any]:
        data = await file.read()
        return _branding().upload_logo(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            asset_kind=asset_kind,
            filename=file.filename or "logo",
            content_type=file.content_type or "application/octet-stream",
            data=data,
        )

    @app.delete("/bff/branding/{asset_kind}")
    async def branding_delete_logo(
        asset_kind: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().delete_logo(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            asset_kind=asset_kind,
        )

    @app.get("/bff/branding/domains")
    async def branding_list_domains(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().list_domains(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/branding/domains", status_code=201)
    async def branding_create_domain(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().create_domain(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    @app.post("/bff/branding/domains/{domain_id}/verify")
    async def branding_verify_domain(
        domain_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().verify_domain(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            domain_id=domain_id,
        )

    @app.delete("/bff/branding/domains/{domain_id}")
    async def branding_delete_domain(
        domain_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().delete_domain(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            domain_id=domain_id,
        )

    @app.get("/bff/branding/domains/{domain_id}/tls-status")
    async def branding_tls_status(
        domain_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().tls_status(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            domain_id=domain_id,
        )

    @app.get("/bff/branding/email-templates")
    async def branding_list_email_templates(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().list_email_templates(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.get("/bff/branding/email-templates/{template_type}")
    async def branding_get_email_template(
        template_type: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().get_email_template(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            template_type=template_type,
        )

    @app.put("/bff/branding/email-templates/{template_type}")
    async def branding_update_email_template(
        template_type: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().update_email_template(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            template_type=template_type,
            body=body,
        )

    @app.delete("/bff/branding/email-templates/{template_type}")
    async def branding_delete_email_template(
        template_type: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().delete_email_template(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            template_type=template_type,
        )

    @app.post("/bff/branding/email-templates/{template_type}/preview")
    async def branding_preview_email_template(
        template_type: str,
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _branding().preview_email_template(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            template_type=template_type,
            body=body,
        )

    # --------------------------------------------------- notifications (§15)
    # The BFF proxies the notification inbox + preferences through
    # /bff/notifications/*, resolving the principal from the bearer token and
    # forwarding it as X-User-Id / X-User-Role / X-User-Org (the same scoping
    # seam the admin/billing/teams/branding services use). The notifications
    # service is never exposed to the browser.

    @app.get("/bff/notifications")
    async def notifications_list(
        principal: Annotated[Principal, Depends(_principal)],
        page: Annotated[int, Query(ge=1)] = 1,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> dict[str, Any]:
        return _notifications().list_notifications(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            page=page,
            limit=limit,
        )

    @app.get("/bff/notifications/unread-count")
    async def notifications_unread_count(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _notifications().unread_count(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/notifications/read-all")
    async def notifications_read_all(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _notifications().mark_all_read(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.post("/bff/notifications/{notification_id}/read")
    async def notifications_mark_read(
        notification_id: str,
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _notifications().mark_read(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            notification_id=notification_id,
        )

    @app.get("/bff/notifications/preferences")
    async def notifications_get_preferences(
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _notifications().get_preferences(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
        )

    @app.put("/bff/notifications/preferences")
    async def notifications_update_preferences(
        body: dict[str, Any],
        principal: Annotated[Principal, Depends(_principal)],
    ) -> dict[str, Any]:
        return _notifications().update_preferences(
            principal_id=principal.user_id,
            role=_admin_role(principal),
            org_id=_org_id_for(principal),
            body=body,
        )

    # Map upstream (httpx) errors to their status code so an upstream 403
    @app.exception_handler(httpx.HTTPStatusError)
    async def _upstream_error_handler(_: Request, exc: httpx.HTTPStatusError) -> JSONResponse:
        status = exc.response.status_code
        # Don't leak upstream bodies for 5xx; 4xx detail is useful to the SPA.
        detail = exc.response.text if status < 500 else "upstream error"
        return JSONResponse(status_code=status, content={"detail": detail})

    # ------------------------------------------------------------- portal spa

    @app.get("/bff/health")
    async def bff_health() -> dict[str, str]:
        return {"status": "ok", "service": "portal"}

    # Q6: mount versioned aliases — /v1/bff/* mirrors /bff/* for new clients
    @app.get(f"/{API_VERSION}/bff/health")
    async def bff_health_v1() -> dict[str, str]:
        return {"status": "ok", "service": "portal", "api_version": API_VERSION}

    _mount_spa(app, _settings().portal_dist_dir)

    # ponytail: stub for Year 2 — real-time collaboration WebSocket
    from fany_portal.ws import mount_ws

    mount_ws(app)

    return app


def _mount_spa(app: FastAPI, dist_dir: str) -> None:
    """Serve the built SPA from ``dist_dir`` so the browser and BFF share one
    origin (cookies/CORS-free; matches the Vite dev proxy).

    Mounts ``StaticFiles(html=True)`` at ``/`` so hashed asset bundles under
    ``/assets/*``, the favicon, and any nested static path resolve, and the
    SPA's client-side routes fall back to ``index.html`` (html=True). When no
    dist is configured the BFF keeps serving the JSON "BFF is up" placeholder
    at ``/`` (dev/CI without a built SPA).
    """
    if not dist_dir or not os.path.isdir(dist_dir):
        index = os.path.join(dist_dir, "index.html") if dist_dir else ""

        @app.get("/")
        async def spa_root() -> Any:  # pragma: no cover - dev/CI placeholder
            if dist_dir and os.path.isfile(index):
                return FileResponse(index)
            return JSONResponse(
                status_code=200,
                content={
                    "service": "portal",
                    "message": "Fany BFF is up. Build the SPA (portal/) or set FANY_PORTAL_DIST.",
                },
            )

        return

    from fastapi.staticfiles import StaticFiles

    # StaticFiles mounted at root handles assets + nested client-side routes;
    # ``html=True`` makes unknown paths return ``index.html`` (SPA fallback)
    # so deep links like /deals/<ulid> resolve on a hard refresh.
    app.mount("/", StaticFiles(directory=dist_dir, html=True), name="portal-spa")


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORTAL_PORT", "8089")))


__all__ = ["create_app", "app"]
