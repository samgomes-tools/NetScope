"""Estado de conexão de cada aparelho e a animação própria de cada estado.

Usado na lista (símbolo de status), no mapa (ligações e ícones) e nas legendas. Cada estado tem cor, FORMA e
MOVIMENTO próprios, para reconhecer de relance:

    ok        verde    responde rápido (< 20 ms)   ● bolinha parada      mapa: tráfego fluindo rápido
    slow      laranja  ping médio (20 a 100 ms)    ● bolinha "respirando" (cresce e encolhe devagar)
                                                                           mapa: um pacote lento com rastro
    lag       vermelho ping alto (> 100 ms)        ▲ triângulo de alerta tremendo
                                                                           mapa: tráfego trava e anda, aparelho treme
    noping    roxo     não responde ao ping        ◇ losango girando     mapa: tracejado andando, órbita girando
    off       cinza    sem resposta                ✕ xis apagando e voltando  mapa: pacote se perde, ícone fantasma
    new       azul     aparelho novo               ✦ estrela piscando     mapa: estrelinhas em volta do aparelho
    conflict  rosa     conflito de IP              ●● duas bolinhas trocando de lugar  mapa: aparelho "dividido"
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QElapsedTimer, QTimer, QSize
from PySide6.QtGui import QColor, QPen, QPainter, QFont, QPainterPath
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
    if st == CONFLICT:  # rosa/magenta: não se confunde com o vermelho do ping alto
        return QColor("#ff5fc8" if theme.pal()["dark"] else "#c2185b")
    return QColor(tc({OK: "#a4d007", SLOW: "#ffcf6b", LAG: "#ff6b6b", NOPING: "#c792ea", OFF: "#4f5a66",
                      NEW: "#66c0f4"}[st]))


def _alpha(c, a):
    c = QColor(c)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _pulse(ph, start, length):
    """Meia senoide entre start e start+length (0 fora dela)."""
    return math.sin(math.pi * (ph - start) / length) if start <= ph < start + length else 0.0


def _star(r_out, r_in, n=4, rot=0.0):
    path = QPainterPath()
    for i in range(n * 2):
        a = rot + i * math.pi / n - math.pi / 2
        rr = r_out if i % 2 == 0 else r_in
        pt = QPointF(rr * math.cos(a), rr * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


def sparkle(p, center, r, col, t, phase=0.0):
    """Estrelinha de 4 pontas que pisca girando (aparelho novo)."""
    k = 0.3 + 0.7 * (0.5 + 0.5 * math.sin(2 * math.pi * (t / 1.3 + phase)))
    p.save()
    p.translate(center)
    p.setPen(Qt.NoPen)
    p.setBrush(_alpha(col, 0.35 * k))
    p.drawEllipse(QPointF(0, 0), r * 1.1 * k, r * 1.1 * k)
    p.setBrush(_alpha(col, 0.95))
    p.drawPath(_star(r * (0.55 + 0.6 * k), r * 0.22, 4, t * 1.6 + phase * 3))
    p.restore()


def shake(t):
    """Deslocamento horizontal do tremor do ping alto (em rajadas: treme 0,4 s a cada 1,2 s)."""
    ph = t % 1.2
    if ph > 0.4:
        return 0.0
    return math.sin(ph * 70) * (1 - ph / 0.4)


def paint_dot(p, center, r, st, t=None, outline=None):
    """Símbolo de status animado (raio r) em `center`. t: segundos (None = relógio comum).
    Formas diferentes por estado: ● ok, ● respirando, ▲ tremendo, ◇ girando, ✕ apagando, ✦ piscando, ●● trocando."""
    if t is None:
        t = now()
    if not anim.enabled():
        t = 0.35  # quadro fixo representativo
    col = color(st)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(center)
    p.setPen(Qt.NoPen)
    if st == OK:  # parado: está tudo bem
        p.setBrush(_alpha(col, 0.25))
        p.drawEllipse(QPointF(0, 0), r * 1.45, r * 1.45)
        p.setBrush(col)
        p.drawEllipse(QPointF(0, 0), r, r)
    elif st == SLOW:  # respirando: cresce e encolhe devagar
        k = 0.5 - 0.5 * math.cos(2 * math.pi * t / 2.0)
        rr = r * (0.62 + 0.5 * k)
        p.setBrush(_alpha(col, 0.32 * k))
        p.drawEllipse(QPointF(0, 0), rr * 1.7, rr * 1.7)
        p.setBrush(col)
        p.drawEllipse(QPointF(0, 0), rr, rr)
    elif st == LAG:  # triângulo de alerta tremendo
        p.translate(shake(t) * r * 0.45, 0)
        h = r * 2.35
        path = QPainterPath(QPointF(0, -h * 0.58))
        path.lineTo(QPointF(h * 0.56, h * 0.42))
        path.lineTo(QPointF(-h * 0.56, h * 0.42))
        path.closeSubpath()
        p.setBrush(col)
        p.setPen(QPen(col, max(1.0, r * 0.25), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        mark = QPen(QColor("#ffffff"), max(1.0, r * 0.3), Qt.SolidLine, Qt.RoundCap)
        p.setPen(mark)
        p.drawLine(QPointF(0, -h * 0.22), QPointF(0, h * 0.06))
        p.drawPoint(QPointF(0, h * 0.24))
    elif st == NOPING:  # losango vazado girando: "sondando", sem resposta ao ping
        p.rotate((t * 140) % 360)
        p.setPen(QPen(col, max(1.2, r * 0.36), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(_alpha(col, 0.18))
        d = r * 1.15
        path = QPainterPath(QPointF(0, -d))
        for q in (QPointF(d, 0), QPointF(0, d), QPointF(-d, 0)):
            path.lineTo(q)
        path.closeSubpath()
        p.drawPath(path)
    elif st == OFF:  # xis cinza apagando e voltando devagar
        k = 0.5 - 0.5 * math.cos(2 * math.pi * t / 3.2)
        p.setPen(QPen(_alpha(col.lighter(130), 0.45 + 0.5 * k), max(1.3, r * 0.42), Qt.SolidLine, Qt.RoundCap))
        d = r * 0.8
        p.drawLine(QPointF(-d, -d), QPointF(d, d))
        p.drawLine(QPointF(-d, d), QPointF(d, -d))
    elif st == NEW:  # estrela azul piscando e girando
        p.restore()
        sparkle(p, center, r * 1.35, col, t)
        p.save()
    elif st == CONFLICT:  # duas bolinhas trocando de lugar: dois aparelhos disputando o mesmo IP
        a = 2 * math.pi * t / 1.4
        for k, alpha in ((0, 1.0), (math.pi, 0.75)):
            q = QPointF(math.cos(a + k) * r * 0.78, math.sin(a + k) * r * 0.42)
            p.setBrush(_alpha(col, alpha))
            p.drawEllipse(q, r * 0.6, r * 0.6)
    if outline is not None and st in (OK, SLOW):
        p.setPen(QPen(QColor(outline), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 0), r + 0.8, r + 0.8)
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


def skip_frame(w):
    """True quando o quadro de animação pode ser pulado: janela minimizada (não pinta nada) ou fora de foco
    (anima a ~8 quadros/s em vez de 25), para não gastar CPU com o app em segundo plano."""
    win = w.window()
    if win.isMinimized():
        return True
    if win.isActiveWindow():
        return False
    n = getattr(w, "_skip_n", 0) + 1
    w._skip_n = n
    return n % 3 != 0
