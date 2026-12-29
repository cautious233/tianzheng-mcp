"""Structured MCP extensions. Control stays in the desktop worker's COM thread."""
from dataclasses import dataclass
import json
from t20_arch_mcp import (acad_conn, axis_grid, inspect_deep, layers, measure, nl_parser,
                          opening_library, parking, plot_export, template_clone,
                          tianzheng_query, wall_width)

S = {"type": "string", "minLength": 1}
N = {"type": "number"}
POS = {"type": "number", "exclusiveMinimum": 0}
PT = {"type": "array", "items": N, "minItems": 2, "maxItems": 2}
HANDLE = {"type": "string", "pattern": "^(?!0+$)[0-9a-fA-F]{1,16}$"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 2000}
DOC = dict(S, description="必须与 tarch_status 返回的 full_name 一致")


def array(item, low=1, high=256):
    return {"type": "array", "items": item, "minItems": low, "maxItems": high}


def schema(props, required):
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


@dataclass
class Entry:
    desc: str
    schema: dict
    fn: object
    write: bool


TOOLS = {}


def add(name, desc, fn, required='', write=False, **fields):
    keys = required.split()
    if name != "preview_natural_language":
        fields["drawing"] = DOC
    if write:
        keys.append("drawing")
    TOOLS[name] = Entry(desc, schema(fields, keys), fn, write)


add("preview_natural_language", "仅解析中文天正指令，命令目录不等于已接入能力。不会执行。",
    lambda text: dict(nl_parser.parse(text).to_dict(), executed=False), 'text', text=S)
add("entity_type_histogram", "按对象类型统计模型空间", tianzheng_query.entity_type_histogram)
add("column_info", "按句柄批量读取原生矩形柱的柱心、四个角点、宽深、高度、旋转角和填充图层，核验柱截面。",
    None, "drawing handles", handles=array(HANDLE))
add("list_tianzheng_entities", "以天正类型或 COM 类名查对象及句柄", tianzheng_query.list_entities,
    'entity_type', entity_type=S, limit=LIMIT)
add("inspect_entity", "按句柄读取类、图层、包围盒、扩展信息", inspect_deep.inspect_entity,
    'handle', handle=HANDLE, xdata_apps=array(S))
add("list_block_entities", "查看块内部实体，按块名或参照句柄", inspect_deep.list_block_entities,
    handle=HANDLE, block_name=S, limit=LIMIT)
add("measure_entity", "沿墙向投影包围盒估测尺寸，不代表宿主关联", measure.measure_entity,
    'handle', handle=HANDLE, wall_dir=PT)
add("get_wall_width", "读取直墙左右宽及总厚", wall_width.get_wall_width, 'handle', handle=HANDLE)
add("set_wall_width", "对称直墙改总厚，回读左右宽，失败尝试回滚", wall_width.set_wall_width,
    'handle width', True, handle=HANDLE, width=POS)
add("refresh_opening_width", "复制门窗后原值回写并回读宽度，另用 audit_drawing 检查宿主",
    template_clone.refresh_opening_width, 'handle', True, handle=HANDLE)
add("list_layers", "读取图层、颜色、线型、线宽和打印状态", layers.list_layers)
add("ensure_layers", "按图层规格列表创建或更新，默认保留已有样式", lambda spec, fix_style=False:
    layers.ensure_layers(spec, fix_style), 'spec', True, spec=array({"type":"object","required":["name"]}),
    fix_style={"type":"boolean"})
add("set_entity_layer", "按句柄批量换图层", layers.set_entity_layer, 'handles layer', True,
    handles=array(HANDLE), layer=S, auto_create={"type":"boolean"})
add("scan_templates", "查当前图可复制的天正构件", template_clone.scan_templates)
add("clone_from_template", "按包围盒中心复制构件，门窗优先用 door_insert/window_insert",
    template_clone.clone_from_template, 'template_handle targets', True, template_handle=HANDLE,
    targets=array(schema(dict(x=N,y=N,layer=S), ["x","y"])), rotate_deg=N)
