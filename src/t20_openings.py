"""Insert a hosted T20 V9 opening at a WCS wall-axis point (millimetres)."""
import math
import re
import tempfile
import time
from pathlib import Path


def wait_for_idle(doc):
    import pythoncom
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        time.sleep(0.08)
        try:
            if doc.Application.GetAcadState().IsQuiescent and doc.GetVariable("CMDACTIVE") == 0:
                return
        except (pythoncom.com_error, AttributeError):
            pass
    raise RuntimeError("AutoCAD has not returned to its command prompt.")


def checked_command(command):
    """Keep generated expressions below the T20 V9 command-line buffer.

    Passing a long expression or splitting one across SendCommand lines can
    hang the host. Large data belongs in the typed bridge or a points file.
    """
    if len(command.encode("utf-8")) > 1900:
        raise ValueError("CAD command too long. Split the request or use a typed MCP tool.")
    return command


def evaluate(doc, form):
    with tempfile.TemporaryDirectory(prefix="t20-opening-") as folder:
        reply = Path(folder) / "result.txt"
        form = " ".join(line.strip() for line in form.splitlines())
        command = (
            f'((lambda (/ r f) (setq r {form} '
            f'f (open "{reply.as_posix()}" "w")) '
            '(princ r f) (close f)))'
        )
        doc.SendCommand(checked_command(command) + "\n")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if reply.exists():
                result = reply.read_text(encoding="mbcs", errors="replace").strip()
                if result:
                    wait_for_idle(doc)
                    return result
            time.sleep(0.05)
    raise RuntimeError("T20 returned no result. Inspect the last undo group before retrying.")


# The wall axis may be offset from the opening centre on an asymmetric wall.
FIND_WALL = """
((lambda (q width top / ss i e a b hit along span found props pair child op center dist occupied)
   (vl-load-com)
   (setq ss (ssget "_X" '((0 . "TCH_WALL") (410 . "Model"))))
   (repeat (if ss (setq i (sslength ss)) 0)
     (setq e (ssname ss (setq i (1- i)))
           a (vlax-curve-getStartPoint e) b (vlax-curve-getEndPoint e)
           hit (vlax-curve-getClosestPointTo e (list (car q) (cadr q) (caddr a))))
     (if (and hit (equal q (list (car hit) (cadr hit)) 0.00001))
       (setq found (cons e found))))
   (cond
     ((null found) "No native wall axis at that WCS XY.")
     ((cdr found) "Multiple wall axes meet at that WCS XY.")
     (T
       (setq e (car found) a (vlax-curve-getStartPoint e) b (vlax-curve-getEndPoint e)
             span (vlax-curve-getDistAtParam e (vlax-curve-getEndParam e))
             along (distance q (list (car a) (cadr a))) props (entget e))
       (foreach pair props
         (if (and (= (car pair) 330)
                  (setq child (entget (cdr pair))) (= "TCH_OPENING" (cdr (assoc 0 child))))
           (progn
             (setq op (cdr (assoc 10 child))
                   center (vlax-curve-getClosestPointTo e op)
                   dist (vlax-curve-getDistAtPoint e center))
             (if (< (abs (- along dist)) (- (/ (+ width (cdr (assoc 40 child))) 2.0) 0.00001))
               (setq occupied T)))))
       (cond
         ((or (not (equal span (distance a b) 0.00001)) (not (equal (caddr a) (caddr b) 0.00001)))
          "Only straight horizontal walls are supported.")
         ((or (< along (/ width 2.0)) (< (- span along) (/ width 2.0))) "Opening exceeds wall ends.")
         ((> top (vlax-get (vlax-ename->vla-object e) 'Height)) "Opening exceeds wall height.")
         (occupied "Opening overlaps an existing hosted opening.")
         (T (strcat "W:" (cdr (assoc 5 props))))))))
 (list {x} {y}) {width} {top})
"""


