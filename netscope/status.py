"""Estado de conexão de cada aparelho e o símbolo de cada estado.

Usado na lista (coluna de status), no mapa (ligações e ícones) e nas legendas. Cada estado tem cor e FORMA
próprias, sem movimento (leve para o PC e fácil de reconhecer de relance):

    ok        verde    responde rápido (< 20 ms)   ● bolinha              mapa: linha verde
    slow      laranja  ping médio (20 a 100 ms)    ◉ bolinha com anel     mapa: linha laranja, anel no aparelho
    lag       vermelho ping alto (> 100 ms)        ▲ triângulo de alerta  mapa: linha vermelha, moldura que pisca
    noping    roxo     não responde ao ping        ◇ losango vazado       mapa: linha pontilhada, círculo pontilhado
    off       cinza    sem resposta                ✕ xis                  mapa: linha tracejada, ícone apagado
    new       azul     aparelho novo               ✦ estrela              mapa: estrelinhas em volta do aparelho
    conflict  rosa     conflito de IP              ●● duas bolinhas       mapa: ícone duplo, moldura rosa que pisca
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QSize
from PySide6.QtGui import QColor, QPen, QPainter, QFont, QPainterPath
from PySide6.QtWidgets import QWidget

from scopekit import theme
from scopekit.theme import c as tc

OK, SLOW, LAG, NOPING, OFF, NEW, CONFLICT = "ok", "slow", "lag", "noping", "off", "new", "conflict"

TEXT = {OK: "responde rápido (< 20 ms)", SLOW: "ping médio (20 a 100 ms)", LAG: "ping alto (> 100 ms)",
        NOPING: "não responde ao ping", OFF: "sem resposta", NEW: "aparelho novo", CONFLICT: "conflito de IP"}
LEGEND = {OK: "rápido (< 20 ms)", SLOW: "ping médio (20–100 ms)", LAG: "ping alto (> 100 ms)",
          NOPING: "não responde ao ping", OFF: "sem resposta", NEW: "aparelho novo", CONFLICT: "conflito de IP"}
SHORT = {OK: "rápido", SLOW: "ping médio", LAG: "ping alto", NOPING: "não pinga", OFF: "sem resposta",
         NEW: "novo", CONFLICT: "conflito"}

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


def _star(r_out, r_in, n=4):
    path = QPainterPath()
    for i in range(n * 2):
        a = i * math.pi / n - math.pi / 2
        rr = r_out if i % 2 == 0 else r_in
        pt = QPointF(rr * math.cos(a), rr * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


def sparkle(p, center, r, col):
    """Estrelinha de 4 pontas (aparelho novo)."""
    p.save()
    p.translate(center)
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawPath(_star(r * 1.1, r * 0.3))
    p.restore()


def paint_dot(p, center, r, st, outline=None):
    """Símbolo de status (raio r) em `center`: ● ok, ◉ médio, ▲ alto, ◇ não pinga, ✕ sem resposta, ✦ novo,
    ●● conflito."""
    col = color(st)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(center)
    p.setPen(Qt.NoPen)
    if st == OK:
        p.setBrush(col)
        p.drawEllipse(QPointF(0, 0), r, r)
    elif st == SLOW:  # bolinha menor dentro de um anel
        p.setBrush(col)
        p.drawEllipse(QPointF(0, 0), r * 0.55, r * 0.55)
        p.setPen(QPen(col, max(1.0, r * 0.3)))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 0), r * 1.05, r * 1.05)
    elif st == LAG:  # triângulo de alerta com "!"
        h = r * 2.35
        path = QPainterPath(QPointF(0, -h * 0.58))
        path.lineTo(QPointF(h * 0.56, h * 0.42))
        path.lineTo(QPointF(-h * 0.56, h * 0.42))
        path.closeSubpath()
        p.setBrush(col)
        p.setPen(QPen(col, max(1.0, r * 0.25), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        p.setPen(QPen(QColor("#ffffff"), max(1.0, r * 0.3), Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(0, -h * 0.22), QPointF(0, h * 0.06))
        p.drawPoint(QPointF(0, h * 0.24))
    elif st == NOPING:  # losango vazado
        p.setPen(QPen(col, max(1.2, r * 0.36), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        d = r * 1.15
        path = QPainterPath(QPointF(0, -d))
        for q in (QPointF(d, 0), QPointF(0, d), QPointF(-d, 0)):
            path.lineTo(q)
        path.closeSubpath()
        p.drawPath(path)
    elif st == OFF:  # xis
        p.setPen(QPen(col.lighter(130), max(1.3, r * 0.42), Qt.SolidLine, Qt.RoundCap))
        d = r * 0.8
        p.drawLine(QPointF(-d, -d), QPointF(d, d))
        p.drawLine(QPointF(-d, d), QPointF(d, -d))
    elif st == NEW:  # estrela
        p.setBrush(col)
        p.drawPath(_star(r * 1.45, r * 0.42))
    elif st == CONFLICT:  # duas bolinhas lado a lado: dois aparelhos no mesmo IP
        p.setBrush(col)
        for x in (-r * 0.62, r * 0.62):
            p.drawEllipse(QPointF(x, 0), r * 0.58, r * 0.58)
    if outline is not None and st in (OK, SLOW):
        p.setPen(QPen(QColor(outline), 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 0), r + 0.8, r + 0.8)
    p.restore()


class Legend(QWidget):
    """Legenda (símbolo + texto) para barras de status."""

    def __init__(self, states=(OK, SLOW, LAG, NOPING, OFF, NEW), parent=None):
        super().__init__(parent)
        self.states = list(states)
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
