"""Rozpoznání skladeb. Bez Qt.

1. podle zvuku: otisk (Chromaprint) a databáze AcoustID,
2. podle textu i s překlepy: MusicBrainz a Deezer,
3. když nic, aspoň se spraví rozbitá čeština a vyplní údaje z názvu souboru.
"""
import difflib
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import config, store, tags

ACOUSTID = "https://api.acoustid.org/v2/"
MB = "https://musicbrainz.org/ws/2/"
DEEZER = "https://api.deezer.com/"
COVERS = "https://coverartarchive.org/release-group/"
AUTO = .8           # od téhle jistoty je skladba „rozpoznaná“ a opraví se s ostatními
SURE = .9           # od téhle jistoty podle zvuku se už nehledá i podle textu
NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}
FIELDS = ("artist", "title", "album", "albumartist", "year", "trackno", "genre")


class IdentifyError(Exception):
    pass


# --- čištění textu ---

JUNK = re.compile(r"\s*[\(\[][^\)\]]*\b(official|lyrics?|lyric|audio|video|videoklip|oficiální|oficialni|hd|hq|4k|visuali[sz]er|full song|"
                  r"\d{2,3} ?kbps|text písně|s textem)\b[^\)\]]*[\)\]]|\s*\[[\w-]{11}\]\s*$|\s*\b\d{2,3} ?kbps\b", re.I)
WEB = re.compile(r"\s*[-–|(\[]*\s*\b(www\.\S+|https?://\S+|[\w-]+\.(com|net|org|info|cz|sk|ru|to|cc|eu)\b)\s*[)\]]*", re.I)
_WHAT = (r"(title|track ?title|artists?|album|track|song|audio ?track|n[aá]z[eo]v|n[aá]zvu|interpret[aiu]?|um[eě]lec|um[eě]lce|"
         r"skladb[ay]|stop[ay]|nahr[aá]vka)")
_NO = r"(no|unknown|untitled|undefined|unnamed|bez|nezn[aá]m[yýaáeé]|nezn[aá]m[eé]ho|new|nov[aáyý]|various|r[uů]zn[ií])"
EMPTY = re.compile(rf"^[\W_]*({_NO}[\s_-]*{_WHAT}|{_WHAT}|unknown|untitled|undefined|nezn[aá]m[yýaáeé]|various|null|none|n/?a|v\.?a\.?|"
                   r"rec(ord)?(ing)?|voice|output|download|video|file)?[\W_]*\d*[\W_]*$", re.I)
CZ = set("ěščřžýáíéúůďťňĚŠČŘŽÝÁÍÉÚŮĎŤŇľĺŕäôĽĹŔÄÔ")
_BAD = set("øìèùò¾ïØÌÈÙÒÏ")      # ř ě č ů ň ľ ď, když se cp1250 přečte jako latin-1


def fix_text(s, czech=False):
    """Spraví rozbitou češtinu: „Pøíbìh“ i „PÅ™Ã­bÄ›h“ → „Příběh“. czech = vedlejší pole je rozbité určitě."""
    s = re.sub(r"[\x00-\x08\x0b-\x1f\u200b\ufeff]", "", s or "").strip()
    if s.isascii():
        return s
    for enc in ("cp1252", "latin-1", "cp1250"):
        try:
            u = s.encode(enc).decode("utf-8")
            if not any(unicodedata.category(c)[0] == "C" for c in u):
                return u.strip()
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    bad = {c for c in s if c in _BAD or "\x80" <= c <= "\x9f"}
    if bad and not any(c in "ěřůňľďť" for c in s.lower()):
        # jedno „è“ může být poctivá francouzština, „ø“ dánština; čeština jich mívá víc, nebo má vedle š, ž, ý
        sure = czech or bad & set("ìøÌØ") and any(c in "áíéýúÁÍÉÝÚ" for c in s) or len({c.lower() for c in bad}) > 1 or any("\x80" <= c <= "\x9f" for c in bad) or any(c in "šžýŠŽÝ" for c in s)
        if sure:
            for enc in ("cp1252", "latin-1"):
                try:
                    u = s.encode(enc).decode("cp1250")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    continue
                if all(c in CZ or c.isascii() or not c.isalpha() for c in u):
                    return u
    return s


