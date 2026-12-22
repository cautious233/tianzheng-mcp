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
    deadline = time.monotonic() + (600 if name == "build_plan" else 150)
    result = folder / "result.json"
    while not result.exists():
        if time.monotonic() > deadline:
            raise TimeoutError("Desktop task timed out. Inspect the drawing before retrying. Job " + job)
        time.sleep(0.15)
    reply = json.loads(result.read_text(encoding="utf-8"))
    shutil.rmtree(folder)
    return reply


def active_t20():
    found = {}
    for progid in ("AutoCAD.Application.24.3", "AutoCAD.Application.19.1", "AutoCAD.Application"):
        try:
            app = win32com.client.GetActiveObject(progid)
            hwnd = int(app.HWND)
            pid = win32process.GetWindowThreadProcessId(hwnd)[1]
            if pid in found:
                continue
            proc = win32api.OpenProcess(0x0410, False, pid)
            try:
                roots = (Path(win32process.GetModuleFileNameEx(proc, m)) for m in win32process.EnumProcessModules(proc))
                kernel = next((p for p in roots if p.name.lower() == "tch_kernal.arx" and T20 in p.parents), None)
            finally:
                proc.Close()
            if kernel:
                found[pid] = app, hwnd, str(kernel)
        except (pythoncom.com_error, AttributeError):
            continue
    if not found:
        return None
    if len(found) != 1:
        raise RuntimeError("Multiple active Tianzheng sessions; keep the intended T20 session open.")
    return next(iter(found.items()))


def run_in_desktop(name, args):
    session = active_t20()
    if session is None:
        if name == "tarch_status":
            return {"tarch_loaded": False, "detail": "No active AutoCAD with the T20 V9 kernel in this desktop."}
        raise RuntimeError("Open the intended drawing in T20 Architecture V9 first.")
    pid, (app, hwnd, kernel) = session
    if name == "tarch_status" and not app.Documents.Count:
        return {"tarch_loaded": True, "pid":pid, "drawing":None, "full_name":None}
    if name == "tarch_status":
        return {"tarch_loaded": True, "kernel": kernel, "pid": pid, "acad_version": app.Version,
                "drawing": app.ActiveDocument.Name, "full_name": app.ActiveDocument.FullName,
                "version": "1.2.0", "gui_fallback": False}
    if not app.GetAcadState().IsQuiescent:
        raise RuntimeError("AutoCAD is busy. Finish its current command before retrying.")
    utils._acad, utils._hwnd, utils._ok = app, hwnd, True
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
    return server._dispatch(name, args)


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
