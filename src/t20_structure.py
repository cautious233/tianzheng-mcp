"""T20 V9 stair flights, room search, native beam and polygon floor tools (WCS millimetres)."""
import math
import re
from pathlib import Path
import pythoncom
from win32com.client import Dispatch, VARIANT
from t20_openings import evaluate, wait_for_idle
from t20_plan import equal, number, point

def pos(x,y):
    return f'(trans (list {x} {y} 0.0) 0 1)'


def new_entity(doc,command,kind):
    form=f'''((lambda (old / e) {command} (setq e (entlast))
        (if (and e (/= e old) (= "{kind}" (cdr (assoc 0 (entget e))))) (cdr (assoc 5 (entget e))) "FAILED")) (entlast))'''
    result=evaluate(doc,form)
    if not re.fullmatch(r"[0-9A-Fa-f]+",result):
        raise RuntimeError(f"T20 did not create {kind}.")
    return doc.HandleToObject(result)


def vertices(doc,o,code):
    s=evaluate(doc,f'''((lambda (/ out p) (setq out "P:")
       (foreach pair (entget (handent "{o.Handle}"))
          (if (= {code} (car pair)) (progn (setq p (cdr pair))
             (setq out (strcat out (rtos (car p) 2 8) "," (rtos (cadr p) 2 8) "|"))))) out))''')
    if not s.startswith("P:"):raise RuntimeError("T20 vertices unavailable.")
    return [tuple(map(float,p.split(","))) for p in s[2:].split("|") if p]


def same_points(found,wanted):
    return len(found)==len(wanted) and all(math.dist(p,q)<1e-5 for p,q in zip(found,wanted))


def stairs(d,a):
    x,y=number(a["x"]),number(a["y"])
    w,length,height=[number(a.get(k,v)) for k,v in (("width",1200),("length",5400),("floor_height",3000))]
    typ=a.get("type",1);n=a.get("steps",18)
    if type(typ)!=int or typ not in (0,1,2) or type(n)!=int or n<2*(typ+1) or min(w,length,height)<=0:
        raise ValueError("Positive stair dimensions and at least two risers per flight are required.")
    flights=typ+1;tread=length/(n-flights)
    counts=[n//flights+(i<n%flights) for i in range(flights)]
    path=[(x,y)]
    if typ==2:
        r1,r2,r3=[(v-1)*tread for v in counts]
        scale=length/5100.0
        landing=1400*scale
        path.extend([(x+r1,y),(x+r1+landing,y),(x+r1+landing,y+r2),(x+r1+landing,y+r2+landing),(x+r1+landing-r3,y+r2+landing)])
        draft=[(x+(px-x)/scale,y+(py-y)/scale) for px,py in path]
        p=[f'"_non" {pos(*v)}' for v in draft]
        args=' "T" '.join(p)+' "" ""'
    else:
        args=f'"_non" {pos(x,y)} ""'
    cmd=("TLStair","TRStair","TMultiStair")[typ];kind=("TCH_LINESTAIR","TCH_RECTSTAIR","TCH_MULTISTAIR")[typ]
    o=new_entity(d,f'(command-s "{cmd}" {args})',kind)
    if typ==2:
        o.ScaleEntity(point(x,y),scale)
    o.StairHeight=height
    if typ==1:
        o.StepTotalNum=n;o.StepNum1=counts[0];o.StairWidth2=w
        o.SpaceWidth=2*w+100;o.SlabSize=w
    else:o.StepNum=n
    o.StairWidth=w;o.StepWidth=tread
    total=o.StepTotalNum if typ==1 else o.StepNum
    if not (total==n and all(equal(v,t) for v,t in ((o.StairHeight,height),(o.StepHeight,height/n),(o.StairWidth,w),(o.StepWidth,tread)))
            and (typ!=1 or (o.StepNum1==counts[0] and o.StepNum2==counts[1] and equal(o.StairWidth2,w)))
            and same_points(vertices(d,o,10),path)):
        raise RuntimeError("Native stair position, flight geometry or steps did not match.")
    return dict(handle=o.Handle,entity_type=kind,flights=flights,risers=n,planned_flight_risers=counts,
                width=w,going_total=length,tread=o.StepWidth,riser=o.StepHeight,floor_height=o.StairHeight)


def beam(d,a):
    x,y,X,Y=map(number,[a[k] for k in ("x1","y1","x2","y2")])
    w,h,top=[number(a.get(k,v)) for k,v in (("width",300),("depth",700),("top_elevation",2800))]
    L=math.hypot(X-x,Y-y)
    if min(w,h,L)<=0:raise ValueError("Positive beam dimensions and distinct endpoints required.")
    db=d.Application.GetInterfaceObject("ObjectDBX.AxDbDocument.24")
    db.Open(str(Path(__file__).with_name("beam_1000_t20.dwg")))
    s=db.ModelSpace.Item(0)
    if db.ModelSpace.Count!=1 or s.ObjectName!="TDbVertSlab" or s.Layer.upper()!="BEAM":
        raise RuntimeError("Invalid native TGirDer beam template.")
    zero=point(0,0);s.ScaleEntity(zero,L/1000);s.Rotate(zero,math.atan2(Y-y,X-x));s.Move(zero,point(x,y))
    s.Thickness=w;s.HeightS=h;s.HeightE=h;s.StartPoint=top-h;s.EndPoint=top-h
    objects,_=db.CopyObjects(VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_DISPATCH,(s,)),d.ModelSpace)
    o=Dispatch(objects[0])
    if not (o.ObjectName=="TDbVertSlab" and o.Layer.upper()=="BEAM"
            and same_points(vertices(d,o,10)+vertices(d,o,11),[(x,y),(X,Y)])
            and all(equal(v,t) for v,t in ((o.Thickness,w),(o.HeightS,h),(o.HeightE,h),(o.StartPoint,top-h),(o.EndPoint,top-h)))):
        raise RuntimeError("Beam endpoints, section or elevations did not match.")
    return dict(handle=o.Handle,entity_type="TCH_VERTSLAB",layer=o.Layer,length=L,width=w,depth=h,top_elevation=top,bottom_elevation=top-h)