def clean(s, czech=False):
    """Text bez smetí (reklamy webů, „Official Video“, podtržítka). Zástupné texty typu „No Title“ → prázdno."""
    s = fix_text(s, czech)
    if "_" in s and " " not in s:
        s = s.replace("_", " ")
    x = WEB.sub(" ", JUNK.sub("", s))
    x = re.sub(r"\s+", " ", x).strip(" \t-–|_")
    return "" if EMPTY.match(x) and not re.fullmatch(r"\d+", x) else x


def from_name(path):
    """Interpret a název z názvu souboru: „01 - Interpret - Název“, „Interpret_-_Název“…"""
    stem = fix_text(os.path.splitext(os.path.basename(path))[0]).replace("_", " ")
    stem = re.sub(r"\s+", " ", WEB.sub(" ", JUNK.sub("", stem))).strip()
    stem = re.sub(r"\s*\(\d\)$", "", stem)                # kopie „(1)“
    stem = re.sub(r"\s*[-–]?\s*(copy|kopie)$", "", stem, flags=re.I)
    no = 0
    m = re.match(r"^\(?(\d{1,3})\)?(?:\s*[.\-–)]\s*|(?<=0\d)\s+)(?=\S)(.+)$", stem)
    if m and re.search(r"[^\W\d]", m.group(2)):
        no, stem = int(m.group(1)), m.group(2).strip()
    p = [x.strip() for x in re.split(r"\s+[-–—]\s+", stem) if x.strip()]
    if len(p) == 1 and stem.count("-") == 1 and " " in stem:       # „Karel Gott-Lady Carneval“
        a, t = (x.strip() for x in stem.split("-"))
        if len(a) > 2 and len(t) > 2:
            p = [a, t]
    if len(p) == 1 and " " not in stem and stem.count("-") > 1:     # nazev-souboru-s-pomlckami
        p = [stem.replace("-", " ")]
    if len(p) >= 3 and re.fullmatch(r"\d{1,3}", p[-2]):              # Interpret - Album - 05 - Název
        no = no or int(p[-2])
    a, t = (p[0], p[-1]) if len(p) > 1 else ("", p[0] if p else "")
    a, t = clean(a), clean(t)
    if re.fullmatch(r"\d*", t) or re.fullmatch(r"[0-9a-f]{8,}", t, re.I):
        t = ""
    return a, t, no


def current(path):
    """Co je v souboru a z čeho se bude hledat."""
    have = tags.raw(path)
    texts = [str(have.get(k) or "") for k in ("title", "artist", "album")]
    czech = any(fix_text(x) != x and set(fix_text(x)) & CZ for x in texts)
    q = {k: clean(str(have.get(k) or ""), czech) for k in ("title", "artist", "album", "albumartist", "genre")}
    if re.fullmatch(r"\d+", q["title"]) and not q["artist"]:
        q["title"] = ""
    q["tagged"] = bool(q["title"] and q["artist"])
    a, t, no = from_name(path)
    if not q["artist"] and " - " in q["title"]:         # celé „Interpret - Název“ v poli Název
        q["artist"], q["title"] = (clean(x) for x in q["title"].split(" - ", 1))
    if not q["title"]:
        q["title"] = t
        q["artist"] = q["artist"] or a
    elif not q["artist"] and a and alike(t, q["title"]) > .6:
        q["artist"] = a
    q["trackno"] = have.get("trackno") or no
    q["duration"] = have.get("duration") or 0
    q["dirs"] = [clean(x) for x in os.path.dirname(os.path.abspath(path)).replace("\\", "/").split("/")[-2:]]
    return have, q


def fold(s):
    s = unicodedata.normalize("NFKD", (s or "").lower().replace("ł", "l").replace("ø", "o").replace("ß", "ss").replace("&", " and "))
    s = re.sub(r"[^\w]+", " ", "".join(c for c in s if not unicodedata.combining(c)))
    return re.sub(r"\s+", " ", s.replace("_", " ")).strip()


