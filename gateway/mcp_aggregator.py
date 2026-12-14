import logging
import os
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client

from .config import UpstreamMCP

log = logging.getLogger("gateway.mcp")
SEP = "__"  # namespace separator; "__" keeps names valid for strict clients


class MCPAggregator:
    """Connects to upstream MCP servers and exposes their tools under
    namespaced names such as demo__add."""

    def __init__(self, upstreams: dict[str, UpstreamMCP]):
        self.upstreams = {n: c for n, c in upstreams.items() if c.enabled}
        self.sessions: dict[str, ClientSession] = {}
        self.tools: dict[str, types.Tool] = {}
        self.routes: dict[str, tuple[str, str]] = {}
        self._stack = AsyncExitStack()

    async def start(self) -> None:
        for name, cfg in self.upstreams.items():
            try:
                if cfg.transport == "stdio":
                    params = StdioServerParameters(
                        command=cfg.command, args=cfg.args,
                        env={**os.environ, **cfg.env},
                    )
                    read, write = await self._stack.enter_async_context(stdio_client(params))
                else:
                    read, write, _ = await self._stack.enter_async_context(
                        streamablehttp_client(cfg.url, headers=cfg.headers))

                session = await self._stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                listed = await session.list_tools()
                for t in listed.tools:
                    ns = f"{name}{SEP}{t.name}"
                    self.tools[ns] = types.Tool(
                        name=ns,
                        description=f"[{name}] {t.description or ''}",
                        inputSchema=t.inputSchema,
                    )
                    self.routes[ns] = (name, t.name)
                self.sessions[name] = session
                log.info("upstream %s connected with %d tools", name, len(listed.tools))
            except Exception:
                log.exception("failed to connect upstream %s; skipping", name)

    async def stop(self) -> None:
        await self._stack.aclose()

    async def call(self, ns: str, arguments: dict | None):
        server, tool = self.routes[ns]
        return await self.sessions[server].call_tool(tool, arguments or {})
