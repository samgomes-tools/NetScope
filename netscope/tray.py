"""Ícone do NetScope na bandeja do sistema (no Plasma, a área de notificações do painel).

- Clique: mostra ou esconde a janela. Clique do meio: varre a rede.
- O ícone ganha um ponto colorido com o estado: verde (monitor ligado, tudo bem), laranja (alertas não lidos),
  vermelho (internet, roteador ou favorito fora do ar, ou conflito de IP), azul (varrendo).
- O menu tem as ações rápidas: varrer, ligar/desligar o monitor, testar a conexão, ver os alertas, o mapa,
  as configurações e sair.
- Fechando a janela, o NetScope continua aqui (dá para desligar em Configurações).
"""
from PySide6.QtCore import QObject, QPointF, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import icons, notifier, store

DOT = {"ok": "#27ae60", "warn": "#f67400", "error": "#da4453", "busy": "#3daee9"}


def tray_enabled():
    return bool(store.settings().get("tray", True))


def close_to_tray():
    return bool(store.settings().get("close_to_tray", True))


def available():
    return QSystemTrayIcon.isSystemTrayAvailable()


def status_icon(state):
    """Logo do app com um ponto de estado no canto (None = sem ponto)."""
    base = icons.app_icon()
    ic = QIcon()
    for size in (16, 22, 24, 32, 48, 64):
        pm = base.pixmap(size, size)
        if pm.isNull():
            pm = icons.logo_pixmap(size)
        if state in DOT:
            pm = QPixmap(pm)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            r = max(3.0, size * 0.2)
            c = QPointF(size - r - 0.5, size - r - 0.5)
            p.setPen(QPen(QColor("#ffffff"), max(1.0, size / 22)))
            p.setBrush(QColor(DOT[state]))
            p.drawEllipse(c, r, r)
            p.end()
        ic.addPixmap(pm)
    return ic