def alike(a, b):
    a, b = fold(a), fold(b)
    if not a or not b:
        return 0.0
    r = difflib.SequenceMatcher(None, a, b, False).ratio()
    return max(r, difflib.SequenceMatcher(None, " ".join(sorted(a.split())), " ".join(sorted(b.split())), False).ratio() - .02)


def _artist_alike(a, b):
    """„Queen feat. David Bowie“ × „Queen“ je skoro totéž."""
    first = re.split(r"\s*(?:,|;|/|&|\bfeat\b\.?|\bft\b\.?|\bvs\b\.?|\ba\b|\band\b)\s*", b or "", maxsplit=1, flags=re.I)[0]
    mine = re.split(r"\s*(?:,|;|/|&|\bfeat\b\.?|\bft\b\.?|\bvs\b\.?)\s*", a or "", maxsplit=1, flags=re.I)[0]
    return max(alike(a, b), alike(mine, b) - .04, alike(a, first) - .04, alike(mine, first) - .06)


# --- síť ---

class _Limiter:
    """Databáze jsou zdarma, když se neptáme častěji, než povolují."""
    def __init__(self, gap):
        self.gap, self.t, self.lock = gap, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            d = self.t + self.gap - time.monotonic()
            if d > 0:
                time.sleep(d)
            self.t = time.monotonic()


_mb, _ac, _dz, _ca = _Limiter(1.1), _Limiter(.4), _Limiter(.15), _Limiter(.5)
PAUSES = (1.5, 3, 5)
_down = {}                  # služba -> do kdy ji už tolik nezkoušet
sound_off = ""              # "user" / "key": AcoustID klíče odmítl, do změny klíče se neptat


def _open(req, limit):
    with urllib.request.urlopen(req, timeout=12) as r:
        b = r.read(limit + 1)
        if len(b) > limit:
            raise OSError("příliš velká odpověď")
        return gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b


def _fetch(req, wait, name, tries=0, limit=8_000_000):
    """tries: 0 = u přetíženého serveru trpělivě, 1 = jen jednou."""
    if not tries:
        tries = 1 if _down.get(name, 0) > time.monotonic() else len(PAUSES) + 1
    slow, err = 0, ""
    for i in range(tries):
        wait.wait()
        try:
            b = _open(req, limit)
            _down.pop(name, None)
            return b
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (429, 500, 502, 503, 504):
                raise IdentifyError(_message(e, name)) from e
            err = f"{name} je teď přetížený, zkuste to za chvíli znovu"
        except OSError as e:
            err, slow = f"{name}: nejde se připojit ({getattr(e, 'reason', e)})", slow + 1
            if slow == 2:
                break
        if i + 1 < tries:
            time.sleep(PAUSES[min(i, len(PAUSES) - 1)])
    _down[name] = time.monotonic() + 60
    raise IdentifyError(err)


CODES = {4: "key", 6: "user", 21: "user"}


def _message(e, name):
    try:
        x = json.loads(e.read(20_000)).get("error") or {}
        if isinstance(x, dict):
            return CODES.get(x.get("code"), f"{name}: {x.get('message') or e.code}")
    except (ValueError, OSError, AttributeError):
        pass
    return f"{name}: HTTP {e.code}"


def _json(b):
    try:
        d = json.loads(b) if b else {}
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _get(url, wait, name, tries=0):
    return _json(_fetch(urllib.request.Request(url, headers={"User-Agent": config.UA}), wait, name, tries))


# --- podle zvuku ---

def fpcalc():
    """Přibalený (Windows) nebo systémový fpcalc."""
    for d in (getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))):
        p = os.path.join(d, "fpcalc.exe")
        if d and os.name == "nt" and os.path.isfile(p):
            return p
    return shutil.which("fpcalc")


def fingerprint(path):
    """(délka v s, otisk prvních dvou minut)"""
    exe = fpcalc()
    if not exe:
        raise IdentifyError("Chybí program fpcalc (balíček chromaprint-tools)")
    r = subprocess.run([exe, "-json", os.path.abspath(path)], capture_output=True, stdin=subprocess.DEVNULL, timeout=120, **NOWIN)
    d = _json(r.stdout)
    if not d.get("fingerprint"):
        raise IdentifyError("Zvuk nejde přečíst, soubor je možná poškozený")
    return float(d.get("duration") or 0), d["fingerprint"]


