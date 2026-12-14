"""Página SOBRE (dentro da janela principal, aberta pelo menu ☰) com a seção de atualizações."""
import os
import time

from PySide6.QtCore import Qt, QTimer, QEasingCurve, QPropertyAnimation, QAbstractAnimation
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QGridLayout, QCheckBox,
                               QProgressBar, QGraphicsOpacityEffect)

from scopekit import theme, anim, updater
from scopekit.ui import label, section, btn, tx
from .. import icons, oui, actions, store, VERSION, GITHUB_REPO

FEATURES = [
    "Varredura rápida de faixas, redes inteiras (/24 a /16) e listas de IPs",
    "Encontra aparelhos que bloqueiam ping (ARP e portas TCP)",
    "Nome, fabricante pelo MAC, tipo de aparelho e latência",
    "Modelo, local e nível de tinta/toner por SNMP; nome e modelo de TVs e roteadores por UPnP",
    "Mapa da rede com o roteador no centro, em círculo ou em árvore",
    "Monitor contínuo com notificações: quedas, internet, aparelhos desconhecidos",
    "Detecção de conflito de IP e de servidor DHCP não autorizado",
    "Favoritos (★) vigiados pelo monitor, com gráfico de disponibilidade (24 h, 7 e 30 dias)",
    "Teste de conexão: rede interna x provedor, DNS, provedor de internet e DNS em uso",
    "Serviços: web, SSH, RDP, VNC, FTP, SMB, impressoras, câmeras",
    "Conexão por SSH, páginas web, FTP e compartilhamentos com um clique",
    "Wake-on-LAN e desligamento/reinício remoto de PCs Windows",
    "Exportação em CSV (Excel/LibreOffice), HTML e JSON",
    "Visual Breeze do KDE Plasma 6 (claro, escuro ou automático) e animações do Plasma",
    "Atualização automática: o próprio app baixa e instala as versões novas",
]


def _card():
    w = QWidget()
    w.setObjectName("Card")
    w.setAttribute(Qt.WA_StyledBackground, True)
    v = QVBoxLayout(w)
    v.setContentsMargins(20, 16, 20, 18)
    v.setSpacing(8)
    return w, v


