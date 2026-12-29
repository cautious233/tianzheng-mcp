"""Read native door/window schedules and resize one hosted opening without cloning it."""
import math
import re
from collections import defaultdict

from t20_openings import evaluate, wait_for_idle

# One pass over TCH_OPENING. Never send user strings to Lisp. Record both reactor
# directions and the projected wall station; asymmetric walls need not be centred.
_SCAN = r"""
((lambda (/ s i e d h p k a b q v w wc l g span dist ht r)
 (vl-load-com)
 (setq s (ssget "_X" '((0 . "TCH_OPENING") (410 . "Model")))
       i (if s (sslength s) 0) r (itoa i))
 (repeat i
  (setq e (ssname s (float (setq i (1- i)))) d (entget e)
        h (cdr (assoc 5 d)) p (cdr (assoc 10 d)) k (cdr (assoc 71 d))
        w nil wc 0 l "-" g 0 ht nil span nil dist nil)
  (foreach v d
    (if (and (= 330 (car v)) (cdr v) (setq q (entget (cdr v)))
             (= "TCH_WALL" (cdr (assoc 0 q))))
       (setq w (cdr v) wc (1+ wc))))
  (if (= 1 wc)
   (progn
    (setq q (entget w) l (cdr (assoc 5 q))
          ht (cdr (assoc 39 q)) a (vlax-curve-getStartPoint w) b (vlax-curve-getEndPoint w)
          span (vlax-curve-getDistAtParam w (vlax-curve-getEndParam w))
          dist (if p (vlax-curve-getDistAtPoint w (vlax-curve-getClosestPointTo w p))))
    (if (and a b span (> span 0.00001) (equal span (distance a b) 0.00001) (equal (caddr a) (caddr b) 0.00001))
        (setq g 1))))
  (setq r (strcat r "|" h))
  (foreach v (list k (cdr (assoc 40 d)) (cdr (assoc 41 d))
                   (if (and p a (= 1 wc)) (- (caddr p) (caddr a)))
                   (car p) (cadr p) wc l
                   (if (and (= 1 wc) (member (cons 330 e) q) (= "Model" (cdr (assoc 410 q)))) 1 0)
                   g dist span ht)
    (setq r (strcat r "," (cond ((= (type v) 'STR) v) ((= (type v) 'INT) (itoa v))
             ((numberp v) (rtos v 2 8)) (T "-")))))) r))
"""

EPS = 1e-4
DIMS = ("width", "height", "sill")


def _num(value):
    if value == "-":
        return None
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Non-finite opening property.")
    return value


def parse_scan(raw):
    count, *records = raw.split("|")
    if not count.isdecimal() or int(count) != len(records):
        raise RuntimeError("Incomplete model-space opening scan.")
    rows = {}
    for record in records:
        values = record.split(",")
        handle = values[0].upper()
        if not re.fullmatch("[0-9A-F]{1,16}", handle) or handle in rows:
            raise RuntimeError("Invalid or duplicate opening handle.")
        if len(values) == 1:
            rows[handle] = dict(handle=handle, kind="unknown", issues=["unreadable"])
            continue
        if len(values) != 14:
            raise RuntimeError("Incomplete opening record: " + handle)
        _, kind, w, h, sill, x, y, count, wall, back, straight, along, length, height = values
        row = dict(handle=handle, kind={"0":"door","1":"window"}.get(kind,"other"),
                   width=_num(w), height=_num(h), sill=_num(sill), point=[_num(x),_num(y)],
                   wall_handle=wall if wall != "-" else None, station=_num(along),
                   wall_length=_num(length), wall_height=_num(height), issues=[])
        if row["kind"] == "other":
            row["issues"].append("unsupported_kind")
        if any(v is None for v in row["point"]) or any(row[k] is None for k in DIMS):
            row["issues"].append("missing_properties")
        if int(count) != 1 or back != "1":
            row["issues"].append("invalid_wall_link")
        elif straight != "1" or any(row[k] is None for k in ("station", "wall_length", "wall_height")):
            row["issues"].append("unsupported_wall")
        rows[handle] = row
    return rows


def _geometry(row, neighbors):
    errors = []
    width, height, sill = (row[k] for k in DIMS)
    if width <= 0 or height <= 0 or sill < 0:
        errors.append("invalid_dimensions")
    if min(row["station"], row["wall_length"] - row["station"]) + EPS < width / 2:
        errors.append("past_wall_end")
    if sill + height > row["wall_height"] + EPS:
        errors.append("above_wall")
    for other in neighbors:
        if other["handle"] == row["handle"]:
            continue
        if other["station"] is None or not other["width"]:
            errors.append("unreadable_neighbor")
        elif abs(row["station"] - other["station"]) + EPS < (width + other["width"]) / 2:
            errors.append("overlap:" + other["handle"])
    return errors


