import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel


def _resolve_env(value):
    """Replace "env:NAME" strings with the value of that environment variable."""
    if isinstance(value, str) and value.startswith("env:"):
        return os.environ.get(value[4:], "")
    if isinstance(value, dict):
        return {k: _resolve_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_env(v) for v in value]
    return value


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8080


class ApiKey(BaseModel):
    name: str
    key: str
    models: list[str] = ["*"]
    tools: list[str] = ["*"]


class ModelConfig(BaseModel):
    provider: str                      # "openai_compat" or "local_gguf"
    description: str = ""              # shown to the router when model = "auto"
    base_url: str | None = None
    api_key: str | None = None
    upstream_model: str | None = None


class LocalGGUFConfig(BaseModel):
    enabled: bool = False
    model_path: str = "models/model.gguf"
    description: str = "Local GGUF model running in-process via llama.cpp"
    n_ctx: int = 4096
    n_gpu_layers: int = 0
    n_threads: int | None = None
    temperature: float = 0.0


class RoutingConfig(BaseModel):
    default_model: str
    use_local_gguf_for_routing: bool = True


class LLMConfig(BaseModel):
    models: dict[str, ModelConfig] = {}
    routing: RoutingConfig


class UpstreamMCP(BaseModel):
    transport: Literal["stdio", "http"]
    enabled: bool = True
    command: str | None = None
    args: list[str] = []
    env: dict[str, str] = {}
    url: str | None = None
    headers: dict[str, str] = {}


class AppConfig(BaseModel):
    server: ServerConfig = ServerConfig()
    database_path: str = "gateway.db"
    api_keys: list[ApiKey] = []
    llm: LLMConfig
    local_gguf: LocalGGUFConfig = LocalGGUFConfig()
    mcp_upstreams: dict[str, UpstreamMCP] = {}


def load_config(path: str = "config.json") -> AppConfig:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return AppConfig(**_resolve_env(raw))
