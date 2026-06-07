"""天正 T30 MCP — COM 连接层 (gencache.EnsureDispatch + LISP 桥接)"""
import pythoncom, time, ctypes, os, logging
from ctypes import wintypes
from win32com.client import gencache

logger = logging.getLogger("tarch-mcp")

_user32 = ctypes.windll.user32
_VK_ESCAPE, _KEYEVENTF_KEYUP, _WM_CANCELMODE = 0x1B, 0x0002, 0x001F

_acad, _hwnd, _ok = None, None, False

def init_com():
    global _acad, _hwnd, _ok
    if _ok and _acad: return _acad
    pythoncom.CoInitialize()
    for pid in ["AutoCAD.Application.24","AutoCAD.Application.25","AutoCAD.Application.26","AutoCAD.Application"]:
        try:
            _acad = gencache.EnsureDispatch(pid)
            _hwnd = _user32.FindWindowW(None, _acad.Caption)
            _ok = True; return _acad
        except: continue
    raise ConnectionError("AutoCAD 未连接 — 管理员运行 + 确认已启动")

def ensure_ready(n=5):
    app = init_com()
    for _ in range(n):
        try:
            if app.GetAcadState().IsQuiescent: return True
        except: pass
        if _hwnd: _user32.SendMessageW(_hwnd, _WM_CANCELMODE, 0, 0)
        for _ in range(2):
            ctypes.windll.user32.keybd_event(_VK_ESCAPE, 0, 0, 0); time.sleep(0.03)
            ctypes.windll.user32.keybd_event(_VK_ESCAPE, 0, _KEYEVENTF_KEYUP, 0); time.sleep(0.08)
        time.sleep(0.3)
    return False

def lisp_eval(code: str, timeout=1.5) -> str:
    """执行 LISP 代码, 结果写入临时文件 → 返回文件内容"""
    app = init_com(); ensure_ready()
    doc = app.ActiveDocument
    tmp = doc.GetVariable("TEMPPREFIX")
    out = os.path.join(tmp, "tarch_mcp_result.txt")
    lp = out.replace("\\", "/")
    if os.path.exists(out):
        try: os.remove(out)
        except: pass
    wrapped = (f'(progn (setq r (progn {code})) '
               f'(setq f (open "{lp}" "w")) '
               f'(if r (progn (princ r f) (close f)) (progn (write-line "NIL" f) (close f))))')
    doc.SendCommand(wrapped + "\n")
    time.sleep(timeout)
    if os.path.exists(out):
        try:
            with open(out, "r", encoding="utf-8", errors="replace") as f: return f.read().strip()
        except: pass
    return None

def lisp_write_file(code: str, filename="tarch_data.txt", timeout=1.0) -> str:
    """执行 LISP, LISP 自己写文件, Python 读取。支持多行输出。"""
    app = init_com(); ensure_ready()
    doc = app.ActiveDocument
    tmp = doc.GetVariable("TEMPPREFIX")
    out = os.path.join(tmp, filename); lp = out.replace("\\", "/")
    if os.path.exists(out):
        try: os.remove(out)
        except: pass
    doc.SendCommand(code + "\n")
    time.sleep(timeout)
    if os.path.exists(out):
        try:
            with open(out, "r", encoding="utf-8", errors="replace") as f: return f.read()
        except: pass
    return None

def send_cmd(cmd: str, timeout=1.0):
    init_com(); ensure_ready()
    init_com().ActiveDocument.SendCommand(cmd + "\n")
    time.sleep(timeout)

def get_doc():
    ensure_ready(); return init_com().ActiveDocument

def check_tarch() -> dict:
    """检测天正 T30 是否加载"""
    result = lisp_eval('(if (member "tch_kernel.arx" (arx)) "T30" (findfile "DWALL.lsp"))')
    return {"tarch_loaded": result is not None and len(result) > 0, "detail": result or "NONE"}