def _window(points):
    a, b = points
    if a[0] == b[0] or a[1] == b[1]:
        raise ValueError("Expected two opposite corners of a nonempty WCS rectangle.")
    return [sorted(pair) for pair in zip(a, b)]


def schedule(rows, handles=None, kind="all", window=None, skip=0, limit=50, summary_only=False, mark=None):
    """Summaries cover the entire selection, not just the current page."""
    bounds = _window(window) if window else None
    walls = defaultdict(list)
    for r in rows.values():
        if r.get("wall_handle"):
            walls[r["wall_handle"]].append(r)
    if handles is not None:
        selected = [format(int(h, 16), "X") for h in handles]
        if len(set(selected)) != len(selected) or any(h not in rows for h in selected):
            raise ValueError("Expected distinct model-space opening handles.")
    else:
        selected = sorted(rows, key=lambda h: int(h, 16))
    groups = {}
    specs = defaultdict(set)
    filtered = []
    page, matched, flagged, unlocated, unmeasured = [], 0, 0, 0, 0
    area = 0.
    for handle in selected:
        r = rows[handle]
        if kind != "all" and kind != r["kind"]:
            continue
        if mark is not None and r.get("mark") != mark:
            continue
        if bounds:
            if not r.get("point") or None in r["point"]:
                unlocated += 1
                continue
            if not all(a <= x <= b for (a,b),x in zip(bounds, r["point"])):
                continue
        filtered.append(r)
        if r.get("mark"):
            specs[r["mark"]].add((r["kind"], r.get("plan_symbol"), r.get("model_symbol"),
                                  r.get("width"), r.get("height")))
    for r in filtered:
        issues = list(r["issues"]) or _geometry(r, walls[r["wall_handle"]])
        if r.get("definition_matches") is False:
            issues.append("modified_symbol")
        if r.get("model_definition_matches") is False:
            issues.append("modified_model")
        elif r.get("door_style") and "model_definition_matches" in r and r["model_definition_matches"] is None:
            issues.append("unverified_model")
        if r.get("model_matches_plan") is False:
            issues.append("model_plan_mismatch")
        if r.get("model_fits_opening") is False:
            issues.append("model_size_mismatch")
        if r.get("mark") and len(specs[r["mark"]]) > 1:
            issues.append("conflicting_mark")
        flagged += bool(issues)
        if not summary_only and skip <= matched < skip + limit:
            page.append(dict(r, issues=issues))
        matched += 1
        key = (r["kind"], r.get("mark"), r.get("plan_symbol"), r.get("model_symbol"), *(r.get(k) for k in DIMS))
        if key not in groups:
            groups[key] = dict(kind=r["kind"], **{k:r.get(k) for k in
                (*DIMS,"mark","plan_symbol","door_style","model_symbol","door_model")}, count=0)
        groups[key]["count"] += 1
        if (r.get("width") or 0) > 0 and (r.get("height") or 0) > 0:
            area += r["width"] * r["height"] / 1e6
        else:
            unmeasured += 1
    return dict(success=True, scanned=len(rows), matched=matched, flagged=flagged,
                unlocated=unlocated, unmeasured=unmeasured, nominal_area_m2=round(area, 6),
                groups=list(groups.values()), items=page,
                next_skip=skip+len(page) if not summary_only and skip+len(page)<matched else None)


def plan_update(rows, handle, expected=None, **values):
    h = format(int(handle, 16), "X")
    current = rows.get(h)
    if not current or current["issues"]:
        raise ValueError("Expected an ordinary door/window with a single reciprocal straight-wall link.")
    if not values or not set(values) <= set(DIMS):
        raise ValueError("Set width, height or window sill.")
    if "sill" in values and current["kind"] != "window":
        raise ValueError("Only window sill edits are supported.")
    if expected is not None and (not expected or any(
            k not in DIMS or abs(current[k] - v) > EPS for k, v in expected.items())):
        raise ValueError("Opening dimensions changed since selection.")
    if any(type(v) not in (float, int) or not math.isfinite(v) for v in values.values()):
        raise ValueError("Expected finite dimensions.")
    after = {**current, **values}
    neighbors = [row for row in rows.values() if row.get("wall_handle") == current["wall_handle"]]
    errors = _geometry(after, neighbors)
    if errors:
        raise ValueError("Opening rejected: " + ", ".join(errors))
    return current, after


def _read(doc):
    return parse_scan(evaluate(doc, _SCAN))


