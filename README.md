# 天正建筑 T20 V9 MCP

在 Windows 登录桌面上，通过 MCP 驱动已打开的天正建筑 T20 V9。支持从同一台电脑调用，也支持从另一台电脑通过已有的 SSH 连接使用。墙、柱、门窗、楼梯、房间、梁和楼板可在天正中继续编辑。

本项目是 [fanbingqian/tianzheng-mcp](https://github.com/fanbingqian/tianzheng-mcp) 的 MIT 许可分支。v1.1.0 基于上游提交 `4388e16`，适配中文天正建筑 T20 V9 和 AutoCAD 2024（64 位）。其他天正版本及其他 AutoCAD 宿主尚待验证。

## 可以做什么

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

输入坐标使用世界坐标系（WCS），尺寸和标高以毫米计。写操作请打开可写 DWG 并切到模型空间。搜索房间会调用天正的中文“搜索房间”对话框，更新当前平面的房间对象。

## Windows 安装

在当前 Windows 用户自己的目录中放置仓库，用这个用户登录桌面并运行天正。下面的命令使用 PowerShell 和 64 位 Python 3.12 或更高版本。

```powershell
git clone https://github.com/cautious233/tianzheng-mcp.git
cd tianzheng-mcp
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "mcp>=1,<2" "pywin32>=306"
.\.venv\Scripts\python.exe register_desktop.py
```

隔离公网的工作站可在可联网的机器上下载仓库及对应 Windows x64、Python 版本的 wheels，再传入工作站，用 `pip install --no-index --find-links <wheel目录> mcp pywin32` 安装。CAD 操作通过本机 COM 完成。仓库中的两个 DWG 是生成矩形柱和等截面梁所需的单构件模板。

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

可运行 `.\.venv\Scripts\python.exe test_connect.py` 验证 MCP 握手、19 项工具及桌面连通性。先调用 `tarch_status`，确认返回 `tarch_loaded: true` 及预期图名，再操作图纸。若任务超时，先在天正中检查图纸和当前命令。需要迁移安装目录时，先用 `Unregister-ScheduledTask -TaskName 'Tianzheng-MCP-T20V9-Desktop'` 注销本项目的任务，再从新位置运行注册脚本。

## 实测记录

在 Windows 11、AutoCAD 2024、中文天正建筑 T20 V9 上，通过 MCP 绘制并将 DWG 保存、重新打开，检查对象类型、位置和关键属性。

- 三部楼梯分别为直跑、双跑折返和 U 形三跑。每部 18 个踢面，核对了梯宽、踏步宽高、双跑的 9＋9 分配及三跑的六个路径点。
- 两个封闭房间的面积为 29.868 m²、34.404 m²，再次识别后房名和编号保持一致。
- 9000 mm 长的梁，截面 320 × 650 mm，梁顶 3300 mm，梁底 2650 mm。
- 六顶点凹形楼板面积 52.56 m²，厚 160 mm，板顶 3300 mm，板底 3140 mm。

当前版本未覆盖旋转楼梯、斜梁、变截面梁或带洞楼板。复杂多层图纸的房间识别仍待实图验证。

## 许可证

保留上游 [MIT License](LICENSE)。运行时需要自行安装 AutoCAD 和天正建筑。
