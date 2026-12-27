"""Hlavní okno TagForge."""
import json
import math
import os
import platform
import struct
import sys
import tempfile
import time
import wave
import webbrowser
from collections import deque

from PyQt6.QtCore import QLibraryInfo, Qt, QTimer, QTranslator, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QKeySequence, QPalette, QShortcut
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                             QHeaderView, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QStackedWidget,
                             QStyledItemDelegate, QStyleFactory, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import identify, store, tags, theme, workers
from .config import APP_ID, APP_NAME, REPO, VERSION
from .theme import T
from .widgets import Cover, Flow, Toast, button, card, label, tool

NAMES = {"artist": "Interpret", "title": "Název", "album": "Album", "year": "Rok", "trackno": "Číslo", "genre": "Žánr"}
COLS = ("", "Soubor", "Interpret", "Název", "Album", "Rok", "Stav")
CELLS = {2: "artist", 3: "title", 4: "album", 5: "year"}
HOW = {"sound": "podle zvuku", "text": "podle textu, MusicBrainz", "deezer": "podle textu, Deezer", "clean": "jen vyčištěný text"}
FILTERS = (("all", "Vše"), ("ok", "Rozpoznané"), ("check", "Ke kontrole"), ("clean", "K vyčištění"), ("bad", "Nenalezené"), ("done", "Hotové"))
GROUP = {"ok": "ok", "check": "check", "none": "bad", "error": "bad", "done": "done", "same": "done"}
PARALLEL = 3


class Row:
    def __init__(self, path):
        self.path, self.state, self.note = path, "wait", ""
        self.have, self.cands, self.r = {}, [], None
        self.first = (None, [])     # návrh před vyčištěním, kvůli vrácení
        self.log = ""           # vyčištěno a znovu se hledá: záloha, do které patří i následná oprava

    def dirty(self):
        """Databáze nic nenašly, jde jen vyčistit text."""
        return self.state == "check" and bool(self.r) and self.r["how"] == "clean" and not self.r.get("mine")

    def group(self):
        return "clean" if self.dirty() else GROUP.get(self.state)


class Tint(QStyledItemDelegate):
    """Barva změněného textu zůstane i na označeném řádku."""
    def initStyleOption(self, o, i):
        super().initStyleOption(o, i)
        c = i.data(Qt.ItemDataRole.ForegroundRole)
        if c is not None:
            o.palette.setBrush(QPalette.ColorRole.HighlightedText, c)