def orient(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def intersects(a,b,c,d):
    if any(max(a[i],b[i])<min(c[i],d[i]) or max(c[i],d[i])<min(a[i],b[i]) for i in (0,1)):return False
    return orient(a,b,c)*orient(a,b,d)<=0 and orient(c,d,a)*orient(c,d,b)<=0


def slab(d,a):
    pts=[tuple(map(number,p)) for p in a["points"]]
    if pts and pts[0]==pts[-1]:pts.pop()
    thick=number(a.get("thickness",120));z=number(a.get("elevation",0))
    if len(pts)<3 or any(len(p)!=2 for p in pts) or len(set(pts))!=len(pts) or thick<=0:
        raise ValueError("Provide a simple footprint and a positive downward slab thickness.")
    edges=list(zip(pts,pts[1:]+pts[:1]))
    for i,(p,q) in enumerate(edges):
        for j,(r,s) in enumerate(edges[:i]):
            if j!=i-1 and (j,i)!=(0,len(edges)-1) and intersects(p,q,r,s):
                raise ValueError("The slab outline crosses itself.")
    area=abs(sum(p[0]*q[1]-q[0]*p[1] for p,q in edges))/2
    if area<=1e-6:raise ValueError("Slab outline has zero area.")
    edge=d.ModelSpace.AddLightWeightPolyline(VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_R8,[v for p in pts for v in p]))
    edge.Closed=True;edge.Elevation=0;eh=edge.Handle
    o=new_entity(d,f'(command "TSlab" (handent "{eh}") "" "" {-thick})',"TCH_SLAB")
    evaluate(d,f'(progn (if (and (handent "{eh}") (entget (handent "{eh}"))) (entdel (handent "{eh}"))) "OK")')
    o.Elevation=z
    actual=vertices(d,o,10)
    if not (len(actual)==len(pts) and any(same_points(actual,seq[i:]+seq[:i]) for seq in (pts,pts[::-1]) for i in range(len(pts))) and equal(o.Elevation,z) and equal(o.Thickness,-thick)):
        raise RuntimeError("Native slab outline, top or thickness did not match.")
    return dict(handle=o.Handle,entity_type="TCH_SLAB",area_m2=area/1e6,thickness=thick,top_elevation=z,bottom_elevation=z-thick)


