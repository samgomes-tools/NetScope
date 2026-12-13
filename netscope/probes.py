"""Sondas de baixo nível: ICMP em lote, NetBIOS, mDNS, DNS reverso, portas e banners."""
import asyncio
import html
import os
import re
import select
import socket
import ssl
import struct
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor


# ======================================================================== ICMP
def _checksum(data):
    if len(data) % 2:
        data += b"\0"
    s = sum(struct.unpack(f"!{len(data) // 2}H", data))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return ~s & 0xFFFF


def icmp_mode():
    """'socket' (sem root, ping_group_range), 'raw' (root) ou 'ping' (comando ping)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
        s.close()
        return "socket"
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
        s.close()
        return "raw"
    except OSError:
        pass
    return "ping"


def icmp_sweep(ips, timeout=1.0, attempts=2, stop=None, progress=None, found=None, mode=None):
    """Envia eco ICMP para todos os IPs a partir de um único socket. Retorna {ip: rtt_ms}."""
    mode = mode or icmp_mode()
    if mode == "ping":
        return _ping_cmd_sweep(ips, timeout, attempts, stop, progress, found)
    if mode == "socket":
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
    else:
        sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
    sock.setblocking(False)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 21)
    except OSError:
        pass
    ident = os.getpid() & 0xFFFF
    sent, replies = {}, {}
    pending = set(ips)
    total = len(ips) * attempts
    done = 0

    def drain(wait):
        end = time.monotonic() + wait
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return
            r, _, _ = select.select([sock], [], [], left)
            if not r:
                return
            while True:
                try:
                    data, addr = sock.recvfrom(2048)
                except (BlockingIOError, InterruptedError):
                    break
                except OSError:
                    break
                if mode == "raw":
                    ihl = (data[0] & 0x0F) * 4
                    data = data[ihl:]
                if len(data) < 8 or data[0] != 0:
                    continue
                if mode == "raw" and struct.unpack("!H", data[4:6])[0] != ident:
                    continue
                ip = addr[0]
                if ip in sent and ip not in replies:
                    replies[ip] = round((time.monotonic() - sent[ip]) * 1000, 1)
                    pending.discard(ip)
                    if found:
                        found(ip, replies[ip])

    for attempt in range(attempts):
        targets = [ip for ip in ips if ip in pending]
        for n, ip in enumerate(targets):
            if stop and stop.is_set():
                sock.close()
                return replies
            seq = (attempt << 12 | n) & 0xFFFF
            payload = b"NetScope" + struct.pack("!d", time.time())
            hdr = struct.pack("!BBHHH", 8, 0, 0, ident, seq)
            pkt = struct.pack("!BBHHH", 8, 0, _checksum(hdr + payload), ident, seq) + payload
            try:
                sock.sendto(pkt, (ip, 0))
                sent[ip] = time.monotonic()
            except OSError:
                pass
            if n % 32 == 31:
                drain(0.004)
            done += 1
            if progress and n % 16 == 0:
                progress(done, total)
        done = (attempt + 1) * len(ips)
        if progress:
            progress(done, total)
        drain(timeout)
        if not pending:
            break
    sock.close()
    return replies


def _ping_cmd_sweep(ips, timeout, attempts, stop, progress, found):
    replies = {}
    w = max(1, int(round(timeout)))

    def one(ip):
        if stop and stop.is_set():
            return ip, None
        try:
            r = subprocess.run(["ping", "-n", "-c", str(attempts), "-W", str(w), "-i", "0.2", ip],
                               capture_output=True, text=True, timeout=w * attempts + 3)
            m = re.search(r"time[=<]([\d.]+)", r.stdout)
            if r.returncode == 0 and m:
                return ip, float(m.group(1))
        except Exception:
            pass
        return ip, None

    done = 0
    with ThreadPoolExecutor(64) as ex:
        for ip, rtt in ex.map(one, ips):
            done += 1
            if rtt is not None:
                replies[ip] = rtt
                if found:
                    found(ip, rtt)
            if progress and done % 4 == 0:
                progress(done, len(ips))
    return replies


def arp_poke(ips):
    """Força o kernel a resolver ARP enviando um datagrama UDP vazio (porta discard)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    for ip in ips:
        try:
            s.sendto(b"", (ip, 9))
        except OSError:
            pass
    s.close()


# ======================================================================== NetBIOS
def _nb_query(tid):
    name = b"*" + b"\0" * 15
    enc = b"".join(bytes([0x41 + (c >> 4), 0x41 + (c & 0xF)]) for c in name)
    return struct.pack("!HHHHHH", tid, 0, 1, 0, 0, 0) + b"\x20" + enc + b"\0" + struct.pack("!HH", 0x21, 1)


