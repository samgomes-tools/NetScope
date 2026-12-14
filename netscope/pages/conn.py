"""Aba CONEXÃO: mede a rede interna (até o roteador), a internet e o DNS, mostra o provedor e o DNS em uso,
e diz onde está o problema."""
import csv
import html
import os
import threading
import time

from PySide6.QtCore import Qt, QObject, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QProgressBar, QTreeWidget, QTreeWidgetItem,
                               QAbstractItemView, QLabel, QFileDialog, QScrollArea, QLayout)

from scopekit.ui import btn, label, section, repolish, ask, clear_layout, tx
from .. import conntest, db
from .monitor import Card
from scopekit.theme import c as tc, css

LV = {"ok": (tc("#a4d007"), "✓"), "warn": (tc("#ffcf6b"), "⚠"), "error": (tc("#ff6b6b"), "✕")}


class _Br(QObject):
    progress = Signal(str, str, float, object)
    done = Signal(dict)


def _fmt_ping(p):
    if not p or "sent" not in p:
        return "—", "", None
    if p["recv"] == 0:
        return "Sem resposta", f"{p['sent']} pacotes perdidos", tc("#ff6b6b")
    bad = p["loss"] >= 2 or (p["jitter"] or 0) > 15
    col = tc("#ff6b6b") if bad else tc("#a4d007")
    avg = "< 1 ms" if p["avg"] < 1 else f"{p['avg']:.0f} ms"
    return avg, ("por TCP · " if p.get("tcp") else "") + f"oscilação {p['jitter'] or 0:.0f} ms · perda {p['loss']:.0f}%", col


def provider_text(p):
    """(valor, detalhe) para o cartão do provedor."""
    if not p:
        return "—", ""
    if p.get("error"):
        return "Não identificado", "Sem acesso aos serviços de consulta (ipinfo.io / ip-api.com)."
    name = p.get("name") or p.get("org") or "Desconhecido"
    bits = []
    if p.get("org") and p["org"].lower() != name.lower():
        bits.append(p["org"])
    if p.get("asn"):
        bits.append(p["asn"])
    line2 = []
    if p.get("ip"):
        line2.append(f"IP público {p['ip']}")
    loc = ", ".join(x for x in (p.get("city"), p.get("region")) if x)
    if loc:
        line2.append(loc)
    sub = " · ".join(bits)
    if line2:
        sub += ("<br>" if sub else "") + " · ".join(line2)
    return name, sub


def dns_lines(rep):
    """Texto (rico) com os DNS configurados e o que responde de fato na internet."""
    if not rep or rep.get("error"):
        return "—", "Não foi possível ler a configuração de DNS."
    servers = rep.get("servers") or []
    if not servers:
        return "Nenhum", "Nenhum servidor DNS configurado."
    first = servers[0]
    main = first["name"] if first["name"] not in ("DNS do provedor", "Servidor da rede local") else first["ip"]
    lines = [f"<b style='color:#c7d5e0'>{html.escape(s['ip'])}</b> — {html.escape(s['name'])}" for s in servers[:4]]
    eff = rep.get("effective")
    if eff:
        who = eff.get("name") or eff.get("org") or ""
        lines.append(f"Responde na internet: <b style='color:#c7d5e0'>{html.escape(eff['ip'])}</b>"
                     + (f" ({html.escape(who)})" if who else ""))
        if first["name"].startswith("Roteador") and who:
            main = who
    lines.append(f"<span style='color:#5f6b78'>fonte: {html.escape(rep.get('source', ''))}</span>")
    return main, css("<br>".join(lines))


