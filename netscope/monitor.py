"""Monitor contínuo: pulso a cada minuto (favoritos, roteador, internet) e varredura completa a cada N minutos
(aparelhos desconhecidos, conflitos de IP, servidores DHCP). Gera eventos, notificações e amostras de disponibilidade."""
import asyncio
import copy
import threading
import time

from PySide6.QtCore import QObject, Signal, QTimer

from . import net, probes, scanner, store, oui, db, notifier
from .advanced import HELPER

INTERNET_HOSTS = ["1.1.1.1", "8.8.8.8"]
DEFAULTS = {"enabled": False, "interval_min": 5, "range": "", "alert_fav": True, "alert_new": True,
            "alert_conflict": True, "alert_dhcp": True, "alert_internet": True, "notify": True,
            "autostart": False, "advanced_on_start": False, "authorized_dhcp": [], "misses": 2}


def settings():
    return {**DEFAULTS, **store.settings().get("monitor", {})}


def save_settings(m):
    s = store.settings()
    s["monitor"] = m
    store.save_settings(s)


# ===================================================================== verificações (rodam em threads)
def pulse_check(targets, timeout=1.0):
    """targets: [{ip, ports}] -> {ip: (online, latência)}. ICMP, depois portas conhecidas, depois ARP."""
    ips = [t["ip"] for t in targets]
    res = {ip: (False, None) for ips_ in [ips] for ip in ips_}
    if not ips:
        return res
    for ip, rtt in probes.icmp_sweep(ips, timeout=timeout, attempts=2).items():
        res[ip] = (True, rtt)
    missing = [t for t in targets if not res[t["ip"]][0]]
    if missing:
        async def tcp(t):
            ports = [int(p) for p in t.get("ports", [])][:6] or [445, 80, 443, 22, 3389]
            for p in ports:
                t0 = time.monotonic()
                if await probes.tcp_open(t["ip"], p, 1.0):
                    return t["ip"], round((time.monotonic() - t0) * 1000, 1)
            return t["ip"], None

        async def main():
            return await asyncio.gather(*(tcp(t) for t in missing))

        for ip, lat in asyncio.run(main()):
            if lat is not None:
                res[ip] = (True, lat)
    ifs = net.interfaces()
    local = [t["ip"] for t in targets if not res[t["ip"]][0] and net.in_local_net(t["ip"], ifs)]
    if local:
        if HELPER.active:
            for ifc in ifs:
                part = [ip for ip in local if net.in_local_net(ip, [ifc])]
                rep = HELPER.arp(ifc["name"], part, 1.5) if part else None
                for ip in (rep or {}):
                    res[ip] = (True, None)
        else:
            # sem modo avançado: força o kernel a confirmar o vizinho e lê o estado depois do ciclo de prova
            probes.arp_poke(local)
            time.sleep(7)
            st = net.neigh_states()
            for ip in local:
                if st.get(ip, ("", ""))[1] == "REACHABLE":
                    res[ip] = (True, None)
    return res


def internet_check():
    r = probes.icmp_sweep(INTERNET_HOSTS, timeout=1.5, attempts=2)
    if r:
        return True, min(r.values())

    async def main():
        for ip in INTERNET_HOSTS:
            t0 = time.monotonic()
            if await probes.tcp_open(ip, 443, 2.0):
                return round((time.monotonic() - t0) * 1000, 1)
        return None

    lat = asyncio.run(main())
    return lat is not None, lat


def run_cycle(ips, opts, check_dhcp):
    """Varredura leve + DHCP. Roda inteira na thread chamadora."""
    sc = scanner.Scan(ips, opts)
    sc._run()
    alive = [copy.deepcopy(h) for h in sc.hosts.values() if h.alive]
    dhcp = None
    if check_dhcp and HELPER.active:
        ifc = net.iface_for(ips[0]) if ips else None
        if ifc:
            dhcp = HELPER.dhcp(ifc["name"], 4.0)
    return {"hosts": alive, "dhcp": dhcp, "conflict_checked": getattr(sc, "conflict_checked", False)}