class KeyDialog(QDialog):
    """Propojení s AcoustID: potvrzením na webu, nebo vložením osobního klíče."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("AcoustID")
        self.setMinimumWidth(560)
        self.key, self.until, self.busy = "", 0, False
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(11)
        v.addWidget(label("AcoustID – rozpoznávání podle zvuku", "H2"))
        v.addWidget(label("AcoustID je otevřená databáze otisků hudby, zdarma pro nekomerční použití. Posílá se jen otisk skladby a její "
                          "délka, ne samotná hudba. Od 1. ledna 2027 chce od každého uživatele osobní klíč.", "Muted", True))
        self.state = label("", "H3", True)
        v.addWidget(self.state)
        self.go = button("Propojit účet AcoustID", "link", self.link, "Primary")
        v.addLayout(Flow(self.go))
        v.addWidget(label("Nebo vložte osobní klíč ručně:", "Muted"))
        self.ed = QLineEdit(store.get("user_key"))
        self.ed.setPlaceholderText("osobní klíč")
        v.addWidget(self.ed)
        v.addLayout(Flow(button("Kde klíč najdu", "external", lambda: webbrowser.open("https://acoustid.org/api-key")), None,
                         button("Zavřít", None, self.reject), button("Uložit", "save", self.save), stretch=False))
        self.timer = QTimer(self)
        self.timer.setInterval(4000)
        self.timer.timeout.connect(self.poll)
        self.show_state()

    def show_state(self):
        if store.get("user_key"):
            s = "✔ Klíč je nastavený."
        elif store.user_key():
            s = "✔ Používá se klíč nastavený v AudioForge."
        else:
            s = "Klíč zatím není nastavený."
        if identify.sound_off == "user" and store.user_key():
            s = "AcoustID klíč odmítl. Propojte účet znovu, nebo vložte jiný klíč."
        self.state.setText(s)

    def link(self):
        self.go.setEnabled(False)
        self.state.setText("Připravuji propojení…")

        def ok(x):
            self.key, code, url = x
            self.until = time.monotonic() + 900
            self.state.setText(f"V prohlížeči se přihlaste a potvrďte kód {code}. Okno nechte otevřené.")
            webbrowser.open(url)
            self.timer.start()
        workers.run(lambda: identify.link_request(f"TagForge – {platform.node()}"), ok, self.fail, "link")

    def fail(self, e):
        self.timer.stop()
        self.go.setEnabled(True)
        self.busy = False
        self.state.setText(f"Propojení se nepovedlo: {e}")

    def poll(self):
        if self.busy:
            return
        if time.monotonic() > self.until:
            return self.fail("vypršel čas, zkuste to znovu")
        self.busy = True

        def ok(s):
            self.busy = False
            if s == "approved":
                self.timer.stop()
                self.accept_key(self.key)
            elif s != "pending":
                self.fail("žádost byla zamítnuta" if s == "declined" else "platnost kódu skončila")
        workers.run(lambda: identify.link_state(self.key), ok, self.fail, "link")

    def save(self):
        self.accept_key(self.ed.text().strip())

    def accept_key(self, k):
        store.put("user_key", k)
        identify.sound_off = ""
        self.accept()

    def done(self, r):
        self.timer.stop()
        super().done(r)


class Window(QMainWindow):
    stage = pyqtSignal(object, str)
    wrote = pyqtSignal(object, object, str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.setMinimumSize(1040, 620)
        self.resize(*(store.get("size") if len(store.get("size")) == 2 else store.DEFAULTS["size"]))
        self.rows, self.paths, self.queue = [], set(), deque()
        self.running, self.total, self.finished, self.writing, self.closing = 0, 0, 0, 0, False
        self.cur, self.flt, self.filling, self.covers = None, "all", False, {}
        self.build()
        self.stage.connect(self.on_stage)
        self.wrote.connect(self.on_wrote)
        self.cov_timer = QTimer(self)
        self.cov_timer.setSingleShot(True)
        self.cov_timer.setInterval(350)
        self.cov_timer.timeout.connect(self.load_cover)
        self.ref_timer = QTimer(self)
        self.ref_timer.setSingleShot(True)
        self.ref_timer.setInterval(60)
        self.ref_timer.timeout.connect(self.refresh)
        self.toast = Toast(self)
        self.refresh()

    # --- stavba okna ---

    def build(self):
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(12)
        h = QHBoxLayout()
        h.setSpacing(12)
        ic = label("")
        ic.setPixmap(theme.app_pixmap(40))
        h.addWidget(ic)
        b = QVBoxLayout()
        b.setSpacing(0)
        b.addWidget(label(APP_NAME, "Brand"))
        b.addWidget(label("Opraví a doplní ID3 tagy", "BrandSub"))
        h.addLayout(b)
        h.addSpacing(14)
        self.b_dir = button("Přidat složku", "folder", self.add_dir, tip="Přidá všechny skladby včetně podsložek (Ctrl+O)")
        self.b_files = button("Přidat soubory", "plus", self.add_files, tip="Vybrat jednotlivé soubory (Ctrl+Shift+O)")
        self.b_clear = button("Vyčistit seznam", "trash", self.clear, tip="Odebere skladby jen ze seznamu, soubory zůstanou")
        for x in (self.b_dir, self.b_files, self.b_clear):
            h.addWidget(x)
        h.addStretch()
        self.b_key = button("", "waves", self.keys)
        h.addWidget(self.b_key)
        h.addWidget(tool("palette", "Vzhled", self.theme_menu, 21))
        h.addWidget(tool("info", "O aplikaci", self.about, 21))
        v.addLayout(h)

        f = QHBoxLayout()
        f.setSpacing(8)
        self.chips = {}
        for k, n in FILTERS:
            c = QPushButton(n)
            c.setObjectName("Chip")
            c.setCheckable(True)
            c.setChecked(k == "all")
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.clicked.connect(lambda _c=False, k=k: self.set_filter(k))
            self.chips[k] = c
            f.addWidget(c)
        f.addSpacing(10)
        self.info = label("", "Muted")
        f.addWidget(self.info, 1)
        self.b_again = button("Zkusit znovu", "update", self.again, tip="Znovu vyhledá nenalezené skladby a chyby")
        self.b_stop = button("Zastavit", "stop", self.stop)
        f.addWidget(self.b_again)
        f.addWidget(self.b_stop)
        v.addLayout(f)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        v.addWidget(self.bar)

        self.stack = QStackedWidget()
        e = QVBoxLayout()
        e.setSpacing(10)
        e.addStretch()
        pic = label("")
        pic.setPixmap(theme.app_pixmap(96))
        for w in (pic, label("Přetáhněte sem složku nebo MP3 soubory", "H2"),
                  label("Skladby se poznají podle zvuku i podle textu s překlepy. Do souborů se zapíše až po kliknutí na Opravit.", "Muted")):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            e.addWidget(w)
        self.b_big = button("Přidat složku", "folder", self.add_dir, "Primary")
        self.b_big2 = button("Přidat soubory", "plus", self.add_files)
        e.addLayout(Flow(None, self.b_big, self.b_big2, None, stretch=False))
        e.addStretch()
        self.stack.addWidget(card(e))
        self.stack.addWidget(self.build_table())
        v.addWidget(self.stack, 1)
        self.panel = self.build_panel()
        v.addWidget(self.panel)

        o = QHBoxLayout()
        o.setSpacing(16)
        self.opts = {}
        for k, n, tip in (("cover", "Doplnit obal", "Stáhne obal alba, když v souboru žádný není"),
                          ("rename", "Přejmenovat soubory", "Interpret - Název.mp3"),
                          ("keep", "Jen doplnit chybějící", "Vyplněné údaje nechá být, přepíše jen prázdné a „No Title“"),
                          ("auto", "Rozpoznané zapisovat rovnou", "Shody od 80 % se uloží hned po rozpoznání")):
            c = QCheckBox(n)
            c.setToolTip(tip)
            c.setChecked(store.get(k))
            c.toggled.connect(lambda x, k=k: self.set_opt(k, x))
            self.opts[k] = c
            o.addWidget(c)
        o.addStretch()
        v.addLayout(o)
        self.b_undo = button("Vrátit poslední opravu", "restore", self.undo, tip="Vrátí původní tagy i názvy souborů")
        self.b_all = button("Opravit vše", "check", lambda: self.fix("all"), tip="Všechny návrhy včetně nejistých")
        self.b_sel = button("Opravit vybrané", "check", lambda: self.fix("sel"), tip="Zaškrtnuté, nebo označené řádky")
        self.b_clean = button("Vyčistit a opravit", "edit", lambda: self.fix("clean"),
                              tip="Spraví rozbitý text, pak skladbu znovu a důkladněji vyhledá. Shodu od 80 % rovnou zapíše.")
        self.b_ok = button("Opravit rozpoznané", "magic", lambda: self.fix("ok"), "Primary", tip="Shody od 80 %")
        v.addLayout(Flow(self.b_undo, None, self.b_clean, self.b_all, self.b_sel, self.b_ok, stretch=False))
        for k, fn in (("Ctrl+O", self.add_dir), ("Ctrl+Shift+O", self.add_files), ("Ctrl+Z", self.undo)):
            QShortcut(QKeySequence(k), self, fn)

    def build_table(self):
        t = self.t = QTableWidget(0, len(COLS))
        t.setHorizontalHeaderLabels(COLS)
        t.setItemDelegate(Tint(t))
        t.setStyleSheet("QTableView { selection-color: none; }")
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(32)
        t.setShowGrid(False)
        t.setWordWrap(False)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        t.customContextMenuRequested.connect(self.menu)
        hh = t.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setMinimumSectionSize(34)
        for i in (1, 2, 3, 4):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
        for i, w in ((0, 36), (5, 58), (6, 170)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
            t.setColumnWidth(i, w)
        hh.sectionClicked.connect(self.check_all)
        t.horizontalHeaderItem(0).setText("✓")
        t.horizontalHeaderItem(0).setToolTip("Zaškrtnout / odškrtnout všechny zobrazené")
        t.currentCellChanged.connect(lambda r, _c, _pr, _pc: self.show_row(r))
        t.itemChanged.connect(lambda it: it.column() == 0 and not self.filling and self.later())
        t.itemSelectionChanged.connect(self.later)
        return t

    def build_panel(self):
        h = QHBoxLayout()
        h.setContentsMargins(14, 12, 14, 12)
        h.setSpacing(16)
        self.cov = Cover(116)
        h.addWidget(self.cov, 0, Qt.AlignmentFlag.AlignTop)
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(3)
        self.ed, self.was = {}, {}
        for k, r, c, span in (("artist", 0, 0, 1), ("title", 0, 1, 1), ("album", 3, 0, 1), ("year", 3, 1, 1)):
            g.addWidget(label(NAMES[k], "Caption"), r, c, 1, span)
            self.ed[k], self.was[k] = QLineEdit(), label("", "Version")
            if k != "year":
                g.addWidget(self.ed[k], r + 1, c, 1, span)
                g.addWidget(self.was[k], r + 2, c, 1, span)
        sub = QGridLayout()
        sub.setHorizontalSpacing(10)
        sub.setVerticalSpacing(3)
        for i, k in enumerate(("year", "trackno", "genre")):
            if k != "year":
                self.ed[k], self.was[k] = QLineEdit(), label("", "Version")
            sub.addWidget(label(NAMES[k], "Caption"), 0, i)
            sub.addWidget(self.ed[k], 1, i)
            sub.addWidget(self.was[k], 2, i)
            sub.setColumnStretch(i, 3 if k == "genre" else 1)
        g.itemAtPosition(3, 1).widget().deleteLater()
        g.addLayout(sub, 3, 1, 3, 1)
        for k, x in self.ed.items():
            self.was[k].setMinimumWidth(10)
            x.textEdited.connect(lambda s, k=k: self.edit(k, s))
            x.returnPressed.connect(self.fix_next)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        h.addLayout(g, 1)
        s = QVBoxLayout()
        s.setSpacing(7)
        self.combo = QComboBox()
        self.combo.setFixedWidth(268)
        self.combo.setToolTip("Jiné možnosti")
        self.combo.activated.connect(self.choose)
        s.addWidget(self.combo)
        self.hint = label("", "Muted", True)
        self.hint.setFixedWidth(268)
        self.hint.setMinimumHeight(34)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignTop)
        s.addWidget(self.hint, 1)
        self.b_play = button("Poslech", "play", self.play, tip="Otevře skladbu ve vašem přehrávači")
        self.b_next = button("Opravit a další", "next", self.fix_next, tip="Zapíše tuhle skladbu a přejde na další (Enter)")
        s.addLayout(Flow(self.b_play, self.b_next, stretch=False))
        h.addLayout(s)
        return card(h, "Deck")

    # --- přidávání ---

    def add_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Přidat složku", store.get("dir"))
        if d:
            store.put("dir", d)
            self.add([d])

    def add_files(self):
        rest = " ".join("*" + e for e in sorted(tags.AUDIO_EXT))
        ps, _f = QFileDialog.getOpenFileNames(self, "Přidat soubory", store.get("dir"), f"MP3 (*.mp3 *.MP3);;Všechna hudba ({rest})")
        if ps:
            store.put("dir", os.path.dirname(ps[0]))
            self.add(ps)

    def dragEnterEvent(self, e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def add(self, ps):
        def find():
            out = []
            for p in ps:
                p = os.path.abspath(p)
                if os.path.isdir(p):
                    out += tags.walk(p)
                elif tags.is_audio(p) and os.path.isfile(p):
                    out.append(p)
            return out

        def done(found):
            new = [p for p in dict.fromkeys(found) if os.path.normcase(p) not in self.paths]
            if not new:
                return self.toast.show_text("Nenašel jsem tu žádnou novou skladbu.")
            self.t.setUpdatesEnabled(False)
            self.filling = True
            for p in new:
                self.paths.add(os.path.normcase(p))
                row = Row(p)
                n = self.t.rowCount()
                self.t.insertRow(n)
                for c in range(len(COLS)):
                    it = QTableWidgetItem(os.path.basename(p) if c == 1 else "")
                    fl = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    it.setFlags(fl | Qt.ItemFlag.ItemIsUserCheckable if c == 0 else fl)
                    if c == 0:
                        it.setCheckState(Qt.CheckState.Unchecked)
                    self.t.setItem(n, c, it)
                self.rows.append(row)
                self.paint(row)
            self.filling = False
            self.t.setUpdatesEnabled(True)
            self.enqueue(self.rows[-len(new):])
            if self.t.currentRow() < 0:
                self.t.selectRow(0)
        workers.run(find, done, lambda e: self.toast.show_text(str(e)), "scan")

    def clear(self):
        if self.writing:
            return
        self.queue.clear()
        self.total = self.finished = 0
        self.rows, self.paths, self.cur = [], set(), None
        self.t.setRowCount(0)
        self.set_filter("all")

    def index(self, row):
        try:
            return self.rows.index(row)
        except ValueError:
            return -1

    # --- rozpoznávání ---

    def enqueue(self, rows):
        if not self.queue and not self.running:
            self.total = self.finished = 0
        for r in rows:
            r.state, r.note = "wait", ""
            self.queue.append(r)
            self.paint(r)
        self.total += len(rows)
        self.pump()

    def pump(self):
        while self.queue and self.running < PARALLEL and not self.closing:
            row = self.queue.popleft()
            self.running += 1
            row.state = "run"

            def job(row=row):
                def step(s):
                    if self.closing:
                        raise identify.IdentifyError("zavřeno")
                    self.stage.emit(row, s)
                return identify.identify(row.path, step, bool(row.log))

            def ok(x, row=row):
                row.have, row.cands, row.note = x
                self.settled(row)

            def bad(e, row=row):
                row.state, row.note, row.cands, row.r = "error", str(e), [], None
                self.settled(row, True)
            workers.run(job, ok, bad, "identify")
        self.later()

    def settled(self, row, failed=False):
        self.running -= 1
        self.finished += 1
        if self.index(row) >= 0:
            if not failed:
                row.r, row.state = dict(row.cands[0]) if row.cands else None, "none"
                self.judge(row)
            log, row.log = row.log, ""
            if log and (row.state in ("none", "same", "error") or row.dirty()):
                row.note = f"Vyčištěno, ale nedohledáno: {row.note}" if row.note else "Vyčištěno, v databázích není."
                row.state = "done"
            elif log and row.state == "ok":
                self.write([row], auto=True, log=log)
            self.paint(row)
            if row is self.cur:
                self.show_row(self.index(row))
            if store.get("auto") and row.state == "ok" and not log:
                self.write([row], auto=True)
        self.pump()

    def judge(self, row):
        """Stav řádku podle toho, jak je návrh jistý a jestli něco mění."""
        if row.state in ("wait", "run", "writing"):
            return
        r = row.r
        if not r:
            row.state = "error" if row.note else "none"
            return
        ch = identify.changes(row.have, r, store.get("keep"))
        sure = r["score"] >= identify.AUTO or r.get("mine")
        rename = store.get("rename") and self.renamed(row, ch)
        row.state = "ok" if sure and (ch or rename) else "same" if sure else "check" if ch or rename else "none"

    def renamed(self, row, ch):
        g = {**{k: str(row.have.get(k) or "") for k in ("artist", "title")}, **ch}
        a, t = identify.safe_name(identify.clean(g["artist"])), identify.safe_name(identify.clean(g["title"]))
        return bool(a and t) and os.path.splitext(os.path.basename(row.path))[0] != f"{a} - {t}"

    def stop(self):
        for r in self.queue:
            r.state, r.note = ("done", "Vyčištěno, dohledávání zastaveno.") if r.log else ("none", "Zastaveno")
            r.log = ""
            self.paint(r)
        self.total -= len(self.queue)
        self.queue.clear()
        self.later()

    def again(self):
        rs = [r for r in self.rows if r.state in ("none", "error")]
        identify._down.clear()
        if rs:
            self.enqueue(rs)

    def on_stage(self, row, s):
        i = self.index(row)
        if i >= 0 and row.state == "run":
            self.cell(i, 6, s, "muted")

    # --- zobrazení ---

    def cell(self, i, c, text, color="text", tip=""):
        it = self.t.item(i, c)
        was, self.filling = self.filling, True
        it.setText(text)
        it.setForeground(QColor(T[color]))
        it.setToolTip(tip or text)
        self.filling = was

    def paint(self, row):
        i = self.index(row)
        if i < 0:
            return
        self.cell(i, 1, os.path.basename(row.path), "muted", row.path)
        ch = identify.changes(row.have, row.r, store.get("keep")) if row.r and row.state != "done" else {}
        for c, k in CELLS.items():
            old = str(row.have.get(k) or "")
            if k == "year":
                old = old[:4]
            self.cell(i, c, ch.get(k, old), "accent" if k in ch else "text", f"V souboru: {old or '–'}" if k in ch else "")
        r = row.r or {}
        pct = f"{r.get('score', 0) * 100:.0f} %"
        how = {"sound": "zvuk", "text": "text", "deezer": "text"}.get(r.get("how"), "")
        s, col = {"wait": ("čeká", "muted"), "run": ("hledám…", "muted"), "writing": ("zapisuji…", "accent"),
                  "ok": (f"✔ {pct} {how}" if not r.get("mine") else "✔ upraveno", "ok"),
                  "same": ("✔ v pořádku", "muted"), "done": ("✔ vyčištěno" if row.note else "✔ opraveno", "ok"),
                  "check": (f"? {pct} {how}" if how else "k vyčištění", "warn"),
                  "none": ("nenalezeno", "muted"), "error": ("chyba", "danger")}[row.state]
        self.cell(i, 6, s, col, " · ".join(x for x in (HOW.get(r.get("how"), ""), r.get("note", ""), row.note) if x) or s)
        self.t.setRowHidden(i, self.flt != "all" and row.group() != self.flt)

    def later(self):
        if not self.ref_timer.isActive():
            self.ref_timer.start()

    def checked(self):
        return [r for i, r in enumerate(self.rows) if self.t.item(i, 0).checkState() == Qt.CheckState.Checked]

    def pickable(self, kind):
        if kind == "sel":
            rs = self.checked() or [self.rows[i.row()] for i in self.t.selectionModel().selectedRows()]
        else:
            rs = self.rows
        if kind == "clean":
            return [r for r in rs if r.dirty()]
        return [r for r in rs if r.r and (r.state == "ok" or kind != "ok" and r.state == "check")]

    def refresh(self):
        n = {k: 0 for k, _n in FILTERS}
        n["all"] = len(self.rows)
        for r in self.rows:
            g = r.group()
            if g:
                n[g] += 1
        for k, name in FILTERS:
            self.chips[k].setText(f"{name}  {n[k]}" if self.rows else name)
        busy = bool(self.running or self.queue)
        self.stack.setCurrentIndex(1 if self.rows else 0)
        self.panel.setVisible(bool(self.rows))
        self.bar.setVisible(busy)
        self.bar.setRange(0, max(1, self.total))
        self.bar.setValue(self.finished)
        self.b_stop.setVisible(bool(self.queue))
        self.b_again.setVisible(not busy and n["bad"] > 0)
        off = identify.sound_off or ("" if identify.fpcalc() else "fpcalc")
        self.info.setText(("Zapisuji…" if self.writing else f"Rozpoznávám {self.finished} z {self.total}" if busy else
                           "Hotovo. Zkontrolujte návrhy a klikněte na Opravit." if n["ok"] or n["check"] or n["clean"] else "")
                          + (" Podle zvuku teď nejde, hledám podle textu." if off and self.rows else ""))
        nokey = not store.user_key()
        self.b_key.setText(" AcoustID: chybí fpcalc" if off == "fpcalc" else " AcoustID: nastavit klíč" if nokey else
                           " AcoustID: klíč odmítnut" if off else " AcoustID: zapnuto")
        self.b_key.setIcon(theme.icon("alert", T["warn"]) if off or nokey else theme.tinted("waves"))
        self.b_key.setToolTip("Chybí program fpcalc: nainstalujte balíček chromaprint-tools (Ubuntu: libchromaprint-tools)" if off == "fpcalc"
                              else "Rozpoznávání podle zvuku. Klikněte pro nastavení osobního klíče AcoustID.")
        for b, kind, name in ((self.b_clean, "clean", "Vyčistit a opravit"), (self.b_ok, "ok", "Opravit rozpoznané"), (self.b_sel, "sel", "Opravit vybrané"), (self.b_all, "all", "Opravit vše")):
            c = len(self.pickable(kind))
            b.setText(f" {name}" + (f" ({c})" if c else ""))
            b.setEnabled(bool(c) and not self.writing)
        self.b_undo.setEnabled(not self.writing and not any(r.log for r in self.rows) and bool(store.undo_list()))
        self.b_clear.setEnabled(bool(self.rows) and not self.writing)
        self.b_next.setEnabled(bool(self.cur and self.cur.r and self.cur.state in ("ok", "check")) and not self.writing)

    def set_filter(self, k):
        self.flt = k
        for x, c in self.chips.items():
            c.setChecked(x == k)
        for i, r in enumerate(self.rows):
            self.t.setRowHidden(i, k != "all" and r.group() != k)
        self.later()

    def check_all(self, col):
        if col:
            return
        vis = [i for i in range(len(self.rows)) if not self.t.isRowHidden(i)]
        on = any(self.t.item(i, 0).checkState() != Qt.CheckState.Checked for i in vis)
        self.filling = True
        for i in vis:
            self.t.item(i, 0).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.filling = False
        self.later()

    def set_opt(self, k, x):
        store.put(k, x)
        if k in ("keep", "rename"):
            for r in self.rows:
                if r.state != "done":
                    self.judge(r)
                    self.paint(r)
            self.show_row(self.t.currentRow())
        if k == "auto" and x:
            rs = self.pickable("ok")
            if rs:
                self.write(rs, auto=True)
        self.later()

    # --- podrobnosti jedné skladby ---

    def show_row(self, i):
        row = self.cur = self.rows[i] if 0 <= i < len(self.rows) else None
        r = (row.r if row else None) or {}
        have = row.have if row else {}
        ch = identify.changes(have, r, store.get("keep")) if r and row.state != "done" else {}
        for k, e in self.ed.items():
            old = str(have.get(k) or "")
            old = old[:4] if k == "year" else "" if old == "0" else old
            e.setText(ch.get(k, old))
            e.setCursorPosition(0)
            e.setEnabled(bool(row and row.have and row.state not in ("writing", "run", "wait")))
            self.mark(k, old, k in ch)
        self.combo.clear()
        for c in (row.cands if row else []):
            self.combo.addItem(f"{c['score'] * 100:.0f} %  {c['artist'] or '–'} – {c['title'] or '–'}" if c["how"] != "clean" else "Jen vyčištěný text z tagů a názvu souboru")
        self.combo.setEnabled(self.combo.count() > 1 and row.state != "done")
        for j, c in enumerate(row.cands if row else []):
            if r and all(c.get(k) == r.get(k) for k in ("artist", "title", "how", "score")):
                self.combo.setCurrentIndex(j)
        s = r.get("note") or (f"Nalezeno {HOW[r['how']]}." if r.get("how") in HOW else "")
        if row and row.state == "done":
            s = "" if row.note else "Opraveno."
        elif row and row.dirty():
            s = "V databázích zatím nenalezeno. Vyčistit a opravit spraví text a zkusí hledat znovu."
        elif row and not r:
            s = {"wait": "Čeká na rozpoznání.", "run": "Rozpoznávám…"}.get(row.state, "V databázích není. Údaje můžete napsat ručně.")
        self.hint.setText(" ".join(x for x in (s, row.note if row else "") if x))
        self.cov.set(None)
        self.cov_timer.start()
        self.later()

    def mark(self, k, old, diff):
        w = self.was[k]
        w.setText(w.fontMetrics().elidedText(("bylo: " if k in ("year", "trackno", "genre") else "v souboru: ") + (old or "–"), Qt.TextElideMode.ElideRight, max(60, self.ed[k].width() - 6)) if diff else "")
        w.setToolTip(old)
        self.ed[k].setStyleSheet(f"color: {T['accent']};" if diff else "")

    def load_cover(self):
        row = self.cur
        if not row or not row.have:
            return
        r = dict(row.r or {})
        key = (row.path, row.state == "done", r.get("rg"), r.get("cover_url"))
        if key in self.covers:
            return self.cov.set(self.covers[key])

        def done(b):
            if len(self.covers) > 60:
                self.covers.clear()
            self.covers[key] = b
            if row is self.cur:
                self.cov.set(b)
        workers.run(lambda: tags.embedded_cover(row.path) or (identify.cover(r) if store.get("cover") else None), done, None, "cover")

    def choose(self, i):
        row = self.cur
        if row and 0 <= i < len(row.cands) and row.state not in ("writing", "done"):
            row.r = {**row.cands[i], "mine": ()}
            if i:                       # člověk si vybral sám, takže to platí
                row.r["mine"] = ("choice",)
            self.judge(row)
            self.paint(row)
            self.show_row(self.index(row))

    def edit(self, k, s):
        row = self.cur
        if not row or not row.have:
            return
        if row.r is None:
            row.r = {**{x: "" for x in identify.FIELDS}, "rg": "", "cover_url": "", "score": 0.0, "how": "clean"}
        row.r = {**row.r, k: s.strip(), "mine": tuple(set(row.r.get("mine", ())) | {k})}
        row.state = "check"
        self.judge(row)
        self.paint(row)
        old = str(row.have.get(k) or "")
        self.mark(k, old[:4] if k == "year" else old, bool(s.strip()) and s.strip() != old)
        self.later()

    def play(self):
        if self.cur:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.cur.path))

    def menu(self, pos):
        i = self.t.rowAt(pos.y())
        if i < 0:
            return
        row = self.rows[i]
        m = QMenu(self)
        m.setWindowFlags(m.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        m.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        a = m.addAction(theme.tinted("check"), "Vyčistit a opravit" if row.dirty() else "Opravit tuto skladbu", lambda: self.write([row]))
        a.setEnabled(bool(row.r) and row.state in ("ok", "check") and not self.writing)
        a = m.addAction(theme.tinted("update"), "Rozpoznat znovu", lambda: self.enqueue([row]))
        a.setEnabled(row.state not in ("wait", "run", "writing"))
        m.addAction(theme.tinted("play"), "Poslech", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(row.path)))
        m.addAction(theme.tinted("folder"), "Otevřít složku", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(row.path))))
        m.exec(self.t.viewport().mapToGlobal(pos))

    # --- zápis ---

    def fix_next(self):
        row = self.cur
        if not row or not row.r or row.state not in ("ok", "check") or self.writing:
            return
        i = self.index(row)
        after = [j for j in (*range(i + 1, len(self.rows)), *range(i)) if self.rows[j].state in ("ok", "check") and not self.t.isRowHidden(j)]
        self.write([row])
        if after:
            self.t.selectRow(after[0])

    def fix(self, kind):
        rs = self.pickable(kind)
        unsure = sum(r.state == "check" for r in rs)
        if kind == "all" and unsure:
            q = QMessageBox(QMessageBox.Icon.Question, APP_NAME, f"Nejisté nebo jen k vyčištění: {unsure} z {len(rs)}. Zapsat i ty?", parent=self)
            q.setInformativeText("Opravu jde pak vrátit tlačítkem Vrátit poslední opravu.")
            yes = q.addButton("Zapsat vše", QMessageBox.ButtonRole.AcceptRole)
            only = q.addButton("Jen rozpoznané", QMessageBox.ButtonRole.ActionRole)
            q.addButton("Zrušit", QMessageBox.ButtonRole.RejectRole)
            q.exec()
            if q.clickedButton() is only:
                rs = [r for r in rs if r.state == "ok"]
            elif q.clickedButton() is not yes:
                return
        self.write(rs)

    def write(self, rows, auto=False, log=""):
        if not rows:
            return
        opt = [store.get(k) for k in ("keep", "cover", "rename")]
        jobs = []
        again = [r for r in rows if r.dirty()]       # po vyčištění se znovu vyhledají
        for r in rows:
            if r in again:
                r.first = (dict(r.r), r.cands)
            r.state = "writing"
            self.paint(r)
            jobs.append((r, r.path, dict(r.have), dict(r.r)))
        self.writing += 1
        if log:
            pass
        elif auto and getattr(self, "auto_log", None) and self.running + len(self.queue) + self.writing > 1:
            log = self.auto_log             # jedno rozpoznávání = jedno vrácení
        else:
            log = store.undo_new()
            if auto:
                self.auto_log = log

        def job():
            ok = 0
            for r, p, have, new in jobs:
                if self.closing:
                    break
                try:
                    x = identify.apply(p, have, new, *opt)
                    if x:
                        store.undo_add(log, x)
                    p = x["path"] if x else p
                    self.wrote.emit(r, (p, tags.raw(p)), "")
                    ok += 1
                except Exception as e:  # noqa: BLE001
                    self.wrote.emit(r, None, str(e))
            return ok

        def done(ok):
            self.writing -= 1
            if not auto:
                bad = len(jobs) - ok
                self.toast.show_text(("Vyčištěno" if again and len(again) == len(jobs) else "Opraveno") + f": {ok}" + (f", chyba: {bad}" if bad else "") + (". Teď znovu hledám." if again else ""))
                redo = [r for r in again if r.state == "done" and self.index(r) >= 0]
                for r in redo:
                    r.log = log
                if redo:
                    self.enqueue(redo)
            self.later()
        workers.run(job, done, lambda e: done(0), "write")
        self.later()

    def on_wrote(self, row, x, err):
        if x:
            self.paths.discard(os.path.normcase(row.path))
            row.path, row.have = x
            self.paths.add(os.path.normcase(row.path))
            row.state, row.note = "done", ""
        else:
            row.state, row.note = "error", err
        i = self.index(row)
        if i >= 0:
            self.filling = True
            self.t.item(i, 0).setCheckState(Qt.CheckState.Unchecked)
            self.filling = False
            self.paint(row)
            if row is self.cur:
                self.show_row(i)
        self.later()

    def undo(self):
        fs = store.undo_list()
        if not fs or self.writing or any(r.log for r in self.rows):
            return
        self.writing += 1
        self.later()

        def job():
            back, left = {}, []
            for x in reversed(store.undo_read(fs[-1])):
                try:
                    back[x["path"]] = identify.revert(x)
                except Exception as e:  # noqa: BLE001 – soubor mezitím smazaný nebo přesunutý
                    left.append(f"{os.path.basename(x.get('path', '?'))}: {e}")
            os.remove(fs[-1])
            for k in back:                  # vyčištění a pak oprava mohly soubor přejmenovat dvakrát
                for _i in range(4):
                    back[k] = back.get(back[k], back[k])
            return {k: (p, tags.raw(p)) for k, p in back.items() if os.path.exists(p)}, left

        def done(x):
            self.writing -= 1
            back, left = x
            for r in self.rows:
                if r.path in back:
                    self.paths.discard(os.path.normcase(r.path))
                    r.path, r.have = back[r.path]
                    self.paths.add(os.path.normcase(r.path))
                    r.state, r.note = "check", ""
                    if not r.r:
                        r.r, r.cands = r.first
                    self.judge(r)
                    self.paint(r)
            self.show_row(self.t.currentRow())
            self.toast.show_text(f"Vráceno: {len(back)}")
            if left:
                QMessageBox.warning(self, APP_NAME, "Některé soubory se nepodařilo vrátit:\n" + "\n".join(left[:10]))

        def fail(e):
            self.writing -= 1
            self.later()
            QMessageBox.warning(self, APP_NAME, str(e))
        if store.get("auto"):       # jinak by se vrácené hned zase opravilo při dalším rozpoznání
            self.opts["auto"].setChecked(False)
        workers.run(job, done, fail, "write")

    # --- ostatní ---

    def keys(self):
        if KeyDialog(self).exec():
            self.toast.show_text("Klíč je uložený." if store.user_key() else "Klíč je smazaný.")
            rs = [r for r in self.rows if r.state in ("none", "error", "check")]
            if rs and store.user_key():
                self.enqueue(rs)
        self.later()

    def theme_menu(self):
        m = QMenu(self)
        for k, n in theme.THEME_NAMES.items():
            a = m.addAction(n, lambda k=k: self.set_theme(k))
            a.setCheckable(True)
            a.setChecked(store.get("theme") == k)
        w = self.sender()
        m.exec(w.mapToGlobal(w.rect().bottomLeft()))

    def set_theme(self, k):
        store.put("theme", k)
        theme.set_colors(theme.THEMES[k])
        theme.tile.cache_clear()
        QApplication.instance().setStyleSheet(theme.stylesheet())
        for b in self.findChildren(QPushButton):
            if getattr(b, "ic", None):
                b.setIcon(theme.icon(b.ic, theme.on_accent()) if b.objectName() == "Primary" else theme.tinted(b.ic))
        for r in self.rows:
            self.paint(r)
        self.show_row(self.t.currentRow())

    def about(self):
        QMessageBox.about(self, APP_NAME, f"<h3>{APP_NAME} {VERSION}</h3><p>Oprava ID3 tagů podle zvuku i textu.</p>"
                          "<p>Data: AcoustID, MusicBrainz, Cover Art Archive, Deezer<br>Otisky zvuku: Chromaprint (fpcalc)</p>"
                          f"<p><a href='https://github.com/{REPO}'>github.com/{REPO}</a><br>Marek Chromý · GPL-3.0-or-later</p>")

    def closeEvent(self, e):
        self.closing = True
        self.queue.clear()
        store.put("size", [self.width(), self.height()])
        self.hide()
        workers.shutdown(20000)
        e.accept()


def selftest():
    """Ověří zabalený program: okno, ikony, fpcalc a zápis tagů."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "01 - Zkouška - Píseň.wav")
        with wave.open(p, "wb") as w:
            w.setparams((1, 2, 11025, 0, "NONE", ""))
            w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i * (.05 + i / 4e6)))) for i in range(11025 * 12)))
        dur, fp = identify.fingerprint(p)
        have, q = identify.current(p)
        log = identify.apply(p, have, {"title": q["title"], "artist": q["artist"], "how": "clean"}, with_cover=False, rename=True)
        x = tags.raw(log["path"])
        ok = dur > 11 and len(fp) > 20 and x["title"] == "Píseň" and x["artist"] == "Zkouška" and not theme.app_pixmap(32).isNull()
        ok = ok and os.path.basename(log["path"]) == "Zkouška - Píseň.wav"
    line = f"TagForge {VERSION} selftest {'OK' if ok else 'CHYBA'} fpcalc={identify.fpcalc()}"
    if os.environ.get("TAGFORGE_SELFTEST_LOG"):
        with open(os.environ["TAGFORGE_SELFTEST_LOG"], "a", encoding="utf-8") as f:
            f.write(line + "\n")
    elif sys.stdout:
        print(line)
    return 0 if ok else 1


