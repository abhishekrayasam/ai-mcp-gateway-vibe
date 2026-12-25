# AI and MCP Gateway

## 1. Project Name & One-Line Pitch
**AI and MCP Gateway** is a local proof-of-concept service that centralizes OpenAI-compatible model routing and MCP tool forwarding while applying API-key model/tool permissions and SQLite audit logging.

## 2. Core Architecture & Components
- Server entry point: `main.py`
- FastAPI routes and audit database: `gateway/app.py`
- API-key authentication and wildcard patterns: `gateway/auth.py`
- Model configuration and environment substitution: `gateway/config.py`
- OpenAI-compatible routing and local GGUF routing: `gateway/llm.py`, `gateway/local_gguf.py`
- MCP upstream discovery and namespacing: `gateway/mcp_aggregator.py`
- Configuration: `config.json`, `.env.example`
- Demo MCP server/client: `examples/demo_mcp_server.py`, `examples/test_mcp_client.py`

```mermaid
flowchart LR
  Caller -->|Bearer or X-API-Key| Gateway[FastAPI Gateway]
  Gateway --> Route[Model Router]
  Route --> Cloud[OpenAI-Compatible APIs]
  Route --> Ollama[Local Ollama HTTP]
  Route --> GGUF[Optional llama.cpp]
  Gateway --> MCP[MCP Aggregator]
  MCP --> Tools[Namespaced MCP Upstreams]
  Gateway --> Audit[(SQLite audit.db)]
```

## 3. Security Controls & Threat Model
Client API keys are checked for model and namespaced-tool allowlists. Wildcards are supported in `gateway/auth.py`/`config.json`. MCP calls and LLM calls are written to a synchronous SQLite audit log. Threats addressed: unauthorized model/tool use and cross-tool access through namespaced permissions. No prompt-injection scanner, output DLP, replay protection, rate limiting, or end-to-end tenancy is implemented.

## 4. Working Demo / Run Steps
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python main.py
```
Check `GET /healthz`, `GET /v1/models`, and send a chat completion as shown in `README.md`. In another terminal run `python examples/test_mcp_client.py`; expected namespaced tools are `demo__add` and `demo__word_count`.

## 5. Design Trade-offs, Gaps & Limitations
This is explicitly a local development PoC. It has no streaming, quotas, rate limiting, multi-tenancy, or internet-hardening; its README lists these under limitations. SQLite audit writes are synchronous. Optional GGUF support uses `llama-cpp-python`. Per-caller tool filtering depends on MCP SDK header context and is not proven at scale.

## 6. Enterprise Roadmap
Add service identity and workload federation, per-tenant policy, fine-grained dynamic tool authorization, rate/quota controls, DLP for prompts/responses, streaming-safe controls, centralized secret/KMS management, distributed audit with immutability, HA storage, and production MCP transport validation.

## 7. Resume-Ready Bullets
- Built a FastAPI gateway that routes OpenAI-compatible and local GGUF model calls while enforcing per-key model permissions.
- Added a namespaced MCP aggregator with per-caller tool allowlists and SQLite audit recording for LLM and tool calls.
- Documented a proof-of-concept architecture and identified the gaps required for enterprise isolation, DLP, and scale.