def opening_schedule(doc, **args):
    import native_bridge
    rows = _read(doc)
    # Keep drawing text on the UTF-8 JSON channel. Never interpolate it into a
    # Lisp expression or parse labels using comma/pipe delimiters.
    keys = list(rows)
    for start in range(0, len(keys), 256):
        part = keys[start:start+256]
        info = native_bridge.call(doc, "opening_info", handles=part)["items"]
        if [item["handle"] for item in info] != part:
            raise RuntimeError("Drawing changed while reading opening symbols.")
        for h, detail in zip(part, info):
            r = rows[h]
            if detail.get("unreadable"):
                r["issues"].append("unreadable_symbol")
                continue
            if not r["issues"] and (r["kind"] != {0:"door",1:"window"}.get(detail["kind"])
                    or math.dist(detail["point"], r["point"]) > EPS
                    or any(abs(detail[k] - r[k]) > EPS for k in ("width","height"))):
                raise RuntimeError("Opening changed while reading its symbol: " + h)
            r.update(detail["properties"])
            r.update(detail.get("model_check") or {})
            if r.get("door_model") and r.get("model_definition_matches") is not True:
                r["door_model"] = None
            r["definition_matches"] = detail.get("definition_matches")
            if r.get("door_style") and r["definition_matches"] is not True:
                r["door_style"] = None
    return schedule(rows, **args)


def _set(o, old, new):
    # Lower the sill before increasing height, or shrink the window first.
    order = ("sill", "height", "width") if new["sill"] < old["sill"] else ("height", "sill", "width")
    for field in order:
        if abs(old[field] - new[field]) <= EPS:
            continue
        prop = {"sill":"WinSill","height":"Height","width":"Width"}[field]
        setattr(o, prop, float(new[field]))
        if abs(getattr(o, prop) - new[field]) > EPS:
            raise RuntimeError("Property did not round-trip: " + field)


def _matches(actual, wanted):
    return (not actual["issues"] and actual["kind"] == wanted["kind"]
            and actual["wall_handle"] == wanted["wall_handle"]
            and math.dist(actual["point"], wanted["point"]) <= EPS
            and all(abs(actual[k] - wanted[k]) <= EPS for k in DIMS))


def _area(wall):
    try:
        value = float(wall.HoleArea)
        return value if math.isfinite(value) else None
    except (AttributeError, ValueError, TypeError):
        return None


def opening_update(doc, handle, apply=False, expected=None, **values):
    if type(apply) is not bool:
        raise ValueError("apply must be a boolean.")
    rows = _read(doc)
    old, target = plan_update(rows, handle, expected, **values)
    h = old["handle"]
    result = dict(success=True, applied=apply, handle=h, before=old, after=target)
    if not apply:
        return result
    o = doc.HandleToObject(h)
    wall = doc.HandleToObject(old["wall_handle"])
    for obj, kind in ((o, "TDbOpening"), (wall, "TDbWall")):
        if obj.ObjectName != kind or obj.OwnerID != doc.ModelSpace.ObjectID:
            raise ValueError("Opening or host changed.")
        layer = doc.Layers.Item(obj.Layer)
        if layer.Lock or layer.Freeze or not layer.LayerOn:
            raise ValueError("Opening and wall layers must be on, thawed and unlocked.")
    if doc.ReadOnly or doc.GetVariable("TILEMODE") != 1 or doc.GetVariable("UNDOCTL") & 8 or not doc.GetVariable("UNDOCTL") & 1:
        raise RuntimeError("Expected a writable model with an independent undo group.")
    before_area = _area(wall)
    wait_for_idle(doc)
    sill_prop = "WinSill" if old["kind"] == "window" else "DoorSill"
    if any(abs(float(getattr(o, prop)) - old[key]) > EPS
           for key, prop in zip(DIMS, ("Width", "Height", sill_prop))):
        raise RuntimeError("The native opening and wall-relative geometry disagree. No edit was made.")
    doc.StartUndoMark()
    try:
        _set(o, old, target)
        current = _read(doc)
        if current.keys() != rows.keys() or not _matches(current[h], target):
            raise RuntimeError("Door/window geometry or host did not round-trip.")
        if any(r != current[k] for k, r in rows.items() if k != h):
            raise RuntimeError("A different opening changed during the edit.")
        neighbors = [row for row in current.values() if row.get("wall_handle") == old["wall_handle"]]
        if _geometry(current[h], neighbors):
            raise RuntimeError("Door/window clearance check failed.")
        after_area = _area(wall)
        delta = (target["width"]*target["height"] - old["width"]*old["height"]) / 1e6
        if before_area is not None and after_area is not None and abs(after_area-before_area-delta) > 0.011:
            raise RuntimeError("Wall hole area change did not match the opening.")
        result.update(after=current[h], wall_hole_area_before=before_area, wall_hole_area_after=after_area)
    except Exception as problem:
        try:
            actual = _read(doc)[h]
            if not _matches(actual,old):
                _set(o, actual, old)
            if not _matches(_read(doc)[h],old):
                raise RuntimeError("Original dimensions or link missing.")
        except Exception as restore:
            raise RuntimeError("Opening rollback unverified. Inspect the drawing before retrying: "
                               + str(restore)) from problem
        raise RuntimeError("Opening update failed. Original dimensions and link verified: " + str(problem)) from problem
    finally:
        doc.EndUndoMark()
    return result
