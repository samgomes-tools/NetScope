"""Animações no estilo do KDE Plasma 6.

As durações seguem a "Velocidade das animações" do Plasma (AnimationDurationFactor no kdeglobals):
no Plasma, deslizar até "Instantânea" desliga as animações aqui também. O app ainda pode desligá-las nas
preferências. As curvas são as do Kirigami (OutCubic / InOutQuad) e as durações, as do Breeze
(curta 150 ms, longa 250 ms).
"""
from PySide6.QtCore import (Qt, QEasingCurve, QPropertyAnimation, QVariantAnimation, QPoint, QRect, QTimer,
                            QAbstractAnimation, QEvent)
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget, QStackedWidget, QGraphicsOpacityEffect

from . import theme

SHORT = 150   # Kirigami.Units.shortDuration
LONG = 250    # Kirigami.Units.longDuration
VERYLONG = 400


def duration(ms):
    """Duração ajustada pela velocidade do Plasma; 0 = sem animação."""
    f = theme.animation_factor()
    return int(ms * f) if f > 0 else 0


def enabled():
    return theme.animation_factor() > 0


def _keep(owner, anim):
    """Mantém a animação viva enquanto roda (o Python a coletaria)."""
    lst = owner.__dict__.setdefault("_scope_anims", [])
    lst.append(anim)
    anim.finished.connect(lambda: lst.remove(anim) if anim in lst else None)
    return anim


# ------------------------------------------------------------------ esmaecer
def fade_in(widget, ms=LONG, offset=0, on_done=None):
    """Mostra o widget surgindo (opacidade 0 -> 1), opcionalmente subindo `offset` px."""
    d = duration(ms)
    if d <= 0 or not widget.isVisible():
        widget.show()
        if on_done:
            on_done()
        return None
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)
    widget.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", widget)
    a.setDuration(d)
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.OutCubic)

    def done():
        widget.setGraphicsEffect(None)  # sem efeito permanente: não pesa na pintura
        if on_done:
            on_done()
    a.finished.connect(done)
    _keep(widget, a)
    if offset:
        end = widget.pos()
        m = QPropertyAnimation(widget, b"pos", widget)
        m.setDuration(d)
        m.setStartValue(end + QPoint(0, offset))
        m.setEndValue(end)
        m.setEasingCurve(QEasingCurve.OutCubic)
        _keep(widget, m)
        m.start(QAbstractAnimation.DeleteWhenStopped)
    a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


def fade_out(widget, ms=SHORT, on_done=None, hide=True):
    d = duration(ms)
    if d <= 0 or not widget.isVisible():
        if hide:
            widget.hide()
        if on_done:
            on_done()
        return None
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(1.0)
    widget.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", widget)
    a.setDuration(d)
    a.setStartValue(1.0)
    a.setEndValue(0.0)
    a.setEasingCurve(QEasingCurve.InOutQuad)

    def done():
        if hide:
            widget.hide()
        widget.setGraphicsEffect(None)
        if on_done:
            on_done()
    a.finished.connect(done)
    _keep(widget, a)
    a.start(QAbstractAnimation.DeleteWhenStopped)
    return a


def slide_open(widget, ms=LONG):
    """Abre um widget (ex.: barra de aviso) crescendo a altura, como os InlineMessage do Kirigami."""
    d = duration(ms)
    widget.show()
    if d <= 0:
        widget.setMaximumHeight(16777215)
        return
    h = widget.sizeHint().height()
    widget.setMaximumHeight(0)
    a = QPropertyAnimation(widget, b"maximumHeight", widget)
    a.setDuration(d)
    a.setStartValue(0)
    a.setEndValue(h)
    a.setEasingCurve(QEasingCurve.OutCubic)
    a.finished.connect(lambda: widget.setMaximumHeight(16777215))
    _keep(widget, a)
    a.start(QAbstractAnimation.DeleteWhenStopped)


def slide_close(widget, ms=SHORT):
    d = duration(ms)
    if d <= 0 or not widget.isVisible():
        widget.hide()
        return
    a = QPropertyAnimation(widget, b"maximumHeight", widget)
    a.setDuration(d)
    a.setStartValue(widget.height())
    a.setEndValue(0)
    a.setEasingCurve(QEasingCurve.InOutQuad)

    def done():
        widget.hide()
        widget.setMaximumHeight(16777215)
    a.finished.connect(done)
    _keep(widget, a)
    a.start(QAbstractAnimation.DeleteWhenStopped)


