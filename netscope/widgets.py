"""Lista de aparelhos e painel lateral de detalhes, usados nas abas Varredura, Favoritos e Histórico."""
import time

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QTimer
from PySide6.QtGui import QPainter, QFont, QFontMetrics, QColor, QPen, QIcon
from PySide6.QtWidgets import (QStyledItemDelegate, QStyle, QStyleOptionViewItem, QApplication, QTreeWidget, QTreeWidgetItem, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QScrollArea, QGridLayout, QHeaderView, QAbstractItemView, QLayout, QMenu, QFrame)

from . import status as sts
from scopekit import anim, theme
from scopekit.ui import btn, label, section, clear_layout, tx
from . import icons
from .scanner import sort_key
from scopekit.theme import c as tc, css

COLS = ["", "NOME", "IP", "FABRICANTE", "MAC", "LATÊNCIA", "SERVIÇOS", "COMENTÁRIO", "TIPO", "MODELO", "VISTO 1ª VEZ"]
C_STATUS, C_NAME, C_IP, C_VENDOR, C_MAC, C_LAT, C_SERV, C_COMMENT, C_KIND, C_MODEL, C_FIRST = range(11)
COL_TITLES = {C_STATUS: "Status", C_NAME: "Nome", C_IP: "IP", C_VENDOR: "Fabricante", C_MAC: "MAC", C_LAT: "Latência",
              C_SERV: "Serviços", C_COMMENT: "Comentário", C_KIND: "Tipo", C_MODEL: "Modelo", C_FIRST: "Visto pela 1ª vez"}
DEFAULT_HIDDEN = {C_KIND, C_FIRST, C_COMMENT}
FIXED_COLS = {C_STATUS, C_NAME}
ROLE_SORT = Qt.UserRole + 1


ROLE_PILLS = Qt.UserRole + 7
ROLE_STATE = Qt.UserRole + 8  # estado animado da bolinha (status.py)
PILL_COLORS = {"web": tc("#47bfff"), "remote": tc("#a4d007"), "files": tc("#c792ea"), "print": tc("#ffcf6b"), "media": tc("#ff8a65"),
               "other": tc("#8f98a0")}
_PILL_KIND = {"HTTP": "web", "HTTPS": "web", "Proxmox": "web", "Webmin": "web", "Plex": "media",
              "RDP": "remote", "VNC": "remote", "SSH": "remote", "Telnet": "remote",
              "SMB": "files", "FTP": "files", "NFS": "files", "AFP": "files",
              "Impressão": "print", "IPP": "print", "RTSP": "media", "UPnP": "media"}


def service_pills(h):
    names = []
    for p in h.port_list():
        n = h.ports[str(p)]["name"]
        if n == "NetBIOS" and h.has(445):
            continue
        if n not in names:
            names.append(n)
    return [(n, PILL_COLORS[_PILL_KIND.get(n, "other")]) for n in names]


def latency_color(lat):
    if lat is None:
        return None
    return tc("#a4d007") if lat < 20 else tc("#ffcf6b") if lat < 100 else tc("#ff6b6b")


class PillDelegate(QStyledItemDelegate):
    """Desenha os serviços como etiquetas coloridas."""

    def paint(self, p, opt, idx):
        st = idx.data(ROLE_STATE) if idx.column() == C_STATUS else None
        if st:  # bolinha de status com a animação do estado
            self.initStyleOption(opt, idx)
            opt.icon = QIcon()
            opt.features &= ~QStyleOptionViewItem.HasDecoration
            w = opt.widget
            (w.style() if w else QApplication.style()).drawControl(QStyle.CE_ItemViewItem, opt, p, w)
            r = opt.rect
            sel = bool(opt.state & QStyle.State_Selected)
            sts.paint_dot(p, QPointF(r.x() + min(r.width() / 2, 12), r.center().y() + 0.5), 4.2, st,
                          outline="#ffffff" if sel else None)
            return
        pills = idx.data(ROLE_PILLS)
        if not pills:
            return super().paint(p, opt, idx)
        self.initStyleOption(opt, idx)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.CE_ItemViewItem, opt, p, opt.widget)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(opt.font)
        f.setPointSizeF(max(7.5, f.pointSizeF() - 1.5))
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetrics(f)
        r = opt.rect
        x = r.x() + 4
        h = fm.height() + 4
        y = r.y() + (r.height() - h) / 2
        for i, (txt, col) in enumerate(pills):
            w = fm.horizontalAdvance(txt) + 12
            if x + w > r.right() - 2:
                rest = len(pills) - i
                more = f"+{rest}"
                p.setPen(QColor(tc("#8f98a0")))
                p.drawText(QRectF(x, y, fm.horizontalAdvance(more) + 6, h), Qt.AlignVCenter | Qt.AlignLeft, more)
                break
            c = QColor(col)
            bg = QColor(c)
            bg.setAlpha(38)
            bd = QColor(c)
            bd.setAlpha(110)
            p.setPen(QPen(bd, 1))
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(x, y, w, h), 3, 3)
            p.setPen(c.lighter(115))
            p.drawText(QRectF(x, y, w, h), Qt.AlignCenter, txt)
            x += w + 4
        p.restore()

    def sizeHint(self, opt, idx):
        sz = super().sizeHint(opt, idx)
        sz.setHeight(max(sz.height(), 28))
        return sz


