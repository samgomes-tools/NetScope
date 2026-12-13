"""Capturas de tela automáticas para conferência (uso interno: python run.py --shot pasta). Não vai no AppImage."""
import os
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPushButton


def run(w, outdir):
    os.makedirs(outdir, exist_ok=True)
    s = w.scan_page
    steps = []

    def grab(name, widget=None):
        QApplication.processEvents()
        (widget or w).grab().save(os.path.join(outdir, name + ".png"))

    def screen(name):
        QApplication.primaryScreen().grabWindow(0).save(os.path.join(outdir, name + ".png"))
        p = QApplication.activePopupWidget()
        if p:
            p.close()

    def until(cond, then, tries=200):
        if cond() or tries <= 0:
            QTimer.singleShot(500, then)
        else:
            QTimer.singleShot(500, lambda: until(cond, then, tries - 1))

    def nxt():
        if steps:
            steps.pop(0)()
            QTimer.singleShot(700, nxt)

    def seed_uptime():
        from . import db
        d = db.get()
        now = time.time()
        rows = []
        for i in range(24 * 60, 0, -1):
            ts = now - i * 60
            down = 2 * 3600 + 18 * 60 > now - ts > 2 * 3600
            rows.append(("00:06:5b:11:22:33", ts, 0 if down else 1, None if down else 0.6 + (i % 7) * 0.3))
        with d.lock:
            d.con.executemany("INSERT INTO samples VALUES (?,?,?,?)", rows)
            d.con.commit()

    def dlg(factory, name):
        d = factory()
        d.show()
        QTimer.singleShot(400, lambda: (grab(name, d), d.reject()))

    def header_menu():
        hv = s.tree.header()
        QTimer.singleShot(400, lambda: screen("55-menu-colunas"))
        s.tree._header_menu(hv.rect().center())

    def conn_real():
        w.go("conn")
        w.conn_page.toggle()
        until(lambda: not (w.conn_page.thread and w.conn_page.thread.is_alive()), conn_after)

    def conn_after():
        grab("57-conexao-real")
        # resultado SIMULADO (provedor/DNS) só para mostrar os cartões preenchidos na captura
        from . import db
        r = db.get().speedtests(1)[0]
        r = dict(r, ts=time.time())
        r["provider"] = {"ip": "177.37.120.45", "asn": "AS28126", "org": "BRISANET SERVICOS DE TELECOMUNICACOES S.A",
                         "name": "Brisanet", "city": "Recife", "region": "Pernambuco", "country": "BR"}
        r["dns_servers"] = {"source": "NetworkManager", "servers": [
            {"ip": "192.168.0.1", "name": "Roteador (repassa para o DNS do provedor)"}],
            "effective": {"ip": "177.37.220.17", "name": "Brisanet"}}
        r["dns"] = {"ms": 18.0, "fails": 0, "total": 4}
        from . import conntest
        r["verdict"] = conntest.verdict(r)
        w.conn_page.show_result(r)
        QTimer.singleShot(500, lambda: (grab("58-conexao-simulada"), finish()))

    def finish():
        from .dialogs import OptionsDialog
        from .pages.monitor import MonitorDialog
        from .monitor import settings as ms
        w.go("diag")
        QTimer.singleShot(600, lambda: (grab("59-diagnostico"), dlg(lambda: OptionsDialog(w, w.opts), "60-opcoes-tick")))
        QTimer.singleShot(2000, lambda: dlg(lambda: MonitorDialog(w, ms()), "61-monitor-config-tick"))
        QTimer.singleShot(3500, QApplication.quit)

    steps += [lambda: s.tree.select_ip("10.77.0.30"),
              lambda: w.actions.do("fav", s.tree.hosts["10.77.0.30"]),
              lambda: w.actions.do("fav", s.tree.hosts["10.77.0.20"]),
              seed_uptime,
              lambda: s.side.set_host(s.tree.hosts["10.77.0.30"]),
              lambda: grab("51-varredura-favorito"),
              lambda: s.filter.setCurrentIndex(1),
              lambda: grab("52-filtro-favoritos"),
              lambda: s.filter.setCurrentIndex(0),
              lambda: s.tree.select_ip("10.77.0.20"),
              lambda: grab("53-impressora"),
              header_menu, lambda: None,
              lambda: w.go("mon"),
              lambda: grab("56-monitor"),
              conn_real]

    def wait_scan():
        sc = s.scan
        if sc is None or (sc.thread and sc.thread.is_alive()):
            QTimer.singleShot(400, wait_scan)
            return
        QTimer.singleShot(600, nxt)

    QTimer.singleShot(500, wait_scan)


__all__ = ["run", "QPushButton"]
