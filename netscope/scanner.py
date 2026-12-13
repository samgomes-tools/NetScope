"""Orquestra uma varredura: descoberta (ICMP + ARP + TCP) e detalhes (nomes, serviços, compartilhamentos)."""
import asyncio
import ipaddress
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import net, oui, probes, snmp, upnp
from .model import Host

DEFAULTS = {
    "timeout_ms": 800, "attempts": 2, "concurrency": 256, "ports": list(probes.DEFAULT_PORTS),
    "tcp_discovery": True, "arp_discovery": True, "netbios": True, "mdns": True, "dns": True,
    "http_titles": True, "smb_shares": True, "show_dead": False, "banners": True,
    "snmp": True, "snmp_community": "public", "upnp": True, "conflicts": True,
}


class Scan:
    """Executa em uma thread própria. Callbacks: on_host(Host), on_progress(pct, texto), on_done(resumo)."""

    def __init__(self, targets, opts, on_host=None, on_progress=None, on_done=None, on_log=None):
        self.targets = targets
        self.opts = {**DEFAULTS, **(opts or {})}
        self.on_host = on_host or (lambda h: None)
        self.on_progress = on_progress or (lambda p, t: None)
        self.on_done = on_done or (lambda s: None)
        self.on_log = on_log or (lambda t: None)
        self.stop_event = threading.Event()
        self.hosts = {}
        self.thread = None
        self.started = 0.0

    # ----------------------------------------------------------- controle
    def start(self):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    @property
    def stopped(self):
        return self.stop_event.is_set()

    def _emit(self, h):
        h.classify()
        self.on_host(h)

    # ----------------------------------------------------------- execução
    def _run(self):
        self.started = time.time()
        summary = {"error": ""}
        try:
            self._discover()
            if not self.stopped:
                self._details()
        except Exception as e:  # nunca deixar a thread morrer em silêncio
            import traceback
            summary["error"] = f"{e}"
            self.on_log(traceback.format_exc())
        summary.update({"conflicts": sum(1 for h in self.hosts.values() if h.conflict),
                        "conflict_checked": getattr(self, "conflict_checked", False),
                        "total": len(self.targets), "alive": sum(1 for h in self.hosts.values() if h.alive),
                        "seconds": round(time.time() - self.started, 1), "stopped": self.stopped})
        self.on_progress(100, "Concluído" if not self.stopped else "Interrompido")
        self.on_done(summary)

    def _host(self, ip):
        h = self.hosts.get(ip)
        if not h:
            h = self.hosts[ip] = Host(ip)
        return h

    def _discover(self):
        o = self.opts
        ifs = net.interfaces()
        gws = net.gateways()
        own = {i["ip"]: i for i in ifs}
        ts = self.targets
        n = len(ts)
        self.on_log(f"Varredura de {n} endereços · modo ICMP: {probes.icmp_mode()}")

        def mark(ip, method, rtt=None):
            h = self._host(ip)
            new = not h.alive
            h.alive = True
            if not h.method:
                h.method = method
            if rtt is not None and h.latency is None:
                h.latency = rtt
            if ip in own:
                h.is_self = True
                h.mac = h.mac or own[ip]["mac"]
                h.latency = h.latency if h.latency is not None else 0.0
            if ip in gws:
                h.is_gateway = True
            if new or rtt is not None:
                self._emit(h)

        # próprio computador sempre aparece
        for ip in ts:
            if ip in own:
                mark(ip, "Local", 0.0)

        # 1) ICMP (0–45%)
        def prog(done, total):
            self.on_progress(45 * done / max(1, total), f"Ping {min(done, total)}/{total}")

        probes.icmp_sweep(ts, timeout=o["timeout_ms"] / 1000, attempts=o["attempts"], stop=self.stop_event,
                          progress=prog, found=lambda ip, rtt: mark(ip, "ICMP", rtt))
        if self.stopped:
            return

        # 2) ARP para quem está na mesma rede e não respondeu ao ping (45–55%)
        local_left = [ip for ip in ts if ip not in self.hosts and net.in_local_net(ip, ifs)]
        if o["arp_discovery"] and local_left:
            self.on_progress(46, "Consultando ARP")
            probes.arp_poke(local_left)
            time.sleep(min(1.5, 0.4 + len(local_left) / 2000))
            probes.arp_poke([ip for ip in local_left if ip not in net.arp_table()])
            time.sleep(0.6)
        arp = net.arp_table()
        for ip in ts:
            if ip in arp:
                if ip not in self.hosts or not self.hosts[ip].alive:
                    mark(ip, "ARP")
                h = self.hosts[ip]
                if not h.mac:
                    h.mac = arp[ip]
        if self.stopped:
            return

        # 3) TCP em portas comuns para quem ainda não respondeu (55–70%)
        # na mesma rede, quem não responde ARP não responde TCP: só testa redes remotas
        left = [ip for ip in ts if ip not in self.hosts and not (o["arp_discovery"] and net.in_local_net(ip, ifs))]
        if o["tcp_discovery"] and left and len(left) <= 8192:
            ports = probes.DISCOVERY_PORTS
            total = len(left)
            counter = {"n": 0}

            async def probe(ip, sem):
                async with sem:
                    if self.stopped:
                        return
                    for p in ports:
                        if await probes.tcp_open(ip, p, min(0.5, o["timeout_ms"] / 1000)):
                            mark(ip, "TCP")
                            self._host(ip).ports[str(p)] = {"name": probes.service_name(p), "info": ""}
                            break
                    counter["n"] += 1
                    if counter["n"] % 8 == 0:
                        self.on_progress(55 + 15 * counter["n"] / total, f"Portas {counter['n']}/{total}")

            async def main():
                sem = asyncio.Semaphore(o["concurrency"])
                await asyncio.gather(*(probe(ip, sem) for ip in left))

            asyncio.run(main())

        for h in self.hosts.values():
            if h.alive:
                if not h.mac and h.ip in arp:
                    h.mac = arp[h.ip]
                if h.mac and not h.vendor:
                    h.vendor = oui.vendor(h.mac)
                self._emit(h)
        if o["show_dead"]:
            for ip in ts:
                if ip not in self.hosts:
                    self.hosts[ip] = Host(ip)
                    self.on_host(self.hosts[ip])

    def _details(self):
        o = self.opts
        alive = [h for h in self.hosts.values() if h.alive]
        ips = [h.ip for h in alive]
        if not ips:
            return
        # nomes (70–78%)
        self.on_progress(71, "Resolvendo nomes")
        local_ips = [i["ip"] for i in net.interfaces()]

        def ssdp():
            found = upnp.search(local_ips, 2.5, self.stop_event, targets=ips if len(ips) <= 64 else None)
            return upnp.describe(found, set(ips), self.stop_event)

        with ThreadPoolExecutor(5) as ex:
            f_nb = ex.submit(probes.netbios_batch, ips, 1.2, self.stop_event) if o["netbios"] else None
            f_md = ex.submit(probes.mdns_batch, ips, 1.0, self.stop_event) if o["mdns"] else None
            f_dn = ex.submit(probes.reverse_dns_batch, ips, 2.5) if o["dns"] else None
            f_sn = ex.submit(snmp.query, ips, o.get("snmp_community") or "public", 1.5, self.stop_event) \
                if o.get("snmp") else None
            f_up = ex.submit(ssdp) if o.get("upnp") else None
            nb = f_nb.result() if f_nb else {}
            md = f_md.result() if f_md else {}
            dn = f_dn.result() if f_dn else {}
            sn = f_sn.result() if f_sn else {}
            up = f_up.result() if f_up else {}
        for h in alive:
            if h.ip in nb:
                h.netbios = nb[h.ip]["name"]
                h.workgroup = nb[h.ip]["workgroup"]
                if not h.mac and nb[h.ip]["mac"]:
                    h.mac = nb[h.ip]["mac"]
                    h.vendor = oui.vendor(h.mac)
            h.mdns = md.get(h.ip, h.mdns)
            h.dns = dn.get(h.ip, h.dns)
            if h.ip in sn:
                h.snmp = sn[h.ip]
            if h.ip in up:
                h.upnp = up[h.ip]
            self._emit(h)
        if self.stopped:
            return

        # serviços (78–95%)
        ports = sorted(set(int(p) for p in o["ports"]))
        total = len(alive)
        counter = {"n": 0}
        tmo = max(0.4, min(1.5, o["timeout_ms"] / 1000))

        async def host_services(h, sem):
            async with sem:
                if self.stopped:
                    return
                res = await asyncio.gather(*(probes.tcp_open(h.ip, p, tmo) for p in ports))
                for p, ok in zip(ports, res):
                    if ok:
                        h.ports.setdefault(str(p), {"name": probes.service_name(p), "info": ""})
                jobs = []
                for p in h.port_list():
                    if o["http_titles"] and (p in probes.HTTP_PORTS or p in probes.HTTPS_PORTS):
                        jobs.append(self._http(h, p))
                    elif o["banners"] and p in (21, 22):
                        jobs.append(self._banner(h, p))
                    elif o["banners"] and p == 5900:
                        jobs.append(self._banner(h, p))
                if jobs:
                    await asyncio.gather(*jobs)
                counter["n"] += 1
                self.on_progress(78 + 17 * counter["n"] / total, f"Serviços {counter['n']}/{total}")
                self._emit(h)

        async def main():
            sem = asyncio.Semaphore(max(4, o["concurrency"] // max(1, len(ports))))
            await asyncio.gather(*(host_services(h, sem) for h in alive))

        if ports:
            asyncio.run(main())
        if self.stopped:
            return

        # compartilhamentos (95–100%)
        smb_hosts = [h for h in alive if h.has(445, 139)]
        if o["smb_shares"] and smb_hosts:
            self.on_progress(95, "Listando compartilhamentos")
            with ThreadPoolExecutor(8) as ex:
                for h, (shares, err) in zip(smb_hosts, ex.map(lambda x: probes.smb_shares(x.ip, 5), smb_hosts)):
                    h.shares, h.shares_error = shares, err
                    self._emit(h)
        # conflito de IP: precisa do modo avançado (ARP direto)
        self.conflict_checked = False
        if o.get("conflicts", True) and not self.stopped:
            from .advanced import HELPER
            if HELPER.active:
                self.on_progress(98, "Procurando conflitos de IP")
                for ifc in net.interfaces():
                    local = [h.ip for h in alive if net.in_local_net(h.ip, [ifc]) and not h.is_self]
                    rep = HELPER.arp(ifc["name"], local) if local else None
                    if rep is None:
                        continue
                    self.conflict_checked = True
                    for h in alive:
                        macs = rep.get(h.ip) or []
                        if len(macs) > 1:
                            h.conflict = macs
                            if h.mac not in macs:
                                h.mac = macs[0]
                        elif macs and not h.mac:
                            h.mac = macs[0]
                            h.vendor = oui.vendor(h.mac)
        for h in alive:
            h.detail_done = True
            self._emit(h)

    async def _http(self, h, p):
        info = await probes.http_info(h.ip, p, p in probes.HTTPS_PORTS)
        if info:
            h.http[str(p)] = info
            txt = info.get("title") or info.get("server") or ""
            if not txt and info.get("location"):
                txt = "→ " + info["location"]
            h.ports[str(p)]["info"] = txt

    async def _banner(self, h, p):
        b = await probes.banner(h.ip, p)
        if b:
            if p == 22:
                b = b.replace("SSH-2.0-", "")
            elif p == 21:
                b = b[4:] if b[:3].isdigit() else b
            h.ports[str(p)]["info"] = b


def sort_key(ip):
    try:
        return int(ipaddress.IPv4Address(ip))
    except ValueError:
        return 0