def _acoustid(method, data):
    data = {"client": config.ACOUSTID_KEY, "format": "json", **data}
    req = urllib.request.Request(ACOUSTID + method, data=gzip.compress(urllib.parse.urlencode(data).encode()), headers={
        "User-Agent": config.UA, "Content-Encoding": "gzip", "Content-Type": "application/x-www-form-urlencoded"})
    d = _json(_fetch(req, _ac, "AcoustID"))
    if d.get("status") != "ok":
        x = d.get("error") or {}
        raise IdentifyError(CODES.get(x.get("code"), "AcoustID: " + str(x.get("message", "?"))))
    return d


def link_request(device):
    """(klíč, kód, adresa) pro propojení účtu; klíč začne platit po schválení na webu."""
    u = _acoustid("user/request_link", {"device": device[:100]})["user"]
    url = u["link"]["url"]
    if not url.startswith("https://acoustid.org/"):
        raise IdentifyError("AcoustID: neočekávaná adresa")
    return u["apikey"], u["link"]["code"], url


def link_state(key):
    return (_acoustid("user/link_status", {"user": key}).get("key") or {}).get("state", "unknown")


def lookup(dur, fp):
    """[(skóre, počet zdrojů, nahrávka ve tvaru jako z MusicBrainz)] podle otisku."""
    q = {"duration": int(round(dur)), "fingerprint": fp, "meta": "recordings releasegroups releases tracks sources"}
    if store.user_key():
        q["user"] = store.user_key()
    out = []
    for r in _acoustid("lookup", q).get("results") or []:
        for x in r.get("recordings") or []:
            if x.get("title"):
                gap = abs((x.get("duration") or dur) - dur)
                out.append((float(r.get("score") or 0) - min(.3, gap / 60), int(x.get("sources") or 1), _record(x)))
    return sorted(out, key=lambda t: (-t[0], -t[1]))


def _credit(a):
    return "".join((x.get("name") or (x.get("artist") or {}).get("name", "")) + (x.get("joinphrase") or "")
                   for x in a or [] if isinstance(x, dict)).strip()


def _people(arts):
    arts = arts or []
    return [{"name": a.get("name", ""), "joinphrase": a.get("joinphrase") or ("" if i == len(arts) - 1 else ", ")}
            for i, a in enumerate(arts)]


def _record(x):
    """Nahrávka z AcoustID ve tvaru MusicBrainz, album se pak vybírá stejně."""
    rels = []
    for g in x.get("releasegroups") or []:
        rs = g.get("releases") or []
        years = [str(r["date"]["year"]) for r in rs if isinstance(r.get("date"), dict) and r["date"].get("year")]
        year = min(years, default="")
        tr = [t for r in rs for m in r.get("mediums") or [] for t in m.get("tracks") or []]
        rels.append({"title": g.get("title") or (rs[0].get("title") if rs else "") or "", "date": year,
                     "artist-credit": _people(g.get("artists") or (rs[0].get("artists") if rs else None)),
                     "release-group": {"id": g.get("id", ""), "primary-type": g.get("type"), "first-release-date": year,
                                       "secondary-types": g.get("secondarytypes") or []},
                     "media": [{"tracks": tr[:1]}]})
    return {"id": x["id"], "title": x["title"], "artist-credit": _people(x.get("artists")), "releases": [r for r in rels if r["title"]]}


def _rank(r):
    """Řadové album, potom EP a singl; výběry a koncerty až nakonec; nejstarší vydání."""
    g = r.get("release-group") or {}
    rank = ({"Album": 0, "EP": 1, "Single": 2}.get(g.get("primary-type"), 3) + (4 if g.get("secondary-types") else 0)
            + (2 if r.get("status") not in (None, "Official") else 0)
            + (3 if _credit(r.get("artist-credit")).lower() == "various artists" else 0))
    return rank, r.get("date") or "9999"


def _release(rec, album=""):
    """Album, které už v souboru je (i s překlepem), jinak nejvhodnější."""
    rs = rec.get("releases") or []
    if album:
        near = [(alike(album, r.get("title", "")), r) for r in rs]
        top = max((s for s, _r in near), default=0)
        if top >= .78:
            return min((r for s, r in near if s > top - .01), key=_rank)
    return min(rs, key=_rank, default=None)


