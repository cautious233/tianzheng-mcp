"""Generate the Chinese tool reference from the actual stdio schemas."""
from pathlib import Path
import argparse
import json
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
import addons
import server

TITLE = dict(line.split() for line in """
tarch_status 天正会话与活动图
native_status 扩展版本与监听状态
zoom_extents 缩放到全图
eval_lisp 执行自定义表达式
list_entities 统计指定类别
entity_type_histogram 对象类型分布
list_tianzheng_entities 查找天正对象
inspect_entity 查看对象属性
list_block_entities 查看图块内容
measure_entity 投影估测尺寸
audit_drawing 检查门窗与楼梯
audit_links 检查轴号和车位关联
axis_create 创建带编号的轴网
create_custom_axis_grid 创建不带编号的轴网
number_axes 标注直轴与斜轴
axis_bind 绑定已有轴号
axis_update 调整轴线或改号
axis_links 查看两端轴号
sync_axes 对齐轴号和文字样式
renumber_axes 批量重排轴号
wall_create 连续直墙
wall_create_rect 矩形围墙
get_wall_width 读取两侧墙宽
set_wall_width 调整对称直墙
column_create 原生矩形柱
column_create_grid 按开间进深布柱
column_info 核对矩形柱截面
door_insert 插门并联动三维
window_insert 插窗并开洞
refresh_opening_width 回写洞口宽度
opening_schedule 门窗统计与查错
opening_update 原位调整洞口
list_door_styles 二维门型和三维模型
edit_opening_symbols 批改门型、方向和编号
room_detect 搜索并补建房间
room_create 按室内点建房间
read_rooms 读取房间面积
beam_create 水平等截面梁
slab_create 单轮廓楼板
stair_create 直跑、双跑和三跑楼梯
stair_display 调整三跑楼梯显示
step_create 室外台阶
ramp_create 坡道
balcony_create 阳台
native_text 天正单行文字
text_create 普通CAD单行文字
find_text 查找文字
edit_native_text 批改天正单行文字
dimension_create 天正连续尺寸
native_leader 天正引线
native_elevation 天正标高
native_index 天正索引
native_section 连续折线剖切符
read_section 读取剖切路径
edit_section 编辑折点和剖视方向
create_parking_spaces 沿线排车位
number_parking_spaces 车位居中编号
parking_links 查看车位关联
renumber_parking_spaces 批量重排车位编号
sync_parking 重新居中车位编号
layer_create 创建或切换图层
list_layers 图层清单
ensure_layers 批量配置图层
set_entity_layer 对象换层
scan_templates 查找可复制构件
clone_from_template 按中心复制构件
register_opening_template 登记门窗模板
list_opening_templates 查看门窗模板
preview_natural_language 预览中文指令
build_plan 预检并按步骤建图
list_plot_devices 查询打印机
list_plot_media 查询图幅和打印样式
export_pdf 单页出图
export_sheets 按窗口合订多页
""".strip().splitlines())


def mode(name):
    special = {"eval_lisp":"执行代码", "zoom_extents":"调整视图", "export_pdf":"直接导出",
               "register_opening_template":"写入登记表", "preview_natural_language":"仅解析",
               "build_plan":"先预检"}
    if name in special:
        return special[name]
    if name in addons.PREVIEWS:
        return "先预览"
    if name in {"list_entities","tarch_status"} or (name in addons.TOOLS and not addons.TOOLS[name].write):
        return "只读"
    return "直接写图"


def catalog():
    tools = {t.name:t for t in server.all_tools()}
    md = (ROOT/"README.md").read_text(encoding="utf8").split("## 工具目录",1)[1].split("### 操作边界",1)[0]
    rows = []
    for line in md.splitlines():
        if not line.startswith("| "):
            continue
        group = line.split("|")[1].strip()
        for name in re.findall(r"`([a-z0-9_]+)`",line):
            tool = tools[name]
            schema = tool.inputSchema
            req = list(schema.get("required",[]))
            if name == "room_detect":
                req.append("drawing")
            opt = [k for k in schema.get("properties",{}) if k not in req]
            rows.append(dict(group=group, name=name, title=TITLE[name], mode=mode(name),
                             description=tool.description.strip(), required=req, optional=opt,
                             batch=name in addons.BATCH, schema=schema))
    if {r["name"] for r in rows} != set(tools) or set(TITLE) != set(tools) or len(rows)!=len(tools):
        raise ValueError("README, title map and tools/list must contain identical unique names.")
    return rows


def markdown(rows):
    version = tomllib.loads((ROOT/"pyproject.toml").read_text(encoding="utf8"))["project"]["version"]
    lines = [f"# 天正 MCP {version} · {len(rows)} 项功能与参数", "",
             "[项目首页](README.md) · [实机验收](VALIDATION.md) · [调用示例](examples/WORKFLOWS.md)", "",
             "先用 `tarch_status` 获取活动图完整路径。建议每次指定 `drawing`。下表按默认无对话框路径列出顶层参数，嵌套条件、类型与取值以 MCP 的 `tools/list` 为准。`room_detect` 会补建房间，只查现状请用 `read_rooms`。","",
             "“先预览”需加 `apply=true` 才提交或导出。“先预检”的 `build_plan` 需加 `dry_run=false` 才执行，各步骤独立生效。可批量列表示能否作为 `build_plan` 的步骤。`eval_lisp` 可执行调用者提供的代码，使用前请核对内容。",""]
    def fields(names):
        return " · ".join(f"`{n}`" for n in names) or "—"
    for group in dict.fromkeys(r["group"] for r in rows):
        subset = [r for r in rows if r["group"]==group]
        lines.extend([f"## {group}（{len(subset)}）","",
                      "| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |",
                      "|---|---|---|---|---|:---:|"])
        for r in subset:
            desc = " ".join(r["description"].split()).replace("|","&#124;").replace("；","，")
            lines.append(f'| **{r["title"]}**<br>`{r["name"]}` | {desc} | {r["mode"]} | '
                         f'{fields(r["required"])} | {fields(r["optional"])} | {"是" if r["batch"] else "—"} |')
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json",action="store_true",help="Print the catalog instead of writing TOOLS.md")
    parser.add_argument("--check",action="store_true",help="Ensure the checked-in reference is current")
    opts = parser.parse_args()
    rows = catalog()
    target = ROOT/"TOOLS.md"
    if opts.json:
        print(json.dumps(rows,ensure_ascii=False))
    elif opts.check:
        if target.read_text(encoding="utf8")!=markdown(rows):
            raise SystemExit("Refresh TOOLS.md using scripts/catalog.py")
    else:
        target.write_text(markdown(rows),encoding="utf8",newline="\n")
