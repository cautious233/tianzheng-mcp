"""Build locally and install the AutoCAD 2024 bundle, without changing trust settings."""
import argparse
import ctypes
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET

SOURCE = Path(__file__).resolve().parent
COMPONENTS = ("Bridge.cs", "Binding.cs", "Components.cs", "Kernel.cs", "Links.cs",
              "Parking.cs", "Plugin.cs", "Revision.cs", "Survey.cs", "Publish.cs", "Openings.cs")
REFERENCES = ("acdbmgd.dll", "acmgd.dll", "accoremgd.dll")
MANIFEST = "PackageContents.xml"
UPGRADE = "{AB340983-4D71-4F76-8B45-12997BF55FB7}"
KNOWN = "8AAB93D7FC5B62BCD8C27D4AF330747613A65B8ADE56AE8AE3487B070BE34DF5"
DLL = Path("Contents", "Windows", "T20McpNative.dll")


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest().upper()


def validate_bundle(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError("Refusing a redirected bundle directory.")
    pkg = ET.parse(path / MANIFEST).getroot()
    if pkg.get("UpgradeCode") != UPGRADE:
        raise ValueError("Different application at target. No changes made.")
    return pkg.attrib["AppVersion"]


def check_host(acad, t20):
    kernel = t20 / "sys24x64" / "tch_kernal.arx"
    if digest(kernel) != KNOWN:
        raise ValueError("Unsupported T20 kernel. No changes made.")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    files = [acad / "acad.exe", compiler, *(acad / name for name in REFERENCES),
             *(SOURCE / name for name in COMPONENTS)]
    for file in files:
        if not file.is_file():
            raise FileNotFoundError(file)
    version = ctypes.WinDLL("version", use_last_error=True)
    exe = str(files[0])
    size = version.GetFileVersionInfoSizeW(exe, None)
    data = ctypes.create_string_buffer(size)
    info, length = ctypes.c_void_p(), ctypes.c_uint()
    if (not size or not version.GetFileVersionInfoW(exe, 0, size, data)
            or not version.VerQueryValueW(data, "\\", ctypes.byref(info), ctypes.byref(length))
            or length.value < 52):
        raise OSError("Cannot verify AutoCAD product version.")
    fixed = ctypes.cast(info, ctypes.POINTER(ctypes.c_uint32))
    if fixed[0] != 0xFEEF04BD or fixed[4] != (24 << 16) + 3:  # VS_FIXEDFILEINFO.dwProductVersionMS
        raise ValueError("Expected AutoCAD 2024 (R24.3).")
    return compiler


def build(stage, compiler, acad):
    dll = stage / DLL
    dll.parent.mkdir(parents=True)
    command = [str(compiler), "/nologo", "/utf8output", "/target:library", "/warnaserror+",
               "/optimize+", "/codepage:65001", "/platform:x64",
               *("/reference:" + str(acad / name) for name in REFERENCES),
               "/reference:System.Web.Extensions.dll", "/reference:System.Core.dll",
               "/out:" + str(dll), *(str(SOURCE / name) for name in COMPONENTS)]
    subprocess.run(command, check=True)
    if not dll.is_file():
        raise RuntimeError("Compiler did not produce a plugin.")
    shutil.copyfile(SOURCE / MANIFEST, stage / MANIFEST)


def switch(root, bundle, stage):
    backup = root / ("T20McpNative.disabled-" + uuid.uuid4().hex)
    if bundle.exists():
        validate_bundle(bundle)
        bundle.rename(backup)
        print("Disabled bundle saved to", backup)
    if stage is None:
        return
    try:
        stage.rename(bundle)
    except OSError:
        if backup.exists() and not bundle.exists():
            backup.rename(bundle)
        raise


def main():
    if os.name != "nt" or sys.maxsize < 2**32 or sys.version_info < (3, 12):
        raise SystemExit("Use 64-bit Python 3.12+ on Windows.")
    program_files = Path(os.environ["ProgramFiles"])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acad", type=Path, default=program_files / "Autodesk" / "AutoCAD 2024")
    parser.add_argument("--t20", type=Path, default=os.getenv("TARCH_T20_HOME") or r"C:\Tangent\TArchT20V9")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="Check prerequisites without changing files")
    modes.add_argument("--uninstall", action="store_true", help="Move the bundle to a disabled backup")
    options = parser.parse_args()
    root = program_files / "Autodesk" / "ApplicationPlugins"
    bundle = root / "T20McpNative.bundle"
    version = validate_bundle(SOURCE)
    if not options.uninstall:
        compiler = check_host(options.acad, options.t20)
        if options.check:
            print("Compatible T20 V9 and AutoCAD 2024. Source version", version)
            return
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise SystemExit("Install or remove from an elevated Windows terminal.")
    tasklist = Path(os.environ["WINDIR"]) / "System32" / "tasklist.exe"
    active = subprocess.check_output([str(tasklist), "/FI", "IMAGENAME eq acad.exe", "/FO", "CSV", "/NH"])
    if b'"acad.exe"' in active.lower():
        raise SystemExit("Save work and close AutoCAD before changing the bundle. No processes were closed.")
    if options.uninstall:
        switch(root, bundle, None)
        return
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="T20McpNative.build-", dir=root) as name:
        stage = Path(name)
        build(stage, compiler, options.acad)
        switch(root, bundle, stage)
    print("Installed", version, bundle, digest(bundle / DLL))
    print("Start T20 and call native_status on a saved drawing.")


if __name__ == "__main__":
    main()
