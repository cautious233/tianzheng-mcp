"""wall_width.py — 通过运行时补获的宽厚接口读写直墙厚度（T30 反馈路径）。

重要证据范围：
- 贡献者在天正建筑 T30-Arch V1.0 Build241231 + AutoCAD 2024（24.3）的独立
  空白图中，对孤立居中直墙验证了 LeftWidth / RightWidth（读写）、TotalWidth
  （只读）。
- 本机另在实际运行的 T20天正建筑软件 V10.0 + AutoCAD 2022 中，用进程内
  AutoLISP 对孤立居中直墙独立读到 120 / 120 / 240；依次写 100、100 后中间
  回读 100 / 120 / 220，再回读 100 / 100 / 200，Regen 后稳定，一次 U
  恢复到 120 / 120 / 240。该探针未走 pywin32，也未测试本模块的开洞或命令路径。
- 历史 V2.0 Build250811 + AutoCAD 2022 组合未重测；不把此接口推广到弧墙、
  偏心墙或已带复杂关系的墙体。

补获的成员不在类型库里，所以绝不能只查一次后硬编码 DISPID。
"""
from __future__ import annotations

import math
import time
from typing import Any

from .acad_conn import AcadError, _active_document, _com, allow_foreign_document, is_owned_document
from .raw_com import get_property, put_property

WIDTH_NAMES = ("LeftWidth", "RightWidth", "TotalWidth")


def _find_wall(doc: Any, handle: str) -> Any:
    wanted = str(handle).strip()
    if not wanted:
        raise AcadError("墙句柄为空。")
    try:
        n = doc.ModelSpace.Count
    except Exception as exc:  # noqa: BLE001
        raise AcadError(f"读取模型空间失败：{exc}") from exc
    for i in range(n):
        try:
            ent = doc.ModelSpace.Item(i)
            if str(getattr(ent, "Handle", "")).upper() == wanted.upper():
                return ent
        except Exception:
            continue
    raise AcadError(f"模型空间里没找到句柄为 {wanted} 的对象。")


def _read_all(wall: Any) -> dict[str, Any]:
    vals = {name: get_property(wall, name) for name in WIDTH_NAMES}
    return {"ok": all(v["ok"] for v in vals.values()), "properties": vals}


def _number(value: Any) -> float | None:
    try:
        out = float(value)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def get_wall_width(handle: str, timeout: float = 120.0) -> dict[str, Any]:
    """只读探测直墙的 LeftWidth / RightWidth / TotalWidth；不写图。"""
    return _com(_get_wall_width_impl, str(handle), timeout=timeout)


def _get_wall_width_impl(handle: str) -> dict[str, Any]:
    doc = _active_document()
    wall = _find_wall(doc, handle)
    out = _read_all(wall)
    out.update({"handle": str(getattr(wall, "Handle", handle)),
                "object_name": str(getattr(wall, "ObjectName", "")),
                "document": str(getattr(doc, "Name", "")), "mutated": False})
    if not out["ok"]:
        out["error"] = "至少一个宽厚属性无法读取；本图可能没有该接口，不能据此启用写入。"
        return out
    props = out["properties"]
    left, right, total = (_number(props[k]["value"]) for k in WIDTH_NAMES)
    if None in (left, right, total):
        out["ok"] = False
        out["error"] = "宽厚属性返回了非有限数值。"
        return out
    out["values"] = {"left": left, "right": right, "total": total}
    out["centered"] = abs(left - right) <= 0.01
    out["sum_matches_total"] = abs(left + right - total) <= 0.01
    return out


def _put_and_read_back(wall: Any, name: str, value: float, timeout: float = 2.0) -> dict[str, Any]:
    put = put_property(wall, name, value)
    # 即使 PUT 抛错，也回读一次：写入可能已经发生，不能把异常当作“肯定没改”。
    after = get_property(wall, name)
    entry: dict[str, Any] = {
        "name": name, "desired": value, "put_ok": bool(put.get("ok")),
        "readback_ok": bool(after.get("ok")),
        "actual": _number(after.get("value")),
        "verified": bool(put.get("ok") and after.get("ok") and
                         _number(after.get("value")) is not None and
                         abs(float(after["value"]) - value) <= 0.01),
    }
    if not put.get("ok"):
        entry["put_error"] = put.get("error")
    if not after.get("ok"):
        entry["readback_error"] = after.get("error")
    return entry


def _rollback(wall: Any, original: dict[str, float], doc: Any) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    # 先写回两侧；即使第一侧已经异常，也尝试恢复另一侧。
    for name, key in (("LeftWidth", "left"), ("RightWidth", "right")):
        attempts.append(_put_and_read_back(wall, name, float(original[key])))
    regen_ok = True
    try:
        doc.Regen(1)
    except Exception:  # noqa: BLE001
        regen_ok = False
    final = _read_all(wall)
    restored = bool(regen_ok and final["ok"] and all(
        _number(final["properties"][name]["value"]) is not None and
        abs(float(final["properties"][name]["value"]) - float(original[key])) <= 0.01
        for name, key in (("LeftWidth", "left"), ("RightWidth", "right"), ("TotalWidth", "total"))
    ))
    return {"ok": restored, "attempts": attempts, "regen_ok": regen_ok,
            "actual": {k: final["properties"][k]["value"] for k in WIDTH_NAMES}}


