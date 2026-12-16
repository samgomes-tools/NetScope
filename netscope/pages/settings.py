"""Página CONFIGURAÇÕES (dentro da janela, no rodapé da barra lateral), no estilo das Configurações do Sistema.

Reúne o que antes ficava espalhado em diálogos e na barra de menus: aparência, janela, varredura, mapa,
monitor, atualizações, atalhos de teclado e ajuda. As mudanças valem na hora (exceto o tema, que pede reinício).
"""
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QGridLayout, QCheckBox,
                               QComboBox)

from scopekit import theme, anim, updater
from scopekit.ui import label, section, btn
from .. import actions, store, notifier, tray, monitor as mon_mod, GITHUB_REPO
from .about import _card

SHORTCUTS = [("F5", "Iniciar ou parar a varredura"), ("Ctrl+1 … Ctrl+5", "Ir para Varredura, Mapa, Monitor, "
                                                                          "Conexão ou Diagnóstico"),
             ("Ctrl+F", "Buscar na página atual"), ("Ctrl+E", "Exportar a lista de aparelhos"),
             ("Ctrl+T", "Testar a conexão"), ("F9", "Mostrar ou ocultar a barra lateral"),
             ("Ctrl+,", "Abrir as configurações"), ("Ctrl+Q", "Sair do NetScope"),
             ("+  −  0", "No mapa: aproximar, afastar e mostrar tudo")]


class _Form(QGridLayout):
    """Formulário no padrão do KDE: rótulo à direita na primeira coluna, controles à esquerda na segunda."""

    def __init__(self):
        super().__init__()
        self.setHorizontalSpacing(14)
        self.setVerticalSpacing(9)
        self.setColumnMinimumWidth(0, 190)
        self.setColumnStretch(1, 1)
        self.r = 0

    def row(self, text, *widgets, hint=None):
        if text:
            lb = QLabel(text + ":")
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.addWidget(lb, self.r, 0)
        box = QHBoxLayout()
        box.setSpacing(8)
        for w in widgets:
            box.addWidget(w)
        box.addStretch(1)
        self.addLayout(box, self.r, 1)
        self.r += 1
        if hint:
            h = label(hint, muted=True)
            self.addWidget(h, self.r, 1)
            self.r += 1


class SettingsPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("Root")
        self.setWidget(body)
        outer = QHBoxLayout(body)
        outer.setContentsMargins(24, 22, 24, 24)
        col_w = QWidget()
        col_w.setMaximumWidth(900)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)
        outer.addStretch(1)
        outer.addWidget(col_w, 100)
        outer.addStretch(1)
        self.cards = []
        s = store.settings()
        self._busy = False

        def card(title):
            w, v = _card()
            v.addWidget(section(title))
            f = _Form()
            v.addLayout(f)
            col.addWidget(w)
            self.cards.append(w)
            return v, f

        # ---- aparência
        v, f = card("Aparência")
        self.orig_look = {k: s.get(k, d) for k, d in (("theme", "auto"), ("kde_accent", True))}
        self.theme_cb = QComboBox()
        for key, name in theme.NAMES.items():
            self.theme_cb.addItem(name, key)
        self.theme_cb.setCurrentIndex(max(0, self.theme_cb.findData(self.orig_look["theme"])))
        kde = theme.kde_info()
        hint = None
        if theme.is_plasma() or kde["dark"] is not None:
            how = "escuro" if kde["dark"] else "claro" if kde["dark"] is not None else "?"
            hint = f"Plasma detectado: esquema {how}" + (f", destaque {kde['accent']}" if kde["accent"] else "") + "."
        f.row("Tema", self.theme_cb, hint=hint)
        self.accent = QCheckBox("Usar a cor de destaque do Plasma")
        self.accent.setChecked(bool(self.orig_look["kde_accent"]))
        f.row("Cores", self.accent)
        self.anims = QCheckBox("Mostrar animações")
        self.anims.setChecked(bool(s.get("animations", True)))
        self.anims.toggled.connect(self._save_anims)
        f.row("Animações", self.anims,
              hint="Tráfego e alertas no mapa, brilho nas linhas que mudam, troca de páginas e diálogos. "
                   "Desligue se o PC estiver lento; vale na hora."
                   + (" Obs.: as animações estão desligadas nas configurações do Plasma." if kde["anim"] == 0 else ""))
        self.restart_bar = QWidget()
        self.restart_bar.setObjectName("Updatebar")
        self.restart_bar.setAttribute(Qt.WA_StyledBackground, True)
        rl = QHBoxLayout(self.restart_bar)
        rl.setContentsMargins(12, 6, 8, 6)
        rl.addWidget(QLabel("O novo visual é aplicado ao reiniciar o NetScope."), 1)
        rl.addWidget(btn("Reiniciar agora", "blue", self._restart))
        self.restart_bar.hide()
        v.addWidget(self.restart_bar)
        for w in (self.theme_cb,):
            w.currentIndexChanged.connect(self._save_look)
        self.accent.toggled.connect(self._save_look)

        # ---- janela
        v, f = card("Janela")
        self.side_vis = QCheckBox("Mostrar a barra lateral (F9)")
        self.side_vis.toggled.connect(lambda on: not self._busy and win.set_sidebar_visible(on))
        f.row("Barra lateral", self.side_vis)
        self.side_compact = QCheckBox("Compacta: só os ícones")
        self.side_compact.toggled.connect(lambda on: not self._busy and win.sidebar.set_compact(on))
        f.row("", self.side_compact)

        # ---- varredura
        v, f = card("Varredura")
        self.autostart = QCheckBox("Varrer a rede ao abrir o NetScope")
        self.autostart.toggled.connect(lambda on: self._set("autostart", on))
        f.row("Ao abrir", self.autostart)
        f.row("Detecção", btn("Opções da varredura…", None, win.scan_page.options),
              hint="Tempo de espera, tentativas, ARP, portas, nomes e SNMP/UPnP.")

        # ---- mapa
        v, f = card("Mapa")
        self.map_kind = QComboBox()
        self.map_kind.addItem("Círculo (roteador no centro)", "radial")
        self.map_kind.addItem("Árvore (internet no topo)", "tree")
        self.map_kind.currentIndexChanged.connect(
            lambda _i: not self._busy and win.map_page.set_kind(self.map_kind.currentData()))
        f.row("Desenho", self.map_kind)
        self.map_group = QComboBox()
        self.map_group.addItem("Tipo de aparelho", "type")
        self.map_group.addItem("Fabricante", "vendor")
        self.map_group.currentIndexChanged.connect(self._set_group)
        f.row("Agrupar por", self.map_group)
        self.map_legend = QCheckBox("Mostrar a legenda das cores e animações")
        self.map_legend.toggled.connect(
            lambda on: not self._busy and win.map_page.view.legend_on != on and win.map_page.view.toggle_legend())
        f.row("Legenda", self.map_legend)

        # ---- monitor
        v, f = card("Monitor")
        f.row("Vigilância", btn("Configurar o monitor…", None, win.monitor_page.configure),
              hint="O que vigiar, de quanto em quanto tempo e quais alertas viram notificação.")

        # ---- bandeja e notificações
        v, f = card("Bandeja e notificações")
        self.tray_on = QCheckBox("Mostrar o NetScope na bandeja do sistema")
        self.tray_on.toggled.connect(self._save_tray)
        f.row("Bandeja", self.tray_on,
              hint=None if tray.available() else "A área de trabalho não oferece bandeja agora (no Plasma ela "
                                                 "fica no painel, perto do relógio).")
        self.tray_close = QCheckBox("Ao fechar a janela, continuar rodando na bandeja")
        self.tray_close.toggled.connect(self._save_tray)
        f.row("", self.tray_close, hint="Clique no ícone para abrir; clique do meio varre a rede.")
        self.login = QCheckBox("Abrir na bandeja ao entrar no sistema (com o monitor, se estiver ligado)")
        self.login.toggled.connect(self._save_login)
        f.row("Ao entrar", self.login)
        self.notify_on = QCheckBox("Mostrar notificações do sistema")
        self.notify_on.toggled.connect(self._save_notify)
        self.notify_scan = QCheckBox("Avisar quando a varredura terminar com a janela em segundo plano")
        self.notify_scan.toggled.connect(lambda on: self._set("notify_scan", on))
        self.notify_upd = QCheckBox("Avisar sobre versões novas do NetScope")
        self.notify_upd.toggled.connect(lambda on: self._set("notify_update", on))
        f.row("Notificações", self.notify_on)
        f.row("", self.notify_scan)
        f.row("", self.notify_upd,
              hint="Os alertas do monitor (quedas, aparelho desconhecido, conflito de IP, DHCP) são escolhidos em "
                   "Configurar o monitor. No Plasma, som e jeito de exibir ficam em Configurações do Sistema → "
                   "Notificações.")
        self.notify_err = label("", danger=True)
        f.row("Testar", btn("Enviar notificação de teste", None, self._test_notify), self.notify_err)

        # ---- atualizações
        v, f = card("Atualizações")
        self.auto = QCheckBox("Procurar atualizações automaticamente")
        self.inst = QCheckBox("Baixar e instalar sozinho (a versão nova vale ao reiniciar)")
        self.auto.toggled.connect(self._save_upd)
        self.inst.toggled.connect(self._save_upd)
        where = updater.install_target().replace(os.path.expanduser("~"), "~")
        f.row("Automático", self.auto)
        f.row("", self.inst, hint=f"As versões novas vêm dos lançamentos do GitHub e são instaladas em {where}.")
        f.row("Agora", btn("Procurar atualizações", None, win._check_updates))

        # ---- atalhos
        v, f = card("Atalhos de teclado")
        for keys, what in SHORTCUTS:
            k = QLabel(keys)
            k.setObjectName("Shortcut")
            k.setAlignment(Qt.AlignCenter)
            box = QHBoxLayout()
            box.addStretch(1)
            box.addWidget(k)
            f.addLayout(box, f.r, 0)
            f.addWidget(QLabel(what), f.r, 1)
            f.r += 1

        # ---- ajuda
        v, f = card("Ajuda e suporte")
        f.row("NetScope no GitHub",
              btn("Página do projeto", None, lambda: actions.open_url(f"https://github.com/{GITHUB_REPO}")),
              btn("Todas as versões", "tool", lambda: actions.open_url(f"https://github.com/{GITHUB_REPO}/releases")))
        f.row("Problemas",
              btn("Informar um problema", None, lambda: actions.open_url(f"https://github.com/{GITHUB_REPO}/issues")),
              hint="Dica: o botão “Copiar relatório” do Diagnóstico ajuda a descrever o seu sistema.")
        col.addStretch(1)

    # ---------------------------------------------------------------- valores
    def sync(self):
        """Lê o estado atual (pode ter mudado por atalho, pela barra do mapa etc.)."""
        self._busy = True
        s = store.settings()
        w = self.win
        self.side_vis.setChecked(w.sidebar.isVisible() or s.get("sidebar", True))
        self.side_compact.setChecked(w.sidebar.compact)
        self.autostart.setChecked(bool(s.get("autostart", False)))
        self.anims.setChecked(bool(s.get("animations", True)))
        self.map_kind.setCurrentIndex(max(0, self.map_kind.findData(w.map_page.view.kind)))
        self.map_group.setCurrentIndex(max(0, self.map_group.findData(w.map_page.view.mode)))
        self.map_legend.setChecked(bool(w.map_page.view.legend_on))
        self.tray_on.setChecked(bool(s.get("tray", True)))
        self.tray_close.setChecked(bool(s.get("close_to_tray", True)))
        self.tray_close.setEnabled(self.tray_on.isChecked())
        mcfg = mon_mod.settings()
        self.login.setChecked(bool(mcfg.get("autostart")))
        self.notify_on.setChecked(bool(mcfg.get("notify", True)))
        self.notify_scan.setChecked(bool(s.get("notify_scan", True)))
        self.notify_upd.setChecked(bool(s.get("notify_update", True)))
        for c in (self.notify_scan, self.notify_upd):
            c.setEnabled(self.notify_on.isChecked())
        self.auto.setChecked(bool(s.get("auto_update", True)))
        self.inst.setChecked(bool(s.get("auto_install", True)))
        self.inst.setEnabled(self.auto.isChecked())
        self._busy = False

    def showEvent(self, e):
        super().showEvent(e)
        self.sync()

    def _set(self, k, v):
        if self._busy:
            return
        s = store.settings()
        s[k] = v
        store.save_settings(s)

    def _save_tray(self, *_):
        if self._busy:
            return
        s = store.settings()
        s["tray"] = self.tray_on.isChecked()
        s["close_to_tray"] = self.tray_close.isChecked()
        store.save_settings(s)
        self.tray_close.setEnabled(self.tray_on.isChecked())
        self.win.tray.apply()

    def _save_login(self, on):
        if self._busy:
            return
        from .monitor import set_autostart
        cfg = mon_mod.settings()
        cfg["autostart"] = on
        mon_mod.save_settings(cfg)
        self.win.monitor.cfg["autostart"] = on
        set_autostart(on)

    def _save_notify(self, on):
        if self._busy:
            return
        cfg = mon_mod.settings()
        cfg["notify"] = on
        mon_mod.save_settings(cfg)
        self.win.monitor.cfg["notify"] = on
        for c in (self.notify_scan, self.notify_upd):
            c.setEnabled(on)

    def _test_notify(self):
        ok = notifier.center().send("NetScope", "As notificações vão aparecer assim. Clique para abrir o app.",
                                    "normal", [("default", "Abrir", "settings")], force=True)
        self.notify_err.setText("" if ok else "Não foi possível notificar: falta o gdbus ou o notify-send "
                                              "(veja a aba Diagnóstico).")

    def _set_group(self, _i):
        if self._busy:
            return
        mp = self.win.map_page
        mp.group_cb.setCurrentIndex(max(0, mp.group_cb.findData(self.map_group.currentData())))

    def _save_upd(self):
        if self._busy:
            return
        s = store.settings()
        s["auto_update"] = self.auto.isChecked()
        s["auto_install"] = self.inst.isChecked()
        store.save_settings(s)
        self.inst.setEnabled(self.auto.isChecked())

    def _save_look(self, *_):
        new = {"theme": self.theme_cb.currentData(), "kde_accent": self.accent.isChecked()}
        s = store.settings()
        s.update(new)
        store.save_settings(s)
        changed = new != self.orig_look
        if changed and not self.restart_bar.isVisible():
            self.restart_bar.show()
            anim.fade_in(self.restart_bar, anim.LONG)
        elif not changed:
            self.restart_bar.hide()

    def _save_anims(self, on):
        if self._busy:
            return
        self._set("animations", on)
        theme.set_animations(on)
        view = self.win.map_page.view
        view._fr = view._fr_region = None
        view._update_ticker()   # o mapa para (ou volta) de animar na hora
        view.update()
        self.win.toast("Animações ligadas" if on else "Animações desligadas")

    def _restart(self):
        from ..update_ui import restart_app
        QTimer.singleShot(0, restart_app)
