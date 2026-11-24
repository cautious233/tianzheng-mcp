"""Draw T20 walls and verify continuous coverage across native column and wall junctions."""
import math
from t20_openings import evaluate, wait_for_idle


def on_line(doc,p,q):
    form = f"""((lambda (p q / ss i e a b delta len unit a1 b1 found)
        (vl-load-com)
        (setq delta (mapcar '- q p) len (distance p q)
              unit (mapcar '(lambda (v) (/ v len)) delta)
              found "" ss (ssget "_X" '((0 . "TCH_WALL") (410 . "Model"))))
        (repeat (if ss (setq i (sslength ss)) 0)
          (setq e (ssname ss (setq i (1- i)))
                a (vlax-curve-getStartPoint e) b (vlax-curve-getEndPoint e)
                a1 (apply '+ (mapcar '* unit (mapcar '- a p)))
                b1 (apply '+ (mapcar '* unit (mapcar '- b p))))
          (if (and (equal a (mapcar '+ p (mapcar '(lambda (v) (* a1 v)) unit)) 0.00001)
                   (equal b (mapcar '+ p (mapcar '(lambda (v) (* b1 v)) unit)) 0.00001)
                   (equal (distance a b) (vlax-curve-getDistAtParam e (vlax-curve-getEndParam e)) 0.00001)
                   (> (min len (max a1 b1)) (+ 0.00001 (max 0.0 (min a1 b1)))))
            (setq found (strcat found (cdr (assoc 5 (entget e))) "," (rtos a1 2 8) "," (rtos b1 2 8) "|"))))
        (strcat "W:" found)) (list {p[0]} {p[1]} 0.0) (list {q[0]} {q[1]} 0.0))"""
    raw = evaluate(doc,form)
    if not raw.startswith("W:"):
        raise RuntimeError("Could not read wall centerlines.")
    parts = []
    for item in raw[2:].strip("|").split("|") if raw[2:] else ():
        handle,start,end = item.split(",")
        parts.append((float(start),float(end),handle))
    return sorted(parts,key=lambda row:min(row[:2]))


def coverage(doc,p,q):
    parts = on_line(doc,p,q)
    last = 0.0
    for a,b,_ in parts:
        if not math.isclose(min(a,b),last,rel_tol=0,abs_tol=1e-5):
            raise RuntimeError("Wall centerline has a gap, overlap or extension.")
        last=max(a,b)
    if not math.isclose(last,math.dist(p,q),rel_tol=0,abs_tol=1e-5):
        raise RuntimeError("Wall did not cover the requested centerline.")
    return parts


def wall_segments(name,args,doc):
    if name=="wall_create_rect":
        x,y,w,d = (args[k] for k in ("x","y","width","depth"))
        if w<=0 or d<=0:
            raise ValueError("Rectangle dimensions must be positive.")
        points=[(x,y),(x+w,y),(x+w,y+d),(x,y+d),(x,y)]
    else:
        points=args["points"]
    if len(points)<2 or any(len(p)!=2 or not all(math.isfinite(v) for v in p) for p in points):
        raise ValueError("Supply at least two finite WCS XY points.")
    edges=list(zip(points,points[1:]))
    if any(math.dist(p,q)<=1e-5 for p,q in edges):
        raise ValueError("Consecutive points must be distinct.")
    if doc.ReadOnly or doc.GetVariable("TILEMODE")!=1:
        raise ValueError("Open a writable model-space drawing.")
    width,height=args.get("thickness",240),args.get("height",3000)
    left=args.get("left_offset",width-args["right_offset"] if "right_offset" in args else width/2)
    right=args.get("right_offset",width-left)
    if not all(math.isfinite(v) for v in (width,height,left,right)) or min(width,height)<=0 or min(left,right)<0 or not math.isclose(left+right,width):
        raise ValueError("Wall offsets must be nonnegative and add up to a positive thickness; height must be positive.")
    for p,q in edges:
        if on_line(doc,p,q):
            raise ValueError("Requested path overlaps an existing wall.")
    if doc.GetVariable("UNDOCTL") & 8 or not doc.GetVariable("UNDOCTL") & 1:
        raise RuntimeError("An independent undo group is needed to preserve existing junctions.")
    wait_for_idle(doc)
    doc.StartUndoMark()
    changed=False
    try:
        for p,q in edges:
            if on_line(doc,p,q):
                raise ValueError("Requested wall segments overlap each other.")
            cmd=f'(command-s "TGWall" "_non" (trans (list {p[0]} {p[1]} 0.0) 0 1) "_non" (trans (list {q[0]} {q[1]} 0.0) 0 1) "" "")'
            old=evaluate(doc,'(if (entlast) (cdr (assoc 5 (entget (entlast)))) "EMPTY")')
            after=evaluate(doc,f'(progn {cmd} (if (entlast) (cdr (assoc 5 (entget (entlast)))) "EMPTY"))')
            changed |= old!=after
            for a,b,h in coverage(doc,p,q):
                o=doc.HandleToObject(h)
                o.LeftWidth,o.RightWidth,o.Height = (left,right,height) if b>a else (right,left,height)
        handles=[]
        for p,q in edges:
            for a,b,h in coverage(doc,p,q):
                o=doc.HandleToObject(h)
                want=(left,right,height) if b>a else (right,left,height)
                if not all(math.isclose(actual,v,rel_tol=0,abs_tol=1e-5)
                           for actual,v in zip((o.LeftWidth,o.RightWidth,o.Height),want)):
                    raise RuntimeError("Native wall dimensions did not match.")
                handles.append(h)
    except Exception:
        doc.EndUndoMark()
        if changed:
            evaluate(doc,'(progn (command-s "_.U") "UNDO")')
            if any(on_line(doc,p,q) for p,q in edges):
                raise RuntimeError("Wall rollback unverified. Inspect the drawing before retrying.")
        raise
    doc.EndUndoMark()
    return {"success":True,"segments":len(edges),"entity_count":len(handles),"handles":handles,
            "entity_type":"TCH_WALL","width":width,"left":left,"right":right,"height":height}
