"""raw_com.py — 运行期查名并调用天正对象的晚绑定 COM 属性。

不缓存 DISPID：同一接口在不同版本、不同实例上的编号可能变化。
所有函数应运行在 acad_conn._com 的 STA 工作线程里（pythoncom 已初始化）。
"""
from __future__ import annotations

from typing import Any

# OLE Automation DISPATCH flags (kept local so the offline unit tests do not
# need pywin32 installed just to import this module).
_DISPATCH_PROPERTYGET = 2
_DISPATCH_PROPERTYPUT = 4


def get_property(obj: Any, name: str) -> dict[str, Any]:
    """按属性名 GET；返回实际值、DISPID，或可诊断的错误。"""
    try:
        ole = getattr(obj, "_oleobj_", obj)
        dispid = int(ole.GetIDsOfNames(0, name))
        # COM dispatch flags: METHOD == 1, PROPERTYGET == 2, PROPERTYPUT == 4.
        # Late-bound T20 properties such as TDbWall.LeftWidth need the real
        # PROPERTYGET flag; Invoke(..., 1, ...) raises DISP_E_MEMBERNOTFOUND.
        value = ole.Invoke(dispid, 0, _DISPATCH_PROPERTYGET, True)
        return {"ok": True, "name": name, "dispid": dispid, "value": value}
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False, "name": name, "value": None,
            "error": f"{type(exc).__name__}: {exc}"[:300],
        }


def put_property(obj: Any, name: str, value: float, dispid: int | None = None) -> dict[str, Any]:
    """按属性名 PUT 一个浮点值；使用 DISPATCH_PROPERTYPUT=4 与 False 的返回值标记。"""
    try:
        ole = getattr(obj, "_oleobj_", obj)
        if dispid is None:
            dispid = int(ole.GetIDsOfNames(0, name))
        ole.Invoke(int(dispid), 0, _DISPATCH_PROPERTYPUT, False, float(value))
        return {"ok": True, "name": name, "dispid": int(dispid)}
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False, "name": name,
            "error": f"{type(exc).__name__}: {exc}"[:300],
        }
