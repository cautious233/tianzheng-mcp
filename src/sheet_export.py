"""Stage plot output locally and publish only a complete new PDF."""
from contextlib import contextmanager
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import tempfile
import time
import uuid
import warnings


def output_path(name):
    dest = PureWindowsPath(name)
    if (not re.fullmatch("[A-Za-z]:", dest.drive) or not dest.is_absolute()
            or dest.suffix.lower() != ".pdf" or ".." in dest.parts
            or any(p.endswith((" ", ".")) or re.search(r'[<>:"|?*\x00-\x1f]', p)
                   or re.fullmatch(r"(?i:con|nul|aux|prn|com[1-9]|lpt[1-9])(?:\..*)?", p)
                   for p in dest.parts[1:])):
        raise ValueError("Specify a new local, absolute PDF path.")
    target = Path(name)
    if os.path.lexists(target):
        raise FileExistsError("PDF path already exists. Choose a new file.")
    return target


@contextmanager
def staging():
    ticket = uuid.uuid4().hex
    base = Path(tempfile.gettempdir()) / ("T20Plot-" + ticket)
    base.mkdir(mode=0o700)
    try:
        yield ticket, base / "plot.pdf"
    finally:
        for attempt in range(5):
            try:
                shutil.rmtree(base)
                break
            except PermissionError:
                if attempt == 4:
                    warnings.warn("The PDF driver still holds a temporary file in " + str(base))
                    break
                time.sleep(0.2)


def deliver(staged, destination):
    with staged.open("rb") as source:
        if source.read(5) != b"%PDF-":
            raise RuntimeError("Plotter did not produce a PDF.")
        size = source.seek(0, os.SEEK_END)
        source.seek(max(0, size - 1024))
        if not source.read().rstrip().endswith(b"%%EOF"):
            raise RuntimeError("PDF was not completely written.")
        source.seek(0)
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive create even if another publisher won the race after preflight.
        with destination.open("xb") as target:
            try:
                shutil.copyfileobj(source, target)
                target.flush()
                if target.tell() != size:
                    raise OSError("Incomplete PDF copy.")
            except Exception:
                target.close()
                destination.unlink(missing_ok=True)
                raise
    return dict(path=str(destination), size=size, magic="%PDF-")


def _verify_page(page, size, number):
    box = page.mediabox
    actual = [float(box.width) * 25.4 / 72, float(box.height) * 25.4 / 72]
    if page.rotation % 180:
        actual.reverse()
    if any(abs(a - b) > 0.5 for a, b in zip(actual, size)):
        raise RuntimeError(f"Sheet {number}: PDF size {actual} differs from paper {size} mm.")


def assemble(staged, reports):
    from pypdf import PdfReader, PdfWriter
    # Trusted input only: one sheet per file from this request's native plotter.
    with PdfWriter() as writer:
        for i, report in enumerate(reports, 1):
            source = staged.parent / f"{i:02}.pdf"
            with PdfReader(source) as reader:
                if len(reader.pages) != 1:
                    raise RuntimeError(f"Sheet {i} must have exactly one page.")
                page = reader.pages[0]
                _verify_page(page, report["paper_mm"], i)
                writer.add_page(page)
        with staged.open("xb") as out:
            writer.write(out)
    with PdfReader(staged) as check:
        if len(check.pages) != len(reports):
            raise RuntimeError("Unexpected merged page count.")
        for i, (page, report) in enumerate(zip(check.pages, reports), 1):
            _verify_page(page, report["paper_mm"], i)


def sheets(doc, path, sheets, apply=False, plot_style="monochrome.ctb"):
    import native_bridge
    destination = output_path(path)
    if type(apply) is not bool:
        raise ValueError("apply must be a boolean.")
    params = dict(sheets=sheets, apply=apply, plot_style=plot_style)
    if not apply:
        return dict(native_bridge.call(doc, "export_sheets", **params), path=str(destination))
    from importlib.util import find_spec
    if not find_spec("pypdf"):
        raise RuntimeError("Install pypdf>=6.21.4,<7 in the Windows MCP runtime before publishing.")
    start = time.monotonic()
    before = doc.GetVariable("DBMOD")
    background = doc.GetVariable("BACKGROUNDPLOT")
    def layout():
        current = doc.ActiveLayout
        return (current.Name, current.ConfigName, current.CanonicalMediaName, current.PlotType,
                current.PlotRotation, current.StyleSheet, current.PlotWithLineweights, current.CenterPlot)
    original = layout()
    with staging() as (ticket, staged):
        info = native_bridge.call(doc, "export_sheets", ticket=ticket, **params)
        if (not info.get("applied") or info.get("page_count") != len(sheets)
                or len(info.get("sheets", [])) != len(sheets)):
            raise RuntimeError("Plot did not confirm all requested sheets.")
        assemble(staged, info["sheets"])
        after = doc.GetVariable("DBMOD")
        if doc.GetVariable("BACKGROUNDPLOT") != background or layout() != original:
            raise RuntimeError("Unexpected plot settings change. Inspect the active drawing.")
        if after != before:
            info["save_prompt_warning"] = "打印后 AutoCAD 可能提示保存。未自动保存或清除修改状态。"
        return dict(info, pdf_verified=True, dbmod_before=before, dbmod_after=after,
                    waited_ms=int((time.monotonic()-start)*1000), **deliver(staged, destination))
