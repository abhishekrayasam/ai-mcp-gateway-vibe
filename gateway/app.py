import json
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.datastructures import Headers
from starlette.routing import Route

from .auth import allowed, authenticate
from .config import ApiKey, AppConfig, ModelConfig, load_config
from .llm import openai_compat_chat, route
from .local_gguf import LocalGGUF
from .mcp_aggregator import MCPAggregator

log = logging.getLogger("gateway")
LOCAL_MODEL_ID = "local-gguf"


@dataclass
class Gateway:
    cfg: AppConfig
    models: dict[str, ModelConfig]
    local: LocalGGUF | None
    aggregator: MCPAggregator

    def audit(self, caller: str, kind: str, target: str, status: str,
              duration_ms: float, detail: str = "") -> None:
        with closing(sqlite3.connect(self.cfg.database_path)) as db, db:
            db.execute(
                "INSERT INTO audit (ts, caller, kind, target, status, duration_ms, detail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (time.time(), caller, kind, target, status, duration_ms, detail),
            )


GW: Gateway | None = None


def init_db(path: str) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL, caller TEXT, kind TEXT, target TEXT,
                status TEXT, duration_ms REAL, detail TEXT
            )""")


def build_models(cfg: AppConfig, local: LocalGGUF | None) -> dict[str, ModelConfig]:
    models = dict(cfg.llm.models)
    if local is not None:
        models[LOCAL_MODEL_ID] = ModelConfig(provider="local_gguf",
                                             description=cfg.local_gguf.description)
    for mid, m in models.items():
        if m.provider == "openai_compat" and not m.base_url:
            raise ValueError(f"model {mid} needs base_url")
        if m.provider not in ("openai_compat", "local_gguf"):
            raise ValueError(f"model {mid} has unknown provider {m.provider}")
    if cfg.llm.routing.default_model not in models:
        raise ValueError("routing.default_model is not a configured model")
    return models


def _require_caller(headers) -> ApiKey:
    caller = authenticate(headers, GW.cfg.api_keys)
    if caller is None:
        raise HTTPException(401, "invalid or missing API key")
    return caller


@asynccontextmanager
async def lifespan(app: FastAPI):
    global GW
    cfg = load_config(os.environ.get("GATEWAY_CONFIG", "config.json"))
    init_db(cfg.database_path)

    local = LocalGGUF(cfg.local_gguf) if cfg.local_gguf.enabled else None
    models = build_models(cfg, local)

    aggregator = MCPAggregator(cfg.mcp_upstreams)
    await aggregator.start()

    GW = Gateway(cfg, models, local, aggregator)
    log.info("gateway up: %d models, %d MCP tools", len(models), len(aggregator.tools))

    async with session_manager.run():
        yield

    await aggregator.stop()


app = FastAPI(title="AI and MCP Gateway", lifespan=lifespan)


# ---------- LLM side ----------

@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/v1/models")
def list_models(request: Request):
    caller = _require_caller(request.headers)
    data = [{"id": "auto", "object": "model", "owned_by": "gateway"}]
    data += [{"id": m, "object": "model", "owned_by": "gateway"}
             for m in GW.models if allowed(caller.models, m)]
    return {"object": "list", "data": data}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    caller = _require_caller(request.headers)
    body = await request.json()
    if body.get("stream"):
        raise HTTPException(400, "streaming is not supported in this PoC")
    messages = body.get("messages") or []
    if not messages:
        raise HTTPException(400, "messages is required")

    visible = {m: c for m, c in GW.models.items() if allowed(caller.models, m)}
    requested = body.get("model", "")

    if requested == "auto":
        last_user = next((m["content"] for m in reversed(messages)
                          if m.get("role") == "user" and isinstance(m.get("content"), str)), "")
        local_for_routing = GW.local if GW.cfg.llm.routing.use_local_gguf_for_routing else None
        model_id = await route(last_user, visible, local_for_routing,
                               GW.cfg.llm.routing.default_model)
    else:
        model_id = requested

    if model_id not in visible:
        raise HTTPException(403, f"model not allowed: {model_id}")

    mcfg = GW.models[model_id]
    params = {k: v for k, v in body.items() if k not in ("model", "messages", "stream")}
    t0 = time.monotonic()
    try:
        if mcfg.provider == "local_gguf":
            out = await GW.local.chat(messages,
                                      max_tokens=params.get("max_tokens") or 512,
                                      temperature=params.get("temperature"))
            out["model"] = model_id
        else:
            out = await openai_compat_chat(mcfg, mcfg.upstream_model or model_id,
                                           {**params, "messages": messages})
    except httpx.HTTPStatusError as e:
        GW.audit(caller.name, "llm", model_id, "error",
                 (time.monotonic() - t0) * 1000, f"upstream {e.response.status_code}")
        raise HTTPException(502, f"upstream error {e.response.status_code}")
    except Exception as e:
        GW.audit(caller.name, "llm", model_id, "error",
                 (time.monotonic() - t0) * 1000, str(e)[:300])
        raise HTTPException(502, f"model error: {e}")

    GW.audit(caller.name, "llm", model_id, "ok",
             (time.monotonic() - t0) * 1000,
             json.dumps({"requested": requested, "usage": out.get("usage") or {}}))
    return out


# ---------- MCP side ----------

mcp_server = Server("ai-mcp-gateway")
session_manager = StreamableHTTPSessionManager(app=mcp_server, stateless=False)


def _mcp_caller() -> ApiKey | None:
    try:
        req = mcp_server.request_context.request
    except LookupError:
        return None
    if req is None or GW is None:
        return None
    return authenticate(req.headers, GW.cfg.api_keys)


@mcp_server.list_tools()
async def _list_tools() -> list[types.Tool]:
    caller = _mcp_caller()
    if caller is None:
        return []
    return [t for name, t in GW.aggregator.tools.items() if allowed(caller.tools, name)]


@mcp_server.call_tool()
async def _call_tool(name: str, arguments: dict) -> list:
    caller = _mcp_caller()
    if caller is None or not allowed(caller.tools, name):
        raise PermissionError(f"tool not permitted: {name}")

    t0 = time.monotonic()
    status = "ok"
    try:
        result = await GW.aggregator.call(name, arguments)
        if result.isError:
            status = "error"
        return result.content
    except Exception:
        status = "error"
        raise
    finally:
        GW.audit(caller.name, "mcp_tool", name, status,
                 (time.monotonic() - t0) * 1000, json.dumps(arguments)[:500])


class MCPEndpoint:
    """ASGI app at /mcp. Checks the API key before handing off to the MCP transport."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and GW is not None:
            if authenticate(Headers(scope=scope), GW.cfg.api_keys) is None:
                return await JSONResponse({"error": "unauthorized"},
                                          status_code=401)(scope, receive, send)
        await session_manager.handle_request(scope, receive, send)


app.router.routes.append(Route("/mcp", endpoint=MCPEndpoint()))
