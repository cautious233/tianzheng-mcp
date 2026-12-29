# 天正 MCP 1.5.0 · 74 项功能与参数

[项目首页](README.md) · [实机验收](VALIDATION.md) · [调用示例](examples/WORKFLOWS.md)

先用 `tarch_status` 获取活动图完整路径。建议每次指定 `drawing`。下表按默认无对话框路径列出顶层参数，嵌套条件、类型与取值以 MCP 的 `tools/list` 为准。`room_detect` 会补建房间，只查现状请用 `read_rooms`。

“先预览”需加 `apply=true` 才提交或导出。“先预检”的 `build_plan` 需加 `dry_run=false` 才执行，各步骤独立生效。可批量列表示能否作为 `build_plan` 的步骤。`eval_lisp` 可执行调用者提供的代码，使用前请核对内容。

## 连接和通用操作（4）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **天正会话与活动图**<br>`tarch_status` | 检测天正建筑 T20 V9 是否加载 | 只读 | — | — | — |
| **扩展版本与监听状态**<br>`native_status` | 检查当前图纸的进程内扩展、轴号监听与实例注册状态。 | 只读 | `drawing` | — | — |
| **缩放到全图**<br>`zoom_extents` | 缩放到全图 | 调整视图 | — | `drawing` | — |
| **执行自定义表达式**<br>`eval_lisp` | 在当前图纸执行 AutoLISP | 执行代码 | `code` | `drawing` | — |

## 查图和校核（8）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **统计指定类别**<br>`list_entities` | 统计当前图中指定 DXF 类别的实体总数。可用逗号分隔多个类别。 | 只读 | — | `entity_type` · `drawing` | — |
| **对象类型分布**<br>`entity_type_histogram` | 按对象类型统计模型空间 | 只读 | — | `drawing` | — |
| **查找天正对象**<br>`list_tianzheng_entities` | 以天正类型或 COM 类名查对象及句柄 | 只读 | `entity_type` | `limit` · `drawing` | — |
| **查看对象属性**<br>`inspect_entity` | 按句柄读取类、图层、包围盒、扩展信息 | 只读 | `handle` | `xdata_apps` · `drawing` | — |
| **查看图块内容**<br>`list_block_entities` | 查看块内部实体，按块名或参照句柄 | 只读 | — | `handle` · `block_name` · `limit` · `drawing` | — |
| **投影估测尺寸**<br>`measure_entity` | 沿墙向投影包围盒估测尺寸，不代表宿主关联 | 只读 | `handle` | `wall_dir` · `drawing` | — |
| **检查门窗与楼梯**<br>`audit_drawing` | 核对模型空间内门窗双向宿主关系、楼梯级数与对象类型 | 只读 | — | `drawing` | — |
| **检查轴号和车位关联**<br>`audit_links` | 只读扫描模型空间 DOTE 轴线和 PKNG 车位的编号关联。默认只列问题，可分页取回全部句柄。不会自动绑定或删改。 | 只读 | `drawing` | `kind` · `include_ok` · `skip` · `limit` | — |

