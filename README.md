# AI and MCP Gateway

A single self-contained Python service that does two things:

1. **LLM gateway.** It exposes an OpenAI-compatible `POST /v1/chat/completions` endpoint in front of several model backends: OpenAI-compatible cloud APIs, local servers such as Ollama, and an optional in-process GGUF model. Clients can send `"model": "auto"` and the gateway picks a backend.
2. **MCP gateway.** It exposes one MCP endpoint at `/mcp`. The gateway connects to several upstream MCP servers, namespaces their tools, and forwards calls to them, with per-key tool permissions.

Every LLM call and tool call is recorded in a local SQLite audit log.

This is a local development proof of concept. It has no rate limiting, no streaming, and no multi-tenant isolation.

---

## Requirements

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.10 or newer | The code uses `X | None` type syntax, which needs 3.10+. |
| pip | recent | Included with Python. |
| Git or unzip | any | To get the project files. |
| C/C++ toolchain | only for GGUF | Needed to build `llama-cpp-python`. See [Local GGUF model](#local-gguf-model). |
| Node.js | not required | The demo MCP upstream is written in Python. |

Core dependencies are listed in `requirements.txt`:

- `fastapi`, `uvicorn`: HTTP server
- `httpx`: upstream HTTP calls
- `pydantic`: config validation
- `mcp`: MCP server and client SDK

Optional dependency for local GGUF models is listed in `requirements-local.txt`: `llama-cpp-python`.
note: Add a models folder and put model GGUF files in the folder if you want to use local inference.
---

## Project layout

```
ai-mcp-gateway/
├── main.py                  # entry point: starts the server
├── config.json              # all gateway settings
├── requirements.txt         # core dependencies
├── requirements-local.txt   # optional: llama-cpp-python for GGUF
├── .env.example             # template for secrets
├── gateway/
│   ├── app.py               # FastAPI app, /v1 routes, /mcp endpoint, audit log
│   ├── config.py            # config schema and env: substitution
│   ├── auth.py              # API key checks and pattern matching
│   ├── llm.py               # OpenAI-compatible calls and auto-routing
│   ├── local_gguf.py        # in-process llama.cpp model
│   └── mcp_aggregator.py    # connects to upstream MCP servers
├── examples/
│   ├── demo_mcp_server.py   # sample upstream MCP server (stdio)
│   └── test_mcp_client.py   # sample MCP client that calls the gateway
├── models/                  # put .gguf files here
└── .vscode/                 # VS Code interpreter and debug config
```

---

## Setup

Run these commands from the project root. They work on macOS and Linux. On Windows, see the notes after the block.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

**Windows (PowerShell):**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

In VS Code, open the terminal with `` Ctrl+` `` (or `` Cmd+` `` on macOS). VS Code usually activates `.venv` automatically once the interpreter is selected. Pick it with `Ctrl+Shift+P` > **Python: Select Interpreter** > `.venv`.

---

## Configure secrets

Edit `.env`:

```bash
GATEWAY_API_KEY=dev-secret          # the key clients use to call the gateway
OPENAI_API_KEY=sk-...               # only needed if you use gpt-4o-mini
REMOTE_MCP_TOKEN=                   # only needed if you enable remote-example
```

`config.json` refers to these variables with the `env:NAME` syntax. The gateway reads `.env` only when you start it with F5 in VS Code, because the launch config loads that file. If you run `python main.py` from the terminal, export the variables yourself:

```bash
export GATEWAY_API_KEY=dev-secret
export OPENAI_API_KEY=sk-...
```

Windows PowerShell equivalent: `$env:GATEWAY_API_KEY = "dev-secret"`.

If `GATEWAY_API_KEY` is empty or unset, no client can authenticate.

---

## Running the gateway

```bash
python main.py
```

You should see log lines for the upstream MCP servers connecting, then Uvicorn listening on `http://127.0.0.1:8080`.

To run in VS Code, press **F5** and choose **Run gateway**.

To use a different config file:

```bash
GATEWAY_CONFIG=my-config.json python main.py
```

To run with auto-reload while you edit code:

```bash
uvicorn gateway.app:app --host 127.0.0.1 --port 8080 --reload
```

Note that `--reload` skips `main.py`, so the host and port come from the command line rather than `config.json`. Environment variables still need to be set in the shell.

---

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/healthz` | none | Liveness check. Returns `{"ok": true}`. |
| GET | `/v1/models` | API key | Lists `auto` plus the models this key may use. |
| POST | `/v1/chat/completions` | API key | OpenAI-compatible chat completion. |
| POST | `/mcp` | API key | MCP Streamable HTTP endpoint. |

Authenticate with either header:

```
Authorization: Bearer <key>
X-API-Key: <key>
```

---

## Testing

### 1. Health check

```bash
curl http://127.0.0.1:8080/healthz
```

### 2. List models

```bash
curl http://127.0.0.1:8080/v1/models -H "Authorization: Bearer dev-secret"
```

### 3. Chat completion with automatic routing

```bash
curl http://127.0.0.1:8080/v1/chat/completions \
  -H "Authorization: Bearer dev-secret" \
  -H "Content-Type: application/json" \
  -d '{"model": "auto", "messages": [{"role": "user", "content": "Write a haiku about routers"}]}'
