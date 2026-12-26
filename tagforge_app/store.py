"""Nastavení, složky aplikace a záloha původních tagů. Bez Qt."""
import json
import os
import threading
import time

WIN = os.name == "nt"
DEFAULTS = {"theme": "dark", "size": [1180, 760], "dir": "", "cover": True, "rename": False, "keep": False, "auto": False,
            "user_key": "", "key_from": ""}
_cfg = None
_lock = threading.RLock()


def portable():
    """Složka pro nastavení vedle přenosné verze pro Windows, jinak prázdné."""
    d = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))     # _internal
    if WIN and os.path.isfile(os.path.join(d, "portable.txt")):
        d = os.path.join(os.path.dirname(d), "TagForge-data")
        try:
            os.makedirs(d, exist_ok=True)
            return d
        except OSError:
            pass
    return ""


def _conf(name):
    if WIN:
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser(r"~\AppData\Roaming"), name)
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), name.lower())


def conf_dir():
    return portable() or _conf("TagForge")


def data_dir():
    if portable():
        return portable()
    if WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"), "TagForge")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "tagforge")


def write_json(path, obj, private=False):
    """Zápis přes dočasný soubor, aby pád uprostřed nezničil původní data."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def cfg():
    global _cfg
    with _lock:
        if _cfg is None:
            _cfg = json.loads(json.dumps(DEFAULTS))
            d = read_json(os.path.join(conf_dir(), "config.json"), {})
            for k, v in (d if isinstance(d, dict) else {}).items():
                if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
                    _cfg[k] = v
        return _cfg


def get(key):
    return cfg()[key]


def put(key, value):
    with _lock:
        cfg()[key] = value
        try:
            write_json(os.path.join(conf_dir(), "config.json"), cfg(), private=True)
        except OSError:
            pass


def user_key():
    """Osobní klíč AcoustID: vlastní, jinak ten z AudioForge na stejném počítači."""
    if get("user_key"):
        return get("user_key")
    d = read_json(os.path.join(_conf("AudioForge"), "config.json"), {})
    a = d.get("acoustid") if isinstance(d, dict) else None
    k = a.get("user") if isinstance(a, dict) else ""
    return k.strip() if isinstance(k, str) else ""


# --- záloha: jeden soubor na jedno kliknutí na Opravit ---

def _undo_dir():
    return os.path.join(data_dir(), "zaloha")


def undo_list():
    try:
        return sorted(os.path.join(_undo_dir(), n) for n in os.listdir(_undo_dir()) if n.endswith(".json"))
    except OSError:
        return []


def undo_new():
    old = undo_list()
    for p in old[:-49]:
        try:
            os.remove(p)
        except OSError:
            pass
    return os.path.join(_undo_dir(), f"{time.time_ns():020d}.json")


def undo_add(path, log):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(log, ensure_ascii=False) + "\n")


def undo_read(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for ln in f:
            try:
                out.append(json.loads(ln))
            except ValueError:          # řádek uříznutý pádem počítače
                pass
    return out