class ConnPage(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setWidgetResizable(True)
        self.stop = threading.Event()
        self.thread = None
        self.br = _Br()
        self.br.progress.connect(self._progress)
        self.br.done.connect(self._done)
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.setWidget(root)

        tb = QWidget()
        tb.setObjectName("Toolbar")
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(14, 9, 14, 9)
        tl.setSpacing(10)
        self.go_b = btn("▶  INICIAR TESTE", "green", self.toggle)
        self.go_b.setMinimumWidth(170)
        tl.addWidget(self.go_b)
        self.ptext = label("Mede a rede interna, a internet e o DNS e identifica o provedor. Leva cerca de 10 segundos.",
                           muted=True, wrap=False)
        tl.addWidget(self.ptext, 1)
        tl.addWidget(btn("⇩ Exportar histórico", "tool", self.export))
        lay.addWidget(tb)
        self.bar = QProgressBar()
        self.bar.setObjectName("ThinBar")
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(16, 12, 16, 16)
        bl.setSpacing(12)
        self.verdict = QWidget()
        self.verdict.setObjectName("Card")
        self.verdict.setAttribute(Qt.WA_StyledBackground, True)
        self.vl = QVBoxLayout(self.verdict)
        self.vl.setContentsMargins(16, 12, 16, 12)
        self.vl.setSpacing(6)
        self.vl.setSizeConstraint(QLayout.SetMinimumSize)
        bl.addWidget(self.verdict)
        row1 = QHBoxLayout()
        row1.setSpacing(10)
        self.c_lan = Card("Rede interna (roteador)")
        self.c_inet = Card("Internet")
        self.c_dns = Card("Tempo do DNS")
        for c in (self.c_lan, self.c_inet, self.c_dns):
            row1.addWidget(c, 1)
        bl.addLayout(row1)
        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.c_isp = Card("Provedor de internet")
        self.c_dnsu = Card("DNS em uso")
        for c in (self.c_isp, self.c_dnsu):
            c.sub.setTextFormat(Qt.RichText)
            c.sub.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row2.addWidget(c, 1)
        bl.addLayout(row2)
        hr = QHBoxLayout()
        hr.addWidget(section("Histórico de testes"))
        hr.addStretch(1)
        hr.addWidget(btn("✕ Apagar histórico", "tool", self.clear))
        bl.addLayout(hr)
        self.hist = QTreeWidget()
        self.hist.setHeaderLabels([tx(x) for x in ["DATA", "PROVEDOR", "REDE INTERNA", "INTERNET", "DNS", "CONEXÃO", "DIAGNÓSTICO"]])
        self.hist.setRootIsDecorated(False)
        self.hist.setAlternatingRowColors(True)
        self.hist.setSelectionMode(QAbstractItemView.SingleSelection)
        for c, w in enumerate((120, 150, 140, 140, 80, 90, 400)):
            self.hist.setColumnWidth(c, w)
        self.hist.setMinimumHeight(220)
        self.hist.itemSelectionChanged.connect(self._sel_hist)
        bl.addWidget(self.hist, 1)
        lay.addWidget(body, 1)
        self.cards = (self.c_lan, self.c_inet, self.c_dns, self.c_isp, self.c_dnsu)
        self.reload()
        tests = db.get().speedtests(1)
        self.show_result(tests[0] if tests else None)

    # ------------------------------------------------------------ teste
    def toggle(self):
        if self.thread and self.thread.is_alive():
            self.stop.set()
            self.go_b.setEnabled(False)
            self.ptext.setText("Interrompendo…")
            return
        self.stop.clear()
        self.go_b.setText("■  PARAR")
        self.go_b.setProperty("kind", "danger")
        repolish(self.go_b)
        self.bar.setValue(0)
        self.bar.show()
        for c in self.cards:
            c.set("…", "")
        self.thread = threading.Thread(
            target=lambda: self.br.done.emit(conntest.run({}, lambda *a: self.br.progress.emit(*a), self.stop)),
            daemon=True)
        self.thread.start()

    def _progress(self, phase, text, frac, extra):
        self.bar.setValue(int(frac * 1000))
        self.ptext.setText(text)

    def _done(self, r):
        self.go_b.setEnabled(True)
        self.go_b.setText("▶  INICIAR TESTE")
        self.go_b.setProperty("kind", "green")
        repolish(self.go_b)
        self.bar.setValue(1000)
        self.bar.hide()
        self.ptext.setText("Teste interrompido" if r.get("stopped") else
                           f"Teste concluído às {time.strftime('%H:%M', time.localtime(r['ts']))}")
        if not r.get("stopped"):
            db.get().add_speedtest(r)
            self.reload()
        self.show_result(r)

    def _cards(self, r):
        v, s, c = _fmt_ping(r.get("gateway"))
        if r.get("signal"):
            s += f" · Wi-Fi {r['signal']['dbm']:.0f} dBm ({conntest.wifi_text(r['signal']['dbm'])})"
        elif r.get("gateway_ip"):
            s = (r["gateway_ip"] + " · " + s) if s else r["gateway_ip"]
        self.c_lan.set(v, s, c)
        v, s, c = _fmt_ping(r.get("internet"))
        self.c_inet.set(v, s, c)
        d = r.get("dns")
        if d and "ms" in d:
            if d["ms"] is None:
                self.c_dns.set("Falhou", "nomes não resolvem", tc("#ff6b6b"))
            else:
                self.c_dns.set(f"{d['ms']:.0f} ms", f"{d['total'] - d['fails']}/{d['total']} nomes resolvidos",
                               tc("#ffcf6b") if d["ms"] > 300 else tc("#a4d007"))
        else:
            self.c_dns.set("—", "")
        name, sub = provider_text(r.get("provider"))
        self.c_isp.set(name, sub, tc("#66c0f4") if not (r.get("provider") or {}).get("error") and r.get("provider") else None)
        main, sub = dns_lines(r.get("dns_servers"))
        self.c_dnsu.set(main, sub, tc("#66c0f4") if r.get("dns_servers") else None)

    def show_result(self, r):
        self.last_result = r or None  # usado pelo mapa (nome do provedor na nuvem da internet)
        clear_layout(self.vl)
        if not r:
            self.vl.addWidget(section("Diagnóstico"))
            self.vl.addWidget(label("Nenhum teste ainda. O teste mede a rede interna até o roteador, a internet e o DNS, "
                                    "mostra o provedor e o DNS em uso e diz se o problema é na sua rede ou no provedor.",
                                    muted=True))
            for c in self.cards:
                c.set("—", "")
            return
        when = time.strftime("%d/%m/%Y %H:%M", time.localtime(r["ts"]))
        self.vl.addWidget(section(f"Diagnóstico · {when}" + (f" · interface {r['iface']}" if r.get("iface") else "")))
        for lvl, txt in r.get("verdict", []):
            col, sym = LV.get(lvl, LV["warn"])
            lb = QLabel(f"<span style='color:{col}; font-weight:700'>{sym}</span>&nbsp;&nbsp;{html.escape(txt)}")
            lb.setWordWrap(True)
            lb.setTextFormat(Qt.RichText)
            self.vl.addWidget(lb)
        self._cards(r)

    # ------------------------------------------------------------ histórico
    def reload(self):
        self.hist.clear()
        self.tests = db.get().speedtests(200)
        for r in self.tests:
            v = r.get("verdict", [])
            worst = "error" if any(lv == "error" for lv, _ in v) else "warn" if any(lv == "warn" for lv, _ in v) else "ok"

            def p(x):
                if not x or "sent" not in x:
                    return "—"
                if x["recv"] == 0:
                    return "sem resposta"
                return ("< 1 ms" if x["avg"] < 1 else f"{x['avg']:.0f} ms") + f" · {x['loss']:.0f}%"
            prov = r.get("provider") or {}
            it = QTreeWidgetItem([time.strftime("%d/%m %H:%M", time.localtime(r["ts"])),
                                  prov.get("name") or prov.get("org") or "—", p(r.get("gateway")), p(r.get("internet")),
                                  f"{r['dns']['ms']:.0f} ms" if (r.get("dns") or {}).get("ms") else "—",
                                  ("Wi-Fi" if r.get("wifi") else "Cabo"),
                                  next((t for lv, t in v if lv == worst), "")])
            it.setForeground(6, QColor(LV[worst][0]))
            it.setToolTip(6, "\n".join(t for _, t in v))
            self.hist.addTopLevelItem(it)

    def _sel_hist(self):
        it = self.hist.currentItem()
        if it:
            self.show_result(self.tests[self.hist.indexOfTopLevelItem(it)])

    def clear(self):
        if ask(self, "Apagar histórico", "Apagar todos os testes de conexão guardados?", "APAGAR", "danger"):
            db.get().clear_speedtests()
            self.reload()
            self.show_result(None)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar testes", os.path.expanduser("~/testes-conexao.csv"),
                                              "Planilha CSV (*.csv)")
        if not path:
            return
        with open(path if path.endswith(".csv") else path + ".csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Data", "Provedor", "IP público", "Conexão", "Roteador (ms)", "Roteador perda %",
                        "Roteador oscilação", "Internet (ms)", "Internet perda %", "Internet oscilação", "DNS (ms)",
                        "DNS configurados", "DNS na internet", "Diagnóstico"])
            for r in db.get().speedtests(100000):
                g, i = r.get("gateway") or {}, r.get("internet") or {}
                prov = r.get("provider") or {}
                dn = r.get("dns_servers") or {}
                eff = dn.get("effective") or {}
                w.writerow([time.strftime("%d/%m/%Y %H:%M", time.localtime(r["ts"])),
                            prov.get("name") or prov.get("org", ""), prov.get("ip", ""), "Wi-Fi" if r.get("wifi") else "Cabo",
                            g.get("avg"), g.get("loss"), g.get("jitter"), i.get("avg"), i.get("loss"), i.get("jitter"),
                            (r.get("dns") or {}).get("ms"),
                            ", ".join(f"{s['ip']} ({s['name']})" for s in dn.get("servers", [])),
                            f"{eff.get('ip', '')} {eff.get('name', '')}".strip(),
                            " | ".join(t for _, t in r.get("verdict", []))])
        self.win.toast("Histórico exportado")
