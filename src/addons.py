"""Structured MCP extensions. Control stays in the desktop worker's COM thread."""
from dataclasses import dataclass
import json
from pathlib import Path
from t20_arch_mcp import (acad_conn, axis_grid, inspect_deep, layers, measure, nl_parser,
                          opening_library, parking, plot_export, template_clone,
                          tianzheng_query, wall_width)

S = {"type": "string", "minLength": 1}
N = {"type": "number"}
POS = {"type": "number", "exclusiveMinimum": 0}
PT = {"type": "array", "items": N, "minItems": 2, "maxItems": 2}
HANDLE = {"type": "string", "pattern": "^[0-9a-fA-F]{1,16}$"}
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
    if write:
        fields["drawing"] = DOC
        keys.append("drawing")
    TOOLS[name] = Entry(desc, schema(fields, keys), fn, write)


add("preview_natural_language", "仅解析中文天正指令，命令目录不等于已接入能力。不会执行。",
    lambda text: dict(nl_parser.parse(text).to_dict(), executed=False), 'text', text=S)
add("entity_type_histogram", "按对象类型统计模型空间", tianzheng_query.entity_type_histogram)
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
add("number_parking_spaces", "按给定顺序以本图天正文字模板给矩形车位居中编号，独立文字无动态关联",
    None, "handles template_handle", True, handles=array(HANDLE),template_handle=HANDLE,
    prefix={"type":"string"},start={"type":"integer","minimum":0},digits={"type":"integer","minimum":1,"maximum":8})
add("list_plot_devices", "查询出图设备", plot_export.list_plot_devices)
add("export_pdf", "当前布局输出到新的本地 PDF 文件，会修改该布局打印参数", None,
    "path", True, path=S, config=S, media=S, plot_style=S)
add("audit_drawing", "核对模型空间内门窗双向宿主关系、楼梯级数与对象类型", None)
add("read_rooms", "读取已识别房间的名称、编号、面积、周长，不打开对话框", None)
add("native_text", "复制本图已有天正单行文字，设置插入点、内容、可选纸面字高", None,
    "template_handle point text", True, template_handle=HANDLE, point=PT, text=S, height=POS)
add("native_leader", "三点天正引线，起点、折点、尾点", None, "points text", True,
    points=array(PT,3,3), text=S, below={"type":"string"}, height=POS)
add("native_elevation", "天正标高，两点定位，标高文字按输入保留", None,
    "points text", True, points=array(PT,2,2), text=S, height=POS)
add("native_index", "天正索引，三点定位及上下栏编号", None,
    "points index sheet", True, points=array(PT,3,3), index=S, sheet=S, height=POS)
add("number_axes","对同方向 DOTE 轴线批量编号。用引线向上的天正轴号和水平天正文字作模板，两个独立对象，不联动。",
    None,"handles axis_template text_template side",True,handles=array(HANDLE,1,80),
    axis_template=HANDLE,text_template=HANDLE,side={"enum":["south","north","west","east"]},
    start={"type":"integer","minimum":1,"maximum":9999},labels=array(S,1,80),offset=POS)
add("native_section", "天正剖切符。两点直剖，折剖可给同形 template_handle，未给模板时依赖连续模式。direction 指定剖视侧点", None,
    "points direction text", True, points=array(PT,2,64), direction=PT, text=S, template_handle=HANDLE)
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
add("build_plan", "单次调用，按顺序执行构件和标注。先整体校验参数，首错停止并列出已完成项，不自动回滚整批。",
    None, "steps", True, steps=array(schema({"tool":S,"args":{"type":"object"}},["tool","args"]),1,80),
    dry_run={"type":"boolean"})


def check_target(doc, expected):
    if str(doc.FullName).casefold() != expected.casefold():
        raise ValueError("Active document differs from drawing. Read tarch_status again.")
    if doc.ReadOnly or doc.GetVariable("TILEMODE") != 1:
        raise ValueError("Open a writable model-space drawing.")


def result(value):
    if not isinstance(value, dict):
        return {"success":True, "items":value}
    return {"success":bool(value.get("ok", not value.get("error"))), **value}


def invoke(name, args, app, doc):
    entry = TOOLS[name]
    data = dict(args)
    json.dumps(data, allow_nan=False)
    if entry.write:
        check_target(doc, data.pop("drawing"))
    with acad_conn.bind(app, doc, entry.write):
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
        if name == "list_opening_templates":
            return result(opening_library.entries(doc.FullName))
        if name == "register_opening_template":
            obj = doc.HandleToObject(data["handle"])
            if obj.OwnerID != doc.ModelSpace.ObjectID or obj.ObjectName != "TDbOpening":
                raise ValueError("Expected a model-space opening.")
            return result(opening_library.register(obj.Handle, float(obj.Width), data["kind"],
                                                   document=doc.FullName))
        if name == "export_pdf":
            if data.get("config","DWG To PDF.pc3").casefold() != "dwg to pdf.pc3":
                raise ValueError("Only DWG To PDF.pc3 is allowed.")
            if not plot_export.DEFAULT_CONFIG in plot_export.list_plot_devices()["configs"]:
                raise ValueError("DWG To PDF.pc3 unavailable.")
            dest = Path(data["path"])
            if not dest.is_absolute() or dest.drive.startswith(chr(92)) or dest.suffix.lower() != ".pdf" or dest.exists():
                raise ValueError("Specify a new local absolute PDF path.")
            info = plot_export.export_pdf(**data, overwrite=False)
            info["success"] = info["magic"] == "%PDF-"
            return info
        from native_ops import run
        return run(doc, name, data)


BATCH = {"number_axes","wall_create","wall_create_rect","door_insert","window_insert","column_create",
         "column_create_grid","dimension_create","stair_create","slab_create","beam_create",
         "native_leader","native_elevation","native_text","native_index","native_section",
         "stair_display","set_wall_width","ensure_layers","set_entity_layer","balcony_create","step_create",
         "ramp_create","create_parking_spaces","number_parking_spaces","create_custom_axis_grid",
         "clone_from_template","refresh_opening_width"}


def batch(data, schemas, execute):
    import jsonschema
    # Reject non-JSON floats before any command reaches AutoCAD.
    json.dumps(data,allow_nan=False)
    jsonschema.validate(data, TOOLS["build_plan"].schema)
    prepared = []
    for i, step in enumerate(data["steps"]):
        name, args = step["tool"], dict(step["args"])
        if name not in BATCH or "drawing" in args:
            raise ValueError(f"Disallowed tool or target override in step {i+1}: {name}")
        if name in TOOLS:
            args["drawing"] = data["drawing"]
        spec = dict(schemas[name], additionalProperties=False)
        jsonschema.validate(args, spec)
        prepared.append((name,args))
    if data.get("dry_run"):
        return dict(success=True, dry_run=True, checked=len(prepared),completed=[])
    done = []
    for i,(name,args) in enumerate(prepared):
        try:
            outcome = execute(name,args)
        except Exception as err:
            outcome = dict(success=False,error=str(err))
        if not outcome.get("success"):
            return dict(success=False, failed_step=i+1, tool=name, detail=outcome,
                        completed=done, message="Batch stopped. Check the failed step before retrying.")
        done.append(dict(tool=name,result=outcome))
    return dict(success=True,completed=done)
