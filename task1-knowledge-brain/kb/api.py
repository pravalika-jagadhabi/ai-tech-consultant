"""Knowledge Brain HTTP API (FastAPI). OpenAPI docs at /docs. Contract is versionless-stable; see README_API.md."""
from __future__ import annotations
import asyncio, json, uuid
from typing import Literal
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from .service import BrainService
from .config import Settings


class QueryIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    escalate: bool = Field(True, description="Create a human-expert task when evidence is insufficient")
    requester: str | None = Field(None, description="Caller id, e.g. 'inbox-agent'")
    top_k: int | None = Field(None, ge=1, le=20)
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid"


class Source(BaseModel):
    title: str | None
    url: str
    section: str | None
    relevance: float
    from_expert: bool = False


class ImageRef(BaseModel):
    image_url: str
    article_url: str
    description: str


class QueryOut(BaseModel):
    question: str
    status: Literal["answered", "insufficient_evidence", "error"]
    answer: str
    sources: list[Source]
    images: list[ImageRef]
    confidence: Literal["high", "medium", "low", "none"] = Field(description="Coarse, model-reported. Not a calibrated probability.")
    needs_human: bool
    escalation_id: int | None
    coverage: float = Field(description="Share of question terms found in top evidence (retrieval relevance gate)")
    model: str | None
    latency_ms: int


class EscalationIn(BaseModel):
    question: str = Field(min_length=3)
    reason: str = "requested by client"
    requester: str | None = None


class ResolveIn(BaseModel):
    answer: str = Field(min_length=3)
    expert: str
    scope: Literal["general", "customer_specific"] = "general"
    expires_at: str | None = Field(None, description="YYYY-MM-DD; answer stops being used after this date")


class ApproveIn(BaseModel):
    reviewer: str


def create_app(svc: BrainService | None = None) -> FastAPI:
    svc = svc or BrainService()
    cfg: Settings = svc.cfg

    def auth(x_api_key: str | None = Header(None)):
        if cfg.api_key and x_api_key != cfg.api_key:
            raise HTTPException(401, "invalid or missing X-API-Key")

    app = FastAPI(title="Knowledge Brain", version="1.0.0")
    app.state.svc = svc

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        resp = await call_next(request)
        resp.headers["x-request-id"] = rid
        return resp

    @app.on_event("startup")
    async def _startup():
        if cfg.daily_refresh:
            async def loop():
                while True:
                    try:
                        await svc.ingest()
                    except Exception:
                        pass
                    await asyncio.sleep(24 * 3600)
            app.state.refresh_task = asyncio.create_task(loop())

    @app.get("/health")
    def health():
        return {"status": "ok", "llm": "claude" if svc.llm.available else "offline-extractive", **svc.store.counts()}

    @app.post("/query", response_model=QueryOut, dependencies=[Depends(auth)])
    def query(body: QueryIn):
        return svc.query(body.question, body.escalate, body.requester, body.top_k, body.mode)

    @app.post("/ingestion/run", status_code=202, dependencies=[Depends(auth)])
    async def ingest_run():
        if svc.crawler.running:
            raise HTTPException(409, "ingestion already running")
        app.state.ingest_task = asyncio.create_task(svc.ingest())
        return {"accepted": True}

    @app.get("/ingestion/status", dependencies=[Depends(auth)])
    def ingest_status():
        last = svc.store.db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        return {"running": svc.crawler.running, "progress": svc.crawler.progress, "counts": svc.store.counts(),
                "last_run": ({"started": last["started"], "finished": last["finished"],
                              "report": json.loads(last["report"] or "null")} if last else None)}

    @app.post("/escalations", status_code=201, dependencies=[Depends(auth)])
    def esc_create(body: EscalationIn):
        return {"id": svc.create_escalation(body.question, body.reason, requester=body.requester)}

    @app.get("/escalations", dependencies=[Depends(auth)])
    def esc_list(status: str | None = None):
        q, a = "SELECT * FROM escalations", ()
        if status:
            q, a = q + " WHERE status=?", (status,)
        return [dict(r) for r in svc.store.db.execute(q + " ORDER BY id DESC LIMIT 200", a)]

    @app.post("/escalations/{eid}/resolve", dependencies=[Depends(auth)])
    def esc_resolve(eid: int, body: ResolveIn):
        try:
            return dict(svc.resolve_escalation(eid, body.answer, body.expert, body.scope, body.expires_at))
        except KeyError:
            raise HTTPException(404, "no such escalation")

    @app.post("/escalations/{eid}/approve", dependencies=[Depends(auth)])
    def esc_approve(eid: int, body: ApproveIn):
        try:
            svc.approve_escalation(eid, body.reviewer)
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"id": eid, "status": "approved"}

    @app.get("/")
    def ui():
        return FileResponse("static/chat.html")

    return app


def app_factory() -> FastAPI:
    return create_app()
