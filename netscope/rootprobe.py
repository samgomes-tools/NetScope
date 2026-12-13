"""Sondas que exigem acesso de baixo nível à rede (CAP_NET_RAW): conflito de IP via ARP e servidores DHCP.

Só usa a biblioteca padrão do Python (compatível com 3.8+), porque também roda como ajudante de administrador
via pkexec com o python3 do sistema, lendo comandos JSON pela entrada padrão (um por linha).
"""
import json
import os
import select
import socket
import struct
import sys
import time

ETH_P_ARP = 0x0806
ETH_P_IP = 0x0800


def iface_mac(ifname):
    with open("/sys/class/net/%s/address" % ifname) as f:
        return bytes.fromhex(f.read().strip().replace(":", ""))


def iface_ip(ifname):
    import fcntl
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        r = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", ifname[:15].encode()))  # SIOCGIFADDR
        return r[20:24]
    finally:
        s.close()


def can_raw():
    try:
        s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ARP))
        s.close()
        return True
    except (OSError, AttributeError):
        return False


def _mac(b):
    return ":".join("%02x" % x for x in b)


# ---------------------------------------------------------------- ARP: quem responde por cada IP
def arp_scan(ifname, ips, timeout=1.5, rounds=2):
    """Pergunta 'quem tem o IP X?' para cada IP e junta TODOS os MACs que respondem.
    Mais de um MAC para o mesmo IP = conflito de IP."""
    mac = iface_mac(ifname)
    myip = iface_ip(ifname)
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ARP))
    s.bind((ifname, ETH_P_ARP))
    s.setblocking(False)
    want = set(ips)
    seen = {}
    for r in range(rounds):
        for ip in ips:
            arp = struct.pack("!HHBBH6s4s6s4s", 1, ETH_P_IP, 6, 4, 1, mac, myip, b"\0" * 6, socket.inet_aton(ip))
            try:
                s.send(b"\xff" * 6 + mac + struct.pack("!H", ETH_P_ARP) + arp)
            except OSError:
                pass
        end = time.monotonic() + timeout / rounds
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            rd, _, _ = select.select([s], [], [], left)
            if not rd:
                break
            while True:
                try:
                    fr = s.recv(2048)
                except (BlockingIOError, InterruptedError, OSError):
                    break
                if len(fr) < 42 or struct.unpack("!H", fr[12:14])[0] != ETH_P_ARP:
                    continue
                op = struct.unpack("!H", fr[20:22])[0]
                if op != 2:
                    continue
                sha, spa = fr[22:28], socket.inet_ntoa(fr[28:32])
                if spa in want and sha != mac:
                    seen.setdefault(spa, [])
                    m = _mac(sha)
                    if m not in seen[spa]:
                        seen[spa].append(m)
    s.close()
    return seen


