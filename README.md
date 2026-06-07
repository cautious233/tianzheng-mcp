# Tianzheng T30 MCP Server

[中文](#中文介绍)

---

English description first for international audience.

## Overview

**Tianzheng T30 MCP Server** bridges AI Agents (via the Model Context Protocol) to **Autodesk AutoCAD with 天正 T20/T30** — the leading architectural CAD plugin in China. It exposes 19+ architectural drawing tools as MCP tools, enabling LLM-powered agents to programmatically draw walls, columns, doors, windows, stairs, slabs, beams, grids, dimensions, and room labels using 天正's native LISP API.

## Architecture

```
AI Agent (Hermes / Claude Code / Codex CLI)
       │
       │  MCP (stdio)
       ▼
Tianzheng MCP Server (Python)
  ┌─────────────────────────────┐
  │  server.py  ←─ 19 tools    │
  │       │                     │
  │  utils.py  ← COM dispatch  │
  └──────────┬──────────────────┘
             │  pywin32 (COM)
             ▼
      AutoCAD + 天正 TArch T30
  ┌─────────────────────────────┐
  │  SendCommand() → LISP eval  │
  │  dwall, TGColumn, TStair... │
  └─────────────────────────────┘
```

## Tools (19 total)

| Category | Tools | Description |
|---|---|---|
| **Status** | `tarch_status`, `eval_lisp` | Check 天正 T30 load status, execute arbitrary LISP |
| **Walls** | `wall_create`, `wall_create_rect` | Create straight or rectangular walls via dwall |
| **Columns** | `column_create`, `column_create_grid` | Single column or grid-aligned column array |
| **Doors/Windows** | `door_insert`, `window_insert` | Insert 天正 doors and windows on walls |
| **Grid** | `axis_create` | Create structural axis grid |
| **Stairs** | `stair_create` | Straight/double/triple-run stairs |
| **Slab** | `slab_create` | Slab from polygon points |
| **Beam** | `beam_create` | Beam between two points |
| **Room** | `room_create` | Auto-detect enclosed wall region as room |
| **Annotation** | `dimension_create`, `text_create` | Dimension lines and text labels |
| **Layers/View** | `layer_create`, `zoom_extents`, `list_entities` | Layer management, zoom, entity query |

## Prerequisites

- Windows 10/11 (AutoCAD COM requires Windows)
- AutoCAD 2020–2025 with 天正 T20 v7–T30 V1 (or compatible)
- Python 3.12+
- AutoCAD must be running (the server connects to a running instance)

## Installation

```bash
git clone https://github.com/fanbingqian/tianzheng-mcp.git
cd tianzheng-mcp
python -m venv .venv
source .venv/Scripts/activate  # Windows
pip install -e .
```

Or with uv:

```bash
uv sync
```

## Usage

### Standalone test

```bash
python test_connect.py
```

### With MCP host (Hermes, Claude Code, etc.)

Add to your MCP client config:

```json
{
  "mcpServers": {
    "tianzheng": {
      "command": "C:/path/to/tianzheng-mcp/.venv/Scripts/python.exe",
      "args": ["-m", "src.server"]
    }
  }
}
```

### Example: drawing a room

An AI Agent can call:

```
tarch_status                         → check connection
axis_create bays=[3600,3600] depths=[4800]  → create 2×1 grid
wall_create_rect x=0 y=0 width=7200 depth=4800  → draw outer walls
column_create_grid origin_x=0 origin_y=0 bays=[3600,3600] depths=[4800]  → add columns
door_insert wall_x=3600 wall_y=0 width=900  → insert door on south wall
window_insert wall_x=1800 wall_y=4800 width=1500  → insert window on north wall
room_create x=1800 y=2400 name="Living Room"  → label room
```

## Implementation Notes

The server communicates with AutoCAD via **win32com** (`gencache.EnsureDispatch`). LISP code is sent through `Document.SendCommand()`. Results are marshaled via temporary files in AutoCAD's temp directory — a reliable pattern that avoids COM marshalling issues with complex return values.

The LISP templates target 天正's internal commands:
- `dwall` — programmatic wall creation (from DWALL.lsp)
- `TGColumn`, `TGInsertWindow`, `TGInsertDoor` — column/window/door insertion
- `-T71_TAxisGrid` — axis grid creation
- `TStair`, `TSlab`, `TBeam`, `TSpArea` — stair, slab, beam, room commands

## License

MIT

---

# 中文介绍

## 概述

**天正 T30 MCP Server** 是一个 MCP（Model Context Protocol）服务器，将 AI Agent 与 **天正 T20/T30** 建筑制图插件连接起来。它通过天正原生的 LISP API，暴露 19 个建筑绘图工具，让 AI 驱动的编程助手可以程序化地绘制墙体、柱子、门窗、楼梯、楼板、梁、轴网、尺寸标注和房间标签。

## 架构

```
AI Agent (Hermes / Claude Code / Codex CLI)
       │
       │  MCP (stdio 协议)
       ▼
┌─────────────── 天正 MCP Server ───────────────┐
│  server.py  ←  19 个工具                       │
│  utils.py   ←  COM 分发层 (win32com)          │
└───────────────────┬───────────────────────────┘
                    │  SendCommand() → LISP
                    ▼
       AutoCAD + 天正 TArch T30
       dwall, TGColumn, TStair ... 天正原生命令
```

## 工具列表（19 个）

| 分类 | 工具 | 说明 |
|---|---|---|
| **状态** | `tarch_status`, `eval_lisp` | 检测天正 T30 加载状态，执行任意 LISP |
| **墙体** | `wall_create`, `wall_create_rect` | 创建直线或矩形墙体（dwall 函数） |
| **柱子** | `column_create`, `column_create_grid` | 单根柱或轴网批量布柱 |
| **门窗** | `door_insert`, `window_insert` | 在墙上插入天正门/窗 |
| **轴网** | `axis_create` | 创建结构轴网 |
| **楼梯** | `stair_create` | 直跑/双跑/三跑楼梯 |
| **楼板** | `slab_create` | 多边形轮廓创建楼板 |
| **梁** | `beam_create` | 两点创建梁 |
| **房间** | `room_create` | 自动搜索闭合墙体区域生成房间 |
| **标注** | `dimension_create`, `text_create` | 尺寸标注和文字 |
| **图层/视图** | `layer_create`, `zoom_extents`, `list_entities` | 图层管理、视图缩放、实体查询 |

## 使用前提

- Windows 10/11（AutoCAD COM 依赖 Windows）
- AutoCAD 2020–2025 + 天正 T20 v7 到 T30 V1（兼容版本）
- Python 3.12+
- AutoCAD 必须**已经在运行**（服务器连接到正在运行的实例）

## 安装

```bash
git clone https://github.com/fanbingqian/tianzheng-mcp.git
cd tianzheng-mcp
python -m venv .venv
source .venv/Scripts/activate  # Windows
pip install -e .
```

或用 uv：

```bash
uv sync
```

## 使用方式

### 独立测试

```bash
python test_connect.py
```

### 配合 MCP 客户端（Hermes、Claude Code 等）

在 MCP 配置中添加：

```json
{
  "mcpServers": {
    "tianzheng": {
      "command": "C:/path/to/tianzheng-mcp/.venv/Scripts/python.exe",
      "args": ["-m", "src.server"]
    }
  }
}
```

### 示例：绘制一个房间

AI Agent 可以依次调用：

```
tarch_status                         → 检查天正连接
axis_create bays=[3600,3600] depths=[4800]  → 创建 2×1 轴网
wall_create_rect width=7200 depth=4800      → 绘制外墙
column_create_grid origin_x=0 origin_y=0 bays=[3600,3600] depths=[4800]  → 布柱
door_insert wall_x=3600 wall_y=0 width=900  → 南墙插入门
window_insert wall_x=1800 wall_y=4800 width=1500  → 北墙插入窗
room_create x=1800 y=2400 name="客厅"        → 标注房间
```

## 技术细节

服务器通过 **win32com**（`gencache.EnsureDispatch`）与 AutoCAD 通信。LISP 代码通过 `Document.SendCommand()` 发送，结果通过 AutoCAD 临时目录写入临时文件返回——这是一种可靠的桥接模式，避免了复杂返回值的 COM 封送问题。

LISP 模板针对天正内部命令：
- `dwall` — 程序化墙（来自 DWALL.lsp）
- `TGColumn`、`TGInsertWindow`、`TGInsertDoor` — 柱/窗/门
- `-T71_TAxisGrid` — 轴网
- `TStair`、`TSlab`、`TBeam`、`TSpArea` — 楼梯/楼板/梁/房间

## 许可证

MIT
