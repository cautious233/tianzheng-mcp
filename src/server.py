"""天正 T30 MCP Server — T30 LISP API 建筑制图"""
import json, logging, sys, asyncio, os
from typing import Any

import mcp.types as types
import addons
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server

from utils import init_com, ensure_ready, lisp_eval, lisp_write_file, send_cmd, check_tarch, get_doc

logging.basicConfig(level=logging.INFO, format="%(asctime)s [T20 V9] %(message)s", stream=sys.stderr)
logger = logging.getLogger("tarch-mcp")

server = Server("tianzheng-mcp")

# T30 LISP 目录
T30_LISP = "C:/Tangent/TArchT30V1/Lisp"

# ═══════════════════════════════════════════
# 工具清单
# ═══════════════════════════════════════════

@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return all_tools()


def all_tools() -> list[types.Tool]:
    tools = core_tools()
    for tool in tools:
        if tool.name in ("room_create", "room_detect"):
            tool.inputSchema["properties"]["allow_dialog"] = {"type":"boolean","default":False}
            tool.inputSchema["properties"]["drawing"] = addons.DOC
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
        types.Tool(name="axis_create", description="创建带轴号的正交轴网。轴线为 DOTE 图层的 LINE；轴号为可编辑圆和文字",
            inputSchema={"type":"object","properties":{"origin_x":{"type":"number","default":0},"origin_y":{"type":"number","default":0},"bays":{"type":"array","items":{"type":"number"}},"depths":{"type":"array","items":{"type":"number"}}},"required":["bays","depths"]}),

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
        types.Tool(name="layer_create", description="创建图层", inputSchema={"type":"object","properties":{"name":{"type":"string"},"color":{"type":"integer","default":7}},"required":["name"]}),
        types.Tool(name="zoom_extents", description="缩放到全图", inputSchema={"type":"object","properties":{}}),
        types.Tool(name="list_entities", description="列出天正实体", inputSchema={"type":"object","properties":{"entity_type":{"type":"string","default":"TCH_WALL","description":"天正实体类型 e.g. TCH_WALL/TCH_COLUMN/TCH_TEXT"}}}),
    ]

# ═══════════════════════════════════════════
# T30 LISP 模板
# ═══════════════════════════════════════════

# T30 内部 LISP 函数 dwall (DWALL.lsp) — 程序化创建墙体
# 参数: start_pt end_pt thickness height left_offset right_offset
WALL_LISP = """
(setvar "OSMODE" 0)
(setq wp1 (list {x1:.1f} {y1:.1f} 0.0))
(setq wp2 (list {x2:.1f} {y2:.1f} 0.0))
(dwall wp1 wp2 {thick:.0f} {height:.0f} {left:.0f} {right:.0f})
"""

# 柱子用 TGColumn 命令
COLUMN_LISP = '(command "TGColumn" (list {cx:.1f} {cy:.1f}) "{w:.0f}" "{d:.0f}" "{h:.0f}")'

# 轴网用 -T71_TAxisGrid
AXIS_LISP = '(command "-T71_TAxisGrid" "{nb}" "{bays_str}" "{nd}" "{depths_str}" (list {ox:.0f} {oy:.0f}))'

# 门窗
WINDOW_LISP = '(command "TGInsertWindow" (list {wx:.1f} {wy:.1f}) "{w:.0f}" "{h:.0f}" "{s:.0f}")'
DOOR_LISP   = '(command "TGInsertDoor" (list {dx:.1f} {dy:.1f}) "{w:.0f}" "{h:.0f}")'

# 楼梯
STAIR_LISP = '(command "TStair" (list {x:.1f} {y:.1f}) "{width:.0f}" "{length:.0f}" "{steps}" "{type}")'

# 楼板
SLAB_LISP = '(command "TSlab" {pt_str} "{thick:.0f}" "{elev:.0f}")'

# 梁
BEAM_LISP = '(command "TBeam" (list {x1:.1f} {y1:.1f}) (list {x2:.1f} {y2:.1f}) "{w:.0f}" "{d:.0f}")'

