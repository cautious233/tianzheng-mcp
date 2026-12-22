"""Run the selected upstream commands on the already verified desktop STA."""
from typing import Any, Callable
from contextvars import ContextVar
from contextlib import contextmanager
import time

_session = ContextVar("active_t20", default=None)


@contextmanager
def bind(app, doc, writable=False):
    token = _session.set((app, doc, writable, str(doc.FullName), int(doc.HWND)))
    try:
        yield
    finally:
        _session.reset(token)


def _active_document():
    app, doc, _, name, hwnd = _session.get()
    current = app.ActiveDocument
    if int(current.HWND) != hwnd or str(current.FullName) != name:
        raise AcadError("Active drawing changed, operation stopped.")
    return doc


def _attach_app():
    _active_document()
    return _session.get()[0]


def _com(fn, *args, timeout=None, **kwargs):
    # The desktop bridge already runs one job in a single initialized COM thread.
    _active_document()
    return fn(*args, **kwargs)


def is_owned_document(doc):
    return _session.get()[2] and doc is _active_document()


def allow_foreign_document():
    return False


class AcadError(RuntimeError):
    """Raised when the AutoCAD COM link is unavailable or unusable."""

RPC_E_CALL_REJECTED = -2147418111
RPC_E_SERVERCALL_RETRYLATER = -2147417846
BUSY_HRESULTS = {RPC_E_CALL_REJECTED, RPC_E_SERVERCALL_RETRYLATER}


def is_busy_error(exc: BaseException) -> bool:
    """True when the COM error means 'AutoCAD was busy, try again'."""
    code = getattr(exc, "hresult", None)
    if code is None:
        args = getattr(exc, "args", ())
        code = args[0] if args and isinstance(args[0], int) else None
    return code in BUSY_HRESULTS


def call_with_retry(
    fn: Callable[[], Any],
    attempts: int = 20,
    delay: float = 0.5,
    label: str = "COM call",
) -> Any:
    """Retry a COM call while AutoCAD is busy or has a modal dialog open.

    AutoCAD rejects calls with RPC_E_CALL_REJECTED whenever it is not quiescent
    (a command is running, a dialog is up, or the user is dragging). This is
    normal, not an error, so we retry before giving up.
    """
    last: BaseException | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last = exc
            if not is_busy_error(exc):
                raise
            time.sleep(delay)
    raise AcadError(
        f"{label} kept being rejected by AutoCAD for {attempts * delay:.0f}s "
        "(RPC_E_CALL_REJECTED). AutoCAD is busy: finish or press ESC on the "
        "active command / close the open dialog, then retry."
    ) from last

def doc_name(doc: Any, default: str | None = None) -> str | None:
    """Read doc.Name without ever raising.

    Any direct `doc.Name` access raises RPC_E_CALL_REJECTED while AutoCAD is
    busy, and a bare getattr() inside an error message is enough to mask the real
    error. Always go through this helper.
    """
    try:
        return str(call_with_retry(lambda: doc.Name, attempts=3, delay=0.25))
    except Exception:
        return default