def set_wall_width(handle: str, width: float, timeout: float = 120.0) -> dict[str, Any]:
    """把一个居中、等宽的直墙总宽改成 width（毫米）；写入前后都在本实例上读回。"""
    try:
        target = float(width)
    except (TypeError, ValueError) as exc:
        raise AcadError("目标墙厚必须是数值（毫米）。") from exc
    if not math.isfinite(target) or target <= 0 or target / 2.0 < 1e-4:
        raise AcadError("目标墙厚必须是大于 0 的有限数值（毫米）。")
    return _com(_set_wall_width_impl, str(handle), target, timeout=timeout)


def _set_wall_width_impl(handle: str, target: float) -> dict[str, Any]:
    doc = _active_document()
    if not is_owned_document(doc) and not allow_foreign_document():
        raise AcadError(
            f"Refusing to modify '{getattr(doc, 'Name', '?')}': this server did not create it."
        )
    wall = _find_wall(doc, handle)
    before = _read_all(wall)
    result: dict[str, Any] = {
        "ok": False, "handle": str(getattr(wall, "Handle", handle)),
        "object_name": str(getattr(wall, "ObjectName", "")),
        "document": str(getattr(doc, "Name", "")),
        "requested_total": target, "before": before["properties"], "writes": [],
    }
    if not before["ok"]:
        result["error"] = "读取现有 LeftWidth / RightWidth / TotalWidth 失败；未写入任何属性。"
        return result
    original = {k: _number(before["properties"][k]["value"]) for k in WIDTH_NAMES}
    result["original"] = original
    if None in original.values():
        result["error"] = "现有宽厚属性不是有限数值；未写入。"
        return result
    left0, right0, total0 = (float(original[k]) for k in WIDTH_NAMES)
    if abs((left0 + right0) - total0) > 0.01:
        result["error"] = "LeftWidth + RightWidth 与 TotalWidth 不一致，接口语义不明确；未写入。"
        return result
    if abs(left0 - right0) > 0.01:
        result["error"] = "这是偏心墙（左右宽不相等）；当前接口只改居中墙，未写入。"
        result["wall_kind"] = "eccentric_or_unknown"
        return result
    if abs(total0 - target) <= 0.01:
        result.update({"ok": True, "changed": False, "verified": True, "total": total0,
                       "message": "目标总宽与当前值相同，无需写入。"})
        return result

    half = target / 2.0
    undo_grouped = False
    try:
        doc.StartUndoMark()
        undo_grouped = True
    except Exception as exc:  # noqa: BLE001
        result["undo_group_error"] = f"{type(exc).__name__}: {exc}"[:200]

    failure: str | None = None
    try:
        for name, desired in (("LeftWidth", half), ("RightWidth", half)):
            entry = _put_and_read_back(wall, name, desired)
            result["writes"].append(entry)
            if not entry["verified"]:
                failure = f"{name} 写入或回读校验失败（期望 {desired}）。"
                break
        if failure is None:
            try:
                doc.Regen(1)
                result["regen_ok"] = True
            except Exception as exc:  # noqa: BLE001
                result["regen_ok"] = False
                failure = f"Regen 失败：{type(exc).__name__}: {exc}"[:200]
        if failure is None:
            after = _read_all(wall)
            result["after"] = after["properties"]
            if not after["ok"]:
                failure = "写入后的宽厚回读失败。"
            else:
                final = {k: _number(after["properties"][k]["value"]) for k in WIDTH_NAMES}
                result["total"] = final["TotalWidth"]
                if (final["LeftWidth"] is None or final["RightWidth"] is None or final["TotalWidth"] is None
                        or abs(final["LeftWidth"] - half) > 0.01 or abs(final["RightWidth"] - half) > 0.01
                        or abs(final["TotalWidth"] - target) > 0.01):
                    failure = "写入后 LeftWidth / RightWidth / TotalWidth 与目标不一致。"
    except Exception as exc:  # noqa: BLE001
        failure = f"写入过程异常：{type(exc).__name__}: {exc}"[:200]

    if failure is not None:
        result["error"] = failure
        result["rollback"] = _rollback(wall, {"left": left0, "right": right0, "total": total0}, doc)
    try:
        if undo_grouped:
            doc.EndUndoMark()
    except Exception as exc:  # noqa: BLE001
        result["undo_end_error"] = f"{type(exc).__name__}: {exc}"[:200]
        if failure is None:
            failure = "撤销组收尾失败；请检查写入结果。"
    result["undo_grouped"] = undo_grouped
    if failure is not None:
        result["ok"] = False
        result["partial"] = not bool((result.get("rollback") or {}).get("ok"))
        return result

    result.update({"ok": True, "changed": True, "verified": True,
                   "note": "两次 PUT 之间可能有中间状态；本次已在同一撤销组内读回校验。"})
    return result
