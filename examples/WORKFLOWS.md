# 在天正里批量改图和出图

以下 JSON 是标准 MCP `tools/call` 的参数。示例指向同一张已保存的测试图。请用 `tarch_status` 返回的 `full_name` 替换示例路径。句柄只在对应 DWG 内有意义，先查图取得本图的句柄和旧值。修改类示例均为预览。核对结果后，在同一组 `arguments` 里加 `"apply":true` 再调用。每次修改后重读数据。

## 先从门窗表查错

按插入点框选平面，避开旁边单独绘制的门型样图。模型单位为毫米，纸面字高用毫米，面积用平方米。

```json
{"name":"opening_schedule","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","window":[[-5880,-5210],[17880,11590]],"limit":20}}
```

[平面示例](linked-plan.json) 有 2 樘门和 3 樘窗，洞口矩形面积合计 13.80 m²。`groups` 按类别、编号、平面符号、三维引用、宽、高、窗台高分组。`nominal_area_m2` 只合计可量取的洞宽乘洞高，未扣窗框或墙内构造。`unmeasured` 或 `unlocated` 非零时检查漏项。`summary_only=true` 省略明细。`skip`、`limit` 只影响明细，下一页用 `next_skip`。

- `conflicting_mark` 表示筛选结果中同一非空编号对应不同类别、平面符号、三维引用、宽或高。仅窗台高不同会分组，允许沿用编号。跨楼层查重时要把相关楼层一起纳入。
- 同墙相邻洞口检查包含筛选范围外的邻居。遇到墙端越界、超过墙顶或墙体引用异常时，先定位原洞口和宿主。
- `definition_matches=false` 表示同名二维门定义与已验证的图形不符。`modified_symbol` 会出现在明细里。`null` 表示没有适用的比对结果。请勿仅凭符号名称判断实际图形。

用 `opening_update` 在原直墙上调整一个洞口。此例把 1800×1500 的窗改为 2000×1600，窗台由 900 改为 800。需单一、双向关联的直墙。未指定的字段保留，尺寸变化不会替你重编门窗号。

```json
{"name":"opening_update","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","handle":"3F8","expected":{"width":1800,"height":1500,"sill":900},"width":2000,"height":1600,"sill":800}}
```

## 联动门型、翻转开启侧

```json
{"name":"list_door_styles","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg"}}
```

查看 `library_verified`、`model_library_verified` 和各项的 `in_drawing`、`definition_matches`。平面和三维分别读取已安装的 `Dwb\DorLib2D.DWB` 和 `Dwb\WDLib3D.DWB`。选定门型时，工具一起更新该门的平面和三维引用，保留句柄、洞口尺寸和墙关联。自定义同名定义不会被覆盖。

`opening_schedule` 的 `model_symbol`、`door_model` 和 `fitted_size_mm` 分别表示实际三维引用、模型系列和适配后的宽厚高。`model_plan_mismatch` 表示平面扇数或卷帘类别不符，`model_size_mismatch` 表示适配宽高不符，`modified_model` 表示已知同名定义有改动，`unverified_model` 表示无法验证模型。`null` 表示未核定。先按句柄复核，再决定是否更新。

| 门型 | 单扇 | 双扇 |
|---|---|---|
| 全开 | `single` | `double` |
| 60 度 | `single_60` | `double_60` |
| 半开 | `single_half` | `double_half` |

居中卷帘门为 `rolling_center`。以门心为基点，`wall` 绕墙方向镜像，`normal` 绕墙法线镜像，`both` 同时翻转两者。镜像是相对操作，连续执行两次会翻回，请在修改前读取并传入 `expected_flags` 与 `expected_angle_deg`。

```json
{"name":"edit_opening_symbols","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","openings":[{"handle":"3AF","expected_mark":"M1521","expected_symbol":"$DorLib2D$00000002","expected_flags":0,"expected_angle_deg":0,"door_style":"double_60","mirror":"wall","mark_visible":true,"mark_height":3.5},{"handle":"3F8","expected_mark":"C1815","mark":"C2016"}]}}
```

每批 1 至 80 项，任一旧值不匹配即回滚本批。可传 `expected_model_symbol` 核对旧三维引用。只在上面的窗尺寸变更已经生效后，才把对应窗号改成 C2016。新插入门窗也能直接设置 `mark`、`mark_visible`、`mark_height`。门另支持 `door_style`、`door_model`、`mirror`。省略两个门型参数沿用宿主当前设置。指定 `door_style` 时默认联动，`door_model="keep"` 只改平面。旧门可单独传 `door_model="auto"` 校正三维。参见[平面门型对照](door-types.json)和[三维联动与矩形柱](linked-doors-columns.json)。

## 核对原生矩形柱

`column_create` 和 `column_create_grid` 均返回 `handles`。在下面传入本图真实句柄，读取截面、柱心、旋转角、四角和填充层。仅适用于矩形柱，批量上限为 256 根。

```json
{"name":"column_info","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","handles":["2F4","2F5"]}}
```

## 批量改轴号和车位编号

```json
{"name":"audit_links","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","include_ok":true}}
```