```

Set `"model"` to a specific ID from `config.json`, such as `"ollama-llama3"`, to skip routing.

### 4. MCP tools

With the gateway running, in a second terminal:

```bash
python examples/test_mcp_client.py
```

Expected output: the tool names `demo__add` and `demo__word_count`, then the result of adding 2 and 3.

### 5. Audit log

```bash
sqlite3 gateway.db "select ts, caller, kind, target, status, duration_ms from audit order by id desc limit 20;"
```

On Windows without `sqlite3`, use the VS Code SQLite extension or run:

```bash
python -c "import sqlite3; [print(r) for r in sqlite3.connect('gateway.db').execute('select * from audit order by id desc limit 20')]"
```

---

## Configuration reference

All settings live in `config.json`.

### `server`
- `host`: address to bind. Keep `127.0.0.1` for local-only access.
- `port`: port number, default `8080`.

### `database_path`
SQLite file for the audit log. Created on startup.

### `api_keys`
A list of callers. Each entry has:
- `name`: label written to the audit log.
- `key`: the secret. Use `env:VARIABLE_NAME` to read it from the environment.
- `models`: list of model IDs this key may call. Supports `*` and wildcards such as `gpt-*`.
- `tools`: list of namespaced tool names this key may call. Supports `*` and wildcards such as `demo__*`.

### `llm.models`
Each entry is a backend, keyed by the model ID clients send:
- `provider`: `openai_compat` for any server that speaks the OpenAI chat API.
- `base_url`: for example `https://api.openai.com/v1` or `http://localhost:11434/v1`.
- `api_key`: optional bearer token for that backend.
- `upstream_model`: the model name the backend expects. Defaults to the entry key.
- `description`: shown to the router when `model` is `auto`. Write it so the router can tell the models apart.

### `llm.routing`
- `default_model`: used when routing fails or no model fits. Must be a configured model.
- `use_local_gguf_for_routing`: if `true` and the local model is enabled, the GGUF model picks the backend. Otherwise `auto` always uses `default_model`.

### `local_gguf`
- `enabled`: `true` or `false`. Default `false`.
- `model_path`: path to the `.gguf` file, relative to the project root.
- `description`: how the router sees this model.
- `n_ctx`: context window in tokens.
- `n_gpu_layers`: layers to offload to the GPU. `0` is CPU only. Use `-1` to offload all layers if you built with GPU support.
- `n_threads`: CPU threads. Leave `null` to let llama.cpp decide.
- `temperature`: sampling temperature. `0.0` is deterministic.

### `mcp_upstreams`
Each entry is an upstream MCP server:
- `transport`: `stdio` (the gateway starts the process) or `http` (the gateway connects to a running server).
- `command`, `args`, `env`: for `stdio`. The command to run and its arguments.
- `url`, `headers`: for `http`. The server URL and any headers to send.
- `enabled`: set `false` to skip without deleting the entry.

Tools from an upstream named `demo` appear to clients as `demo__<toolname>`.

---

## Local GGUF model

The local model is optional. The gateway runs without it.

1. Install the extra dependency. This compiles llama.cpp, which takes a few minutes:

   ```bash
   pip install -r requirements-local.txt
   ```

   For GPU acceleration, set `CMAKE_ARGS` first:
   - macOS (Metal): `CMAKE_ARGS="-DGGML_METAL=on" pip install -r requirements-local.txt`
   - NVIDIA (CUDA): `CMAKE_ARGS="-DGGML_CUDA=on" pip install -r requirements-local.txt`

   On Windows you need Visual Studio Build Tools with the C++ workload. If the build fails, check the llama-cpp-python installation notes for your platform.

2. Download a model into `models/`:

   ```bash
   mkdir -p models
   huggingface-cli download Qwen/Qwen2.5-1.5B-Instruct-GGUF \
     qwen2.5-1.5b-instruct-q4_k_m.gguf --local-dir models
   ```

   `huggingface-cli` comes from `pip install -U "huggingface_hub[cli]"`.

3. In `config.json`, set `"local_gguf": { "enabled": true, ... }` and check that `model_path` matches the file name.

4. Restart the gateway. The model appears as `local-gguf` in `/v1/models`.

If `enabled` is `true` but the file is missing, startup fails with `GGUF model not found`.

---

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `401 invalid or missing API key` | The header is missing, or `GATEWAY_API_KEY` is not set in the shell that started the server. |
| `ModuleNotFoundError: mcp` or `fastapi` | The venv is not active, or `pip install -r requirements.txt` was not run inside it. |
| `failed to connect upstream demo` in the log | `"command": "python"` points to a different Python. Change it to `.venv/bin/python` (or `.venv\\Scripts\\python.exe`). |
| `403 model not allowed` | The key's `models` list does not include that model. |
| `502 upstream error 401` | The backend's `api_key` is missing or wrong. Check the `.env` value. |
| `502 model error` with `auto` | Routing fell back to the default. Check that the default model is reachable. |
| `GGUF model not found` | `model_path` is wrong, or the file is not in `models/`. |
| `Address already in use` | Another process is on port 8080. Change `server.port`. |
| `"stream": true` returns 400 | Streaming is not implemented yet. Set `stream` to `false` or omit it. |

---

## Limitations

- No streaming responses (`"stream": true` returns 400).
- No rate limiting or per-key quotas.
- Only OpenAI-compatible providers and local GGUF are implemented. There is no native Anthropic or Gemini adapter yet.
- Audit writes are synchronous SQLite calls, which is fine at PoC volume.
- Per-caller tool filtering depends on the MCP SDK exposing request headers in the tool context. Test this again after upgrading `mcp`.
- Not hardened for internet exposure. Keep `server.host` at `127.0.0.1`.
