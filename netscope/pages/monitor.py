"""Aba MONITOR: vigia a rede continuamente e lista os eventos (quedas, aparelhos novos, conflitos, DHCP, internet)."""
import os
import re
import threading
import time

from PySide6.QtCore import Qt, QTimer, QObject, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem, QComboBox, QSplitter,
                               QAbstractItemView, QSpinBox, QLineEdit, QCheckBox, QGridLayout, QFileDialog, QLabel)

from scopekit.ui import btn, label, section, vsep, repolish, ask, message, ScopeDialog, clear_layout, tx
from .. import monitor as M, net, store, oui, icons, notifier
from ..advanced import HELPER
from scopekit import anim, theme
from scopekit.theme import c as tc, css

LEVEL = {"error": (tc("#ff6b6b"), "conflict"), "warn": (tc("#ffcf6b"), "arp"), "ok": (tc("#a4d007"), "on"), "info": (tc("#66c0f4"), "new")}
KIND_TXT = {"favorito": "Favorito", "roteador": "Roteador", "internet": "Internet", "novo": "Aparelho novo",
            "conflito": "Conflito de IP", "dhcp": "DHCP", "mac": "Troca de aparelho", "monitor": "Monitor"}
FILTERS = [("Todos os eventos", None), ("Quedas e retornos", ("favorito", "roteador", "internet")),
           ("Aparelhos novos", ("novo", "mac")), ("Conflitos de IP", ("conflito",)), ("DHCP", ("dhcp",)),
           ("Somente problemas", "problems")]


class _Br(QObject):
    done = Signal(bool, str)
    dhcp = Signal(object)