add("create_custom_axis_grid", "由开间进深创建 DOTE 轴线，轴号另标，不自动降级",
    axis_grid.create_axis_grid_geometry, "origin x_spacings y_spacings", True,
    origin=PT, x_spacings=array(POS), y_spacings=array(POS), extension={"type":"number","minimum":0})
add("create_parking_spaces", "按起终点调用天正车位命令，返回对象增量，非车位合规审核",
    parking.create_parking_spaces, "start_point end_point", True, start_point=PT, end_point=PT)
add("parking_links", "核对矩形车位、关联文字及居中状态。", None,
    "drawing handles", drawing=DOC, handles=array(HANDLE))
add("number_parking_spaces", "按给定顺序用天正文字标注矩形车位，编号居中并随车位移动。旧模板仅用于获取字高。",
    None, "handles", True, handles=array(HANDLE),template_handle=HANDLE, height=POS,
    prefix={"type":"string"},start={"type":"integer","minimum":0},digits={"type":"integer","minimum":1,"maximum":8})
add("list_plot_devices", "查询出图设备", plot_export.list_plot_devices)
add("export_pdf", "把模型空间全图打印为新的本地 PDF。默认临时打印配置、A3 满版、自动适配。use_layout=true 使用旧 COM 路径，修改当前布局打印参数，可能触发阅读器。",
    None, "path", True, path=S, config=S, media=S, plot_style={"type":"string"},
    use_layout={"type":"boolean","default":False})
add("audit_drawing", "核对模型空间内门窗双向宿主关系、楼梯级数与对象类型", None)
add("read_rooms", "读取已识别房间的名称、编号、面积、周长，不打开对话框", None)
add("native_text", "直接创建天正单行文字，默认纸面字高 3.5 mm。仅显式传模板时复制本图文字。", None,
    "point text", True, template_handle=HANDLE, point=PT, text=S, height=POS)
add("native_leader", "三点天正引线，起点、折点、尾点", None, "points text", True,
    points=array(PT,3,3), text=S, below={"type":"string"}, height=POS)
add("native_elevation", "天正标高，两点定位，标高文字按输入保留", None,
    "points text", True, points=array(PT,2,2), text=S, height=POS)
add("native_index", "天正索引，三点定位及上下栏编号", None,
    "points index sheet", True, points=array(PT,3,3), index=S, sheet=S, height=POS)
add("number_axes", "按方位给同向 DOTE 直轴线编号，斜轴用 start/end 按传入顺序编号。生成内置文字的天正轴号，随轴线移动及拉伸。offset 为端点到圆心的模型距离。旧模板参数可省略。",
    None, "handles side", True, handles=array(HANDLE,1,80), axis_template=HANDLE,
    text_template=dict(HANDLE, deprecated=True), side={"enum":["south","north","west","east","start","end"]},
    start={"type":"integer","minimum":1,"maximum":9999}, labels=array(S,1,80), offset=POS, radius=POS)
add("axis_links", "只读核对指定轴线、两端轴号、文字样式、圆心和对齐情况。不会修复或新增对象。",
    None, "drawing handles", drawing=DOC, handles=array(HANDLE))
add("axis_bind", "绑定已有天正单圆轴号，默认仅预览。分离文字用 text_handle。仅旧版 AXIS_TEXT 圆加居中 TEXT 传 cad_circle=true。apply=true 合并并移除指定独立文字，旧 CAD 圆同时替换成天正轴号。失败回滚。",
    None, "bindings", True,
    bindings=array(schema(dict(axis=HANDLE, bubble=HANDLE, endpoint={"enum":["start","end"]},
                               text_handle=HANDLE, cad_circle={"type":"boolean","default":False}),
                          ["axis","bubble","endpoint"]), 1, 80),
    apply={"type":"boolean","default":False})
TOOLS["axis_bind"].schema["properties"]["bindings"]["items"].update({
    "if":{"required":["cad_circle"],"properties":{"cad_circle":{"const":True}}},
    "then":{"required":["text_handle"]}})
add("sync_axes", "立即修复指定轴线已关联的轴号位置。传 text_style 可同时统一两端文字样式，只接受本图已有文字样式。省略时保留各自样式。",
    None, "handles", True, handles=array(HANDLE), text_style=dict(S,maxLength=255,pattern=r"\S"))
