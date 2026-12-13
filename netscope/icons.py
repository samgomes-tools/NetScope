"""Ícones desenhados em tempo de execução (logo, tipos de aparelho e status)."""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen, QBrush, QLinearGradient, QPainterPath
from scopekit.theme import c as theme_color

KIND_COLORS = {"self": "#66c0f4", "router": "#ffcf6b", "switch": "#ffcf6b", "windows": "#47bfff", "linux": "#a4d007", "printer": "#c792ea",
               "camera": "#ff8a65", "phone": "#4dd0e1", "nas": "#a4d007", "tv": "#f06292", "iot": "#ffd54f",
               "vm": "#90a4ae", "pi": "#e57373", "device": "#8f98a0"}
_cache = {}


def logo_pixmap(size=64):
    key = ("logo", size)
    if key in _cache:
        return _cache[key]
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 64.0
    g = QLinearGradient(0, 0, 0, size)
    g.setColorAt(0, QColor("#2a475e"))
    g.setColorAt(1, QColor("#171a21"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 12 * s, 12 * s)
    c = QPointF(32 * s, 34 * s)
    # varredura (setor)
    sweep = QPainterPath()
    sweep.moveTo(c)
    sweep.arcTo(QRectF(c.x() - 22 * s, c.y() - 22 * s, 44 * s, 44 * s), 40, 55)
    sweep.closeSubpath()
    sg = QLinearGradient(c, QPointF(c.x() + 10 * s, c.y() - 22 * s))
    sg.setColorAt(0, QColor(102, 192, 244, 40))
    sg.setColorAt(1, QColor(102, 192, 244, 150))
    p.setBrush(sg)
    p.drawPath(sweep)
    pen = QPen(QColor("#66c0f4"), 2.4 * s)
    p.setBrush(Qt.NoBrush)
    for r in (8, 15, 22):
        pen.setColor(QColor(102, 192, 244, 255 if r == 22 else 170))
        p.setPen(pen)
        p.drawEllipse(c, r * s, r * s)
    p.setPen(QPen(QColor("#ffffff"), 2.4 * s, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(c, QPointF(c.x() + 12 * s, c.y() - 18 * s))
    p.setPen(Qt.NoPen)
    for (x, y, col) in ((44, 20, "#a4d007"), (19, 40, "#a4d007"), (40, 46, "#ffcf6b")):
        p.setBrush(QColor(col))
        p.drawEllipse(QPointF(x * s, y * s), 3.4 * s, 3.4 * s)
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(c, 2.6 * s, 2.6 * s)
    p.end()
    _cache[key] = pm
    return pm


def app_icon():
    ic = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(logo_pixmap(sz))
    return ic


def _draw_kind(p, kind, r: QRectF, color):
    w, h = r.width(), r.height()
    x, y = r.x(), r.y()
    lw = max(1.4, w / 14)
    pen = QPen(color, lw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if kind in ("self", "windows"):
        p.drawRoundedRect(QRectF(x + w * .1, y + h * .15, w * .8, h * .55), w * .05, w * .05)
        p.drawLine(QPointF(x + w * .5, y + h * .7), QPointF(x + w * .5, y + h * .85))
        p.drawLine(QPointF(x + w * .3, y + h * .85), QPointF(x + w * .7, y + h * .85))
        if kind == "windows":
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            q = w * .11
            for dx in (0, 1):
                for dy in (0, 1):
                    p.drawRect(QRectF(x + w * .38 + dx * (q + w * .03), y + h * .27 + dy * (q + w * .03), q, q))
    elif kind in ("linux", "nas", "vm", "pi"):
        for i in range(3):
            yy = y + h * (.14 + i * .25)
            p.drawRoundedRect(QRectF(x + w * .15, yy, w * .7, h * .2), w * .04, w * .04)
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(x + w * .73, yy + h * .1), w * .035, w * .035)
            p.restore()
    elif kind == "router":
        p.drawRoundedRect(QRectF(x + w * .1, y + h * .5, w * .8, h * .3), w * .06, w * .06)
        p.drawLine(QPointF(x + w * .28, y + h * .5), QPointF(x + w * .2, y + h * .18))
        p.drawLine(QPointF(x + w * .72, y + h * .5), QPointF(x + w * .8, y + h * .18))
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for i in range(3):
            p.drawEllipse(QPointF(x + w * (.3 + i * .14), y + h * .65), w * .04, w * .04)
    elif kind == "switch":
        p.drawRoundedRect(QRectF(x + w * .06, y + h * .34, w * .88, h * .32), w * .05, w * .05)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for i in range(5):
            p.drawRect(QRectF(x + w * (.16 + i * .14), y + h * .44, w * .08, h * .1))
    elif kind == "printer":
        p.drawRect(QRectF(x + w * .28, y + h * .12, w * .44, h * .22))
        p.drawRoundedRect(QRectF(x + w * .1, y + h * .34, w * .8, h * .34), w * .05, w * .05)
        p.drawRect(QRectF(x + w * .28, y + h * .58, w * .44, h * .28))
    elif kind == "camera":
        p.drawRoundedRect(QRectF(x + w * .1, y + h * .3, w * .6, h * .4), w * .06, w * .06)
        path = QPainterPath()
        path.moveTo(x + w * .7, y + h * .42)
        path.lineTo(x + w * .9, y + h * .3)
        path.lineTo(x + w * .9, y + h * .7)
        path.lineTo(x + w * .7, y + h * .58)
        p.drawPath(path)
        p.drawEllipse(QPointF(x + w * .4, y + h * .5), w * .1, w * .1)
    elif kind == "phone":
        p.drawRoundedRect(QRectF(x + w * .3, y + h * .1, w * .4, h * .8), w * .08, w * .08)
        p.drawLine(QPointF(x + w * .44, y + h * .8), QPointF(x + w * .56, y + h * .8))
    elif kind == "tv":
        p.drawRoundedRect(QRectF(x + w * .08, y + h * .2, w * .84, h * .52), w * .04, w * .04)
        p.drawLine(QPointF(x + w * .35, y + h * .85), QPointF(x + w * .65, y + h * .85))
    elif kind == "iot":
        p.drawRoundedRect(QRectF(x + w * .28, y + h * .28, w * .44, h * .44), w * .05, w * .05)
        for i in range(3):
            t = .36 + i * .14
            p.drawLine(QPointF(x + w * t, y + h * .14), QPointF(x + w * t, y + h * .28))
            p.drawLine(QPointF(x + w * t, y + h * .72), QPointF(x + w * t, y + h * .86))
            p.drawLine(QPointF(x + w * .14, y + h * t), QPointF(x + w * .28, y + h * t))
            p.drawLine(QPointF(x + w * .72, y + h * t), QPointF(x + w * .86, y + h * t))
    else:
        p.drawEllipse(QPointF(x + w * .5, y + h * .5), w * .34, w * .34)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(x + w * .5, y + h * .5), w * .1, w * .1)


def kind_pixmap(kind, size=54, framed=True):
    key = ("kind", kind, size, framed)
    if key in _cache:
        return _cache[key]
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    color = QColor(KIND_COLORS.get(kind, "#8f98a0"))
    if framed:
        bg = QColor(color)
        bg.setAlpha(38)
        p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 120), 1.2))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), size * .16, size * .16)
        _draw_kind(p, kind, QRectF(size * .18, size * .18, size * .64, size * .64), color)
    else:
        _draw_kind(p, kind, QRectF(0, 0, size, size), color)
    p.end()
    _cache[key] = pm
    return pm


def kind_icon(kind):
    return QIcon(kind_pixmap(kind, 18, framed=False))


def dot_icon(state):
    """state: on (verde), arp (amarelo: não responde ping), off (cinza), new (azul)."""
    key = ("dot", state)
    if key in _cache:
        return _cache[key]
    col = {"on": "#a4d007", "arp": "#ffcf6b", "off": "#4f5a66", "new": "#66c0f4", "conflict": "#ff6b6b"}.get(state, "#4f5a66")
    col = theme_color(col)
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(col)
    glow = QColor(c)
    glow.setAlpha(70)
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(7, 7), 6.5, 6.5)
    p.setBrush(QBrush(c))
    p.drawEllipse(QPointF(7, 7), 4.2, 4.2)
    p.end()
    ic = QIcon(pm)
    _cache[key] = ic
    return ic