class _Item(QTreeWidgetItem):
    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(col, ROLE_SORT), other.data(col, ROLE_SORT)
        if a is not None and b is not None:
            try:
                return a < b
            except TypeError:
                pass
        return (self.text(col) or "").lower() < (other.text(col) or "").lower()


def host_state(h):
    if not h.alive:
        return "off"
    if h.is_new:
        return "new"
    return "on" if h.method in ("ICMP", "Local") else "arp"


def state_text(h):
    if not h.alive:
        return "Sem resposta"
    if h.method == "Local":
        return "Este computador"
    if h.method == "ICMP":
        return "Online (responde ao ping)"
    if h.method == "ARP":
        return "Online (bloqueia ping)"
    return "Online (achado por porta TCP)"


class HostTree(QTreeWidget):
    hostSelected = Signal(object)
    contextRequested = Signal(object, object)  # host, posição global
    activated2 = Signal(object)

    def __init__(self, extra_col=None, tree_id=None):
        super().__init__()
        self.extra = extra_col
        self.tree_id = tree_id
        cols = COLS + ([extra_col] if extra_col else [])
        self.setColumnCount(len(cols))
        self.setHeaderLabels([tx(x) for x in cols])
        self.setRootIsDecorated(True)
        self.setAlternatingRowColors(True)
        self.setUniformRowHeights(True)
        self.setSortingEnabled(True)
        self.sortByColumn(C_IP, Qt.AscendingOrder)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setIndentation(16)
        hv = self.header()
        hv.setStretchLastSection(True)
        hv.setSectionResizeMode(QHeaderView.Interactive)
        hv.setSectionsMovable(True)
        hv.setContextMenuPolicy(Qt.CustomContextMenu)
        hv.customContextMenuRequested.connect(self._header_menu)
        self._default_layout()
        self._restore_columns()
        self._save_t = QTimer(self)
        self._save_t.setSingleShot(True)
        self._save_t.timeout.connect(self._save_columns)
        hv.sectionMoved.connect(lambda *_: self._save_t.start(800))
        hv.sectionResized.connect(lambda *_: self._save_t.start(800))
        self.setItemDelegate(PillDelegate(self))
        self.empty_text = ("Nenhum aparelho na lista", "")
        self.items = {}
        self.hosts = {}
        self._sig = {}
        self._states = {}
        # brilho na linha de um aparelho recém-encontrado ou que mudou de estado (some em FLASH_S segundos)
        self._flash = {}          # ip -> (início, cor)
        self._flash_t = QTimer(self)
        self._flash_t.setInterval(60)
        self._flash_t.timeout.connect(self._flash_tick)
        self.filter_fn = None
        self.search = ""
        self.itemSelectionChanged.connect(self._sel)
        self.customContextMenuRequested.connect(self._ctx)
        self.itemDoubleClicked.connect(lambda it, c: self.activated2.emit(self._host_of(it)) if self._host_of(it) else None)

    # ------------------------------------------------------------ colunas escolhíveis
    def _default_layout(self):
        hv = self.header()
        widths = {C_STATUS: 34, C_NAME: 200, C_IP: 108, C_VENDOR: 120, C_MAC: 140, C_LAT: 72, C_SERV: 190,
                  C_COMMENT: 160, C_KIND: 130, C_MODEL: 160, C_FIRST: 130}
        for c, w in widths.items():
            self.setColumnWidth(c, w)
            hv.setSectionHidden(c, c in DEFAULT_HIDDEN)
        # ordem visual padrão: status, nome, ip, fabricante, modelo, mac...
        for logical in range(self.columnCount()):
            hv.moveSection(hv.visualIndex(logical), logical)
        hv.moveSection(hv.visualIndex(C_MODEL), hv.visualIndex(C_VENDOR) + 1)
        if self.extra:
            hv.setSectionHidden(len(COLS), False)
            self.setColumnWidth(len(COLS), 190)
            hv.moveSection(hv.visualIndex(len(COLS)), hv.visualIndex(C_IP))

    def _restore_columns(self):
        if not self.tree_id:
            return
        from . import store
        st = store.settings().get("columns", {}).get(self.tree_id)
        if st:
            try:
                from PySide6.QtCore import QByteArray
                self.header().restoreState(QByteArray(bytes.fromhex(st)))
            except ValueError:
                pass
            for c in FIXED_COLS:
                self.header().setSectionHidden(c, False)

    def _save_columns(self):
        if not self.tree_id:
            return
        from . import store
        s = store.settings()
        s.setdefault("columns", {})[self.tree_id] = bytes(self.header().saveState()).hex()
        store.save_settings(s)

    def _header_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        hv = self.header()
        m = QMenu(self)
        t = m.addAction("Colunas visíveis")
        t.setEnabled(False)
        m.addSeparator()
        order = sorted(range(self.columnCount()), key=hv.visualIndex)
        for c in order:
            title = COL_TITLES.get(c) or (self.extra or "").capitalize()
            a = m.addAction(title)
            a.setCheckable(True)
            a.setChecked(not hv.isSectionHidden(c))
            a.setEnabled(c not in FIXED_COLS)
            a.toggled.connect(lambda on, cc=c: (hv.setSectionHidden(cc, not on),
                                                self.setColumnWidth(cc, max(80, self.columnWidth(cc))) if on else None,
                                                self._save_columns()))
        m.addSeparator()
        r = m.addAction("Restaurar colunas padrão")
        r.triggered.connect(lambda: (self._default_layout(), self._save_columns()))
        m.addSeparator()
        m.addAction("Dica: arraste o título de uma coluna para mudar a ordem").setEnabled(False)
        m.exec(hv.mapToGlobal(pos))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.topLevelItemCount() == 0 or not any(not it.isHidden() for it in self.items.values()):
            title, sub = self.empty_text
            if self.items:
                title, sub = "Nenhum aparelho com este filtro", "Escolha outro filtro ou limpe a busca."
            p = QPainter(self.viewport())
            r = self.viewport().rect()
            f = QFont(self.font())
            f.setPointSizeF(f.pointSizeF() + 3)
            p.setFont(f)
            p.setPen(QColor(tc("#8f98a0")))
            p.drawText(QRectF(r.x(), r.center().y() - 40, r.width(), 30), Qt.AlignCenter, title)
            f.setPointSizeF(f.pointSizeF() - 3)
            p.setFont(f)
            p.setPen(QColor(tc("#5f6b78")))
            p.drawText(QRectF(r.x() + 40, r.center().y() - 8, r.width() - 80, 40), Qt.AlignHCenter | Qt.TextWordWrap, sub)
            p.end()

    def _host_of(self, it):
        while it is not None and it.parent() is not None:
            it = it.parent()
        return self.hosts.get(it.data(0, Qt.UserRole)) if it else None

    def _sel(self):
        it = self.currentItem()
        h = self._host_of(it) if it else None
        self.hostSelected.emit(h)

    def _ctx(self, pos):
        it = self.itemAt(pos)
        h = self._host_of(it) if it else None
        if h:
            self.setCurrentItem(it)
            self.contextRequested.emit(h, self.viewport().mapToGlobal(pos))

    # ---------------------------------------------------------------- brilho nas linhas
    FLASH_S = 1.5

    def _start_flash(self, ip, col):
        if not anim.enabled() or not self.isVisible():
            return
        self._flash[ip] = (time.monotonic(), col)
        if not self._flash_t.isActive():
            self._flash_t.start()

    def _flash_tick(self):
        now = time.monotonic()
        for ip, (t0, _c) in list(self._flash.items()):
            if now - t0 > self.FLASH_S:
                del self._flash[ip]
            it = self.items.get(ip)
            if it is not None:
                r = self.visualItemRect(it)
                if r.isValid():
                    self.viewport().update(0, r.y(), self.viewport().width(), r.height())
        if not self._flash:
            self._flash_t.stop()

    def drawRow(self, p, opt, idx):
        super().drawRow(p, opt, idx)
        if self._flash:  # véu colorido por cima da linha, que vai sumindo
            f = self._flash.get(idx.siblingAtColumn(0).data(Qt.UserRole))
            if f is not None:
                k = 1.0 - (time.monotonic() - f[0]) / self.FLASH_S
                if k > 0:
                    c = QColor(f[1])
                    c.setAlphaF(0.30 * k * k)  # acende forte e apaga devagar
                    p.fillRect(0, opt.rect.y(), self.viewport().width(), opt.rect.height(), c)

    def clear_hosts(self):
        self._flash.clear()
        self.clear()
        self.items.clear()
        self.hosts.clear()
        self._sig.clear()
        self._states.clear()

    def current_host(self):
        it = self.currentItem()
        return self._host_of(it) if it else None

    def select_ip(self, ip):
        it = self.items.get(ip)
        if it:
            self.setCurrentItem(it)

    def update_host(self, h, extra_text=None, extra_color=None):
        self.hosts[h.ip] = h
        it = self.items.get(h.ip)
        new = it is None
        if new:
            it = _Item()
            it.setData(0, Qt.UserRole, h.ip)
        st = host_state(h)
        ast = sts.state(h)
        prev = self._states.get(h.ip)
        if new:
            self._start_flash(h.ip, QColor(theme.pal()["accent"]))
        elif prev is not None and prev != ast:
            self._start_flash(h.ip, sts.color(ast))
        it.setIcon(C_STATUS, icons.dot_icon(st))
        it.setData(C_STATUS, ROLE_STATE, ast)
        self._states[h.ip] = ast
        it.setData(C_STATUS, ROLE_SORT, {"new": 0, "on": 1, "arp": 2, "off": 3}[st])
        lat = sts.link_state(h)
        it.setToolTip(C_STATUS, state_text(h) + (" · NOVO" if h.is_new else "") +
                      (f"\n{sts.TEXT[lat].capitalize()}" if lat in (sts.SLOW, sts.LAG) else ""))
        if h.name:
            it.setText(C_NAME, h.name)
            it.setData(C_NAME, Qt.ForegroundRole, None)
        else:
            it.setText(C_NAME, "Este computador" if h.is_self else h.kind_text if h.alive else "")
        it.setIcon(C_NAME, icons.kind_icon(h.kind))
        it.setToolTip(C_NAME, h.kind_text + (f"\n{h.comment}" if h.comment else ""))
        it.setText(C_IP, h.ip)
        it.setData(C_IP, ROLE_SORT, sort_key(h.ip))
        it.setText(C_VENDOR, h.vendor)
        it.setText(C_MAC, h.mac.upper())
        it.setText(C_LAT, "" if h.latency is None else ("< 1 ms" if h.latency < 1 else f"{h.latency:.0f} ms"))
        it.setData(C_LAT, ROLE_SORT, 99999 if h.latency is None else h.latency)
        it.setText(C_SERV, h.services_text())
        it.setData(C_SERV, ROLE_PILLS, service_pills(h))
        it.setToolTip(C_SERV, h.services_text())
        it.setText(C_COMMENT, h.comment)
        it.setText(C_KIND, h.kind_text)
        it.setText(C_MODEL, h.model)
        it.setToolTip(C_MODEL, h.model)
        it.setText(C_FIRST, time.strftime("%d/%m/%Y %H:%M", time.localtime(h.first_seen)) if h.first_seen else "")
        it.setData(C_FIRST, ROLE_SORT, h.first_seen or 0)
        if h.conflict:
            it.setIcon(C_STATUS, icons.dot_icon("conflict"))
            it.setToolTip(C_STATUS, "CONFLITO DE IP: " + ", ".join(m.upper() for m in h.conflict))
        dim = not h.alive
        for c in range(self.columnCount()):
            if dim:
                it.setForeground(c, Qt.gray)
            elif c == C_LAT and latency_color(h.latency):
                it.setForeground(c, QColor(latency_color(h.latency)))
            elif c == C_NAME:
                it.setForeground(c, QColor(tc("#ff8a8a")) if h.conflict else
                                 QColor(tc("#ffffff")) if h.name or h.is_self else QColor(tc("#8f98a0")))
            else:
                it.setData(c, Qt.ForegroundRole, None)
        f = it.font(C_NAME)
        if f.bold() != h.is_new:
            f.setBold(h.is_new)
            it.setFont(C_NAME, f)
        if self.extra:
            it.setText(len(COLS), extra_text or "")
            if extra_color:
                it.setForeground(len(COLS), QColor(extra_color))
        sig = (tuple(sorted((p, v["info"]) for p, v in h.ports.items())), tuple(s["name"] for s in h.shares),
               h.shares_error)
        if self._sig.get(h.ip) != sig:
            self._sig[h.ip] = sig
            expanded = it.isExpanded()
            it.takeChildren()
            for p in h.port_list():
                v = h.ports[str(p)]
                c = _Item()
                c.setText(C_NAME, f"{v['name']}" + (f" — {v['info']}" if v["info"] else ""))
                c.setToolTip(C_NAME, c.text(C_NAME))
                c.setText(C_IP, f"porta {p}")
                c.setData(C_IP, ROLE_SORT, p)
                c.setForeground(C_NAME, Qt.lightGray)
                c.setForeground(C_IP, Qt.gray)
                c.setData(0, Qt.UserRole + 5, ("port", p))
                it.addChild(c)
            for s in h.shares:
                c = _Item()
                c.setText(C_NAME, f"\\\\{h.ip}\\{s['name']}" + (f" — {s['comment']}" if s["comment"] else ""))
                c.setText(C_IP, s["type"])
                c.setData(C_IP, ROLE_SORT, -1)
                c.setForeground(C_NAME, Qt.lightGray)
                c.setForeground(C_IP, Qt.gray)
                c.setData(0, Qt.UserRole + 5, ("share", s["name"]))
                it.addChild(c)
            it.setExpanded(expanded)
        if new:
            self.items[h.ip] = it
            self.addTopLevelItem(it)
        self._apply_filter_item(it, h)

    def remove_ip(self, ip):
        it = self.items.pop(ip, None)
        self.hosts.pop(ip, None)
        self._sig.pop(ip, None)
        self._states.pop(ip, None)
        if it:
            self.takeTopLevelItem(self.indexOfTopLevelItem(it))

    _KEEP = object()

    def set_filter(self, fn=_KEEP, search=None):
        if fn is not HostTree._KEEP:
            self.filter_fn = fn
        if search is not None:
            self.search = search.lower().strip()
        for ip, it in self.items.items():
            self._apply_filter_item(it, self.hosts[ip])

    def _apply_filter_item(self, it, h):
        ok = True
        if self.filter_fn and not self.filter_fn(h):
            ok = False
        if ok and self.search:
            hay = " ".join([h.ip, h.name, h.vendor, h.mac, h.comment, h.kind_text, h.services_text(),
                            h.workgroup]).lower()
            ok = self.search in hay
        it.setHidden(not ok)

    def visible_hosts(self):
        return [self.hosts[ip] for ip, it in self.items.items() if not it.isHidden()]

    def child_action(self):
        it = self.currentItem()
        if it and it.parent():
            return it.data(0, Qt.UserRole + 5)
        return None


