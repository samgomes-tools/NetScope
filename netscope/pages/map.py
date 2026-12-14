"""Aba MAPA: desenho da rede com o roteador no centro (círculo) ou no topo (árvore), animado."""
import math
import os

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, Signal, QVariantAnimation, QEasingCurve, QElapsedTimer
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QPainterPath, QFontMetrics
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QFileDialog, QButtonGroup,
                               QComboBox, QLabel)

from scopekit import theme, anim
from scopekit.ui import btn, label, vsep
from .. import icons, store
from .. import status as sts
from ..widgets import SidePanel, build_menu

# grupos: (chave, nome, tipos de aparelho)
GROUPS = [
    ("pc", "Computadores", ("self", "windows", "linux", "vm", "pi")),
    ("phone", "Celulares e tablets", ("phone",)),
    ("tv", "TV e mídia", ("tv",)),
    ("print", "Impressoras e câmeras", ("printer", "camera")),
    ("iot", "Casa conectada", ("iot",)),
    ("nas", "Armazenamento", ("nas",)),
    ("net", "Rede", ("switch", "router")),
    ("other", "Outros", ("device",)),
]
_KIND_GROUP = {k: g for g, _, kinds in GROUPS for k in kinds}
_GROUP_NAME = {g: n for g, n, _ in GROUPS}

NODE = 40        # tamanho do ícone do aparelho (unidades do mapa)
HUB_R = 165      # distância roteador -> grupo (círculo)
RING0 = 330      # primeiro anel de aparelhos
RING_STEP = 100  # distância entre anéis
SPACING = 125    # espaço mínimo entre aparelhos no anel
TOP_GAP = math.radians(56)  # espaço livre em cima, para a internet
INET_Y = -HUB_R * 1.3
TREE_COL = 250   # largura de uma coluna da árvore
TREE_ROW = 64    # altura de uma linha da árvore
TREE_MAX_ROWS = 9


def host_group(h, mode):
    if mode == "vendor":
        v = (h.vendor or "").strip()
        return v.split()[0].strip(",.").capitalize() if v else "Fabricante desconhecido"
    return _KIND_GROUP.get(h.kind, "other")


def group_title(key, mode):
    return _GROUP_NAME.get(key, key) if mode == "type" else key


def host_state(h):
    """Estado da bolinha (status.py): ok, slow, lag, noping, off, new, conflict."""
    return sts.state(h)


def lat_color(h):
    return sts.color(sts.link_state(h) if not h.conflict else sts.CONFLICT)


def _ipkey(h):
    parts = h.ip.split(".")
    return tuple(int(x) for x in parts) if len(parts) == 4 and all(x.isdigit() for x in parts) else (999,)


def _grouped(hosts, mode):
    gw = next((h for h in hosts if h.is_gateway), None)
    groups = {}
    for h in hosts:
        if h is not gw:
            groups.setdefault(host_group(h, mode), []).append(h)
    order = [g for g, _, _ in GROUPS] if mode == "type" else sorted(groups, key=lambda k: (-len(groups[k]), k))
    keys = [k for k in order if k in groups] + [k for k in groups if k not in order]
    for k in keys:
        groups[k].sort(key=_ipkey)
    return gw, keys, groups


def layout(hosts, mode="type", kind="radial"):
    """Posições no mapa (roteador em 0,0).

    Retorna (gateway, {ip: QPointF}, [(chave, título, QPointF do grupo, [ips])], QPointF da internet).
    Círculo: cada grupo ganha uma fatia proporcional ao tamanho e os aparelhos ficam em anéis dentro dela.
    Árvore: internet e roteador em cima, grupos numa linha e os aparelhos em colunas embaixo de cada grupo.
    """
    gw, keys, groups = _grouped(hosts, mode)
    if kind == "tree":
        return (gw,) + _tree(keys, groups, mode)
    pos, out = {}, []
    if not keys:
        return gw, pos, out, QPointF(0, INET_Y)
    weights = [max(2.6, len(groups[k]) ** 0.85 + 1) for k in keys]
    total = sum(weights)
    span = 2 * math.pi - TOP_GAP
    a = -math.pi / 2 + TOP_GAP / 2
    for k, w in zip(keys, weights):
        width = span * w / total
        mid = a + width / 2
        hub = QPointF(HUB_R * 1.25 * math.cos(mid), HUB_R * math.sin(mid))
        devs = groups[k]
        i, ring = 0, 0
        while i < len(devs):
            r = RING0 + ring * RING_STEP
            usable = max(0.0, width - 0.7 * SPACING / r)  # folga entre fatias vizinhas
            cap = max(1, int(r * usable / SPACING) + 1)
            n = min(cap, len(devs) - i)
            for j in range(n):
                if n == 1:
                    ang = mid
                elif n == cap:  # anel cheio: ocupa a fatia toda
                    ang = mid - usable / 2 + usable * j / (n - 1)
                else:           # último anel: centralizado, mais espaçado se couber
                    ang = mid + (j - (n - 1) / 2) * min(usable / (n - 1), 1.4 * SPACING / r)
                pos[devs[i + j].ip] = QPointF(r * 1.25 * math.cos(ang), r * math.sin(ang))
            i += n
            ring += 1
        out.append((k, group_title(k, mode), hub, [h.ip for h in devs]))
        a += width
    return gw, pos, out, QPointF(0, INET_Y)