def plan_display(doc, handle, symbol):
    """Report the host-selected plan symbol. Never edit the user's door library."""
    detail = {"plan_symbol": symbol or None}
    try:
        low, high = doc.HandleToObject(handle).GetBoundingBox()
        spans = [abs(high[i] - low[i]) for i in (0, 1)]
        if not all(math.isfinite(v) for v in spans):
            raise ValueError("Non-finite extent")
        detail["plan_extents_xy"] = spans
        if min(spans) <= 0.001:
            detail["display_warning"] = "当前门窗平面投影在一个方向无宽度，请核对天正门窗样式及开启线。"
    except Exception:
        # The insert and wall references have already been verified. A display
        # diagnostic failure must not make clients repeat an existing opening.
        detail["display_warning"] = "洞口已插入，未取得平面显示范围，请核对图面。"
    return detail


def _finish_symbol(doc, wall, handle, symbol, options):
    """Configure only the just-created native object in its existing undo group."""
    import native_bridge
    try:
        reply = native_bridge.call(doc, "edit_opening_symbols", _new_opening=True, apply=True,
                                   openings=[dict(handle=handle, expected_symbol=symbol, **options)])
        row, = reply["rows"]
        if row["handle"] != handle or row["wall_handle"] != wall or not reply.get("applied"):
            raise RuntimeError("Wrong opening readback.")
        return row["after"]
    except Exception as error:
        # Only the handle and host captured from this call reach this cleanup.
        # Never delete an existing door, a different active drawing or a guessed entlast.
        try:
            wait_for_idle(doc)
            if str(doc.Application.ActiveDocument.FullName).casefold() != str(doc.FullName).casefold():
                raise RuntimeError("The drawing changed.")
            status = evaluate(doc, f"""((lambda (e w / d)
              (if (and e w (setq d (entget e)) (= (cdr (assoc 0 d)) "TCH_OPENING")
                       (member (cons 330 w) d) (member (cons 330 e) (entget w)) (entdel e)
                       (not (entget e)) (not (member (cons 330 e) (entget w))))
                  "removed" "unverified")) (handent "{handle}") (handent "{wall}"))""")
            if status != "removed":
                raise RuntimeError("Door or wall references remain.")
        except Exception as cleanup:
            raise RuntimeError(f"Inspect opening {handle} on wall {wall} before retrying. "
                               f"Rollback unverified: {cleanup}") from error
        raise RuntimeError(f"Opening symbol rejected. New opening removed: {error}") from error


def validate_mark(mark):
    """Match the native string contract before an opening or parent wall is made."""
    if (not isinstance(mark, str) or (mark and not mark.strip())
            or re.search(r"[\x00-\x1f\x7f-\x9f]", mark)
            or len(mark.encode("utf-16-le")) > 128):
        raise ValueError("Expected one opening mark of up to 64 UTF-16 units, or an empty string to clear.")


def validate_door_model(args):
    style, family = args.get("door_style"), args.get("door_model")
    if family in (None, "auto", "keep") or style is None:
        return
    if (style == "rolling_center") != (family == "rolling"):
        raise ValueError("Incompatible 2D door type and 3D door family.")


