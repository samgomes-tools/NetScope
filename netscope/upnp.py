"""Descoberta UPnP/SSDP: nome amigável, fabricante e modelo de TVs, roteadores, impressoras, NAS e afins."""
import re
import select
import socket
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

MCAST = ("239.255.255.250", 1900)
MSEARCH = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
           "MX: 2\r\nST: {st}\r\nUSER-AGENT: Linux UPnP/1.1 NetScope/1.0\r\n\r\n")


def parse_ssdp(data):
    lines = data.decode("utf-8", "replace").split("\r\n")
    if not lines or not lines[0].upper().startswith(("HTTP/1.1 200", "NOTIFY")):
        return None
    h = {}
    for ln in lines[1:]:
        k, sep, v = ln.partition(":")
        if sep:
            h[k.strip().lower()] = v.strip()
    return h


def search(local_ips, wait=2.5, stop=None, targets=None):
    """Envia M-SEARCH por cada interface (e unicast para os alvos). Retorna {ip: [cabeçalhos]}."""
    socks = []
    for lip in local_ips or ["0.0.0.0"]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            if lip != "0.0.0.0":
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(lip))
                s.bind((lip, 0))
            s.setblocking(False)
            socks.append(s)
        except OSError:
            continue
    for s in socks:
        for st in ("ssdp:all", "upnp:rootdevice"):
            try:
                s.sendto(MSEARCH.format(st=st).encode(), MCAST)
            except OSError:
                pass
    if targets and socks:
        for ip in targets:
            try:
                socks[0].sendto(MSEARCH.format(st="upnp:rootdevice").encode(), (ip, 1900))
            except OSError:
                pass
    res = {}
    end = time.monotonic() + wait
    while socks and time.monotonic() < end:
        if stop and stop.is_set():
            break
        r, _, _ = select.select(socks, [], [], max(0, end - time.monotonic()))
        for s in r:
            try:
                data, addr = s.recvfrom(8192)
            except OSError:
                continue
            h = parse_ssdp(data)
            if h:
                res.setdefault(addr[0], []).append(h)
    for s in socks:
        s.close()
    return res


def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def parse_description(xml_bytes, base=""):
    root = _strip_ns(ET.fromstring(xml_bytes))
    dev = root.find("device")
    if dev is None:
        return {}

    def g(tag):
        e = dev.find(tag)
        return (e.text or "").strip() if e is not None and e.text else ""

    info = {"friendly": g("friendlyName"), "manufacturer": g("manufacturer"), "model": g("modelName"),
            "model_number": g("modelNumber"), "type": g("deviceType"), "url": g("presentationURL"),
            "serial": g("serialNumber")}
    if info["url"] and base and not info["url"].startswith("http"):
        u = urlparse(base)
        info["url"] = f"{u.scheme}://{u.netloc}/{info['url'].lstrip('/')}"
    return info


def fetch(url, timeout=2.5):
    req = urllib.request.Request(url, headers={"User-Agent": "NetScope/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (endereço da própria rede local)
        return r.read(256 * 1024)


def describe(found, only_ips=None, stop=None):
    """found: saída de search(). Busca o XML de descrição de cada aparelho. Retorna {ip: info}."""
    jobs = {}
    for ip, hs in found.items():
        if only_ips is not None and ip not in only_ips:
            continue
        locs = [h.get("location") for h in hs if h.get("location")]
        # prefere a descrição do aparelho raiz
        root = [h.get("location") for h in hs if "rootdevice" in (h.get("st", "") + h.get("nt", "")) and h.get("location")]
        loc = (root or locs or [None])[0]
        server = next((h.get("server") for h in hs if h.get("server")), "")
        if loc and urlparse(loc).hostname == ip:
            jobs[ip] = (loc, server)
        elif server:
            jobs[ip] = (None, server)
    res = {}

    def one(item):
        ip, (loc, server) = item
        info = {"server": server}
        if loc and not (stop and stop.is_set()):
            try:
                info.update(parse_description(fetch(loc), loc))
            except Exception:
                pass
        return ip, info

    if jobs:
        with ThreadPoolExecutor(min(16, len(jobs))) as ex:
            for ip, info in ex.map(one, jobs.items()):
                if any(info.get(k) for k in ("friendly", "model", "server")):
                    res[ip] = info
    return res


def guess_kind(info):
    t = (info.get("type", "") + " " + info.get("model", "") + " " + info.get("server", "")).lower()
    if "internetgatewaydevice" in t or "wanconnection" in t:
        return "router"
    if "printer" in t:
        return "printer"
    if "mediarenderer" in t or "tv" in re.findall(r"[a-z]+", t) or "roku" in t or "chromecast" in t:
        return "tv"
    if "mediaserver" in t or "nas" in t:
        return "nas"
    if "digitalsecuritycamera" in t or "camera" in t:
        return "camera"
    return ""