def _result(rec, score, how, album=""):
    art = _credit(rec.get("artist-credit"))
    out = {"title": rec.get("title", ""), "artist": art, "album": "", "albumartist": "", "year": "", "trackno": 0, "genre": "",
           "rg": "", "cover_url": "", "score": round(max(0.0, min(1.0, score)), 2), "how": how}
    r = _release(rec, album)
    if r:
        g = r.get("release-group") or {}
        out.update(album=r.get("title", ""), rg=g.get("id", ""),
                   year=(g.get("first-release-date") or r.get("date") or rec.get("first-release-date") or "")[:4],
                   albumartist=_credit(r.get("artist-credit")) or art)
        for m in r.get("media") or []:
            for t in m.get("tracks") or m.get("track") or []:
                n = re.match(r"\d+", str(t.get("position") or t.get("number") or ""))
                if n and (not t.get("recording") or t["recording"].get("id") == rec.get("id")):
                    out["trackno"] = out["trackno"] or int(n.group())
    gs = sorted(rec.get("genres") or [], key=lambda x: -(x.get("count") or 0))
    if gs:
        out["genre"] = gs[0]["name"].capitalize()
    return out


def by_sound(path, q, step):
    global sound_off
    step("poslouchám…")
    dur, fp = fingerprint(path)
    q["duration"] = q["duration"] or dur
    step("AcoustID…")
    try:
        hits = lookup(dur, fp)
    except IdentifyError as e:
        if str(e) in ("user", "key"):
            sound_off = str(e)
        raise
    if not hits:
        return []
    most = max(h[1] for h in hits)

    def order(h):       # stejně dobré shody rozhodne text v souboru a počet lidí, kteří otisk potvrdili
        return (round(h[0], 1), alike(q["title"], h[2]["title"]) + _artist_alike(q["artist"], _credit(h[2]["artist-credit"])) + h[1] / most)
    out, seen = [], set()
    for h in sorted(hits, key=order, reverse=True):
        k = (fold(h[2]["title"]), fold(_credit(h[2]["artist-credit"])))
        if k in seen or len(out) == 6:
            continue
        seen.add(k)
        rec = h[2]
        if not out and _down.get("MusicBrainz", 0) < time.monotonic():      # žánr a přesnější album, když server zrovna stíhá
            step("MusicBrainz…")
            try:
                full = _get(MB + "recording/" + urllib.parse.quote(rec["id"]) + "?fmt=json&inc=artist-credits+releases+release-groups+media+genres",
                            _mb, "MusicBrainz", 1)
                rec = full if full.get("title") else rec
            except IdentifyError:
                pass
        r = _result(rec, h[0], "sound", q["album"])
        if q["tagged"] and r["score"] >= AUTO:
            # v souboru je napsaná úplně jiná skladba, než jaká hraje: ať to potvrdí člověk
            same = max(alike(q["title"], r["title"]), _artist_alike(q["artist"], r["artist"]))
            if same < .5:
                r.update(score=.75, note="Zvuk neodpovídá tagům v souboru, zkontrolujte ho poslechem.")
        out.append(r)
    return out


# --- podle textu ---

def _fuzzy(field, text):
    """Slova hledaná i s překlepy (jedno až dvě jiná písmena)."""
    ws = [w for w in fold(text).split() if w not in ("and", "or", "not", "feat", "ft", "the", "a")][:8]
    return f"{field}:({' '.join(w + ('~2' if len(w) > 7 else '~1') if len(w) > 3 else w for w in ws)})" if ws else ""


def _same(a, b):
    """Stejný název až na překlepy: každé delší slovo má v druhém názvu podobné. „Jasná zpráva“ není „Jasná páka“."""
    ws = fold(b).split()
    joined = "".join(ws)
    return alike(a, b) >= .7 and all(
        w in joined or max((difflib.SequenceMatcher(None, w, x, False).ratio() for x in ws), default=0) >= .72
        for w in fold(a).split() if len(w) > 3)


