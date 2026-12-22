"""parking.py — 天正命令行车位布置与编号工具（复用已测命令 runner）。"""
from __future__ import annotations

from typing import Any

from .axis_grid import format_point

# T20-Arch V10 registers TParkingNumber; the T30-Arch V2 feedback uses the
# TParkingNumber_C alias. Probe the live session instead of guessing by host
# AutoCAD version or installation folder.
PARKING_NUMBER_COMMANDS = ("TParkingNumber", "TParkingNumber_C")


def create_parking_spaces(start_point: Any, end_point: Any, timeout_seconds: float = 30.0) -> dict[str, Any]:
    """TParkingSpace：给起终点，再回车结束。用模型空间实体总数增量验证。"""
    from . import tianzheng_runner

    first, last = format_point(start_point), format_point(end_point)
    result = tianzheng_runner.run_command(
        "TParkingSpace", [first, last, ""], verify_type=None, timeout=timeout_seconds,
    )
    result["ok"] = bool(result.get("success"))
    result["command"] = "TParkingSpace"
    result["input_note"] = "起终点、回车结束；delta 是新增图元数，不等于车位数。"
    return result