class Card(QWidget):
    def __init__(self, title):
        super().__init__()
        self.setObjectName("Card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(2)
        v.addWidget(section(title))
        self.value = QLabel("—")
        self.value.setObjectName("BigNum")
        v.addWidget(self.value)
        self.sub = label("", muted=True)
        v.addWidget(self.sub)

    def set(self, value, sub="", color=None):
        if re.sub(r"[\d.,]", "", value) != re.sub(r"[\d.,]", "", self.value.text()) and self.isVisible():
            anim.fade_in(self.value, anim.LONG)  # estado novo entra suavemente (só números mudando: sem piscar)
        self.value.setText(value)
        self.value.setStyleSheet(f"color:{color};" if color else "")
        self.sub.setText(sub)
        accent = color if color and color != tc("#ffffff") else None
        if theme.is_breeze():
            # no Breeze: contorno inteiro levemente tingido com a cor do estado
            P = theme.pal()
            self.setStyleSheet(f"#Card {{ border: 1px solid {theme.mix(P['border'], accent, 0.65)}; }}" if accent else "")
        else:
            self.setStyleSheet(f"#Card {{ border-left: 3px solid {accent or tc('#2a3f5a')}; }}")


class MonitorPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.mon = win.monitor
        self.br = _Br()
        self.br.done.connect(self._adv_done)
        self.br.dhcp.connect(self._dhcp_done)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        tb = QWidget()
        tb.setObjectName("Toolbar")
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(14, 9, 14, 9)
        tl.setSpacing(8)
        self.toggle_b = btn("▶  INICIAR MONITOR", "green", self.toggle)
        self.toggle_b.setMinimumWidth(190)
        tl.addWidget(self.toggle_b)
        self.state = label("", muted=True, wrap=False)
        tl.addWidget(self.state, 1)
        tl.addWidget(btn("⟳ Verificar agora", "tool", self.check_now))
        tl.addWidget(btn("⚙ Configurar", "tool", self.configure))
        tl.addWidget(vsep())
        tl.addWidget(btn("⇩ Exportar", "tool", self.export))
        tl.addWidget(btn("✕ Limpar eventos", "tool", self.clear))
        lay.addWidget(tb)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 14, 16, 12)
        bl.setSpacing(12)
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.c_inet = Card("Internet")
        self.c_gw = Card("Roteador")
        self.c_fav = Card("Favoritos")
        self.c_net = Card("Aparelhos na rede")
        self.c_sec = Card("Segurança")
        for c in (self.c_inet, self.c_gw, self.c_fav, self.c_net, self.c_sec):
            cards.addWidget(c, 1)
        bl.addLayout(cards)

        self.adv = QWidget()
        self.adv.setObjectName("Card")
        al = QHBoxLayout(self.adv)
        al.setContentsMargins(14, 8, 10, 8)
        self.adv_text = label("")
        self.adv_text.setTextFormat(Qt.RichText)
        al.addWidget(self.adv_text, 1)
        self.adv_b = btn("ATIVAR MODO AVANÇADO", "blue", self.enable_advanced,
                         tip="Pede a senha de administrador uma vez; vale até fechar o NetScope")
        al.addWidget(self.adv_b)
        bl.addWidget(self.adv)

        sp = QSplitter(Qt.Horizontal)
        sp.setChildrenCollapsible(False)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        hr = QHBoxLayout()
        hr.addWidget(section("Eventos"))
        hr.addStretch(1)
        self.filter = QComboBox()
        for t, _ in FILTERS:
            self.filter.addItem(t)
        self.filter.currentIndexChanged.connect(self.reload_events)
        hr.addWidget(self.filter)
        ll.addLayout(hr)
        self.events = QTreeWidget()
        self.events.setHeaderLabels([tx(x) for x in ["", "QUANDO", "TIPO", "EVENTO", "DETALHES"]])
        self.events.setRootIsDecorated(False)
        self.events.setAlternatingRowColors(True)
        self.events.setSelectionMode(QAbstractItemView.SingleSelection)
        self.events.setWordWrap(True)
        for c, w in enumerate((30, 120, 120, 250, 400)):
            self.events.setColumnWidth(c, w)
        self.events.itemDoubleClicked.connect(self._open_event)
        ll.addWidget(self.events, 1)
        sp.addWidget(left)

        right = QWidget()
        right.setMinimumWidth(320)
        right.setMaximumWidth(420)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(10, 0, 0, 0)
        rl.addWidget(section("Servidores DHCP"))
        rl.addWidget(label("Só o roteador (ou o servidor oficial) deveria distribuir endereços. Um segundo servidor "
                           "faz aparelhos receberem IP errado e ficarem sem internet.", muted=True))
        self.dhcp_box = QVBoxLayout()
        self.dhcp_box.setSpacing(6)
        rl.addLayout(self.dhcp_box)
        self.dhcp_b = btn("VERIFICAR DHCP AGORA", None, self.check_dhcp)
        rl.addWidget(self.dhcp_b)
        rl.addStretch(1)
        sp.addWidget(right)
        sp.setStretchFactor(0, 1)
        sp.setSizes([900, 360])
        bl.addWidget(sp, 1)
        lay.addWidget(body, 1)

        self.mon.event.connect(self._on_event)
        self.mon.changed.connect(self.refresh)
        self.t = QTimer(self)
        self.t.timeout.connect(self.refresh)
        self.t.start(10000)
        self.reload_events()
        self.refresh()

    # ------------------------------------------------------------ estado
    def toggle(self):
        if self.mon.running:
            self.mon.stop()
        else:
            self.mon.start()
        self.refresh()

    def refresh(self):
        m = self.mon
        cfg = m.cfg
        if m.running:
            self.toggle_b.setText("■  PARAR MONITOR")
            self.toggle_b.setProperty("kind", "danger")
            nxt = ""
            if m.busy_cycle:
                nxt = "varrendo agora…"
            elif m.next_cycle_at:
                left = max(0, int(m.next_cycle_at - time.time()))
                nxt = f"próxima varredura em {left // 60}:{left % 60:02d}"
            last = time.strftime("%H:%M", time.localtime(m.last_cycle["ts"])) if m.last_cycle else "—"
            self.state.setText(f"● Ativo em {m.range_text()} · a cada {cfg['interval_min']} min · última {last} · {nxt}")
            self.state.setStyleSheet(css("color:#a4d007;"))
        else:
            self.toggle_b.setText("▶  INICIAR MONITOR")
            self.toggle_b.setProperty("kind", "green")
            self.state.setText("Parado. Favoritos, roteador e internet continuam sendo medidos a cada minuto "
                               "(para o histórico), mas sem alertas.")
            self.state.setStyleSheet("")
        repolish(self.toggle_b)

        def st(d):
            if d.get("online") is None:
                return "…", "medindo", None
            if d["online"]:
                lat = d.get("lat")
                return "Online", (f"{lat:.0f} ms" if lat is not None else "responde") + _since(d), tc("#a4d007")
            return "Fora do ar", _since(d, "há"), tc("#ff6b6b")

        v, s, c = st(m.inet)
        self.c_inet.set(v, s, c)
        v, s, c = st(m.gw)
        self.c_gw.set(v, (m.gw.get("ip") or "sem gateway") + " · " + s, c)
        favs = self.win.favorites.favs
        on = sum(1 for k, x in m.fav_state.items() if x.get("online"))
        off = [x for x in m.fav_state.values() if x.get("online") is False]
        self.c_fav.set(f"{on}/{len(favs)}" if favs else "—", (f"{len(off)} fora do ar" if off else "todos online")
                       if favs else "nenhum favorito", tc("#ff6b6b") if off else tc("#a4d007") if favs else None)
        if m.last_cycle:
            self.c_net.set(str(m.last_cycle["alive"]), f"na varredura das {time.strftime('%H:%M', time.localtime(m.last_cycle['ts']))}")
        else:
            self.c_net.set("—", "inicie o monitor")
        probs = []
        if m.conflicts:
            probs.append(f"{len(m.conflicts)} conflito(s) de IP")
        bad = self._bad_dhcp()
        if bad:
            probs.append(f"{len(bad)} DHCP não autorizado")
        if probs:
            self.c_sec.set("Atenção", " · ".join(probs), tc("#ff6b6b"))
        elif HELPER.active and (m.last_cycle or m.last_dhcp):
            self.c_sec.set("OK", "sem conflitos" + (" · DHCP ok" if m.last_dhcp else ""), tc("#a4d007"))
        else:
            self.c_sec.set("—", "precisa do modo avançado" if not HELPER.active else "aguardando varredura")
        # modo avançado
        if HELPER.active:
            how = "app rodando como administrador" if HELPER.local else "autorizado nesta sessão"
            self.adv_text.setText(css(f"<b style='color:#a4d007'>✓ Modo avançado ativo</b> ({how}): conflito de IP e "
                                  "servidores DHCP estão sendo verificados."))
            self.adv_b.hide()
        else:
            av = HELPER.availability()
            extra = "" if av == "ok" else css(f" <span style='color:#ffcf6b'>{av}</span>")
            self.adv_text.setText("<b>Modo avançado desativado.</b> Para detectar <b>conflito de IP</b> e "
                                  "<b>servidor DHCP sobrando</b> o NetScope precisa da senha de administrador "
                                  "(uma vez por sessão)." + extra)
            self.adv_b.show()
            self.adv_b.setEnabled(av == "ok")
        self.dhcp_b.setEnabled(HELPER.active)
        self._render_dhcp()
        self.win.refresh_pill()

    def _bad_dhcp(self):
        d = self.mon.last_dhcp
        if not d:
            return []
        auth = M.settings().get("authorized_dhcp", [])
        return [o for o in d.get("offers", []) if o["server"] not in auth]

    def _render_dhcp(self):
        clear_layout(self.dhcp_box)
        d = self.mon.last_dhcp
        if not HELPER.active and not d:
            self.dhcp_box.addWidget(label("Ative o modo avançado para verificar.", muted=True))
            return
        if not d:
            self.dhcp_box.addWidget(label("Ainda não verificado.", muted=True))
            return
        if d.get("error"):
            self.dhcp_box.addWidget(label("Erro: " + d["error"], danger=True))
        offers = d.get("offers", [])
        auth = M.settings().get("authorized_dhcp", [])
        when = time.strftime("%H:%M", time.localtime(d["ts"]))
        self.dhcp_box.addWidget(label(f"{len(offers)} servidor(es) responderam às {when}", muted=True))
        for o in offers:
            ok = o["server"] in auth
            w = QWidget()
            w.setObjectName("Card")
            w.setStyleSheet(css("" if ok else "#Card { border:1px solid #8f2424; background:#2a1a1e; }"))
            v = QVBoxLayout(w)
            v.setContentsMargins(10, 8, 10, 8)
            v.setSpacing(2)
            t = QLabel(("✓ " if ok else "⚠ ") + o["server"] + ("  ·  autorizado" if ok else "  ·  NÃO AUTORIZADO"))
            t.setStyleSheet(f"color:{'#a4d007' if ok else tc("#ff6b6b")}; font-weight:700; border:none; background:transparent;")
            v.addWidget(t)
            mac = o.get("src_mac", "")
            det = f"{mac.upper()} · {oui.vendor(mac) or 'fabricante desconhecido'}<br>Oferece {o.get('yiaddr')} · " \
                  f"roteador {o.get('router', '?')} · DNS {', '.join(o.get('dns', [])) or '?'}"
            dl = label(det, muted=True)
            dl.setTextFormat(Qt.RichText)
            dl.setStyleSheet("border:none; background:transparent;")
            v.addWidget(dl)
            b = btn("Remover autorização" if ok else "Marcar como autorizado", "tool",
                    lambda _=False, s=o["server"], a=ok: self.authorize(s, not a))
            b.setMinimumHeight(28)
            v.addWidget(b, 0, Qt.AlignLeft)
            self.dhcp_box.addWidget(w)

    def authorize(self, server, on):
        cfg = M.settings()
        auth = [x for x in cfg.get("authorized_dhcp", []) if x != server]
        if on:
            auth.append(server)
        cfg["authorized_dhcp"] = auth
        M.save_settings(cfg)
        self.mon.cfg = cfg
        self.refresh()

    # ------------------------------------------------------------ ações
    def check_now(self):
        if self.mon.running:
            self.mon.cycle()
        self.mon.pulse()
        self.win.toast("Verificando…")

    def enable_advanced(self):
        self.adv_b.setEnabled(False)
        self.adv_b.setText("AGUARDANDO SENHA…")
        threading.Thread(target=lambda: self.br.done.emit(HELPER.start(), HELPER.last_error), daemon=True).start()

    def _adv_done(self, ok, err):
        self.adv_b.setText("ATIVAR MODO AVANÇADO")
        if ok:
            self.win.toast("Modo avançado ativado")
            if self.mon.running:
                self.mon.cycle()
            else:
                self.check_dhcp()
        elif err:
            message(self, "Modo avançado", "Não foi possível ativar o modo avançado.", "warn", err)
        self.refresh()

    def check_dhcp(self):
        ifs = net.interfaces()
        rng = self.mon.range_text()
        ips, _ = net.parse_targets(rng)
        ifc = net.iface_for(ips[0], ifs) if ips else (ifs[0] if ifs else None)
        if not ifc:
            return
        self.dhcp_b.setEnabled(False)
        self.dhcp_b.setText("VERIFICANDO…")
        threading.Thread(target=lambda: self.br.dhcp.emit(HELPER.dhcp(ifc["name"], 4.0)), daemon=True).start()

    def _dhcp_done(self, d):
        self.dhcp_b.setText("VERIFICAR DHCP AGORA")
        if d is None:
            message(self, "DHCP", "O modo avançado não respondeu. Ative de novo.", "warn")
            self.refresh()
            return
        self.mon.check_dhcp_result(d)

    def configure(self):
        d = MonitorDialog(self, M.settings())
        if d.exec():
            M.save_settings(d.cfg)
            set_autostart(d.cfg["autostart"])
            self.mon.reconfigure()

    # ------------------------------------------------------------ eventos
    def _on_event(self, ev):
        self._add_event(ev, top=True)
        self.refresh()

    def _match(self, ev):
        f = FILTERS[self.filter.currentIndex()][1]
        if f is None:
            return True
        if f == "problems":
            return ev["level"] in ("error", "warn")
        return ev["kind"] in f

    def _add_event(self, ev, top=False):
        if not self._match(ev):
            return
        col, dot = LEVEL.get(ev["level"], LEVEL["info"])
        it = QTreeWidgetItem(["", time.strftime("%d/%m %H:%M:%S", time.localtime(ev["ts"])),
                              KIND_TXT.get(ev["kind"], ev["kind"]), ev["title"], ev["detail"]])
        it.setIcon(0, icons.dot_icon(dot))
        it.setForeground(3, QColor(col))
        it.setToolTip(4, ev["detail"])
        it.setData(0, Qt.UserRole, ev)
        if top:
            self.events.insertTopLevelItem(0, it)
        else:
            self.events.addTopLevelItem(it)

    def reload_events(self):
        self.events.clear()
        for ev in self.mon.db.events(1000):
            self._add_event(ev)

    def _open_event(self, it, col):
        ev = it.data(0, Qt.UserRole)
        if ev and ev.get("ip"):
            p = self.win.scan_page
            if ev["ip"] in p.tree.hosts:
                self.win.go("scan")
                p.tree.select_ip(ev["ip"])

    def clear(self):
        if ask(self, "Limpar eventos", "Apagar todos os eventos do monitor?", "APAGAR", "danger"):
            self.mon.db.clear_events()
            self.reload_events()

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar eventos", os.path.expanduser("~/eventos-netscope.csv"),
                                              "Planilha CSV (*.csv)")
        if not path:
            return
        import csv
        with open(path if path.endswith(".csv") else path + ".csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Data/hora", "Nível", "Tipo", "Evento", "Detalhes", "IP", "MAC"])
            for ev in self.mon.db.events(100000):
                w.writerow([time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(ev["ts"])), ev["level"],
                            KIND_TXT.get(ev["kind"], ev["kind"]), ev["title"], ev["detail"], ev["ip"], ev["mac"]])
        self.win.toast("Eventos exportados")


