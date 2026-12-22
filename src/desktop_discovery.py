"""Read-only desktop discovery. Never open a document or launch another CAD process."""
from pathlib import Path


def running_documents(com, dispatch):
    rot = com.GetRunningObjectTable()
    context = com.CreateBindCtx(0)
    for moniker in rot.EnumRunning():
        try:
            name = moniker.GetDisplayName(context, None)
            if not name.lower().endswith(".dwg"):
                continue
            # GetObject(path) could open the file. Only bind to an existing ROT entry.
            obj = rot.GetObject(moniker).QueryInterface(com.IID_IDispatch)
            doc = dispatch(obj)
            if str(doc.FullName).casefold() == name.casefold():
                yield doc.Application
        except (com.com_error, AttributeError, TypeError):
            continue


def find_sessions(candidates, kernel_for, window_pid, errors):
    found = {}
    for app in candidates:
        try:
            hwnd = int(app.HWND)
            pid = window_pid(hwnd)
            if not pid or pid in found:
                continue
            kernel = kernel_for(pid)
            if kernel:
                found[pid] = (app, hwnd, str(kernel))
        except errors:
            continue
    return found


def kernel_path(paths, home):
    return next((p for p in map(Path, paths)
                 if p.name.lower() == "tch_kernal.arx" and home in p.parents), None)
