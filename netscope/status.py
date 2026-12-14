"""Estado de conexão de cada aparelho e a animação própria de cada estado.

Usado na lista (bolinha de status), no mapa (ligações e ícones) e nas legendas, para que o mesmo estado
tenha sempre a mesma cor e o mesmo movimento:

    ok        verde    responde rápido (< 20 ms)        bolinha fixa; no mapa, tráfego fluindo rápido
    slow      laranja  ping médio (20 a 100 ms)         halo "respirando"; no mapa, tráfego mais lento
    lag       vermelho ping alto (> 100 ms)             batimento duplo com onda; no mapa, tráfego trava e anda
    noping    roxo     aparece na rede mas não responde arco girando "sondando"; no mapa, tracejado andando
                       ao ping (achado por ARP/porta)
    off       cinza    sem resposta                     anel vazio sumindo e voltando; no mapa, pacote se perde
    new       azul     aparelho novo                    ondas saindo da bolinha
    conflict  vermelho conflito de IP                   pisca rápido
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QElapsedTimer, QTimer, QSize
from PySide6.QtGui import QColor, QPen, QPainter, QFont
from PySide6.QtWidgets import QWidget

from scopekit import anim, theme
from scopekit.theme import c as tc

OK, SLOW, LAG, NOPING, OFF, NEW, CONFLICT = "ok", "slow", "lag", "noping", "off", "new", "conflict"
ANIMATED = {SLOW, LAG, NOPING, OFF, NEW, CONFLICT}

TEXT = {OK: "responde rápido (< 20 ms)", SLOW: "ping médio (20 a 100 ms)", LAG: "ping alto (> 100 ms)",
        NOPING: "não responde ao ping", OFF: "sem resposta", NEW: "aparelho novo", CONFLICT: "conflito de IP"}
LEGEND = {OK: "rápido (< 20 ms)", SLOW: "ping médio (20–100 ms)", LAG: "ping alto (> 100 ms)",
          NOPING: "não responde ao ping", OFF: "sem resposta", NEW: "aparelho novo", CONFLICT: "conflito de IP"}
SHORT = {OK: "rápido", SLOW: "ping médio", LAG: "ping alto", NOPING: "não pinga", OFF: "sem resposta",
         NEW: "novo", CONFLICT: "conflito"}

_clock = QElapsedTimer()
_clock.start()


def now():
    """Relógio comum a todas as animações de status (assim a lista e o mapa pulsam juntos)."""
    return _clock.elapsed() / 1000.0


def link_state(h):
    """Estado da ligação (só conexão: ignora 'novo' e 'conflito')."""
    if not h.alive or getattr(h, "_gone", False):
        return OFF
    if h.method in ("ARP", "TCP") and h.latency is None:
        return NOPING
    lat = h.latency
    if lat is None:
        return OK if h.method in ("ICMP", "Local") else NOPING
    return OK if lat < 20 else SLOW if lat < 100 else LAG


def state(h):
    """Estado mostrado na bolinha: conflito e 'novo' têm prioridade sobre a conexão."""
    if h.conflict:
        return CONFLICT
    s = link_state(h)
    if h.is_new and s != OFF:
        return NEW
    return s


def color(st):
    return QColor(tc({OK: "#a4d007", SLOW: "#ffcf6b", LAG: "#ff6b6b", NOPING: "#c792ea", OFF: "#4f5a66",
                      NEW: "#66c0f4", CONFLICT: "#ff6b6b"}[st]))


def _alpha(c, a):
    c = QColor(c)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _pulse(ph, start, length):
    """Meia senoide entre start e start+length (0 fora dela)."""
    return math.sin(math.pi * (ph - start) / length) if start <= ph < start + length else 0.0


def heartbeat(t):
    """0..~1: batimento duplo usado no ping alto (bolinha e ícone no mapa)."""
    ph = (t % 1.4) / 1.4
    return _pulse(ph, 0.0, 0.14) + 0.7 * _pulse(ph, 0.2, 0.14)


def paint_dot(p, center, r, st, t=None, outline=None):
    """Bolinha de status animada de raio r em `center`. t: segundos (None = relógio comum)."""
    if t is None:
        t = now()
    if not anim.enabled():
        t = 0.35  # quadro fixo representativo
    col = color(st)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    x, y = center.x(), center.y()
    if st == OK:
        p.setBrush(_alpha(col, 0.28))
        p.drawEllipse(center, r * 1.55, r * 1.55)
        p.setBrush(col)
        p.drawEllipse(center, r, r)
    elif st == SLOW:  # respirando: halo cresce e diminui devagar
        k = 0.5 - 0.5 * math.cos(2 * math.pi * t / 2.4)
        p.setBrush(_alpha(col, 0.18 + 0.25 * k))
        p.drawEllipse(center, r * (1.35 + 0.55 * k), r * (1.35 + 0.55 * k))
        p.setBrush(col)
        p.drawEllipse(center, r, r)
    elif st == LAG:  # batimento duplo + onda vermelha
        ph = (t % 1.4) / 1.4
        beat = _pulse(ph, 0.0, 0.14) + 0.7 * _pulse(ph, 0.2, 0.14)
        wave = ph
        p.setPen(QPen(_alpha(col, 0.75 * (1 - wave)), max(1.0, r * 0.35)))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(center, r * (1.2 + 1.6 * wave), r * (1.2 + 1.6 * wave))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        rr = r * (1 + 0.28 * beat)
        p.drawEllipse(center, rr, rr)
    elif st == NOPING:  # arco girando em volta: "sondando"
        p.setBrush(_alpha(col, 0.85))
        p.drawEllipse(center, r * 0.62, r * 0.62)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(_alpha(col, 0.30), max(1.0, r * 0.32)))
        p.drawEllipse(center, r * 1.25, r * 1.25)
        pen = QPen(col, max(1.2, r * 0.36))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        ang = int((-t * 300) % 360 * 16)
        p.drawArc(QRectF(x - r * 1.25, y - r * 1.25, r * 2.5, r * 2.5), ang, 110 * 16)
    elif st == OFF:  # anel vazio sumindo e voltando
        k = 0.5 - 0.5 * math.cos(2 * math.pi * t / 3.2)
        p.setPen(QPen(_alpha(col, 0.45 + 0.5 * k), max(1.2, r * 0.38)))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(center, r * 0.85, r * 0.85)
    elif st == NEW:  # ondas saindo
        for k in range(2):
            ph = (t / 1.8 + k / 2) % 1.0
            p.setBrush(_alpha(col, 0.45 * (1 - ph)))
            p.drawEllipse(center, r * (1 + 1.5 * ph), r * (1 + 1.5 * ph))
        p.setBrush(col)
        p.drawEllipse(center, r, r)
    elif st == CONFLICT:  # pisca rápido
        on = (t % 0.7) < 0.42
        p.setBrush(_alpha(col, 0.35 if on else 0.1))
        p.drawEllipse(center, r * 1.7, r * 1.7)
        p.setBrush(col if on else _alpha(col, 0.35))
        p.drawEllipse(center, r, r)
    if outline is not None and st not in (OFF, NOPING):
        p.setPen(QPen(QColor(outline), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(center, r + 0.8, r + 0.8)
    p.restore()


class Legend(QWidget):
    """Legenda animada (bolinha + texto) para barras de status."""

    def __init__(self, states=(OK, SLOW, LAG, NOPING, OFF, NEW), parent=None):
        super().__init__(parent)
        self.states = list(states)
        self._t = QTimer(self)
        self._t.setInterval(40)
        self._t.timeout.connect(self.update)
        f = QFont(self.font())
        f.setPointSizeF(max(8.0, f.pointSizeF() - 0.5))
        self.setFont(f)
        self.setToolTip("\n".join(f"{SHORT[s]}: {TEXT[s]}" for s in self.states))

    def _items(self):
        fm = self.fontMetrics()
        return [(s, SHORT[s], fm.horizontalAdvance(SHORT[s])) for s in self.states]

    def sizeHint(self):
        return QSize(sum(w + 26 for _, _, w in self._items()), max(20, self.fontMetrics().height() + 4))

    def minimumSizeHint(self):
        return self.sizeHint()

    def showEvent(self, e):
        super().showEvent(e)
        if anim.enabled():
            self._t.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t.stop()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x = 0.0
        cy = self.height() / 2
        muted = QColor(theme.pal()["muted"])
        for s, txt, w in self._items():
            paint_dot(p, QPointF(x + 8, cy), 3.6, s)
            p.setPen(muted)
            p.drawText(QRectF(x + 18, 0, w + 4, self.height()), Qt.AlignVCenter | Qt.AlignLeft, txt)
            x += w + 26
        p.end()
