"""HTTP API. Run with: uvicorn app.main:app"""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import schemas as s
from .agent import Assistant, ClaudeEngine
from .bounces import FailureSorter
from .embedder import MiniLM
from .knowledge import Library
from .store import Conflict, NotFound, Store
from .tools import Toolbox

ROOT = Path(__file__).parent.parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    embedder = MiniLM()
    toolbox = Toolbox(Store(os.getenv("DATABASE_PATH", ":memory:")), Library(embedder), FailureSorter(embedder))
    claude = ClaudeEngine(toolbox) if os.getenv("ANTHROPIC_API_KEY") else None
    app.state.store, app.state.failures = toolbox.store, toolbox.failures
    app.state.assistant = Assistant(toolbox, claude)
    yield


app = FastAPI(title="Segnivo home concept", description="Unofficial concept with sample data.", lifespan=lifespan)


@app.exception_handler(NotFound)
async def not_found(_: Request, e: NotFound):
    return JSONResponse({"detail": str(e)}, 404)


@app.exception_handler(Conflict)
async def conflict(_: Request, e: Conflict):
    return JSONResponse({"detail": str(e)}, 409)


@app.get("/api/health")
def health(request: Request):
    return {"ok": True, "engine": "claude" if request.app.state.assistant.claude else "rules"}


@app.post("/api/ask")
async def ask(body: s.Ask, request: Request):
    return await request.app.state.assistant.ask(body.question, [t.model_dump() for t in body.history])


@app.post("/api/drafts")
async def drafts(body: s.DraftRequest, request: Request):
    return await request.app.state.assistant.draft(body.brief, body.tone)


@app.post("/api/proposals/{pid}/approve")
def approve(pid: int, request: Request):
    return request.app.state.store.approve(pid)


@app.get("/api/scheduled")
def scheduled(request: Request):
    return request.app.state.store.scheduled()


@app.post("/api/scheduled", status_code=201)
def schedule(body: s.NewCampaign, request: Request):
    return request.app.state.store.add_campaign(body.name, body.size, body.day, body.hour)


@app.delete("/api/scheduled/{campaign_id}", status_code=204)
def unschedule(campaign_id: int, request: Request):
    request.app.state.store.remove_campaign(campaign_id)


@app.patch("/api/scheduled/{campaign_id}")
def move(campaign_id: int, body: s.Move, request: Request):
    return request.app.state.store.move(campaign_id, body.day, body.hour)


@app.get("/api/results")
def results(request: Request, days: int = 30):
    if days not in (30, 90):
        raise HTTPException(422, "days must be 30 or 90")
    return request.app.state.store.results(days)


@app.post("/api/segments", status_code=201)
def save_segment(body: s.NewSegment, request: Request):
    return request.app.state.store.add_segment(body.name, body.rule)


@app.post("/api/segments/count")
def count(rule: s.SegmentRule, request: Request):
    return {"contacts": request.app.state.store.count(rule), "rule": rule.words()}


@app.get("/api/failures")
def failures(request: Request):
    return request.app.state.failures.recent()


@app.post("/api/failures/classify")
def classify(body: s.FailureReply, request: Request):
    return request.app.state.failures.classify(body.reply)


@app.get("/api/evals")
def evals():
    return json.loads((ROOT / "evals/latest.json").read_text(encoding="utf-8"))


def page(name: str) -> str:
    html = (ROOT / "dist" / name).read_text(encoding="utf-8")
    return html.replace("<head>", '<head><meta name="api" content="/api">', 1)


@app.get("/", response_class=HTMLResponse)
def home():
    return page("dots.html")


@app.get("/standard", response_class=HTMLResponse)
def standard():
    return page("index.html")
