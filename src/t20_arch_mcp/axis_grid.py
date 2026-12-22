"""axis_grid.py — 非交互自定义轴网：DOTE 原生 LINE，调用方单独处理标注。

反馈来源：T30-Arch V1.0 Build241231 + AutoCAD 2024。本项目未复测该命令链；
这里把可验证的部分做实：逐线报告句柄、写后统计 DOTE/LINE，标注以类型增量判断。
"""
from __future__ import annotations

import math
import time
from typing import Any

from .acad_conn import (
    AcadError, _active_document, _com, allow_foreign_document,
    call_with_retry, is_busy_error, is_owned_document,
)


PLAIN_AXIS_LAYER = "T20-AXIS-COMPAT"


def _safe_doc_name(doc: Any) -> str:
    # Immediately after creating/regenerating a drawing AutoCAD may briefly
    # reject this diagnostic read. It must not turn completed geometry into
    # an apparent failure; callers verify via entity counts and readbacks.
    try:
        return str(doc.Name)
    except Exception:  # noqa: BLE001
        return ""


def _finite(value: Any, name: str) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise AcadError(f"{name} 必须是数值。") from exc
    if not math.isfinite(out):
        raise AcadError(f"{name} 必须是有限数值。")
    return out


def _axis_positions(offsets: Any, spacings: Any, label: str) -> list[float]:
    if offsets is not None and spacings is not None:
        raise AcadError(f"{label} 的 offsets 与 spacings 只能给一种。")
    if offsets is not None:
        vals = [_finite(v, label + " offset") for v in offsets]
        if not vals:
            raise AcadError(f"{label} 至少需要一根轴线（offsets 不可为空）。")
        if any(b - a <= 1e-9 for a, b in zip(vals, vals[1:])):
            raise AcadError(f"{label} offsets 必须严格递增且不能重复。")
        return vals
    if spacings is not None and len(spacings) > 0:
        gaps = [_finite(v, label + " spacing") for v in spacings]
        if any(v <= 0 for v in gaps):
            raise AcadError(f"{label} 间距必须大于 0。")
        out = [0.0]
        for gap in gaps:
            out.append(out[-1] + gap)
        return out
    raise AcadError(f"{label} 需要 offsets（各轴线位置）或 spacings（各跨间距，n 个间距产生 n+1 根轴）。")


def parse_point(value: Any, label: str = "point") -> tuple[float, float]:
    if isinstance(value, str):
        parts = value.replace(";", ",").split(",")
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise AcadError(f"{label} 需要 x,y 或 [x,y]。")
    if len(parts) < 2:
        raise AcadError(f"{label} 需要 x,y。")
    return _finite(parts[0], label + " x"), _finite(parts[1], label + " y")


def format_point(point: Any) -> str:
    x, y = parse_point(point)
    return f"{x:.15g},{y:.15g}"


def build_axis_geometry(*, origin: Any = (0, 0), x_offsets: Any = None, y_offsets: Any = None,
                        x_spacings: Any = None, y_spacings: Any = None,
                        extension: float = 0.0) -> dict[str, Any]:
    """纯计算：距原点各轴偏移 -> 具体 LINE 两端坐标；不访问 CAD。"""
    ox, oy = parse_point(origin, "origin")
    ext = _finite(extension, "extension")
    if ext < 0:
        raise AcadError("extension 必须大于或等于 0。")
    xs = _axis_positions(x_offsets, x_spacings, "x")
    ys = _axis_positions(y_offsets, y_spacings, "y")
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    segments: list[dict[str, Any]] = []
    # 竖轴沿 Y 跨越所有横轴，横轴沿 X 跨越所有竖轴；均可向两端统一外伸 extent。
    for offset in xs:
        x = ox + offset
        segments.append({"kind": "vertical", "offset": offset,
                         "start": [x, oy + ymin - ext], "end": [x, oy + ymax + ext]})
    for offset in ys:
        y = oy + offset
        segments.append({"kind": "horizontal", "offset": offset,
                         "start": [ox + xmin - ext, y], "end": [ox + xmax + ext, y]})
    return {
        "origin": [ox, oy], "extension": ext, "x_offsets": xs, "y_offsets": ys,
        "bounds": [ox + xmin, oy + ymin, ox + xmax, oy + ymax],
        "segments": segments, "layer": "DOTE",
        "vertical_count": len(xs), "horizontal_count": len(ys), "axis_count": len(segments),
        "annotation_points": {
            "vertical": [[ox + xmin, oy + (ymin + ymax) / 2.0], [ox + xmax, oy + (ymin + ymax) / 2.0]],
            "horizontal": [[ox + (xmin + xmax) / 2.0, oy + ymin], [ox + (xmin + xmax) / 2.0, oy + ymax]],
        },
    }