## 轴网和轴号（8）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **创建带编号的轴网**<br>`axis_create` | 创建 DOTE 正交轴网及联动天正轴号。可选圆半径、端点至圆心距离、轴线外伸量，单位为模型毫米。 | 直接写图 | `bays` · `depths` | `origin_x` · `origin_y` · `radius` · `offset` · `extension` · `drawing` | 是 |
| **创建不带编号的轴网**<br>`create_custom_axis_grid` | 由开间进深创建 DOTE 轴线，轴号另标，不自动降级 | 直接写图 | `origin` · `x_spacings` · `y_spacings` · `drawing` | `extension` | 是 |
| **标注直轴与斜轴**<br>`number_axes` | 按方位给同向 DOTE 直轴线编号，斜轴用 start/end 按传入顺序编号。生成内置文字的天正轴号，随轴线移动及拉伸。offset 为端点到圆心的模型距离。旧模板参数可省略。 | 直接写图 | `handles` · `side` · `drawing` | `axis_template` · `text_template` · `start` · `labels` · `offset` · `radius` | 是 |
| **绑定已有轴号**<br>`axis_bind` | 绑定已有天正单圆轴号，默认仅预览。分离文字用 text_handle。仅旧版 AXIS_TEXT 圆加居中 TEXT 传 cad_circle=true。apply=true 合并并移除指定独立文字，旧 CAD 圆同时替换成天正轴号。失败回滚。 | 先预览 | `bindings` · `drawing` | `apply` | — |
| **调整轴线或改号**<br>`axis_update` | 给出新端点修改 DOTE 直轴线，或用 label 同步修改两端已关联的轴号。端点顺序决定轴号归属。 | 直接写图 | `handle` · `drawing` | `points` · `label` | 是 |
| **查看两端轴号**<br>`axis_links` | 只读核对指定轴线、两端轴号、文字样式、圆心和对齐情况。不会修复或新增对象。 | 只读 | `drawing` · `handles` | — | — |
| **对齐轴号和文字样式**<br>`sync_axes` | 立即修复指定轴线已关联的轴号位置。传 text_style 可同时统一两端文字样式，只接受本图已有文字样式。省略时保留各自样式。 | 直接写图 | `handles` · `drawing` | `text_style` | 是 |
| **批量重排轴号**<br>`renumber_axes` | 按句柄顺序批量改两端轴号，保留原对象和关联。用 labels 指定，或按数字/跳过 I、O、Z 的字母生成。expected 可核对旧号。默认预览。 | 先预览 | `handles` · `drawing` | `labels` · `expected` · `apply` · `prefix` · `digits` · `start` · `series` | — |

## 墙柱及门窗（10）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **连续直墙**<br>`wall_create` | 创建天正直墙，可连续多段 | 直接写图 | `points` | `thickness` · `height` · `left_offset` · `right_offset` · `drawing` | 是 |
| **矩形围墙**<br>`wall_create_rect` | 创建矩形墙体(一圈外墙) | 直接写图 | `x` · `y` · `width` · `depth` | `thickness` · `height` · `drawing` | 是 |
| **读取两侧墙宽**<br>`get_wall_width` | 读取直墙左右宽及总厚 | 只读 | `handle` | `drawing` | — |
| **调整对称直墙**<br>`set_wall_width` | 对称直墙改总厚，回读左右宽，失败尝试回滚 | 直接写图 | `handle` · `width` · `drawing` | — | 是 |
| **原生矩形柱**<br>`column_create` | 按中心点创建天正原生矩形柱，尺寸单位毫米 直接创建天正矩形柱，无需种子。每批最多 256 根，任一柱心冲突则整批拒绝。 | 直接写图 | `cx` · `cy` | `width` · `depth` · `height` · `rotation_deg` · `drawing` | 是 |
| **按开间进深布柱**<br>`column_create_grid` | 在正交轴网的每个交点布置原生矩形柱，包含首末轴线 直接创建天正矩形柱，无需种子。每批最多 256 根，任一柱心冲突则整批拒绝。 | 直接写图 | `bays` · `depths` | `origin_x` · `origin_y` · `width` · `depth` · `height` · `rotation_deg` · `drawing` | 是 |
| **核对矩形柱截面**<br>`column_info` | 按句柄批量读取原生矩形柱的柱心、四个角点、宽深、高度、旋转角和填充图层，核验柱截面。 | 只读 | `drawing` · `handles` | — | — |
| **插门并联动三维**<br>`door_insert` | 在模型空间的天正直墙轴线上插入普通门。wall_x 和 wall_y 是洞口中心对应的 WCS 墙轴坐标，单位毫米。返回门窗及宿主墙句柄。 可直接写天正编号、显隐及纸面字高。 可指定门型与镜像，指定门型默认同步三维。两项门型参数均省略时沿用天正设置。 | 直接写图 | `wall_x` · `wall_y` | `width` · `height` · `drawing` · `mark` · `mark_visible` · `mark_height` · `door_style` · `door_model` · `mirror` | 是 |
| **插窗并开洞**<br>`window_insert` | 在模型空间的天正直墙轴线上插入普通窗。wall_x 和 wall_y 是洞口中心对应的 WCS 墙轴坐标，单位毫米。返回门窗及宿主墙句柄。 可直接写天正编号、显隐及纸面字高。 | 直接写图 | `wall_x` · `wall_y` | `width` · `height` · `sill` · `drawing` · `mark` · `mark_visible` · `mark_height` | 是 |
| **回写洞口宽度**<br>`refresh_opening_width` | 复制门窗后原值回写并回读宽度，另用 audit_drawing 检查宿主 | 直接写图 | `handle` · `drawing` | — | 是 |

