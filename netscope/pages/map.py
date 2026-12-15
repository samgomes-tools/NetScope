"""Aba MAPA: desenho da rede com o roteador no centro (círculo) ou no topo (árvore), animado."""
import bisect
import math
import os

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, Signal, QVariantAnimation, QEasingCurve, QElapsedTimer
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QPainterPath, QFontMetrics, QPixmap, QBrush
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


class _Poly:
    """Linha poligonal com comprimentos pré-calculados (o tráfego anda nela a cada quadro sem recalcular nada)."""
    __slots__ = ("pts", "cum", "total", "path")

    def __init__(self, pts):
        self.pts = pts
        cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            cum.append(cum[-1] + math.hypot(b.x() - a.x(), b.y() - a.y()))
        self.cum = cum
        self.total = cum[-1] or 1.0
        path = QPainterPath(pts[0])
        for q in pts[1:]:
            path.lineTo(q)
        self.path = path

    def at(self, t):
        d = max(0.0, min(1.0, t)) * self.total
        i = min(max(bisect.bisect_right(self.cum, d) - 1, 0), len(self.pts) - 2)
        seg = self.cum[i + 1] - self.cum[i]
        f = (d - self.cum[i]) / seg if seg else 0.0
        return self.pts[i] + (self.pts[i + 1] - self.pts[i]) * f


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
        self._tick.setInterval(40)  # 25 quadros/s (8/s com a janela fora de foco; parado se minimizada)
        self._tick.timeout.connect(self._on_tick)
        self._frames = 0
        self._sig_ver = 0           # muda quando os aparelhos mudam
        self._geo_ver = 0           # muda quando um aparelho é arrastado
        self._geo, self._geo_key = [], None
        self._cache, self._cache_key = None, None
        self._labels = {}
        self._grid_brush, self._grid_key = None, None
        self.f_name, self.f_big, self.f_sub, self.f_group = (QFont("Noto Sans", 9), QFont("Noto Sans", 10),
                                                             QFont("Noto Sans", 8), QFont("Noto Sans", 9))
        self.f_name.setWeight(QFont.Medium)
        self.f_big.setWeight(QFont.DemiBold)
        self.f_group.setWeight(QFont.DemiBold)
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
        self._sig_ver += 1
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

    def _on_tick(self):
        if sts.skip_frame(self):
            return
        self.update()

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

    # -------------------------------------------------------------- pintura
    # O mapa é pintado em duas camadas:
    #  - FIXA (fundo, grade, ligações paradas, grupos, aparelhos sem animação e nomes): guardada numa imagem e refeita
    #    só quando algo muda (aparelhos, zoom, posição, busca, seleção);
    #  - VIVA (tráfego, símbolos de status, tremor, fantasma, órbitas, estrelinhas): pintada a cada quadro por cima.
    # Durante movimentos (reorganizar, zoom animado, arrastar) tudo é pintado direto, sem imagem intermediária.

    def _moving(self):
        za = self._zoom_anim
        return self._t < 1 or self._drag is not None or (
            za is not None and za.state() == QVariantAnimation.Running)

    def _geometry(self):
        key = None if self._moving() else (self._sig_ver, self.kind, self._geo_ver)
        if key is not None and key == self._geo_key:
            return self._geo
        groups = []
        for gi, (gk, title, _hub, ips) in enumerate(self.groups):
            hub = self.point("hub:" + gk)
            devs = []
            for di, ip in enumerate(ips):
                h = self.by_ip.get(ip)
                if h is not None:
                    devs.append((ip, h, _Poly(self._edge_dev(hub, self.point(ip))), di))
            groups.append((gi, gk, title, hub, _Poly(self._edge_main(hub)), devs))
        self._geo, self._geo_key = groups, key
        return groups

    def _match_fn(self):
        q = self.query.lower().strip()
        if not q:
            return lambda h: True
        return lambda h: any(q in (x or "").lower() for x in (h.display_name, h.ip, h.mac, h.vendor, h.model))

    def _is_live(self, h):
        """Aparelho pintado a cada quadro (ele inteiro se mexe): tremor, fantasma, conflito, seleção, mouse."""
        ls = sts.link_state(h)
        return (ls in (sts.LAG, sts.OFF) or bool(h.conflict) or h.ip == self.sel_ip
                or self.hover_amt.get(h.ip, 0.0) > 0.01 or self.appear(h.ip) < 1)

    def _inet(self, P):
        mon = getattr(self.win, "monitor", None)
        ist = (mon.inet if mon else {}) or {}
        icol = QColor(P["green"]) if ist.get("online") else QColor(P["error"]) if ist.get("online") is False \
            else QColor(P["muted"])
        return ist, icol

    def paintEvent(self, _):
        P = theme.pal()
        p = QPainter(self)
        if not self.hosts:
            p.fillRect(self.rect(), QColor(P["panel"]))
            self._grid(p, P)
            p.setPen(QColor(P["muted"]))
            p.setFont(QFont("Noto Sans", 11))
            p.drawText(self.rect(), Qt.AlignCenter, "Nenhum aparelho para mostrar.\nFaça uma varredura na aba Varredura.")
            p.end()
            return
        now = self._clock.elapsed() / 1000.0
        geo = self._geometry()
        ist, icol = self._inet(P)
        if self._moving():
            self._paint_base(p, P, geo, ist, icol)
        else:
            res = getattr(getattr(self.win, "conn_page", None), "last_result", None)
            key = (self.width(), self.height(), self.devicePixelRatioF(), round(self.off.x(), 2),
                   round(self.off.y(), 2), round(self.scale, 5), self._sig_ver, self._geo_ver, self.kind, self.query,
                   self.sel_ip, frozenset(k for k, v in self.hover_amt.items() if v > 0.01), theme.current(),
                   ist.get("online"), round(ist.get("lat") or -1), id(res))
            if key != self._cache_key or self._cache is None:
                dpr = self.devicePixelRatioF()
                pm = QPixmap(max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
                pm.setDevicePixelRatio(dpr)
                q = QPainter(pm)
                self._paint_base(q, P, geo, ist, icol)
                q.end()
                self._cache, self._cache_key = pm, key
            p.drawPixmap(0, 0, self._cache)
        self._paint_live(p, P, geo, ist, icol, now)
        if self.legend_on:
            self._legend(p, P)
        p.end()

    def _paint_base(self, p, P, geo, ist, icol):
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(P["panel"]))
        self._grid(p, P)
        p.save()
        p.translate(self.off)
        p.scale(self.scale, self.scale)
        match = self._match_fn()
        router = QPointF(0, 0)
        p.setPen(QPen(icol, 2.4))
        p.drawLine(self.inet + QPointF(0, 22), router - QPointF(0, 34))
        accent_line = QColor(theme.mix(P["panel"], P["accent"], 0.55))
        for gi, gk, title, hub, main, devs in geo:
            p.setOpacity(1.0)
            p.setPen(QPen(accent_line, 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(main.path)
            for ip, h, poly, di in devs:
                ls = sts.CONFLICT if h.conflict else sts.link_state(h)
                if ls in (sts.NOPING, sts.CONFLICT):
                    continue  # tracejado andando / piscando: camada viva
                p.setOpacity((1.0 if match(h) else 0.18) * min(1.0, self.appear(ip) + 0.05))
                self._link_stroke(p, poly, ls, 0.0, 2.6 if ip in (self.sel_ip, self.hover_ip) else 1.7)
        p.setOpacity(1.0)
        fm = QFontMetrics(self.f_group)
        p.setFont(self.f_group)
        for gi, gk, title, hub, main, devs in geo:
            txt = f"{title}  {len(devs)}"
            w = fm.horizontalAdvance(txt) + 24
            r = QRectF(hub.x() - w / 2, hub.y() - 13, w, 26)
            p.setOpacity(min(1.0, self.appear("hub:" + gk)))
            p.setPen(QPen(QColor(P["accent"]), 1.3))
            p.setBrush(QColor(theme.mix(P["panel"], P["accent"], 0.22)))
            p.drawRoundedRect(r, 13, 13)
            p.setPen(QColor(P["title"]))
            p.drawText(r, Qt.AlignCenter, txt)
        p.setOpacity(1.0)
        for gi, gk, title, hub, main, devs in geo:
            for ip, h, poly, di in devs:
                if not self._is_live(h):
                    self._node_static(p, self.point(ip), h, NODE, False, 1.0 if match(h) else 0.22)
        self._cloud(p, self.inet, icol, ist)
        if self.gw is None:
            self._router_placeholder(p, router)
        elif not self._is_live(self.gw):
            self._node_static(p, router, self.gw, 60, True, 1.0)
        p.restore()

    def _paint_live(self, p, P, geo, ist, icol, now):
        animated = anim.enabled()
        t = now if animated else 0.35
        p.setRenderHint(QPainter.Antialiasing)
        p.save()
        p.translate(self.off)
        p.scale(self.scale, self.scale)
        match = self._match_fn()
        router = QPointF(0, 0)
        settled = self._t >= 1
        if animated:  # pulso de radar saindo do roteador
            for k in range(2):
                ph = (now / 2.6 + k / 2) % 1.0
                c = QColor(P["accent"])
                c.setAlphaF(0.22 * (1 - ph))
                p.setPen(QPen(c, 2))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(router, 36 + ph * 150, 36 + ph * 150)
        flows = []
        if ist.get("online"):
            flows.append((_Poly([router - QPointF(0, 34), self.inet + QPointF(0, 22)]), icol, 1.4, 0.3))
        for gi, gk, title, hub, main, devs in geo:
            any_on = False
            for ip, h, poly, di in devs:
                ls = sts.CONFLICT if h.conflict else sts.link_state(h)
                m = match(h)
                op = (1.0 if m else 0.18) * min(1.0, self.appear(ip) + 0.05)
                p.setOpacity(op)
                if ls in (sts.NOPING, sts.CONFLICT):
                    self._link_stroke(p, poly, ls, t, 2.6 if ip in (self.sel_ip, self.hover_ip) else 1.7)
                if animated and settled and m:
                    self._link_fx(p, poly, ls, t, (di * 0.37) % 1)
                if ls not in (sts.OFF, sts.NOPING) and m:
                    any_on = True
            if any_on:
                flows.append((main, QColor(P["accent"]), 1.6, gi * 0.21 % 1))
        p.setOpacity(1.0)
        if animated and settled:  # tráfego nas ligações principais (roteador -> grupo) e da internet
            p.setPen(Qt.NoPen)
            for poly, col, slow, seed in flows:
                for k in range(2):
                    ph = (now / (1.8 * slow) + k / 2 + seed) % 1.0
                    c = QColor(col)
                    c.setAlphaF(0.9 * math.sin(math.pi * ph))
                    p.setBrush(c)
                    p.drawEllipse(poly.at(ph), 2.6, 2.6)
        # aparelhos: os "vivos" inteiros; nos fixos, só os efeitos por cima (anel, órbita, estrelas, símbolo)
        nodes = [(ip, h, NODE, False) for _g, _k, _t, _h, _m, devs in geo for ip, h, _poly, _d in devs]
        if self.gw is not None:
            nodes.append((self.gw.ip, self.gw, 60, True))
        for ip, h, size, big in nodes:
            pt = router if big else self.point(ip)
            op = 1.0 if (big or match(h)) else 0.22
            if self._is_live(h):
                self._node_live(p, pt, h, size, big, t, 1.0 if big else self.appear(ip), op)
            else:
                p.save()
                p.setOpacity(op)
                p.translate(pt)
                self._fx(p, size, h, t)
                self._badge(p, size, h, t)
                p.restore()
        p.restore()

    def _grid(self, p, P):
        """Grade de pontos como textura (um quadradinho repetido): muito mais leve que pintar ponto a ponto."""
        step = 26 * self.scale
        if step < 10:
            return
        n = max(10, int(round(step)))
        key = (n, P["panel"], self.devicePixelRatioF())
        if self._grid_key != key:
            dpr = self.devicePixelRatioF()
            tile = QPixmap(int(n * dpr), int(n * dpr))
            tile.setDevicePixelRatio(dpr)
            tile.fill(QColor(P["panel"]))
            q = QPainter(tile)
            q.setRenderHint(QPainter.Antialiasing)
            q.setPen(Qt.NoPen)
            q.setBrush(QColor(theme.mix(P["panel"], P["text"], 0.13)))
            q.drawEllipse(QPointF(n / 2, n / 2), 0.9, 0.9)
            q.end()
            self._grid_brush, self._grid_key = QBrush(tile), key
        p.save()
        p.setBrushOrigin(QPointF(self.off.x() % n - n / 2, self.off.y() % n - n / 2))
        p.fillRect(self.rect(), self._grid_brush)
        p.restore()

    @staticmethod
    def _link_stroke(p, poly, ls, t, width):
        """Traço da ligação: contínuo (ok, médio, alto), tracejado andando (não pinga), tracejado parado (sem
        resposta) ou piscando (conflito)."""
        col = sts.color(ls)
        p.setBrush(Qt.NoBrush)
        pen = QPen(col, width, Qt.SolidLine, Qt.RoundCap)
        if ls == sts.NOPING:
            pen.setDashPattern([3, 3])
            pen.setDashOffset(-(t * 9) % 6)
        elif ls == sts.OFF:
            pen.setDashPattern([4, 4])
            c = QColor(col)
            c.setAlphaF(0.7)
            pen.setColor(c)
        elif ls == sts.CONFLICT and (t % 0.8) >= 0.5:
            c = QColor(col)
            c.setAlphaF(0.3)
            pen.setColor(c)
        p.setPen(pen)
        p.drawPath(poly.path)

    @staticmethod
    def _link_fx(p, poly, ls, t, seed=0.0):
        """Movimento na ligação, diferente para cada estado:
        ok: dois pacotes rápidos · médio: um pacote lento com rastro · alto: pacote grande que trava e anda, com
        brilho vermelho a cada tranco · não pinga: (só o tracejado andando) · sem resposta: pacote que some no
        meio do caminho e vira um xis · conflito: dois pacotes que se chocam no meio."""
        col = sts.color(ls)

        def dot(ph, alpha, r=2.6, c=col):
            cc = QColor(c)
            cc.setAlphaF(max(0.0, min(1.0, alpha)))
            p.setBrush(cc)
            p.drawEllipse(poly.at(ph), r, r)

        if ls == sts.LAG:
            ph = (t + seed) % 1.2
            if ph < 0.45:  # brilho no tranco
                g = QColor(col)
                g.setAlphaF(0.35 * (1 - ph / 0.45))
                p.setPen(QPen(g, 7, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                p.drawPath(poly.path)
        p.setPen(Qt.NoPen)
        if ls == sts.OK:
            for k in range(2):
                ph = (t / 1.4 + k / 2 + seed) % 1.0
                dot(ph, 0.95 * math.sin(math.pi * ph))
        elif ls == sts.SLOW:
            ph = (t / 3.4 + seed) % 1.0
            for k in range(5):  # rastro
                q = ph - k * 0.03
                if q > 0:
                    dot(q, (0.95 - k * 0.19) * math.sin(math.pi * ph), 3.0 - k * 0.42)
        elif ls == sts.LAG:
            u = (t / 4.8 + seed) % 1.0 * 4  # 4 trancos: anda rápido, fica parado
            i, f = int(u), u - int(u)
            mv = min(1.0, f / 0.3)
            ph = (i + (1 - (1 - mv) ** 3)) / 4
            dot(ph, 0.95 * math.sin(math.pi * max(0.03, min(0.97, ph))), 3.6)
        elif ls == sts.OFF:  # pacote que sai do grupo e se perde no meio do caminho
            ph = (t / 3.0 + seed) % 1.0
            if ph < 0.55:
                dot(ph, 0.85 * (1 - ph / 0.55), 2.6)
            elif ph < 0.95:
                k = (ph - 0.55) / 0.4
                c = poly.at(0.55)
                xc = QColor(col).lighter(140)
                xc.setAlphaF(0.9 * (1 - k))
                p.setPen(QPen(xc, 1.7, Qt.SolidLine, Qt.RoundCap))
                e = 3 + 2 * k
                p.drawLine(c + QPointF(-e, -e), c + QPointF(e, e))
                p.drawLine(c + QPointF(-e, e), c + QPointF(e, -e))
                p.setPen(Qt.NoPen)
        elif ls == sts.CONFLICT:  # dois pacotes, um de cada ponta, que se chocam no meio
            ph = (t / 1.6 + seed) % 1.0
            if ph < 0.5:
                q = ph
                dot(q, 0.95, 2.8)
                dot(1 - q, 0.95, 2.8)
            elif ph < 0.75:
                k = (ph - 0.5) / 0.25
                c = QColor(col)
                c.setAlphaF(0.8 * (1 - k))
                p.setBrush(c)
                p.drawEllipse(poly.at(0.5), 3 + 9 * k, 3 + 9 * k)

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
        p.setRenderHint(QPainter.Antialiasing)
        bg = QColor(P["bg"])
        bg.setAlphaF(0.92)
        p.setPen(QPen(QColor(P["border"]), 1))
        p.setBrush(bg)
        p.drawRoundedRect(r, 8, 8)
        f2 = QFont(self.f_sub)
        f2.setWeight(QFont.DemiBold)
        p.setFont(f2)
        p.setPen(QColor(P["title"]))
        p.drawText(QRectF(r.x() + 12, r.y() + 7, r.width(), 14), Qt.AlignLeft, "Legenda")
        p.setFont(self.f_sub)
        for i, st in enumerate(self.LEGEND):
            x = r.x() + 12 + (i % cols) * 190
            y = r.y() + 33 + (i // cols) * 19
            if st != sts.NEW:
                poly = _Poly([QPointF(x, y), QPointF(x + 24, y)])
                self._link_stroke(p, poly, st, t, 2.0)
                if anim.enabled():
                    self._link_fx(p, poly, st, t, 0.1 * i)
            sts.paint_dot(p, QPointF(x + 33, y), 4.0, st, t)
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
        p.setFont(self.f_big)
        p.setPen(QColor(P["title"]))
        res = getattr(getattr(self.win, "conn_page", None), "last_result", None)
        prov = ((res or {}).get("provider") or {}).get("name") if isinstance(res, dict) else None
        p.drawText(QRectF(x + 34, y - 17, 320, 18), Qt.AlignLeft, "Internet" + (f" · {prov}" if prov else ""))
        p.setFont(self.f_sub)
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
        p.setFont(self.f_name)
        p.drawText(QRectF(pt.x() - 100, pt.y() + 36, 200, 16), Qt.AlignHCenter, "Roteador (não encontrado)")

    # ---------------------------------------------------------------- aparelhos
    def _node_static(self, p, pt, h, s, big, op):
        p.save()
        p.setOpacity(op)
        p.translate(pt)
        self._body(p, s, h, sts.link_state(h), 0.35)
        self._label(p, s, h, big)
        p.restore()

    def _node_live(self, p, pt, h, s, big, t, grow, op):
        P = theme.pal()
        hov = self.hover_amt.get(h.ip, 0.0)
        k = grow * (1 + 0.12 * hov)
        if k <= 0.02:
            return
        animated = anim.enabled()
        ls = sts.link_state(h)
        p.save()
        p.setOpacity(op)
        p.translate(pt)
        p.scale(k, k)
        sel = h.ip == self.sel_ip
        if sel or hov > 0.01:
            p.setPen(QPen(QColor(P["accent"]), 2.2 if sel else 1.2))
            p.setBrush(QColor(theme.mix(P["panel"], P["accent"], 0.22 if sel else 0.10 * hov)))
            p.drawRoundedRect(QRectF(-s / 2 - 7, -s / 2 - 7, s + 14, s + 14), 10, 10)
            if sel and animated:  # anel pulsando em volta do selecionado
                ph = (t / 1.6) % 1.0
                c = QColor(P["accent"])
                c.setAlphaF(0.5 * (1 - ph))
                p.setPen(QPen(c, 2))
                p.setBrush(Qt.NoBrush)
                e = 7 + ph * 12
                p.drawRoundedRect(QRectF(-s / 2 - e, -s / 2 - e, s + 2 * e, s + 2 * e), 10 + ph * 6, 10 + ph * 6)
        if ls == sts.LAG and not h.conflict:  # ping alto: o aparelho treme em rajadas
            p.translate(2.6 * sts.shake(t), 0)
        self._body(p, s, h, ls, t, live=True)
        self._fx(p, s, h, t)
        self._badge(p, s, h, t)
        self._label(p, s, h, big)
        p.restore()

    def _body(self, p, s, h, ls, t, live=False):
        """Fundo e ícone do aparelho (com moldura de alerta, fantasma ou 'divisão' quando for o caso)."""
        P = theme.pal()
        op = p.opacity()
        if live and h.conflict:  # conflito: duas cópias do aparelho se afastando e voltando
            col = sts.color(sts.CONFLICT)
            p.setPen(QPen(col, 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(-s / 2 - 5, -s / 2 - 5, s + 10, s + 10), 9, 9)
            dx = 7 * math.sin(2 * math.pi * t / 1.4)
            pm = icons.kind_pixmap(h.kind, int(s))
            p.setOpacity(op * 0.45)
            p.drawPixmap(QPointF(-s / 2 - dx, -s / 2), pm)
            p.drawPixmap(QPointF(-s / 2 + dx, -s / 2), pm)
            p.setOpacity(op)
        elif live and ls == sts.LAG:  # ping alto: moldura vermelha que acende a cada rajada de tremor
            g = sts.color(ls)
            g.setAlphaF(0.3 + 0.7 * max(0.0, 1 - (t % 1.2) / 0.5))
            p.setPen(QPen(g, 2.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(-s / 2 - 5, -s / 2 - 5, s + 10, s + 10), 9, 9)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P["panel"]))  # fundo sólido: as ligações não aparecem através do ícone
        p.drawRoundedRect(QRectF(-s / 2, -s / 2, s, s), s * .16, s * .16)
        if live and h.conflict:
            p.setOpacity(op * 0.85)
        elif ls == sts.OFF:  # sem resposta: ícone fantasma, some e volta devagar
            kk = 0.5 - 0.5 * math.cos(2 * math.pi * t / 3.2)
            p.setOpacity(op * (0.22 + 0.3 * kk))
        p.drawPixmap(QPointF(-s / 2, -s / 2), icons.kind_pixmap(h.kind, int(s)))
        p.setOpacity(op)

    def _fx(self, p, s, h, t):
        """Efeitos em volta do aparelho (não cobrem o ícone)."""
        ls = sts.link_state(h)
        if h.conflict:
            pass
        elif ls == sts.SLOW:  # ping médio: anel laranja respirando
            kk = 0.5 - 0.5 * math.cos(2 * math.pi * t / 2.0)
            g = sts.color(ls)
            g.setAlphaF(0.2 + 0.6 * kk)
            p.setPen(QPen(g, 2.0))
            p.setBrush(Qt.NoBrush)
            e = 3 + 6 * kk
            p.drawRoundedRect(QRectF(-s / 2 - e, -s / 2 - e, s + 2 * e, s + 2 * e), 8 + e, 8 + e)
        elif ls == sts.NOPING:  # não pinga: órbita tracejada girando
            pen = QPen(sts.color(ls), 1.9, Qt.SolidLine, Qt.RoundCap)
            pen.setDashPattern([2.5, 3.5])
            pen.setDashOffset(-(t * 6) % 6)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(0, 0), s * 0.8, s * 0.8)
        if h.is_new:  # novo: estrelinhas piscando em volta
            col = sts.color(sts.NEW)
            for (x, y), ph in (((-s / 2 - 6, -s / 2 - 6), 0.0), ((-s / 2 - 10, s * 0.12), 0.33),
                               ((s * 0.05, -s / 2 - 11), 0.66)):
                sts.sparkle(p, QPointF(x, y), 4.2, col, t, ph)

    def _badge(self, p, s, h, t):
        P = theme.pal()
        corner = QPointF(s / 2 - 3, -s / 2 + 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P["panel"]))
        p.drawEllipse(corner, 7.5, 7.5)
        sts.paint_dot(p, corner, 5.0, sts.state(h), t)

    def _label(self, p, s, h, big):
        """Nome e IP do aparelho, de uma imagem guardada (texto é o mais caro de pintar)."""
        right = self.kind == "tree" and not big
        if self._moving():  # zoom/posição mudando a cada quadro: imagem guardada não serviria
            self._label_draw(p, h, big, right, False, s)
            return
        pm = self._label_pm(h, big, right)
        if right:
            p.drawPixmap(QPointF(s / 2 + 10, -19), pm)
        else:
            p.drawPixmap(QPointF(-pm.width() / pm.devicePixelRatio() / 2, s / 2 + 6), pm)

    def _label_text(self, h, big, right):
        ls = sts.link_state(h)
        nm = h.display_name if not (h.is_self and not h.name) else "Este computador"
        lat = "sem resposta" if ls == sts.OFF else "não pinga" if ls == sts.NOPING else (
            f"{h.latency:.0f} ms" if h.latency is not None and h.latency >= 1
            else "< 1 ms" if h.latency is not None else "responde")
        fn = self.f_big if big else self.f_name
        name = QFontMetrics(fn).elidedText(nm + ("  NOVO" if h.is_new else ""), Qt.ElideRight, 165 if right else 150)
        return name, f"{h.ip} · {lat}", ls == sts.OFF, fn

    def _label_draw(self, q, h, big, right, local, s=NODE):
        """Pinta nome e IP. local=True: na origem de uma imagem; False: na posição certa em volta do aparelho."""
        P = theme.pal()
        name, sub, off, fn = self._label_text(h, big, right)
        if right:
            W, H = 178, 36
        else:
            W, H = max(QFontMetrics(fn).horizontalAdvance(name), QFontMetrics(self.f_sub).horizontalAdvance(sub)) + 12, 34
        if not local:
            q.save()
            q.translate(QPointF(s / 2 + 10, -19) if right else QPointF(-W / 2, s / 2 + 6))
        if right:
            q.setFont(fn)
            q.setPen(QColor(P["title"] if not off else P["muted"]))
            q.drawText(QRectF(0, 0, W, 18), Qt.AlignLeft | Qt.AlignBottom, name)
            q.setFont(self.f_sub)
            q.setPen(QColor(P["muted"]))
            q.drawText(QRectF(0, 20, W, 16), Qt.AlignLeft, sub)
        else:
            halo = QColor(P["panel"])
            halo.setAlphaF(0.82)  # fundo discreto: as ligações não riscam o nome
            q.setPen(Qt.NoPen)
            q.setBrush(halo)
            q.drawRoundedRect(QRectF(0, 1, W, 32), 5, 5)
            q.setFont(fn)
            q.setPen(QColor(P["title"] if not off else P["muted"]))
            q.drawText(QRectF(0, 0, W, 18), Qt.AlignHCenter, name)
            q.setFont(self.f_sub)
            q.setPen(QColor(P["muted"]))
            q.drawText(QRectF(0, 17, W, 14), Qt.AlignHCenter, sub)
        if not local:
            q.restore()
        return W, H

    def _label_pm(self, h, big, right):
        # resolução exata para o zoom atual: a imagem cai pixel a pixel na tela, sem borrar
        dpr = max(0.3, round(self.devicePixelRatioF() * self.scale, 3))
        name, sub, off, fn = self._label_text(h, big, right)
        key = (name, sub, big, right, off, dpr, theme.current())
        pm = self._labels.get(key)
        if pm is not None:
            return pm
        if len(self._labels) > 1500:
            self._labels.clear()
        if right:
            W, H = 178, 36
        else:
            W, H = max(QFontMetrics(fn).horizontalAdvance(name), QFontMetrics(self.f_sub).horizontalAdvance(sub)) + 12, 34
        pm = QPixmap(max(1, math.ceil(W * dpr)), max(1, math.ceil(H * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.TextAntialiasing)
        self._label_draw(q, h, big, right, True)
        q.end()
        self._labels[key] = pm
        return pm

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
        self._geo_ver += 1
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
