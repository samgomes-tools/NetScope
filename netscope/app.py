"""Janela principal do NetScope."""
import os
import sys
import time

from PySide6.QtCore import Qt, QTimer, QSize, QPoint
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QFileDialog, QLineEdit)

import scopekit
from scopekit import anim, theme
from scopekit.ui import btn, label, message, ask, repolish, ScopeDialog, tx
from . import icons, store, deps, export, actions, net, scanner
from .dialogs import (LabelDialog, PortScanDialog, ShutdownDialog, WolDialog, ping_dialog, trace_dialog)
from .pages.scan import ScanPage
from .favorites import Favorites
from .pages.diag import DiagPage
from .pages.monitor import MonitorPage
from .pages.map import MapPage
from .pages.conn import ConnPage
from .monitor import Monitor
from .advanced import HELPER
from .pages.about import AboutPage
from .update_ui import Updater, UpdateBar, open_prefs, should_auto_check


class Pill(QLabel):
    def __init__(self, on_click):
        super().__init__(tx("PRONTO"))
        self.setProperty("kind", "pill")
        self.setProperty("state", "ok")
        self.setCursor(Qt.PointingHandCursor)
        self.on_click = on_click

    def mousePressEvent(self, e):
        self.on_click()


class ActionHub:
    def __init__(self, win):
        self.win = win

    def default(self, h):
        from .widgets import best_action
        k, _ = best_action(h)
        self.do(k, h, None)

    def details(self, h):
        """Detalhes completos do aparelho (serviços, compartilhamentos, tinta…) num diálogo."""
        from .widgets import SidePanel
        w = self.win
        d = ScopeDialog(w, "Detalhes do aparelho", f"{h.display_name} · {h.ip}", 460)
        sp = SidePanel(w.is_fav)
        sp.setMaximumWidth(16777215)
        sp.setMinimumHeight(min(620, int(w.height() * 0.75)))
        sp.set_host(w.scan_page.tree.hosts.get(h.ip, h))

        def act(k, host, arg):
            if k == "fav":
                self.do(k, host, arg)
                sp.set_host(sp.host)
            else:
                d.accept()
                self.do(k, host, arg)
        sp.action.connect(act)
        d.body.setContentsMargins(0, 0, 0, 0)
        d.body.addWidget(sp, 1)
        d.add_buttons("FECHAR", None, cancel_text="")
        d.exec()

    def _err(self, title, err):
        if err:
            message(self.win, title, err, "error")

    def do(self, key, h, arg=None):
        w = self.win
        if h is None:
            return
        if key == "details":
            self.details(h)
        elif key == "web":
            url = h.web_url() or f"http://{h.ip}"
            self._err("Página web", actions.open_url(url))
            w.toast(f"Abrindo {url}")
        elif key == "panel":
            self._err("Painel do aparelho", actions.open_url(h.upnp.get("url", "")))
        elif key in ("shares", "share"):
            self._err("Compartilhamentos", actions.open_share(h.ip, arg or ""))
            w.toast(f"Abrindo smb://{h.ip}/{arg or ''}")
        elif key == "ftp":
            self._err("FTP", actions.open_url(f"ftp://{h.ip}/"))
        elif key == "ssh":
            d = ScopeDialog(w, "Conectar por SSH", f"{h.display_name} · {h.ip}", 420)
            d.body.addWidget(QLabel("Usuário"))
            e = QLineEdit(store.settings().get("ssh_user", os.environ.get("USER", "")))
            d.body.addWidget(e)
            d.body.addWidget(label("Abre um terminal com a conexão; a senha é pedida lá.", muted=True))
            d.add_buttons("CONECTAR", "green")
            if d.exec():
                s = store.settings()
                s["ssh_user"] = e.text().strip()
                store.save_settings(s)
                self._err("SSH", actions.ssh(h.ip, e.text().strip()))
        elif key == "ping":
            ping_dialog(w, h.ip).exec()
        elif key == "trace":
            trace_dialog(w, h.ip).exec()
        elif key == "ports":
            PortScanDialog(w, h).exec()
        elif key == "wol":
            if not h.mac:
                return self.manual_wol()
            n = actions.wake(h.mac, net.broadcast_for(h.ip, net.interfaces()))
            message(w, "Wake-on-LAN", f"Pacote de ligar enviado para {h.mac.upper()}." if n else "Não foi possível enviar.",
                    "ok" if n else "error",
                    "Se o computador estiver configurado (Wake-on-LAN ativado na BIOS e na placa de rede), "
                    "deve ligar em alguns segundos. Use “Atualizar este” para conferir.")
        elif key == "shutdown":
            ShutdownDialog(w, h).exec()
        elif key == "rename":
            d = LabelDialog(w, h)
            if d.exec():
                w.known.set_label(h, d.name.text().strip(), d.comment.text().strip())
                p = w.scan_page
                x = p.tree.hosts.get(h.ip)
                if x and x.key() == h.key():
                    x.custom_name, x.comment = h.custom_name, h.comment
                    p.tree.update_host(x)
                if p.side.host and p.side.host.ip == h.ip:
                    p.side.set_host(p.tree.hosts.get(h.ip, h))
                f = w.favorites.favs.get(h.ip)
                if f:
                    f.custom_name, f.comment = h.custom_name, h.comment
                    w.favorites.save()
        elif key == "fav":
            w.favorites.toggle(h)
            p = w.scan_page
            if p.side.host and p.side.host.ip == h.ip:
                p.side.set_host(p.side.host)
            p.refresh_filter()
        elif key == "copyip":
            QApplication.clipboard().setText(h.ip)
            w.toast(f"IP {h.ip} copiado")
        elif key == "copymac":
            QApplication.clipboard().setText(h.mac.upper())
            w.toast(f"MAC {h.mac.upper()} copiado")
        elif key == "rescan":
            w.toast(f"Atualizando {h.ip}…")
            w.scan_page.rescan_one(h.ip)

    def manual_wol(self):
        h = self.win.scan_page.tree.current_host()
        d = WolDialog(self.win, h.mac.upper() if h and h.mac else "",
                      net.broadcast_for(h.ip, net.interfaces()) if h else "255.255.255.255")
        if d.exec():
            n = actions.wake(d.mac.text(), d.bc.text().strip() or "255.255.255.255", d.port.value())
            self.win.toast("Pacote Wake-on-LAN enviado" if n else "Falha ao enviar Wake-on-LAN")