class AboutPage(QScrollArea):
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
        col_w.setMaximumWidth(980)
        col = QVBoxLayout(col_w)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)
        outer.addStretch(1)
        outer.addWidget(col_w, 100)
        outer.addStretch(1)
        self.cards = []

        # ---- apresentação
        hero, hv = _card()
        top = QHBoxLayout()
        top.setSpacing(22)
        self.logo = QLabel()
        self.logo.setPixmap(icons.logo_pixmap(96))
        self.logo.setFixedSize(96, 96)
        top.addWidget(self.logo, 0, Qt.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(3)
        n = QLabel("NetScope" if theme.is_breeze() else "NETSCOPE")
        n.setObjectName("AppName")
        n.setStyleSheet("font-size: 24pt;")
        info.addWidget(n)
        info.addWidget(label(f"Versão {VERSION} · Scanner e monitor de rede para Linux", muted=True))
        dev = QLabel("Desenvolvido por Samuel Gomes")
        dev.setStyleSheet(f"color: {theme.pal()['accent']}; font-weight: 700; font-size: 11pt;")
        info.addWidget(dev)
        info.addSpacing(4)
        info.addWidget(label("Descubra todos os aparelhos da sua rede, veja o que cada um oferece, vigie quedas e "
                             "descubra se o problema é na sua rede ou no provedor."))
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(btn("Página no GitHub", None, lambda: actions.open_url(f"https://github.com/{GITHUB_REPO}")))
        row.addWidget(btn("Todas as versões", "tool",
                          lambda: actions.open_url(f"https://github.com/{GITHUB_REPO}/releases")))
        row.addStretch(1)
        info.addLayout(row)
        top.addLayout(info, 1)
        hv.addLayout(top)
        col.addWidget(hero)
        self.cards.append(hero)

        # ---- atualizações
        upd, uv = _card()
        uv.addWidget(section("Atualizações"))
        srow = QHBoxLayout()
        self.upd_icon = QLabel()
        self.upd_icon.setFixedSize(12, 12)
        srow.addWidget(self.upd_icon, 0, Qt.AlignVCenter)
        self.upd_text = QLabel("")
        self.upd_text.setWordWrap(True)
        self.upd_text.setTextFormat(Qt.RichText)
        srow.addWidget(self.upd_text, 1)
        self.upd_b = btn("Procurar atualizações", "blue", self._upd_action)
        self.upd_b.setMinimumWidth(190)
        srow.addWidget(self.upd_b)
        uv.addLayout(srow)
        self.upd_prog = QProgressBar()
        self.upd_prog.hide()
        uv.addWidget(self.upd_prog)
        s = store.settings()
        self.auto = QCheckBox("Procurar atualizações automaticamente")
        self.auto.setChecked(bool(s.get("auto_update", True)))
        self.inst = QCheckBox("Baixar e instalar sozinho (a versão nova vale ao reiniciar)")
        self.inst.setChecked(bool(s.get("auto_install", True)))
        self.inst.setEnabled(self.auto.isChecked())
        self.auto.toggled.connect(self._save_opts)
        self.inst.toggled.connect(self._save_opts)
        uv.addWidget(self.auto)
        uv.addWidget(self.inst)
        where = updater.install_target().replace(os.path.expanduser("~"), "~")
        uv.addWidget(label(f"As versões novas vêm dos lançamentos do GitHub e são instaladas em {where}.", muted=True))
        col.addWidget(upd)
        self.cards.append(upd)
        self.mode, self.info, self.path = "check", None, None

        # ---- recursos
        feat, fv = _card()
        fv.addWidget(section("Recursos"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(7)
        ok = theme.pal()["green"]
        for i, f in enumerate(FEATURES):
            item = QLabel(f"<span style='color:{ok}'>✓</span>&nbsp; {f}")
            item.setWordWrap(True)
            item.setTextFormat(Qt.RichText)
            grid.addWidget(item, i // 2, i % 2, Qt.AlignTop)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        fv.addLayout(grid)
        col.addWidget(feat)
        self.cards.append(feat)

        # ---- créditos
        cred, cv = _card()
        cv.addWidget(section("Créditos"))
        cv.addWidget(label(f"Base de fabricantes: registro OUI do IEEE ({len(oui._load()):,} prefixos)".replace(",", "."),
                           muted=True))
        cv.addWidget(label("Interface: Qt / PySide6 · Compartilhamentos e desligamento remoto: Samba", muted=True))
        cv.addWidget(label("Tema Breeze e animações inspirados no KDE Plasma 6", muted=True))
        col.addWidget(cred)
        self.cards.append(cred)
        col.addStretch(1)

        u = win.updater
        u.found.connect(self._found)
        u.uptodate.connect(self._uptodate)
        u.failed.connect(self._failed)
        u.progress.connect(self._progress)
        u.installed.connect(self._installed)
        self._idle()

    # ---------------------------------------------------------------- animação de entrada
    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._enter)

    def _enter(self):
        if not anim.enabled():
            return
        # cartões entram em cascata, subindo de leve (como as páginas do Kirigami)
        for i, w in enumerate(self.cards):
            QTimer.singleShot(int(i * anim.duration(60)), lambda w=w: anim.fade_in(w, anim.LONG, offset=14))
        # logo "pulsa" ao aparecer
        eff = QGraphicsOpacityEffect(self.logo)
        self.logo.setGraphicsEffect(eff)
        a = QPropertyAnimation(eff, b"opacity", self.logo)
        a.setDuration(anim.duration(anim.VERYLONG * 2))
        a.setKeyValueAt(0, 0.0)
        a.setKeyValueAt(0.6, 1.0)
        a.setKeyValueAt(1, 1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.finished.connect(lambda: self.logo.setGraphicsEffect(None))
        a.start(QAbstractAnimation.DeleteWhenStopped)

    # ---------------------------------------------------------------- atualizações
    def _dot(self, color):
        self.upd_icon.setStyleSheet(f"background: {color}; border-radius: 6px;")

    def _idle(self):
        last = store.settings().get("update_last_check")
        when = time.strftime("%d/%m/%Y às %H:%M", time.localtime(last)) if last else "ainda não verificado"
        self.upd_text.setText(f"Você usa a versão <b>{VERSION}</b>. Última verificação: {when}.")
        self._dot(theme.pal()["muted"])
        self.mode = "check"
        self.upd_b.setText(tx("Procurar atualizações"))
        self.upd_b.setEnabled(True)

    def _save_opts(self):
        s = store.settings()
        s["auto_update"] = self.auto.isChecked()
        s["auto_install"] = self.inst.isChecked()
        store.save_settings(s)
        self.inst.setEnabled(self.auto.isChecked())

    def _upd_action(self):
        u = self.win.updater
        if self.mode == "check":
            self.upd_b.setEnabled(False)
            self.upd_text.setText("Procurando versões novas no GitHub…")
            self._dot(theme.pal()["accent"])
            u.check(auto=False)
        elif self.mode == "download" and self.info:
            u.download(self.info)
            self._progress(0, self.info.get("size") or 0)
        elif self.mode == "restart":
            from ..update_ui import restart_app
            restart_app(self.path)

    def _found(self, info):
        self.info = info
        self.mode = "download" if info.get("asset_url") else "check"
        self._dot(theme.pal()["accent"])
        self.upd_text.setText(f"<b>NetScope {info['version']}</b> está disponível (você usa a {VERSION}).")
        self.upd_b.setEnabled(bool(info.get("asset_url")))
        self.upd_b.setText(tx("Baixar e instalar"))

    def _uptodate(self):
        self._idle()
        self._dot(theme.pal()["green"])
        self.upd_text.setText(f"Você já usa a versão mais recente (<b>{VERSION}</b>).")

    def _failed(self, err):
        self._idle()
        self._dot(theme.pal()["error"])
        self.upd_text.setText(f"Não foi possível atualizar: {err}")
        self.upd_prog.hide()

    def _progress(self, done, total):
        self.mode = "downloading"
        self.upd_b.setEnabled(False)
        self.upd_b.setText(tx("Baixando…"))
        if not self.upd_prog.isVisible():
            anim.slide_open(self.upd_prog)
        self.upd_prog.setMaximum(max(1, total))
        self.upd_prog.setValue(min(done, total) if total else 0)
        if total:
            mb = 1024 * 1024
            self.upd_text.setText(f"Baixando o NetScope {self.info['version'] if self.info else ''}: "
                                  f"{done / mb:.1f} de {total / mb:.1f} MB ({100 * done // total}%)".replace(".", ","))

    def _installed(self, info, path):
        self.mode, self.info, self.path = "restart", info, path
        self.upd_prog.hide()
        self._dot(theme.pal()["green"])
        self.upd_text.setText(f"<b>NetScope {info['version']}</b> foi baixado e instalado. Reinicie para usar.")
        self.upd_b.setEnabled(True)
        self.upd_b.setText(tx("Reiniciar agora"))
