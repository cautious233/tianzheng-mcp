# 天正建筑 T20 V9 MCP

通过标准 MCP stdio 控制 Windows 桌面上已打开的天正建筑。可在同一台电脑运行，也可以从 Mac 或 Linux 通过 SSH 调用。图纸留在 Windows 端，无需在 CAD 里点选轴线、输入折点或打开剖切对话框。

**v1.5.0 · 74 个工具**　[逐项功能与参数](TOOLS.md) · [安装与升级](#windows-安装与升级) · [改图与出图示例](examples/WORKFLOWS.md) · [真机验收](VALIDATION.md) · [第三方说明](THIRD_PARTY.md)

在 MCP 中指定门型，天正会一起更新平面符号和三维模型。矩形柱可以直接按尺寸生成，单柱和柱网均无需种子 DWG。旧图也可以按句柄检查门型、洞口和柱截面。升级时请同时更新 Python 端与本地扩展，重启天正并重连 MCP。执行 `build_plan` 须明确传 `dry_run=false`，省略时只预检。

| 任务 | 现在可以做什么 |
|---|---|
| 门窗与门窗表 | 直墙开洞、调整尺寸和窗台高。7 种二维门型联动 11 个三维模型，可单独换开启侧、左右手或一起镜像。改编号、字高和显隐，查平面与三维不符、同号不同规格、宿主及净距异常。 |
| 原生矩形柱 | 单根或整网创建、按柱心旋转截面、检查重复柱心。`column_info` 批量读回柱心、宽深、高度、四角和填充层。 |
| 改图与校核 | 筛选顶层中英文文字，核对原文后成批修改天正单行文字。检查轴号、车位编号的双向关联和位置，保留句柄重排编号。 |
| 批处理与出图 | 在同一次请求中把前一步的轴线或车位直接交给编号工具。按多个 WCS 窗口输出一份可混用图幅和比例的 PDF。 |
| 轴线与轴号 | 建正交轴网，给已有直轴线或斜轴编号。移动、拉伸和转向时轴号跟随，支持两端同步改号及旧图迁移。 |
| 连续剖切 | 按坐标创建一个天正连续剖切符，任意增删折点、改剖视方向和编号，原位编辑保留句柄。 |
| 文字、车位和梁 | 直接创建天正单行文字和等截面梁。车位编号自动跟随矩形车位中心。 |
| 多个天正实例 | 按已保存的活动图完整路径选定目标。重复路径、目标不匹配或 CAD 忙时停止，不自动切图。 |

以上绘图能力使用随仓库提供的 Windows 进程内扩展。适配范围为 AutoCAD 2024 x64 和下文列出的 T20 V9 内核。日常绘图走 COM、AutoLISP 和本地对象接口，无需模拟键鼠、图像识别或额外网络端口。

## 三扇门和十根柱

下图为同一张测试图在天正里的平面和正视图。从左到右是单扇门、双扇门和居中卷帘门。三樘门分别使用 1000 × 2150、1500 × 2250 和 3000 × 2850 mm 的洞口。可用 [6 步示例](examples/linked-doors-columns.json) 在空白 DWG 中复现。图中只截取门所在的局部，柱网在左侧。

![同一面墙上单扇、双扇 60 度和卷帘门的平面图](examples/doors-plan.png)
![同一面墙的天正三维正视图，分别为单扇、双扇和卷帘门](examples/doors-front.png)

### 改门型时同步三维

1. `list_door_styles` 返回本机二维、三维门库校验结果和图内已有的定义。`door_insert` 或 `edit_opening_symbols` 指定 `door_style` 时默认联动，沿用可匹配的模型系列。首次匹配普通平开门用夹板门，卷帘门用闭合卷帘模型。
2. `door_model` 可选 `panel`、`glass`、`half_glass`、`partition`、`glass_panel`。五个系列各有单扇及双扇模型。`rolling` 仅对应 `rolling_center`。全开、60°、半开描述二维开启线，三维模型保留库中的闭合姿态。镜像由天正门对象本身处理。
3. 旧图先查 `opening_schedule`。给需要修复的门传 `door_model="auto"` 可以只校正三维，传 `"keep"` 则显式保留三维、只改平面。只改编号或字高不触发换型。未识别或被改动的三维定义会阻止自动替换。系统不会批量重定义共享模型。
4. 更新操作只作用于本次 MCP 请求选中的门。天正界面里自行修改的旧门可再次查表、预览和同步。门窗表中的 `fitted_size_mm` 是天正模型的适配宽、厚、高，宽和高校验洞口尺寸。墙厚与门扇厚度分别计算。

在同一图中先预览一樘旧门的三维修复。路径、门句柄和旧符号要按 `opening_schedule` 的实际返回替换，确认后添加 `"apply": true`。

```json
{"name":"edit_opening_symbols","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","openings":[{"handle":"3DF","expected_symbol":"$DorLib2D$00000002","expected_model_symbol":"$TCHSYS$DOOR3D","door_model":"auto"}]}}
```

### 按尺寸直接生成矩形柱

`column_create` 按 `cx`、`cy` 放一根柱。`column_create_grid` 按 `origin_x`、`origin_y`、`bays`、`depths` 展开柱网，包含首末轴。`width`、`depth`、`height` 默认为 600、600、3000 mm。`rotation_deg` 指各柱绕自身中心的逆时针转角，允许 −360° 到 360°。柱网交点不随截面转动。柱心位于 WCS 的 Z=0，每次最多创建 256 根。重复柱心或回读失败会拒绝整批。检查针对柱心重合，不代替构件碰撞检查。

下面的请求会直接创建一根 540 × 830 mm、旋转 27° 的原生矩形柱。传回的 `handles` 可以交给只读的 `column_info`。复核时转角按 0° 到 360° 之间的等价角返回。

```json
{"name":"column_create","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","cx":-3200,"cy":-4800,"width":540,"depth":830,"height":3610,"rotation_deg":27}}
```

## 先试一张空白图

在天正里保存一个空白 DWG，切到模型空间，调用 `tarch_status`。将 `sessions` 里目标图的 `full_name` 填入 `drawing`。再用 `native_status` 核实版本、进程号和 `rot`。所有示例的路径及句柄均需替换为本图实际值。

1. 运行 `list_door_styles`，确认 `library_verified=true` 且 `model_library_verified=true`。将 [18 步平面和车位](examples/linked-plan.json) 作为 `build_plan` 参数预检，确认坐标后改为 `dry_run=false` 执行一次。本例与上面的 6 步示例使用不同的空白图。
2. 在同一张图中按上述方式执行 [门型对照](examples/door-types.json)。运行 `opening_schedule` 核对 17 个洞口，运行 `audit_links` 核对 6 条轴线和 7 个车位。只核对平面部分时给门窗表加 `window=[[-5880,-5210],[17880,11590]]`。
3. 先用 `list_plot_media` 确认本机纸张。把 [三页合订参数](examples/plot-sheets.json) 交给 `export_sheets`，替换路径并预检，核对无误再传 `apply=true`。第一张 A2 比例 1∶40，后两张 A3 比例 1∶50。

![天正实机出图，单扇门、双扇门、卷帘门和四种镜像方向](examples/door-types.png)

要单独试八点折剖，可在另一张空白图执行 [13 步轴网示例](examples/linked-grid-section.json)，查看 [历史出图](examples/linked-grid-section.png)。未指定 `door_style` 的门沿用当时的天正样式，可能是卷帘门。图中单线符号需结合 `plan_symbol`、`display_warning` 和实际图面判断。

## 轴号联动

`axis_create` 新建正交轴网，返回 `axis_handles` 和 `labels`。竖轴从左到右编号，横轴从下到上编字母，跳过 I、O 和 Z。默认标在下侧和左侧。轴线是 DOTE 图层的直线，编号保存在天正 `TDbAxisLabelSet` 内。每个已编号端点对应一个天正单圆轴号。

`number_axes` 给未编号的轴端补号。每次最多 80 根。`south / north` 对竖轴按 X 排序，`west / east` 对横轴按 Y 排序，`start / end` 对任意非零直轴按传入顺序处理，可用于斜轴。`labels` 按上述顺序一一对应。`radius`、`offset` 和 `extension` 分别表示轴号半径、轴端到圆心的距离和轴线外伸量，均为模型毫米。`offset` 至少等于半径。

以下四项分别为独立的 MCP 调用。第二项将轴线拉斜，同时将已有的两端编号改为 `1/D`。

```json
[
  {"name":"number_axes","arguments":{"drawing":"C:\\CAD\\sample.dwg","handles":["A1","A2"],"side":"north","labels":["1","2"]}},
  {"name":"axis_update","arguments":{"drawing":"C:\\CAD\\sample.dwg","handle":"A1","points":[[0,-1400],[600,10100]],"label":"1/D"}},
  {"name":"axis_links","arguments":{"drawing":"C:\\CAD\\sample.dwg","handles":["A1","A2"]}},
  {"name":"sync_axes","arguments":{"drawing":"C:\\CAD\\sample.dwg","handles":["A1","A2"]}}
]
```

- `axis_update` 可单改 `points` 或 `label`，也可同时修改。修改端点时保留起、终点顺序。`axis_links` 返回每条轴线的 `linked`、`aligned`，并列出两端实际存在的编号、句柄、圆心和 `text_style`。
- 新图首次建轴时优先使用本图的 `_TCH_AXIS` 或 `_TCH_DIM`。若天正延迟生成样式，工具会在同一撤销组内补齐本次新建的轴号。收到样式警告时先查已建句柄，勿重复建轴。补另一端时沿用对端样式。
- 旧图若出现 `different_styles`，先核对 `axis_links`，再用 `sync_axes` 指定 `text_style` 为本图已有样式，例如 `_TCH_DIM`。该操作直接生效，只作用于指定轴线的现有轴号，不改变文字样式定义。省略 `text_style` 仅对齐位置。
- 关联记录写入 DWG 的扩展字典。只要 Windows 端加载了本扩展，即使断开 MCP，CAD 中移动、拉伸或旋转轴线时轴号仍会跟随。删除轴线时已关联轴号也会删除。单独移动轴号不会反向拖动轴线。多根轴线批量改号请用 `renumber_axes`。
- 换到未装扩展的机器，轴号保留上次保存的位置。如在该机改过轴线，回到装好扩展的机器用 `axis_links` 检查，必要时用 `sync_axes` 对齐。它只修复现有关联，不猜测丢失的轴号。
- `create_custom_axis_grid` 只画轴线。旧请求传入的 `axis_template` 仅用于取尺寸，`text_template` 已弃用。没有安装扩展时，联动工具会报错，不会自动画普通圆和文字。

### 迁移旧图

`axis_bind` 每次最多处理 80 个指定端点。**默认只预览**，也不在 `build_plan` 中自动运行。先在副本上核对返回的 `label`、`detached_text`、`will_erase_text` 和 `will_replace_circle`，再将 `apply` 改为 `true`。同一批任一项不符合条件，整批回滚。

```json
{
  "drawing": "C:\\CAD\\sample.dwg",
  "apply": false,
  "bindings": [
    {"axis":"1A","endpoint":"start","bubble":"1B"},
    {"axis":"2A","endpoint":"end","bubble":"2B","text_handle":"2C"},
    {"axis":"3A","endpoint":"start","bubble":"3B","text_handle":"3C","cad_circle":true}
  ]
}
```

1. 已有单圆天正轴号，圆心与指定轴端对齐。原地绑定，保留轴号句柄。
2. 旧版天正单圆搭配独立的天正文字。指定居中且完整落在圈内的 `AXIS_TEXT` 层文字，应用时把编号写入原轴号，移除这一个独立文字对象。已有重字也按此处理。
3. 早期 `axis_create` 的普通圆及居中 TEXT。须显式传 `cad_circle=true`。仅匹配 `AXIS_TEXT` 层上与轴端相切的圆及同心、中部居中的文字。应用时保留轴线，原圆和文字由一个新天正轴号替代，返回新旧句柄。

不自动扫描整图替换，不接管已归属其他轴线的轴号。多轴组合、弧轴、偏心自定义轴号不在迁移范围内。

## 连续剖切符

将 `points` 按剖切顺序传入，坐标为 WCS 平面毫米。以下路径含首尾共 6 点，包含斜段。`direction` 是首段剖视侧的一个坐标点，不能落在首段所在直线上。末端按最后一段的同侧法向确定。

```json
{
  "drawing": "C:\\CAD\\sample.dwg",
  "points": [[500,-800],[500,2700],[2700,2700],[2700,7000],[4300,7900],[4300,10800]],
  "direction": [-300,2000],
  "text": "Ⅰ",
  "height": 5,
  "show_line": true,
  "corner_labels": false
}
```

用 `native_section` 创建后，把返回的 `handle` 加到参数中即可原位改折点、方向或文字。修改时仍传完整路径、`direction` 和 `text`。调用 `read_section` 并传 `drawing` 和 `handle`，可回读相同对象的 `properties.points`、`Text`、`show_line` 和两端剖视角 `angles`（弧度）。

- 2 点为直剖，3 至 255 点为折剖，最多 253 个中间折点。相邻点不得重合。实测当前内核在 256 点时可以暂时显示，保存重开后路径会丢失，因此会在写入前拒绝。
- `height` 是纸面字高（mm）。新建折剖默认显示剖切连线，可用 `show_line` 切换，`corner_labels` 控制折点处的编号。
- 整条路径是一个 `TDbSymbSection`。新建、编辑均无需剖切样本或手动切模式。显式传 `template_handle` 才会使用旧版同形复制，不能与原位编辑或样式参数混用。

## Windows 安装与升级

需要已登录的 Windows 桌面、64 位 Python 3.12 或更高版本、AutoCAD 2024（R24.3）和中文天正建筑 T20 V9。运行时依赖自行安装的宿主。扩展通过已加载内核的导出接口操作对象。本仓库没有附带 Autodesk 或天正程序文件。

### 1. 安装 Python 依赖并检查宿主

下载 [发布版](https://github.com/cautious233/tianzheng-mcp/releases) 源码并解压，进入包含 `register_desktop.py` 的目录，用运行天正的 Windows 账户执行以下 PowerShell 命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "mcp>=1,<2" "pywin32>=306" "jsonschema>=4" "pypdf>=6.21.4,<7"
.\.venv\Scripts\python.exe native\install.py --check
```

隔离公网的工作站可在其他电脑备好同版本 Windows x64 的 wheels，传入后用 `pip install --no-index --find-links <wheel目录> "mcp>=1,<2" "pywin32>=306" "jsonschema>=4" "pypdf>=6.21.4,<7"`。编译和绘图不要求 CAD 访问公网。

`--check` 只检查前置条件。默认目录为 `C:\Program Files\Autodesk\AutoCAD 2024` 和 `C:\Tangent\TArchT20V9`。自定义安装可传 `--acad` 及 `--t20`，安装命令也要传相同参数。自定义天正目录另需给桌面工作进程设置 Windows 用户环境变量 `TARCH_T20_HOME`，重新登录后生效。

**内核匹配**　已验证的 `sys24x64\tch_kernal.arx` SHA-256 为 `8AAB93D7FC5B62BCD8C27D4AF330747613A65B8ADE56AE8AE3487B070BE34DF5`。同名版本可能有不同构建。安装和运行时均检查内核，遇到未知构建会拒绝这些原生操作。升级宿主后需重新验证接口，不能只改指纹。

### 2. 安装本地扩展

先保存工作并关闭所有 AutoCAD 实例。使用管理员 PowerShell 进入同一目录，执行下列命令。

```powershell
.\.venv\Scripts\python.exe native\install.py
```

脚本用 Windows 自带的 .NET Framework 64 位 C# 编译器和本机 AutoCAD 托管程序集构建扩展，安装到 `%ProgramFiles%\Autodesk\ApplicationPlugins\T20McpNative.bundle`，由 AutoCAD 启动时加载。脚本不会关闭进程，不修改 `SECURELOAD`、执行策略或信任路径。升级时旧版本另存到同级 `T20McpNative.disabled-…` 目录。使用 `--uninstall` 会将当前扩展移到停用备份目录。若需回退，先关闭 CAD 并停用当前版，再把上一版备份恢复为原目录名，配合对应的 Python 版本使用。

### 3. 注册桌面工作进程并连接

回到运行天正的普通用户终端，首次安装执行注册。启动天正、打开已保存的测试图后再运行连接检查。

```powershell
.\.venv\Scripts\python.exe register_desktop.py
.\.venv\Scripts\python.exe test_connect.py
```

已有安装且路径未变时可保留原任务。迁移目录时先核对任务 `Tianzheng-MCP-T20V9-Desktop` 确为本项目所建，再用 `Unregister-ScheduledTask -TaskName 'Tianzheng-MCP-T20V9-Desktop'` 注销并从新目录注册。脚本不会覆盖已有任务。升级后重连客户端刷新工具列表。

`test_connect.py` 检查 stdio 握手、工具目录、指令预览和桌面状态。确认 `tarch_loaded=true`、版本和图名。扩展加载情况另用 `native_status` 检查，`rot` 表示当前进程的独立 COM 注册状态。`unregistered_pids` 表示检测到天正内核但未取得 COM 的进程。不要向这些实例盲发命令。核对桌面账户、权限级别、宿主启动状态和加载策略。

### MCP 客户端示例

将路径改为本机绝对路径。桌面桥为 `src/bridge.py`。`eval_lisp` 可执行代码，仅向可信客户端开放，仓库和作业目录应仅允许受信任的用户写入。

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

从 Mac 或 Linux 连接时，将 `command` 改为 `ssh`，`args` 改为下列数组。示例假定路径没有空格，SSH 别名已指向同一 Windows 用户且已核对主机密钥。

```json
["-T", "-o", "BatchMode=yes", "cad-workstation", "C:/CAD/tianzheng-mcp/.venv/Scripts/python.exe", "C:/CAD/tianzheng-mcp/src/bridge.py"]
```

## 工具目录

按下表查工具名。需要了解哪些调用会直接写图、哪些先预览，以及各自的必填和可选参数，请查 [74 项功能清单](TOOLS.md)。

| 类别 | 工具 |
|---|---|
| 连接和通用操作 | `tarch_status` · `native_status` · `zoom_extents` · `eval_lisp` |
| 查图和校核 | `list_entities` · `entity_type_histogram` · `list_tianzheng_entities` · `inspect_entity` · `list_block_entities` · `measure_entity` · `audit_drawing` · `audit_links` |
| 轴网和轴号 | `axis_create` · `create_custom_axis_grid` · `number_axes` · `axis_bind` · `axis_update` · `axis_links` · `sync_axes` · `renumber_axes` |
| 墙柱及门窗 | `wall_create` · `wall_create_rect` · `get_wall_width` · `set_wall_width` · `column_create` · `column_create_grid` · `column_info` · `door_insert` · `window_insert` · `refresh_opening_width` |
| 门窗表和原位修改 | `opening_schedule` · `opening_update` · `list_door_styles` · `edit_opening_symbols` |
| 房间 | `room_detect` · `room_create` · `read_rooms` |
| 梁板和交通构件 | `beam_create` · `slab_create` · `stair_create` · `stair_display` · `step_create` · `ramp_create` · `balcony_create` |
| 文字及标注 | `native_text` · `text_create` · `find_text` · `edit_native_text` · `dimension_create` · `native_leader` · `native_elevation` · `native_index` · `native_section` · `read_section` · `edit_section` |
| 车位 | `create_parking_spaces` · `number_parking_spaces` · `parking_links` · `renumber_parking_spaces` · `sync_parking` |
| 图层 | `layer_create` · `list_layers` · `ensure_layers` · `set_entity_layer` |
| 模板 | `scan_templates` · `clone_from_template` · `register_opening_template` · `list_opening_templates` |
| 批量和出图 | `preview_natural_language` · `build_plan` · `list_plot_devices` · `list_plot_media` · `export_pdf` · `export_sheets` |

### 操作边界

- **图纸与事务**　坐标为 WCS，模型尺寸、标高及高程用毫米。纸面字高另行标明。写入前切换到可写的模型空间。多个实例时使用带 `drawing` 的接口，目标必须唯一且正在该实例中激活。`build_plan` 每批最多 80 步，先校验再顺序执行，遇错停止并保留前面已完成的步骤。单次 `number_axes`、`axis_bind` 及原生折剖编辑各自使用数据库事务。超时先查图再重试。
- **房间**　`room_detect` 默认用 Z=0 正交直墙找闭合区，以天正 `TSpOutline` 和 `TSpArea` 确认轮廓并创建缺失房间。可选 `wall_handles` 限制找点范围。斜墙、弧墙或断开墙轴时，改传最多 32 个 `points` 室内点，避开墙、柱及内岛。两组参数互斥。定位时可能临时缩放无扭转的平面视图，结束后恢复中心及高度。仅查看用 `read_rooms`。旧版搜索对话框仅在 `room_detect` 或 `room_create` 显式传 `allow_dialog=true` 时启用。
- **文字与构件**　`native_text` 默认直接创建天正单行文字，纸面字高 3.5 mm。传 `template_handle` 可复制本图文字。旧 `text_create` 保持生成 CAD TEXT。矩形柱由扩展直接创建，`rotation_deg` 按 WCS 逆时针旋转截面，柱网交点保持原位。水平等截面梁默认直接建模，`use_template=true` 才使用 `src/beam_1000_t20.dwg`。楼板支持无自交单轮廓，不含洞。`stair_create` 支持直跑、双跑折返及 U 形三跑，`stair_display` 可改三跑整梯的楼层表达、两侧扶手和上下箭头。台阶、坡道、阳台沿用天正当前参数。
- **门窗**　按直墙轴线上的洞口中心点插入，回读墙和门窗的双向关联、位置、宽高和窗台高。`plan_symbol` 返回实际平面样式，`plan_extents_xy` 为 WCS 包围框跨度。跨度接近零时给出提醒。斜放、带标注的符号仍应直接看图。模板复制后的宽度回读无法证明已正确开洞，可用 `audit_drawing` 复核。
- **车位**　`create_parking_spaces` 返回闭合 PKNG 多段线句柄。按希望编号的顺序传给 `number_parking_spaces`，可给 `prefix`、`start`、`digits`、`height`。生成随矩形车位居中的天正文字。`parking_links` 可核对位置。仅支持 Z=0、无圆弧的闭合矩形，不检查规划与消防指标。
- **改图**　新版批量改号、文字、剖切、门窗编辑及车位同步均默认预览。核对句柄、旧值及范围后传 `apply=true`。预览同意后若图面有变动，请重新预览。新编辑工具单独调用，不能塞进 `build_plan` 绕过确认。
- **出图**　`export_pdf` 默认直接按模型空间全图输出一页，`export_sheets` 默认只预检，传 `apply=true` 后按窗口顺序合订。两者默认用临时打印配置、DWG To PDF.pc3 和本地新文件。打印可能触发 CAD 保存提示，工具保留修改状态且不代为保存。仅 `export_pdf` 传 `use_layout=true` 时走旧 COM 路径，可能改动当前布局打印设置并打开阅读器。
- **预览与测试**　`preview_natural_language` 只解析指令。支持范围以 MCP 的 `tools/list` 为准。安装依赖后可在仓库根目录运行离线测试。

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
.\.venv\Scripts\python.exe -X utf8 scripts\catalog.py --check
```

维护工具时同步修改本页的工具目录和 `scripts/catalog.py` 中的中文名称。运行 `python scripts/catalog.py` 可从 MCP 服务的实际定义更新 `TOOLS.md`，加 `--json` 输出包含嵌套参数的完整清单。

## 来源与许可

本项目是 [fanbingqian/tianzheng-mcp](https://github.com/fanbingqian/tianzheng-mcp) 的 [MIT 许可分支](LICENSE)，T20 适配基于上游 `4388e16`。部分查图、图层、模板、车位、出图和解析功能来自 [Yzm889/TianZheng-ai-plugin](https://github.com/Yzm889/TianZheng-ai-plugin)，保留其 [许可](src/t20_arch_mcp/LICENSE) 及[改动说明](THIRD_PARTY.md)。本项目为第三方实现，未随附宿主安装包。
