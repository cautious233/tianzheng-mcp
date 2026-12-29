"""Typed calls into the in-process T20 extension through the existing desktop worker."""
import base64
import json
import math
from pathlib import Path
import tempfile

from plan_geometry import axis_positions, correct_side
from t20_openings import evaluate


def request_form(path):
    # Neither text nor drawing data becomes executable Lisp. Keep SendCommand
    # short even for hundreds of points, and keep non-ASCII labels lossless.
    return f"""((lambda (/ f row raw part out)
      (cond
       ((not (eq (type T20MCPV1) 'EXRXSUBR)) "NO_PLUGIN")
       ((not (setq f (open "{path.as_posix()}" "r"))) "NO_INPUT")
       (T (setq raw "" out "")
          (while (setq row (read-line f)) (setq raw (strcat raw row)))
          (close f)
          (foreach part (T20MCPV1 raw) (setq out (strcat out part)))
          out))))"""


def call(doc, action, *, _new_opening=False, _new_axes=False, **params):
    import win32process
    pid = win32process.GetWindowThreadProcessId(int(doc.Application.HWND))[1]
    target = str(doc.FullName or doc.Name)
    payload = dict(params, action=action, target=target, pid=pid)
    # A 1.4 extension silently ignores unknown JSON fields. Never let it accept
    # the plan half of a linked write or report a spurious successful preview.
    if action == "edit_opening_symbols":
        payload["action"] = "edit_opening_symbols_v2"
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    data = base64.b64encode(raw.encode("utf-8")).decode("ascii")
    if len(data) > 262144:
        raise ValueError("Split the native request into smaller batches.")
    from addons import PREVIEWS
    preview = action in PREVIEWS and params.get("apply", False) is False
    if not preview and action not in {"status", "read_section", "axis_links", "parking_links", "audit_links",
                                      "find_text", "list_plot_media", "list_door_styles", "opening_info", "column_info"}:
        undo = doc.GetVariable("UNDOCTL")
        own_group = ((_new_opening and action == "edit_opening_symbols") or
                     (_new_axes and action in {"axis_create", "number_axes", "sync_axes"}))
        if doc.ReadOnly or doc.GetVariable("TILEMODE") != 1 or (undo & 8 and not own_group) or not undo & 1:
            raise RuntimeError("A writable model and an independent undo group are required.")
    with tempfile.TemporaryDirectory(prefix="t20-native-") as folder:
        path = Path(folder) / "in.txt"
        path.write_text("\n".join(data[i:i+192] for i in range(0, len(data), 192)), encoding="ascii")
        encoded = evaluate(doc, request_form(path))
    if encoded == "NO_PLUGIN":
        raise RuntimeError("T20 native extension unavailable. Install native/install.py and restart T20.")
    if encoded == "NO_INPUT":
        raise RuntimeError("CAD could not open the temporary request.")
    try:
        result = json.loads(base64.b64decode(encoded, validate=True))
    except (ValueError, UnicodeError) as exc:
        raise RuntimeError("Incomplete response. Inspect the drawing before retrying.") from exc
    if not result.get("success"):
        raise RuntimeError(result.get("error", "Native operation failed."))
    return result


def _axis_style(doc):
    names = {style.Name.upper() for style in doc.TextStyles}
    return next((name for name in ("_TCH_AXIS", "_TCH_DIM") if name in names), None)


def _numbered(doc, action, **params):
    """A new DWG can receive its T20 styles only after the first command ends."""
    if _axis_style(doc):
        return call(doc, action, **params)
    undo = doc.GetVariable("UNDOCTL")
    if doc.ReadOnly or doc.GetVariable("TILEMODE") != 1 or undo & 8 or not undo & 1:
        raise RuntimeError("A writable model and an independent undo group are required.")
    doc.StartUndoMark()
    try:
        result = call(doc, action, _new_axes=True, **params)
        try:
            style = _axis_style(doc)
            if not style:
                raise RuntimeError("T20 has not registered a drawing text style yet.")
            # A later numbering pass must inherit the opposite end. Do not
            # reformat any previously existing bubble on the same axis.
            fresh = {item["bubble"] for item in result["labels"]}
            axes = call(doc, "axis_links", handles=result["axis_handles"])["axes"]
            if not fresh or not fresh.issubset(label["bubble"] for a in axes for label in a["labels"]):
                raise RuntimeError("Missing newly bound axis label.")
            single = [a["axis"] for a in axes if len(a["labels"]) == 1 and
                      a["labels"][0]["bubble"] in fresh and a["labels"][0]["text_style"] != style]
            if single:
                repaired = call(doc, "sync_axes", _new_axes=True, handles=single, text_style=style)
                if ([a["axis"] for a in repaired["axes"]] != single or
                        any(len(a["labels"]) != 1 or a["labels"][0]["text_style"] != style
                            for a in repaired["axes"])):
                    raise RuntimeError("First drawing axis style did not round-trip.")
        except Exception as err:
            # Axis creation has already committed. Return its real handles to
            # prevent clients repeating it after a secondary formatting error.
            result["warning"] = "轴号已创建。请核对文字样式，勿重复建轴。 " + str(err)
        return result
    finally:
        doc.EndUndoMark()