def room_row(d,o):
    if o.ObjectName!="TDbSpace" or o.SpaceType!="房间面积":
        return None
    xy=vertices(d,o,10)[0]
    area=float(evaluate(d,f'(rtos (cdr (assoc 41 (entget (handent "{o.Handle}")))) 2 8)'))
    return dict(handle=o.Handle,name=o.Name,code=o.Code,label_xy=list(xy),area_m2=area,perimeter_mm=float(o.Perimeter))


def model_objects(d,kind):
    if kind not in ("TCH_SPACE","TCH_AXIS_LABEL"):
        raise ValueError("Unsupported selection.")
    data=evaluate(d,f"""((lambda (/ s i out)
        (setq s (ssget "_X" '((0 . "{kind}") (410 . "Model"))) out "H:")
        (repeat (if s (setq i (sslength s)) 0)
          (setq out (strcat out " " (cdr (assoc 5 (entget (ssname s (setq i (1- i)))))))))
        out))""")
    if not data.startswith("H:"):
        raise RuntimeError("Native object selection failed.")
    for handle in reversed(data[2:].split()):
        yield d.HandleToObject(handle)


def room_rows(d):
    return [r for o in model_objects(d,"TCH_SPACE") if (r:=room_row(d,o))]


def detect(d,allow_dialog=False):
    if allow_dialog is not True:
        raise ValueError("Room detection requires the T20 dialog. Use read_rooms for existing rooms, or explicitly allow_dialog=true.")
    from t20_room_dialog import run
    if evaluate(d,'(if (ssget "_X" \'((0 . "TCH_WALL") (410 . "Model"))) "YES" "NO")')=="NO":
        return []
    before=room_rows(d)
    run(d)
    wait_for_idle(d)
    after=room_rows(d)
    # Search can reissue handles. Preserve customized names, never infer a match across moved room labels.
    for r in before:
        hits=[n for n in after if n["handle"]==r["handle"]] or [n for n in after if math.dist(n["label_xy"],r["label_xy"])<1e-5]
        if not hits and r["name"] in ("","房间"):continue
        if len(hits)!=1:raise RuntimeError("Cannot safely match an existing room after search.")
        if hits[0]["name"]!=r["name"]:
            obj=d.HandleToObject(hits[0]["handle"]);obj.Name=r["name"];hits[0]["name"]=obj.Name
            if obj.Name!=r["name"]: raise RuntimeError("Existing room name was not retained.")
        if hits[0]["code"]!=r["code"]:
            obj=d.HandleToObject(hits[0]["handle"]);obj.Code=r["code"];hits[0]["code"]=obj.Code
            if obj.Code!=r["code"]:raise RuntimeError("Existing room code was not retained.")
    if any(r["area_m2"]<=0 or r["perimeter_mm"]<=0 for r in after):
        raise RuntimeError("T20 produced an empty room.")
    return after


def contains_ring(poly,p):
    # Sample true arcs to 0.01 mm sagitta. Reject boundary points instead of assigning an adjacent room.
    coords=list(poly.Coordinates);verts=list(zip(coords[::2],coords[1::2]));ring=[]
    for i,a in enumerate(verts):
        b=verts[(i+1)%len(verts)];ring.append(a);bulge=poly.GetBulge(i)
        if abs(bulge)<1e-12:continue
        dx,dy=b[0]-a[0],b[1]-a[1];factor=(1-bulge*bulge)/(4*bulge)
        cx=(a[0]+b[0])/2-dy*factor;cy=(a[1]+b[1])/2+dx*factor
        radius=math.hypot(a[0]-cx,a[1]-cy);start=math.atan2(a[1]-cy,a[0]-cx);sweep=4*math.atan(bulge)
        count=max(1,math.ceil(abs(sweep)/(2*math.acos(max(-1,1-0.01/radius)))))
        for j in range(1,count):
            ang=start+sweep*j/count;ring.append((cx+radius*math.cos(ang),cy+radius*math.sin(ang)))
    x,y=p;inside=False
    for a,b in zip(ring,ring[1:]+ring[:1]):
        dx,dy=b[0]-a[0],b[1]-a[1];l=dx*dx+dy*dy
        t=max(0,min(1,((x-a[0])*dx+(y-a[1])*dy)/l)) if l else 0
        if math.hypot(x-a[0]-t*dx,y-a[1]-t*dy)<=0.02:return False
        if (a[1]>y)!=(b[1]>y) and x<a[0]+(y-a[1])*dx/dy:inside=not inside
    return inside


