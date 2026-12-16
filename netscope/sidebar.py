"""Barra lateral de navegação no estilo do KDE (como as Configurações do Sistema e o Discover do Plasma 6).

- seções com título, itens com ícone, texto e contador (badge);
- destaque do item atual que desliza até o item escolhido;
- passar o mouse acende o item suavemente;
- modo compacto (só ícones) com transição animada de largura — F9 ou o botão no rodapé.
"""
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QSize, QVariantAnimation, QEasingCurve, QPropertyAnimation
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics
from PySide6.QtWidgets import QWidget, QVBoxLayout, QAbstractButton, QLabel, QHBoxLayout

from scopekit import anim, theme
from . import icons

EXPANDED = 232
COMPACT = 58
ITEM_H = 38


def _colors():
    P = theme.pal()
    breeze = theme.is_breeze()
    base = P["bg"]
    return {
        "bg": base,
        "text": P["text"], "muted": P["muted"], "title": P["title"],
        "accent": P["accent"],
        "hover": theme.mix(base, P["text"], 0.07 if P["dark"] else 0.06),
        "sel": theme.mix(base, P["accent"], (0.24 if P["dark"] else 0.18) if breeze else 0.30),
        "sel_border": theme.mix(base, P["accent"], 0.75),
        "line": P["line"] if breeze else "#0e141b",
        "badge": P["error"],
        "breeze": breeze,
    }


