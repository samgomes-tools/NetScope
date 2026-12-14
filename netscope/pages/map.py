"""Aba MAPA: desenho da rede com o roteador no centro e os aparelhos agrupados ao redor."""
import math
import os

from PySide6.QtCore import Qt, QPointF, QRectF, QTimer, Signal, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QPainterPath, QFontMetrics
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QSplitter, QFileDialog, QButtonGroup

from scopekit import theme, anim
from scopekit.ui import btn, label, vsep
from scopekit.theme import c as tc
from .. import icons, store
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
HUB_R = 165      # distância roteador -> grupo
RING0 = 330      # primeiro anel de aparelhos
RING_STEP = 100  # distância entre anéis
SPACING = 125    # espaço mínimo entre aparelhos no anel
TOP_GAP = math.radians(56)  # espaço livre em cima, para a internet


def host_group(h, mode):
    if mode == "vendor":
        v = (h.vendor or "").strip()
        return v.split()[0].strip(",.").capitalize() if v else "Fabricante desconhecido"
    return _KIND_GROUP.get(h.kind, "other")


def group_title(key, mode):
    return _GROUP_NAME.get(key, key) if mode == "type" else key


def host_state(h):
    if h.conflict:
        return "conflict"
    if not h.alive or getattr(h, "_gone", False):
        return "off"
    if h.is_new:
        return "new"
    if h.method == "ARP":
        return "arp"
    return "on"


def lat_color(h):
    st = host_state(h)
    if st == "off":
        return QColor(tc("#4f5a66"))
    if st == "conflict":
        return QColor(tc("#ff6b6b"))
    lat = h.latency
    if lat is None:
        return QColor(tc("#8f98a0"))
    return QColor(tc("#a4d007") if lat < 20 else tc("#ffcf6b") if lat < 100 else tc("#ff6b6b"))