def _score(q, artist, title, dur):
    ta, tt = q["artist"], q["title"]
    if ta:
        s = .5 * alike(tt, title) + .5 * _artist_alike(ta, artist)
        swap = .5 * alike(ta, title) + .5 * _artist_alike(tt, artist) - .03       # „Název - Interpret“ obráceně
        s = max(s, swap)
        # jiná skladba od stejného interpreta (nebo naopak) nesmí projít jen díky druhé polovině a délce
        if not (_same(tt, title) and _artist_alike(ta, artist) >= .7 or _same(ta, title) and _artist_alike(tt, artist) >= .7):
            s = min(s, AUTO - .06)
    else:
        s = .5 * alike(tt, title) + .18
        if any(_artist_alike(d, artist) > .88 for d in q["dirs"]):    # interpret je ve jméně složky
            s = .5 * alike(tt, title) + .46
        s = max(s, alike(tt, f"{artist} {title}") - .03)               # „Interpret Název“ bez pomlčky
    if dur and q["duration"]:
        gap = abs(dur - q["duration"])
        s += .04 if gap <= 3 else -min(.45, (gap - 3) / 60)
    else:
        s -= .12
    return min(.99, s)


def _musicbrainz(q):
    ta, tt = q["artist"], q["title"]
    qs = []
    if ta:
        a, b = _fuzzy("recording", tt), _fuzzy("artist", ta)
        c, d = _fuzzy("recording", ta), _fuzzy("artist", tt)
        qs.append(f"({a} AND {b}) OR ({c} AND {d})" if a and b and c and d else a or b)
    else:
        qs.append(_fuzzy("recording", tt))
        if len(fold(tt).split()) > 1:
            qs.append(f"{_fuzzy('recording', tt)} AND {_fuzzy('artist', tt)}")
    out = []
    for x in filter(None, qs):
        url = MB + "recording?" + urllib.parse.urlencode({"query": x, "limit": 50, "fmt": "json"})
        for r in _get(url, _mb, "MusicBrainz").get("recordings") or []:
            s = _score(q, _credit(r.get("artist-credit")), r.get("title", ""), (r.get("length") or 0) / 1000)
            if s > .5:
                out.append((s, r))
    # ze stejně dobrých ta s pořádným albem
    out.sort(key=lambda h: (-round(h[0], 2), _rank(_release(h[1], q["album"]) or {})))
    return [_result(r, s, "text", q["album"]) for s, r in out]


def _deezer(q):
    url = DEEZER + "search?" + urllib.parse.urlencode({"q": f"{q['artist']} {q['title']}".strip()[:120], "limit": 15})
    out = []
    for x in _get(url, _dz, "Deezer", 2).get("data") or []:
        try:
            ver = x.get("title_version") or ""
            title = x["title_short"] if re.search(r"remaster|album version|original", ver, re.I) and x.get("title_short") else x["title"]
            art, alb = x["artist"]["name"], x.get("album") or {}
            s = _score(q, art, title, x.get("duration") or 0)
            if s > .5:
                out.append({"title": title, "artist": art, "album": alb.get("title") or "", "albumartist": "", "year": "", "trackno": 0,
                            "genre": "", "rg": "", "cover_url": alb.get("cover_xl") or alb.get("cover_big") or "", "score": round(s, 2),
                            "how": "deezer", "dz": x.get("id")})
        except (KeyError, TypeError):
            continue
    out.sort(key=lambda r: (-r["score"], -(alike(q["album"], r["album"]) if q["album"] else 0)))
    if out:
        x = _get(f"{DEEZER}track/{int(out[0]['dz'])}", _dz, "Deezer", 1)
        out[0].update(year=str(x.get("release_date") or "")[:4], trackno=int(x.get("track_position") or 0),
                      albumartist=((x.get("album") or {}).get("artist") or {}).get("name") or out[0]["artist"])
    return out


def by_text(q, step):
    if not q["title"]:
        return []
    found, errs = [], []
    for name, fn in (("MusicBrainz…", _musicbrainz), ("Deezer…", _deezer)):
        step(name)
        try:
            found += fn(q)
        except IdentifyError as e:
            errs.append(e)
        if found and max(r["score"] for r in found) >= .97:
            break
    if not found and errs:
        raise errs[0]
    return _best(found)


