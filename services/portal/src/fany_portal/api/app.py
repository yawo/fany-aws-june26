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

import os
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, model_validator

from fany_portal.auth import (
    Principal,
    TokenError,
    issue_token,
    verify_token,
)
from fany_portal.clients import (
    AgentsClient,
    AuditClient,
    GraphClient,
    IngestionClient,
    ModelsClient,
    OutputClient,
)
from fany_portal.settings import PortalSettings

# --------------------------------------------------------------------------- models


class TokenRequest(BaseModel):
    """Issue a BFF bearer token.

    v1 accepts an explicit ``client_id`` + ``user_id`` (the portal has no IdP
    wired in yet). Production OIDC replaces this with an authorization-code
    exchange; see ``docs/portal_auth.md``.
    """

    user_id: str = Field(..., min_length=1)
    client_id: str = Field(..., min_length=1)
    deal_ids: list[str] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int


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

    @model_validator(mode="after")
    def _modified_requires_payload(self) -> "FeedbackRequest":
        if self.decision == "modified" and not self.modified_payload:
            raise ValueError("decision=modified requires modified_payload")
        return self


# --------------------------------------------------------------------------- app


def create_app(
    *,
    settings: PortalSettings | None = None,
    ingestion: IngestionClient | None = None,
    graph: GraphClient | None = None,
    agents: AgentsClient | None = None,
    models: ModelsClient | None = None,
    audit: AuditClient | None = None,
    output: OutputClient | None = None,
) -> FastAPI:
    from fany_obs import build_health_app

    base = build_health_app("portal", ready_fn=lambda: True)
    app = base
    app.state.settings = settings or PortalSettings()
    app.state.ingestion = ingestion
    app.state.graph = graph
    app.state.agents = agents
    app.state.models = models
    app.state.audit = audit
    app.state.output = output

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

    # ------------------------------------------------------------- auth

    @app.post("/bff/auth/token", response_model=TokenResponse)
    async def issue_bearer(body: TokenRequest) -> dict[str, Any]:
        principal = Principal(
            user_id=body.user_id,
            client_id=body.client_id,
            deal_ids=frozenset(body.deal_ids),
        )
        token = issue_token(principal, key=_settings().auth_key)
        return {"access_token": token, "token_type": "Bearer", "expires_in": 3600}

    @app.get("/bff/auth/whoami")
    async def whoami(principal: Annotated[Principal, Depends(_principal)]) -> dict[str, Any]:
        return {
            "user_id": principal.user_id,
            "client_id": principal.client_id,
            "deal_ids": sorted(principal.deal_ids),
        }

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
        data = await upload.read()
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
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _agents().start_run(deal_id)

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

    @app.get("/bff/agents/runs")
    async def list_runs(principal: Annotated[Principal, Depends(_principal)]) -> dict[str, Any]:
        return _agents().list_runs()

    # ------------------------------------------------------------- models / simulator

    @app.post("/bff/models/dcf", status_code=201)
    async def run_dcf(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
        return _models().run_dcf(deal_id)

    @app.post("/bff/models/lbo", status_code=201)
    async def run_lbo(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: Annotated[str, Query()],
    ) -> dict[str, Any]:
        _deal_scoped(principal, deal_id)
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
        return _output().build_pack(deal_id)

    @app.get("/bff/output/{deal_id}/{kind}.pdf")
    async def download_pdf(
        principal: Annotated[Principal, Depends(_principal)],
        deal_id: str,
        kind: str,
    ) -> Response:
        _deal_scoped(principal, deal_id)
        content = _output().fetch_pdf(deal_id, kind)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="fany_{deal_id}_{kind}.pdf"'},
        )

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

    # ------------------------------------------------------------- portal spa

    @app.get("/bff/health")
    async def bff_health() -> dict[str, str]:
        return {"status": "ok", "service": "portal"}

    _mount_spa(app, _settings().portal_dist_dir)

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