class _Highlight(QWidget):
    """Fundo do item atual (desliza de um item para outro)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._a = QPropertyAnimation(self, b"geometry", self)
        self._a.setEasingCurve(QEasingCurve.OutCubic)
        self.hide()

    def move_to(self, rect, animate=True):
        d = anim.duration(anim.LONG)
        if not self.isVisible() or not animate or d <= 0:
            self._a.stop()
            self.setGeometry(rect)
            self.show()
            self.lower()
            return
        self._a.stop()
        self._a.setDuration(d)
        self._a.setStartValue(self.geometry())
        self._a.setEndValue(rect)
        self._a.start()

    def paintEvent(self, _):
        C = _colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if C["breeze"]:
            p.setPen(QPen(QColor(C["sel_border"]), 1))
            p.setBrush(QColor(C["sel"]))
            p.drawRoundedRect(r, 5, 5)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["sel"]))
            p.drawRect(r)
            p.setBrush(QColor(C["accent"]))
            p.drawRect(QRectF(0, 0, 3, self.height()))
        p.end()


class SideItem(QAbstractButton):
    def __init__(self, key, text, icon, tip, bar):
        super().__init__()
        self.key, self.text_, self.icon_, self.bar = key, text, icon, bar
        self.setToolTip(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(ITEM_H)
        self.badge = ""
        self.current = False
        self._hover = 0.0
        self._ha = QVariantAnimation(self)
        self._ha.setEasingCurve(QEasingCurve.OutCubic)
        self._ha.valueChanged.connect(lambda v: (setattr(self, "_hover", float(v)), self.update()))

    def sizeHint(self):
        return QSize(EXPANDED - 16, ITEM_H)

    def _animate_hover(self, end):
        """Destaque do mouse acende/apaga rápido (só este item é repintado)."""
        d = anim.duration(120)
        self._ha.stop()
        if d <= 0:
            self._hover = end
            self.update()
            return
        self._ha.setDuration(d)
        self._ha.setStartValue(self._hover)
        self._ha.setEndValue(end)
        self._ha.start()

    def enterEvent(self, e):
        self._animate_hover(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._animate_hover(0.0)
        super().leaveEvent(e)

    def paintEvent(self, _):
        C = _colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if self._hover > 0.01 and not self.current:
            c = QColor(C["hover"])
            c.setAlphaF(self._hover)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
        prog = self.bar.progress()
        col = C["title"] if self.current else C["text"]
        ix = 12 + (1 - prog) * ((self.width() - 20) / 2 - 12)  # ícone desliza para o centro no modo compacto
        pm = icons.nav_pixmap(self.icon_, col, 20)
        p.drawPixmap(QPointF(ix, (self.height() - 20) / 2), pm)
        if prog > 0.02:
            f = QFont(self.font())
            f.setPointSizeF(10)
            if self.current:
                f.setWeight(QFont.DemiBold)
            p.setFont(f)
            p.setOpacity(prog)
            c = QColor(col)
            p.setPen(c)
            right = self.width() - 10
            if self.badge:
                fm = QFontMetrics(f)
                bw = max(20, fm.horizontalAdvance(self.badge) + 12)
                right -= bw + 6
                br = QRectF(self.width() - 10 - bw, (self.height() - 18) / 2, bw, 18)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(C["badge"]))
                p.drawRoundedRect(br, 9, 9)
                bf = QFont(f)
                bf.setPointSizeF(8)
                bf.setWeight(QFont.Bold)
                p.setFont(bf)
                p.setPen(QColor("#ffffff"))
                p.drawText(br, Qt.AlignCenter, self.badge)
                p.setFont(f)
                p.setPen(c)
            txt = QFontMetrics(f).elidedText(self.text_, Qt.ElideRight, int(right - 44))
            p.drawText(QRectF(44, 0, right - 44, self.height()), Qt.AlignVCenter | Qt.AlignLeft, txt)
            p.setOpacity(1.0)
        if self.badge and prog < 0.98:  # compacto: bolinha vermelha no canto do ícone
            p.setOpacity(1 - prog)
            p.setPen(QPen(QColor(C["bg"]), 1.5))
            p.setBrush(QColor(C["badge"]))
            p.drawEllipse(QPointF(ix + 19, (self.height() - 20) / 2 + 2), 4.5, 4.5)
            p.setOpacity(1.0)
        p.end()


class _Section(QWidget):
    """Título de seção (some no modo compacto, virando um traço fino)."""

    def __init__(self, text, bar):
        super().__init__()
        self.text_, self.bar = text, bar
        self.setFixedHeight(30)

    def paintEvent(self, _):
        C = _colors()
        p = QPainter(self)
        prog = self.bar.progress()
        if prog > 0.02:
            f = QFont(self.font())
            f.setPointSizeF(8.5)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            p.setOpacity(prog)
            p.setPen(QColor(C["muted"]))
            t = self.text_ if C["breeze"] else self.text_.upper()
            p.drawText(QRectF(12, 0, self.width() - 12, self.height() - 4), Qt.AlignBottom | Qt.AlignLeft, t)
        if prog < 0.98:
            p.setOpacity(1 - prog)
            p.setPen(QPen(QColor(C["line"]), 1))
            y = self.height() / 2 + 3
            p.drawLine(QPointF(10, y), QPointF(self.width() - 10, y))
        p.end()


class Sidebar(QWidget):
    navigate = Signal(str)
    compactChanged = Signal(bool)

    def __init__(self, sections, footer, compact=False):
        super().__init__()
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._prog = 0.0 if compact else 1.0
        self.compact = compact
        self.setFixedWidth(COMPACT if compact else EXPANDED)
        self.items = {}
        self.current = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # cabeçalho: logo e nome (mesma altura do cabeçalho da página, formando uma faixa só)
        head = QWidget()
        head.setObjectName("SideHead")
        head.setAttribute(Qt.WA_StyledBackground, True)
        head.setFixedHeight(56)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(14, 0, 8, 0)
        hl.setSpacing(10)
        self.logo = QLabel()
        self.logo.setPixmap(icons.logo_pixmap(30))
        self.logo.setFixedSize(30, 30)
        hl.addWidget(self.logo)
        self.name = QLabel("NetScope" if theme.is_breeze() else "NETSCOPE")
        self.name.setObjectName("AppName")
        hl.addWidget(self.name, 1)
        lay.addWidget(head)

        body = QWidget()
        self.body = body
        bl = QVBoxLayout(body)
        bl.setContentsMargins(8, 6, 8, 8)
        bl.setSpacing(2)
        self.hl = _Highlight(body)
        for title, entries in sections:
            if title:
                bl.addWidget(_Section(title, self))
            for key, text, icon, tip in entries:
                self._add(bl, key, text, icon, tip)
        bl.addStretch(1)
        sep = QWidget()
        sep.setObjectName("SideSep")
        sep.setFixedHeight(1)
        sep.setAttribute(Qt.WA_StyledBackground, True)
        bl.addWidget(sep)
        bl.addSpacing(4)
        for key, text, icon, tip in footer:
            self._add(bl, key, text, icon, tip)
        self._add(bl, "_collapse", "Recolher a barra lateral", "sidebar", "Recolher / expandir a barra lateral (F9)")
        lay.addWidget(body, 1)
        self._wa = QVariantAnimation(self)
        self._wa.setEasingCurve(QEasingCurve.InOutCubic)
        self._wa.valueChanged.connect(self._step)
        self._update_compact_tips()

    def _add(self, layout, key, text, icon, tip):
        it = SideItem(key, text, icon, tip or text, self)
        it.clicked.connect(lambda _=False, k=key: self._clicked(k))
        layout.addWidget(it)
        self.items[key] = it

    def _clicked(self, key):
        if key == "_collapse":
            self.set_compact(not self.compact)
        else:
            self.navigate.emit(key)

    def progress(self):
        return self._prog

    # ---------------------------------------------------------------- seleção
    def set_current(self, key, animate=True):
        self.current = key
        for k, it in self.items.items():
            it.current = k == key
            it.update()
        it = self.items.get(key)
        if it is None:
            self.hl.hide()
            return
        self.hl.move_to(it.geometry(), animate and self.isVisible())

    def set_badge(self, key, text):
        it = self.items.get(key)
        if it is not None and it.badge != text:
            it.badge = text
            it.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._refit()

    def showEvent(self, e):
        super().showEvent(e)
        self._refit()

    def _refit(self):
        it = self.items.get(self.current)
        if it is not None:
            self.body.layout().activate()
            self.hl.move_to(it.geometry(), animate=False)

    # ---------------------------------------------------------------- modo compacto
    def set_compact(self, on, animate=True):
        if on == self.compact and self._wa.state() != QVariantAnimation.Running:
            return
        self.compact = on
        self._update_compact_tips()
        d = 0  # troca de largura imediata: animar a largura relayouta a janela inteira a cada quadro
        end = 0.0 if on else 1.0
        self._wa.stop()
        if d <= 0:
            self._step(end)
        else:
            self._wa.setDuration(d)
            self._wa.setStartValue(self._prog)
            self._wa.setEndValue(end)
            self._wa.start()
        self.compactChanged.emit(on)

    def _step(self, v):
        self._prog = float(v)
        self.setFixedWidth(int(COMPACT + (EXPANDED - COMPACT) * self._prog))
        self.name.setVisible(self._prog > 0.5)
        for it in self.items.values():
            it.update()
        for w in self.body.findChildren(_Section):
            w.update()
        self._refit()

    def _update_compact_tips(self):
        c = self.items.get("_collapse")
        if c is not None:
            c.text_ = "Expandir a barra lateral" if self.compact else "Recolher a barra lateral"

