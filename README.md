# 天正建筑 T20 V9 MCP

在 Windows 登录桌面上，通过 MCP 驱动已打开的天正建筑 T20 V9。支持从同一台电脑调用，也支持从另一台电脑通过已有的 SSH 连接使用。墙、柱、门窗、楼梯、房间、梁和楼板可在天正中继续编辑。

本项目是 [fanbingqian/tianzheng-mcp](https://github.com/fanbingqian/tianzheng-mcp) 的 MIT 许可分支。v1.1.0 基于上游提交 `4388e16`，适配中文天正建筑 T20 V9 和 AutoCAD 2024（64 位）。其他天正版本及其他 AutoCAD 宿主尚待验证。

## 1.2.1 · 53 个 MCP 工具

保留原有 19 个工具名，新增 34 个接口。通过 MCP stdio 传入结构化参数，在登录桌面上用 COM、AutoLISP 和天正命令执行。默认不接管键盘鼠标，不依赖截屏识别。仅在显式选择旧版房间搜索对话框时使用窗口控制。选用的 Yzm889 模块、修改和 MIT 许可见 [第三方说明](THIRD_PARTY.md)。本版可直接使用解压后的源码目录。安装时请确认目录中包含 `src/addons.py` 和两个 DWG 模板。

| 操作 | 新工具 |
|---|---|
| 查图和校核 | `entity_type_histogram`、`list_tianzheng_entities`、`inspect_entity`、`list_block_entities`、`measure_entity`、`audit_drawing`、`read_rooms` |
| 墙与门窗 | `get_wall_width`、`set_wall_width`、`refresh_opening_width` |
| 图层和轴线 | `list_layers`、`ensure_layers`、`set_entity_layer`、`create_custom_axis_grid`、`number_axes` |
| 模板 | `scan_templates`、`clone_from_template`、`register_opening_template`、`list_opening_templates` |
| 天正标注 | `native_text`、`native_leader`、`native_elevation`、`native_index`、`native_section` |
| 构件 | `stair_display`、`step_create`、`ramp_create`、`balcony_create` |
| 车位 | `create_parking_spaces`、`number_parking_spaces` |
| 出图及批量 | `list_plot_devices`、`export_pdf`、`preview_natural_language`、`build_plan` |

### 1.2.1 纯命令工作流

调用 `tarch_status` 获取 `sessions`，选用目标活动图的 `full_name` 作为 `drawing`。下表中的句柄都是示意值，需要从本图查询。使用 `list_tianzheng_entities` 和 `inspect_entity` 确认对象。优先在图纸副本上执行。

| 任务 | 传参和结果 |
|---|---|
| 自动找房间 | `room_detect` 传 `drawing`，可用 `wall_handles` 限制参与找点的直墙。默认从同一平面 Z=0 的正交墙轴寻找闭合区，调用天正 `TSpOutline` 和 `TSpArea` 核对轮廓并创建缺失的原生房间。门窗洞口按宿主墙处理。 |
| 指定房间 | 斜墙、弧墙、错层或轴线断开时，改传 `points` 室内点，与 `wall_handles` 二选一。单次最多 32 点。新墙交接会先重生成。对视图之外或全图比例过小的点，命令会临时缩放并恢复原视图中心和高度，需要无扭转的平面视图。若轮廓仍无法生成，核对视图范围、交接和室内点。候选点落在柱、内岛或墙上时要重选。已有房间按轮廓内的标注点匹配，重复点去重。只读用 `read_rooms`，命名用 `room_create`。 |
| 自动轴号 | 把同一方向 DOTE 直线的 `handles` 传给 `number_axes`。指定向上出引线的单圆 `axis_template` 和水平 `text_template`。南北侧按 X 从小到大编数字，东西侧按 Y 从小到大编字母，可传 `labels` 覆盖。天正轴号圈与天正文字独立，移动轴线时不会跟随。 |
| 连续折剖 | `native_section` 传 `template_handle`、`points`、`direction` 和 `text`。模板须为同形同向的原生连续剖切符，可整体平移、旋转和等比缩放。会核对单个对象的全部折点及首段剖视侧。任意改变各段比例仍需宿主连续模式。 |
| 多实例 | 同时查询 COM 应用和已注册 DWG。多个可连接实例时，仅支持带目标路径并能唯一匹配的接口。不会替用户切图。`unregistered_pids` 表示已加载天正内核但本次未取得 COM 的进程，不能据此宣称已接管。先保存工作，核对登录桌面和运行权限。 |

三个独立的工具调用示例，`drawing` 应替换成当前活动图的完整路径。

```json
[
  {"name":"room_detect","arguments":{"drawing":"C:\\CAD\\sample.dwg","points":[[3000,2000],[9000,2000]]}},
  {"name":"number_axes","arguments":{"drawing":"C:\\CAD\\sample.dwg","handles":["A1","A2"],"axis_template":"B1","text_template":"B2","side":"south"}},
  {"name":"native_section","arguments":{"drawing":"C:\\CAD\\sample.dwg","template_handle":"C1","points":[[0,0],[0,4000],[1000,4000],[1000,7000]],"direction":[-1000,2000],"text":"Ⅰ"}}
]
```

详见[原生对象回读及测试边界](VALIDATION.md)。本仓库不附带项目图纸或轴号、文字、折剖示例模板。

### 操作顺序

1. 用 `tarch_status` 读取活动图的 `full_name`。新增写工具的 `drawing` 必须传回这个值。先在副本操作，原有单项接口仍面向当前图。
2. 批量执行用 `build_plan`。先传 `dry_run=true` 检查所有参数的 JSON 结构，通过后传 `false` 执行。以下为示例，实际图名需替换。按步核验，遇错停止，已成功的步骤保留。单批最多 80 步。超时或部分失败时先读回图纸再决定是否补做。
3. `audit_drawing` 核对模型空间门窗与墙体的双向引用、三跑整梯级数和对象分类。不能替代图面、尺寸和规范审查。按墙向投影的测量结果只供辅助判断。
4. `export_pdf` 仅允许新的本地 PDF 路径和 DWG To PDF.pc3，按当前布局范围出图。该操作会调整当前打印设置。请另核图纸内容，文件头通过不能证明没有漏印。

```json
{
  "drawing": "C:\\CAD\\check.dwg",
  "dry_run": true,
  "steps": [
    {"tool": "wall_create", "args": {"points": [[0,0],[9000,0]], "thickness": 240}},
    {"tool": "door_insert", "args": {"wall_x": 1800, "wall_y": 0, "width": 900}},
    {"tool": "window_insert", "args": {"wall_x": 5600, "wall_y": 0, "width": 1800}}
  ]
}
```

### 使用边界

- 读取已有房间用 `read_rooms`。若需要旧版整图对话框搜索，仅在 `room_detect` 或 `room_create` 显式传入 `allow_dialog=true` 后才允许启动该流程。批处理不调用对话框。常规接口不会自动发送 Esc。
- `native_text` 使用本图模型空间已有的 TDbText 句柄作模板。旧版 `text_create` 仍生成 CAD TEXT。单行文字、标高、引线、索引和直剖已验证。未提供模板的折剖依赖现有连续模式，路径不一致时尝试撤销并报错。禁止把模板复制后宽度回读当成新墙已开洞的证据。
- 自定义轴网生成 DOTE 轴线，可用 number_axes 批量放置模板轴号。直接单轴命令仍会等待输入，未启用鼠标选轴。台阶、坡道、阳台使用当前天正默认参数。阳台传两点基线。三跑楼梯表达用 `stair_display` 修改。
- 车位工具返回闭合 PKNG 多段线句柄。按顺序传给 `number_parking_spaces` 的 `handles`，同时给出天正文字 `template_handle`。可指定前缀、起始数和位数，生成独立天正文字，不随车位自动移动。
- 预览只解析指令。解析器命令目录还包含未实现的命令，实际支持以 MCP 的 `tools/list` 为准。未引入第三方桌面控制、整套自然语言自动执行、自动套版或任意命令回退。
- 升级后重新连接 MCP 刷新工具列表。离线回归可在安装依赖后设置 PYTHONPATH 为 src 并执行 `python -m unittest discover -s tests`。

## 原有接口

| 任务 | MCP 工具 | 支持范围 |
|---|---|---|
| 墙 | `wall_create`、`wall_create_rect` | 连续直墙、矩形围合，检查墙体中心线覆盖 |
| 柱 | `column_create`、`column_create_grid` | 单根矩形柱、按正交轴网布柱 |
| 门窗 | `door_insert`、`window_insert` | 在模型空间中已有的天正直墙上插入普通门窗 |
| 轴网、尺寸、文字 | `axis_create`、`dimension_create`、`text_create` | 带轴号的正交轴网、连续尺寸和单行文字。轴线和轴号用 CAD 线、圆及文字组成 |
| 楼梯 | `stair_create` | 直跑、双跑折返和 U 形三跑，可指定插入点、梯段宽、总踢面数、总水平踏面长度及层高 |
| 房间 | `room_detect`、`room_create` | 按当前模型空间的墙和门窗搜索封闭房间，读取面积、周长、房名及房号，按室内一点命名 |
| 梁板 | `beam_create`、`slab_create` | 水平等截面梁，以及由一个无自交多边形围合、厚度向下的水平楼板，支持凹形轮廓 |
| 状态和通用操作 | `tarch_status`、`list_entities`、`layer_create`、`zoom_extents`、`eval_lisp` | 检查连接、查询图元、图层和视图操作，以及在当前图纸运行 AutoLISP |

输入坐标使用世界坐标系（WCS），尺寸和标高以毫米计。写操作请打开可写 DWG 并切到模型空间。房间识别会写入原生对象。仅查已有房间请用 read_rooms。

## Windows 安装

在当前 Windows 用户自己的目录中放置仓库，用这个用户登录桌面并运行天正。下面的命令使用 PowerShell 和 64 位 Python 3.12 或更高版本。

```powershell
## 从 GitHub 下载 master ZIP 并解压后，切换到含 register_desktop.py 的目录
cd tianzheng-mcp-master
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "mcp>=1,<2" "pywin32>=306" "jsonschema>=4"
.\.venv\Scripts\python.exe register_desktop.py
```

隔离公网的工作站可在可联网的机器上下载仓库及对应 Windows x64、Python 版本的 wheels，再传入工作站，用 `pip install --no-index --find-links <wheel目录> mcp pywin32 jsonschema` 安装。CAD 操作通过本机 COM 完成。仓库中的两个 DWG 是生成矩形柱和等截面梁所需的单构件模板。

默认天正安装目录为 `C:\Tangent\TArchT20V9`。自定义目录可在 Windows 用户环境变量中设置 `TARCH_T20_HOME`，随后重新登录 Windows。桌面任务以当前登录用户权限运行。建议把仓库和虚拟环境保存在仅该用户可写的位置。`eval_lisp` 能在当前图纸执行代码，应只向可信任的 MCP 客户端开放。

## 配置 MCP 客户端

将以下条目加入 MCP 客户端配置，用本机仓库的绝对路径替换示例路径。

```json
{
  "mcpServers": {
    "tianzheng": {
      "command": "C:/CAD/tianzheng-mcp/.venv/Scripts/python.exe",
      "args": ["C:/CAD/tianzheng-mcp/src/bridge.py"]
    }
  }
}
```

从 Mac 或 Linux 经 SSH 使用时，将 `command` 改为 `ssh`，将 `args` 改为下列参数。示例假定 Windows 安装路径没有空格，SSH 别名已配置为同一 Windows 用户并已验证主机密钥。

```json
["-T", "-o", "BatchMode=yes", "cad-workstation", "C:/CAD/tianzheng-mcp/.venv/Scripts/python.exe", "C:/CAD/tianzheng-mcp/src/bridge.py"]
```

可运行 `.\.venv\Scripts\python.exe test_connect.py` 验证 MCP 握手、53 项工具及桌面连通性。先调用 `tarch_status`，确认返回 `tarch_loaded: true` 及预期图名，再操作图纸。若任务超时，先在天正中检查图纸和当前命令。需要迁移安装目录时，先用 `Unregister-ScheduledTask -TaskName 'Tianzheng-MCP-T20V9-Desktop'` 注销本项目的任务，再从新位置运行注册脚本。

## 历史实测记录

在 Windows 11、AutoCAD 2024、中文天正建筑 T20 V9 上，通过 MCP 绘制并将 DWG 保存、重新打开，检查对象类型、位置和关键属性。

- 三部楼梯分别为直跑、双跑折返和 U 形三跑。每部 18 个踢面，核对了梯宽、踏步宽高、双跑的 9＋9 分配及三跑的六个路径点。
- 两个封闭房间的面积为 29.868 m²、34.404 m²，再次识别后房名和编号保持一致。
- 9000 mm 长的梁，截面 320 × 650 mm，梁顶 3300 mm，梁底 2650 mm。
- 六顶点凹形楼板面积 52.56 m²，厚 160 mm，板顶 3300 mm，板底 3140 mm。

当前版本未覆盖旋转楼梯、斜梁、变截面梁或带洞楼板。复杂多层图纸的房间识别仍待实图验证。

## 许可证

保留上游 [MIT License](LICENSE)。运行时需要自行安装 AutoCAD 和天正建筑。
