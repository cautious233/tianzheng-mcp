"""Drive the T20 V9 搜索房间 dialog in the current CAD desktop."""
import time,ctypes
import win32gui as g,win32con as c,win32process as wp
def enumeration(fn,*args):
    items=[];fn(*args,lambda h,_:items.append(h),None);return items
def history(pid):
    wins=[h for h in enumeration(g.EnumWindows) if wp.GetWindowThreadProcessId(h)[1]==pid and "文本窗口" in g.GetWindowText(h)]
    if not wins:return ""
    h=max(enumeration(g.EnumChildWindows,wins[0])+wins,key=lambda k:g.SendMessage(k,c.WM_GETTEXTLENGTH,0,0))
    n=g.SendMessage(h,c.WM_GETTEXTLENGTH,0,0);buf=ctypes.create_unicode_buffer(n+2)
    ctypes.windll.user32.SendMessageW(h,c.WM_GETTEXT,n+1,buf)
    return buf.value[-450:]
def _search(d):
    import win32api as api
    from win32com.client import Dispatch
    a=d.Application;main=int(a.HWND);pid=wp.GetWindowThreadProcessId(main)[1];drawing=d.Name
    original=history(pid)
    if not original:raise RuntimeError("AutoCAD command history unavailable")
    foreground=g.GetForegroundWindow()
    shell=Dispatch("WScript.Shell");shell.AppActivate(pid)
    g.SetForegroundWindow(main)
    from t20_openings import wait_for_idle
    wait_for_idle(d)
    for attempt in range(8):
        try:
            post=d.PostCommand
            break
        except AttributeError:
            if attempt==7:raise
            time.sleep(.18)
    post('(command "TUpdSpace" "_ALL")\r')
    accepted=False;entered=False;last=0;retries=0
    end=time.monotonic()+20
    while time.monotonic()<end:
        time.sleep(.12)
        dialogs=[h for h in enumeration(g.EnumWindows) if wp.GetWindowThreadProcessId(h)[1]==pid and g.IsWindowVisible(h) and g.GetClassName(h)=="#32770" and g.GetWindowText(h)=="搜索房间"]
        if dialogs:
            if not accepted:
                g.PostMessage(dialogs[0],c.WM_COMMAND,1,0);accepted=True;time.sleep(.35)
            continue
        if not accepted:continue
        if entered:
            try:
                if a.GetAcadState().IsQuiescent:return
            except Exception:pass
        tail=history(pid);part=tail.rsplit('命令:',1)[-1]
        key=c.VK_ESCAPE if '请点取建筑面积的标注位置' in part else c.VK_RETURN
        if '请选择构成一完整建筑物' in part and '_ALL' in part and time.monotonic()-last>1.0:entered=True
        elif '请点取建筑面积的标注位置' in part and time.monotonic()-last>1.0:pass
        elif entered and ('请选择构成一完整建筑物' not in part and '请点取建筑面积' not in part):
            if a.GetAcadState().IsQuiescent:return
            continue
        else:continue
        fg=g.GetForegroundWindow()
        if fg==foreground or (fg and wp.GetWindowThreadProcessId(fg)[1]==pid):
            shell.AppActivate(pid)
            try:g.SetForegroundWindow(main)
            except Exception:pass
            time.sleep(.15)
        if g.GetForegroundWindow()!=main or drawing.lower() not in g.GetWindowText(main).lower():
            raise RuntimeError("Focus changed while searching rooms")
        last=time.monotonic();retries+=1
        if retries>6:break
        api.keybd_event(key,0,0,0);api.keybd_event(key,0,c.KEYEVENTF_KEYUP,0)
        time.sleep(.4)
    raise RuntimeError("Room search timed out: "+history(pid)[-200:])


def run(d):
    echo=d.GetVariable("CMDECHO")
    main=int(d.Application.HWND)
    drawing=d.Name
    d.SetVariable("CMDECHO",1)
    try:
        _search(d)
    except Exception:
        import win32api as api
        if g.GetForegroundWindow()==main and drawing.lower() in g.GetWindowText(main).lower():
            for _ in range(2):
                api.keybd_event(c.VK_ESCAPE,0,0,0);api.keybd_event(c.VK_ESCAPE,0,c.KEYEVENTF_KEYUP,0)
                time.sleep(.22)
        raise
    finally:
        d.SetVariable("CMDECHO",echo)