# ===================================================================== painel lateral
def best_action(h):
    if h is None:
        return None, ""
    if h.web_url():
        return "web", "ABRIR PÁGINA WEB"
    if h.shares or h.has(445):
        return "shares", "ABRIR COMPARTILHAMENTOS"
    if h.has(22):
        return "ssh", "CONECTAR (SSH)"
    if not h.alive and h.mac:
        return "wol", "LIGAR (WAKE-ON-LAN)"
    return "ping", "PING CONTÍNUO"


ACTIONS = [  # chave, texto, condição
    ("web", "Página web", lambda h: bool(h.web_url())),
    ("panel", "Painel do aparelho", lambda h: bool(h.upnp.get("url")) and h.upnp.get("url") != h.web_url() + "/"),
    ("shares", "Compartilhamentos", lambda h: h.has(445, 139) or bool(h.shares)),
    ("ssh", "SSH", lambda h: h.has(22)),
    ("ftp", "FTP", lambda h: h.has(21)),
    ("ping", "Ping contínuo", lambda h: True),
    ("trace", "Traceroute", lambda h: not h.is_self),
    ("ports", "Varrer portas", lambda h: True),
    ("wol", "Ligar (Wake-on-LAN)", lambda h: bool(h.mac) and not h.is_self),
    ("shutdown", "Desligar / reiniciar", lambda h: h.has(445, 139) and not h.is_self),
    ("rename", "Renomear / comentar", lambda h: True),
    ("fav", "Favoritar", lambda h: True),
    ("copyip", "Copiar IP", lambda h: True),
    ("copymac", "Copiar MAC", lambda h: bool(h.mac)),
    ("rescan", "Atualizar este", lambda h: True),
]