add("axis_update", "给出新端点修改 DOTE 直轴线，或用 label 同步修改两端已关联的轴号。端点顺序决定轴号归属。",
    None, "handle", True, handle=HANDLE, points=array(PT,2,2), label=S)
TOOLS["axis_update"].schema["anyOf"] = [{"required":["points"]}, {"required":["label"]}]
add("native_section", "按顺序指定 2–255 个 WCS 点（含首尾），生成一个连续天正剖切符。direction 为首段剖视侧点。传 handle 原位改折点、朝向和编号。仅显式 template_handle 走旧版同形复制。",
    None, "points direction text", True, points=array(PT,2,255), direction=PT, text=S,
    handle=HANDLE, template_handle=HANDLE, show_line={"type":"boolean"}, corner_labels={"type":"boolean"},
    height={"type":"number","exclusiveMinimum":0,"maximum":100})
TOOLS["native_section"].schema["not"] = {
    "required":["template_handle"],
    "anyOf":[{"required":[key]} for key in ("handle","show_line","height","corner_labels")]}
add("read_section", "只读回查天正剖切符每个折点、编号和两端剖视角（弧度）。",
    None, "drawing handle", drawing=DOC, handle=HANDLE)
add("native_status", "检查当前图纸的进程内扩展、轴号监听与实例注册状态。",
    None, "drawing", drawing=DOC)
add("step_create", "两点创建天正室外台阶，使用当前天正默认参数", None,
    "points", True, points=array(PT,2,2))
add("ramp_create", "按点插入天正坡道，使用当前天正默认参数", None,
    "point", True, point=PT)
add("balcony_create", "两点定义天正阳台基线，按天正当前默认进深创建一件", None, "points", True, points=array(PT,2,2))
add("register_opening_template", "按真实门窗的句柄及回读宽度登记本图模板", None,
    "handle kind", True, handle=HANDLE, kind={"enum":["door","window"]})
add("list_opening_templates", "列出本图登记的门窗宽度及句柄，使用前需核对实体", None)
add("stair_display", "设置三跑整梯的楼层表达、单侧扶手或上下箭头，读回参数", None,
    "handle", True, handle=HANDLE, level={"enum":["首层","中间层","最高层"]},
    handrail={"enum":["left","right","both","none"]}, arrows={"type":"boolean"})
source = schema(dict(step={"type":"integer","minimum":1,"maximum":79},
                     indices=dict(array({"type":"integer","minimum":0,"maximum":511},1,256),uniqueItems=True)),
                ["step"])
add("build_plan", "默认仅预检，明确 dry_run=false 才顺序执行。source.step 可引用前序创建的对象（步骤从 1 起，indices 从 0 起），compact=true 精简回执。首错停止，保留已完成项。",
    None, "steps", True, steps=array(schema({"tool":S,"args":{"type":"object"},"source":source},["tool","args"]),1,80),
    dry_run={"type":"boolean","default":True},compact={"type":"boolean","default":False})

APPLY = {"type":"boolean","default":False,"description":"默认只读预览。明确传 true 才应用。"}
PAGED = dict(skip={"type":"integer","minimum":0,"maximum":2147483647},
             limit={"type":"integer","minimum":1,"maximum":100,"default":50})
LABEL = dict(S, maxLength=32)
PAPER = dict(POS, maximum=100)
NATIVE_STRING = dict(S, maxLength=1024)
NUMBERING = dict(handles=array(HANDLE), labels=array(LABEL), expected=array(LABEL), apply=APPLY,
                 prefix={"type":"string","maxLength":24}, digits={"type":"integer","minimum":1,"maximum":8},
                 start={"type":"integer","minimum":1,"maximum":99999999})
add("renumber_axes", "按句柄顺序批量改两端轴号，保留原对象和关联。用 labels 指定，或按数字/跳过 I、O、Z 的字母生成。expected 可核对旧号。默认预览。",
    None, "handles", True, **NUMBERING, series={"enum":["numeric","letter"]})
add("renumber_parking_spaces", "按车位句柄顺序改已有编号并重新居中，保留天正文字句柄。可传 labels 或 prefix、start、digits。默认预览。",
    None, "handles", True, **NUMBERING)
