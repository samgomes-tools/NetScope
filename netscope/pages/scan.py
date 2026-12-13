"""Aba VARREDURA."""
import copy
import time

from PySide6.QtCore import Qt, QObject, Signal, QTimer
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QSplitter, QProgressBar, QComboBox,
                               QMenu, QLabel)

from scopekit.ui import btn, label, vsep, message, repolish
from scopekit.theme import css
from .. import net, store, scanner
from ..dialogs import OptionsDialog
from ..widgets import HostTree, SidePanel, build_menu

def make_filters(is_fav):
    """(chave, texto da etiqueta, função). 'gone' (sumiram) precisa ser o último."""
    return [("all", "Todos", lambda h: True),
            ("fav", "★ Favoritos", is_fav),
            ("new", "Novos", lambda h: h.is_new),
            ("remote", "Acesso remoto", lambda h: h.has(3389, 5900, 22)),
            ("web", "Web", lambda h: bool(h.web_url())),
            ("shares", "Compartilhamentos", lambda h: bool(h.shares) or h.has(445)),
            ("print", "Impressoras e câmeras", lambda h: h.kind in ("printer", "camera")),
            ("conflict", "Conflitos de IP", lambda h: bool(h.conflict)),
            ("gone", "Sumiram", lambda h: not h.alive and getattr(h, "_gone", False))]


class Bridge(QObject):
    host = Signal(object)
    progress = Signal(float, str)
    done = Signal(dict)
    log = Signal(str)


class ScanPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.scan = None
        self.range_used = ""
        self.mini = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.warn = QWidget()
        self.warn.setObjectName("Warnbar")
        wl = QHBoxLayout(self.warn)
        wl.setContentsMargins(16, 6, 12, 6)
        self.warn_text = QLabel()
        wl.addWidget(self.warn_text, 1)
        wl.addWidget(btn("VER DIAGNÓSTICO", "green", lambda: win.go("diag")))
        self.warn.hide()
        lay.addWidget(self.warn)

        tb = QWidget()
        tb.setObjectName("Toolbar")
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(14, 9, 14, 9)
        tl.setSpacing(8)
        self.nets = btn("Redes ▾", "tool", tip="Escolher uma das redes deste computador")
        self.nets.clicked.connect(self._nets_menu)
        tl.addWidget(self.nets)
        self.range = QLineEdit()
        self.range.setPlaceholderText("ex.: 192.168.0.1-254, 10.0.0.0/24, 192.168.1.10")
        self.range.setMinimumWidth(300)
        self.range.returnPressed.connect(self.toggle)
        tl.addWidget(self.range, 2)
        self.go_b = btn("▶  VARRER", "green", self.toggle)
        self.go_b.setMinimumWidth(130)
        tl.addWidget(self.go_b)
        tl.addWidget(vsep())
        tl.addWidget(btn("⚙ Opções", "tool", self.options))
        tl.addWidget(btn("⇩ Exportar", "tool", lambda: win.export_hosts(self.tree.visible_hosts(), "varredura")))
        tl.addWidget(btn("Wake-on-LAN", "tool", lambda: win.actions.manual_wol()))
        tl.addWidget(vsep())
        self.filters = make_filters(lambda h: win.is_fav(h))
        self.filter = QComboBox()
        for _, t, _ in self.filters:
            self.filter.addItem(t)
        self.filter.currentIndexChanged.connect(self._filter)
        self.filter.hide()  # os filtros agora são as etiquetas abaixo da barra de ferramentas
        tl.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar nome, IP, MAC, fabricante…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda t: self.tree.set_filter(search=t))
        tl.addWidget(self.search, 1)
        lay.addWidget(tb)

        chipbar = QWidget()
        cl = QHBoxLayout(chipbar)
        cl.setContentsMargins(14, 8, 14, 8)
        cl.setSpacing(6)
        self.chips = []
        for i, (key, t, _) in enumerate(self.filters):
            c = btn(t, "chip", lambda _=False, ii=i: self.filter.setCurrentIndex(ii))
            c.setCheckable(True)
            c.setChecked(i == 0)
            if key == "conflict":
                c.setProperty("alert", "true")
            self.chips.append(c)
            cl.addWidget(c)
        cl.addStretch(1)
        lay.addWidget(chipbar)
        self.bar = QProgressBar()
        self.bar.setObjectName("ThinBar")
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.ptext = QLabel()  # mantido por compatibilidade; o texto vai para a barra de status
        self._chip_t = QTimer(self)
        self._chip_t.setSingleShot(True)
        self._chip_t.timeout.connect(self._update_chips)
        sp = QSplitter(Qt.Horizontal)
        sp.setChildrenCollapsible(False)
        self.tree = HostTree(tree_id="scan")
        self.tree.empty_text = ("Nenhum aparelho ainda", "Clique em  ▶ VARRER  para procurar os aparelhos da faixa acima.")
        self.side = SidePanel(win.is_fav)
        sp.addWidget(self.tree)
        sp.addWidget(self.side)
        sp.setStretchFactor(0, 1)
        sp.setSizes([900, 360])
        lay.addWidget(sp, 1)
        self.splitter = sp

        st = QWidget()
        st.setObjectName("StatusBar")
        sl = QHBoxLayout(st)
        sl.setContentsMargins(14, 5, 14, 6)
        self.status = label("", muted=True, wrap=False)
        sl.addWidget(self.status, 1)
        self.legend = label(css("<span style='color:#a4d007'>●</span> online &nbsp; <span style='color:#ffcf6b'>●</span> bloqueia ping"
                            " &nbsp; <span style='color:#66c0f4'>●</span> novo &nbsp; <span style='color:#4f5a66'>●</span> sem resposta"),
                            muted=True, wrap=False)
        self.legend.setTextFormat(Qt.RichText)
        sl.addWidget(self.legend)
        lay.addWidget(st)

        self.tree.hostSelected.connect(self.side.set_host)
        self.tree.contextRequested.connect(lambda h, pos: build_menu(self, h, win.is_fav, win.actions.do).exec(pos))
        self.tree.activated2.connect(lambda h: win.actions.default(h))
        self.side.action.connect(win.actions.do)

        self.br = Bridge()
        self.br.host.connect(self._on_host)
        self.br.progress.connect(self._on_progress)
        self.br.done.connect(self._on_done)
        self.br.log.connect(lambda t: win.log(t))

        s = store.settings()
        self.range.setText(s.get("last_range") or net.suggested_range())
        self.prev_keys = {}

    # ------------------------------------------------------------------
    def _nets_menu(self):
        m = QMenu(self)
        ifs = net.interfaces()
        if not ifs:
            m.addAction("Nenhuma rede ativa encontrada").setEnabled(False)
        for i in ifs:
            r = net.range_text(i["network"]) if i["network"].prefixlen >= 22 else net.suggested_range(i)
            a = m.addAction(f"{i['name']} ({i['kind']}) · {i['ip']}/{i['prefix']}   →   {r}")
            a.triggered.connect(lambda _=False, rr=r: self.range.setText(rr))
        m.exec(self.nets.mapToGlobal(self.nets.rect().bottomLeft()))

    def options(self):
        d = OptionsDialog(self, self.win.opts)
        if d.exec():
            self.win.opts = d.opts
            self.win.save_settings()

    def _update_chips(self):
        hosts = list(self.tree.hosts.values())
        cur = self.filter.currentIndex()
        for i, c in enumerate(self.chips):
            key, text, fn = self.filters[i]
            if key == "gone":
                n = sum(1 for h in hosts if fn(h))
            else:
                n = sum(1 for h in hosts if not getattr(h, "_gone", False) and fn(h))
            c.setText(f"{text}  {n}")
            c.setChecked(i == cur)
            if key in ("conflict", "gone", "fav"):
                c.setVisible(n > 0 or i == cur)
            else:
                c.setEnabled(n > 0 or i in (0, cur))

    def refresh_filter(self):
        self._filter(self.filter.currentIndex())

    def _filter(self, i):
        self._chip_t.start(0)
        key, _, fn = self.filters[i]
        if key == "gone":
            self.tree.set_filter(fn)
        else:
            self.tree.set_filter(lambda h, f=fn: not getattr(h, "_gone", False) and f(h))

    def set_warning(self, text):
        self.warn_text.setText(text)
        self.warn.setVisible(bool(text))

    # ------------------------------------------------------------------ varredura
    def toggle(self):
        if self.scan and self.scan.thread and self.scan.thread.is_alive():
            self.scan.stop()
            self.go_b.setEnabled(False)
            self.status.setText("Interrompendo…")
            return
        self.start()

    def start(self, text=None):
        text = (text or self.range.text()).strip()
        ips, errs = net.parse_targets(text)
        if errs:
            message(self, "Faixa inválida", "Não entendi parte da faixa de endereços:", "error", "\n".join(errs[:8]))
            return
        if not ips:
            message(self, "Faixa vazia", "Digite uma faixa, por exemplo 192.168.0.1-254 ou 192.168.0.0/24.", "warn")
            return
        if len(ips) > 4096 and not self.win.confirm_big(len(ips)):
            return
        self.range_used = text
        prev = store.previous_for(text, time.time() + 1)
        self.prev_keys = {}
        if prev:
            for d in prev["hosts"]:
                self.prev_keys[d.get("mac") or d["ip"]] = d
        self.tree.clear_hosts()
        self.side.set_host(None)
        self.filter.setCurrentIndex(0)
        self._filter(0)
        self.started = time.time()
        self.found_n = 0
        self.scan = scanner.Scan(ips, self.win.opts,
                                 on_host=lambda h: self.br.host.emit(copy.deepcopy(h)),
                                 on_progress=lambda p, t: self.br.progress.emit(p, t),
                                 on_done=lambda s: self.br.done.emit(s),
                                 on_log=lambda t: self.br.log.emit(t))
        self.go_b.setText("■  PARAR")
        self.go_b.setProperty("kind", "danger")
        repolish(self.go_b)
        self.win.set_pill("VARRENDO", "busy")
        self.status.setText(f"Varrendo {len(ips)} endereços…")
        self.bar.setValue(0)
        self.bar.show()
        s = store.settings()
        s["last_range"] = text
        store.save_settings(s)
        self.scan.start()

    def _on_host(self, h):
        self.win.known.apply(h)
        cur = self.tree.current_host()
        self.tree.update_host(h)
        if cur and cur.ip == h.ip:
            self.side.set_host(h)
        self.win.favorites.sync_host(h)
        n = sum(1 for x in self.tree.hosts.values() if x.alive)
        self.found_n = n
        self._chip_t.start(250)

    def _on_progress(self, pct, text):
        self.bar.setValue(int(pct * 10))
        n = getattr(self, "found_n", 0)
        self.status.setText(f"Varrendo… {pct:.0f}% · {text} · {n} aparelho(s) encontrado(s)")
        if self.scan and not self.scan.stopped:
            self.win.set_pill(f"VARRENDO {pct:.0f}%", "busy")

    def _on_done(self, summary):
        self.go_b.setEnabled(True)
        self.go_b.setText("▶  VARRER")
        self.go_b.setProperty("kind", "green")
        repolish(self.go_b)
        self.bar.setValue(1000)
        QTimer.singleShot(600, self.bar.hide)
        hosts = list(self.tree.hosts.values())
        alive = [h for h in hosts if h.alive]
        gone = []
        if self.prev_keys:
            cur = {h.key() for h in alive}
            for k, d in self.prev_keys.items():
                if k not in cur:
                    from ..model import Host
                    g = Host.from_dict(d)
                    g.alive, g.latency, g.is_new = False, None, False
                    g._gone = True
                    if g.ip not in self.tree.hosts:
                        self.win.known.apply(g, mark_new=False)
                        g.is_new = False
                        self.tree.update_host(g)
                        gone.append(g)
            self._filter(self.filter.currentIndex())
        new = sum(1 for h in alive if h.is_new)
        if not summary.get("stopped"):
            self.win.known.remember(alive)
            store.add_history(self.range_used, alive, summary)
        self.win.favorites.follow_macs(alive)
        parts = [f"{len(alive)} online de {summary.get('total', 0)} endereços", f"{summary.get('seconds', 0):.1f} s"]
        if new:
            parts.append(f"{new} novos")
        if gone:
            parts.append(f"{len(gone)} sumiram desde a última varredura")
        if summary.get("conflicts"):
            parts.append(f"⚠ {summary['conflicts']} conflito(s) de IP")
        elif not summary.get("conflict_checked"):
            parts.append("conflito de IP: ative o modo avançado no Monitor")
        if summary.get("stopped"):
            parts.insert(0, "Interrompida")
        self.status.setText(" · ".join(parts))
        self._update_chips()
        self.win.refresh_pill()
        if summary.get("error"):
            message(self, "Erro na varredura", "A varredura parou por um erro inesperado.", "error", summary["error"])

    def monitor_hosts(self, hosts):
        """Resultado das varreduras do monitor: atualiza status e conflitos dos aparelhos já listados."""
        by_ip = {h.ip: h for h in hosts}
        for ip, old in list(self.tree.hosts.items()):
            n = by_ip.get(ip)
            if n is None or getattr(old, "_gone", False):
                continue
            if n.conflict != old.conflict:
                old.conflict = n.conflict
                self.tree.update_host(old)
                cur = self.tree.current_host()
                if cur and cur.ip == ip:
                    self.side.set_host(old)

    def rescan_one(self, ip, then=None):
        """Atualiza um único aparelho (sem mexer no restante da lista)."""
        br = Bridge()
        self.mini.append(br)

        def got(h):
            self.win.known.apply(h, mark_new=False)
            old = self.tree.hosts.get(h.ip)
            if old:
                h.is_new = old.is_new
                if h.alive:
                    h.merge_from(old)
            if h.alive or ip in self.tree.hosts:
                self.tree.update_host(h)
                cur = self.tree.current_host()
                if cur and cur.ip == h.ip:
                    self.side.set_host(h)
            self.win.favorites.sync_host(h)

        br.host.connect(got)
        br.done.connect(lambda s: (self.win.toast(f"{ip} atualizado" if s.get("alive") else f"{ip} não respondeu"),
                                   then and then(s), self.mini.remove(br)))
        opts = dict(self.win.opts, show_dead=True)
        sc = scanner.Scan([ip], opts, on_host=lambda h: br.host.emit(copy.deepcopy(h)), on_done=lambda s: br.done.emit(s))
        sc.start()
