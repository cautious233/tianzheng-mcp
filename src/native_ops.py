"""T20 native symbols and object checks from the model-space redraw workflow."""
from t20_openings import evaluate, wait_for_idle
from t20_structure import new_entity, pos, room_rows, vertices, same_points
from t20_plan import point
from t20_arch_mcp import tianzheng_query

SYMBOLS = {
    "native_leader": ("TLeader", "TCH_MULTILEADER"),
    "native_elevation": ("TMElev", "TCH_ELEVATION"),
    "native_section": ("TSection", "TCH_SYMB_SECTION"),
    "native_index": ("TSECTINDEX", "TCH_INDEXPOINTER"),
    "step_create": ("TStep", "TCH_STEP"),
    "ramp_create": ("TAscent", "TCH_ASCENT"),
    "balcony_create": ("TBalcony", "TCH_BALCONY"),
}

HOSTS = """((lambda (/ s i e a b hit bad)
 (setq s (ssget "_X" '((0 . "TCH_OPENING") (410 . "Model"))) bad "")
 (repeat (if s (setq i (sslength s)) 0)
  (setq e (ssname s (setq i (1- i))) hit nil)
  (foreach a (entget e)
   (if (and (= 330 (car a)) (= "TCH_WALL" (cdr (assoc 0 (setq b (entget (cdr a)))))) (member (cons 330 e) b))
    (setq hit T)))
  (if (not hit) (setq bad (strcat bad " " (cdr (assoc 5 (entget e)))))))
 (strcat (itoa (if s (sslength s) 0)) bad)))"""


def audit(doc):
    count, *missing = evaluate(doc, HOSTS).split()
    stairs = evaluate(doc, """((lambda (/ s i e p o a)
      (vl-load-com) (setq s (ssget "_X" '((0 . "TCH_MULTISTAIR") (410 . "Model"))) a "STEPS")
      (repeat (if s (setq i (sslength s)) 0)
       (setq e (ssname s (setq i (1- i))) o (vlax-ename->vla-object e)
             a (strcat a " " (cdr (assoc 5 (entget e))) ":" (itoa (fix (vlax-get o 'StepNum))))))
      a))""").split()
    if stairs[0] != "STEPS":
        raise RuntimeError("Cannot read stairs")
    return dict(success=not missing, openings=int(count), invalid_hosts=missing,
                stair_steps={h:int(n) for h,n in (p.split(":") for p in stairs[1:])},
                types=tianzheng_query.entity_type_histogram())


def properties(obj, values):
    readback = {}
    for key, value in values.items():
        setattr(obj, key, value)
        current = getattr(obj, key)
        if isinstance(value, float):
            if abs(float(current)-value)>1e-5:
                raise RuntimeError("Property mismatch: " + key)
        elif str(current) != str(value):
            raise RuntimeError("Property mismatch: " + key)
        readback[key] = current
    return readback


def create(d, name, args):
    z = float(args.get("height",3.0))
    if name == "native_text":
        src = d.HandleToObject(args["template_handle"])
        if src.ObjectName != "TDbText" or src.OwnerID != d.ModelSpace.ObjectID:
            raise ValueError("Expected a model-space TDbText handle")
        obj = src.Copy()
        p = vertices(d, obj, 10)[0]
        obj.Move(point(*p),point(*args["point"]))
        values = {"Text":args["text"]}
        if "height" in args:
            values["Height"] = z
        props = properties(obj, values)
        if not same_points(vertices(d,obj,10)[:1],[args["point"]]):
            raise RuntimeError("Text insertion mismatch.")
        return obj, "TCH_TEXT", props
    cmd, kind = SYMBOLS[name]
    pts = args["points"] if "points" in args else [args["point"]]
    if len({tuple(p) for p in pts}) != len(pts):
        raise ValueError("Expected distinct points.")
    if evaluate(d,f'(if (getcname "{cmd}") "YES" "NO")') != "YES":
        raise ValueError(cmd+" is not registered. No GUI fallback.")
    seq = " ".join('"_non" '+pos(*p) for p in pts)
    if name == "native_section":
        seq += (' "" ' if len(pts) > 2 else ' ') + '"_non" '+pos(*args["direction"])
    obj = new_entity(d, f'(command-s "{cmd}" {seq} "" "")',kind)
    props = {}
    if name == "native_leader":
        props = dict(UpText=args["text"],DownText=args.get("below",""),Height=z)
    if name == "native_elevation":
        props = dict(Text=args["text"],TextHeight=z)
    if name == "native_index":
        props = dict(IndexLabel=args["index"],DrawingLabel=args["sheet"],Height=z)
    if name == "native_section":
        props = dict(Text=args["text"])
        if not same_points(vertices(d,obj,10),pts):
            raise RuntimeError("Continuous section path mismatch.")
    return obj,kind,properties(obj,props)