add("sync_parking", "只修复指定矩形车位上已关联的文字位置。保留原编号。默认预览。",
    None, "handles", True, handles=array(HANDLE), apply=APPLY)
add("audit_links", "只读扫描模型空间 DOTE 轴线和 PKNG 车位的编号关联。默认只列问题，可分页取回全部句柄。不会自动绑定或删改。",
    None, "drawing", kind={"enum":["all","axes","parking"]}, include_ok={"type":"boolean"}, **PAGED)
add("find_text", "只读查找模型空间顶层天正单行文字和 CAD TEXT/MTEXT。可按包含文字、图层或插入点所在 WCS 矩形筛选。返回总数及下一页 skip。",
    None, "drawing", contains=NATIVE_STRING, layer=S, match_case={"type":"boolean"}, window=array(PT,2,2), **PAGED)
change = schema(dict(handle=HANDLE,expected=NATIVE_STRING,text=NATIVE_STRING,point=PT,height=PAPER),
                ["handle","expected"])
change["anyOf"] = [{"required":[field]} for field in ("text","point","height")]
add("edit_native_text", "按句柄批量修改天正单行文字、位置或纸面字高。expected 必须与原文完全一致，车位文字请用 renumber_parking_spaces。默认预览，应用时整批提交或回滚。",
    None,"changes",True,changes=array(change,1,80),apply=APPLY)
index = {"type":"integer","minimum":0,"maximum":509}
vertex_edit = {"oneOf":[
    schema(dict(op={"enum":["move","insert"]},index=index,point=PT),["op","index","point"]),
    schema(dict(op={"const":"remove"},index=index),["op","index"])]}
add("edit_section", "原位局部修改一个天正连续剖切。flip=true 反向剖视。按顺序 move/insert/remove，索引从 0 起，插入在指定下标前。省略的样式保留。默认预览。",
    None,"handle",True,handle=HANDLE,edits=array(vertex_edit,1,255),flip={"type":"boolean"},
    text=dict(S,maxLength=64),height=PAPER,show_line={"type":"boolean"},corner_labels={"type":"boolean"},apply=APPLY)
TOOLS["edit_section"].schema["anyOf"] = [
    {"required":[k]} for k in ("edits","text","height","show_line","corner_labels")
] + [{"required":["flip"],"properties":{"flip":{"const":True}}}]

MARK = {"type":"string","maxLength":64,"description":"天正原生门窗编号，空字符串清空。"}
DOOR_STYLE = {"enum":["single","double","single_60","double_60","single_half","double_half","rolling_center"],
              "description":"天正二维门库，依次为单扇全开、双扇全开、单／双扇60度、单／双扇半开、居中卷帘门。省略保留宿主样式。"}
MIRROR = {"enum":["wall","normal","both"],"description":"以门心为基点，wall 绕墙方向镜像，normal 绕墙法线镜像，both 两者都做。"}
MARKS = dict(mark=MARK,mark_visible={"type":"boolean"},mark_height=PAPER)
DOOR_MODEL = {"enum":["auto","panel","glass","half_glass","partition","glass_panel","rolling","keep"],
              "description":"指定门型时默认 auto 同步三维，可选夹板、玻璃、半玻璃、隔断、玻璃夹板、卷帘。keep 仅保留原三维。"}
OPTIONS = dict(**MARKS, door_style=DOOR_STYLE, door_model=DOOR_MODEL, mirror=MIRROR)
opening_symbol = schema(dict(handle=HANDLE,**OPTIONS,expected_mark=MARK,expected_symbol=dict(S,maxLength=255),
                             expected_model_symbol=dict(S,maxLength=255),
                             expected_flags={"type":"integer"},expected_angle_deg=N),["handle"])
opening_symbol["anyOf"] = [{"required":[field]} for field in OPTIONS if field != "door_model"] + [
    {"required":["door_model"],"properties":{"door_model":{"not":{"const":"keep"}}}}]
add("list_door_styles", "只读列出 7 种二维门型、11 个三维模型、默认配对以及本机门库和图内定义的核验结果。",
    None, "drawing")