class Tray(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.icon = None
        self.state = None
        self._icons = {}
        self._hint_shown = store.settings().get("tray_hint_shown", False)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(250)
        self._t.timeout.connect(self.refresh)
        notifier.center().on_open = self.open_target
        self.apply()

    # ---------------------------------------------------------------- ligar / desligar
    def active(self):
        return self.icon is not None and self.icon.isVisible()

    def apply(self):
        """Cria ou remove o ícone conforme a configuração e a disponibilidade da bandeja."""
        want = tray_enabled() and available()
        if want and self.icon is None:
            self.icon = QSystemTrayIcon(self)
            self.icon.activated.connect(self._activated)
            self.icon.messageClicked.connect(lambda: self.open_target(self.icon.property("_click_target") or "show"))
            self.menu = QMenu()
            self.menu.aboutToShow.connect(self._build_menu)
            self.icon.setContextMenu(self.menu)
            self.state = "?"
            self.refresh()
            self.icon.show()
            notifier.center().tray = self.icon
        elif not want and self.icon is not None:
            self.icon.hide()
            self.icon.deleteLater()
            self.icon = None
            notifier.center().tray = None
        from PySide6.QtWidgets import QApplication
        QApplication.instance().setQuitOnLastWindowClosed(not self.active())

    def changed(self, *_):
        """Algo mudou (monitor, eventos, varredura): atualiza ícone e dica logo em seguida (agrupando)."""
        if self.icon is not None:
            self._t.start()

    # ---------------------------------------------------------------- estado
    def compute(self):
        """(estado do ponto, linhas da dica)."""
        w = self.win
        mon = w.monitor
        sp = w.scan_page
        scanning = bool(sp.scan and sp.scan.thread and sp.scan.thread.is_alive())
        alive = sum(1 for h in sp.tree.hosts.values() if h.alive)
        unread = w.unread_alerts()
        lines = []
        down = []
        if mon.running:
            if mon.inet.get("online") is False:
                down.append("internet fora do ar")
            if mon.gw.get("online") is False:
                down.append("roteador não responde")
            off = [x for x in mon.fav_state.values() if x.get("online") is False]
            if off:
                down.append(f"{len(off)} favorito(s) fora do ar")
            if mon.conflicts:
                down.append(f"{len(mon.conflicts)} conflito(s) de IP")
            inet = mon.inet
            if inet.get("online"):
                lat = inet.get("lat")
                lines.append("Monitor ligado · internet online" + (f" ({lat:.0f} ms)" if lat is not None else ""))
            else:
                lines.append("Monitor ligado")
        else:
            lines.append("Monitor desligado")
        if scanning:
            lines.append("Varrendo a rede…")
        elif sp.tree.hosts:
            lines.append(f"{alive} aparelho{'s' if alive != 1 else ''} online na última varredura")
        if down:
            lines.append("⚠ " + ", ".join(down))
        if unread:
            lines.append(f"{unread} alerta{'s' if unread != 1 else ''} não lido{'s' if unread != 1 else ''}")
        if down:
            st = "error"
        elif scanning:
            st = "busy"
        elif unread:
            st = "warn"
        elif mon.running:
            st = "ok"
        else:
            st = None
        return st, lines

    def refresh(self):
        if self.icon is None:
            return
        st, lines = self.compute()
        if st != self.state:
            self.state = st
            if st not in self._icons:
                self._icons[st] = status_icon(st)
            self.icon.setIcon(self._icons[st])
        self.icon.setToolTip("NetScope\n" + "\n".join(lines))

    # ---------------------------------------------------------------- menu
    def _build_menu(self):
        w = self.win
        m = self.menu
        m.clear()
        st, lines = self.compute()
        for i, ln in enumerate(lines):  # estado atual, só para leitura
            a = m.addAction(QIcon.fromTheme("network-wired") if i == 0 else QIcon(), ln)
            a.setEnabled(False)
        m.addSeparator()
        vis = w.isVisible() and not w.isMinimized()
        m.addAction(QIcon.fromTheme("window-minimize" if vis else "window-restore"),
                    "Esconder o NetScope" if vis else "Mostrar o NetScope", self.toggle_window)
        m.addSeparator()
        sp = w.scan_page
        scanning = bool(sp.scan and sp.scan.thread and sp.scan.thread.is_alive())
        m.addAction(QIcon.fromTheme("process-stop" if scanning else "view-refresh"),
                    "Parar a varredura" if scanning else "Varrer a rede agora", self.scan)
        mon = QAction("Vigiar a rede (monitor)", m)  # sem ícone: o Plasma mostra a caixa de marcar
        mon.setCheckable(True)
        mon.setChecked(w.monitor.running)
        mon.toggled.connect(lambda on: w.monitor_page.toggle() if on != w.monitor.running else None)
        m.addAction(mon)
        m.addAction(QIcon.fromTheme("network-wireless-hotspot"), "Testar a conexão",
                    lambda: self.open_target("conn-test"))
        m.addSeparator()
        n = w.unread_alerts()
        m.addAction(QIcon.fromTheme("dialog-warning" if n else "view-list-details"),
                    f"Alertas ({n} não lidos)…" if n else "Alertas do monitor…", lambda: self.open_target("mon"))
        m.addAction(QIcon.fromTheme("network-workgroup"), "Mapa da rede…", lambda: self.open_target("map"))
        m.addAction(QIcon.fromTheme("configure"), "Configurações…", lambda: self.open_target("settings"))
        m.addSeparator()
        m.addAction(QIcon.fromTheme("application-exit"), "Sair do NetScope", w.quit_app)

    # ---------------------------------------------------------------- ações
    def _activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_window()
        elif reason == QSystemTrayIcon.MiddleClick:
            self.scan()

    def toggle_window(self):
        w = self.win
        if w.isVisible() and not w.isMinimized() and w.isActiveWindow():
            w.hide()
        else:
            self.show_window()

    def show_window(self):
        w = self.win
        if w.isMinimized():
            w.showNormal()
        w.show()
        w.raise_()
        w.activateWindow()

    def scan(self):
        sp = self.win.scan_page
        if not (sp.scan and sp.scan.thread and sp.scan.thread.is_alive()):
            notifier.center().scan_requested = True  # avisa no fim mesmo com a janela escondida
        sp.toggle()
        self.changed()

    def open_target(self, target):
        """Abre a janela no lugar pedido por uma notificação ou pelo menu."""
        w = self.win
        if target == "restart":
            from .update_ui import restart_app
            restart_app(getattr(w.updater, "ready_path", None))
            return
        self.show_window()
        if isinstance(target, tuple) and target[0] == "host":
            ip = target[1]
            h = w.scan_page.tree.hosts.get(ip)
            w.go("scan")
            if h is not None:
                w.scan_page.tree.select_ip(ip)
                QTimer.singleShot(120, lambda: w.actions.details(h))
            else:
                w.go("mon")
            return
        if target == "conn-test":
            w.go("conn")
            QTimer.singleShot(150, w._test_conn)
            return
        if target in w.pages:
            w.go(target)

    def closed_hint(self):
        """Primeira vez que a janela é fechada para a bandeja: explica onde o NetScope foi parar."""
        if self._hint_shown:
            return
        self._hint_shown = True
        s = store.settings()
        s["tray_hint_shown"] = True
        store.save_settings(s)
        notifier.center().send("O NetScope continua rodando",
                               "Ele fica no ícone da bandeja (perto do relógio). Para sair de vez, use "
                               "“Sair do NetScope” no menu do ícone ou Ctrl+Q.", "low",
                               [("default", "Abrir", "show")], force=True)