def _since(d, prefix="desde"):
    s = d.get("since")
    if not s:
        return ""
    return f" · {prefix} {time.strftime('%H:%M' if time.time() - s < 86400 else '%d/%m %H:%M', time.localtime(s))}"


# ===================================================================== configuração
class MonitorDialog(ScopeDialog):
    def __init__(self, parent, cfg):
        super().__init__(parent, "Configurar monitor", "O que vigiar e como avisar", 560)
        self.cfg = dict(cfg)
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(8)
        self.interval = QSpinBox()
        self.interval.setRange(1, 120)
        self.interval.setSuffix(" min")
        self.interval.setValue(int(cfg["interval_min"]))
        self.range = QLineEdit(cfg.get("range", ""))
        self.range.setPlaceholderText(f"vazio = a faixa da aba Varredura ({store.settings().get('last_range') or net.suggested_range()})")
        self.misses = QSpinBox()
        self.misses.setRange(1, 10)
        self.misses.setValue(int(cfg.get("misses", 2)))
        self.misses.setSuffix(" verificações")
        g.addWidget(QLabel("Varrer a rede a cada"), 0, 0)
        g.addWidget(self.interval, 0, 1)
        g.addWidget(QLabel("Faixa vigiada"), 1, 0)
        g.addWidget(self.range, 1, 1)
        g.addWidget(QLabel("Avisar queda após"), 2, 0)
        g.addWidget(self.misses, 2, 1)
        g.setColumnStretch(1, 1)
        self.body.addWidget(section("Frequência"))
        self.body.addLayout(g)
        self.body.addWidget(label("Favoritos, roteador e internet são verificados a cada minuto. "
                                  "“Avisar queda após 2 verificações” evita alarme falso por uma oscilação.", muted=True))
        self.body.addWidget(section("Alertas"))
        self.checks = {}
        for k, t in (("alert_fav", "Favorito caiu ou voltou"),
                     ("alert_internet", "Internet ou roteador caiu ou voltou"),
                     ("alert_new", "Aparelho desconhecido entrou na rede"),
                     ("alert_conflict", "Conflito de IP (modo avançado)"),
                     ("alert_dhcp", "Servidor DHCP não autorizado (modo avançado)")):
            c = QCheckBox(t)
            c.setChecked(bool(cfg.get(k)))
            self.checks[k] = c
            self.body.addWidget(c)
        self.body.addWidget(section("Avisos e inicialização"))
        for k, t in (("notify", "Mostrar notificação na área de trabalho"),
                     ("autostart", "Abrir o NetScope minimizado ao entrar no sistema e iniciar o monitor"),
                     ("advanced_on_start", "Pedir o modo avançado ao abrir (a senha é pedida ao entrar)")):
            c = QCheckBox(t)
            c.setChecked(bool(cfg.get(k)))
            self.checks[k] = c
            self.body.addWidget(c)
        if not notifier.available():
            self.body.addWidget(label("Para notificações instale o pacote indicado na aba Diagnóstico (notify-send).",
                                      danger=True))
        test = btn("Testar notificação", "cancel", lambda: notifier.notify(
            "NetScope", "As notificações do monitor vão aparecer assim.", force=True,
            targets=[("default", "Abrir", "mon")]) or self.win_toast())
        self.foot.insertWidget(0, test)
        self.err = label("", danger=True)
        self.body.addWidget(self.err)
        self.add_buttons("SALVAR", "blue")

    def win_toast(self):
        self.err.setText("Não foi possível notificar (notificações desligadas ou sem notify-send/gdbus).")

    def accept(self):
        r = self.range.text().strip()
        if r:
            ips, errs = net.parse_targets(r)
            if errs or not ips:
                self.err.setText("Faixa inválida: " + "; ".join(errs[:2]))
                return
        self.cfg.update(interval_min=self.interval.value(), range=r, misses=self.misses.value())
        for k, c in self.checks.items():
            self.cfg[k] = c.isChecked()
        super().accept()


def autostart_path():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart",
                        "netscope.desktop")


def set_autostart(on):
    p = autostart_path()
    if not on:
        try:
            os.remove(p)
        except OSError:
            pass
        return
    exe = os.environ.get("APPIMAGE")
    if exe:
        cmd = f'"{exe}" --minimized'
    else:
        import sys
        cmd = f'"{sys.executable}" "{os.path.abspath(sys.argv[0])}" --minimized'
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=NetScope (monitor)\nComment=Monitor de rede\n"
                f"Exec={cmd}\nIcon=netscope\nTerminal=false\nX-GNOME-Autostart-enabled=true\n")