add("edit_opening_symbols", "原位改天正门窗编号、显隐及纸面字高。改门型默认联动三维，可单独同步旧门、指定模型或镜像。用 expected_* 核对旧值。默认预览，整批提交或回滚。",
    None,"openings",True,openings=array(opening_symbol,1,80),apply=APPLY)
add("opening_schedule", "只读汇总天正门窗编号、二维门型、三维模型、洞口尺寸和面积，检查平面与三维不符、同号不同规格、越界、重叠和宿主。可按范围、类别、编号或句柄筛选。汇总不受分页影响。",
    None, "drawing", handles=array(HANDLE), kind={"enum":["door","window","all"]}, window=array(PT,2,2), mark=MARK,
    summary_only={"type":"boolean"}, **PAGED)
dimensions = dict(width=POS,height=POS,sill={"type":"number","minimum":0})
add("opening_update", "原位修改单个天正直墙门窗的洞宽、洞高或窗台高。校验相邻洞口、墙高和双向宿主。expected 可核对原尺寸，默认预览。",
    None, "handle", True, handle=HANDLE, apply=APPLY, expected=dict(schema(dimensions,[]),minProperties=1),
    **dimensions)
TOOLS["opening_update"].schema["anyOf"] = [{"required":[k]} for k in dimensions]

PREVIEWS = {"axis_bind","renumber_axes","renumber_parking_spaces","sync_parking","edit_native_text","edit_section",
            "opening_update","edit_opening_symbols","export_sheets"}
sheet = schema(dict(window=array(PT,2,2),media=S,scale=dict(POS, maximum=1e7)), ["window","media"])
add("list_plot_media", "只读列出本机 DWG To PDF.pc3 支持的标准纸张名及打印样式表。",
    None, "drawing")
add("export_sheets", "模型空间按 WCS 窗口顺序出一份多页 PDF，不改布局。每页指定 media 与 window，可指定 scale 比例分母，省略自动适配。默认只预检，apply=true 出图，禁止覆盖文件。",
    None, "path sheets", True, path=S, sheets=array(sheet,1,24), plot_style={"type":"string"}, apply=APPLY)


def check_target(doc, expected, writable=True):
    if str(doc.FullName).casefold() != expected.casefold():
        raise ValueError("Active document differs from drawing. Read tarch_status again.")
    if writable and (doc.ReadOnly or doc.GetVariable("TILEMODE") != 1):
        raise ValueError("Open a writable model-space drawing.")


def result(value):
    if not isinstance(value, dict):
        return {"success":True, "items":value}
    return {"success":bool(value.get("ok", not value.get("error"))), **value}