def looser(q):
    """Volnější podoby hledaného textu: bez hostů, bez závorek a jen podle názvu. Živé verze a remixy zůstávají, jsou to jiné nahrávky."""
    feat = r"\s*[(\[]?\b(feat|ft|featuring|vs)\b\.?.*$"
    title = re.sub(feat, "", q["title"], flags=re.I)
    title = re.sub(r"\s*[(\[](?![^)\]]*\b(live|živě|koncert|remix|mix|edit|acoustic|akustick|unplugged|demo|instrumental|karaoke|cover)[^)\]]*[)\]])[^)\]]*[)\]]",
                   "", title, flags=re.I).strip()
    artist = re.split(r"\s*(?:,|;|/|&|\+)\s*", re.sub(feat, "", q["artist"], flags=re.I))[0].strip()
    out = []
    for a, t in ((artist, title), ("", title), ("", f"{artist} {title}".strip())):
        if t and (a, t) != (q["artist"], q["title"]) and (a, t) not in out:
            out.append((a, t))
    return [dict(q, artist=a, title=t) for a, t in out]


def by_text_deep(q, step):
    """Druhý pokus pro vyčištěné skladby: běžné hledání, a když nestačí, volnější."""
    found, err = [], None
    for x in [q, *looser(q)]:
        try:
            for r in by_text(x, step):
                if q["artist"] and not x["artist"]:      # hledalo se bez interpreta: rozhodne, jestli sedí i ten
                    a = _artist_alike(q["artist"], r["artist"])
                    if a > .75:
                        r["score"] = round(min(.95, r["score"] + .25 * a), 2)
                found.append(r)
        except IdentifyError as e:
            err = err or e
        if found and max(r["score"] for r in found) >= AUTO:
            break
    if not found and err:
        raise err
    return _best(found)


def _best(found):
    out, seen = [], set()
    for r in sorted(found, key=lambda r: -(r["score"] + (.03 if r["how"] == "text" else 0))):
        k = (fold(r["title"]), fold(r["artist"]))
        if k not in seen and len(out) < 6:
            seen.add(k)
            out.append(r)
    return out


def cleaned(have, q):
    """Bez databáze: spravená čeština, vyhozené smetí a údaje z názvu souboru."""
    r = {k: q.get(k) or "" for k in ("title", "artist", "album", "albumartist", "genre", "trackno")}
    r.update(year=str(have.get("year") or "")[:4], rg="", cover_url="", score=0.0, how="clean")
    same = all(str(have.get(k) or "") == str(r[k] or "") for k in ("title", "artist", "album", "genre", "albumartist"))
    return None if same or not (r["title"] or r["artist"]) else r


def settle(r, q):
    """Vlastní album v souboru má přednost, pokud ho databáze jen nezná; opravuje se jen překlep v něm."""
    if r["how"] != "clean" and q["album"] and q["tagged"] and "note" not in r and alike(q["album"], r["album"]) < .78:
        r.update(album=q["album"], albumartist=q["albumartist"], year="", trackno=0, rg="", cover_url="")
    return r


def identify(path, step=lambda s: None, deep=False):
    """(co je v souboru, [návrhy od nejlepšího], poznámka o chybě). deep = po vyčištění znovu a volněji, jen podle textu."""
    have, q = current(path)
    found, err = [], ""
    if not sound_off and not deep:
        try:
            found = by_sound(path, q, step)
        except IdentifyError as e:
            err = "" if str(e) in ("user", "key") else str(e)
        except (subprocess.TimeoutExpired, OSError) as e:
            err = f"Otisk zvuku: {e}"
    if not found or found[0]["score"] < SURE and "note" not in found[0]:
        try:
            text = (by_text_deep if deep else by_text)(q, step)
            if found and text:      # zvuk a text se shodnou: jistota
                a, b = found[0], text[0]
                if alike(a["title"], b["title"]) > .85 and _artist_alike(a["artist"], b["artist"]) > .85:
                    a["score"] = max(a["score"], min(.97, b["score"] + .05))
            found = sorted(found + text, key=lambda r: -r["score"])[:6]
        except IdentifyError as e:
            err = err or str(e)
    found = [settle(r, q) for r in found]
    c = cleaned(have, q)
    if c:
        found.append(c)
    return have, found, err


