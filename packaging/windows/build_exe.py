#!/usr/bin/env python3
"""Sestaví TagForge pro Windows, na Linuxu i na Windows: python build_exe.py CÍL

Stáhne samostatný Python (python-build-standalone), PyQt6 a mutagen z PyPI a fpcalc,
přeloží malý spouštěč a z celku udělá složku, zip a instalátor.
Potřeba: x86_64-w64-mingw32-gcc a makensis (Fedora: dnf install mingw64-gcc mingw32-nsis,
Ubuntu: apt install gcc-mingw-w64-x86-64 nsis).
"""
import fnmatch
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
from get_fpcalc import get as get_fpcalc  # noqa: E402

PY_URL = "https://github.com/astral-sh/python-build-standalone/releases/download/20250317/cpython-3.12.9%2B20250317-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
PY_SHA = "ee338839315bdd8af5fc935f9595eca20ebebdd250726c5816b2d0cf94d1e661"
WHEELS = ["PyQt6==6.12.2", "PyQt6-Qt6==6.12.1", "PyQt6-sip==13.13.2", "mutagen==1.48.1"]
QT = ["Core", "Gui", "Widgets", "Network", "Svg"]
PLUGINS = ["platforms/qwindows.dll", "styles/*.dll", "imageformats/qjpeg.dll", "imageformats/qsvg.dll", "imageformats/qico.dll",
           "iconengines/*.dll"]
DROP = ["test", "tkinter", "idlelib", "turtledemo", "ensurepip", "lib2to3", "site-packages", "pydoc_data", "venv", "__pycache__"]


def version():
    with open(os.path.join(ROOT, "tagforge_app", "config.py"), encoding="utf-8") as f:
        return re.search(r'VERSION = "([^"]+)"', f.read()).group(1)


def python(cache):
    p = os.path.join(cache, os.path.basename(PY_URL).replace("%2B", "+"))
    if not os.path.isfile(p):
        with urllib.request.urlopen(PY_URL, timeout=120) as r, open(p + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(p + ".part", p)
    with open(p, "rb") as f:
        if hashlib.sha256(f.read()).hexdigest() != PY_SHA:
            os.remove(p)
            raise SystemExit("Python: nesouhlasí kontrolní součet")
    return p


def main(dist):
    ver = version()
    cache, work, out = (os.path.join(ROOT, "build", x) for x in ("cache", "work", "TagForge"))
    for d in (work, out):
        shutil.rmtree(d, ignore_errors=True)
    for d in (cache, work, out, dist):
        os.makedirs(d, exist_ok=True)
    inner = os.path.join(out, "_internal")
    # Python
    with tarfile.open(python(cache)) as t:
        t.extractall(work, filter="data")
    py = os.path.join(work, "python")
    shutil.copytree(os.path.join(py, "Lib"), os.path.join(inner, "Lib"), ignore=shutil.ignore_patterns(*DROP))
    shutil.copytree(os.path.join(py, "DLLs"), os.path.join(inner, "DLLs"),
                    ignore=shutil.ignore_patterns("_tkinter*", "tcl*", "tk*", "_test*", "_ctypes_test*", "sqlite3.dll", "_sqlite3.pyd", "*.pdb"))
    for n in ("python312.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy(os.path.join(py, n), inner)
    with open(os.path.join(inner, "python312._pth"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("Lib\nDLLs\nLib\\site-packages\napp\n")
    # knihovny
    wh = os.path.join(cache, "wheels")
    subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "--platform", "win_amd64",
                    "--python-version", "3.12", "-d", wh, *WHEELS], check=True)
    sp = os.path.join(inner, "Lib", "site-packages")
    keep = ["PyQt6/__init__.py", "PyQt6/sip*.pyd", "PyQt6/Qt6/translations/qtbase_cs.qm", "mutagen/*", "*.dist-info/licenses/*",
            *(f"PyQt6/Qt{m}.pyd" for m in QT), *(f"PyQt6/Qt6/bin/Qt6{m}.dll" for m in QT), "PyQt6/Qt6/bin/msvcp140*.dll",
            "PyQt6/Qt6/bin/vcruntime140*.dll", "PyQt6/Qt6/bin/icu*.dll", *(f"PyQt6/Qt6/plugins/{p}" for p in PLUGINS)]
    for w in WHEELS:
        n, v = w.split("==")
        f = next(x for x in glob.glob(wh + "/*.whl") if os.path.basename(x).lower().startswith(f"{n.lower().replace('-', '_')}-{v}-"))
        with zipfile.ZipFile(f) as z:
            for i in z.namelist():
                if any(fnmatch.fnmatch(i, k) for k in keep) and not i.endswith(".pyi"):
                    z.extract(i, sp)
    # aplikace
    app = os.path.join(inner, "app")
    shutil.copytree(os.path.join(ROOT, "tagforge_app"), os.path.join(app, "tagforge_app"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(ROOT, "tagforge.py"), app)
    shutil.copy(get_fpcalc(cache), app)
    shutil.copy(os.path.join(ROOT, "LICENSE"), os.path.join(out, "LICENSE.txt"))
    # spouštěč
    with open(os.path.join(HERE, "launcher.rc.in"), encoding="utf-8") as f:
        rc = f.read().replace("@VERSION@", ver).replace("@NUM@", ",".join((ver.split(".") + ["0"] * 4)[:4]))
    with open(os.path.join(work, "launcher.rc"), "w", encoding="utf-8") as f:
        f.write(rc)
    pre = "x86_64-w64-mingw32-"
    windres = shutil.which(pre + "windres") or shutil.which("windres")
    subprocess.run([windres, "-I", HERE, os.path.join(work, "launcher.rc"), os.path.join(work, "rc.o")], check=True)
    subprocess.run([pre + "gcc", "-O2", "-s", "-municode", "-mwindows", "-static", "-Wall", os.path.join(HERE, "launcher.c"),
                    os.path.join(work, "rc.o"), "-o", os.path.join(out, "TagForge.exe")], check=True)
    # instalátor a přenosná verze
    subprocess.run(["makensis", "-V2", "-INPUTCHARSET", "UTF8", f"-DVER={ver}", f"-DSRC={out}",
                    f"-DOUT={os.path.join(os.path.abspath(dist), f'TagForge-{ver}-setup.exe')}", os.path.join(HERE, "tagforge.nsi")], check=True)
    with open(os.path.join(out, "_internal", "portable.txt"), "w", encoding="utf-8") as f:
        f.write("Nastavení se ukládá do složky TagForge-data vedle programu.\n")
    shutil.make_archive(os.path.join(dist, f"TagForge-{ver}-portable"), "zip", os.path.dirname(out), "TagForge")
    print("OK", dist)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist")))
