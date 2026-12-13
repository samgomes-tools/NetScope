"""Aba DIAGNÓSTICO: sistema, rede, modo de ping e dependências (instalação conforme a distro)."""
import shutil

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem, QHeaderView,
                               QAbstractItemView, QGridLayout, QScrollArea, QLayout, QApplication)

from scopekit import distro
from scopekit.ui import btn, label, section, message, ask, clear_layout
from .. import deps, net, probes, actions, isp, VERSION
from ..dialogs import ConsoleDialog
from ..advanced import HELPER
from scopekit.theme import c as tc, css

PING_TXT = {"socket": ("Ping direto, sem precisar de administrador", tc("#a4d007")),
            "raw": ("Ping direto (rodando como administrador)", tc("#a4d007")),
            "ping": ("Usando o comando ping (mais lento). O sistema não libera ping direto para usuários.", tc("#ffcf6b"))}


class DiagPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        w = QWidget()
        self.lay = QVBoxLayout(w)
        self.lay.setContentsMargins(24, 20, 24, 24)
        self.lay.setSpacing(12)
        self.lay.setSizeConstraint(QLayout.SetMinimumSize)
        self.setWidget(w)
        self.refresh()

    def refresh(self):
        clear_layout(self.lay)
        top = QHBoxLayout()
        top.addWidget(label("DIAGNÓSTICO", obj="DlgTitle", wrap=False))
        top.addStretch(1)
        top.addWidget(btn("⟳ Verificar de novo", "tool", self.refresh))
        top.addWidget(btn("Copiar relatório", "blue", self.copy_report))
        self.lay.addLayout(top)

        # --------------------------------------------------- sistema e rede
        cards = QHBoxLayout()
        cards.setSpacing(12)
        mode = probes.icmp_mode()
        sysrows = [("Distribuição", distro.pretty_name()), ("Família", {"arch": "Arch", "debian": "Debian / Ubuntu",
                   "fedora": "Fedora / RHEL", "suse": "openSUSE"}.get(distro.family(), "não identificada")),
                   ("NetScope", f"{VERSION}" + (" (AppImage)" if distro.is_appimage() else "")),
                   ("Terminal para SSH", (actions.terminal() or ["não encontrado"])[0]),
                   ("Modo avançado", "ativo" if HELPER.active else ("disponível (ative na aba Monitor)"
                                                                   if HELPER.availability() == "ok" else HELPER.availability())),
                   ("Notificações", "notify-send" if shutil.which("notify-send") else "gdbus" if shutil.which("gdbus")
                    else "indisponíveis")]
        cards.addWidget(self._card("Sistema", sysrows), 1)
        ifs = net.interfaces()
        netrows = [(f"{i['name']} ({i['kind']})", f"{i['ip']}/{i['prefix']} · {i['mac'].upper()}") for i in ifs] or \
                  [("Interfaces", "nenhuma rede ativa")]
        gws = sorted(net.gateways())
        dns, _src = isp.configured_dns()
        netrows += [("Gateway", ", ".join(gws) or "—"),
                    ("DNS", "\n".join(f"{d} — {isp.describe_dns(d, gws)}" for d in dns) or "—")]
        cards.addWidget(self._card("Rede", netrows), 1)
        self.lay.addLayout(cards)

        txt, col = PING_TXT[mode]
        pr = QHBoxLayout()
        pl = label(f"<b>Modo de ping:</b> <span style='color:{col}'>{txt}</span>")
        pl.setTextFormat(Qt.RichText)
        pr.addWidget(pl, 1)
        if mode == "ping":
            pr.addWidget(btn("LIBERAR PING DIRETO", "green", self.allow_ping,
                             tip="Grava net.ipv4.ping_group_range em /etc/sysctl.d (pede senha de administrador)"))
        self.lay.addLayout(pr)

        # --------------------------------------------------- dependências
        st = deps.status()
        miss = [d for d in st if not d["found"]]
        hr = QHBoxLayout()
        hr.addWidget(section("Componentes"))
        hr.addStretch(1)
        if miss:
            hr.addWidget(label(f"{len(miss)} faltando", muted=True, wrap=False))
            b = btn("INSTALAR TODOS OS QUE FALTAM", "green", lambda: self.install(None))
            b.setEnabled(bool(deps.missing_packages()) and distro.family() != "unknown")
            hr.addWidget(b)
        else:
            ok = label("✓ Tudo instalado", wrap=False)
            ok.setStyleSheet(css("color:#a4d007; font-weight:700;"))
            hr.addWidget(ok)
        self.lay.addLayout(hr)

        t = QTableWidget(len(st), 5)
        t.setHorizontalHeaderLabels(["STATUS", "COMPONENTE", "PARA QUE SERVE", "PACOTE", ""])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.NoSelection)
        t.setAlternatingRowColors(True)
        t.setShowGrid(False)
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        for c, w in ((0, 110), (1, 120), (3, 230), (4, 130)):
            t.setColumnWidth(c, w)
        rowh = 44
        t.verticalHeader().setDefaultSectionSize(rowh)
        for r, d in enumerate(st):
            s = QTableWidgetItem("✓ instalado" if d["found"] else ("✕ faltando" if d["required"] else "– opcional"))
            s.setForeground(Qt.green if d["found"] else (Qt.red if d["required"] else Qt.yellow))
            if d["found"]:
                from PySide6.QtGui import QColor
                s.setForeground(QColor(tc("#a4d007")))
            elif d["required"]:
                from PySide6.QtGui import QColor
                s.setForeground(QColor(tc("#ff6b6b")))
            else:
                from PySide6.QtGui import QColor
                s.setForeground(QColor(tc("#ffcf6b")))
            t.setItem(r, 0, s)
            t.setItem(r, 1, QTableWidgetItem(d["found"] or d["key"]))
            t.setItem(r, 2, QTableWidgetItem(d["desc"]))
            t.setItem(r, 3, QTableWidgetItem(" ".join(d["packages"]) or "—"))
            if not d["found"] and d["packages"]:
                cell = QWidget()
                cl = QHBoxLayout(cell)
                cl.setContentsMargins(4, 5, 8, 5)
                b = btn("Instalar", None, lambda _=False, k=d["key"]: self.install([k]))
                b.setMinimumHeight(32)
                cl.addWidget(b)
                t.setCellWidget(r, 4, cell)
        t.setMinimumHeight(rowh * len(st) + 34)
        t.setMaximumHeight(rowh * len(st) + 34)
        self.lay.addWidget(t)
        if distro.family() == "unknown":
            self.lay.addWidget(label("Distribuição não reconhecida: instale os pacotes acima pelo gerenciador do seu sistema.",
                                     muted=True))
        self.lay.addWidget(label("Nada aqui usa o AUR: os pacotes vêm dos repositórios oficiais da sua distribuição.", muted=True))
        self.lay.addStretch(1)
        self.win.refresh_pill()

    def _card(self, title, rows):
        c = QWidget()
        c.setObjectName("Card")
        v = QVBoxLayout(c)
        v.setContentsMargins(16, 14, 16, 14)
        v.addWidget(section(title))
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(5)
        g.setColumnStretch(1, 1)
        for r, (k, val) in enumerate(rows):
            g.addWidget(label(k, muted=True, wrap=False), r, 0, Qt.AlignTop)
            g.addWidget(label(str(val), sel=True), r, 1)
        v.addLayout(g)
        v.addStretch(1)
        return c

    def _root(self, title, sub, cmd):
        if not shutil.which("pkexec"):
            message(self, "pkexec não encontrado", "Não há como pedir a senha de administrador por aqui.", "error",
                    "Rode no terminal:\nsudo " + " ".join(cmd))
            return
        d = ConsoleDialog(self, title, sub, "pkexec", cmd)
        d.exec()
        self.refresh()

    def install(self, only):
        pk = deps.missing_packages(only)
        cmd = distro.install_command(pk)
        if not cmd:
            message(self, "Nada a instalar", "Não foi possível montar o comando de instalação para esta distribuição.", "warn")
            return
        if not ask(self, "Instalar componentes", "Instalar os pacotes abaixo pelos repositórios oficiais?",
                   "INSTALAR", "green", "info", " ".join(pk)):
            return
        self._root("Instalando componentes", " ".join(pk), cmd)

    def allow_ping(self):
        if not ask(self, "Liberar ping direto", "Permitir que programas comuns enviem ping sem administrador?",
                   "LIBERAR", "green", "info",
                   "Grava /etc/sysctl.d/60-netscope-ping.conf com net.ipv4.ping_group_range = 0 2147483647 "
                   "(padrão no Fedora e no Ubuntu). A varredura fica bem mais rápida."):
            return
        script = ("echo 'net.ipv4.ping_group_range = 0 2147483647' > /etc/sysctl.d/60-netscope-ping.conf && "
                  "sysctl -w net.ipv4.ping_group_range='0 2147483647'")
        self._root("Liberar ping direto", "Aplicando configuração do kernel", ["sh", "-c", script])

    def report(self):
        lines = [f"NetScope {VERSION}", f"Distro: {distro.pretty_name()} ({distro.family()})",
                 f"AppImage: {distro.is_appimage()}", f"Modo de ping: {probes.icmp_mode()}"]
        for i in net.interfaces():
            lines.append(f"Interface {i['name']}: {i['ip']}/{i['prefix']} {i['mac']}")
        lines.append(f"Gateway: {', '.join(net.gateways())}")
        for d in deps.status():
            lines.append(f"[{'ok' if d['found'] else 'FALTA'}] {d['key']} ({d['found'] or ' '.join(d['packages'])})")
        lines.append(f"Modo avançado: {'ativo' if HELPER.active else HELPER.availability()}")
        lines.append("--- log ---")
        lines += self.win.log_lines[-60:]
        return "\n".join(lines)

    def copy_report(self):
        QApplication.clipboard().setText(self.report())
        self.win.toast("Relatório copiado")