def insert_opening(name, args, doc):
    if "mark" in args:
        validate_mark(args["mark"])
    door = name == "door_insert"
    if door:
        validate_door_model(args)
    x, y = args["wall_x"], args["wall_y"]
    width = args.get("width", 900 if door else 1800)
    height = args.get("height", 2100 if door else 1500)
    sill = 0 if door else args.get("sill", 900)
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (x, y, width, height, sill)):
        raise ValueError("Coordinates and dimensions must be finite numbers.")
    if width <= 0 or height <= 0 or sill < 0:
        raise ValueError("Width and height must be positive and sill nonnegative.")
    undo = doc.GetVariable("UNDOCTL")
    if doc.ReadOnly or doc.GetVariable("TILEMODE") != 1 or undo & 8 or not undo & 1:
        raise RuntimeError("A writable model and an independent undo group are required.")
    wall = evaluate(doc, FIND_WALL.format(x=x, y=y, width=width, top=height + sill))
    if not re.fullmatch(r"W:[0-9a-fA-F]+", wall):
        raise ValueError(wall)
    wall = wall[2:]
    command = "TGDoor" if door else "TGWindow"
    sill_property = "DoorSill" if door else "WinSill"
    # Capture the new entity synchronously, then check both native 330 links.
    create = f"""
    ((lambda (old wall p / e ed o err pos axis station)
       (setq err (vl-catch-all-apply 'command-s (list "{command}" "_non" (trans p 0 1) "" ""))
             e (entlast) ed (entget e))
       (if (or (equal old e) (/= (cdr (assoc 0 ed)) "TCH_OPENING"))
         "T20 did not create a native opening."
         (progn
           (setq o (vlax-ename->vla-object e)
                 err (vl-catch-all-apply
                   '(lambda ()
                      (if (and (member (cons 330 wall) ed) (member (cons 330 e) (entget wall))
                               (= {0 if door else 1} (cdr (assoc 71 ed))))
                        (progn
                          (vlax-put o 'Width {width})
                          (vlax-put o 'Height {height})
                          (if (not (equal {sill} (vlax-get o '{sill_property}) 0.00001))
                            (vlax-put o '{sill_property} {sill}))
                          (setq ed (entget e) pos (cdr (assoc 10 ed))
                                axis (vlax-curve-getClosestPointTo wall pos)
                                station (vlax-curve-getClosestPointTo wall p))
                          (and (equal axis station 0.00001)
                               (equal {width} (cdr (assoc 40 ed)) 0.00001)
                               (equal {height} (cdr (assoc 41 ed)) 0.00001)
                               (equal {sill} (vlax-get o '{sill_property}) 0.00001)
                               (member (cons 330 wall) ed)
                               (member (cons 330 e) (entget wall)))))) nil))
           (if (and err (not (vl-catch-all-error-p err)))
             (strcat "O:" (cdr (assoc 5 (entget wall))) ":" (cdr (assoc 5 ed)) ":"
                     (if (assoc 1 ed) (cdr (assoc 1 ed)) ""))
             (progn
               (entdel e)
               (if (or (entget e) (member (cons 330 e) (entget wall)))
                 "Rollback unverified. Inspect the last undo group before retrying."
                 "T20 rejected the requested kind, position, host or dimensions. New opening removed."))))))
      (entlast) (handent "{wall}") (list {x} {y} (caddr (vlax-curve-getStartPoint (handent "{wall}")))))
    """
    options = {k:args[k] for k in ("mark","mark_visible","mark_height","door_style","door_model","mirror") if k in args}
    if "door_style" not in options and options.get("door_model") == "keep":
        options.pop("door_model")
    if "door_style" in options or "door_model" in options:
        import native_bridge
        styles = native_bridge.call(doc, "list_door_styles")
        if options.get("door_model") != "keep" and not styles.get("model_library_verified"):
            raise RuntimeError("Missing T20 3D library or mismatched extension. No opening created.")
    if "door_style" in options:
        target = next((s for s in styles.get("styles", []) if s["door_style"] == options["door_style"]), None)
        if not styles.get("library_verified") or target is None:
            raise RuntimeError("The requested T20 door library style is unavailable.")
        if target["in_drawing"] and target["definition_matches"] is not True:
            raise RuntimeError("An existing door definition has been customized. No opening created.")
        family = options.get("door_model", "auto")
        if family != "keep":
            model = next((m for m in styles["models"] if
                          (m["model_symbol"] == target["default_model_symbol"] if family == "auto" else
                           m["leaves"] == target["leaves"] and m["door_model"] == family)), None)
            if model is None or (model["in_drawing"] and model["definition_matches"] is not True):
                raise RuntimeError("Missing or modified 3D door definition. No opening created.")
    doc.StartUndoMark()
    try:
        result = evaluate(doc, create)
        match = re.fullmatch(r"O:([0-9A-Fa-f]+):([0-9A-Fa-f]+):(.*)", result)
        if not match:
            raise RuntimeError(result)
        properties = _finish_symbol(doc, match[1], match[2], match[3], options) if options else {}
    finally:
        doc.EndUndoMark()
    return {"success": True, "entity_type": "TCH_OPENING", "kind": "door" if door else "window",
            "handle": match[2], "wall_handle": match[1], "wall_x": x, "wall_y": y,
            "width": width, "height": height, "sill": sill, **properties,
            **plan_display(doc, match[2], properties.get("plan_symbol", match[3]))}