class SidePanel(QScrollArea):
    action = Signal(str, object, object)  # chave, host, argumento

    def __init__(self, is_fav=None):
        super().__init__()
        self.setObjectName("Side")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(330)
        self.setMaximumWidth(430)
        self.is_fav = is_fav or (lambda h: False)
        w = QWidget()
        w.setObjectName("Side")
        self.lay = QVBoxLayout(w)
        self.lay.setContentsMargins(18, 18, 18, 18)
        self.lay.setSpacing(10)
        self.lay.setSizeConstraint(QLayout.SetMinimumSize)
        self.setWidget(w)
        self.host = None
        self.set_host(None)

    def set_host(self, h):
        self.host = h
        clear_layout(self.lay)
        if h is None:
            self.lay.addStretch(1)
            ic = QLabel()
            ic.setPixmap(icons.logo_pixmap(64))
            ic.setAlignment(Qt.AlignCenter)
            self.lay.addWidget(ic)
            t = label("Selecione um aparelho", muted=True)
            t.setAlignment(Qt.AlignCenter)
            self.lay.addWidget(t)
            t2 = label("Clique em um item da lista para ver detalhes, serviços e ações.", muted=True)
            t2.setAlignment(Qt.AlignCenter)
            self.lay.addWidget(t2)
            self.lay.addStretch(2)
            return
        # ---------------- cabeçalho
        top = QHBoxLayout()
        top.setSpacing(14)
        ic = QLabel()
        ic.setPixmap(icons.kind_pixmap(h.kind, 54))
        ic.setFixedSize(54, 54)
        top.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = label(h.display_name if not h.is_self or h.name else "Este computador", obj="SideTitle", sel=True)
        col.addWidget(t)
        sub = h.kind_text + (f" · {h.model}" if h.model and h.model.lower() not in (h.name or "").lower() else "")
        sl = label(sub, muted=True)
        col.addWidget(sl)
        stc = {"on": tc("#a4d007"), "new": tc("#66c0f4"), "arp": tc("#ffcf6b"), "off": tc("#8f98a0")}[host_state(h)]
        badge = css("  <span style='background:#1c2f44; color:#66c0f4; font-weight:700'>&nbsp;NOVO&nbsp;</span>") if h.is_new else ""
        st = QLabel(f"<span style='color:{stc}'>●&nbsp; {state_text(h)}</span>{badge}")
        st.setTextFormat(Qt.RichText)
        st.setWordWrap(True)
        t.setMinimumWidth(10)
        sl.setMinimumWidth(10)
        st.setMinimumWidth(10)
        col.addWidget(st)
        top.addLayout(col, 1)
        fav = self.is_fav(h)
        star = btn("★" if fav else "☆", "star", lambda: self.action.emit("fav", self.host, None),
                   tip="Remover dos favoritos" if fav else "Adicionar aos favoritos")
        star.setProperty("on", "true" if fav else "false")
        top.addWidget(star, 0, Qt.AlignTop)
        self.lay.addLayout(top)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        chips.addWidget(btn(h.ip, "copy", lambda: self.action.emit("copyip", self.host, None),
                            tip="Clique para copiar o IP"))
        if h.mac:
            chips.addWidget(btn(h.mac.upper(), "copy", lambda: self.action.emit("copymac", self.host, None),
                                tip="Clique para copiar o MAC"))
        if h.latency is not None:
            lc = latency_color(h.latency)
            lt = QLabel("< 1 ms" if h.latency < 1 else f"{h.latency:.0f} ms")
            lt.setStyleSheet(f"color:{lc}; font-weight:700;")
            chips.addWidget(lt)
        chips.addStretch(1)
        self.lay.addLayout(chips)

        if h.conflict:
            box = QWidget()
            box.setStyleSheet(css("background:#3a1c1c; border:1px solid #8f2424;"))
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            t1 = QLabel("⚠  CONFLITO DE IP")
            t1.setStyleSheet(css("color:#ff6b6b; font-weight:700; border:none; background:transparent;"))
            bl.addWidget(t1)
            from . import oui
            txt = f"{len(h.conflict)} aparelhos estão usando {h.ip} ao mesmo tempo:<br>" + "<br>".join(
                f"• {m.upper()} — {oui.vendor(m) or 'fabricante desconhecido'}" for m in h.conflict) + \
                "<br><br>Um deles vai perder a conexão de vez em quando. Mude o IP fixo de um dos aparelhos " \
                "ou reserve endereços diferentes no roteador."
            t2 = QLabel(txt)
            t2.setWordWrap(True)
            t2.setTextFormat(Qt.RichText)
            t2.setTextInteractionFlags(Qt.TextSelectableByMouse)
            t2.setStyleSheet(css("color:#ffb3b3; border:none; background:transparent;"))
            bl.addWidget(t2)
            self.lay.addWidget(box)

        # ---------------- ações: principal + 4 rápidas + menu
        key, text = best_action(h)
        self.lay.addWidget(btn(text, "big", lambda: self.action.emit(key, self.host, None)))
        avail = {k: (txt, cond) for k, txt, cond in ACTIONS if k != key and cond(h)}
        quick = [k for k in QUICK_ORDER if k in avail][:4]
        grid = QGridLayout()
        grid.setSpacing(6)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for n, k in enumerate(quick):
            b = btn(avail[k][0], "side", lambda _=False, kk=k: self.action.emit(kk, self.host, None), tip=avail[k][0])
            b.setMinimumWidth(10)
            grid.addWidget(b, n // 2, n % 2)
        self.lay.addLayout(grid)
        rest = [k for k, _, _ in ACTIONS if k in avail and k not in quick and k not in ("fav", "copyip", "copymac")]
        if rest:
            more = btn("Mais ações  ▾", "more")
            m = QMenu(more)
            for k in rest:
                a_ = m.addAction(avail[k][0])
                a_.triggered.connect(lambda _=False, kk=k: self.action.emit(kk, self.host, None))
                if k in ("trace", "ports", "shutdown"):
                    m.addSeparator()
            more.setMenu(m)
            self.lay.addWidget(more)

        # ---------------- disponibilidade (favoritos)
        if fav or h.ip in getattr(self, "force_uptime", ()):
            from . import db
            c = self._card("Disponibilidade")
            if db.get().has_samples(h.key()):
                from .charts import UptimeWidget
                c.addWidget(UptimeWidget(h.key(), getattr(self, "period", "24h")))
            else:
                c.addWidget(label("Medindo… o gráfico aparece após a primeira verificação (a cada minuto, "
                                  "enquanto o NetScope estiver aberto).", muted=True))

        # ---------------- tinta / toner
        sn, up = h.snmp or {}, h.upnp or {}
        sup = sn.get("supplies") or []
        if sup:
            c = self._card("Tinta / toner")
            from PySide6.QtWidgets import QProgressBar
            for su in sup:
                row = QHBoxLayout()
                nm = label(supply_name(su["name"]), wrap=False)
                nm.setMinimumWidth(105)
                row.addWidget(nm)
                if su["pct"] is not None:
                    pb = QProgressBar()
                    pb.setRange(0, 100)
                    pb.setValue(su["pct"])
                    if su["pct"] < 15:
                        pb.setProperty("level", "high")
                    row.addWidget(pb, 1)
                    v = label(f"{su['pct']}%", wrap=False)
                    v.setMinimumWidth(38)
                    v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    if su["pct"] < 15:
                        v.setStyleSheet(css("color:#ff6b6b; font-weight:700;"))
                    row.addWidget(v)
                else:
                    row.addWidget(label(su["state"] or "—", muted=True), 1)
                c.addLayout(row)
            low = [supply_name(su["name"]) for su in sup if su["pct"] is not None and su["pct"] < 15]
            if low:
                c.addWidget(label("Acabando: " + ", ".join(low), danger=True))

        # ---------------- detalhes
        descr = (sn.get("descr") or "").strip()
        rows = [("Fabricante", h.vendor), ("Modelo", h.model),
                ("Sistema", descr[:160] if descr and descr[:60] != h.model else ""),
                ("Local", sn.get("location")), ("Contato", sn.get("contact")),
                ("Nº de série", up.get("serial")),
                ("Páginas impressas", f"{sn['pages']:,}".replace(",", ".") if isinstance(sn.get("pages"), int) else ""),
                ("Ligado há", fmt_ticks(sn.get("uptime"))),
                ("Nome UPnP", up.get("friendly") if up.get("friendly") and up.get("friendly") != h.name else ""),
                ("Nome SNMP", sn.get("name") if sn.get("name") and sn.get("name") != h.name else ""),
                ("Nome NetBIOS", h.netbios), ("Grupo de trabalho", h.workgroup), ("Nome mDNS", h.mdns),
                ("Nome DNS", h.dns),
                ("Detectado por", {"ICMP": "Ping", "ARP": "ARP (não responde ping)", "TCP": "Porta TCP",
                                   "Local": "Interface local"}.get(h.method, h.method)),
                ("Visto pela 1ª vez", time.strftime("%d/%m/%Y %H:%M", time.localtime(h.first_seen)) if h.first_seen else ""),
                ("Comentário", h.comment)]
        if h.is_gateway:
            rows.insert(0, ("Função", "Gateway (saída para a internet)"))
        rows = [(k, v) for k, v in rows if v]
        if rows:
            c = self._card("Detalhes")
            g = QGridLayout()
            g.setHorizontalSpacing(12)
            g.setVerticalSpacing(5)
            g.setColumnStretch(1, 1)
            for r, (k, v) in enumerate(rows):
                g.addWidget(label(k, muted=True, wrap=False), r, 0, Qt.AlignTop)
                g.addWidget(label(str(v), sel=True), r, 1)
            c.addLayout(g)

        # ---------------- serviços
        if h.ports:
            c = self._card("Serviços")
            for p in h.port_list():
                v = h.ports[str(p)]
                row = QHBoxLayout()
                col_ = PILL_COLORS[_PILL_KIND.get(v["name"], "other")]
                nm = label(f"{v['name']}", wrap=False)
                nm.setStyleSheet(f"color: {col_}; font-weight: 700;")
                nm.setMinimumWidth(78)
                row.addWidget(nm, 0, Qt.AlignTop)
                row.addWidget(label(f"{p}" + (f" · {v['info']}" if v["info"] else ""), muted=True, sel=True), 1)
                c.addLayout(row)

        # ---------------- compartilhamentos
        if h.shares or h.shares_error:
            c = self._card("Compartilhamentos")
            for sh in h.shares:
                b = btn(f"{sh['name']}" + (f"  ·  {sh['comment']}" if sh["comment"] else ""), "side",
                        lambda _=False, nm=sh["name"]: self.action.emit("share", self.host, nm),
                        tip=f"Abrir \\\\{h.ip}\\{sh['name']} no gerenciador de arquivos")
                c.addWidget(b)
            if h.shares_error:
                c.addWidget(label("Não foi possível listar: " + h.shares_error, muted=True))
        self.lay.addStretch(1)

    def _card(self, title):
        w = QWidget()
        w.setObjectName("SideCard")
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 10, 12, 12)
        v.setSpacing(6)
        v.addWidget(section(title))
        self.lay.addWidget(w)
        return v