def wall_seeds(d,handles=None):
    from plan_geometry import room_seeds
    if handles is not None:
        if not all(re.fullmatch(r"[0-9a-fA-F]{1,16}",h) for h in handles):
            raise ValueError("Invalid wall handle.")
        subset = " ".join(f'(ssadd (handent "{h}") s)' for h in handles)
        select = "(setq s (ssadd)) "+subset
    else:
        select = """(setq s (ssget "_X" '((0 . "TCH_WALL")(410 . "Model"))))"""
    data=evaluate(d, f"""((lambda (/ s i e p q out)
        (vl-load-com) {select} (setq out "W:")
        (repeat (if s (setq i (sslength s)) 0)
          (setq e (ssname s (setq i (1- i))))
          (if (and (= "TCH_WALL" (cdr (assoc 0 (entget e))))
                   (= "Model" (cdr (assoc 410 (entget e))))
                   (setq p (vlax-curve-getStartPoint e)) (setq q (vlax-curve-getEndPoint e))
                   (equal (caddr p) 0.0 0.00001) (equal (caddr q) 0.0 0.00001)
                   (equal (distance p q) (vlax-curve-getDistAtParam e (vlax-curve-getEndParam e)) 0.00001))
            (setq out (strcat out (rtos (car p) 2 8) "," (rtos (cadr p) 2 8) ","
                          (rtos (car q) 2 8) "," (rtos (cadr q) 2 8) "|"))
            (setq out (strcat out "INVALID|")))) out))""")
    if not data.startswith("W:") or "INVALID" in data:
        raise ValueError("Expected planar straight TCH_WALL entities. Supply interior points instead.")
    walls=[tuple(map(float,row.split(","))) for row in data[2:].split("|") if row]
    if handles and len(walls)!=len(handles):
        raise ValueError("Missing or duplicate wall handles.")
    return room_seeds(walls)


def room(d,a,rows=None):
    """Some T20 V9 builds only solve outlines for a point in the active viewport."""
    x,y=number(a["x"]),number(a["y"])
    if a.get("allow_dialog") is True:
        return _room_in_view(d,a,rows)
    # VIEWCTR is in the current UCS. Avoid changing an unsupported 3D view or a layout.
    dims=d.GetVariable("SCREENSIZE")
    height=float(d.GetVariable("VIEWSIZE"))
    if height<=0 or min(dims)<=0:
        raise RuntimeError("Model view unavailable.")
    raw=evaluate(d, """((lambda (/ p)
        (setq p (trans (getvar "VIEWCTR") 1 0))
        (strcat (rtos (car p) 2 8) "," (rtos (cadr p) 2 8))))""")
    cx,cy=map(float,raw.split(","))
    width=height*dims[0]/dims[1]
    if (abs(x-cx)<.4*width and abs(y-cy)<.4*height and height<=50000):
        return _room_in_view(d,a,rows)
    if abs(d.GetVariable("VIEWTWIST"))>1e-6 or math.dist(d.GetVariable("VIEWDIR"),(0,0,1))>1e-6:
        raise ValueError("For off-screen detection use a WCS top view without twist.")
    def zoom(u,v,size):
        if int(d.Application.ActiveDocument.HWND)!=int(d.HWND):
            raise RuntimeError("Drawing changed during room search.")
        evaluate(d,f'(progn (command-s "_.ZOOM" "_C" "_non" {pos(u,v)} {size}) "ZOOM")')
    try:
        zoom(x,y,20000.0)
        return _room_in_view(d,a,rows)
    finally:
        zoom(cx,cy,height)