def grid(doc, args):
    from plan_geometry import stations
    from t20_plan import row_label
    xs = stations(args.get("origin_x", 0), args["bays"])
    ys = stations(args.get("origin_y", 0), args["depths"])
    gap = min(b-a for values in (xs, ys) for a, b in zip(values, values[1:]))
    radius = args.get("radius", min(500.0, gap / 5))
    offset = args.get("offset", 2.2 * radius)
    ext = args.get("extension", 3.0 * radius)
    specs = [dict(start=[x, ys[0]-ext], end=[x, ys[-1]+ext], label=str(i), endpoint=0)
             for i, x in enumerate(xs, 1)]
    specs += [dict(start=[xs[0]-ext, y], end=[xs[-1]+ext, y], label=row_label(i), endpoint=0)
              for i, y in enumerate(ys, 1)]
    scale = min(1500.0, gap / 2) / (4.0 * float(doc.GetVariable("LTSCALE")))
    result = _numbered(doc, "axis_create", axes=specs, radius=radius, offset=offset, ltscale=scale)
    return dict(result, x_stations=xs, y_stations=ys)


def axis_specs(lines, side, offset, labels, start, row_label):
    if side in {"start", "end"}:
        if labels is None:
            labels = [str(i) for i in range(start, start + len(lines))]
        if (len(labels) != len(lines) or len({h.upper() for h, _, _ in lines}) != len(lines)
                or any(not label.strip() or len(label) > 32 for label in labels)):
            raise ValueError("Provide one non-empty number per distinct axis.")
        result = []
        for (handle, a, b), label in zip(lines, labels):
            if abs(a[2]) > 1e-7 or abs(b[2]) > 1e-7 or not math.dist(a, b) > 0.001:
                raise ValueError("Expected a non-zero axis at Z=0.")
            result.append(dict(handle=handle, start=a[:2], end=b[:2], label=label,
                               endpoint=0 if side == "start" else 1))
        return result
    if side not in {"north", "south", "east", "west"}:
        raise ValueError("Unknown numbering side.")
    items = axis_positions(lines, side, offset, labels, start, row_label)
    lookup = {h: (a[:2], b[:2]) for h, a, b in lines}
    specs = []
    for h, center, label in items:
        a, b = lookup[h]
        endpoint = 0 if math.dist(center, a) < math.dist(center, b) else 1
        specs.append(dict(handle=h, start=a, end=b, label=label, endpoint=endpoint))
    return specs


def number_axes(doc, handles, side, labels=None, start=1, offset=None, radius=None,
                axis_template=None, text_template=None):
    from t20_plan import row_label
    # A legacy template may supply sizing only. Never copy the detached text.
    if axis_template:
        seed = doc.HandleToObject(axis_template)
        if seed.OwnerID != doc.ModelSpace.ObjectID or seed.ObjectName != "TDbAxisLabelSet":
            raise ValueError("Expected a model-space TDbAxisLabelSet.")
        if radius is None:
            radius = float(seed.Radius) * float(seed.Scale)
        if offset is None:
            offset = radius + float(seed.LeaderLen1) * float(seed.Scale)
    if radius is None:
        radius = 500.0
    if offset is None:
        offset = 2.2 * radius
    if not 0 < radius <= offset:
        raise ValueError("Offset to circle center must be at least its radius.")
    lines = []
    for h in handles:
        o = doc.HandleToObject(h)
        if o.OwnerID != doc.ModelSpace.ObjectID or o.ObjectName != "AcDbLine" or o.Layer.upper() != "DOTE":
            raise ValueError("Only model-space DOTE lines are accepted.")
        lines.append((h, o.StartPoint, o.EndPoint))
    specs = axis_specs(lines, side, offset, labels, start, row_label)
    return _numbered(doc, "number_axes", axes=specs, radius=radius, offset=offset)


def section(doc, args):
    if not 2 <= len(args["points"]) <= 255:
        raise ValueError("T20 V9 can persist 2–255 section vertices, including both ends.")
    result = call(doc, "native_section", **args)
    props = result["properties"]
    if (len(props["points"]) != len(args["points"]) or
            any(math.dist(a, b) > 0.001 for a, b in zip(props["points"], args["points"])) or
            not correct_side(props["points"], props["angles"][0], args["direction"]) or
            props["Text"] != args["text"]):
        raise RuntimeError("Section readback mismatch. Inspect the drawing before retrying.")
    return result
