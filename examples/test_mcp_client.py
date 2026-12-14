import asyncio

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    headers = {"Authorization": "Bearer dev-secret"}
    async with streamablehttp_client("http://127.0.0.1:8080/mcp", headers=headers) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            print([t.name for t in (await s.list_tools()).tools])  # demo__add, demo__word_count
            res = await s.call_tool("demo__add", {"a": 2, "b": 3})
            print(res.content)


asyncio.run(main())
