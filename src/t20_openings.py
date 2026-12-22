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


def evaluate(doc, form):
    with tempfile.TemporaryDirectory(prefix="t20-opening-") as folder:
        reply = Path(folder) / "result.txt"
        form = " ".join(line.strip() for line in form.splitlines())
        doc.SendCommand(
            f'((lambda (/ r f) (setq r {form} '
            f'f (open "{reply.as_posix()}" "w")) '
            '(princ r f) (close f)))\n'
        )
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


def insert_opening(name, args, doc):
    door = name == "door_insert"
    x, y = args["wall_x"], args["wall_y"]
    width = args.get("width", 900 if door else 1800)
    height = args.get("height", 2100 if door else 1500)
    sill = 0 if door else args.get("sill", 900)
    if not all(type(v) in (int, float) and math.isfinite(v) for v in (x, y, width, height, sill)):
        raise ValueError("Coordinates and dimensions must be finite numbers.")
    if width <= 0 or height <= 0 or sill < 0:
        raise ValueError("Width and height must be positive and sill nonnegative.")
    if doc.GetVariable("TILEMODE") != 1:
        raise ValueError("Open model space before inserting openings.")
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
    doc.StartUndoMark()
    try:
        result = evaluate(doc, create)
    finally:
        doc.EndUndoMark()
    match = re.fullmatch(r"O:([0-9A-Fa-f]+):([0-9A-Fa-f]+):(.*)", result)
    if not match:
        raise RuntimeError(result)
    return {"success": True, "entity_type": "TCH_OPENING", "kind": "door" if door else "window",
            "handle": match[2], "wall_handle": match[1], "wall_x": x, "wall_y": y,
            "width": width, "height": height, "sill": sill, **plan_display(doc, match[2], match[3])}