## 门窗表和原位修改（4）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **门窗统计与查错**<br>`opening_schedule` | 只读汇总天正门窗编号、二维门型、三维模型、洞口尺寸和面积，检查平面与三维不符、同号不同规格、越界、重叠和宿主。可按范围、类别、编号或句柄筛选。汇总不受分页影响。 | 只读 | `drawing` | `handles` · `kind` · `window` · `mark` · `summary_only` · `skip` · `limit` | — |
| **原位调整洞口**<br>`opening_update` | 原位修改单个天正直墙门窗的洞宽、洞高或窗台高。校验相邻洞口、墙高和双向宿主。expected 可核对原尺寸，默认预览。 | 先预览 | `handle` · `drawing` | `apply` · `expected` · `width` · `height` · `sill` | — |
| **二维门型和三维模型**<br>`list_door_styles` | 只读列出 7 种二维门型、11 个三维模型、默认配对以及本机门库和图内定义的核验结果。 | 只读 | `drawing` | — | — |
| **批改门型、方向和编号**<br>`edit_opening_symbols` | 原位改天正门窗编号、显隐及纸面字高。改门型默认联动三维，可单独同步旧门、指定模型或镜像。用 expected_* 核对旧值。默认预览，整批提交或回滚。 | 先预览 | `openings` · `drawing` | `apply` | — |

## 房间（3）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **搜索并补建房间**<br>`room_detect` | 默认须传 drawing。按正交墙轴自动找点，或指定 wall_handles 范围或 points 室内点。会在图中创建缺失的原生房间，最多 32 间。 默认走 TSpArea 原生房间命令。只有显式 allow_dialog=true 才允许用天正搜索房间对话框。已识别房间请用 read_rooms。 | 直接写图 | `drawing` | `allow_dialog` · `points` · `wall_handles` | — |
| **按室内点建房间**<br>`room_create` | 通过 WCS 室内点识别闭合房间、设置原生房间名称并读回面积 默认走 TSpArea 原生房间命令。只有显式 allow_dialog=true 才允许用天正搜索房间对话框。已识别房间请用 read_rooms。 | 直接写图 | `x` · `y` · `name` | `drawing` · `allow_dialog` | — |
| **读取房间面积**<br>`read_rooms` | 读取已识别房间的名称、编号、面积、周长，不打开对话框 | 只读 | — | `drawing` | — |

## 梁板和交通构件（7）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **水平等截面梁**<br>`beam_create` | 以 WCS 两端点创建等截面水平天正梁。top_elevation 为梁顶标高，单位毫米。 默认直接创建，use_template=true 使用旧版单梁模板。 | 直接写图 | `x1` · `y1` · `x2` · `y2` | `width` · `depth` · `top_elevation` · `use_template` · `drawing` | 是 |
| **单轮廓楼板**<br>`slab_create` | 以无自交的 WCS 多边形创建天正平板。elevation 为板顶标高，正厚度向下，单位毫米。 | 直接写图 | `points` | `thickness` · `elevation` · `drawing` | 是 |
| **直跑、双跑和三跑楼梯**<br>`stair_create` | 创建天正原生楼梯。x/y 为原生插入基点，width 为单个梯段宽，length 为各跑水平踏面长度之和（不含平台），steps 为总踢面数。所有长度单位毫米。 | 直接写图 | `x` · `y` | `width` · `length` · `floor_height` · `steps` · `type` · `drawing` | 是 |
| **调整三跑楼梯显示**<br>`stair_display` | 设置三跑整梯的楼层表达、单侧扶手或上下箭头，读回参数 | 直接写图 | `handle` · `drawing` | `level` · `handrail` · `arrows` | 是 |
| **室外台阶**<br>`step_create` | 两点创建天正室外台阶，使用当前天正默认参数 | 直接写图 | `points` · `drawing` | — | 是 |
| **坡道**<br>`ramp_create` | 按点插入天正坡道，使用当前天正默认参数 | 直接写图 | `point` · `drawing` | — | 是 |
| **阳台**<br>`balcony_create` | 两点定义天正阳台基线，按天正当前默认进深创建一件 | 直接写图 | `points` · `drawing` | — | 是 |

