"""Start fanbingqian's stdio server over SSH; invoke its CAD tools in the logged-in desktop."""
import asyncio
import json
import msvcrt
import os
import shutil
import sys
import time
from pathlib import Path
from uuid import UUID

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import server
import addons
import utils
import pythoncom
import pywintypes
import win32gui
import desktop_discovery as discovery
import win32api
import win32process
import win32com.client

JOBS = BASE.parent / "jobs"
TASK = "Tianzheng-MCP-T20V9-Desktop"
T20 = Path(os.environ.get("TARCH_T20_HOME", r"C:\Tangent\TArchT20V9"))


def desktop_call(name, args):
    # A worker can finish writing result.json before Task Scheduler marks it
    # idle. IgnoreNew deployments would silently drop the very next job.
    with (JOBS / "submit.lock").open("a+b") as outgoing:
        deadline = time.monotonic() + 30
        while True:
            outgoing.seek(0)
            try:
                msvcrt.locking(outgoing.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Queue busy. No job submitted.")
                time.sleep(0.2)
        return submit(name, args)


def submit(name, args):
    from uuid import uuid4
    scheduler = win32com.client.Dispatch("Schedule.Service")
    scheduler.Connect()
    task = scheduler.GetFolder("\\").GetTask(TASK)
    until = time.monotonic() + 30
    while task.State != 3 or task.GetInstances(0).Count:
        if time.monotonic() >= until:
            raise TimeoutError("Desktop worker still active. No job submitted.")
        time.sleep(0.1)
    job = uuid4().hex
    folder = JOBS / job
    folder.mkdir()
    request = {"name":name,"args":args,"expires":time.time()+30}
    temp = folder / "request.tmp"
    temp.write_text(json.dumps(request, allow_nan=False), encoding="utf-8")
    os.replace(temp, folder / "request.json")
    task.Run(job)
    deadline = time.monotonic() + (1800 if name == "export_sheets" else
                                   600 if name in {"build_plan","room_detect","number_axes"} else 150)
    result = folder / "result.json"
    while not result.exists():
        if time.monotonic() > deadline:
            raise TimeoutError("Desktop task timed out. Inspect the drawing before retrying. Job " + job)
        time.sleep(0.15)
    reply = json.loads(result.read_text(encoding="utf-8"))
    shutil.rmtree(folder)
    return reply


def _kernel(pid):
    proc = win32api.OpenProcess(0x0410, False, pid)
    try:
        paths = (win32process.GetModuleFileNameEx(proc, m) for m in win32process.EnumProcessModules(proc))
        return discovery.kernel_path(paths, T20)
    finally:
        proc.Close()


def _applications():
    for progid in ("AutoCAD.Application.24.3", "AutoCAD.Application.19.1", "AutoCAD.Application"):
        try:
            yield win32com.client.GetActiveObject(progid)
        except (pythoncom.com_error, AttributeError):
            continue
    yield from discovery.running_documents(pythoncom, win32com.client.Dispatch,
                                           lambda h: win32process.GetWindowThreadProcessId(h)[1])


def _sessions():
    return discovery.find_sessions(_applications(), _kernel,
        lambda h: win32process.GetWindowThreadProcessId(h)[1],
        (pythoncom.com_error, pywintypes.error, AttributeError, TypeError))


def _window_pids():
    # Read handles only. Do not focus, switch, cancel commands or send keystrokes.
    pids = set()
    def check(hwnd, _):
        try:
            if win32gui.GetClassName(hwnd).startswith("AfxMDIFrame"):
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                if _kernel(pid):
                    pids.add(pid)
        except pywintypes.error:
            pass
    win32gui.EnumWindows(check, None)
    return pids


def active_t20():
    found = _sessions()
    if len(found) > 1:
        raise RuntimeError("Multiple COM sessions. Read tarch_status and select an active drawing by full path.")
    return next(iter(found.items()), None)


def run_in_desktop(name, args):
    found = _sessions()
    if name == "tarch_status":
        sessions = []
        for pid, (app, hwnd, kernel) in found.items():
            doc = app.ActiveDocument if app.Documents.Count else None
            sessions.append(dict(pid=pid, kernel=kernel, acad_version=app.Version,
                                 drawing=doc.Name if doc else None, full_name=doc.FullName if doc else None))
        missing = sorted(_window_pids() - found.keys())
        detail = {"version":"1.4.0", "gui_fallback":False, "sessions":sessions,
                  "unregistered_pids":missing, "tarch_loaded":bool(found)}
        if len(sessions)==1:
            detail.update(sessions[0])
        elif not sessions:
            detail["detail"] = ("T20 is running but COM is unavailable. Keep unsaved work open. "
                                "Check desktop and privilege level." if missing else "T20 not detected.")
        else:
            detail["detail"] = "Multiple instances. Supply drawing using an active full_name."
        return detail
    if not args.get("drawing") and len(found) == 1 and _window_pids() - found.keys():
        raise RuntimeError("Unregistered T20 instance detected. Supply a unique active drawing path.")
    if len(found)>1 and args.get("drawing"):
        # Only active documents may be selected. Never activate another tab.
        found = {k:v for k,v in found.items() if v[0].Documents.Count and
                 str(v[0].ActiveDocument.FullName).casefold()==args["drawing"].casefold()}
    if len(found)!=1:
        raise RuntimeError("No unique COM session for this operation. Read tarch_status.")
    pid, (app, hwnd, kernel) = next(iter(found.items()))
    if not app.Documents.Count:
        raise RuntimeError("No active document. Read tarch_status.")
    if not app.GetAcadState().IsQuiescent:
        raise RuntimeError("AutoCAD is busy. Finish its current command before retrying.")
    doc = app.ActiveDocument
    def execute(tool, params):
        addons.check_target(app.ActiveDocument,args["drawing"])
        if not app.GetAcadState().IsQuiescent or doc.GetVariable("CMDACTIVE"):
            raise RuntimeError("CAD busy; no ESC sent.")
        return route(tool, params, app, doc)
    if name == "build_plan":
        return addons.batch(args,{t.name:t.inputSchema for t in server.all_tools()},execute)
    return route(name, args, app, doc)


def route(name, args, app, doc):
    if name not in addons.TOOLS and "drawing" in args:
        addons.check_target(doc, args["drawing"], writable=name != "list_entities")
    if name == "list_entities":
        from t20_openings import evaluate
        import re
        kind = args.get("entity_type", "TCH_WALL")
        if not re.fullmatch(r"[A-Za-z0-9_*,.-]{1,120}", kind):
            raise ValueError("Expected a DXF type filter.")
        count = evaluate(doc, f"""((lambda (/ s)
          (if (setq s (ssget "_X" '((0 . "{kind}")))) (itoa (sslength s)) "0")))""")
        return {"success":True,"entity_type":kind,"count":int(count)}
    if name in addons.TOOLS:
        return addons.invoke(name, args, app, doc)
    if name in {"wall_create", "wall_create_rect"}:
        from t20_walls import wall_segments
        return wall_segments(name, args, doc)
    if name in {"door_insert", "window_insert"}:
        from t20_openings import insert_opening
        return insert_opening(name, args, doc)
    if name in {"column_create", "column_create_grid", "axis_create", "dimension_create", "text_create"}:
        from t20_plan import draw
        return draw(name, args, doc)
    if name in {"stair_create", "room_detect", "room_create", "beam_create", "slab_create"}:
        from t20_structure import draw
        return draw(name, args, doc)
    return utils.simple_tool(app, doc, name, args)


def worker(job):
    if UUID(job).hex != job:
        raise ValueError("Invalid job id")
    folder = JOBS / job
    try:
        with (JOBS / "cad.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            message = json.loads((folder / "request.json").read_text(encoding="utf-8"))
            if time.time() > message["expires"]:
                raise TimeoutError("Desktop request expired before starting.")
            result = run_in_desktop(message["name"], message["args"])
    except Exception as error:
        result = {"success": False, "error": str(error)}
    tmp = folder / "reply.tmp"
    tmp.write_text(json.dumps(result), encoding="utf-8")
    os.replace(tmp, folder / "result.json")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "desktop":
        worker(sys.argv[2])
    elif len(sys.argv) == 1:
        server._dispatch = desktop_call
        asyncio.run(server.main())
