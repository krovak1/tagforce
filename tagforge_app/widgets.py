"""Ovládací prvky (převzato z AudioForge)."""
from PyQt6.QtCore import QEvent, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from . import theme
from .theme import T, icon, tinted


def label(text, obj=None, wrap=False):
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


def card(layout=None, name="Card"):
    f = QFrame()
    f.setObjectName(name)
    if layout is not None:
        f.setLayout(layout)
    return f


def button(text, ic=None, fn=None, obj=None, tip=None):
    b = QPushButton((" " if ic and text else "") + text)
    if obj:
        b.setObjectName(obj)
    b.ic = ic
    if ic:
        b.setIcon(icon(ic, theme.on_accent()) if obj == "Primary" else icon(ic, "#ffffff") if obj == "Danger" else tinted(ic))
    if fn:
        b.clicked.connect(lambda _c=False: fn())
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def tool(ic, tip, fn=None, size=20, checkable=False, fill=False):
    b = QToolButton()
    b.ic, b.sz, b.fill = ic, size, fill
    b.setIconSize(QSize(size, size))
    b.setIcon(tinted(ic, size, fill=fill))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if fn:
        b.clicked.connect(lambda _c=False: fn())
    return b


class Cover(QWidget):
    """Obal alba, nebo barevná nota, když obal chybí."""
    clicked = pyqtSignal()

    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)
        self.pm = None
        self.kind = "music"

    def set(self, data, kind="music"):
        self.kind, self.pm = kind, None
        if data:
            im = safe_image(data, 1200)
            if im is not None:
                d = self.devicePixelRatioF()
                s = int(self.width() * d)
                im = im.scaled(s, s, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                im = im.copy((im.width() - s) // 2, (im.height() - s) // 2, s, s)
                self.pm = QPixmap.fromImage(im)
                self.pm.setDevicePixelRatio(d)
        self.update()

    def mousePressEvent(self, _e):
        self.clicked.emit()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 13, 13)
        p.setClipPath(path)
        if self.pm:
            p.drawPixmap(0, 0, self.pm)
        else:
            p.fillRect(self.rect(), QColor(T["lcd"]))
            s = int(self.width() * .5)
            p.drawPixmap(QRect((self.width() - s) // 2, (self.width() - s) // 2, s, s), theme.tile(self.kind, s))
        p.end()


def safe_image(data, limit=2000):
    """Dekóduje obrázek s omezením rozměrů (cizí loga a obaly)."""
    from PyQt6.QtCore import QBuffer, QByteArray
    from PyQt6.QtGui import QImageReader
    if data.lstrip()[:5].lower() in (b"<svg ", b"<?xml"):
        return None
    b = QBuffer()
    b.setData(QByteArray(data))
    b.open(QBuffer.OpenModeFlag.ReadOnly)
    r = QImageReader(b)
    r.setAutoTransform(True)
    s = r.size()
    if s.isValid():
        if s.width() * s.height() > 60_000_000:
            return None
        if max(s.width(), s.height()) > limit:
            r.setScaledSize(s.scaled(limit, limit, Qt.AspectRatioMode.KeepAspectRatio))
    im = r.read()
    return None if im.isNull() else im


class Toast(QLabel):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setWordWrap(True)
        self.fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.fx)
        self.t = QTimer(self)
        self.t.setSingleShot(True)
        self.t.timeout.connect(self.hide)
        parent.installEventFilter(self)
        self.hide()

    def show_text(self, s):
        self.setText(s)
        self.setMaximumWidth(min(560, self.parent().width() - 60))
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        self.t.start(2200 + 45 * len(s))

    def place(self):
        w = self.parent()
        self.move((w.width() - self.width()) // 2, w.height() - self.height() - 26)

    def eventFilter(self, _o, e):
        if e.type() == QEvent.Type.Resize and self.isVisible():
            self.place()
        return False


class Flow(QHBoxLayout):
    """Řádek ovladačů s jednotnými mezerami."""
    def __init__(self, *w, stretch=True):
        super().__init__()
        self.setSpacing(8)
        for x in w:
            if x is None:
                self.addStretch()
            elif isinstance(x, int):
                self.addSpacing(x)
            else:
                self.addWidget(x)
        if stretch:
            self.addStretch()
