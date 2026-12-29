"""T20 native symbols and object checks from the model-space redraw workflow."""
from t20_openings import evaluate, wait_for_idle
from t20_structure import new_entity, pos, room_rows, vertices, same_points
from t20_plan import point
from t20_arch_mcp import tianzheng_query

SYMBOLS = {
    "native_leader": ("TLeader", "TCH_MULTILEADER"),
    "native_elevation": ("TMElev", "TCH_ELEVATION"),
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
    if name=="native_section" and args.get("template_handle"):
        return clone_section(d,args)
    cmd, kind = SYMBOLS[name]
    pts = args["points"] if "points" in args else [args["point"]]
    if len({tuple(p) for p in pts}) != len(pts):
        raise ValueError("Expected distinct points.")
    if evaluate(d,f'(if (getcname "{cmd}") "YES" "NO")') != "YES":
        raise ValueError(cmd+" is not registered. No GUI fallback.")
    seq = " ".join('"_non" '+pos(*p) for p in pts)
    obj = new_entity(d, f'(command-s "{cmd}" {seq} "" "")',kind)
    props = {}
    if name == "native_leader":
        props = dict(UpText=args["text"],DownText=args.get("below",""),Height=z)
    if name == "native_elevation":
        props = dict(Text=args["text"],TextHeight=z)
    if name == "native_index":
        props = dict(IndexLabel=args["index"],DrawingLabel=args["sheet"],Height=z)
    return obj,kind,properties(obj,props)


def run(d, name, args):
    import native_bridge
    if name in {"renumber_axes","renumber_parking_spaces"}:
        from revision import numbering
        return native_bridge.call(d, name, **numbering(name, **args))
    if name == "find_text":
        args = dict(args)
        if "window" in args:
            args["points"] = args.pop("window")
    if name in {"find_text","audit_links","sync_parking","edit_section","edit_native_text"}:
        return native_bridge.call(d, name, **args)
    if name == "number_axes":
        return native_bridge.number_axes(d, **args)
    if name == "native_section":
        if not args.get("template_handle"):
            return native_bridge.section(d, args)
        if {"handle","show_line","corner_labels","height"} & args.keys():
            raise ValueError("Omit template_handle to edit or customize a native section.")
    if name == "native_text" and not args.get("template_handle"):
        return native_bridge.call(d, name, points=[args["point"]], text=args["text"],
                                  height=args.get("height", 3.5))
    if name == "axis_update":
        return native_bridge.call(d, name, handle=args["handle"], points=args.get("points"),
                                  text=args.get("label"))
    if name in {"axis_links","axis_bind","sync_axes","read_section","native_status","parking_links"}:
        return native_bridge.call(d, "status" if name == "native_status" else name, **args)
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


def number_spaces(d, handles, template_handle=None, prefix="", start=1, digits=2, height=None):
    from native_bridge import call
    if template_handle and height is None:
        tpl = d.HandleToObject(template_handle)
        if tpl.OwnerID != d.ModelSpace.ObjectID or tpl.ObjectName != "TDbText":
            raise ValueError("Expected a model-space TDbText template.")
        height = float(tpl.Height)
    labels = [prefix + str(start+i).zfill(digits) for i in range(len(handles))]
    return call(d, "number_parking_spaces", handles=handles, labels=labels, height=height)


def section_angle(d,obj):
    return float(evaluate(d,f'(rtos (cdr (assoc 50 (entget (handent "{obj.Handle}")))) 2 10)'))


def clone_section(d,args):
    import math
    from plan_geometry import section_transform, correct_side
    src=d.HandleToObject(args["template_handle"])
    if src.ObjectName!="TDbSymbSection" or src.OwnerID!=d.ModelSpace.ObjectID:
        raise ValueError("Expected a model-space TDbSymbSection template.")
    pts=args["points"]
    orig=vertices(d,src,10)
    ratio,angle=section_transform(orig,pts,section_angle(d,src),args["direction"])
    obj=src.Copy()
    base=point(*orig[0])
    if not math.isclose(ratio,1,abs_tol=1e-9):
        obj.ScaleEntity(base,ratio)
    if abs(angle)>1e-9:
        obj.Rotate(base,angle)
    obj.Move(base,point(*pts[0]))
    props=properties(obj,dict(Text=args["text"]))
    actual=vertices(d,obj,10)
    if (len(actual)!=len(pts) or any(math.dist(p,q)>.001 for p,q in zip(pts,actual))
            or not correct_side(actual,section_angle(d,obj),args["direction"])):
        raise RuntimeError("Section vertex or direction mismatch.")
    return obj,"TCH_SYMB_SECTION",dict(props,points=actual,mode="template")