def _room_in_view(d,a,rows=None):
    p=(number(a["x"]),number(a["y"]));name=a.get("name","房间")
    if not name.strip() or any(k in name for k in "\r\n\0"):raise ValueError("Room name must be a single nonempty line.")
    # Ask T20 for the clicked enclosure, not the nearest annotation or axis-aligned bounding box.
    poly=new_entity(d,f'(command-s "TSpOutline" "_non" {pos(*p)} "" "")',"LWPOLYLINE")
    try:
        if not poly.Closed or not contains_ring(poly,p):raise ValueError("Pick a point strictly inside an enclosed room.")
        if rows is None:
            rows=room_rows(d)
        hits=[r for r in rows if contains_ring(poly,r["label_xy"])]
        if not hits and a.get("allow_dialog") is True:
            hits=[r for r in detect(d,True) if contains_ring(poly,r["label_xy"])]
        if not hits:
            obj=new_entity(d,f'(command-s "TSpArea" "_non" {pos(*p)} "" "")',"TCH_SPACE")
            r=room_row(d,obj)
            if (not r or not contains_ring(poly,r["label_xy"]) or r["area_m2"]<=0 or
                    r["perimeter_mm"]<=0 or abs(r["area_m2"]-poly.Area/1e6)>.01):
                raise RuntimeError("Native room and outline do not agree. Check islands and offsets.")
            rows.append(r)
            hits=[r]
        if len(hits)!=1:
            raise ValueError("No unique native room inside this enclosure.")
        r=hits[0]
        if "name" in a:
            o=d.HandleToObject(r["handle"])
            o.Name=name
            if o.Name!=name:
                raise RuntimeError("Native room name did not match.")
            r["name"]=o.Name
        return r
    finally:
        poly.Delete()


def draw(name,a,d):
    if name == "beam_create" and not a.get("use_template"):
        from native_bridge import call
        return call(d, name, points=[[a["x1"], a["y1"]], [a["x2"], a["y2"]]],
                    width=a.get("width",300), depth=a.get("depth",700),
                    top=a.get("top_elevation",2800))
    if d.ReadOnly or d.GetVariable("TILEMODE")!=1:raise ValueError("Open a writable model-space drawing.")
    if d.GetVariable("UNDOCTL")&8 or not d.GetVariable("UNDOCTL")&1:
        raise RuntimeError("An independent undo group is required.")
    if name=="room_detect" and a.get("allow_dialog") is not True and not a.get("drawing"):
        raise ValueError("Provide drawing from tarch_status for command-only detection.")
    def drawing_state():
        rooms=room_rows(d) if name.startswith("room_") else None
        return rooms,d.ModelSpace.Count,evaluate(d,'(if (entlast) (cdr (assoc 5 (entget (entlast)))) "EMPTY")'),d.GetVariable("DBMOD")
    # Refresh newly split wall junctions before asking the native boundary solver.
    if name.startswith("room_") and a.get("allow_dialog") is not True:
        d.Regen(0)
        wait_for_idle(d)
    seed=drawing_state();wait_for_idle(d);d.StartUndoMark()
    try:
        wait_for_idle(d)
        if name=="room_detect":
            if a.get("allow_dialog") is True:
                if a.get("points") or a.get("wall_handles"):
                    raise ValueError("Dialog search is whole-drawing only.")
                rows=detect(d,True)
                result=dict(rooms=rows,count=len(rows),method="dialog")
            else:
                if a.get("points") and a.get("wall_handles"):
                    raise ValueError("Choose points or wall_handles.")
                if any(k in a and not a[k] for k in ("points","wall_handles")):
                    raise ValueError("Do not pass an empty room scope.")
                points=a.get("points") or wall_seeds(d,a.get("wall_handles"))
                if len(points)>32:
                    raise ValueError("Over 32 rooms. Split the selection.")
                existing=list(seed[0])
                rows={}
                for x,y in points:
                    r=room(d,dict(x=x,y=y),existing)
                    rows[r["handle"]]=r
                result=dict(rooms=list(rows.values()),count=len(rows),created=len(existing)-len(seed[0]),
                            method="TSpArea",candidates=len(points))
        else:
            result=room(d,a,list(seed[0])) if name=="room_create" else {"stair_create":stairs,"beam_create":beam,"slab_create":slab}[name](d,a)
        wait_for_idle(d)
    except Exception:
        wait_for_idle(d);d.EndUndoMark()
        if drawing_state()!=seed:
            evaluate(d,'(progn (command-s "_.U") "DONE")')
        raise
    d.EndUndoMark()
    return {"success":True,**result}
