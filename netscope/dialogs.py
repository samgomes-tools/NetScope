"""Diálogos do NetScope."""
import asyncio
import shutil
import threading

from PySide6.QtCore import Qt, QProcess, Signal, QObject, QTimer
from PySide6.QtWidgets import (QLineEdit, QSpinBox, QCheckBox, QGridLayout, QHBoxLayout, QPlainTextEdit,
                               QTableWidget, QTableWidgetItem, QRadioButton, QButtonGroup,
                               QAbstractItemView, QProgressBar, QLabel)

from scopekit.ui import ScopeDialog, btn, label, section
from scopekit.theme import css
from . import probes, actions


# ===================================================================== opções
class OptionsDialog(ScopeDialog):
    def __init__(self, parent, opts):
        super().__init__(parent, "Opções da varredura", "Ajuste velocidade e o que o NetScope verifica em cada aparelho", 560)
        self.opts = dict(opts)
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(8)
        self.timeout = QSpinBox()
        self.timeout.setRange(100, 5000)
        self.timeout.setSingleStep(100)
        self.timeout.setSuffix(" ms")
        self.timeout.setValue(opts["timeout_ms"])
        self.attempts = QSpinBox()
        self.attempts.setRange(1, 5)
        self.attempts.setValue(opts["attempts"])
        self.conc = QSpinBox()
        self.conc.setRange(16, 1024)
        self.conc.setSingleStep(16)
        self.conc.setValue(opts["concurrency"])
        g.addWidget(label("Tempo de espera", wrap=False), 0, 0)
        g.addWidget(self.timeout, 0, 1)
        g.addWidget(label("Tentativas de ping", wrap=False), 1, 0)
        g.addWidget(self.attempts, 1, 1)
        g.addWidget(label("Conexões simultâneas", wrap=False), 2, 0)
        g.addWidget(self.conc, 2, 1)
        g.setColumnStretch(2, 1)
        self.body.addWidget(section("Velocidade"))
        self.body.addLayout(g)
        self.body.addWidget(label("Redes Wi-Fi lentas ou aparelhos em economia de energia podem precisar de mais tempo de espera.", muted=True))

        self.body.addWidget(section("Portas verificadas"))
        self.ports = QLineEdit(", ".join(str(p) for p in opts["ports"]))
        self.ports.setPlaceholderText("ex.: 21, 22, 80, 443, 445, 3389, 8000-8100")
        self.body.addWidget(self.ports)
        self.body.addWidget(label("Separe por vírgula; use hífen para faixas. Padrão: " +
                                  ", ".join(map(str, probes.DEFAULT_PORTS)), muted=True))
        self.err = label("", danger=True)
        self.body.addWidget(self.err)

        self.body.addWidget(section("Detecção"))
        self.checks = {}
        items = [("arp_discovery", "Detectar por ARP aparelhos que bloqueiam ping (mesma rede)"),
                 ("tcp_discovery", "Detectar por portas TCP aparelhos de outras redes que bloqueiam ping"),
                 ("netbios", "Nomes NetBIOS (Windows, Samba) e grupo de trabalho"),
                 ("mdns", "Nomes mDNS (.local: celulares, Mac, Linux, impressoras)"),
                 ("dns", "Nomes pelo DNS reverso"),
                 ("http_titles", "Título das páginas web"),
                 ("banners", "Versão de SSH, FTP e VNC"),
                 ("smb_shares", "Listar compartilhamentos de rede"),
                 ("snmp", "SNMP: modelo, local e tinta/toner de impressoras, roteadores e switches"),
                 ("upnp", "UPnP: nome e modelo de TVs, roteadores, NAS e aparelhos de mídia"),
                 ("conflicts", "Procurar conflitos de IP (precisa do modo avançado, na aba Monitor)"),
                 ("show_dead", "Mostrar também os endereços sem resposta")]
        for k, t in items:
            c = QCheckBox(t)
            c.setChecked(bool(opts.get(k)))
            self.checks[k] = c
            self.body.addWidget(c)
        row = QHBoxLayout()
        row.addWidget(label("Comunidade SNMP", wrap=False))
        self.community = QLineEdit(opts.get("snmp_community", "public"))
        self.community.setPlaceholderText("public")
        self.community.setMaximumWidth(200)
        row.addWidget(self.community)
        row.addWidget(label("(somente leitura; quase todos usam “public”)", muted=True), 1)
        self.body.addLayout(row)
        rst = btn("Restaurar padrões", "cancel", self._defaults)
        self.foot.insertWidget(0, rst)
        self.add_buttons("SALVAR", "blue")

    def _defaults(self):
        from .scanner import DEFAULTS
        self.timeout.setValue(DEFAULTS["timeout_ms"])
        self.attempts.setValue(DEFAULTS["attempts"])
        self.conc.setValue(DEFAULTS["concurrency"])
        self.ports.setText(", ".join(map(str, DEFAULTS["ports"])))
        for k, c in self.checks.items():
            c.setChecked(bool(DEFAULTS[k]))
        self.community.setText("public")

    def accept(self):
        ports = parse_ports(self.ports.text())
        if ports is None:
            self.err.setText("Lista de portas inválida.")
            return
        if len(ports) > 2000:
            self.err.setText("Use no máximo 2.000 portas por aparelho (para varrer mais, use “Varrer portas” no aparelho).")
            return
        self.opts.update(timeout_ms=self.timeout.value(), attempts=self.attempts.value(),
                         concurrency=self.conc.value(), ports=ports,
                         snmp_community=self.community.text().strip() or "public")
        for k, c in self.checks.items():
            self.opts[k] = c.isChecked()
        super().accept()


