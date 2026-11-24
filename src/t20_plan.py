"""Orthogonal T20 plan grids, rectangular columns, chained dimensions and text."""
import math
from pathlib import Path
import re

import pythoncom
from win32com.client import Dispatch, VARIANT

from t20_openings import evaluate, wait_for_idle


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite number.")
    return float(value)


def point(x, y, z=0.0):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, (x, y, z))


def equal(a, b):
    return math.isclose(a, b, rel_tol=0, abs_tol=1e-5)


def stations(origin, spans):
    out = [number(origin)]
    if not spans:
        raise ValueError("Supply at least one spacing in each direction.")
    for v in map(number, spans):
        if v <= 0:
            raise ValueError("Grid spacings must be positive.")
        out.append(number(out[-1] + v))
    return out


def layer(doc, name):
    for item in doc.Layers:
        if item.Name.casefold() == name.casefold():
            if item.Lock or item.Freeze or not item.LayerOn:
                raise ValueError(f"Layer {name} is locked, frozen or off.")
            return item.Name
    return doc.Layers.Add(name).Name


def row_label(index):
    letters = "ABCDEFGHJKLMNPQRSTUVWXY"
    result = ""
    while index:
        index, rem = divmod(index - 1, len(letters))
        result = letters[rem] + result
    return result


def axes(doc, xs, ys, created):
    axes_layer = layer(doc, "DOTE")
    labels_layer = layer(doc, "AXIS_TEXT")
    scale = min(min(b-a for a, b in zip(xs, xs[1:])),
                min(b-a for a, b in zip(ys, ys[1:])))
    radius = min(300.0, scale / 5)
    extension = 3 * radius
    # Keep a project's existing axis linetype. The stock V9 template supplies CENTERX2 (4 units per cycle).
    use_center = (doc.Layers.Item(axes_layer).Linetype.casefold()=="continuous"
                  and any(lt.Name.upper()=="CENTERX2" for lt in doc.Linetypes))
    ltscale = float(doc.GetVariable("LTSCALE"))
    lines, labels = [], []
    specs = [(x, ys[0]-extension, x, ys[-1]+extension, x, ys[0]-extension-radius, str(i))
             for i,x in enumerate(xs, 1)]
    specs += [(xs[0]-extension, y, xs[-1]+extension, y, xs[0]-extension-radius, y, row_label(i))
              for i,y in enumerate(ys, 1)]
    for x1,y1,x2,y2,cx,cy,label_text in specs:
        line = doc.ModelSpace.AddLine(point(x1,y1), point(x2,y2))
        created.append(line)
        line.Layer = axes_layer
        if use_center:
            line.Linetype = "CENTERX2"
            line.LinetypeScale = min(1500.0,scale/2)/(4*ltscale)
        if not all(equal(a,b) for a,b in zip((*line.StartPoint,*line.EndPoint),(x1,y1,0,x2,y2,0))):
            raise RuntimeError("Axis endpoints did not match.")
        lines.append(line.Handle)
        center = point(cx,cy)
        circle = doc.ModelSpace.AddCircle(center, radius)
        created.append(circle)
        circle.Layer = labels_layer
        text = doc.ModelSpace.AddText(label_text, center, min(radius, 2.3*radius/len(label_text)))
        created.append(text)
        text.Layer = labels_layer
        text.Alignment = 10  # acAlignmentMiddleCenter
        text.TextAlignmentPoint = center
        labels.append({"label":text.TextString, "circle":circle.Handle, "text":text.Handle})
    return {"axis_handles":lines, "labels":labels, "x_stations":xs, "y_stations":ys}


def columns(doc, centers, args, created):
    width, depth, height = [number(args.get(k,v)) for k,v in (("width",600),("depth",600),("height",3000))]
    if min(width, depth, height) <= 0:
        raise ValueError("Column dimensions must be positive.")
    raw = evaluate(doc, """((lambda (/ ss i e p out)
        (setq out "P:" ss (ssget "_X" '((0 . "TCH_COLUMN") (410 . "Model"))))
        (repeat (if ss (setq i (sslength ss)) 0)
          (setq e (ssname ss (setq i (1- i))) p (cdr (assoc 11 (entget e))))
          (if (and p (equal (caddr p) 0.0 0.00001))
            (setq out (strcat out (rtos (car p) 2 8) "," (rtos (cadr p) 2 8) "|"))))
        out))""")
    if not raw.startswith("P:"):
        raise RuntimeError("Could not check existing columns.")
    occupied = {tuple(round(float(v),5) for v in pair.split(","))
                for pair in raw[2:].split("|") if pair}
    if any((round(x,5),round(y,5)) in occupied for x,y in centers):
        raise ValueError("An existing column already occupies a requested center.")
    layer(doc, "COLUMN")
    # ObjectDBX deep-clones a rectangular column authored by T20 V9, including its native data.
    db = doc.Application.GetInterfaceObject("ObjectDBX.AxDbDocument.24")
    db.Open(str(Path(__file__).with_name("rect_column_t20.dwg")))
    seed = db.ModelSpace.Item(0)
    if db.ModelSpace.Count != 1 or seed.ObjectName != "TDbColumn":
        raise RuntimeError("Invalid native column template.")
    dispatches = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, (seed,))
    seed.Width, seed.Deep, seed.Height = width, depth, height
    for x,y in centers:
        lo,hi = seed.GetBoundingBox()
        seed.Move(point((lo[0]+hi[0])/2,(lo[1]+hi[1])/2,0), point(x,y))
        # Size and locate in ObjectDBX first: an intermediate column in model space can split a wall.
        objects, _id_pairs = db.CopyObjects(dispatches, doc.ModelSpace)
        col = Dispatch(objects[0])
        created.append(col)
        lo,hi = col.GetBoundingBox()
        actual = [col.Width,col.Deep,col.Height,lo[0],hi[0],lo[1],hi[1]]
        target = [width,depth,height,x-width/2,x+width/2,y-depth/2,y+depth/2]
        if col.ObjectName != "TDbColumn" or not all(equal(a,b) for a,b in zip(actual,target)):
            raise RuntimeError(f"Column position or size did not match at {(x,y)}.")
    return {"entity_type":"TCH_COLUMN", "handles":[o.Handle for o in created], "count":len(centers),
            "width":width,"depth":depth,"height":height}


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
    if doc.GetVariable("TILEMODE") != 1 or doc.ReadOnly:
        raise ValueError("Open a writable model-space drawing.")
    if doc.GetVariable("UNDOCTL") & 8 or not doc.GetVariable("UNDOCTL") & 1:
        raise RuntimeError("An independent undo group is needed.")
    created = []
    wait_for_idle(doc)
    doc.StartUndoMark()
    try:
        wait_for_idle(doc)
        if name in ("axis_create","column_create_grid"):
            xs = stations(args.get("origin_x",0),args["bays"])
            ys = stations(args.get("origin_y",0),args["depths"])
            if name == "axis_create":
                result = axes(doc,xs,ys,created)
            else:
                result = columns(doc,[(x,y) for x in xs for y in ys],args,created)
        elif name == "column_create":
            result = columns(doc,[(number(args["cx"]),number(args["cy"]))],args,created)
        elif name == "dimension_create":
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