# ===================================================================== motor
class _Bridge(QObject):
    pulse = Signal(dict)
    cycle = Signal(dict)


class Monitor(QObject):
    event = Signal(dict)          # evento novo (já gravado no banco)
    changed = Signal()            # estado mudou (para atualizar a tela)
    pulsed = Signal(dict)         # {ip: (online, latência)} dos favoritos

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.db = db.get()
        self.cfg = settings()
        self.running = False
        self.busy_pulse = False
        self.busy_cycle = False
        self.fav_state = {}       # chave -> {"online", "miss", "since", "name", "ip"}
        self.inet = {"online": None, "miss": 0, "since": None, "lat": None}
        self.gw = {"online": None, "miss": 0, "since": None, "lat": None, "ip": ""}
        self.last_cycle = None
        self.next_cycle_at = None
        self.last_dhcp = None
        self.conflicts = {}       # ip -> macs
        self.ip_macs = {}         # ip -> último MAC visto (para avisar troca)
        self.br = _Bridge()
        self.br.pulse.connect(self._pulse_done)
        self.br.cycle.connect(self._cycle_done)
        self.pulse_timer = QTimer(self)
        self.pulse_timer.timeout.connect(self.pulse)
        self.pulse_timer.start(60000)
        self.cycle_timer = QTimer(self)
        self.cycle_timer.timeout.connect(self.cycle)
        QTimer.singleShot(4000, self.pulse)

    # ------------------------------------------------------------ controle
    def start(self):
        self.cfg = settings()
        self.cfg["enabled"] = True
        save_settings(self.cfg)
        self.running = True
        self.cycle_timer.start(max(1, int(self.cfg["interval_min"])) * 60000)
        self.next_cycle_at = time.time() + 2
        self._event("monitor", "info", "Monitor iniciado",
                    f"Varredura a cada {self.cfg['interval_min']} min em {self.range_text()}", notify=False)
        QTimer.singleShot(1500, self.cycle)
        self.changed.emit()

    def stop(self, persist=True):
        if persist:
            self.cfg = settings()
            self.cfg["enabled"] = False
            save_settings(self.cfg)
        if self.running:
            self._event("monitor", "info", "Monitor parado", "", notify=False)
        self.running = False
        self.cycle_timer.stop()
        self.next_cycle_at = None
        self.changed.emit()

    def reconfigure(self):
        self.cfg = settings()
        if self.running:
            self.cycle_timer.start(max(1, int(self.cfg["interval_min"])) * 60000)
            self.next_cycle_at = time.time() + int(self.cfg["interval_min"]) * 60
        self.changed.emit()

    def range_text(self):
        return (self.cfg.get("range") or store.settings().get("last_range") or net.suggested_range()).strip()

    # ------------------------------------------------------------ eventos
    def _event(self, kind, level, title, detail="", ip="", mac="", notify=True):
        ev = self.db.add_event(kind, level, title, detail, ip, mac)
        self.event.emit(ev)
        if notify and self.running:
            targets = [("default", "Abrir", "mon"), ("mon", "Ver no Monitor", "mon")]
            if ip and kind not in ("internet",):
                targets.insert(1, ("host", "Ver o aparelho", ("host", ip)))
            cat = {"ok": "network.connected", "error": "network.error"}.get(level, "network")
            if kind == "novo":
                cat = "device.added"
            elif level == "error" and kind in ("favorito", "roteador", "internet"):
                cat = "network.disconnected"
            notifier.center().send(title, detail, "critical" if level == "error" else "normal", targets, cat,
                                   group=True)
        return ev

    # ------------------------------------------------------------ pulso (1 min)
    def pulse(self):
        if self.busy_pulse:
            return
        favs = list(self.win.favorites.favs.values())
        targets = [{"ip": h.ip, "ports": list(h.ports.keys()), "key": h.key()} for h in favs]
        gws = sorted(net.gateways())
        self.gw["ip"] = gws[0] if gws else ""
        self.busy_pulse = True

        def work():
            out = {"favs": {}, "inet": (None, None), "gw": (None, None)}
            try:
                allt = targets + ([{"ip": self.gw["ip"], "ports": []}] if self.gw["ip"] else [])
                r = pulse_check(allt) if allt else {}
                out["favs"] = {t["ip"]: r.get(t["ip"], (False, None)) for t in targets}
                if self.gw["ip"]:
                    out["gw"] = r.get(self.gw["ip"], (False, None))
                out["inet"] = internet_check()
            finally:
                self.br.pulse.emit(out)

        threading.Thread(target=work, daemon=True).start()

    def _transition(self, st, online, lat, now, name, kind, ip="", mac="", alert=True):
        prev = st.get("online")
        st["lat"] = lat
        misses_needed = int(self.cfg.get("misses", 2))
        if online:
            st["miss"] = 0
            if prev is False:
                dur = now - (st.get("since") or now)
                if alert:
                    self._event(kind, "ok", f"{name} voltou", f"Ficou fora do ar por {fmt_dur(dur)}.", ip, mac)
            if prev is not True:
                st["since"] = now
            st["online"] = True
        else:
            st["miss"] = st.get("miss", 0) + 1
            if prev is None and st["miss"] >= misses_needed:
                st["online"], st["since"] = False, now
            elif prev is True and st["miss"] >= misses_needed:
                st["online"], st["since"] = False, now
                if alert:
                    self._event(kind, "error", f"{name} caiu",
                                f"{ip + ' ' if ip else ''}não responde desde {time.strftime('%H:%M')}.", ip, mac)

    def _pulse_done(self, out):
        self.busy_pulse = False
        now = time.time()
        favs = self.win.favorites.favs
        rows = []
        for ip, (on, lat) in out["favs"].items():
            h = favs.get(ip)
            if not h:
                continue
            rows.append((h.key(), on, lat))
            st = self.fav_state.setdefault(h.key(), {})
            self._transition(st, on, lat, now, h.display_name, "favorito", ip, h.mac,
                             alert=self.running and self.cfg["alert_fav"])
        if rows:
            self.db.add_samples(rows, now)
        if out["gw"][0] is not None:
            self._transition(self.gw, out["gw"][0], out["gw"][1], now, "O roteador", "roteador", self.gw["ip"],
                             alert=self.running and self.cfg["alert_internet"])
        if out["inet"][0] is not None:
            self.db.add_samples([("__internet__", out["inet"][0], out["inet"][1])], now)
            self._transition(self.inet, out["inet"][0], out["inet"][1], now, "A internet", "internet",
                             alert=self.running and self.cfg["alert_internet"])
        self.pulsed.emit(out["favs"])
        self.changed.emit()

    # ------------------------------------------------------------ varredura completa (N min)
    def cycle(self):
        if self.busy_cycle or not self.running:
            return
        ips, errs = net.parse_targets(self.range_text())
        if errs or not ips:
            self._event("monitor", "warn", "Faixa do monitor inválida", "; ".join(errs[:3]) or "faixa vazia", notify=False)
            return
        opts = dict(self.win.opts, smb_shares=False, http_titles=False, banners=False, show_dead=False,
                    ports=[22, 80, 443, 445, 3389, 9100], conflicts=self.cfg["alert_conflict"])
        self.busy_cycle = True
        self.next_cycle_at = time.time() + int(self.cfg["interval_min"]) * 60
        self.changed.emit()

        def work():
            try:
                r = run_cycle(ips, opts, self.cfg["alert_dhcp"])
            except Exception as e:
                r = {"error": str(e), "hosts": []}
            self.br.cycle.emit(r)

        threading.Thread(target=work, daemon=True).start()

    def _cycle_done(self, r):
        self.busy_cycle = False
        now = time.time()
        if r.get("error"):
            self._event("monitor", "warn", "Falha na varredura do monitor", r["error"], notify=False)
        hosts = r.get("hosts", [])
        known = self.win.known
        first_run = not known.data
        # aparelhos desconhecidos
        for h in hosts:
            if h.is_self:
                continue
            k = h.key()
            if k not in known.data and not (h.mac and h.ip in known.data):
                if self.cfg["alert_new"] and not first_run:
                    desc = " · ".join(x for x in (h.ip, h.vendor or "fabricante desconhecido", h.name, h.mac.upper()) if x)
                    self._event("novo", "warn", "Aparelho desconhecido na rede", desc, h.ip, h.mac)
        known.remember(hosts)
        # troca de MAC num mesmo IP (pode ser troca de aparelho ou conflito intermitente)
        for h in hosts:
            if h.mac and not h.conflict:
                old = self.ip_macs.get(h.ip)
                if old and old != h.mac:
                    self._event("mac", "info", f"Outro aparelho assumiu o IP {h.ip}",
                                f"Antes: {old.upper()} ({oui.vendor(old) or '?'}) · agora: {h.mac.upper()} ({h.vendor or '?'})",
                                h.ip, h.mac, notify=False)
                self.ip_macs[h.ip] = h.mac
        # conflitos
        cur = {h.ip: h.conflict for h in hosts if h.conflict}
        for ip, macs in cur.items():
            if set(macs) != set(self.conflicts.get(ip, [])) and self.cfg["alert_conflict"]:
                det = "Respondem por este IP: " + ", ".join(f"{m.upper()} ({oui.vendor(m) or '?'})" for m in macs)
                self._event("conflito", "error", f"Conflito de IP em {ip}", det, ip, macs[0])
        for ip in set(self.conflicts) - set(cur):
            self._event("conflito", "ok", f"Conflito de IP em {ip} resolvido", "", ip, notify=False)
        self.conflicts = cur
        # DHCP
        d = r.get("dhcp")
        if d is not None:
            self.check_dhcp_result(d)
        self.last_cycle = {"ts": now, "alive": len(hosts), "conflict_checked": r.get("conflict_checked", False)}
        self.win.scan_page.monitor_hosts(hosts)
        self.changed.emit()

    def check_dhcp_result(self, d):
        self.last_dhcp = {"ts": time.time(), **(d or {})}
        offers = (d or {}).get("offers", [])
        cfg = settings()
        auth = cfg.get("authorized_dhcp", [])
        gws = net.gateways()
        legit = [o for o in offers if o["server"] in gws or o.get("router") in gws]
        first = None
        if not auth and len(offers) == 1:
            first = offers[0]
        elif not auth and len(legit) == 1:
            first = legit[0]
        if first:
            auth = [first["server"]]
            cfg["authorized_dhcp"] = auth
            save_settings(cfg)
            self.cfg = cfg
            self._event("dhcp", "info", "Servidor DHCP registrado como autorizado",
                        f"{first['server']} ({first.get('src_mac', '').upper()}) — entrega o roteador {first.get('router', '?')}",
                        first["server"], notify=False)
        for o in offers:
            if o["server"] not in auth and self.cfg["alert_dhcp"]:
                mac = o.get("src_mac", "")
                self._event("dhcp", "error", "Servidor DHCP não autorizado na rede",
                            f"{o['server']} · {mac.upper()} ({oui.vendor(mac) or '?'}) está oferecendo o IP "
                            f"{o.get('yiaddr')} com roteador {o.get('router', '?')}. Aparelhos podem ficar sem internet.",
                            o["server"], mac)
        if not offers and not d.get("error"):
            self._event("dhcp", "warn", "Nenhum servidor DHCP respondeu",
                        "Aparelhos novos (celulares, PCs) não vão conseguir endereço na rede.", notify=self.running)
        self.changed.emit()


def fmt_dur(s):
    s = int(s)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d} min"
    return f"{s // 86400} d {s % 86400 // 3600} h"