# --- zápis ---

def cover(r):
    """Obal alba z Cover Art Archive nebo Deezeru."""
    b = None
    try:
        if re.fullmatch(r"[0-9a-f-]{36}", r.get("rg") or ""):
            b = _fetch(urllib.request.Request(COVERS + r["rg"] + "/front-500", headers={"User-Agent": config.UA}), _ca, "Cover Art Archive", 2)
        u = urllib.parse.urlsplit(r.get("cover_url") or "")
        if not b and u.scheme == "https" and (u.hostname or "").endswith(".dzcdn.net"):
            b = _fetch(urllib.request.Request(r["cover_url"], headers={"User-Agent": config.UA}), _ca, "Deezer", 1)
    except IdentifyError:
        return None
    return b if b and (b[:2] == b"\xff\xd8" or b[:4] == b"\x89PNG") else None


def changes(have, r, keep=False):
    """Co se v souboru změní. keep = přepsat jen prázdná a zástupná pole."""
    out = {}
    keep = keep and r.get("how") != "clean"         # vyčištění mění právě to, co je vyplněné špatně
    for k in FIELDS:
        new, old = str(r.get(k) or "").strip(), str(have.get(k) or "")
        if k == "trackno" and new == "0":
            new = ""
        blank = not clean(old) if k != "trackno" else old in ("", "0")
        if k == "year":
            old, blank = old[:4], not old
        if not new or new == old or keep and not blank and k not in r.get("mine", ()):
            continue
        if k == "genre" and not blank and r.get("how") != "clean" and "genre" not in r.get("mine", ()):
            continue                # vlastní žánr v souboru se nepřepisuje
        out[k] = new
    return out


def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', lambda m: {"/": "-", "\\": "-", ":": " -", '"': "'"}.get(m.group(), ""), s)
    return re.sub(r"\s+", " ", s).strip(" .")


def new_path(path, artist, title):
    """Interpret - Název.mp3; existující soubor se nikdy nepřepíše."""
    a, t = safe_name(artist), safe_name(title)
    if not a or not t:
        return path
    d, ext = os.path.dirname(path), os.path.splitext(path)[1]
    stem = f"{a} - {t}"
    while len(stem.encode()) > 200:
        stem = stem[:-1].rstrip()
    for i in range(1, 100):
        p = os.path.join(d, stem + (f" ({i})" if i > 1 else "") + ext)
        if p == path:
            return path
        if not os.path.exists(p) or os.path.normcase(p) == os.path.normcase(path):
            return p
    return path


def apply(path, have, r, keep=False, with_cover=True, rename=False):
    """Zapíše návrh a ověří ho. Vrací záznam pro vrácení změn, nebo None, když není co měnit."""
    vals = changes(have, r, keep)
    cov = cover(r) if with_cover and not tags.embedded_cover(path) else None
    log = {"path": path, "old": {k: str(have.get(k) or "") for k in vals}, "cover": bool(cov), "from": path}
    if vals or cov:
        now = tags.raw(path)
        if any(str(now.get(k) or "") != str(have.get(k) or "") for k in FIELDS):
            raise IdentifyError("soubor se mezitím změnil, načtěte ho znovu")
        tags.write(path, vals, cov)
        now = tags.raw(path)
        for k in ("title", "artist", "album"):
            if k in vals and now.get(k) != vals[k]:
                raise IdentifyError("tag se nezapsal, soubor je možná jen pro čtení")
    if rename:
        f = {**{k: str(have.get(k) or "") for k in FIELDS}, **vals}
        p = new_path(path, clean(f["artist"]), clean(f["title"]))
        if p != path:
            os.rename(path, p)
            log["path"] = p
    return log if vals or cov or log["path"] != path else None


def revert(log):
    """Vrátí původní tagy i název souboru. Vrací cestu."""
    p = log["path"]
    if log["old"] or log["cover"]:
        tags.write(p, log["old"], b"" if log["cover"] else None)
    if log["from"] != p and not (os.path.exists(log["from"]) and os.path.normcase(log["from"]) != os.path.normcase(p)):
        os.rename(p, log["from"])
        p = log["from"]
    return p
