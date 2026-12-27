"""Testy bez internetu: čištění textu, hledání s napodobenými odpověďmi databází, zápis a vrácení změn."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
TMP = tempfile.mkdtemp()
os.environ.update(XDG_CONFIG_HOME=TMP + "/c", XDG_DATA_HOME=TMP + "/d", APPDATA=TMP + "/c", LOCALAPPDATA=TMP + "/d")
from tagforge_app import identify as I, store, tags  # noqa: E402

n = 0


def eq(a, b):
    global n
    n += 1
    assert a == b, f"{a!r} != {b!r}"


# rozbitá čeština
for good in ("Příběh", "Žluťoučký kůň", "Čechomor – Mezi horami", "Děti ráje", "Řeka"):
    eq(I.fix_text(good), good)
    eq(I.fix_text(good.encode("utf-8").decode("latin-1")), good)
eq(I.fix_text("Pøíbìh"), "Příběh")
eq(I.fix_text("Žluťoučký kůň".encode("cp1250").decode("latin-1")), "Žluťoučký kůň")
for keep in ("Céline Dion", "Mø", "Così fan tutte", "Beyoncé", "Björk", "La vie en rose", "Voilà", "Vašo Patejdl", "Motörhead", "Très bien", "Cos'è", "Señorita"):
    eq(I.fix_text(keep), keep)
# zástupné texty
for x in ("No Title", "no artist", "Unknown Artist", "<unknown>", "Track 01", "track01", "Neznámý interpret", "Bez názvu", "AudioTrack 05",
          "Untitled", "Unknown", "Stopa 3", "Various Artists", "www.mp3site.com", "???", "N/A", "Title", "01"):
    if x != "01":
        eq(I.clean(x), "")
for x in ("No Name", "Track Suit", "1979", "Unknown Pleasures", "No Scrubs", "Title and Registration", "Queen", "V.I.P.", "Nobody", "Vypsaná fiXa", "New Order", "Album písní"):
    eq(I.clean(x), x)
eq(I.clean("Holky z naší školky (Official Video) [HD]"), "Holky z naší školky")
eq(I.clean("Jožin z bažin - www.neco.cz"), "Jožin z bažin")
eq(I.clean("Skladba (Live)"), "Skladba (Live)")
# názvy souborů
for f, w in (("01 - Karel Gott - Lady Carneval.mp3", ("Karel Gott", "Lady Carneval", 1)), ("Olympic_-_Dej_mi_vic_sve_lasky.mp3", ("Olympic", "Dej mi vic sve lasky", 0)),
             ("50 Cent - In Da Club.mp3", ("50 Cent", "In Da Club", 0)), ("03. Queen - Innuendo.mp3", ("Queen", "Innuendo", 3)), ("track 04.mp3", ("", "", 0)),
             ("99 Luftballons.mp3", ("", "99 Luftballons", 0)), ("07 Slavíci z Madridu.mp3", ("", "Slavíci z Madridu", 7)), ("AUD-20240101.mp3", ("", "AUD-20240101", 0)),
             ("Queen - Innuendo - 05 - Delilah (1).mp3", ("Queen", "Delilah", 5)), ("Kabát - Pohoda (Oficiální video) [dQw4w9WgXcQ].mp3", ("Kabát", "Pohoda", 0)),
             ("a1b2c3d4e5f6.mp3", ("", "", 0)), ("1.mp3", ("", "", 0))):
    eq(I.from_name("/x/" + f), w)

# --- hledání ---
MP3 = os.path.join(TMP, "t.mp3")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "aevalsrc=sin(400*t*(1+t/9)):d=12", "-b:a", "64k", MP3], check=True)


def make(name, **t):
    p = os.path.join(TMP, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    shutil.copy(MP3, p)
    if t:
        tags.write(p, t)
    return p


def mbrec(title, artist, album, year="1975", ms=12000, rid="r1", typ="Album", sec=()):
    return {"id": rid, "title": title, "length": ms, "artist-credit": [{"name": artist, "artist": {"name": artist}}],
            "releases": [{"title": album, "status": "Official", "date": year + "-11-21",
                          "release-group": {"id": "12345678-1234-1234-1234-123456789012", "primary-type": typ, "secondary-types": list(sec)},
                          "media": [{"position": 1, "track": [{"number": "11", "title": title}]}]}]}


acoust, mb, mbfull, dz, asked = [], [], {}, [], []
JPG = b"\xff\xd8\xff\xe0" + b"x" * 500


def fake(req, limit):
    u = req.full_url
    asked.append(u)
    if "acoustid.org" in u:
        if acoust == "user":
            return b'{"status":"error","error":{"code":21,"message":"user key required"}}'
        return json.dumps({"status": "ok", "results": acoust}).encode()
    if "coverartarchive" in u:
        return JPG
    if "/recording/" in u:
        return json.dumps(mbfull).encode()
    if "musicbrainz" in u:
        return json.dumps({"recordings": mb}).encode()
    if "deezer.com/search" in u:
        return json.dumps({"data": dz}).encode()
    if "deezer.com/track" in u:
        return b'{"release_date":"1999-05-01","track_position":4,"album":{"artist":{"name":"X"}}}'
    raise AssertionError(u)


I._open = fake
for x in (I._mb, I._ac, I._dz, I._ca):
    x.gap = 0
hit = [{"id": "f", "score": .98, "recordings": [{"id": "r1", "title": "Bohemian Rhapsody", "duration": 12, "sources": 90, "artists": [{"name": "Queen"}],
        "releasegroups": [{"id": "12345678-1234-1234-1234-123456789012", "type": "Album", "title": "A Night at the Opera",
                           "releases": [{"date": {"year": 1975}, "mediums": [{"tracks": [{"position": 11}]}]}]}]}]}]

# podle zvuku: No Title / No Artist
acoust = hit
p = make("a/track 04.mp3", title="No Title", artist="No Artist")
have, c, err = I.identify(p)
eq((c[0]["artist"], c[0]["title"], c[0]["album"], c[0]["year"], c[0]["trackno"], c[0]["how"], c[0]["score"]),
   ("Queen", "Bohemian Rhapsody", "A Night at the Opera", "1975", 11, "sound", .98))
log = I.apply(p, have, c[0], rename=True)
eq(os.path.basename(log["path"]), "Queen - Bohemian Rhapsody.mp3")
x = tags.raw(log["path"])
eq((x["artist"], x["title"], x["year"], x["trackno"], tags.embedded_cover(log["path"])), ("Queen", "Bohemian Rhapsody", "1975", "11", JPG)
   if isinstance(x["trackno"], str) else ("Queen", "Bohemian Rhapsody", "1975", 11, JPG))
raw = open(log["path"], "rb").read(4000)
eq((raw[:4], b"TYER" in raw), (b"ID3\x03", True))          # rok musí vidět i Windows
eq(I.revert(log), p)
x = tags.raw(p)
eq((x["artist"], x["title"], x["album"], x["year"], tags.embedded_cover(p)), ("No Artist", "No Title", "", "", None))

# hraje něco jiného, než co je napsané: neopravovat samo
p = make("a/x.mp3", title="Lady Carneval", artist="Karel Gott")
_h, c, _e = I.identify(p)
s = next(r for r in c if r["how"] == "sound")
eq((s["score"] < I.AUTO, "note" in s), (True, True))
# překlep v tagu opraví zvuk; vlastní album zůstane, překlep v albu se opraví
p = make("a/y.mp3", title="Bohemain Rapsody", artist="Quen", album="Můj výběr", genre="Rock")
h, c, _e = I.identify(p)
eq((c[0]["title"], c[0]["artist"], c[0]["album"], c[0]["score"]), ("Bohemian Rhapsody", "Queen", "Můj výběr", .98))
eq(I.changes(h, c[0]), {"artist": "Queen", "title": "Bohemian Rhapsody"})
eq(I.changes(h, c[0], keep=True), {})
p = make("a/z.mp3", title="Bohemain Rapsody", artist="Quen", album="A Nigt at the Opera")
_h, c, _e = I.identify(p)
eq(c[0]["album"], "A Night at the Opera")

# bez klíče: text s překlepy
acoust = "user"
mb = [mbrec("Bohemian Rhapsody", "Queen", "Greatest Hits", "1981", rid="g", sec=("Compilation",)), mbrec("Bohemian Rhapsody", "Queen", "A Night at the Opera"),
      mbrec("Bohemian Rhapsody", "Pentatonix", "PTX", rid="p", ms=250000)]
p = make("b/y.mp3", title="Bohemain Rapsody", artist="Quen")
_h, c, err = I.identify(p)
eq((I.sound_off, err, c[0]["artist"], c[0]["title"], c[0]["album"], c[0]["trackno"], c[0]["how"]), ("user", "", "Queen", "Bohemian Rhapsody", "A Night at the Opera", 11, "text"))
assert c[0]["score"] >= I.AUTO, c[0]["score"]
q = urllib.parse.unquote_plus(next(u for u in reversed(asked) if "query=" in u))
assert "bohemain~2" in q and "quen~1" in q, q
# prohozený název a interpret v názvu souboru
_h, c, _e = I.identify(make("b/Bohemian Rhapsody - Queen.mp3"))
eq((c[0]["artist"], c[0]["title"]), ("Queen", "Bohemian Rhapsody"))
assert c[0]["score"] >= I.AUTO
# jiná skladba stejného názvu nesmí být jistá
mb = [mbrec("Pohoda", "Někdo Jiný", "X", ms=200000)]
_h, c, _e = I.identify(make("b/Kabát - Pohoda.mp3"))
assert c[0]["score"] < I.AUTO, c[0]
# Deezer, když MusicBrainz nic nemá
mb = []
dz = [{"id": 5, "title": "Pohoda (Remastered)", "title_short": "Pohoda", "title_version": "(Remastered)", "duration": 12, "artist": {"name": "Kabát"},
       "album": {"title": "Dole v dole", "cover_xl": "https://cdn-images.dzcdn.net/a.jpg"}}]
_h, c, _e = I.identify(make("b/Kabat - Pohooda.mp3"))
eq((c[0]["artist"], c[0]["title"], c[0]["album"], c[0]["year"], c[0]["trackno"], c[0]["how"]), ("Kabát", "Pohoda", "Dole v dole", "1999", 4, "deezer"))
assert c[0]["score"] >= I.AUTO
# nic v databázích: aspoň spravit češtinu a doplnit z názvu souboru
dz = []
h, c, _e = I.identify(make("b/q.mp3", title="Pøíbìh", artist="Dìti ráje"))
eq((c[0]["title"], c[0]["artist"], c[0]["how"]), ("Příběh", "Děti ráje", "clean"))
h, c, _e = I.identify(make("b/zzz.mp3", title="Cosi", artist="Kdosi"))
eq(c, [])
h, c, _e = I.identify(make("b/q2.mp3", title="Pøíbìh", artist="Vìra"))
eq((c[0]["title"], c[0]["artist"]), ("Příběh", "Věra"))
# od 80 % mezi rozpoznané, ale jiná skladba stejného interpreta ne
eq(I.AUTO, .8)
Q = {"artist": "Olympic", "title": "Jasná zpráva", "dirs": [], "duration": 200}
assert I._score(Q, "Olympic", "Jasná zpráva", 215) >= .8 and I._score(Q, "Olympik", "Jasna zprava", 201) >= .8
for t in ("Jasná páka", "Krásná neznámá", "Slzy tvý mámy", "Dej mi víc své lásky"):
    assert I._score(Q, "Olympic", t, 200) < .8, t
assert I._score(Q, "Arakain", "Jasná zpráva", 200) < .8
# důkladnější hledání po vyčištění
eq([(x["artist"], x["title"]) for x in I.looser({"artist": "Kabát feat. Někdo", "title": "Pohoda (z alba Dole v dole)"})], [("Kabát", "Pohoda"), ("", "Pohoda"), ("", "Kabát Pohoda")])
eq(I.looser({"artist": "Kabát", "title": "Pohoda (Live 2003)"})[0]["title"], "Pohoda (Live 2003)")
p = make("b/deep.mp3", title="Pohoda (z alba Dole v dole)", artist="Kabát feat. Dalibor Neznámý Dlouhý")
real = I._musicbrainz
I._musicbrainz = lambda q: [I._result(r, I._score(q, "Kabát", "Pohoda", 12), "text") for r in [mbrec("Pohoda", "Kabát", "Dole v dole")] if "(" not in q["title"]]
_h, c, _e = I.identify(p)
eq(c, [])
_h, c, _e = I.identify(p, deep=True)
eq((c[0]["artist"], c[0]["title"], c[0]["score"] >= .8), ("Kabát", "Pohoda", True))
I._musicbrainz = real
# plné datum v souboru se po vrácení nezkrátí
p = make("b/d.mp3", title="A", artist="B", year="1999-05-01")
h = tags.raw(p)
eq(I.changes(h, {"year": "1999"}), {})
log = I.apply(p, h, {"year": "2001", "title": "A"}, with_cover=False)
I.revert(log)
eq(tags.raw(p)["year"], h["year"])
# existující soubor se nepřepíše
make("c/A - B.mp3")
eq(os.path.basename(I.new_path(make("c/k.mp3"), "A", "B")), "A - B (2).mp3")
eq(I.safe_name('AC/DC: "x"?'), "AC-DC - 'x'")
# poškozený soubor
bad = os.path.join(TMP, "bad.mp3")
open(bad, "wb").write(b"nic")
try:
    I.identify(bad)
    raise AssertionError("poškozený soubor")
except Exception as e:
    assert not isinstance(e, AssertionError), e
shutil.rmtree(TMP)
print("OK", n)
