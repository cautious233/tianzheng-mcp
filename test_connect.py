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
        assert len(names) == len(tools.tools) == 74
        assert {"list_door_styles","edit_opening_symbols","column_info"} <= names
        assert {"number_axes", "tarch_status", "room_detect", "stair_create", "beam_create", "slab_create"} <= names
        assert {"renumber_axes", "renumber_parking_spaces", "sync_parking", "audit_links", "edit_section",
                "opening_schedule", "opening_update", "find_text", "edit_native_text", "list_plot_media",
                "export_sheets"} <= names
        assert {"native_section","native_leader","audit_drawing","set_wall_width","build_plan","read_rooms"} <= names
        assert {"axis_update", "axis_bind", "axis_links", "sync_axes", "read_section", "native_status", "parking_links"} <= names
        assert not any(x.startswith("gui_") for x in names)
        preview = await session.call_tool("preview_natural_language", {"text":"画楼板 0,0 8000,0 8000,6000 0,6000，板厚 120"})
        assert json.loads(preview.content[0].text)["intent"] == "draw_slab"
        spec = {"drawing":"check.dwg","dry_run":True,"steps":[{"tool":"wall_create","args":{"points":[[0,0],[4000,0]]}}]}
        plan = await session.call_tool("build_plan", spec)
        assert json.loads(plan.content[0].text)["checked"] == 1
        reply = await session.call_tool("tarch_status", {})
        status = json.loads(reply.content[0].text)
        if reply.isError or not isinstance(status.get("tarch_loaded"), bool):
            raise RuntimeError(status)
        print(info.serverInfo.version, len(names), json.dumps(status, ensure_ascii=True))


if __name__ == "__main__":
    asyncio.run(check())