# 房间
ROOM_LISP = '(command "TSpArea" (list {x:.1f} {y:.1f}) "{name}")'

# ═══════════════════════════════════════════
# 工具处理
# ═══════════════════════════════════════════

@server.call_tool()
async def handle_call_tool(name: str, arguments: dict[str, Any] | None) -> list[types.TextContent]:
    args = arguments or {}
    try:
        if name == "preview_natural_language":
            result = addons.result(addons.TOOLS[name].fn(**args))
        elif name == "build_plan" and args.get("dry_run"):
            result = addons.batch(args, {t.name:t.inputSchema for t in all_tools()}, None)
        else:
            result = _dispatch(name, args)
        return [types.TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]
    except Exception as e:
        return [types.TextContent(type="text", text=json.dumps({"success":False,"error":str(e)}, ensure_ascii=False))]

def _dispatch(name: str, a: dict) -> dict:
    if name == "tarch_status":
        return check_tarch()

    if name == "eval_lisp":
        r = lisp_eval(a["code"])
        return {"success": r is not None, "result": r}

    # ── 墙体 ──
    if name == "wall_create":
        pts = a["points"]; t = a.get("thickness",240); h = a.get("height",3000)
        L = a.get("left_offset",120); R = a.get("right_offset",120)
        for i in range(len(pts)-1):
            code = WALL_LISP.format(x1=pts[i][0],y1=pts[i][1],x2=pts[i+1][0],y2=pts[i+1][1],thick=t,height=h,left=L,right=R)
            lisp_eval(code, timeout=0.8)
        return {"success":True,"message":f"墙体 {len(pts)-1} 段已创建","segments":len(pts)-1}

    if name == "wall_create_rect":
        x,y,w,d = a["x"],a["y"],a["width"],a["depth"]; t=a.get("thickness",240); h=a.get("height",3000)
        corners = [(x,y),(x+w,y),(x+w,y+d),(x,y+d),(x,y)]
        for i in range(4):
            code = WALL_LISP.format(x1=corners[i][0],y1=corners[i][1],x2=corners[i+1][0],y2=corners[i+1][1],thick=t,height=h,left=120,right=120)
            lisp_eval(code, timeout=0.8)
        return {"success":True,"message":f"矩形外墙 {w}x{d} 已创建"}

    # ── 柱子 ──
    if name == "column_create":
        send_cmd(COLUMN_LISP.format(cx=a["cx"],cy=a["cy"],w=a.get("width",600),d=a.get("depth",600),h=a.get("height",3000)), timeout=1.5)
        return {"success":True,"message":"柱子已创建"}

    if name == "column_create_grid":
        ox,oy = a.get("origin_x",0),a.get("origin_y",0)
        bays,depths = a["bays"],a["depths"]
        w,d,h = a.get("width",600),a.get("depth",600),a.get("height",3000)
        count = 0; x = ox
        for b in bays:
            y = oy
            for dp in depths:
                send_cmd(COLUMN_LISP.format(cx=x+b/2,cy=y+dp/2,w=w,d=d,h=h), timeout=1.0)
                count += 1
                y += dp
            # last column at far end
            y = oy
            for dp in depths:
                send_cmd(COLUMN_LISP.format(cx=x+b,cy=y+dp,w=w,d=d,h=h), timeout=1.0)
                count += 1
                y += dp
            x += b
        return {"success":True,"message":f"柱子 {count} 根已创建","count":count}

    # ── 门窗 ──
    if name == "window_insert":
        send_cmd(WINDOW_LISP.format(wx=a["wall_x"],wy=a["wall_y"],w=a.get("width",1800),h=a.get("height",1500),s=a.get("sill",900)))
        return {"success":True,"message":"窗已插入"}

    if name == "door_insert":
        send_cmd(DOOR_LISP.format(dx=a["wall_x"],dy=a["wall_y"],w=a.get("width",900),h=a.get("height",2100)))
        return {"success":True,"message":"门已插入"}

    # ── 轴网 ──
    if name == "axis_create":
        ox,oy = a.get("origin_x",0),a.get("origin_y",0)
        bays,depths = a["bays"],a["depths"]
        bays_str = " ".join(str(b) for b in bays)
        depths_str = " ".join(str(d) for d in depths)
        send_cmd(AXIS_LISP.format(nb=len(bays),bays_str=bays_str,nd=len(depths),depths_str=depths_str,ox=ox,oy=oy), timeout=2.0)
        return {"success":True,"message":f"轴网 {len(bays)}x{len(depths)} 已创建"}

    # ── 楼梯 ──
    if name == "stair_create":
        send_cmd(STAIR_LISP.format(x=a["x"],y=a["y"],width=a.get("width",1200),length=a.get("length",5400),steps=a.get("steps",18),type=a.get("type",1)), timeout=2.0)
        return {"success":True,"message":"楼梯已创建"}

    # ── 楼板/梁 ──
    if name == "slab_create":
        pts = a["points"]
        pt_str = " ".join(f"(list {p[0]:.1f} {p[1]:.1f} 0.0)" for p in pts)
        send_cmd(SLAB_LISP.format(pt_str=pt_str,thick=a.get("thickness",120),elev=a.get("elevation",0)), timeout=1.5)
        return {"success":True,"message":"楼板已创建"}

    if name == "beam_create":
        send_cmd(BEAM_LISP.format(x1=a["x1"],y1=a["y1"],x2=a["x2"],y2=a["y2"],w=a.get("width",300),d=a.get("depth",700)), timeout=1.5)
        return {"success":True,"message":"梁已创建"}

    # ── 房间 ──
    if name == "room_create":
        send_cmd(ROOM_LISP.format(x=a["x"],y=a["y"],name=a.get("name","房间")), timeout=1.5)
        return {"success":True,"message":f"房间 '{a['name']}' 已创建"}

    # ── 标注 ──
    if name == "dimension_create":
        pts = a["points"]; offset = a.get("offset",1000)
        pt_str = " ".join(f"(list {p[0]:.1f} {p[1]:.1f} 0.0)" for p in pts)
        send_cmd(f'(command "TMultAxisDim" {pt_str} {offset:.0f})', timeout=2.0)
        return {"success":True,"message":f"尺寸标注 {len(pts)} 点已创建"}

    if name == "text_create":
        lisp = (f'(entmake (list (cons 0 "TEXT") (cons 8 "PUB_TEXT") '
                f'(cons 10 (list {a["x"]:.0f} {a["y"]:.0f} 0)) '
                f'(cons 40 {a.get("height",350)}) (cons 1 "{a["content"]}") (cons 7 "Standard")))')
        lisp_eval(lisp)
        return {"success":True,"message":f"文字 '{a['content']}' 已创建"}

    # ── 图层/视图 ──
    if name == "layer_create":
        send_cmd(f'(command "_.LAYER" "M" "{a["name"]}" "C" {a.get("color",7)} "" "")')
        return {"success":True,"message":f"图层 '{a['name']}' 已创建"}

    if name == "zoom_extents":
        send_cmd('_.ZOOM E')
        return {"success":True,"message":"缩放到全图"}

    if name == "list_entities":
        etype = a.get("entity_type","TCH_WALL")
        r = lisp_eval(f'(progn (setq ss (ssget "X" (list (cons 0 "{etype}")))) (if ss (itoa (sslength ss)) "0"))')
        count = int(r) if r and r.replace("-","").isdigit() else 0
        return {"success":True,"entity_type":etype,"count":count}

    return {"success":False,"error":f"Unknown tool: {name}"}

# ═══════════════════════════════════════════
# 启动
# ═══════════════════════════════════════════

async def main():
    options = InitializationOptions(server_name="tianzheng-mcp", server_version="1.2.1",
        capabilities=server.get_capabilities(notification_options=NotificationOptions(), experimental_capabilities={}))
    logger.info("Tianzheng T20 V9 MCP Server starting (stdio) ...")
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, options)

if __name__ == "__main__":
    from bridge import desktop_call
    _dispatch = desktop_call
    asyncio.run(main())