def parse_nbstat(data):
    try:
        off = 12
        while data[off] != 0:
            off += data[off] + 1
        off += 1 + 4  # fim do nome + tipo/classe
        off += 4 + 2  # ttl + rdlength
        n = data[off]
        off += 1
        names, group = [], ""
        for _ in range(n):
            raw = data[off:off + 15].decode("latin-1").rstrip()
            suffix = data[off + 15]
            flags = struct.unpack("!H", data[off + 16:off + 18])[0]
            off += 18
            names.append((raw, suffix, bool(flags & 0x8000)))
        mac = data[off:off + 6]
        comp = next((nm for nm, suf, g in names if suf == 0x00 and not g), "")
        comp = comp or next((nm for nm, suf, g in names if suf == 0x20 and not g), "")
        group = next((nm for nm, suf, g in names if suf == 0x00 and g), "")
        mac_s = ":".join(f"{b:02x}" for b in mac) if len(mac) == 6 and any(mac) else ""
        return {"name": comp, "workgroup": group, "mac": mac_s}
    except (IndexError, struct.error):
        return None


def netbios_batch(ips, timeout=1.2, stop=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    res = {}
    for i, ip in enumerate(ips):
        try:
            s.sendto(_nb_query(0x4E00 + (i & 0xFF)), (ip, 137))
        except OSError:
            pass
    end = time.monotonic() + timeout
    while time.monotonic() < end and len(res) < len(ips):
        if stop and stop.is_set():
            break
        r, _, _ = select.select([s], [], [], max(0, end - time.monotonic()))
        if not r:
            break
        try:
            data, addr = s.recvfrom(4096)
        except OSError:
            continue
        info = parse_nbstat(data)
        if info and info["name"]:
            res[addr[0]] = info
    s.close()
    return res


# ======================================================================== mDNS (unicast direto ao host)
def _dns_name(data, off):
    labels, jumped, end = [], False, None
    for _ in range(64):
        ln = data[off]
        if ln == 0:
            off += 1
            break
        if ln & 0xC0 == 0xC0:
            ptr = struct.unpack("!H", data[off:off + 2])[0] & 0x3FFF
            if not jumped:
                end = off + 2
            jumped = True
            off = ptr
            continue
        labels.append(data[off + 1:off + 1 + ln].decode("utf-8", "replace"))
        off += ln + 1
    return ".".join(labels), (end if jumped else off)


def _mdns_query(ip, tid):
    q = b"".join(bytes([len(p)]) + p.encode() for p in reversed(ip.split("."))) + b"\x07in-addr\x04arpa\x00"
    return struct.pack("!HHHHHH", tid, 0, 1, 0, 0, 0) + q + struct.pack("!HH", 12, 1)


def parse_mdns_ptr(data):
    try:
        qd, an = struct.unpack("!HH", data[4:8])
        off = 12
        for _ in range(qd):
            _, off = _dns_name(data, off)
            off += 4
        for _ in range(an):
            _, off = _dns_name(data, off)
            typ, _cls, _ttl, rdl = struct.unpack("!HHIH", data[off:off + 10])
            off += 10
            if typ == 12:
                name, _ = _dns_name(data, off)
                return name.rstrip(".")
            off += rdl
    except (IndexError, struct.error):
        pass
    return ""


def mdns_batch(ips, timeout=1.0, stop=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    res = {}
    for i, ip in enumerate(ips):
        try:
            s.sendto(_mdns_query(ip, i & 0xFFFF), (ip, 5353))
        except OSError:
            pass
    end = time.monotonic() + timeout
    while time.monotonic() < end and len(res) < len(ips):
        if stop and stop.is_set():
            break
        r, _, _ = select.select([s], [], [], max(0, end - time.monotonic()))
        if not r:
            break
        try:
            data, addr = s.recvfrom(4096)
        except OSError:
            continue
        name = parse_mdns_ptr(data)
        if name:
            res[addr[0]] = name
    s.close()
    return res


# ======================================================================== DNS reverso
def reverse_dns_batch(ips, timeout=2.5):
    res = {}
    if not ips:
        return res
    ex = ThreadPoolExecutor(min(32, len(ips)))
    futs = {ex.submit(_rdns, ip): ip for ip in ips}
    end = time.monotonic() + timeout
    for f, ip in futs.items():
        try:
            name = f.result(timeout=max(0.01, end - time.monotonic()))
            if name:
                res[ip] = name
        except Exception:
            pass
    ex.shutdown(wait=False, cancel_futures=True)
    return res


def _rdns(ip):
    try:
        name = socket.gethostbyaddr(ip)[0]
        return "" if name == ip else name
    except OSError:
        return ""


# ======================================================================== portas e banners
SERVICE_NAMES = {21: "FTP", 22: "SSH", 23: "Telnet", 80: "HTTP", 139: "NetBIOS", 443: "HTTPS", 445: "SMB",
                 554: "RTSP", 631: "IPP", 1883: "MQTT", 3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL",
                 5900: "VNC", 8006: "Proxmox", 8080: "HTTP", 8443: "HTTPS", 9100: "Impressão",
                 25: "SMTP", 53: "DNS", 110: "POP3", 143: "IMAP", 548: "AFP", 1900: "UPnP",
                 2049: "NFS", 5000: "HTTP", 7547: "TR-069", 8000: "HTTP", 8008: "HTTP", 8081: "HTTP",
                 8888: "HTTP", 9000: "HTTP", 32400: "Plex", 3000: "HTTP", 10000: "Webmin"}
HTTP_PORTS = {80, 8080, 8000, 8008, 8081, 8888, 5000, 9000, 3000}
HTTPS_PORTS = {443, 8443, 8006, 10000}
DEFAULT_PORTS = [21, 22, 23, 80, 139, 443, 445, 554, 631, 3389, 5900, 8080, 8443, 9100]
DISCOVERY_PORTS = [80, 443, 22, 445, 139, 3389, 8080, 554, 9100]


def service_name(port):
    return SERVICE_NAMES.get(port, f"TCP {port}")


_SSL = ssl.create_default_context()
_SSL.check_hostname = False
_SSL.verify_mode = ssl.CERT_NONE


async def _open(ip, port, timeout):
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(ip, port), timeout)
        return r, w
    except (asyncio.TimeoutError, OSError):
        return None
    except Exception:
        return None


async def tcp_open(ip, port, timeout=0.6):
    c = await _open(ip, port, timeout)
    if not c:
        return False
    c[1].close()
    return True


async def http_info(ip, port, tls, timeout=2.5):
    try:
        r, w = await asyncio.wait_for(
            asyncio.open_connection(ip, port, ssl=_SSL if tls else None, server_hostname="" if tls else None), timeout)
    except Exception:
        return {}
    data = b""
    try:
        w.write(f"GET / HTTP/1.0\r\nHost: {ip}\r\nUser-Agent: NetScope\r\nAccept: text/html\r\nConnection: close\r\n\r\n".encode())
        await w.drain()
        end = time.monotonic() + timeout
        while len(data) < 65536:
            left = end - time.monotonic()
            if left <= 0:
                break
            chunk = await asyncio.wait_for(r.read(8192), left)
            if not chunk:
                break
            data += chunk
            if b"</title>" in data.lower():
                break
    except Exception:
        pass
    finally:
        try:
            w.close()
        except Exception:
            pass
    return parse_http(data)


def parse_http(data):
    if not data:
        return {}
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1", "replace").split("\r\n")
    info = {}
    m = re.match(r"HTTP/\d\.\d\s+(\d+)", lines[0] if lines else "")
    if m:
        info["status"] = int(m.group(1))
    charset = "utf-8"
    for ln in lines[1:]:
        k, _, v = ln.partition(":")
        k = k.strip().lower()
        v = v.strip()
        if k == "server":
            info["server"] = v[:60]
        elif k == "location":
            info["location"] = v[:120]
        elif k == "content-type":
            cm = re.search(r"charset=([\w-]+)", v, re.I)
            if cm:
                charset = cm.group(1)
    tm = re.search(rb"<title[^>]*>(.*?)</title", body, re.I | re.S)
    if tm:
        try:
            t = tm.group(1).decode(charset, "replace")
        except LookupError:
            t = tm.group(1).decode("utf-8", "replace")
        t = re.sub(r"\s+", " ", html.unescape(t)).strip()
        if t:
            info["title"] = t[:90]
    return info


async def banner(ip, port, timeout=2.0, send=None):
    c = await _open(ip, port, timeout)
    if not c:
        return ""
    r, w = c
    try:
        if send:
            w.write(send)
            await w.drain()
        line = await asyncio.wait_for(r.readline(), timeout)
        return line.decode("utf-8", "replace").strip()[:80]
    except Exception:
        return ""
    finally:
        w.close()


def smb_shares(ip, timeout=6, user="", password=""):
    """Lista compartilhamentos via smbclient (anônimo por padrão). Retorna (lista, erro)."""
    import shutil
    if not shutil.which("smbclient"):
        return [], "smbclient não instalado"
    cmd = ["smbclient", "-g", "-L", f"//{ip}", "-t", str(timeout)]
    env = dict(os.environ, LC_ALL="C")
    if user:
        cmd += ["-U", user]
        env["PASSWD"] = password
    else:
        cmd += ["-N"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 2, env=env)
    except subprocess.TimeoutExpired:
        return [], "tempo esgotado"
    except OSError as e:
        return [], str(e)
    shares = []
    for line in r.stdout.splitlines():
        p = line.split("|")
        if len(p) >= 2 and p[0] in ("Disk", "Printer"):
            if p[1].endswith("$"):
                continue
            shares.append({"name": p[1], "type": "Impressora" if p[0] == "Printer" else "Pasta",
                           "comment": p[2] if len(p) > 2 else ""})
    err = ""
    if not shares and r.returncode != 0:
        txt = (r.stderr + r.stdout)
        if "ACCESS_DENIED" in txt or "LOGON_FAILURE" in txt:
            err = "acesso negado (exige usuário e senha)"
        elif "CONNECTION_REFUSED" in txt or "NT_STATUS_IO_TIMEOUT" in txt:
            err = "sem resposta"
        else:
            m = re.search(r"NT_STATUS_\w+", txt)
            err = m.group(0) if m else "falha ao listar"
    return shares, err