def _dote_line_count(doc: Any) -> int:
    from .tianzheng_query import normalize_type

    count = 0
    for i in range(doc.ModelSpace.Count):
        try:
            ent = doc.ModelSpace.Item(i)
            # AutoCAD reports a native line's COM ObjectName as "AcDbLine",
            # whereas the unit-test double used to say "LINE".  Normalize the
            # real DXF class name; otherwise verification rejects six lines
            # that were actually created on DOTE and skips annotations.
            object_name = normalize_type(str(getattr(ent, "ObjectName", "")))
            if object_name == "LINE" and str(getattr(ent, "Layer", "")).upper() == "DOTE":
                count += 1
        except Exception as exc:  # noqa: BLE001
            # Let the surrounding call_with_retry redo the whole count when
            # AutoCAD rejects an individual Item/Layer read.  Silently
            # skipping a busy entity would undercount healthy DOTE lines.
            from .acad_conn import is_busy_error
            if is_busy_error(exc):
                raise
            continue
    return count


def _draw_axes_impl(segments: list[dict[str, Any]]) -> dict[str, Any]:
    from .template_clone import _vpt

    doc = _active_document()
    if not is_owned_document(doc) and not allow_foreign_document():
        raise AcadError(f"Refusing to modify '{getattr(doc, 'Name', '?')}': this server did not create it.")
    # A freshly created drawing can finish initialising asynchronously.  The
    # very first COM read may be rejected even though the document is already
    # registered as owned.  Warm up that first read with a bounded retry;
    # otherwise a common create_drawing -> create_axis_grid sequence fails
    # before adding any entity.  Only RPC "call rejected/retry later" errors
    # are retried here; genuine property or programming errors still surface.
    call_with_retry(
        lambda: int(doc.ModelSpace.Count), attempts=30, delay=0.5,
        label="读取新图模型空间（创建轴网前）",
    )
    before = call_with_retry(
        lambda: _dote_line_count(doc), attempts=30, delay=0.5,
        label="统计创建前的 DOTE/LINE",
    )

    def _ensure_dote_layer() -> bool:
        try:
            doc.Layers.Item("DOTE")
            return False
        except Exception as exc:  # noqa: BLE001
            if is_busy_error(exc):
                raise
            try:
                doc.Layers.Add("DOTE")
                return True
            except Exception as add_exc:  # noqa: BLE001
                if is_busy_error(add_exc):
                    raise
                raise AcadError(
                    f"创建 DOTE 图层失败：{type(add_exc).__name__}: {add_exc}"
                ) from add_exc

    # A just-created drawing may still reject the layer-table lookup or Add
    # briefly after ModelSpace starts answering.  Treat only RPC busy errors as
    # retryable, including when Layers.Item is busy (otherwise it is mistaken
    # for a missing layer and a second rejected call aborts the whole grid).
    layer_created = call_with_retry(
        _ensure_dote_layer, attempts=30, delay=0.5, label="确保 DOTE 图层（创建轴网前）",
    )

    axes: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, seg in enumerate(segments):
        line = None
        handle = ""
        try:
            sx, sy = float(seg["start"][0]), float(seg["start"][1])
            ex, ey = float(seg["end"][0]), float(seg["end"][1])
            line = call_with_retry(
                lambda: doc.ModelSpace.AddLine(_vpt(sx, sy), _vpt(ex, ey)),
                attempts=30, delay=0.5, label=f"创建第 {idx + 1} 根轴线的 LINE",
            )
            handle = str(call_with_retry(
                lambda: line.Handle, attempts=30, delay=0.5,
                label=f"回读第 {idx + 1} 根轴线的 Handle",
            ))
            call_with_retry(
                lambda: setattr(line, "Layer", "DOTE"),
                attempts=30, delay=0.5, label=f"把第 {idx + 1} 根轴线设到 DOTE 图层",
            )
            actual_layer = str(call_with_retry(
                lambda: line.Layer, attempts=30, delay=0.5,
                label=f"回读第 {idx + 1} 根轴线的图层",
            ))
            if actual_layer.upper() != "DOTE":
                raise AcadError(f"实体所在图层回读为 {actual_layer!r}，不是 DOTE。")
            axes.append({"index": idx, "kind": seg["kind"], "offset": seg["offset"], "ok": True,
                         "handle": handle, "layer": actual_layer,
                         "start": [sx, sy], "end": [ex, ey]})
        except Exception as exc:  # noqa: BLE001
            cleaned = False
            if line is not None:
                try:
                    # 只清理本次刚 AddLine 出来、却未通过图层校验的实体。
                    failed_layer = str(call_with_retry(
                        lambda: line.Layer, attempts=10, delay=0.25,
                        label=f"清理前回读第 {idx + 1} 根轴线的图层",
                    ))
                    if failed_layer.upper() != "DOTE":
                        call_with_retry(
                            line.Delete, attempts=10, delay=0.25,
                            label=f"清理第 {idx + 1} 根未完成轴线的 LINE",
                        )
                        cleaned = True
                except Exception:  # noqa: BLE001
                    pass
            entry = {"index": idx, "kind": seg.get("kind"), "offset": seg.get("offset"),
                     "ok": False, "error": f"{type(exc).__name__}: {exc}"[:240], "cleaned": cleaned}
            if handle:
                entry["handle"] = handle
            axes.append(entry)
            errors.append(f"axis {idx}: {entry['error']}")
    regen_ok = True
    try:
        call_with_retry(
            lambda: doc.Regen(1), attempts=30, delay=0.5, label="重生成并刷新新轴网",
        )
    except Exception:  # noqa: BLE001
        regen_ok = False
    try:
        after = call_with_retry(
            lambda: _dote_line_count(doc), attempts=30, delay=0.5,
            label="统计写入后的 DOTE/LINE",
        )
    except Exception as exc:  # noqa: BLE001
        after = None
        errors.append(f"写入后统计 DOTE/LINE 失败：{type(exc).__name__}: {exc}")
    created_count = sum(1 for a in axes if a["ok"])
    delta = (after - before) if after is not None else None
    verified = bool(not errors and regen_ok and after is not None and delta == len(segments) == created_count)
    if not verified:
        if not regen_ok and not errors:
            errors.append("Regen 失败，无法确认 DOTE/LINE 最终状态。")
        elif delta != len(segments) and after is not None:
            errors.append(f"DOTE/LINE 增量 {delta} 与请求轴数 {len(segments)} 不一致。")
    return {
        "ok": verified, "attempted_count": len(segments), "created_count": created_count,
        "failed_count": len(segments) - created_count,
        "partial": 0 < created_count < len(segments), "axes": axes, "errors": errors[:10],
        "layer": "DOTE", "layer_created": layer_created, "regen_ok": regen_ok,
        "dote_lines_before": before, "dote_lines_after": after, "dote_lines_delta": delta,
        "document": _safe_doc_name(doc),
    }


def create_axis_grid_geometry(**kwargs: Any) -> dict[str, Any]:
    """只创建 DOTE 轴线，不发天正标注命令。"""
    geometry = build_axis_geometry(**kwargs)
    return _com(_draw_axes_impl, geometry["segments"], timeout=180.0)