class MainWindow(QMainWindow):
    # chave, título, ícone, subtítulo do cabeçalho
    PAGES = [("scan", "Varredura", "scan", "Aparelhos encontrados na rede"),
             ("map", "Mapa", "map", "Como os aparelhos se ligam ao roteador"),
             ("mon", "Monitor", "mon", "Quedas, internet e segurança da rede"),
             ("conn", "Conexão", "conn", "Sua rede ou o provedor?"),
             ("diag", "Diagnóstico", "diag", "Componentes do sistema usados pelo NetScope")]
    HEAD_H = 54

    def __init__(self, minimized=False):
        super().__init__()
        self.minimized_start = minimized
        self.setWindowTitle("NetScope")
        self.setWindowIcon(icons.app_icon())
        self.resize(1440, 880)
        self.setMinimumSize(1120, 640)
        self.log_lines = []
        s = store.settings()
        self.opts = {**scanner.DEFAULTS, **s.get("opts", {})}
        self.known = store.Known()
        self.actions = ActionHub(self)
        P = theme.pal()

        root = QWidget()
        root.setObjectName("Root")
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # ---------------- barra superior: abas com ícones + ações + menu ☰ (como Dolphin/Okular no Plasma 6)
        head = QWidget()
        head.setObjectName("Header")
        head.setAttribute(Qt.WA_StyledBackground, True)
        head.setFixedHeight(self.HEAD_H)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(14, 0, 10, 0)
        hl.setSpacing(4)
        lg = QLabel()
        lg.setPixmap(icons.logo_pixmap(30))
        hl.addWidget(lg)
        nm = QLabel("NetScope" if theme.is_breeze() else "NETSCOPE")
        nm.setObjectName("AppName")
        hl.addWidget(nm)
        hl.addSpacing(18)
        self.nav = {}
        for key, txt, ic, sub in self.PAGES:
            b = btn(txt if theme.is_breeze() else txt.upper(), "nav", lambda _=False, k=key: self.go(k), tip=sub)
            b.setIcon(QIcon(icons.nav_pixmap(ic, P["text"])))
            b.setIconSize(QSize(18, 18))
            self.nav[key] = b
            hl.addWidget(b)
        self.nav_ind = anim.TabIndicator(head)
        self.badge = QLabel(self.nav["mon"])
        self.badge.setObjectName("Badge")
        self.badge.hide()
        hl.addStretch(1)
        self.pill = Pill(lambda: self.go("diag") if self.pill.property("state") == "warn" else None)
        hl.addWidget(self.pill)
        hl.addSpacing(6)
        self.refresh_b = btn("⟳ ATUALIZAR", None, self.refresh_current)
        hl.addWidget(self.refresh_b)
        self.menu_b = btn("", "tool", tip="Menu")
        self.menu_b.setIcon(QIcon(icons.nav_pixmap("menu", P["text"])))
        self.menu_b.setIconSize(QSize(20, 20))
        self.menu_b.setFixedSize(38, 34)
        self.menu_b.clicked.connect(self._show_menu)
        hl.addWidget(self.menu_b)
        v.addWidget(head)

        self.updater = Updater(self)
        self.update_bar = UpdateBar(self)
        self.updater.found.connect(self.update_bar.show_found)
        self.updater.progress.connect(self.update_bar.show_progress)
        self.updater.installed.connect(self.update_bar.show_installed)
        self.updater.failed.connect(self.update_bar.show_failed)
        v.addWidget(self.update_bar)

        self.stack = anim.AnimatedStack()
        v.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.favorites = None
        self.scan_page = ScanPage(self)
        self.favorites = Favorites(self)
        self.monitor = Monitor(self)
        self.monitor.pulsed.connect(self.favorites.apply_pulse)
        self.map_page = MapPage(self)
        self.monitor_page = MonitorPage(self)
        self.monitor.event.connect(lambda ev: self.update_badge())
        self.conn_page = ConnPage(self)
        self.diag_page = DiagPage(self)
        self.about_page = AboutPage(self)
        self.pages = {"scan": self.scan_page, "map": self.map_page, "mon": self.monitor_page, "conn": self.conn_page,
                      "diag": self.diag_page, "about": self.about_page}
        for k, *_ in self.PAGES:
            self.stack.addWidget(self.pages[k])
        self.stack.addWidget(self.about_page)

        self._toast = QLabel(self)
        self._toast.setObjectName("Toast")
        self._toast.hide()
        self._toast_t = QTimer(self)
        self._toast_t.setSingleShot(True)
        self._toast_t.timeout.connect(lambda: anim.fade_out(self._toast, anim.LONG))

        geo = s.get("geometry")
        if geo:
            try:
                self.restoreGeometry(bytes.fromhex(geo))
            except ValueError:
                pass
        self.go("scan")
        self.refresh_pill()
        if s.get("autostart", True):
            QTimer.singleShot(350, self.scan_page.start)
        mcfg = self.monitor.cfg
        if mcfg.get("advanced_on_start") and not HELPER.active:
            QTimer.singleShot(1200, self.monitor_page.enable_advanced)
        if mcfg.get("enabled"):
            QTimer.singleShot(3000, self.monitor.start)
        if should_auto_check():
            QTimer.singleShot(4000, lambda: self.updater.check(auto=True))
        # com o app aberto por muito tempo (monitor ligado), volta a procurar de hora em hora se já passou o prazo
        self._upd_timer = QTimer(self)
        self._upd_timer.setInterval(3600 * 1000)
        self._upd_timer.timeout.connect(lambda: should_auto_check() and not self.updater.busy
                                        and self.updater.check(auto=True))
        self._upd_timer.start()

    # ------------------------------------------------------------------
    def is_fav(self, h):
        return self.favorites.is_fav(h) if self.favorites else False

    def show_about(self):
        self.go("about")

    def _show_menu(self):
        """Menu ☰ do Plasma: preferências, atualizações e sobre."""
        from PySide6.QtWidgets import QMenu
        P = theme.pal()
        m = QMenu(self)
        m.addAction(QIcon(icons.nav_pixmap("prefs", P["text"])), "Preferências…", lambda: open_prefs(self))
        a = m.addAction("Procurar atualizações", lambda: (self.go("about"), self.about_page._upd_action()
                                                           if self.about_page.mode == "check" else None))
        a.setIcon(QIcon.fromTheme("update-none", QIcon(icons.nav_pixmap("scan", P["text"]))))
        m.addSeparator()
        m.addAction(QIcon(icons.nav_pixmap("about", P["text"])), "Sobre o NetScope", self.show_about)
        b = self.menu_b
        m.exec(b.mapToGlobal(b.rect().bottomRight()) - QPoint(m.sizeHint().width(), -2))

    def update_badge(self):
        """Número de alertas (erros e avisos) que chegaram desde a última visita à aba Monitor."""
        if self.stack.currentWidget() is self.monitor_page:
            self._mark_seen()
        seen = store.settings().get("events_seen", 0)
        n = sum(1 for ev in self.monitor.db.events(200) if ev["ts"] > seen and ev["level"] in ("error", "warn"))
        if n:
            self.badge.setText(str(n) if n < 100 else "99+")
            self.badge.adjustSize()
            b = self.nav["mon"]
            self.badge.move(b.width() - self.badge.width() - 2, 8)
            self.badge.show()
            self.badge.raise_()
        else:
            self.badge.hide()

    def _mark_seen(self):
        s = store.settings()
        s["events_seen"] = time.time()
        store.save_settings(s)

    def go(self, key):
        if key == "mon" or self.stack.currentWidget() is getattr(self, "monitor_page", None):
            self._mark_seen()
        self.stack.setCurrentWidget(self.pages[key])
        if hasattr(self, "badge"):
            QTimer.singleShot(0, self.update_badge)
        for k, b in self.nav.items():
            b.setProperty("active", "true" if k == key else "false")
            repolish(b)
        if key in self.nav:
            self.nav_ind.move_to(self.nav[key], animate=self.isVisible())
        else:  # página fora das abas (Sobre): a barrinha some e para de seguir a aba anterior
            self.nav_ind.target = None
            self.nav_ind._a.stop()
            anim.fade_out(self.nav_ind, anim.SHORT)
        self.refresh_b.setVisible(key in ("scan", "map", "diag", "mon"))

    def refresh_current(self):
        p = self.stack.currentWidget()
        if p is self.scan_page or p is self.map_page:
            self.scan_page.toggle() if not (self.scan_page.scan and self.scan_page.scan.thread.is_alive()) else None
        elif p is self.diag_page:
            self.diag_page.refresh()
        elif p is self.monitor_page:
            self.monitor_page.check_now()

    def set_pill(self, text, state):
        self.pill.setText(tx(text))
        self.pill.setProperty("state", state)
        repolish(self.pill)

    def refresh_pill(self):
        if self.scan_page.scan and self.scan_page.scan.thread and self.scan_page.scan.thread.is_alive():
            return
        st = deps.status()
        req = [d for d in st if not d["found"] and d["required"]]
        opt = [d for d in st if not d["found"] and not d["required"]]
        if req:
            self.set_pill(f"⚠ {len(req)} COMPONENTE(S) FALTANDO", "warn")
            self.scan_page.set_warning("Faltam componentes essenciais: " + ", ".join(d["key"] for d in req) +
                                       ". A varredura pode ficar incompleta.")
        else:
            self.scan_page.set_warning("")
            mon = getattr(self, "monitor", None)
            if mon and mon.running:
                bad = mon.inet.get("online") is False or mon.conflicts or any(
                    x.get("online") is False for x in mon.fav_state.values())
                self.set_pill("● MONITORANDO" + (" · ALERTA" if bad else ""), "warn" if bad else "ok")
                self.pill.setToolTip("Monitor ativo. Clique para ver os eventos.")
                self.pill.on_click = lambda: self.go("mon")
                return
            if opt:
                self.set_pill("● PRONTO", "ok")
                self.pill.setToolTip("Componentes opcionais faltando: " + ", ".join(d["key"] for d in opt) +
                                     "\nClique para abrir o Diagnóstico.")
            else:
                self.set_pill("● PRONTO", "ok")
        self.pill.setCursor(Qt.PointingHandCursor)
        self.pill.on_click = lambda: self.go("diag")

    def toast(self, text):
        was = self._toast.isVisible()
        self._toast.setText(text)
        self._toast.adjustSize()
        self._toast.move(self.width() - self._toast.width() - 24, self.height() - self._toast.height() - 44)
        self._toast.show()
        self._toast.raise_()
        if not was:
            # surge subindo e esmaecendo, como as notificações do Plasma
            anim.fade_in(self._toast, anim.LONG, offset=14)
        self._toast_t.start(2600)

    def log(self, text):
        self.log_lines.append(time.strftime("%H:%M:%S ") + text)
        self.log_lines = self.log_lines[-300:]

    def confirm_big(self, n):
        return ask(self, "Faixa grande", f"Varrer {n:,} endereços pode levar alguns minutos.".replace(",", "."),
                   "VARRER", "green", "info", "Dica: comece pela sua rede (/24) e amplie só se precisar.")

    def export_hosts(self, hosts, base):
        if not hosts:
            message(self, "Nada para exportar", "A lista está vazia.", "info")
            return
        path, flt = QFileDialog.getSaveFileName(self, "Exportar", os.path.expanduser(f"~/{base}.csv"),
                                                "Planilha CSV (*.csv);;Página HTML (*.html);;JSON (*.json)")
        if not path:
            return
        if "." not in os.path.basename(path):
            path += ".html" if "HTML" in flt else ".json" if "JSON" in flt else ".csv"
        try:
            export.export(hosts, path, base.replace("-", " ").capitalize())
            self.toast(f"Exportado: {os.path.basename(path)}")
        except OSError as e:
            message(self, "Erro ao exportar", str(e), "error")

    def save_settings(self):
        s = store.settings()
        s["opts"] = self.opts
        s["geometry"] = bytes(self.saveGeometry()).hex()
        store.save_settings(s)

    def closeEvent(self, e):
        if self.monitor.running and not getattr(self, "_really_quit", False):
            from scopekit.ui import MessageDialog
            d = MessageDialog(self, "Monitor ativo", "O monitor está vigiando a rede. Se fechar, os alertas param.",
                              "warn", "Minimizar mantém o NetScope rodando na barra de tarefas.",
                              (("FECHAR E PARAR", "danger"), ("MINIMIZAR", "green")))
            d.exec()
            if d.choice == 1:
                e.ignore()
                self.showMinimized()
                return
            if d.choice is None:
                e.ignore()
                return
            self.monitor.stop(persist=False)
        HELPER.stop()
        if self.scan_page.scan:
            self.scan_page.scan.stop()
        self.save_settings()
        super().closeEvent(e)


def main():
    os.environ.setdefault("QT_QPA_PLATFORMTHEME", "")
    app = QApplication(sys.argv)
    app.setApplicationName("NetScope")
    app.setDesktopFileName("netscope")
    from PySide6.QtCore import QTranslator, QLibraryInfo, QLocale
    tr = QTranslator(app)
    if tr.load(QLocale("pt_BR"), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(tr)
    scopekit.theme.apply(app)
    app.setWindowIcon(icons.app_icon())
    minimized = "--minimized" in sys.argv
    w = MainWindow(minimized)
    if minimized:
        w.showMinimized()
    else:
        w.show()
    if "--shot" in sys.argv:  # capturas automáticas para conferência
        from . import shots
        shots.run(w, sys.argv[sys.argv.index("--shot") + 1])
    sys.exit(app.exec())
