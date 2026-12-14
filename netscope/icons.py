"""Ícones desenhados em tempo de execução (logo, tipos de aparelho e status)."""
import math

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


# ---------------------------------------------------------------- ícones da barra lateral (traço fino, estilo Breeze)
def nav_pixmap(name, color, size=20):
    """Ícones lineares desenhados na hora, na cor do texto do tema (como os ícones simbólicos do Breeze)."""
    key = ("nav", name, color, size)
    if key in _cache:
        return _cache[key]
    scale = 3  # desenha maior e reduz: nítido em telas com escala
    S = size * scale
    pm = QPixmap(S, S)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(S / 24, S / 24)
    col = QColor(color)
    pen = QPen(col, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if name == "scan":  # radar
        p.drawEllipse(QPointF(12, 12), 9, 9)
        p.drawEllipse(QPointF(12, 12), 5, 5)
        p.drawLine(QPointF(12, 12), QPointF(18.4, 5.6))
        p.setBrush(col)
        p.drawEllipse(QPointF(12, 12), 1.4, 1.4)
    elif name == "map":  # rede: nó central ligado a três
        p.drawLine(QPointF(12, 12), QPointF(5, 5.5))
        p.drawLine(QPointF(12, 12), QPointF(19, 5.5))
        p.drawLine(QPointF(12, 12), QPointF(12, 19.5))
        p.setBrush(col)
        p.drawEllipse(QPointF(12, 12), 3, 3)
        p.setBrush(Qt.NoBrush)
        for pt in (QPointF(5, 5.5), QPointF(19, 5.5), QPointF(12, 19.5)):
            p.drawEllipse(pt, 2.4, 2.4)
    elif name == "mon":  # pulso
        path = QPainterPath(QPointF(2.5, 13))
        for x, y in ((7, 13), (9.5, 6), (13, 19), (15.5, 10), (17, 13), (21.5, 13)):
            path.lineTo(QPointF(x, y))
        p.drawPath(path)
    elif name == "conn":  # globo
        p.drawEllipse(QPointF(12, 12), 9, 9)
        p.drawEllipse(QRectF(8, 3, 8, 18))
        p.drawLine(QPointF(3.5, 9), QPointF(20.5, 9))
        p.drawLine(QPointF(3.5, 15), QPointF(20.5, 15))
    elif name == "diag":  # lista com marcas
        for y in (6, 12, 18):
            p.drawLine(QPointF(10, y), QPointF(20.5, y))
        path = QPainterPath(QPointF(3.5, 6))
        path.lineTo(QPointF(5, 7.5))
        path.lineTo(QPointF(7.5, 4.5))
        p.drawPath(path)
        path = QPainterPath(QPointF(3.5, 12))
        path.lineTo(QPointF(5, 13.5))
        path.lineTo(QPointF(7.5, 10.5))
        p.drawPath(path)
        p.drawEllipse(QPointF(5.5, 18), 1.6, 1.6)
    elif name == "prefs":  # engrenagem
        path = QPainterPath()
        for i in range(16):
            a = i * math.pi / 8 - math.pi / 16
            r = 9 if i % 2 == 0 else 6.8
            pt = QPointF(12 + r * math.cos(a), 12 + r * math.sin(a))
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        path.closeSubpath()
        p.drawPath(path)
        p.drawEllipse(QPointF(12, 12), 2.8, 2.8)
    elif name == "about":  # i
        p.drawEllipse(QPointF(12, 12), 9, 9)
        p.drawLine(QPointF(12, 10.5), QPointF(12, 17))
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(12, 7.2), 1.2, 1.2)
    elif name == "sidebar":  # painel lateral (mostrar/recolher)
        p.drawRoundedRect(QRectF(3, 4.5, 18, 15), 2.5, 2.5)
        p.drawLine(QPointF(9, 4.5), QPointF(9, 19.5))
        for y in (8.5, 11.5, 14.5):
            p.drawLine(QPointF(5.2, y), QPointF(6.8, y))
    elif name == "menu":  # hambúrguer
        for y in (6.5, 12, 17.5):
            p.drawLine(QPointF(4, y), QPointF(20, y))
    p.end()
    pm.setDevicePixelRatio(scale)
    _cache[key] = pm
    return pm