def _tree(keys, groups, mode):
    pos, out = {}, []
    cols = [max(1, math.ceil(len(groups[k]) / TREE_MAX_ROWS)) for k in keys]
    x = -sum(cols) * TREE_COL / 2
    hub_y = 150
    for k, nc in zip(keys, cols):
        devs = groups[k]
        hub = QPointF(x + nc * TREE_COL / 2, hub_y)
        for i, h in enumerate(devs):
            c, r = divmod(i, TREE_MAX_ROWS)
            pos[h.ip] = QPointF(x + c * TREE_COL + 62, hub_y + 76 + r * TREE_ROW)
        out.append((k, group_title(k, mode), hub, [h.ip for h in devs]))
        x += nc * TREE_COL
    return pos, out, QPointF(0, -140)


def _ease_back(t):
    c1 = 1.4
    return 1 + (c1 + 1) * (t - 1) ** 3 + c1 * (t - 1) ** 2


def _ease(t):
    return 1 - (1 - t) ** 3


def _bezier(a, c, b, n=14):
    return [a * (1 - t) ** 2 + c * (2 * (1 - t) * t) + b * (t * t) for t in (i / n for i in range(n + 1))]


def _along(pts, t):
    """Ponto a uma fração t do comprimento de uma linha poligonal."""
    lens = [math.hypot(pts[i + 1].x() - pts[i].x(), pts[i + 1].y() - pts[i].y()) for i in range(len(pts) - 1)]
    d = t * (sum(lens) or 1)
    for i, ln in enumerate(lens):
        if d <= ln or i == len(lens) - 1:
            return pts[i] + (pts[i + 1] - pts[i]) * (min(1.0, d / ln) if ln else 0)
        d -= ln
    return pts[-1]