QUICK_ORDER = ["web", "panel", "shares", "ssh", "ftp", "ping", "ports", "rename", "wol", "trace"]


_SUP_WORDS = [("black", "Preto"), ("cyan", "Ciano"), ("magenta", "Magenta"), ("yellow", "Amarelo"),
              ("waste", "Resíduos"), ("maintenance", "Manutenção"), ("drum", "Cilindro"), ("fuser", "Fusor"),
              ("toner", "Toner"), ("ink", "Tinta")]


def supply_name(n):
    low = n.lower()
    color = next((pt for en, pt in _SUP_WORDS[:4] if en in low), "")
    kind = next((pt for en, pt in _SUP_WORDS[4:] if en in low), "")
    if color or kind:
        kind = kind or "Tinta"
        c = color.lower()
        if kind == "Tinta":
            c = {"preto": "preta", "amarelo": "amarela"}.get(c, c)
        return f"{kind} {c}".strip()
    return n


def fmt_ticks(t):
    if not isinstance(t, int) or t <= 0:
        return ""
    s = t // 100
    if s < 60:
        return "menos de 1 min"
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    return (f"{d} d " if d else "") + f"{h} h {s // 60:02d} min"


def build_menu(parent, h, is_fav, emit):
    m = QMenu(parent)
    key, text = best_action(h)
    a = m.addAction(text.capitalize())
    a.triggered.connect(lambda: emit(key, h, None))
    d = m.addAction("Detalhes do aparelho…")
    d.triggered.connect(lambda: emit("details", h, None))
    m.addSeparator()
    for k, txt, cond in ACTIONS:
        if k == key or not cond(h):
            continue
        if k == "fav":
            txt = "Remover dos favoritos" if is_fav(h) else "Adicionar aos favoritos"
        act = m.addAction(txt)
        act.triggered.connect(lambda _=False, kk=k: emit(kk, h, None))
        if k in ("ftp", "shutdown", "rename"):
            m.addSeparator()
    return m


def hline():
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setStyleSheet(css("color: #2a3f5a;"))
    return f
