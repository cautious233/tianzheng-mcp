"""Orthogonal T20 plan grids, rectangular columns, chained dimensions and text."""
import math
from pathlib import Path
import re

import pythoncom
from win32com.client import VARIANT

from t20_openings import evaluate, wait_for_idle
from revision import row_label
from plan_geometry import column_request, number


def point(x, y, z=0.0):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (x, y, z))


def equal(a, b):
    return math.isclose(a, b, rel_tol=0, abs_tol=1e-5)


def layer(doc, name):
    for item in doc.Layers:
        if item.Name.casefold() == name.casefold():
            if item.Lock or item.Freeze or not item.LayerOn:
                raise ValueError(f"Layer {name} is locked, frozen or off.")
            return item.Name
    return doc.Layers.Add(name).Name


def native_dimension(doc,call):
    form = f"""((lambda (old / e f row input)
         {call}
         (setq e (entlast))
         (if (and e (not (equal e old)) (= "TCH_DIMENSION2" (cdr (assoc 0 (entget e)))))
           (cdr (assoc 5 (entget e))) "FAILED")) (entlast))"""
    return evaluate(doc,form)


def dimension(doc, args, created):
    pts = [tuple(map(number,p)) for p in args["points"]]
    if len(pts)<2 or any(len(p)!=2 for p in pts):
        raise ValueError("Provide two or more WCS XY points.")
    dx,dy = pts[1][0]-pts[0][0],pts[1][1]-pts[0][1]
    length = math.hypot(dx,dy)
    offset = number(args.get("offset",1000))
    if not length or not offset:
        raise ValueError("The first two points must be distinct and offset nonzero.")
    ux,uy = dx/length,dy/length
    for p,q in zip(pts,pts[1:]):
        dx,dy = q[0]-p[0],q[1]-p[1]
        if not equal(dx*uy-dy*ux,0) or dx*ux+dy*uy <= 0:
            raise ValueError("Dimension points must follow one straight line in sequence.")
    stations_xy = [(x-offset*uy,y+offset*ux) for x,y in pts]
    pick = [*pts[:2],stations_xy[0],*pts[2:]]
    # Build long chains in the drawing's LISP context without exceeding the CAD command-line limit.
    command = '"TDimMP" ' + " ".join(f'"_non" (trans (list {x} {y} 0.0) 0 1)' for x,y in pick)
    if len(command) < 1350:
        h = native_dimension(doc,f'(command-s {command} "")')
    else:
        # Keep long point lists out of AutoCAD's line editor. Only numeric coordinates enter this file.
        import tempfile
        with tempfile.TemporaryDirectory(prefix="t20-dim-") as folder:
            data = Path(folder) / "points.txt"
            data.write_text("".join(f"({x} {y} 0.0)\n" for x,y in pick),encoding="ascii")
            call = f'''(progn (setq f (open "{data.as_posix()}" "r"))
                (while (setq row (read-line f))
                    (setq input (cons (trans (read row) 0 1) (cons "_non" input))))
                (close f) (apply 'command-s (append (list "TDimMP") (reverse input) (list ""))))'''
            h = native_dimension(doc,call)
    if not re.fullmatch("[0-9A-Fa-f]+",h):
        raise RuntimeError("T20 did not produce a chained dimension.")
    created.append(doc.HandleToObject(h))
    for i in range(0,len(pts),12):
        checks = " ".join(f"(equal (vlax-curve-getPointAtParam e {n}) '({x} {y} 0.0) 0.00001)"
                         for n,(x,y) in enumerate(stations_xy[i:i+12], i))
        if evaluate(doc, f'((lambda (e) (and (= (vlax-curve-getEndParam e) {len(pts)-1}) {checks})) (handent "{h}"))') != "T":
            raise RuntimeError("T20 dimension station or dimension line offset did not match.")
    return {"handle":h, "entity_type":"TCH_DIMENSION2", "segments":len(pts)-1, "offset":offset}


def draw(name,args,doc):
    if name in {"column_create", "column_create_grid"}:
        from native_bridge import call
        return call(doc, name, **column_request(name, args))
    if name == "axis_create":
        from native_bridge import grid
        return grid(doc, args)
    if doc.GetVariable("TILEMODE") != 1 or doc.ReadOnly:
        raise ValueError("Open a writable model-space drawing.")
    if doc.GetVariable("UNDOCTL") & 8 or not doc.GetVariable("UNDOCTL") & 1:
        raise RuntimeError("An independent undo group is needed.")
    created = []
    wait_for_idle(doc)
    doc.StartUndoMark()
    try:
        wait_for_idle(doc)
        if name == "dimension_create":
            result = dimension(doc,args,created)
        else:
            x,y,height = number(args["x"]),number(args["y"]),number(args.get("height",350))
            content = args["content"]
            if height<=0 or not content or any(c in content for c in "\r\n\x00"):
                raise ValueError("Single-line text requires content and positive height.")
            text_layer = layer(doc,"PUB_TEXT")
            o = doc.ModelSpace.AddText(content,point(x,y),height)
            created.append(o)
            o.Layer = text_layer
            if o.TextString != content or not equal(o.Height,height) or not all(equal(a,b) for a,b in zip(o.InsertionPoint,(x,y,0))):
                raise RuntimeError("Text content, height or insertion point did not match.")
            result = {"handle":o.Handle,"entity_type":"TEXT","content":o.TextString,"x":x,"y":y,"height":height}
        return {"success":True,**result}
    except Exception:
        wait_for_idle(doc)
        doc.EndUndoMark()
        if created:
            # Restore any automatic wall junction changes along with the newly added objects.
            evaluate(doc,'(progn (command-s "_.U") "UNDO")')
        raise
    finally:
        if doc.GetVariable("UNDOCTL") & 8:
            wait_for_idle(doc)
            doc.EndUndoMark()
