"""Interfaces de rede, gateway, tabela ARP e interpretação de faixas de IP."""
import ipaddress
import json
import re
import socket
import subprocess

MAX_TARGETS = 65536


def _run_json(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=4).stdout
        return json.loads(out or "[]")
    except Exception:
        return []


def interfaces():
    """Lista de interfaces IPv4 ativas: dicts com name, ip, prefix, network, mac."""
    res = []
    for it in _run_json(["ip", "-j", "addr", "show"]):
        name = it.get("ifname", "")
        if name == "lo" or "UP" not in it.get("flags", []):
            continue
        mac = it.get("address", "")
        for a in it.get("addr_info", []):
            if a.get("family") != "inet":
                continue
            try:
                iface = ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}")
            except ValueError:
                continue
            if iface.ip.is_loopback or iface.ip.is_link_local:
                continue
            res.append({"name": name, "ip": str(iface.ip), "prefix": a["prefixlen"],
                        "network": iface.network, "mac": mac.lower(),
                        "kind": "wifi" if name.startswith(("wl", "wlan")) else "cabo"})
    if not res:  # alternativa sem o comando ip
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
            res.append({"name": "?", "ip": ip, "prefix": 24,
                        "network": ipaddress.ip_network(f"{ip}/24", strict=False), "mac": "", "kind": "cabo"})
        except OSError:
            pass
    return res


def gateways():
    gws = set()
    for r in _run_json(["ip", "-j", "-4", "route", "show", "default"]):
        if r.get("gateway"):
            gws.add(r["gateway"])
    if not gws:
        try:
            with open("/proc/net/route") as f:
                next(f)
                for line in f:
                    p = line.split()
                    if p[1] == "00000000" and int(p[3], 16) & 2:
                        gws.add(socket.inet_ntoa(bytes.fromhex(p[2])[::-1]))
        except (OSError, StopIteration, ValueError):
            pass
    return gws


def dns_servers():
    res = []
    try:
        with open("/etc/resolv.conf") as f:
            for line in f:
                m = re.match(r"\s*nameserver\s+(\S+)", line)
                if m:
                    res.append(m.group(1))
    except OSError:
        pass
    return res


def suggested_range(ifc=None):
    """Faixa sugerida: a rede da interface (limitada a /22 para não ficar enorme)."""
    ifs = [ifc] if ifc else interfaces()
    if not ifs:
        return "192.168.0.1-254"
    i = ifs[0]
    net = i["network"]
    if net.prefixlen < 22:
        net = ipaddress.ip_network(f"{i['ip']}/24", strict=False)
    return range_text(net)


def range_text(net):
    hosts = list(net.hosts()) if net.num_addresses > 2 else list(net)
    if not hosts:
        return str(net)
    a, b = hosts[0], hosts[-1]
    pa, pb = str(a).split("."), str(b).split(".")
    if pa[:3] == pb[:3]:
        return f"{a}-{pb[3]}"
    return f"{a}-{b}"


def arp_table():
    """IP -> MAC das entradas completas da tabela de vizinhos."""
    res = {}
    try:
        with open("/proc/net/arp") as f:
            next(f)
            for line in f:
                p = line.split()
                if len(p) >= 6 and int(p[2], 16) & 0x2 and p[3] != "00:00:00:00:00:00":
                    res[p[0]] = p[3].lower()
    except (OSError, StopIteration, ValueError):
        pass
    return res


_OCT = r"(25[0-5]|2[0-4]\d|1?\d?\d)"


def parse_targets(text):
    """Aceita: 192.168.0.1-254 · 192.168.0.1-192.168.1.20 · 192.168.0.0/24 · 10.0.0.5 · nome.local
    separados por vírgula, ponto-e-vírgula ou espaço. Retorna (lista de IPs, lista de erros)."""
    ips, errors, seen = [], [], set()

    def add(ip):
        s = str(ip)
        if s not in seen:
            seen.add(s)
            ips.append(s)

    for tok in re.split(r"[,;\s]+", text.strip()):
        if not tok:
            continue
        try:
            if "/" in tok:
                net = ipaddress.ip_network(tok, strict=False)
                if net.version != 4:
                    raise ValueError("apenas IPv4")
                if net.num_addresses > MAX_TARGETS:
                    raise ValueError("faixa grande demais (máximo /16)")
                for h in (net.hosts() if net.num_addresses > 2 else net):
                    add(h)
            elif "-" in tok:
                a, b = tok.split("-", 1)
                start = ipaddress.IPv4Address(a)
                if re.fullmatch(_OCT, b):
                    end = ipaddress.IPv4Address(".".join(a.split(".")[:3] + [b]))
                else:
                    end = ipaddress.IPv4Address(b)
                if int(end) < int(start):
                    start, end = end, start
                if int(end) - int(start) + 1 > MAX_TARGETS:
                    raise ValueError("faixa grande demais (máximo 65.536 endereços)")
                for n in range(int(start), int(end) + 1):
                    add(ipaddress.IPv4Address(n))
            elif re.fullmatch(rf"{_OCT}\.{_OCT}\.{_OCT}\.{_OCT}", tok):
                add(ipaddress.IPv4Address(tok))
            else:
                try:
                    add(socket.gethostbyname(tok))
                except OSError:
                    raise ValueError("nome não encontrado")
        except ValueError as e:
            errors.append(f"{tok}: {e}")
        if len(ips) > MAX_TARGETS:
            errors.append("Limite de 65.536 endereços por varredura atingido.")
            return ips[:MAX_TARGETS], errors
    return ips, errors


def in_local_net(ip, ifs):
    a = ipaddress.IPv4Address(ip)
    return any(a in i["network"] for i in ifs)


def broadcast_for(ip, ifs):
    a = ipaddress.IPv4Address(ip)
    for i in ifs:
        if a in i["network"]:
            return str(i["network"].broadcast_address)
    return "255.255.255.255"


def neigh_states():
    """IP -> (MAC, estado) da tabela de vizinhos do kernel (REACHABLE, STALE, DELAY, FAILED...)."""
    res = {}
    for n in _run_json(["ip", "-j", "-4", "neigh", "show"]):
        st = n.get("state") or []
        res[n.get("dst", "")] = ((n.get("lladdr") or "").lower(), st[0] if st else "")
    return res


def iface_for(ip, ifs=None):
    a = ipaddress.IPv4Address(ip)
    for i in ifs or interfaces():
        if a in i["network"]:
            return i
    return None