## 文字及标注（11）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **天正单行文字**<br>`native_text` | 直接创建天正单行文字，默认纸面字高 3.5 mm。仅显式传模板时复制本图文字。 | 直接写图 | `point` · `text` · `drawing` | `template_handle` · `height` | 是 |
| **普通CAD单行文字**<br>`text_create` | 创建可编辑的 CAD 单行文字，保留 WCS 小数坐标、中文和引号 | 直接写图 | `x` · `y` · `content` | `height` · `drawing` | — |
| **查找文字**<br>`find_text` | 只读查找模型空间顶层天正单行文字和 CAD TEXT/MTEXT。可按包含文字、图层或插入点所在 WCS 矩形筛选。返回总数及下一页 skip。 | 只读 | `drawing` | `contains` · `layer` · `match_case` · `window` · `skip` · `limit` | — |
| **批改天正单行文字**<br>`edit_native_text` | 按句柄批量修改天正单行文字、位置或纸面字高。expected 必须与原文完全一致，车位文字请用 renumber_parking_spaces。默认预览，应用时整批提交或回滚。 | 先预览 | `changes` · `drawing` | `apply` | — |
| **天正连续尺寸**<br>`dimension_create` | 按顺序标注共线的 WCS 点，生成天正连续尺寸。offset 为向行进方向左侧的有符号距离，单位毫米 | 直接写图 | `points` | `offset` · `drawing` | 是 |
| **天正引线**<br>`native_leader` | 三点天正引线，起点、折点、尾点 | 直接写图 | `points` · `text` · `drawing` | `below` · `height` | 是 |
| **天正标高**<br>`native_elevation` | 天正标高，两点定位，标高文字按输入保留 | 直接写图 | `points` · `text` · `drawing` | `height` | 是 |
| **天正索引**<br>`native_index` | 天正索引，三点定位及上下栏编号 | 直接写图 | `points` · `index` · `sheet` · `drawing` | `height` | 是 |
| **连续折线剖切符**<br>`native_section` | 按顺序指定 2–255 个 WCS 点（含首尾），生成一个连续天正剖切符。direction 为首段剖视侧点。传 handle 原位改折点、朝向和编号。仅显式 template_handle 走旧版同形复制。 | 直接写图 | `points` · `direction` · `text` · `drawing` | `handle` · `template_handle` · `show_line` · `corner_labels` · `height` | 是 |
| **读取剖切路径**<br>`read_section` | 只读回查天正剖切符每个折点、编号和两端剖视角（弧度）。 | 只读 | `drawing` · `handle` | — | — |
| **编辑折点和剖视方向**<br>`edit_section` | 原位局部修改一个天正连续剖切。flip=true 反向剖视。按顺序 move/insert/remove，索引从 0 起，插入在指定下标前。省略的样式保留。默认预览。 | 先预览 | `handle` · `drawing` | `edits` · `flip` · `text` · `height` · `show_line` · `corner_labels` · `apply` | — |