def run(d, name, args):
    if name == "number_parking_spaces":
        return number_spaces(d, **args)
    if name == "stair_display":
        h = args["handle"]
        obj = d.HandleToObject(h)
        if obj.ObjectName != "TDbMultiStair" or obj.OwnerID != d.ModelSpace.ObjectID:
            raise ValueError("Expected a model-space TDbMultiStair.")
        change = {}
        if "level" in args:
            change["LayerType"] = args["level"]
        if "handrail" in args:
            for side in ("Left","Right"):
                change["Has"+side+"HandRail"] = "有" if args["handrail"] in (side.lower(),"both") else "无"
        if "arrows" in args:
            change["HasArrow"] = "有" if args["arrows"] else "无"
        if not change:
            raise ValueError("Select at least one display property.")
        old = {key:getattr(obj,key) for key in change}
        steps = obj.StepNum
        d.StartUndoMark()
        try:
            properties(obj,change)
            if obj.StepNum != steps or any(getattr(obj,k)!=v for k,v in change.items()):
                raise RuntimeError("Stair display verification failed.")
        except Exception:
            properties(obj,old)
            raise
        finally:
            d.EndUndoMark()
        return dict(success=True,handle=h,steps=steps,old=old,current=change)
    if name=="audit_drawing":
        return audit(d)
    if name=="read_rooms":
        return dict(success=True,rooms=room_rows(d))
    if d.GetVariable("UNDOCTL") & 8 or not d.GetVariable("UNDOCTL") & 1:
        raise RuntimeError("Independent undo group unavailable.")
    before = d.ModelSpace.Count
    wait_for_idle(d)
    d.StartUndoMark()
    try:
        obj,kind,props = create(d,name,args)
        wait_for_idle(d)
        if d.ModelSpace.Count != before + 1 or obj.OwnerID != d.ModelSpace.ObjectID:
            raise RuntimeError("New model-space entity not verified.")
        report = dict(success=True,handle=obj.Handle,entity_type=kind,properties=props)
    except Exception:
        wait_for_idle(d)
        d.EndUndoMark()
        if d.ModelSpace.Count > before:
            evaluate(d,'(progn (command-s "_.U") "DONE")')
        raise
    d.EndUndoMark()
    return report


def number_spaces(d,handles,template_handle,prefix="",start=1,digits=2):
    """Validate every outline first. Number in caller order and reject a second label."""
    import math
    tpl=d.HandleToObject(template_handle)
    if tpl.OwnerID!=d.ModelSpace.ObjectID or tpl.ObjectName!="TDbText":
        raise ValueError("Expected a model-space TDbText template.")
    if len(set(h.upper() for h in handles))!=len(handles):
        raise ValueError("Duplicate parking handles.")
    centers=[]
    for h in handles:
        obj=d.HandleToObject(h)
        if (obj.ObjectName!="AcDbPolyline" or obj.OwnerID!=d.ModelSpace.ObjectID or
                not obj.Layer.upper().startswith("PKNG") or not obj.Closed or len(obj.Coordinates)!=8):
            raise ValueError(f"{h}: expected a closed rectangular PKNG polyline.")
        pts=list(zip(obj.Coordinates[::2],obj.Coordinates[1::2]))
        for i,(x,y) in enumerate(pts):
            a,b=pts[i-1]
            u,v=pts[(i+1)%4]
            if abs(obj.GetBulge(i))>1e-7 or math.hypot(x-a,y-b)<1 or abs((a-x)*(u-x)+(b-y)*(v-y))>.01:
                raise ValueError("Only straight, rectangular parking bays are supported.")
        centers.append(tuple(sum(z)/4 for z in zip(*pts)))
    def center(obj):
        lo,hi=obj.GetBoundingBox()
        return ((lo[0]+hi[0])/2,(lo[1]+hi[1])/2)
    if len(set(centers))!=len(centers):
        raise ValueError("Overlapping parking centers.")
    for o in d.ModelSpace:
        if o.ObjectName in ("TDbText","AcDbText","AcDbMText"):
            xy=center(o)
            if any(math.dist(xy,p)<1 for p in centers):
                raise ValueError(f"Parking center already labelled by {o.Handle}.")
    if d.GetVariable("UNDOCTL")&8 or not d.GetVariable("UNDOCTL")&1:
        raise RuntimeError("Independent undo group required.")
    made=[]
    d.StartUndoMark()
    try:
        for i,(h,p) in enumerate(zip(handles,centers)):
            label=prefix+str(i+start).zfill(digits)
            o=tpl.Copy()
            made.append(dict(bay=h,handle=o.Handle,text=label))
            o.Text=label
            o.Move(point(*center(o)),point(*p))
            if o.Text!=label or math.dist(center(o),p)>.05:
                raise RuntimeError("Parking text readback mismatch.")
    except Exception:
        d.EndUndoMark()
        if made:
            evaluate(d,'(progn (command-s "_.U") "DONE")')
        raise
    d.EndUndoMark()
    return dict(success=True,labels=made,linked=False)