默认只列问题。`include_ok=true` 返回正常记录，便于核对编号顺序。`kind` 可以是 `axes`、`parking` 或 `all`。按实际排列顺序传入轴线或矩形车位的句柄，不能填轴号圆或车位文字的句柄。每批最多 256 个。`expected` 按相同顺序逐一核对旧号。

```json
{"name":"renumber_axes","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","handles":["2F4","2FA","300"],"series":"letter","start":8,"expected":["1","2","3"]}}
```

字母序号第 8 位起为 H、J、K，跳过 I、O、Z。两端已关联的轴号同步变更。需要自定附加轴号时改用 `labels`，如 `["1/D","2/D","3/D"]`，同时移除编号生成参数。批内新号须唯一，另核对批外重号。

```json
{"name":"renumber_parking_spaces","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","handles":["43A","43B","43C"],"expected":["P-01","P-02","P-03"],"prefix":"访-","start":31,"digits":3}}
```

编号若被单独挪动，`audit_links` 会报 `misaligned`。只改回居中位置可调用下例，保留原编号和文字句柄。无关联的车位先用 `number_parking_spaces` 编号。

```json
{"name":"sync_parking","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","handles":["43A"]}}
```

## 查找并修改天正文字

```json
{"name":"find_text","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","contains":"办公","window":[[0,0],[6000,8000]]}}
```

只搜模型空间顶层天正单行文字、CAD TEXT 和 MTEXT。范围按插入点判断，`editable` 表示当前能否用下例编辑。锁定图层、截断内容、车位关联文字等跳过。`expected` 须与原文完全一致，每项至少提供 `text`、`point` 或 `height` 中的一项。每次最多 80 条，整批提交或回滚。

```json
{"name":"edit_native_text","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","changes":[{"handle":"405","expected":"办公区","text":"工作区","height":3.5},{"handle":"406","expected":"会议室","text":"小会议室"}]}}
```

## 局部修改连续剖切

先调用 `read_section` 取得当前折点。`index` 从 0 起，每一步都以上一步完成后的点列为准。`insert` 在给定下标之前插入，`move` 移动指定点，`remove` 删除指定点。最终保留 2 至 255 个点，不能有相邻重合点。`flip=true` 反转剖视方向。原句柄保留，未指定的样式沿用原值。

```json
{"name":"edit_section","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","handle":"407","edits":[{"op":"insert","index":2,"point":[5400,3200]},{"op":"move","index":2,"point":[5600,3300]}],"flip":true}}
```

## 多个窗口合订 PDF

```json
{"name":"list_plot_media","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg"}}
```

确认当前为无视图扭转的模型空间俯视图。按本机返回的标准纸张名填写 `media`，使用本地绝对路径和新文件名。每页 `window` 指定 WCS 对角点，`scale` 填比例分母，省略时自动适配。一次可合订 1 至 24 页，按数组顺序输出。固定比例放不下窗口时预检失败。仍须自行检查窗口范围内有无漏图和注释压线。

```json
{"name":"export_sheets","arguments":{"drawing":"C:\\CAD\\T20-sample.dwg","path":"C:\\CAD\\T20-review.pdf","sheets":[{"window":[[-5880,-5210],[17880,11590]],"media":"ISO_full_bleed_A2_(594.00_x_420.00_MM)","scale":40},{"window":[[25900,-5625],[46900,9225]],"media":"ISO_full_bleed_A3_(420.00_x_297.00_MM)","scale":50}]}}
```

完整三页示例见 [plot-sheets.json](plot-sheets.json)。出图前先检查各页，出图时用临时打印参数，核对页数和纸张后才发布。`pdf_verified=true` 只证明文件结构通过检查。CAD 打印后可能出现保存提示，查看 `dbmod_before`、`dbmod_after` 和 `save_prompt_warning` 后由操作者决定是否保存。

## 减少往返调用

`build_plan` 不传 `dry_run` 时仅预检。实际建图须在核对活动图和坐标后传 `dry_run=false`。`compact=true` 精简回执，保留关键句柄和警告。`source.step` 从 1 起引用已完成步骤，`indices` 从 0 起选对象。例如 [linked-plan.json](linked-plan.json) 第 2 步使用第 1 步生成的前三根轴线，第 17 步给第 16 步的全部车位编号。

| 之前的创建步骤 | 可直接接收句柄的后续步骤 |
|---|---|
| `axis_create` | `number_axes`、`axis_update`、`sync_axes` |
| `create_custom_axis_grid` | `number_axes` |
| `create_parking_spaces` | `number_parking_spaces` |
| `wall_create`、`wall_create_rect` | `set_wall_width`，选择一个墙段 |
| `stair_create` 的 U 形三跑整梯 | `stair_display` |
| `door_insert`、`window_insert` | `refresh_opening_width` |

批处理先检查参数和引用关系。依赖现场结果的对象数量和实际句柄执行时再核对。遇错立即停止，已完成步骤保留。重试前先查 `completed` 与当前图纸，避免重复建图。以上需要 `apply` 的修改与合订工具均单独调用。
