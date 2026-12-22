# 天正建筑 T20 V9 MCP

通过标准 MCP stdio 控制 Windows 桌面上已打开的天正建筑。可在同一台电脑运行，也可以从 Mac 或 Linux 通过 SSH 调用。图纸留在 Windows 端，无需在 CAD 里点选轴线、输入折点或打开剖切对话框。

**v1.3.0 · 60 个工具**　[安装与升级](#windows-安装与升级) · [示例参数](examples/linked-grid-section.json) · [真机验收](VALIDATION.md) · [第三方说明](THIRD_PARTY.md)

| 任务 | 现在可以做什么 |
|---|---|
| 轴线与轴号 | 建正交轴网，给已有直轴线或斜轴编号。移动、拉伸和转向时轴号跟随，支持两端同步改号及旧图迁移。 |
| 连续剖切 | 按坐标创建一个天正连续剖切符，任意增删折点、改剖视方向和编号，原位编辑保留句柄。 |
| 文字、车位和梁 | 直接创建天正单行文字和等截面梁。车位编号自动跟随矩形车位中心。 |
| 多个天正实例 | 按已保存的活动图完整路径选定目标。重复路径、目标不匹配或 CAD 忙时停止，不自动切图。 |

以上新增绘图能力使用随仓库提供的 Windows 进程内扩展。**从 1.2 升级也要安装扩展。** 适配范围为 AutoCAD 2024 x64 和下文列出的 T20 V9 内核。日常绘图走 COM、AutoLISP 和本地对象接口，无需模拟键鼠、图像识别或额外网络端口。

## 先试一张空白图

在天正里保存一个空白 DWG，切到模型空间，调用 `tarch_status`。将 `sessions` 里目标图的 `full_name` 填入 `drawing`。再用 `native_status` 核实版本、进程号和 `rot`。所有示例的路径及句柄均需替换为本图实际值。

把 [示例 JSON](examples/linked-grid-section.json) 整体作为 `build_plan` 的参数。默认 `dry_run=true` 只校验 13 步参数。确认地点与单位后改为 `false`，在空白图执行一次。

![空白图实测出图，左侧和下侧为天正轴号，中央为一个八点连续剖切符](examples/linked-grid-section.png)

实测生成 7 根轴线、7 个原生轴号、10 段天正墙、8 个门窗及 1 个连续剖切符。墙在交接处自动分段。示例展示轴号和折剖，门窗沿用当前天正样式。此图的默认门平面符号为单线，未显示平开弧，核图时请同时检查 `display_warning`。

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

- `axis_update` 可单改 `points` 或 `label`，也可同时修改。修改端点时保留起、终点顺序。`axis_links` 返回每条轴线的 `linked`、`aligned`，并列出两端实际存在的编号、句柄和圆心。
- 关联记录写入 DWG 的扩展字典。只要 Windows 端加载了本扩展，即使断开 MCP，CAD 中移动、拉伸或旋转轴线时轴号仍会跟随。删除轴线时已关联轴号也会删除。单独移动轴号不会反向拖动轴线。批量改号请用 `axis_update`。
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
.\.venv\Scripts\python.exe -m pip install "mcp>=1,<2" "pywin32>=306" "jsonschema>=4"
.\.venv\Scripts\python.exe native\install.py --check
```

隔离公网的工作站可在其他电脑备好同版本 Windows x64 的 wheels，传入后用 `pip install --no-index --find-links <wheel目录> "mcp>=1,<2" "pywin32>=306" "jsonschema>=4"`。编译和绘图不要求 CAD 访问公网。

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

| 类别 | 工具 |
|---|---|
| 连接和通用操作 | `tarch_status` · `native_status` · `zoom_extents` · `eval_lisp` |
| 查图和校核 | `list_entities` · `entity_type_histogram` · `list_tianzheng_entities` · `inspect_entity` · `list_block_entities` · `measure_entity` · `audit_drawing` |
| 轴网和轴号 | `axis_create` · `create_custom_axis_grid` · `number_axes` · `axis_bind` · `axis_update` · `axis_links` · `sync_axes` |
| 墙柱及门窗 | `wall_create` · `wall_create_rect` · `get_wall_width` · `set_wall_width` · `column_create` · `column_create_grid` · `door_insert` · `window_insert` · `refresh_opening_width` |
| 房间 | `room_detect` · `room_create` · `read_rooms` |
| 梁板和交通构件 | `beam_create` · `slab_create` · `stair_create` · `stair_display` · `step_create` · `ramp_create` · `balcony_create` |
| 文字及标注 | `native_text` · `text_create` · `dimension_create` · `native_leader` · `native_elevation` · `native_index` · `native_section` · `read_section` |
| 车位 | `create_parking_spaces` · `number_parking_spaces` · `parking_links` |
| 图层 | `layer_create` · `list_layers` · `ensure_layers` · `set_entity_layer` |
| 模板 | `scan_templates` · `clone_from_template` · `register_opening_template` · `list_opening_templates` |
| 批量和出图 | `preview_natural_language` · `build_plan` · `list_plot_devices` · `export_pdf` |

### 操作边界

- **图纸与事务**　坐标为 WCS，模型尺寸、标高及高程用毫米。纸面字高另行标明。写入前切换到可写的模型空间。多个实例时使用带 `drawing` 的接口，目标必须唯一且正在该实例中激活。`build_plan` 每批最多 80 步，先校验再顺序执行，遇错停止并保留前面已完成的步骤。单次 `number_axes`、`axis_bind` 及原生折剖编辑各自使用数据库事务。超时先查图再重试。
- **房间**　`room_detect` 默认用 Z=0 正交直墙找闭合区，以天正 `TSpOutline` 和 `TSpArea` 确认轮廓并创建缺失房间。可选 `wall_handles` 限制找点范围。斜墙、弧墙或断开墙轴时，改传最多 32 个 `points` 室内点，避开墙、柱及内岛。两组参数互斥。定位时可能临时缩放无扭转的平面视图，结束后恢复中心及高度。仅查看用 `read_rooms`。旧版搜索对话框仅在 `room_detect` 或 `room_create` 显式传 `allow_dialog=true` 时启用。
- **文字与构件**　`native_text` 默认直接创建天正单行文字，纸面字高 3.5 mm。传 `template_handle` 可复制本图文字。旧 `text_create` 保持生成 CAD TEXT。矩形柱仍使用仓库内的 `src/rect_column_t20.dwg` 作为原生种子。水平等截面梁默认直接建模，`use_template=true` 才使用 `src/beam_1000_t20.dwg`。楼板支持无自交单轮廓，不含洞。`stair_create` 支持直跑、双跑折返及 U 形三跑，`stair_display` 可改三跑整梯的楼层表达、两侧扶手和上下箭头。台阶、坡道、阳台沿用天正当前参数。
- **门窗**　按直墙轴线上的洞口中心点插入，回读墙和门窗的双向关联、位置、宽高和窗台高。`plan_symbol` 返回实际平面样式，`plan_extents_xy` 为 WCS 包围框跨度。跨度接近零时给出提醒。斜放、带标注的符号仍应直接看图。模板复制后的宽度回读无法证明已正确开洞，可用 `audit_drawing` 复核。
- **车位**　`create_parking_spaces` 返回闭合 PKNG 多段线句柄。按希望编号的顺序传给 `number_parking_spaces`，可给 `prefix`、`start`、`digits`、`height`。生成随矩形车位居中的天正文字。`parking_links` 可核对位置。仅支持 Z=0、无圆弧的闭合矩形，不检查规划与消防指标。
- **出图**　`export_pdf` 使用当前布局和 DWG To PDF.pc3，要求尚未存在的本地 PDF 路径，会调整打印设置。请另核内容、样式和范围。`audit_drawing` 只检查部分对象关系和参数。
- **预览与测试**　`preview_natural_language` 只解析指令。支持范围以 MCP 的 `tools/list` 为准。安装依赖后可在仓库根目录运行离线测试。

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```

## 来源与许可

本项目是 [fanbingqian/tianzheng-mcp](https://github.com/fanbingqian/tianzheng-mcp) 的 [MIT 许可分支](LICENSE)，T20 适配基于上游 `4388e16`。部分查图、图层、模板、车位、出图和解析功能来自 [Yzm889/TianZheng-ai-plugin](https://github.com/Yzm889/TianZheng-ai-plugin)，保留其 [许可](src/t20_arch_mcp/LICENSE) 及[改动说明](THIRD_PARTY.md)。本项目为第三方实现，未随附宿主安装包。
