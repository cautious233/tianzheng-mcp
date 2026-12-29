"""MCP stdio entry point for the T20 V9 desktop worker."""
import json, logging, sys, asyncio
from typing import Any

import mcp.types as types
import addons
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server


logging.basicConfig(level=logging.INFO, format="%(asctime)s [T20 V9] %(message)s", stream=sys.stderr)
logger = logging.getLogger("tarch-mcp")

server = Server("tianzheng-mcp")

# ═══════════════════════════════════════════
# 工具清单
# ═══════════════════════════════════════════

@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return all_tools()


def all_tools() -> list[types.Tool]:
    tools = core_tools()
    for tool in tools:
        if tool.name in {"column_create", "column_create_grid"}:
            props = tool.inputSchema["properties"]
            for key in ("width", "depth", "height"):
                props[key].update(minimum=1, maximum=10000000)
            for key in ("bays", "depths"):
                if key in props:
                    props[key].update(minItems=1, maxItems=127, items=dict(addons.N, exclusiveMinimum=0.001))
            props["rotation_deg"] = dict(addons.N, minimum=-360, maximum=360, default=0,
                                         description="各柱截面绕自身中心逆时针旋转的角度，不旋转柱网。")
            tool.inputSchema["additionalProperties"] = False
            tool.description += " 直接创建天正矩形柱，无需种子。每批最多 256 根，任一柱心冲突则整批拒绝。"
        if tool.name == "beam_create":
            tool.inputSchema["properties"]["use_template"] = {"type":"boolean","default":False}
            tool.description += " 默认直接创建，use_template=true 使用旧版单梁模板。"
        if tool.name != "tarch_status":
            tool.inputSchema["properties"]["drawing"] = addons.DOC
        if tool.name in {"door_insert","window_insert"}:
            door = tool.name == "door_insert"
            tool.inputSchema["properties"].update(addons.OPTIONS if door else addons.MARKS)
            tool.inputSchema["additionalProperties"] = False
            tool.description += " 可直接写天正编号、显隐及纸面字高。"
            if door:
                tool.description += " 可指定门型与镜像，指定门型默认同步三维。两项门型参数均省略时沿用天正设置。"
        if tool.name in ("room_create", "room_detect"):
            tool.inputSchema["properties"]["allow_dialog"] = {"type":"boolean","default":False}
            if tool.name=="room_detect":
                tool.inputSchema["properties"].update(points=addons.array(addons.PT,1,32),
                                                      wall_handles=addons.array(addons.HANDLE,1,512))
            tool.description += " 默认走 TSpArea 原生房间命令。只有显式 allow_dialog=true 才允许用天正搜索房间对话框。已识别房间请用 read_rooms。"
    return tools + [types.Tool(name=k,description=v.desc,inputSchema=v.schema) for k,v in addons.TOOLS.items()]