def layout(hosts, mode="type"):
    """Calcula posições (coordenadas do mapa, roteador em 0,0).

    Retorna (gateway, {ip: QPointF}, [(chave, título, QPointF do grupo, [ips])]).
    Cada grupo ganha uma fatia do círculo proporcional ao seu tamanho; os aparelhos ficam em anéis
    dentro da fatia, quantos couberem em cada um.
    """
    gw = next((h for h in hosts if h.is_gateway), None)
    rest = [h for h in hosts if h is not gw]
    groups = {}
    for h in rest:
        groups.setdefault(host_group(h, mode), []).append(h)
    order = [g for g, _, _ in GROUPS] if mode == "type" else sorted(groups, key=lambda k: (-len(groups[k]), k))
    keys = [k for k in order if k in groups] + [k for k in groups if k not in order]
    for k in keys:
        groups[k].sort(key=lambda h: tuple(int(x) for x in h.ip.split(".")) if h.ip.count(".") == 3 else (999,))
    pos, out = {}, []
    if not keys:
        return gw, pos, out
    weights = [max(2.6, len(groups[k]) ** 0.85 + 1) for k in keys]
    total = sum(weights)
    span = 2 * math.pi - TOP_GAP
    a = -math.pi / 2 + TOP_GAP / 2
    for k, w in zip(keys, weights):
        width = span * w / total
        mid = a + width / 2
        hub = QPointF(HUB_R * 1.25 * math.cos(mid), HUB_R * math.sin(mid))
        devs = groups[k]
        # distribui em anéis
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
    return gw, pos, out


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
        self.hosts = []
        self.mode = "type"
        self.gw, self.pos, self.groups = None, {}, []
        self.manual = store.settings().get("map_pos", {})  # ip -> [x, y] arrastados pelo usuário
        self.scale, self.off = 1.0, QPointF(0, 0)
        self.sel_ip = None
        self.hover_ip = None
        self.query = ""
        self._drag = None
        self._sig = None
        self._appear = 1.0
        self._appear_anim = None
        self._zoom_anim = None

    # -------------------------------------------------------------- dados
    def set_hosts(self, hosts, force=False):
        sig = (self.mode, tuple((h.ip, h.kind, h.alive, h.is_gateway, round(h.latency or -1), h.is_new,
                                 bool(h.conflict), h.display_name, h.vendor) for h in hosts))
        if sig == self._sig and not force:
            return
        first = not self.hosts and hosts
        relayout = force or self._sig is None or sig[0] != self._sig[0] or \
            {x[0] for x in sig[1]} != {x[0] for x in self._sig[1]} or \
            [x[:2] + x[3:4] for x in sig[1]] != [x[:2] + x[3:4] for x in self._sig[1]]
        self._sig = sig
        self.hosts = hosts
        if relayout:
            self.gw, self.pos, self.groups = layout(hosts, self.mode)
            if force or not self.manual_view():
                self.fit(animate=not first and self.isVisible())
        if first:
            self._animate_in()
        self.update()

    def _animate_in(self):
        d = anim.duration(anim.VERYLONG)
        if d <= 0:
            return
        a = QVariantAnimation(self)
        a.setDuration(d)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.valueChanged.connect(lambda v: (setattr(self, "_appear", float(v)), self.update()))
        a.start(QVariantAnimation.DeleteWhenStopped)
        self._appear_anim = a

    def set_mode(self, mode):
        self.mode = mode
        self._user_moved = False
        self._sig = None
        self.set_hosts(self.hosts, force=True)

    def point(self, ip):
        m = self.manual.get(ip)
        if m:
            return QPointF(m[0], m[1])
        return self.pos.get(ip, QPointF(0, 0))

    def host(self, ip):
        return next((h for h in self.hosts if h.ip == ip), None)

    # -------------------------------------------------------------- vista
    def bounds(self):
        pts = [self.point(ip) for ip in self.pos] + [QPointF(0, -HUB_R * 1.3), QPointF(0, 0)]
        xs, ys = [p.x() for p in pts], [p.y() for p in pts]
        return QRectF(min(xs) - 120, min(ys) - 90, max(xs) - min(xs) + 240, max(ys) - min(ys) + 180)

    def fit(self, animate=True):
        b = self.bounds()
        if self.width() < 50 or b.width() <= 0:
            return
        s = min(self.width() / b.width(), self.height() / b.height(), 1.15)
        s = max(0.25, s)
        off = QPointF(self.width() / 2 - b.center().x() * s, self.height() / 2 - b.center().y() * s)
        self._animate_view(s, off, animate)

    def _animate_view(self, s, off, animate=True):
        d = anim.duration(anim.LONG) if animate else 0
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
        if self._zoom_anim is not None:
            self._zoom_anim.stop()
        self._zoom_anim = a
        a.start(QVariantAnimation.DeleteWhenStopped)

    def zoom(self, factor, center=None, animate=True):
        center = center or QPointF(self.width() / 2, self.height() / 2)
        s = max(0.2, min(3.0, self.scale * factor))
        world = (center - self.off) / self.scale
        self._animate_view(s, center - world * s, animate)

    def to_screen(self, p):
        return QPointF(p.x() * self.scale, p.y() * self.scale) + self.off

    def to_world(self, p):
        return (p - self.off) / self.scale

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self.manual_view():
            self.fit(animate=False)

    def manual_view(self):
        return getattr(self, "_user_moved", False)

    # -------------------------------------------------------------- pintura
    def paintEvent(self, _):
        P = theme.pal()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(P["panel"]))
        # grade de pontos (como as telas de diagrama do KDE)
        step = 26 * self.scale
        if step >= 10:
            p.setPen(QPen(QColor(theme.mix(P["panel"], P["text"], 0.09)), 1.6))
            x0 = self.off.x() % step
            y0 = self.off.y() % step
            y = y0
            while y < self.height():
                x = x0
                while x < self.width():
                    p.drawPoint(QPointF(x, y))
                    x += step
                y += step
        if not self.hosts:
            p.setPen(QColor(P["muted"]))
            p.setFont(QFont("Noto Sans", 11))
            p.drawText(self.rect(), Qt.AlignCenter, "Nenhum aparelho para mostrar.\nFaça uma varredura na aba Varredura.")
            p.end()
            return
        p.translate(self.off)
        p.scale(self.scale, self.scale)
        t = self._appear
        q = self.query.lower().strip()

        def match(h):
            if not q:
                return True
            return any(q in (s or "").lower() for s in (h.display_name, h.ip, h.mac, h.vendor, h.model))

        def lerp(pt):
            return pt * t if t < 1 else pt
        router = QPointF(0, 0)
        inet = QPointF(0, -HUB_R * 1.3)
        mon = getattr(self.win, "monitor", None)
        istate = (mon.inet if mon else {}) or {}
        icol = QColor(P["green"]) if istate.get("online") else QColor(P["error"]) if istate.get("online") is False \
            else QColor(P["muted"])
        p.setPen(QPen(icol, 2.4))
        p.drawLine(inet + QPointF(0, 22), router - QPointF(0, 34))
        # ligações
        for key, title, hub, ips in self.groups:
            hub_ = lerp(hub)
            p.setOpacity(1.0)
            p.setPen(QPen(QColor(theme.mix(P["panel"], P["accent"], 0.55)), 2.2))
            p.drawLine(router, hub_)
            for ip in ips:
                h = self.host(ip)
                if h is None:
                    continue
                pen = QPen(lat_color(h), 2.4 if ip in (self.sel_ip, self.hover_ip) else 1.7)
                if host_state(h) == "off":
                    pen.setStyle(Qt.DashLine)
                p.setOpacity(1.0 if match(h) else 0.18)
                p.setPen(pen)
                p.drawLine(hub_, lerp(self.point(ip)))
        p.setOpacity(1.0)
        # grupos
        f = QFont("Noto Sans", 9)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        fm = QFontMetrics(f)
        for key, title, hub, ips in self.groups:
            hub_ = lerp(hub)
            txt = f"{title}  {len(ips)}"
            w = fm.horizontalAdvance(txt) + 24
            r = QRectF(hub_.x() - w / 2, hub_.y() - 13, w, 26)
            p.setPen(QPen(QColor(P["accent"]), 1.3))
            p.setBrush(QColor(theme.mix(P["panel"], P["accent"], 0.22)))
            p.drawRoundedRect(r, 13, 13)
            p.setPen(QColor(P["title"]))
            p.drawText(r, Qt.AlignCenter, txt)
        # aparelhos
        for key, title, hub, ips in self.groups:
            for ip in ips:
                h = self.host(ip)
                if h is not None:
                    p.setOpacity(1.0 if match(h) else 0.22)
                    self._node(p, lerp(self.point(ip)), h, NODE)
        p.setOpacity(1.0)
        # internet e roteador por cima
        self._cloud(p, inet, icol, istate)
        if self.gw is not None:
            self._node(p, router, self.gw, 60, big=True)
        else:
            self._router_placeholder(p, router)
        p.end()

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
        p.drawText(QRectF(x + 34, y - 17, 260, 18), Qt.AlignLeft, "Internet")
        p.setFont(QFont("Noto Sans", 8))
        p.setPen(QColor(P["muted"]))
        sub = "online" if st.get("online") else "fora do ar" if st.get("online") is False else "não medida (monitor parado)"
        if st.get("online") and st.get("lat") is not None:
            sub += f" · {st['lat']:.0f} ms"
        p.drawText(QRectF(x + 34, y + 2, 260, 16), Qt.AlignLeft, sub)

    def _router_placeholder(self, p, pt):
        P = theme.pal()
        pm = icons.kind_pixmap("router", 60)
        p.setOpacity(0.5)
        p.drawPixmap(QPointF(pt.x() - 30, pt.y() - 30), pm)
        p.setOpacity(1)
        p.setPen(QColor(P["muted"]))
        p.setFont(QFont("Noto Sans", 9))
        p.drawText(QRectF(pt.x() - 100, pt.y() + 36, 200, 16), Qt.AlignHCenter, "Roteador (não encontrado)")

    def _node(self, p, pt, h, s, big=False):
        P = theme.pal()
        st = host_state(h)
        if h.ip == self.sel_ip or h.ip == self.hover_ip:
            sel = h.ip == self.sel_ip
            p.setPen(QPen(QColor(P["accent"]), 2.2 if sel else 1.2))
            p.setBrush(QColor(theme.mix(P["panel"], P["accent"], 0.22 if sel else 0.10)))
            p.drawRoundedRect(QRectF(pt.x() - s / 2 - 7, pt.y() - s / 2 - 7, s + 14, s + 14), 10, 10)
        pm = icons.kind_pixmap(h.kind, int(s))
        op = p.opacity()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(P["panel"]))  # fundo sólido: as ligações não aparecem através do ícone
        p.drawRoundedRect(QRectF(pt.x() - s / 2, pt.y() - s / 2, s, s), s * .16, s * .16)
        if st == "off":
            p.setOpacity(op * 0.45)
        p.drawPixmap(QPointF(pt.x() - s / 2, pt.y() - s / 2), pm)
        p.setOpacity(op)
        dc = {"on": tc("#a4d007"), "arp": tc("#ffcf6b"), "off": tc("#4f5a66"), "new": tc("#66c0f4"),
              "conflict": tc("#ff6b6b")}[st]
        p.setPen(QPen(QColor(P["panel"]), 2))
        p.setBrush(QColor(dc))
        p.drawEllipse(QPointF(pt.x() + s / 2 - 3, pt.y() - s / 2 + 3), 5.5, 5.5)
        f = QFont("Noto Sans", 10 if big else 9)
        f.setWeight(QFont.DemiBold if big else QFont.Medium)
        p.setFont(f)
        fm = QFontMetrics(f)
        nm = h.display_name if not (h.is_self and not h.name) else "Este computador"
        name = fm.elidedText(nm + ("  NOVO" if st == "new" else ""), Qt.ElideRight, 150)
        p.setPen(QColor(P["title"] if st != "off" else P["muted"]))
        y0 = pt.y() + s / 2 + 6
        p.drawText(QRectF(pt.x() - 90, y0, 180, 18), Qt.AlignHCenter, name)
        p.setFont(QFont("Noto Sans", 8))
        p.setPen(QColor(P["muted"]))
        lat = "sem resposta" if st == "off" else (f"{h.latency:.0f} ms" if h.latency is not None and h.latency >= 1
                                                   else "< 1 ms" if h.latency is not None else "responde")
        p.drawText(QRectF(pt.x() - 90, y0 + 17, 180, 14), Qt.AlignHCenter, f"{h.ip} · {lat}")

    # -------------------------------------------------------------- mouse
    def hit(self, pos):
        w = self.to_world(QPointF(pos))
        if self.gw is not None and (w - QPointF(0, 0)).manhattanLength() < 42:
            return self.gw.ip
        best, bd = None, 34
        for ip in self.pos:
            d = (self.point(ip) - w).manhattanLength()
            if d < bd:
                best, bd = ip, d
        return best

    def mousePressEvent(self, e):
        ip = self.hit(e.position())
        if e.button() == Qt.LeftButton:
            if ip:
                self.sel_ip = ip
                self.selected.emit(self.host(ip) or self.gw)
                self._drag = ("node", ip, e.position(), self.point(ip)) if ip in self.pos else None
            else:
                self._drag = ("pan", None, e.position(), QPointF(self.off))
                self.setCursor(Qt.ClosedHandCursor)
            self.update()
        elif e.button() == Qt.RightButton and ip:
            h = self.host(ip) or self.gw
            self.sel_ip = ip
            self.selected.emit(h)
            self.context.emit(h, e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._drag:
            kind, ip, start, orig = self._drag
            delta = e.position() - start
            if kind == "pan":
                self.off = orig + delta
                self._user_moved = True
            else:
                np_ = orig + delta / self.scale
                self.manual[ip] = [round(np_.x(), 1), round(np_.y(), 1)]
            self.update()
            return
        ip = self.hit(e.position())
        if ip != self.hover_ip:
            self.hover_ip = ip
            self.setCursor(Qt.PointingHandCursor if ip else Qt.OpenHandCursor)
            h = self.host(ip) if ip else None
            self.setToolTip(f"{h.display_name}\n{h.ip}" + (f"\n{h.vendor}" if h.vendor else "") if h else "")
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag[0] == "node":
            s = store.settings()
            s["map_pos"] = self.manual
            store.save_settings(s)
        self._drag = None
        self.setCursor(Qt.PointingHandCursor if self.hover_ip else Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, e):
        ip = self.hit(e.position())
        if ip:
            self.activated.emit(self.host(ip) or self.gw)

    def leaveEvent(self, e):
        self.hover_ip = None
        self.update()

    def wheelEvent(self, e):
        self._user_moved = True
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
        self.manual = {}
        s = store.settings()
        s.pop("map_pos", None)
        store.save_settings(s)
        self.reset_view()
        self.update()


class MapPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        tb = QWidget()
        tb.setObjectName("Toolbar")
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(14, 9, 14, 9)
        tl.setSpacing(8)
        self.modes = QButtonGroup(self)
        for i, (key, txt) in enumerate((("type", "Agrupar por tipo"), ("vendor", "Por fabricante"))):
            b = btn(txt, "chip")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, k=key: self.view.set_mode(k))
            self.modes.addButton(b)
            tl.addWidget(b)
        tl.addWidget(vsep())
        tl.addWidget(btn("⊕ Aproximar", "tool", lambda: self.view.zoom(1.25), tip="Aproximar (+)"))
        tl.addWidget(btn("⊖ Afastar", "tool", lambda: self.view.zoom(0.8), tip="Afastar (−)"))
        tl.addWidget(btn("⤢ Ajustar", "tool", lambda: self.view.reset_view(), tip="Mostrar o mapa inteiro (0)"))
        tl.addWidget(btn("↺ Reorganizar", "tool", lambda: self.view.reset_positions(),
                         tip="Desfaz as posições arrastadas e reorganiza o mapa"))
        tl.addWidget(vsep())
        tl.addWidget(btn("⇩ Exportar imagem", "tool", self.export))
        tl.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Destacar aparelho…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        tl.addWidget(self.search)
        lay.addWidget(tb)

        sp = QSplitter(Qt.Horizontal)
        sp.setHandleWidth(1)
        self.view = MapView(win)
        self.side = SidePanel(win.is_fav)
        sp.addWidget(self.view)
        sp.addWidget(self.side)
        sp.setStretchFactor(0, 1)
        sp.setCollapsible(0, False)
        lay.addWidget(sp, 1)

        st = QWidget()
        st.setObjectName("StatusBar")
        sl = QHBoxLayout(st)
        sl.setContentsMargins(14, 5, 14, 6)
        self.status = label("", muted=True, wrap=False)
        sl.addWidget(self.status, 1)
        sl.addWidget(label("arraste o fundo para mover · roda do mouse para zoom · arraste um aparelho para "
                           "reposicionar", muted=True, wrap=False))
        lay.addWidget(st)

        self.search.textChanged.connect(self._search)
        self.view.selected.connect(self.side.set_host)
        self.view.activated.connect(win.actions.default)
        self.view.context.connect(lambda h, pos: build_menu(self, h, win.is_fav, win.actions.do).exec(pos))
        self.side.action.connect(win.actions.do)

        self._t = QTimer(self)
        self._t.setInterval(1000)
        self._t.timeout.connect(self.refresh)

    def _search(self, t):
        self.view.query = t
        self.view.update()

    def hosts(self):
        return list(self.win.scan_page.tree.hosts.values())

    def refresh(self):
        hs = self.hosts()
        self.view.set_hosts(hs)
        on = sum(1 for h in hs if h.alive and not getattr(h, "_gone", False))
        off = sum(1 for h in hs if not h.alive or getattr(h, "_gone", False))
        new = sum(1 for h in hs if h.is_new)
        parts = [f"{len(hs)} aparelho(s)", f"{on} online"]
        if off:
            parts.append(f"{off} sem resposta")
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
        if self.view.grab().save(path):
            self.win.toast(f"Mapa salvo: {os.path.basename(path)}")