def parse_ports(text, limit=65535):
    res = set()
    for tok in text.replace(";", ",").replace(" ", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        try:
            if "-" in tok:
                a, b = (int(x) for x in tok.split("-", 1))
                if a > b:
                    a, b = b, a
                if a < 1 or b > 65535:
                    return None
                res.update(range(a, b + 1))
            else:
                p = int(tok)
                if not 1 <= p <= 65535:
                    return None
                res.add(p)
        except ValueError:
            return None
        if len(res) > limit:
            break
    return sorted(res)


# ===================================================================== console (ping, traceroute, pkexec)
class ConsoleDialog(ScopeDialog):
    finished = Signal(int)

    def __init__(self, parent, title, subtitle, program, args, autoclose_ok=False, env_clean=True):
        super().__init__(parent, title, subtitle, 640)
        self.resize(720, 460)
        self.out = QPlainTextEdit()
        self.out.setObjectName("Console")
        self.out.setReadOnly(True)
        self.out.setMinimumHeight(280)
        self.body.addWidget(self.out, 1)
        self.state = label("Executando…", muted=True)
        self.foot.insertWidget(0, self.state, 1)
        self.stop_b = btn("PARAR", "danger", self._stop)
        self.stop_b.setMinimumWidth(120)
        self.foot.addWidget(self.stop_b)
        c = btn("FECHAR", "cancel", self.reject)
        c.setMinimumWidth(120)
        self.foot.addWidget(c)
        self.autoclose_ok = autoclose_ok
        self.rc = None
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        if env_clean:
            from PySide6.QtCore import QProcessEnvironment
            pe = QProcessEnvironment()
            for k, v in actions._env().items():
                pe.insert(k, v)
            pe.insert("LC_ALL", "C.UTF-8")
            self.proc.setProcessEnvironment(pe)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._done)
        self.proc.errorOccurred.connect(lambda e: self._append(f"\n[erro ao iniciar {program}: {e}]\n"))
        self._append(f"$ {program} {' '.join(args)}\n")
        self.proc.start(program, args)

    def _append(self, t):
        self.out.moveCursor(self.out.textCursor().MoveOperation.End)
        self.out.insertPlainText(t)
        self.out.ensureCursorVisible()

    def _read(self):
        self._append(bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace"))

    def _stop(self):
        if self.proc.state() != QProcess.NotRunning:
            self.proc.terminate()
            QTimer.singleShot(1500, self.proc.kill)

    def _done(self, code, status):
        self.rc = code
        self.stop_b.setEnabled(False)
        if code == 0:
            self.state.setText("✓ Concluído")
            self.state.setStyleSheet(css("color: #a4d007;"))
        else:
            self.state.setText(f"Encerrado (código {code})")
            self.state.setStyleSheet(css("color: #ffcf6b;"))
        self.finished.emit(code)
        if code == 0 and self.autoclose_ok:
            QTimer.singleShot(900, self.accept)

    def reject(self):
        self._stop()
        super().reject()


def ping_dialog(parent, ip):
    return ConsoleDialog(parent, "Ping contínuo", f"Enviando ping para {ip} — clique em PARAR para encerrar",
                         "ping", ["-n", ip])


def trace_dialog(parent, ip):
    if shutil.which("traceroute"):
        return ConsoleDialog(parent, "Traceroute", f"Caminho até {ip}", "traceroute", ["-n", "-w", "2", "-q", "1", ip])
    return ConsoleDialog(parent, "Traceroute", f"Caminho até {ip} (tracepath)", "tracepath", ["-n", ip])


# ===================================================================== varredura de portas
class _PortBridge(QObject):
    found = Signal(int, str, str)
    progress = Signal(int, int)
    done = Signal()


class PortScanDialog(ScopeDialog):
    def __init__(self, parent, host):
        super().__init__(parent, "Varrer portas", (f"{host.name} · " if host.name else "") + host.ip, 620)
        self.resize(660, 520)
        self.host = host
        row = QHBoxLayout()
        self.ports = QLineEdit("1-1024, 1433, 1883, 3000, 3306, 3389, 5000, 5432, 5900, 8000-8100, 8443, 9000, 9100, 32400")
        row.addWidget(self.ports, 1)
        self.go = btn("VARRER", "green", self._start)
        self.go.setMinimumWidth(120)
        row.addWidget(self.go)
        self.body.addWidget(label("Portas (vírgula e faixas com hífen; 1-65535 para todas):", muted=True))
        self.body.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.body.addWidget(self.bar)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["PORTA", "SERVIÇO", "INFORMAÇÃO"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 80)
        self.table.setColumnWidth(1, 120)
        self.table.setMinimumHeight(240)
        self.body.addWidget(self.table, 1)
        self.state = label("", muted=True)
        self.foot.insertWidget(0, self.state, 1)
        c = btn("FECHAR", "cancel", self.reject)
        c.setMinimumWidth(120)
        self.foot.addWidget(c)
        self.stop = threading.Event()
        self.br = _PortBridge()
        self.br.found.connect(self._found)
        self.br.progress.connect(lambda d, t: (self.bar.setValue(int(100 * d / max(1, t))),
                                               self.state.setText(f"{d} de {t} portas · {self.table.rowCount()} abertas")))
        self.br.done.connect(self._done)
        self.err = label("", danger=True)
        self.body.addWidget(self.err)

    def _start(self):
        ports = parse_ports(self.ports.text())
        if not ports:
            self.err.setText("Lista de portas inválida.")
            return
        self.err.setText("")
        self.table.setRowCount(0)
        self.go.setEnabled(False)
        self.stop.clear()
        threading.Thread(target=self._run, args=(ports,), daemon=True).start()

    def _run(self, ports):
        ip = self.host.ip
        total = len(ports)
        cnt = {"n": 0}

        async def one(p, sem):
            async with sem:
                if self.stop.is_set():
                    return
                if await probes.tcp_open(ip, p, 0.8):
                    info = ""
                    if p in probes.HTTP_PORTS or p in probes.HTTPS_PORTS or p not in probes.SERVICE_NAMES:
                        hi = await probes.http_info(ip, p, p in probes.HTTPS_PORTS, 2.0)
                        info = hi.get("title") or hi.get("server") or ""
                    if not info:
                        info = await probes.banner(ip, p, 1.2)
                    self.br.found.emit(p, probes.service_name(p), info)
                cnt["n"] += 1
                if cnt["n"] % 25 == 0 or cnt["n"] == total:
                    self.br.progress.emit(cnt["n"], total)

        async def main():
            sem = asyncio.Semaphore(400)
            await asyncio.gather(*(one(p, sem) for p in ports))

        try:
            asyncio.run(main())
        finally:
            self.br.done.emit()

    def _found(self, p, name, info):
        r = self.table.rowCount()
        self.table.insertRow(r)
        it = QTableWidgetItem()
        it.setData(Qt.DisplayRole, p)
        self.table.setItem(r, 0, it)
        self.table.setItem(r, 1, QTableWidgetItem(name))
        self.table.setItem(r, 2, QTableWidgetItem(info))
        self.table.sortItems(0)

    def _done(self):
        self.go.setEnabled(True)
        self.bar.setValue(100)
        self.state.setText(f"Concluído · {self.table.rowCount()} portas abertas")

    def reject(self):
        self.stop.set()
        super().reject()


# ===================================================================== renomear / comentar
class LabelDialog(ScopeDialog):
    def __init__(self, parent, host):
        super().__init__(parent, "Renomear aparelho", f"{host.ip} · {host.mac.upper() or 'sem MAC'}", 460)
        self.body.addWidget(QLabel("Nome personalizado"))
        self.name = QLineEdit(host.custom_name)
        self.name.setPlaceholderText(host.netbios or host.mdns or host.dns or "ex.: Caixa 01, Impressora do estoque")
        self.body.addWidget(self.name)
        self.body.addWidget(QLabel("Comentário"))
        self.comment = QLineEdit(host.comment)
        self.comment.setPlaceholderText("ex.: fica no balcão do açougue")
        self.body.addWidget(self.comment)
        self.body.addWidget(label("O nome fica guardado pelo MAC do aparelho e continua valendo se o IP mudar.", muted=True))
        self.add_buttons("SALVAR", "blue")


# ===================================================================== Wake-on-LAN manual
class WolDialog(ScopeDialog):
    def __init__(self, parent, mac="", broadcast="255.255.255.255"):
        super().__init__(parent, "Wake-on-LAN", "Liga um computador pela rede (precisa estar ativado na BIOS/placa de rede)", 480)
        g = QGridLayout()
        self.mac = QLineEdit(mac)
        self.mac.setPlaceholderText("AA:BB:CC:DD:EE:FF")
        self.bc = QLineEdit(broadcast)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(9)
        g.addWidget(QLabel("MAC"), 0, 0)
        g.addWidget(self.mac, 0, 1)
        g.addWidget(QLabel("Broadcast"), 1, 0)
        g.addWidget(self.bc, 1, 1)
        g.addWidget(QLabel("Porta"), 2, 0)
        g.addWidget(self.port, 2, 1)
        self.body.addLayout(g)
        self.err = label("", danger=True)
        self.body.addWidget(self.err)
        self.add_buttons("ENVIAR", "green")

    def accept(self):
        try:
            actions.magic_packet(self.mac.text())
        except ValueError:
            self.err.setText("MAC inválido.")
            return
        super().accept()


# ===================================================================== desligar / reiniciar remoto
class _ShutBridge(QObject):
    done = Signal(bool, str)


class ShutdownDialog(ScopeDialog):
    def __init__(self, parent, host):
        super().__init__(parent, "Desligar ou reiniciar", f"{host.display_name} · {host.ip} (Windows / Samba)", 500)
        self.host = host
        self.grp = QButtonGroup(self)
        row = QHBoxLayout()
        for i, t in enumerate(("Desligar", "Reiniciar", "Cancelar desligamento agendado")):
            r = QRadioButton(t)
            self.grp.addButton(r, i)
            row.addWidget(r)
            if i == 0:
                r.setChecked(True)
        row.addStretch(1)
        self.body.addLayout(row)
        g = QGridLayout()
        g.setVerticalSpacing(8)
        self.user = QLineEdit()
        self.user.setPlaceholderText("Administrador")
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.dom = QLineEdit(host.workgroup if host.workgroup not in ("WORKGROUP", "") else "")
        self.dom.setPlaceholderText("opcional")
        self.delay = QSpinBox()
        self.delay.setRange(0, 3600)
        self.delay.setValue(30)
        self.delay.setSuffix(" s")
        self.msg = QLineEdit("O computador será desligado pelo administrador da rede.")
        for r, (t, w) in enumerate((("Usuário", self.user), ("Senha", self.pw), ("Domínio", self.dom),
                                    ("Aguardar", self.delay), ("Mensagem", self.msg))):
            g.addWidget(QLabel(t), r, 0)
            g.addWidget(w, r, 1)
        self.body.addLayout(g)
        self.force = QCheckBox("Fechar programas abertos à força (trabalho não salvo será perdido)")
        self.force.setChecked(True)
        self.body.addWidget(self.force)
        self.warn = label("Quem estiver usando o computador perde o que não salvou. Confira se é o aparelho certo.",
                          danger=True)
        self.body.addWidget(self.warn)
        self.confirm = QCheckBox(f"Confirmo que quero agir em {host.display_name} ({host.ip})")
        self.body.addWidget(self.confirm)
        self.state = label("", muted=True)
        self.body.addWidget(self.state)
        self.add_buttons("DESLIGAR", "danger")
        self.ok.setEnabled(False)
        self.confirm.toggled.connect(self._upd)
        self.user.textChanged.connect(self._upd)
        self.grp.idToggled.connect(lambda *_: self._upd())
        self.br = _ShutBridge()
        self.br.done.connect(self._done)

    def _upd(self):
        mode = self.grp.checkedId()
        self.ok.setText(("DESLIGAR", "REINICIAR", "CANCELAR AGENDAMENTO")[mode])
        self.ok.setProperty("kind", "blue" if mode == 2 else "danger")
        self.ok.style().unpolish(self.ok)
        self.ok.style().polish(self.ok)
        for w in (self.delay, self.msg, self.force):
            w.setEnabled(mode != 2)
        self.ok.setEnabled(bool(self.user.text().strip()) and (self.confirm.isChecked() or mode == 2))

    def accept(self):
        mode = self.grp.checkedId()
        self.ok.setEnabled(False)
        self.state.setText("Enviando comando…")
        args = dict(ip=self.host.ip, user=self.user.text().strip(), password=self.pw.text(), domain=self.dom.text().strip(),
                    reboot=mode == 1, timeout=self.delay.value(), message=self.msg.text(), force=self.force.isChecked(),
                    abort=mode == 2)
        threading.Thread(target=lambda: self.br.done.emit(*actions.remote_shutdown(**args)), daemon=True).start()

    def _done(self, ok, text):
        if ok:
            self.state.setText("✓ " + ({0: "Desligamento", 1: "Reinício"}.get(self.grp.checkedId(), "Cancelamento") + " enviado."))
            self.state.setStyleSheet(css("color: #a4d007;"))
            QTimer.singleShot(1400, super().accept)
        else:
            self.state.setText("✕ " + text)
            self.state.setStyleSheet(css("color: #ff6b6b;"))
            self._upd()