def main(paths, test=False):
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setStyle(QStyleFactory.create("Fusion"))
    tr = QTranslator(app)
    if tr.load("qtbase_cs", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(tr)
    name = f"tagforge-{os.getuid() if hasattr(os, 'getuid') else os.environ.get('USERNAME', '')}"
    if not test:
        s = QLocalSocket()              # už běží: soubory se přidají do otevřeného okna
        s.connectToServer(name)
        if s.waitForConnected(300):
            s.write(json.dumps(paths).encode() + b"\n")
            s.waitForBytesWritten(1000)
            s.disconnectFromServer()
            return 0
    theme.set_colors(theme.THEMES.get(store.get("theme"), theme.THEMES["dark"]))
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(theme.app_icon())
    w = Window()
    if test:
        w.show()
        app.processEvents()
        return selftest()
    srv = QLocalServer(app)
    srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def incoming():
        while c := srv.nextPendingConnection():
            def read(c=c):
                if c.canReadLine():
                    try:
                        w.add([str(p) for p in json.loads(bytes(c.readLine()).decode())])
                    except (ValueError, TypeError):
                        pass
                    w.showNormal() if w.isMinimized() else w.show()
                    w.raise_()
                    w.activateWindow()
            c.readyRead.connect(read)
            c.disconnected.connect(c.deleteLater)
            read()
    srv.newConnection.connect(incoming)
    if not srv.listen(name):
        QLocalServer.removeServer(name)
        srv.listen(name)
    w.show()
    if paths:
        w.add(paths)
    return app.exec()
