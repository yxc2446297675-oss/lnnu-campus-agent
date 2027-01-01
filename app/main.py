"""FastAPI backend for the Smart Campus Guidance System (Cloud & Local Dual-Mode)."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Literal, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import settings, BASE_DIR
from app.tools import load_url_index, get_policy_chunk_count
from app.agent import run_campus_agent
from app.wecom import router as wecom_router

FRONTEND_DIR = BASE_DIR / "frontend"

# Simple in-memory per-IP rate limiter for public deployment protection
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(client_ip: str) -> None:
    limit = settings.rate_limit_per_min
    if limit <= 0:
        return
    now = time.monotonic()
    bucket = _RATE_BUCKETS[client_ip]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试。")
    bucket.append(now)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Auto-build vector index on fresh cloud container startup if ChromaDB is empty
    if settings.auto_build_index and get_policy_chunk_count() == 0:
        try:
            from scripts.build_index import build_vector_index
            build_vector_index()
        except Exception as e:
            print(f"[WARN] Auto-build vector index skipped/failed on startup: {e}")
    yield


app = FastAPI(
    title="智慧校园导办系统 API",
    description="支持云端独立部署与本地 Ollama 双引擎的大模型 Agent 智慧校园导办服务",
    version="0.3.0",
    lifespan=lifespan,
)

# Allow PC floating widget script injected into campus web pages to call this backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(wecom_router)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000, description="学生自然语言提问")
    session_id: Optional[str] = Field(None, max_length=64, description="会话 ID（用于多轮记忆）")
    mode: Literal["agent_full", "naive_rag", "llm_only"] = Field(
        "agent_full",
        description="推理模式：agent_full（默认）/ naive_rag / llm_only",
    )


@app.get("/", include_in_schema=False)
def demo_page():
    demo_file = FRONTEND_DIR / "demo.html"
    if demo_file.exists():
        return FileResponse(str(demo_file))
    return {"message": "Smart Campus Guidance API is running. Visit /docs for Swagger UI."}


@app.get("/health")
def health_check():
    backend_ok = False
    models = []
    if settings.llm_provider == "openai_compatible":
        backend_ok = bool(settings.openai_api_key)
        models = [settings.openai_llm_model, settings.openai_embed_model]
    else:
        try:
            r = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=3.0)
            if r.status_code == 200:
                backend_ok = True
                models = [m.get("name") for m in r.json().get("models", [])]
        except Exception:
            pass

    active_llm = (
        settings.openai_llm_model
        if settings.llm_provider == "openai_compatible"
        else settings.llm_model
    )
    active_embed = (
        settings.openai_embed_model
        if settings.embed_provider == "openai_compatible"
        else settings.embed_model
    )

    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "embed_provider": settings.embed_provider,
        "backend_ready": backend_ok,
        "active_llm": active_llm,
        "active_embed": active_embed,
        "available_models": models,
        "vector_chunks": get_policy_chunk_count(),
        "url_count": len(load_url_index()),
    }


@app.get("/urls")
def list_urls():
    return {"urls": load_url_index()}


@app.post("/chat")
def chat(req: ChatRequest, request: Request):
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(client_ip)
    try:
        return run_campus_agent(req.query, session_id=req.session_id, mode=req.mode)
    except httpx.HTTPError as e:
        raise HTTPException(
            status_code=503,
            detail=f"推理服务暂时不可用（provider={settings.llm_provider}）：{e}",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