## 车位（5）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **沿线排车位**<br>`create_parking_spaces` | 按起终点调用天正车位命令，返回对象增量，非车位合规审核 | 直接写图 | `start_point` · `end_point` · `drawing` | — | 是 |
| **车位居中编号**<br>`number_parking_spaces` | 按给定顺序用天正文字标注矩形车位，编号居中并随车位移动。旧模板仅用于获取字高。 | 直接写图 | `handles` · `drawing` | `template_handle` · `height` · `prefix` · `start` · `digits` | 是 |
| **查看车位关联**<br>`parking_links` | 核对矩形车位、关联文字及居中状态。 | 只读 | `drawing` · `handles` | — | — |
| **批量重排车位编号**<br>`renumber_parking_spaces` | 按车位句柄顺序改已有编号并重新居中，保留天正文字句柄。可传 labels 或 prefix、start、digits。默认预览。 | 先预览 | `handles` · `drawing` | `labels` · `expected` · `apply` · `prefix` · `digits` · `start` | — |
| **重新居中车位编号**<br>`sync_parking` | 只修复指定矩形车位上已关联的文字位置。保留原编号。默认预览。 | 先预览 | `handles` · `drawing` | `apply` | — |

## 图层（4）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **创建或切换图层**<br>`layer_create` | 创建或设置可用图层的 ACI 颜色并设为当前层。保留已锁定、冻结或关闭的图层。 | 直接写图 | `name` | `color` · `drawing` | — |
| **图层清单**<br>`list_layers` | 读取图层、颜色、线型、线宽和打印状态 | 只读 | — | `drawing` | — |
| **批量配置图层**<br>`ensure_layers` | 按图层规格列表创建或更新，默认保留已有样式 | 直接写图 | `spec` · `drawing` | `fix_style` | 是 |
| **对象换层**<br>`set_entity_layer` | 按句柄批量换图层 | 直接写图 | `handles` · `layer` · `drawing` | `auto_create` | 是 |

## 模板（4）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **查找可复制构件**<br>`scan_templates` | 查当前图可复制的天正构件 | 只读 | — | `drawing` | — |
| **按中心复制构件**<br>`clone_from_template` | 按包围盒中心复制构件，门窗优先用 door_insert/window_insert | 直接写图 | `template_handle` · `targets` · `drawing` | `rotate_deg` | 是 |
| **登记门窗模板**<br>`register_opening_template` | 按真实门窗的句柄及回读宽度登记本图模板 | 写入登记表 | `handle` · `kind` · `drawing` | — | — |
| **查看门窗模板**<br>`list_opening_templates` | 列出本图登记的门窗宽度及句柄，使用前需核对实体 | 只读 | — | `drawing` | — |

## 批量和出图（6）

| 工具 | 作用 | 默认行为 | 必填 | 可选 | 可批量 |
|---|---|---|---|---|:---:|
| **预览中文指令**<br>`preview_natural_language` | 仅解析中文天正指令，命令目录不等于已接入能力。不会执行。 | 仅解析 | `text` | — | — |
| **预检并按步骤建图**<br>`build_plan` | 默认仅预检，明确 dry_run=false 才顺序执行。source.step 可引用前序创建的对象（步骤从 1 起，indices 从 0 起），compact=true 精简回执。首错停止，保留已完成项。 | 先预检 | `steps` · `drawing` | `dry_run` · `compact` | — |
| **查询打印机**<br>`list_plot_devices` | 查询出图设备 | 只读 | — | `drawing` | — |
| **查询图幅和打印样式**<br>`list_plot_media` | 只读列出本机 DWG To PDF.pc3 支持的标准纸张名及打印样式表。 | 只读 | `drawing` | — | — |
| **单页出图**<br>`export_pdf` | 把模型空间全图打印为新的本地 PDF。默认临时打印配置、A3 满版、自动适配。use_layout=true 使用旧 COM 路径，修改当前布局打印参数，可能触发阅读器。 | 直接导出 | `path` · `drawing` | `config` · `media` · `plot_style` · `use_layout` | — |
| **按窗口合订多页**<br>`export_sheets` | 模型空间按 WCS 窗口顺序出一份多页 PDF，不改布局。每页指定 media 与 window，可指定 scale 比例分母，省略自动适配。默认只预检，apply=true 出图，禁止覆盖文件。 | 先预览 | `path` · `sheets` · `drawing` | `plot_style` · `apply` | — |