# ------------------------------------------------------------------ troca de páginas
class _Transition(QWidget):
    """Camada temporária que desenha a página antiga saindo e a nova entrando (desliza + esmaece)."""

    def __init__(self, parent, old_pix, new_pix, direction):
        super().__init__(parent)
        self.old, self.new, self.dir = old_pix, new_pix, direction
        self.t = 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(parent.rect())

    def paintEvent(self, _):
        p = QPainter(self)
        w = self.width()
        dist = min(60, w * 0.06)
        t = self.t
        # página antiga: sai para o lado e some rápido
        p.setOpacity(max(0.0, 1.0 - t * 1.6))
        p.drawPixmap(QPoint(int(-self.dir * dist * t), 0), self.old)
        # página nova: entra do lado oposto
        p.setOpacity(min(1.0, t * 1.25))
        p.drawPixmap(QPoint(int(self.dir * dist * (1.0 - t)), 0), self.new)
        p.end()


class AnimatedStack(QStackedWidget):
    """QStackedWidget com a transição deslizante do Plasma (Configurações do Sistema, Discover...)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tr = None
        self._anim = None

    def setCurrentWidget(self, w):
        old = self.currentWidget()
        if old is None or old is w or not self.isVisible() or duration(LONG) <= 0:
            return super().setCurrentWidget(w)
        direction = 1 if self.indexOf(w) > self.indexOf(old) else -1
        self._finish()
        old_pix = old.grab()
        super().setCurrentWidget(w)
        w.resize(self.size())
        new_pix = w.grab()
        tr = _Transition(self, old_pix, new_pix, direction)
        tr.show()
        tr.raise_()
        a = QVariantAnimation(self)
        a.setDuration(duration(LONG))
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)

        def step(v):
            tr.t = float(v)
            tr.update()
        a.valueChanged.connect(step)
        a.finished.connect(self._finish)
        self._tr, self._anim = tr, a
        a.start()

    def setCurrentIndex(self, i):
        w = self.widget(i)
        if w is not None:
            self.setCurrentWidget(w)

    def _finish(self):
        if self._anim is not None:
            self._anim.stop()
            self._anim.deleteLater()
            self._anim = None
        if self._tr is not None:
            self._tr.hide()
            self._tr.deleteLater()
            self._tr = None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._tr is not None:
            self._finish()


# ------------------------------------------------------------------ indicador de aba
class TabIndicator(QWidget):
    """Barrinha na cor de destaque que desliza até a aba ativa (como a barra de abas do Breeze)."""

    def __init__(self, parent, height=3):
        super().__init__(parent)
        self.setObjectName("NavIndicator")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.h = height
        self.target = None
        self._a = QPropertyAnimation(self, b"geometry", self)
        self._a.setEasingCurve(QEasingCurve.OutCubic)
        self.hide()
        parent.installEventFilter(self)

    def _rect_for(self, w):
        pad = 8 if theme.is_breeze() else 0
        r = w.geometry()
        top_left = w.parentWidget().mapTo(self.parentWidget(), r.topLeft()) if w.parentWidget() is not self.parentWidget() else r.topLeft()
        return QRect(top_left.x() + pad, top_left.y() + r.height() - self.h, max(10, r.width() - 2 * pad), self.h)

    def move_to(self, w, animate=True):
        self.target = w
        end = self._rect_for(w)
        d = duration(LONG)
        if not self.isVisible() or not animate or d <= 0:
            self._a.stop()
            self.setGeometry(end)
            self.show()
            self.raise_()
            return
        self._a.stop()
        self._a.setDuration(d)
        self._a.setStartValue(self.geometry())
        self._a.setEndValue(end)
        self._a.start()
        self.raise_()

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Resize, QEvent.LayoutRequest, QEvent.Show) and self.target is not None:
            QTimer.singleShot(0, lambda: self.target is not None and self.move_to(self.target, animate=False))
        return False