def invoke(name, args, app, doc):
    entry = TOOLS[name]
    data = dict(args)
    json.dumps(data, allow_nan=False)
    if name in PREVIEWS and ("drawing" not in data or type(data.get("apply", False)) is not bool):
        raise ValueError("Expected drawing and an optional boolean apply.")
    write = entry.write and (name not in PREVIEWS or data.get("apply") is True)
    if write:
        check_target(doc, data.pop("drawing"))
    elif "drawing" in data and str(doc.FullName).casefold() != data.pop("drawing").casefold():
        raise ValueError("Active document differs from drawing.")
    with acad_conn.bind(app, doc, write):
        if entry.fn:
            if name == "create_parking_spaces":
                before = doc.ModelSpace.Count
            response = result(entry.fn(**data))
            if name == "create_parking_spaces":
                created = [doc.ModelSpace.Item(i) for i in range(before,doc.ModelSpace.Count)]
                response["outlines"] = [o.Handle for o in created if o.ObjectName=="AcDbPolyline"
                                        and o.Closed and o.Layer.upper().startswith("PKNG")]
                response["success"] = response["ok"] = bool(response["success"] and response["outlines"])

            if name == "scan_templates":
                response.pop("hint",None)
            return response
        if name in {"opening_schedule","opening_update"}:
            from opening_tools import opening_schedule, opening_update
            return (opening_schedule if name == "opening_schedule" else opening_update)(doc, **data)
        if name == "list_opening_templates":
            return result(opening_library.entries(doc.FullName))
        if name == "register_opening_template":
            obj = doc.HandleToObject(data["handle"])
            if obj.OwnerID != doc.ModelSpace.ObjectID or obj.ObjectName != "TDbOpening":
                raise ValueError("Expected a model-space opening.")
            return result(opening_library.register(obj.Handle, float(obj.Width), data["kind"],
                                                   document=doc.FullName))
        if name in {"list_plot_media","list_door_styles","edit_opening_symbols","column_info"}:
            import native_bridge
            return native_bridge.call(doc, name, **data)
        if name == "export_sheets":
            from sheet_export import sheets
            return sheets(doc, **data)
        if name == "export_pdf":
            if data.get("config","DWG To PDF.pc3").casefold() != "dwg to pdf.pc3":
                raise ValueError("Only DWG To PDF.pc3 is allowed.")
            if not data.pop("use_layout", False):
                from sheet_export import sheets
                media = data.get("media","ISO_full_bleed_A3_(420.00_x_297.00_MM)")
                info = sheets(doc, data["path"], [{"media":media}], apply=True,
                              plot_style=data.get("plot_style","monochrome.ctb"))
                return dict(info, config=info["device"], plot_type="extents", media=media,
                            document=doc.Name, layout=doc.ActiveLayout.Name, ok=True)
            if not plot_export.DEFAULT_CONFIG in plot_export.list_plot_devices()["configs"]:
                raise ValueError("DWG To PDF.pc3 unavailable.")
            from sheet_export import output_path
            output_path(data["path"])
            info = plot_export.export_pdf(**data, overwrite=False)
            if info.get("magic") != "%PDF-":
                raise RuntimeError("Unexpected PDF signature.")
            return result(info)
        from native_ops import run
        return run(doc, name, data)


BATCH = {"axis_create","number_axes","axis_update","sync_axes","wall_create","wall_create_rect","door_insert","window_insert","column_create",
         "column_create_grid","dimension_create","stair_create","slab_create","beam_create",
         "native_leader","native_elevation","native_text","native_index","native_section",
         "stair_display","set_wall_width","ensure_layers","set_entity_layer","balcony_create","step_create",
         "ramp_create","create_parking_spaces","number_parking_spaces","create_custom_axis_grid",
         "clone_from_template","refresh_opening_width"}


def batch(data, schemas, execute):
    import jsonschema
    from plan_refs import materialize, summarize
    # Reject non-JSON floats before any command reaches AutoCAD.
    json.dumps(data,allow_nan=False)
    jsonschema.validate(data, TOOLS["build_plan"].schema)
    steps = data["steps"]
    def prepare(i, done=None):
        step = steps[i]
        name = step["tool"]
        args = materialize(step, steps[:i], done)
        if name not in BATCH or "drawing" in args:
            raise ValueError(f"Disallowed tool or target override in step {i+1}: {name}")
        if name in TOOLS:
            args["drawing"] = data["drawing"]
        spec = dict(schemas[name], additionalProperties=False)
        jsonschema.validate(args, spec)
        if name in {"column_create", "column_create_grid"}:
            from plan_geometry import column_request
            column_request(name, args)
        if name == "door_insert":
            from t20_openings import validate_door_model
            validate_door_model(args)
        if name in {"door_insert", "window_insert"} and "mark" in args:
            from t20_openings import validate_mark
            validate_mark(args["mark"])
        return name, args
    prepared = [prepare(i) for i in range(len(steps))]
    if data.get("dry_run", True) is not False:
        return dict(success=True, dry_run=True, checked=len(prepared),completed=[])
    done = []
    def receipt():
        return summarize(done) if data.get("compact") else done
    for i,(name,args) in enumerate(prepared):
        try:
            if "source" in steps[i]:
                name, args = prepare(i, done)
            outcome = execute(name,args)
        except Exception as err:
            outcome = dict(success=False,error=str(err))
        if not outcome.get("success"):
            return dict(success=False, failed_step=i+1, tool=name, detail=outcome,
                        completed=receipt(), message="Batch stopped. Check the failed step before retrying.")
        done.append(dict(tool=name,result=outcome))
    return dict(success=True,completed=receipt())
