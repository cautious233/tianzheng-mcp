"""Read-only smoke test of the same stdio and desktop bridge used by MCP clients."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    bridge = Path(__file__).resolve().parent / "src" / "bridge.py"
    params = StdioServerParameters(command=sys.executable, args=[str(bridge)])
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        info = await session.initialize()
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        assert len(names) == 19 and {"tarch_status", "room_detect", "stair_create", "beam_create", "slab_create"} <= names
        reply = await session.call_tool("tarch_status", {})
        status = json.loads(reply.content[0].text)
        if reply.isError or not isinstance(status.get("tarch_loaded"), bool):
            raise RuntimeError(status)
        print(info.serverInfo.version, len(names), json.dumps(status, ensure_ascii=True))


if __name__ == "__main__":
    asyncio.run(check())