# ---------------------------------------------------------------- DHCP: quem oferece endereços
def _csum(b):
    if len(b) % 2:
        b += b"\0"
    t = sum(struct.unpack("!%dH" % (len(b) // 2), b))
    t = (t >> 16) + (t & 0xFFFF)
    t += t >> 16
    return ~t & 0xFFFF


def dhcp_discover_frame(mac, xid):
    bootp = struct.pack("!BBBB4sHH4s4s4s4s16s64s128s", 1, 1, 6, 0, xid, 0, 0x8000, b"\0" * 4, b"\0" * 4, b"\0" * 4,
                        b"\0" * 4, mac + b"\0" * 10, b"\0" * 64, b"\0" * 128)
    opts = b"\x63\x82\x53\x63" + b"\x35\x01\x01" + b"\x37\x06\x01\x03\x06\x0f\x33\x36" + \
        b"\x3d\x07\x01" + mac + b"\x0c\x08NetScope" + b"\xff"
    payload = bootp + opts
    payload += b"\0" * max(0, 300 - len(payload))
    udp = struct.pack("!HHHH", 68, 67, 8 + len(payload), 0) + payload
    iph = struct.pack("!BBHHHBBH4s4s", 0x45, 0x10, 20 + len(udp), 0, 0, 64, 17, 0, b"\0" * 4, b"\xff" * 4)
    iph = iph[:10] + struct.pack("!H", _csum(iph)) + iph[12:]
    return b"\xff" * 6 + mac + struct.pack("!H", ETH_P_IP) + iph + udp


def parse_dhcp(payload):
    if len(payload) < 240 or payload[0] != 2 or payload[236:240] != b"\x63\x82\x53\x63":
        return None
    info = {"xid": payload[4:8].hex(), "yiaddr": socket.inet_ntoa(payload[16:20]),
            "siaddr": socket.inet_ntoa(payload[20:24])}
    i = 240
    while i < len(payload):
        code = payload[i]
        if code == 255:
            break
        if code == 0:
            i += 1
            continue
        ln = payload[i + 1]
        v = payload[i + 2:i + 2 + ln]
        if code == 53 and v:
            info["type"] = v[0]
        elif code == 54 and len(v) == 4:
            info["server_id"] = socket.inet_ntoa(v)
        elif code == 3 and len(v) >= 4:
            info["router"] = socket.inet_ntoa(v[:4])
        elif code == 6 and len(v) >= 4:
            info["dns"] = [socket.inet_ntoa(v[j:j + 4]) for j in range(0, len(v) - 3, 4)]
        elif code == 1 and len(v) == 4:
            info["mask"] = socket.inet_ntoa(v)
        elif code == 51 and len(v) == 4:
            info["lease"] = struct.unpack("!I", v)[0]
        elif code == 15:
            info["domain"] = v.decode("latin-1", "replace")
        i += 2 + ln
    return info


def dhcp_probe(ifname, timeout=4.0, rounds=2):
    """Envia DHCPDISCOVER e lista todas as ofertas recebidas (cada servidor uma vez)."""
    mac = iface_mac(ifname)
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_IP))
    s.bind((ifname, ETH_P_IP))
    s.setblocking(False)
    xid = os.urandom(4)
    offers = {}
    end_total = time.monotonic() + timeout
    for r in range(rounds):
        try:
            s.send(dhcp_discover_frame(mac, xid))
        except OSError as e:
            s.close()
            return {"error": str(e), "offers": []}
        end = min(end_total, time.monotonic() + timeout / rounds)
        while True:
            left = end - time.monotonic()
            if left <= 0:
                break
            rd, _, _ = select.select([s], [], [], left)
            if not rd:
                break
            while True:
                try:
                    fr = s.recv(4096)
                except (BlockingIOError, InterruptedError, OSError):
                    break
                if len(fr) < 42 or fr[23] != 17:
                    continue
                ihl = (fr[14] & 0x0F) * 4
                udp = fr[14 + ihl:]
                if len(udp) < 8:
                    continue
                sport, dport = struct.unpack("!HH", udp[:4])
                if sport != 67 or dport != 68:
                    continue
                info = parse_dhcp(udp[8:])
                if not info or info.get("xid") != xid.hex() or info.get("type") not in (2, 5, 6):
                    continue
                src = socket.inet_ntoa(fr[14 + 12:14 + 16])
                info["src_ip"] = src
                info["src_mac"] = _mac(fr[6:12])
                key = info.get("server_id") or src
                info["server"] = key
                offers.setdefault(key, info)
        if offers and r == 0:
            # 2ª rodada só para pegar servidores lentos
            continue
    s.close()
    return {"offers": list(offers.values())}


# ---------------------------------------------------------------- modo ajudante (pkexec)
def handle(req):
    cmd = req.get("cmd")
    if cmd == "hello":
        return {"ok": True, "uid": os.geteuid()}
    if cmd == "arp":
        return {"replies": arp_scan(req["iface"], req["ips"], req.get("timeout", 1.5))}
    if cmd == "dhcp":
        return dhcp_probe(req["iface"], req.get("timeout", 4.0))
    return {"error": "comando desconhecido"}


def serve():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            out = handle(req)
        except Exception as e:  # o ajudante nunca morre por um pedido ruim
            out = {"error": "%s: %s" % (type(e).__name__, e)}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    serve()