class _RoundButton(QLabel):
    """Botão redondo flutuante sobre o mapa (como os controles de zoom dos apps de mapa do KDE)."""

    def __init__(self, parent, text, tip, slot):
        super().__init__(text, parent)
        self.setObjectName("MapButton")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(36, 36)
        self.setToolTip(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.slot = slot

    def mousePressEvent(self, e):
        self.slot()


class MapView(QWidget):
    """Mapa interativo: arrastar o fundo move, a roda do mouse aproxima, aparelhos podem ser arrastados."""
    selected = Signal(object)
    activated = Signal(object)
    context = Signal(object, object)

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(420, 320)
        s = store.settings()
        self.mode = s.get("map_group", "type")
        self.kind = s.get("map_layout", "radial")
        self.manual = s.get("map_pos2", {})  # {layout: {ip: [x, y]}} arrastados pelo usuário
        self.hosts, self.by_ip = [], {}
        self.gw, self.target, self.groups, self.inet = None, {}, [], QPointF(0, INET_Y)
        self.scale, self.off = 1.0, QPointF(0, 0)
        self.sel_ip = self.hover_ip = None
        self.query = ""
        self._drag = None
        self._sig = None
        self._user_moved = False
        self._from, self._t, self._morph = {}, 1.0, None   # animação de reorganização
        self._zoom_anim = None
        self._clock = QElapsedTimer()                       # animação contínua (tráfego, pulsos)
        self._clock.start()
        self._tick = QTimer(self)
        self._tick.setInterval(33)
        self._tick.timeout.connect(self.update)
        self.hover_amt = {}
        self._keep = []
        self.ctl = [_RoundButton(self, "+", "Aproximar (+)", lambda: self.zoom(1.25)),
                    _RoundButton(self, "−", "Afastar (−)", lambda: self.zoom(0.8)),
                    _RoundButton(self, "⤢", "Mostrar o mapa inteiro (0)", self.reset_view)]
        self.legend_on = s.get("map_legend", True)
        self.leg_b = _RoundButton(self, "?", "Mostrar/ocultar a legenda", self.toggle_legend)

    # -------------------------------------------------------------- dados
    def set_hosts(self, hosts, force=False):
        sig = (self.mode, self.kind, tuple((h.ip, h.kind, h.alive, h.is_gateway, round(h.latency or -1), h.is_new,
                                            bool(h.conflict), h.display_name, h.vendor) for h in hosts))
        if sig == self._sig and not force:
            return
        old = self._sig
        relayout = force or old is None or sig[:2] != old[:2] or \
            [x[:2] + x[3:4] for x in sig[2]] != [x[:2] + x[3:4] for x in old[2]]
        self._sig = sig
        first = not self.hosts and bool(hosts)
        self.hosts = hosts
        self.by_ip = {h.ip: h for h in hosts}
        if relayout:
            snapshot = {k: self.point(k) for k in self.target} if self.target else {}
            self.gw, pos, self.groups, self.inet = layout(hosts, self.mode, self.kind)
            man = self.manual.get(self.kind, {})
            self.target = {ip: QPointF(*man[ip]) if ip in man else p for ip, p in pos.items()}
            for key, _t, hub, _ips in self.groups:
                self.target["hub:" + key] = hub
            self._start_morph(snapshot)
            if force or not self._user_moved:
                self.fit(animate=not first and self.isVisible())
        self._update_ticker()
        self.update()

    def _start_morph(self, snapshot):
        d = anim.duration(anim.VERYLONG + 150)
        if d <= 0:
            self._t = 1.0
            return
        self._from = snapshot
        self._t = 0.0
        a = QVariantAnimation(self)
        a.setDuration(d)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.valueChanged.connect(lambda v: (setattr(self, "_t", float(v)), self.update()))
        if self._morph is not None:
            self._morph.stop()
        self._morph = a
        a.start()

    def set_mode(self, mode):
        self.mode = mode
        self._save("map_group", mode)
        self.set_hosts(self.hosts, force=True)

    def set_kind(self, kind):
        self.kind = kind
        self._save("map_layout", kind)
        self._user_moved = False
        self.set_hosts(self.hosts, force=True)

    def _save(self, k, v):
        s = store.settings()
        s[k] = v
        store.save_settings(s)

    def _spawn(self, key):
        """De onde um aparelho/grupo novo 'nasce' na animação: do seu grupo, ou do roteador."""
        if not key.startswith("hub:"):
            for gkey, _t, _hub, ips in self.groups:
                if key in ips:
                    return self._from.get("hub:" + gkey, QPointF(0, 0))
        return QPointF(0, 0)

    def point(self, key):
        to = self.target.get(key, QPointF(0, 0))
        if self._t >= 1:
            return to
        fr = self._from.get(key)
        if fr is None:
            fr = self._spawn(key)
        return fr + (to - fr) * _ease(self._t)

    def appear(self, key):
        """Escala de surgimento (aparelhos novos crescem do zero com um leve 'salto')."""
        if self._t >= 1 or key in self._from:
            return 1.0
        return max(0.0, _ease_back(self._t))

    def host(self, ip):
        if ip in self.by_ip:
            return self.by_ip[ip]
        return self.gw if self.gw is not None and self.gw.ip == ip else None

    def _update_ticker(self):
        want = self.isVisible() and anim.enabled() and bool(self.hosts)
        if want and not self._tick.isActive():
            self._tick.start()
        elif not want and self._tick.isActive():
            self._tick.stop()

    def showEvent(self, e):
        super().showEvent(e)
        self._update_ticker()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._tick.stop()

    # -------------------------------------------------------------- vista
    def bounds(self):
        pts = list(self.target.values()) + [self.inet, QPointF(0, 0)]
        xs, ys = [p.x() for p in pts], [p.y() for p in pts]
        right = 200 if self.kind == "tree" else 110
        return QRectF(min(xs) - 110, min(ys) - 60, max(xs) - min(xs) + 110 + right, max(ys) - min(ys) + 140)

    def fit(self, animate=True):
        b = self.bounds()
        if self.width() < 50 or b.width() <= 0:
            return
        # área livre: sem a legenda (embaixo à esquerda) e os botões de zoom (à direita)
        # a legenda (quando aberta) ocupa uma faixa embaixo: o mapa se encaixa acima dela
        ah = self.height() - (self._legend_rect().height() + 24 if self.legend_on else 20)
        aw = self.width() - 70
        s = max(0.25, min(aw / b.width(), ah / b.height(), 1.15))
        off = QPointF(aw / 2 + 10 - b.center().x() * s, ah / 2 + 4 - b.center().y() * s)
        self._animate_view(s, off, animate)

    def _animate_view(self, s, off, animate=True):
        d = anim.duration(anim.LONG) if animate else 0
        if self._zoom_anim is not None:
            self._zoom_anim.stop()
            self._zoom_anim = None
        if d <= 0:
            self.scale, self.off = s, off
            self.update()
            return
        s0, o0 = self.scale, QPointF(self.off)
        a = QVariantAnimation(self)
        a.setDuration(d)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)

        def step(t):
            t = float(t)
            self.scale = s0 + (s - s0) * t
            self.off = o0 + (off - o0) * t
            self.update()
        a.valueChanged.connect(step)
        self._zoom_anim = a
        a.start()

    def zoom(self, factor, center=None, animate=True):
        self._user_moved = True
        center = center or QPointF(self.width() / 2, self.height() / 2)
        s = max(0.2, min(3.0, self.scale * factor))
        world = (center - self.off) / self.scale
        self._animate_view(s, center - world * s, animate)

    def to_world(self, p):
        return (p - self.off) / self.scale

    def resizeEvent(self, e):
        super().resizeEvent(e)
        x = self.width() - 36 - 14
        y = self.height() - 14 - 36 * 3 - 8 * 2
        for i, b in enumerate(self.ctl):
            b.move(x, y + i * 44)
        self.leg_b.move(14, self.height() - 36 - 14)
        if not self._user_moved:
            self.fit(animate=False)

    def toggle_legend(self):
        self.legend_on = not self.legend_on
        self._save("map_legend", self.legend_on)
        if not self._user_moved:
            self.fit()
        self.update()

    # -------------------------------------------------------------- caminhos das ligações
    def _edge_main(self, hub):
        """Roteador -> grupo."""
        r = QPointF(0, 0)
        if self.kind == "tree":
            return [r, QPointF(0, 75), QPointF(hub.x(), 75), hub - QPointF(0, 13)]
        n = QPointF(-hub.y(), hub.x())
        ln = math.hypot(n.x(), n.y()) or 1
        return _bezier(r, (r + hub) / 2 + n / ln * 18, hub, 10)

    def _edge_dev(self, hub, pt):
        """Grupo -> aparelho."""
        if self.kind == "tree":
            sx = pt.x() - NODE / 2 - 22
            return [hub + QPointF(0, 13), QPointF(hub.x(), hub.y() + 34), QPointF(sx, hub.y() + 34),
                    QPointF(sx, pt.y()), QPointF(pt.x() - NODE / 2, pt.y())]
        d = pt - hub
        n = QPointF(-d.y(), d.x())
        ln = math.hypot(n.x(), n.y()) or 1
        return _bezier(hub, (hub + pt) / 2 + n / ln * min(26, ln * 0.08), pt, 12)

    @staticmethod
    def _path(pts):
        path = QPainterPath(pts[0])
        for p in pts[1:]:
            path.lineTo(p)
        return path

    # -------------------------------------------------------------- pintura
    def paintEvent(self, _):
        P = theme.pal()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(P["panel"]))
        self._grid(p, P)
        if not self.hosts:
            p.setPen(QColor(P["muted"]))
            p.setFont(QFont("Noto Sans", 11))
            p.drawText(self.rect(), Qt.AlignCenter, "Nenhum aparelho para mostrar.\nFaça uma varredura na aba Varredura.")
            p.end()
            return
        now = self._clock.elapsed() / 1000.0
        animated = anim.enabled()
        p.save()
        p.translate(self.off)
        p.scale(self.scale, self.scale)
        q = self.query.lower().strip()

        def match(h):
            return not q or any(q in (s or "").lower() for s in (h.display_name, h.ip, h.mac, h.vendor, h.model))

        router = QPointF(0, 0)
        mon = getattr(self.win, "monitor", None)
        ist = (mon.inet if mon else {}) or {}
        icol = QColor(P["green"]) if ist.get("online") else QColor(P["error"]) if ist.get("online") is False \
            else QColor(P["muted"])
        if animated:  # pulso de radar saindo do roteador
            for k in range(2):
                ph = (now / 2.6 + k / 2) % 1.0
                c = QColor(P["accent"])
                c.setAlphaF(0.28 * (1 - ph))
                p.setPen(QPen(c, 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(router, 36 + ph * 150, 36 + ph * 150)
        inet_pts = [self.inet + QPointF(0, 22), router - QPointF(0, 34)]
        p.setPen(QPen(icol, 2.4))
        p.drawLine(inet_pts[0], inet_pts[1])
        flows = []
        if ist.get("online"):
            flows.append((inet_pts[::-1], icol, 1.4, 0.3))
        accent_line = QColor(theme.mix(P["panel"], P["accent"], 0.55))
        for gi, (key, title, _hub, ips) in enumerate(self.groups):
            hub = self.point("hub:" + key)
            main = self._edge_main(hub)
            p.setOpacity(1.0)
            p.setPen(QPen(accent_line, 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(self._path(main))
            any_on = False
            for di, ip in enumerate(ips):
                h = self.by_ip.get(ip)
                if h is None:
                    continue
                pts = self._edge_dev(hub, self.point(ip))
                ls = sts.CONFLICT if h.conflict else sts.link_state(h)
                p.setOpacity((1.0 if match(h) else 0.18) * min(1.0, self.appear(ip) + 0.05))
                self._draw_link(p, pts, ls, now, 2.6 if ip in (self.sel_ip, self.hover_ip) else 1.7,
                                (di * 0.37) % 1, particles=animated and self._t >= 1 and match(h))
                if ls not in (sts.OFF, sts.NOPING) and match(h):
                    any_on = True
            if any_on:
                flows.append((main, QColor(P["accent"]), 1.6, gi * 0.21 % 1))
        p.setOpacity(1.0)
        if animated and self._t >= 1:  # tráfego nas ligações principais (roteador -> grupo) e da internet
            p.setPen(Qt.NoPen)
            for pts, col, slow, seed in flows:
                for k in range(2):
                    ph = (now / (1.8 * slow) + k / 2 + seed) % 1.0
                    c = QColor(col)
                    c.setAlphaF(0.9 * math.sin(math.pi * ph))
                    p.setBrush(c)
                    p.drawEllipse(_along(pts, ph), 2.6, 2.6)
        f = QFont("Noto Sans", 9)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        fm = QFontMetrics(f)
        for key, title, _hub, ips in self.groups:
            hub = self.point("hub:" + key)
            txt = f"{title}  {len(ips)}"
            w = fm.horizontalAdvance(txt) + 24
            r = QRectF(hub.x() - w / 2, hub.y() - 13, w, 26)
            p.setOpacity(min(1.0, self.appear("hub:" + key)))
            p.setPen(QPen(QColor(P["accent"]), 1.3))
            p.setBrush(QColor(theme.mix(P["panel"], P["accent"], 0.22)))
            p.drawRoundedRect(r, 13, 13)
            p.setPen(QColor(P["title"]))
            p.drawText(r, Qt.AlignCenter, txt)
        p.setOpacity(1.0)
        for key, title, _hub, ips in self.groups:
            for ip in ips:
                h = self.by_ip.get(ip)
                if h is not None:
                    p.setOpacity(1.0 if match(h) else 0.22)
                    self._node(p, self.point(ip), h, NODE, now=now, grow=self.appear(ip))
        p.setOpacity(1.0)
        self._cloud(p, self.inet, icol, ist)
        if self.gw is not None:
            self._node(p, router, self.gw, 60, big=True, now=now)
        else:
            self._router_placeholder(p, router)
        p.restore()
        if self.legend_on:
            self._legend(p, P)
        p.end()

    def _grid(self, p, P):
        step = 26 * self.scale
        if step < 10:
            return
        p.setPen(QPen(QColor(theme.mix(P["panel"], P["text"], 0.09)), 1.6))
        y = self.off.y() % step
        while y < self.height():
            x = self.off.x() % step
            while x < self.width():
                p.drawPoint(QPointF(x, y))
                x += step
            y += step

    @staticmethod
    def _draw_link(p, pts, ls, t, width, seed=0.0, particles=True):
        """Ligação de um aparelho, com a animação própria do estado:
        ok: tráfego rápido · slow: um pacote lento com rastro · lag: tráfego que trava e anda + brilho pulsando
        noping: tracejado andando (sondando) · off: tracejado parado e um pacote que se perde no caminho
        conflict: ligação piscando."""
        col = sts.color(ls)
        path = MapView._path(pts)
        p.setBrush(Qt.NoBrush)
        if ls == sts.LAG and particles:  # brilho vermelho no ritmo do batimento
            g = QColor(col)
            g.setAlphaF(0.28 * sts.heartbeat(t + seed))
            p.setPen(QPen(g, width + 5, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(path)
        pen = QPen(col, width, Qt.SolidLine, Qt.RoundCap)
        if ls == sts.NOPING:
            pen.setDashPattern([3, 3])
            pen.setDashOffset(-(t * 9) % 6 if particles else 0)
        elif ls == sts.OFF:
            pen.setDashPattern([4, 4])
        elif ls == sts.CONFLICT and particles and (t % 0.7) >= 0.42:
            c2 = QColor(col)
            c2.setAlphaF(0.3)
            pen.setColor(c2)
        p.setPen(pen)
        p.drawPath(path)
        if not particles:
            return
        p.setPen(Qt.NoPen)

        def dot(ph, alpha, r=2.6):
            c = QColor(col)
            c.setAlphaF(max(0.0, min(1.0, alpha)))
            p.setBrush(c)
            p.drawEllipse(_along(pts, ph), r, r)

        if ls == sts.OK:
            for k in range(2):
                ph = (t / 1.6 + k / 2 + seed) % 1.0
                dot(ph, 0.95 * math.sin(math.pi * ph))
        elif ls == sts.SLOW:
            ph = (t / 3.2 + seed) % 1.0
            for k in range(4):  # rastro
                q = ph - k * 0.035
                if q > 0:
                    dot(q, (0.95 - k * 0.22) * math.sin(math.pi * ph), 2.9 - k * 0.45)
        elif ls == sts.LAG:
            u = (t / 4.2 + seed) % 1.0 * 5  # 5 saltos: anda rápido, fica parado
            i, f = int(u), u - int(u)
            mv = min(1.0, f / 0.35)
            ph = (i + (1 - (1 - mv) ** 3)) / 5
            dot(ph, 0.95 * math.sin(math.pi * max(0.02, min(0.98, ph))), 3.0)
        elif ls == sts.OFF:  # pacote que sai do grupo e se perde no meio do caminho
            ph = (t / 3.0 + seed) % 1.0
            if ph < 0.6:
                dot(ph, 0.8 * (1 - ph / 0.6), 2.6)
            elif ph < 0.95:
                k = (ph - 0.6) / 0.35
                c = _along(pts, 0.6)
                xc = QColor(col)
                xc.setAlphaF(0.85 * (1 - k))
                p.setPen(QPen(xc, 1.6, Qt.SolidLine, Qt.RoundCap))
                e = 3 + 2 * k
                p.drawLine(c + QPointF(-e, -e), c + QPointF(e, e))
                p.drawLine(c + QPointF(-e, e), c + QPointF(e, -e))
                p.setPen(Qt.NoPen)
        elif ls == sts.CONFLICT:
            for k in range(2):
                ph = (t / 1.1 + k / 2 + seed) % 1.0
                dot(ph, 0.9 * math.sin(math.pi * ph))

    LEGEND = (sts.OK, sts.SLOW, sts.LAG, sts.NOPING, sts.OFF, sts.NEW, sts.CONFLICT)

    def _legend_rect(self):
        cols = 4 if self.width() >= 900 else 2
        rows = math.ceil(len(self.LEGEND) / cols)
        w = cols * 190 + 16
        return QRectF(58, self.height() - (30 + rows * 19) - 14, w, 30 + rows * 19)

    def _legend(self, p, P):
        t = self._clock.elapsed() / 1000.0 if anim.enabled() else 0.35
        r = self._legend_rect()
        cols = int((r.width() - 16) // 190)
        bg = QColor(P["bg"])
        bg.setAlphaF(0.92)
        p.setPen(QPen(QColor(P["border"]), 1))
        p.setBrush(bg)
        p.drawRoundedRect(r, 8, 8)
        f2 = QFont("Noto Sans", 8)
        f2.setWeight(QFont.DemiBold)
        p.setFont(f2)
        p.setPen(QColor(P["title"]))
        p.drawText(QRectF(r.x() + 12, r.y() + 7, r.width(), 14), Qt.AlignLeft, "Legenda")
        p.setFont(QFont("Noto Sans", 8))
        for i, st in enumerate(self.LEGEND):
            x = r.x() + 12 + (i % cols) * 190
            y = r.y() + 33 + (i // cols) * 19
            a, b = QPointF(x, y), QPointF(x + 26, y)
            if st != sts.NEW:
                self._draw_link(p, [a, b], st, t, 2.0, 0.1 * i, particles=anim.enabled())
            sts.paint_dot(p, QPointF(x + 33, y), 3.6, st, t)
            p.setPen(QColor(P["text"]))
            p.drawText(QRectF(x + 43, y - 8, 146, 16), Qt.AlignLeft | Qt.AlignVCenter, sts.LEGEND[st])

    def _cloud(self, p, pt, col, st):
        P = theme.pal()
        p.setPen(QPen(col, 2))
        p.setBrush(QColor(theme.mix(P["panel"], col.name(), 0.22)))
        path = QPainterPath()
        x, y = pt.x(), pt.y()
        for dx, dy, r in ((-12, 4, 11), (0, -4, 14), (13, 4, 11)):
            path.addEllipse(QPointF(x + dx, y + dy), r, r)
        path.addRoundedRect(QRectF(x - 23, y + 1, 46, 14), 7, 7)
        p.drawPath(path.simplified())
        f = QFont("Noto Sans", 10)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(P["title"]))
        res = getattr(getattr(self.win, "conn_page", None), "last_result", None)
        prov = ((res or {}).get("provider") or {}).get("name") if isinstance(res, dict) else None
        p.drawText(QRectF(x + 34, y - 17, 320, 18), Qt.AlignLeft, "Internet" + (f" · {prov}" if prov else ""))
        p.setFont(QFont("Noto Sans", 8))
        p.setPen(QColor(P["muted"]))
        sub = "online" if st.get("online") else "fora do ar" if st.get("online") is False else "não medida (monitor parado)"
        if st.get("online") and st.get("lat") is not None:
            sub += f" · {st['lat']:.0f} ms"
        p.drawText(QRectF(x + 34, y + 2, 320, 16), Qt.AlignLeft, sub)

    def _router_placeholder(self, p, pt):
        P = theme.pal()
        p.setOpacity(0.5)
        p.drawPixmap(QPointF(pt.x() - 30, pt.y() - 30), icons.kind_pixmap("router", 60))
        p.setOpacity(1)
        p.setPen(QColor(P["muted"]))
        p.setFont(QFont("Noto Sans", 9))
        p.drawText(QRectF(pt.x() - 100, pt.y() + 36, 200, 16), Qt.AlignHCenter, "Roteador (não encontrado)")

    def _node(self, p, pt, h, s, big=False, now=0.0, grow=1.0):
        P = theme.pal()
        st = host_state(h)
        hov = self.hover_amt.get(h.ip, 0.0)
        k = grow * (1 + 0.12 * hov)
        if k <= 0.02:
            return
        animated = anim.enabled()
        p.save()
        p.translate(pt)
        p.scale(k, k)
        sel = h.ip == self.sel_ip
        if sel or hov > 0.01:
            p.setPen(QPen(QColor(P["accent"]), 2.2 if sel else 1.2))
            p.setBrush(QColor(theme.mix(P["panel"], P["accent"], 0.22 if sel else 0.10 * hov)))
            p.drawRoundedRect(QRectF(-s / 2 - 7, -s / 2 - 7, s + 14, s + 14), 10, 10)
            if sel and animated:  # anel pulsando em volta do selecionado
                ph = (now / 1.6) % 1.0
                c = QColor(P["accent"])
                c.setAlphaF(0.5 * (1 - ph))
                p.setPen(QPen(c, 2))
                p.setBrush(Qt.NoBrush)
                e = 7 + ph * 12
                p.drawRoundedRect(QRectF(-s / 2 - e, -s / 2 - e, s + 2 * e, s + 2 * e), 10 + ph * 6, 10 + ph * 6)
        ls = sts.link_state(h)
        op = p.opacity()
        t = now if animated else 0.35
        if animated and ls == sts.LAG:  # ping alto: o aparelho "treme" no batimento
            p.translate(1.8 * sts.heartbeat(t) * math.sin(t * 55), 0)
        if ls == sts.SLOW:  # ping médio: halo laranja respirando
            kk = 0.5 - 0.5 * math.cos(2 * math.pi * t / 2.4)
            g = sts.color(ls)
            g.setAlphaF(0.10 + 0.16 * kk)
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            e = 4 + 4 * kk
            p.drawRoundedRect(QRectF(-s / 2 - e, -s / 2 - e, s + 2 * e, s + 2 * e), 10 + e, 10 + e)
        elif ls == sts.LAG:  # ping alto: moldura vermelha batendo
            g = sts.color(ls)
            g.setAlphaF(0.25 + 0.6 * sts.heartbeat(t))
            p.setPen(QPen(g, 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(-s / 2 - 5, -s / 2 - 5, s + 10, s + 10), 9, 9)
        elif ls == sts.NOPING:  # não pinga: órbita tracejada girando
            g = sts.color(ls)
            pen = QPen(g, 1.8, Qt.SolidLine, Qt.RoundCap)
            pen.setDashPattern([2.5, 3.5])
            pen.setDashOffset(-(t * 6) % 6)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), s * 0.78, s * 0.78)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P["panel"]))  # fundo sólido: as ligações não aparecem através do ícone
        p.drawRoundedRect(QRectF(-s / 2, -s / 2, s, s), s * .16, s * .16)
        if ls == sts.OFF:  # sem resposta: some e volta devagar, como um fantasma
            kk = 0.5 - 0.5 * math.cos(2 * math.pi * t / 3.2)
            p.setOpacity(op * (0.28 + 0.24 * kk))
        p.drawPixmap(QPointF(-s / 2, -s / 2), icons.kind_pixmap(h.kind, int(s)))
        p.setOpacity(op)
        corner = QPointF(s / 2 - 3, -s / 2 + 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P["panel"]))
        p.drawEllipse(corner, 7, 7)
        sts.paint_dot(p, corner, 5.0, st, t)
        f = QFont("Noto Sans", 10 if big else 9)
        f.setWeight(QFont.DemiBold if big else QFont.Medium)
        p.setFont(f)
        fm = QFontMetrics(f)
        nm = h.display_name if not (h.is_self and not h.name) else "Este computador"
        lat = "sem resposta" if ls == sts.OFF else "não pinga" if ls == sts.NOPING else (
            f"{h.latency:.0f} ms" if h.latency is not None and h.latency >= 1
            else "< 1 ms" if h.latency is not None else "responde")
        right = self.kind == "tree" and not big
        name = fm.elidedText(nm + ("  NOVO" if h.is_new else ""), Qt.ElideRight, 165 if right else 150)
        p.setPen(QColor(P["title"] if ls != sts.OFF else P["muted"]))
        if right:  # árvore: rótulo à direita do ícone
            p.drawText(QRectF(s / 2 + 10, -19, 175, 18), Qt.AlignLeft | Qt.AlignBottom, name)
            p.setFont(QFont("Noto Sans", 8))
            p.setPen(QColor(P["muted"]))
            p.drawText(QRectF(s / 2 + 10, 1, 175, 16), Qt.AlignLeft, f"{h.ip} · {lat}")
        else:
            y0 = s / 2 + 6
            sub = f"{h.ip} · {lat}"
            fs = QFont("Noto Sans", 8)
            tw = max(fm.horizontalAdvance(name), QFontMetrics(fs).horizontalAdvance(sub)) + 10
            halo = QColor(P["panel"])
            halo.setAlphaF(0.82)  # fundo discreto: as ligações não riscam o nome
            p.save()
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawRoundedRect(QRectF(-tw / 2, y0 + 1, tw, 32), 5, 5)
            p.restore()
            p.setPen(QColor(P["title"] if ls != sts.OFF else P["muted"]))
            p.drawText(QRectF(-90, y0, 180, 18), Qt.AlignHCenter, name)
            p.setFont(QFont("Noto Sans", 8))
            p.setPen(QColor(P["muted"]))
            p.drawText(QRectF(-90, y0 + 17, 180, 14), Qt.AlignHCenter, f"{h.ip} · {lat}")
        p.restore()

    # -------------------------------------------------------------- mouse
    def hit(self, pos):
        w = self.to_world(QPointF(pos))
        if self.gw is not None and (w - QPointF(0, 0)).manhattanLength() < 42:
            return self.gw.ip
        best, bd = None, 34
        for ip in self.by_ip:
            if ip in self.target:
                d = (self.point(ip) - w).manhattanLength()
                if d < bd:
                    best, bd = ip, d
        return best

    def _set_hover(self, ip):
        old = self.hover_ip
        self.hover_ip = ip
        for key, end in ((old, 0.0), (ip, 1.0)):
            if not key:
                continue
            d = anim.duration(anim.SHORT)
            if d <= 0:
                self.hover_amt[key] = end
                continue
            a = QVariantAnimation(self)
            a.setDuration(d)
            a.setStartValue(self.hover_amt.get(key, 0.0))
            a.setEndValue(end)
            a.setEasingCurve(QEasingCurve.OutCubic)
            a.valueChanged.connect(lambda v, k=key: (self.hover_amt.__setitem__(k, float(v)), self.update()))
            a.finished.connect(lambda a=a: self._keep.remove(a) if a in self._keep else None)
            self._keep.append(a)
            a.start()

    def mousePressEvent(self, e):
        ip = self.hit(e.position())
        if e.button() == Qt.LeftButton:
            if ip:
                self.sel_ip = ip
                self.selected.emit(self.host(ip))
                self._drag = ("node", ip, e.position(), self.point(ip)) if ip in self.target else None
            else:
                self._drag = ("pan", None, e.position(), QPointF(self.off))
                self.setCursor(Qt.ClosedHandCursor)
            self.update()
        elif e.button() == Qt.RightButton and ip:
            self.sel_ip = ip
            self.selected.emit(self.host(ip))
            self.context.emit(self.host(ip), e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._drag:
            kind, ip, start, orig = self._drag
            delta = e.position() - start
            if kind == "pan":
                self.off = orig + delta
                self._user_moved = True
            else:
                np_ = orig + delta / self.scale
                self.target[ip] = np_
                self.manual.setdefault(self.kind, {})[ip] = [round(np_.x(), 1), round(np_.y(), 1)]
            self.update()
            return
        ip = self.hit(e.position())
        if ip != self.hover_ip:
            self._set_hover(ip)
            self.setCursor(Qt.PointingHandCursor if ip else Qt.OpenHandCursor)
            h = self.host(ip) if ip else None
            self.setToolTip(f"{h.display_name}\n{h.ip}" + (f"\n{h.vendor}" if h.vendor else "") if h else "")
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag[0] == "node":
            self._save("map_pos2", self.manual)
        self._drag = None
        self.setCursor(Qt.PointingHandCursor if self.hover_ip else Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, e):
        ip = self.hit(e.position())
        if ip:
            self.activated.emit(self.host(ip))

    def leaveEvent(self, e):
        self._set_hover(None)
        self.update()

    def wheelEvent(self, e):
        self.zoom(1.15 if e.angleDelta().y() > 0 else 1 / 1.15, e.position(), animate=False)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(1.25)
        elif e.key() == Qt.Key_Minus:
            self.zoom(0.8)
        elif e.key() == Qt.Key_0:
            self.reset_view()
        else:
            super().keyPressEvent(e)

    def reset_view(self):
        self._user_moved = False
        self.fit()

    def reset_positions(self):
        self.manual.pop(self.kind, None)
        self._save("map_pos2", self.manual)
        self._user_moved = False
        self.set_hosts(self.hosts, force=True)


class MapPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.view = MapView(win)

        tb = QWidget()
        tb.setObjectName("Toolbar")
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(14, 9, 14, 9)
        tl.setSpacing(8)
        self.kinds = QButtonGroup(self)
        for key, txt in (("radial", "◎ Círculo"), ("tree", "⊤ Árvore")):
            b = btn(txt, "chip")
            b.setCheckable(True)
            b.setChecked(self.view.kind == key)
            b.setProperty("layout_key", key)
            b.clicked.connect(lambda _=False, k=key: self.set_kind(k))
            self.kinds.addButton(b)
            tl.addWidget(b)
        tl.addWidget(vsep())
        tl.addWidget(label("Agrupar por", muted=True, wrap=False))
        self.group_cb = QComboBox()
        self.group_cb.addItem("Tipo de aparelho", "type")
        self.group_cb.addItem("Fabricante", "vendor")
        self.group_cb.setCurrentIndex(max(0, self.group_cb.findData(self.view.mode)))
        self.group_cb.currentIndexChanged.connect(lambda _i: self.view.set_mode(self.group_cb.currentData()))
        tl.addWidget(self.group_cb)
        tl.addWidget(vsep())
        tl.addWidget(btn("↺ Reorganizar", "tool", self.view.reset_positions,
                         tip="Desfaz as posições arrastadas e reorganiza o mapa"))
        tl.addWidget(btn("⇩ Exportar imagem", "tool", self.export))
        tl.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Destacar aparelho…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        tl.addWidget(self.search)
        lay.addWidget(tb)

        self.side = SidePanel(win.is_fav)  # não é exibido: detalhes ficam em "Detalhes…" no botão direito
        self.side.hide()
        lay.addWidget(self.view, 1)

        st = QWidget()
        st.setObjectName("StatusBar")
        sl = QHBoxLayout(st)
        sl.setContentsMargins(14, 5, 14, 6)
        self.status = label("", muted=True, wrap=False)
        sl.addWidget(self.status, 1)
        sl.addWidget(label("arraste para mover · roda do mouse: zoom · duplo clique abre · botão direito: ações e detalhes",
                           muted=True, wrap=False))
        lay.addWidget(st)

        self.search.textChanged.connect(self._search)
        self.view.activated.connect(win.actions.default)
        self.view.context.connect(lambda h, pos: build_menu(self, h, win.is_fav, win.actions.do).exec(pos))
        self.side.action.connect(win.actions.do)

        self._t = QTimer(self)
        self._t.setInterval(1000)
        self._t.timeout.connect(self.refresh)

    def set_kind(self, kind):
        """Troca o desenho (círculo/árvore) e mantém os botões e o menu Exibir em sintonia."""
        if kind != self.view.kind:
            self.view.set_kind(kind)
        for b in self.kinds.buttons():
            b.setChecked(b.property("layout_key") == kind)
        grp = getattr(self.win, "map_kind_actions", None)
        if grp is not None:
            for a, k in zip(grp.actions(), ("radial", "tree")):
                a.setChecked(k == kind)

    def _search(self, t):
        self.view.query = t
        self.view.update()

    def hosts(self):
        return list(self.win.scan_page.tree.hosts.values())

    def refresh(self):
        hs = self.hosts()
        self.view.set_hosts(hs)
        on = sum(1 for h in hs if h.alive and not getattr(h, "_gone", False))
        new = sum(1 for h in hs if h.is_new)
        parts = [f"{len(hs)} aparelho(s)", f"{on} online"]
        if len(hs) - on:
            parts.append(f"{len(hs) - on} sem resposta")
        if new:
            parts.append(f"{new} novo(s)")
        self.status.setText(" · ".join(parts))
        sel = self.view.sel_ip
        if sel and self.side.host and self.side.host.ip == sel:
            h = self.win.scan_page.tree.hosts.get(sel)
            if h is not None and h is not self.side.host:
                self.side.set_host(h)

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()
        self._t.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t.stop()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar mapa", os.path.expanduser("~/mapa-da-rede.png"),
                                              "Imagem PNG (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        floating = self.view.ctl + [self.view.leg_b]
        for w in floating:
            w.hide()
        ok = self.view.grab().save(path)
        for w in floating:
            w.show()
        if ok:
            self.win.toast(f"Mapa salvo: {os.path.basename(path)}")
