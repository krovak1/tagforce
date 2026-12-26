#!/usr/bin/env python3
"""TagForge – oprava ID3 tagů podle zvuku i textu: tagforge [SOUBOR|SLOŽKA ...]"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tagforge_app.config import VERSION  # noqa: E402


def main():
    ap = argparse.ArgumentParser(prog="tagforge", description="TagForge – oprava ID3 tagů podle zvuku i textu")
    ap.add_argument("paths", nargs="*", help="soubory nebo složky")
    ap.add_argument("--selftest", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args()
    import traceback
    from tagforge_app import store

    def oops(*e):       # neošetřená chyba nesmí okno shodit; zapíše se do souboru
        text = "".join(traceback.format_exception(*e))
        try:
            os.makedirs(store.data_dir(), exist_ok=True)
            with open(os.path.join(store.data_dir(), "chyby.log"), "a", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            pass
        if sys.stderr:
            sys.stderr.write(text)
    sys.excepthook = oops
    from tagforge_app.ui import main as gui
    r = gui([os.path.abspath(p) for p in a.paths], a.selftest)
    for f in (sys.stdout, sys.stderr):
        if f:
            f.flush()
    os._exit(r)         # Python by jinak rušil okna Qt v náhodném pořadí


if __name__ == "__main__":
    sys.exit(main())