def core_tools() -> list[types.Tool]:
    return [
        # ── 基础 ──
        types.Tool(name="tarch_status", description="检测天正建筑 T20 V9 是否加载", inputSchema={"type":"object","properties":{}}),
        types.Tool(name="eval_lisp", description="在当前图纸执行 AutoLISP", inputSchema={"type":"object","properties":{"code":{"type":"string","description":"LISP 代码"}},"required":["code"]}),

        # ── 墙体 ──
        types.Tool(name="wall_create", description="创建天正直墙，可连续多段",
            inputSchema={"type":"object","properties":{"points":{"type":"array","items":{"type":"array","items":{"type":"number"}},"description":"墙段端点列表 [[x1,y1],[x2,y2],...]"},"thickness":{"type":"number","default":240},"height":{"type":"number","default":3000},"left_offset":{"type":"number","default":120},"right_offset":{"type":"number","default":120}},"required":["points"]}),
        types.Tool(name="wall_create_rect", description="创建矩形墙体(一圈外墙)",
            inputSchema={"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"width":{"type":"number"},"depth":{"type":"number"},"thickness":{"type":"number","default":240},"height":{"type":"number","default":3000}},"required":["x","y","width","depth"]}),

        # ── 柱子 ──
        types.Tool(name="column_create", description="按中心点创建天正原生矩形柱，尺寸单位毫米",
            inputSchema={"type":"object","properties":{"cx":{"type":"number"},"cy":{"type":"number"},"width":{"type":"number","default":600},"depth":{"type":"number","default":600},"height":{"type":"number","default":3000}},"required":["cx","cy"]}),
        types.Tool(name="column_create_grid", description="在正交轴网的每个交点布置原生矩形柱，包含首末轴线",
            inputSchema={"type":"object","properties":{"origin_x":{"type":"number","default":0},"origin_y":{"type":"number","default":0},"bays":{"type":"array","items":{"type":"number"},"description":"开间列表"},"depths":{"type":"array","items":{"type":"number"},"description":"进深列表"},"width":{"type":"number","default":600},"depth":{"type":"number","default":600},"height":{"type":"number","default":3000}},"required":["bays","depths"]}),

        # ── 门窗 ──
        types.Tool(name="window_insert", description="在模型空间的天正直墙轴线上插入普通窗。wall_x 和 wall_y 是洞口中心对应的 WCS 墙轴坐标，单位毫米。返回门窗及宿主墙句柄。",
            inputSchema={"type":"object","properties":{"wall_x":{"type":"number"},"wall_y":{"type":"number"},"width":{"type":"number","default":1800},"height":{"type":"number","default":1500},"sill":{"type":"number","default":900}},"required":["wall_x","wall_y"]}),
        types.Tool(name="door_insert", description="在模型空间的天正直墙轴线上插入普通门。wall_x 和 wall_y 是洞口中心对应的 WCS 墙轴坐标，单位毫米。返回门窗及宿主墙句柄。",
            inputSchema={"type":"object","properties":{"wall_x":{"type":"number"},"wall_y":{"type":"number"},"width":{"type":"number","default":900},"height":{"type":"number","default":2100}},"required":["wall_x","wall_y"]}),

        # ── 轴网 ──
        types.Tool(name="axis_create", description="创建 DOTE 正交轴网及联动天正轴号。可选圆半径、端点至圆心距离、轴线外伸量，单位为模型毫米。",
            inputSchema=addons.schema(dict(origin_x=addons.N, origin_y=addons.N,
                bays=addons.array(addons.POS,1,127), depths=addons.array(addons.POS,1,127),
                radius=addons.POS, offset=addons.POS, extension={"type":"number","minimum":0},
                drawing=addons.DOC), ["bays","depths"])),

        # ── 楼梯 ──
        types.Tool(name="stair_create", description="创建天正原生楼梯。x/y 为原生插入基点；width 为单个梯段宽；length 为各跑水平踏面长度之和（不含平台）；steps 为总踢面数。所有长度单位毫米。",
            inputSchema={"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"width":{"type":"number","default":1200},"length":{"type":"number","default":5400},"floor_height":{"type":"number","default":3000},"steps":{"type":"integer","default":18},"type":{"type":"integer","default":1,"description":"0直跑/1双跑/2三跑"}},"required":["x","y"]}),

        # ── 楼板/梁 ──
        types.Tool(name="slab_create", description="以无自交的 WCS 多边形创建天正平板。elevation 为板顶标高，正厚度向下，单位毫米。",
            inputSchema={"type":"object","properties":{"points":{"type":"array","items":{"type":"array","items":{"type":"number"}}},"thickness":{"type":"number","default":120},"elevation":{"type":"number","default":0}},"required":["points"]}),
        types.Tool(name="beam_create", description="以 WCS 两端点创建等截面水平天正梁。top_elevation 为梁顶标高，单位毫米。",
            inputSchema={"type":"object","properties":{"x1":{"type":"number"},"y1":{"type":"number"},"x2":{"type":"number"},"y2":{"type":"number"},"width":{"type":"number","default":300},"depth":{"type":"number","default":700},"top_elevation":{"type":"number","default":2800}},"required":["x1","y1","x2","y2"]}),

        # ── 房间 ──
        types.Tool(name="room_detect", description="默认须传 drawing。按正交墙轴自动找点，或指定 wall_handles 范围或 points 室内点。会在图中创建缺失的原生房间，最多 32 间。", inputSchema={"type":"object","properties":{}}),
        types.Tool(name="room_create", description="通过 WCS 室内点识别闭合房间、设置原生房间名称并读回面积",
            inputSchema={"type":"object","properties":{"x":{"type":"number","description":"房间内任意一点"},"y":{"type":"number"},"name":{"type":"string","default":"房间"}},"required":["x","y","name"]}),

        # ── 标注 ──
        types.Tool(name="dimension_create", description="按顺序标注共线的 WCS 点，生成天正连续尺寸。offset 为向行进方向左侧的有符号距离，单位毫米",
            inputSchema={"type":"object","properties":{"points":{"type":"array","items":{"type":"array","items":{"type":"number"}},"description":"标注点"},"offset":{"type":"number","default":1000}},"required":["points"]}),
        types.Tool(name="text_create", description="创建可编辑的 CAD 单行文字，保留 WCS 小数坐标、中文和引号",
            inputSchema={"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"},"content":{"type":"string"},"height":{"type":"number","default":350}},"required":["x","y","content"]}),

        # ── 图层/视图 ──
        types.Tool(name="layer_create", description="创建或设置可用图层的 ACI 颜色并设为当前层。保留已锁定、冻结或关闭的图层。",
            inputSchema=addons.schema(dict(name=dict(addons.S,maxLength=255),
                color={"type":"integer","minimum":1,"maximum":255,"default":7}),["name"])),
        types.Tool(name="zoom_extents", description="缩放到全图", inputSchema={"type":"object","properties":{}}),
        types.Tool(name="list_entities", description="统计当前图中指定 DXF 类别的实体总数。可用逗号分隔多个类别。", inputSchema={"type":"object","properties":{"entity_type":{"type":"string","default":"TCH_WALL","description":"天正实体类型 e.g. TCH_WALL/TCH_COLUMN/TCH_TEXT"}}}),
    ]


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict[str, Any] | None) -> list[types.TextContent]:
    args = arguments or {}
    try:
        if name == "preview_natural_language":
            result = addons.result(addons.TOOLS[name].fn(**args))
        elif name == "build_plan" and args.get("dry_run", True) is not False:
            result = addons.batch(args, {t.name:t.inputSchema for t in all_tools()}, None)
        else:
            result = _dispatch(name, args)
        return [types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]
    except Exception as e:
        return [types.TextContent(type="text", text=json.dumps({"success":False,"error":str(e)}, ensure_ascii=False))]

def _dispatch(name: str, a: dict) -> dict:
    # The server only submits a typed job. Never create a hidden AutoCAD
    # process from a non-interactive SSH or service session.
    from bridge import desktop_call
    return desktop_call(name, a)
# ═══════════════════════════════════════════
# 启动
# ═══════════════════════════════════════════

async def main():
    options = InitializationOptions(server_name="tianzheng-mcp", server_version="1.5.0",
        capabilities=server.get_capabilities(notification_options=NotificationOptions(), experimental_capabilities={}))
    logger.info("Tianzheng T20 V9 MCP Server starting (stdio) ...")
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, options)

if __name__ == "__main__":
    from bridge import desktop_call
    _dispatch = desktop_call
    asyncio.run(main())
