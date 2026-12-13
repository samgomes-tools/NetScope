"""Quem é o provedor de internet e quais servidores DNS estão em uso (configurados e o que de fato responde)."""
import ipaddress
import json
import os
import random
import re
import select
import shutil
import socket
import struct
import subprocess
import urllib.request

KNOWN_DNS = {
    "8.8.8.8": "Google Public DNS", "8.8.4.4": "Google Public DNS",
    "2001:4860:4860::8888": "Google Public DNS", "2001:4860:4860::8844": "Google Public DNS",
    "1.1.1.1": "Cloudflare", "1.0.0.1": "Cloudflare", "2606:4700:4700::1111": "Cloudflare",
    "2606:4700:4700::1001": "Cloudflare",
    "1.1.1.2": "Cloudflare (bloqueia malware)", "1.0.0.2": "Cloudflare (bloqueia malware)",
    "1.1.1.3": "Cloudflare Família", "1.0.0.3": "Cloudflare Família",
    "9.9.9.9": "Quad9", "149.112.112.112": "Quad9", "9.9.9.10": "Quad9 (sem filtro)",
    "208.67.222.222": "OpenDNS (Cisco)", "208.67.220.220": "OpenDNS (Cisco)",
    "208.67.222.123": "OpenDNS FamilyShield", "208.67.220.123": "OpenDNS FamilyShield",
    "94.140.14.14": "AdGuard DNS", "94.140.15.15": "AdGuard DNS", "94.140.14.15": "AdGuard Família",
    "76.76.2.0": "Control D", "76.76.10.0": "Control D", "185.228.168.9": "CleanBrowsing",
    "4.2.2.1": "Level3/Lumen", "4.2.2.2": "Level3/Lumen", "64.6.64.6": "Verisign", "64.6.65.6": "Verisign",
}
ISP_NAMES = [  # trecho do nome da organização -> nome conhecido
    ("brisanet", "Brisanet"), ("claro", "Claro"), ("net servicos", "Claro (NET)"), ("embratel", "Claro (Embratel)"),
    ("telefonica", "Vivo"), ("vivo", "Vivo"), ("tim s", "TIM"), ("tim celular", "TIM"), ("intelig", "TIM"),
    ("telemar", "Oi"), ("oi s", "Oi"), ("brasil telecom", "Oi"), ("v.tal", "V.tal (rede da Oi)"),
    ("algar", "Algar Telecom"), ("sky ", "Sky"), ("desktop", "Desktop"), ("ligga", "Ligga"), ("copel", "Ligga (Copel)"),
    ("americanet", "Americanet"), ("mob telecom", "Mob Telecom"), ("unifique", "Unifique"), ("giga mais", "Giga+ Fibra"),
    ("vero", "Vero"), ("starlink", "Starlink"), ("spacex", "Starlink"), ("hughes", "HughesNet"), ("viasat", "Viasat"),
    ("google", "Google"), ("cloudflare", "Cloudflare"), ("amazon", "Amazon (AWS)"), ("microsoft", "Microsoft"),
]
CA_FILES = ["/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/cert.pem",
            "/etc/ssl/ca-bundle.pem", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem"]


def _ssl_ctx():
    import ssl
    for f in CA_FILES:
        if os.path.exists(f):
            try:
                return ssl.create_default_context(cafile=f)
            except (ssl.SSLError, OSError):
                continue
    return ssl.create_default_context()


def _clean_env():
    from .actions import _env
    return dict(_env(), LC_ALL="C")


# ===================================================================== DNS configurados
def configured_dns():
    """Servidores DNS configurados no sistema. Se houver cache local (systemd-resolved), busca os de verdade."""
    servers, source = [], "resolv.conf"
    if shutil.which("resolvectl"):
        try:
            out = subprocess.run(["resolvectl", "dns"], capture_output=True, text=True, timeout=4,
                                 env=_clean_env()).stdout
            for line in out.splitlines():
                _, _, rest = line.partition(":")
                for tok in rest.split():
                    tok = tok.split("#")[0].split("%")[0]
                    if _is_ip(tok) and tok not in servers:
                        servers.append(tok)
            if servers:
                source = "systemd-resolved"
        except Exception:
            pass
    if not servers and shutil.which("nmcli"):
        try:
            out = subprocess.run(["nmcli", "-t", "-f", "IP4.DNS,IP6.DNS", "dev", "show"], capture_output=True, text=True,
                                 timeout=4, env=_clean_env()).stdout
            for line in out.splitlines():
                v = line.split(":", 1)[-1].strip()
                if _is_ip(v) and v not in servers:
                    servers.append(v)
            if servers:
                source = "NetworkManager"
        except Exception:
            pass
    if not servers:
        for path in ("/run/systemd/resolve/resolv.conf", "/etc/resolv.conf"):
            try:
                with open(path) as f:
                    for line in f:
                        m = re.match(r"\s*nameserver\s+(\S+)", line)
                        if m and _is_ip(m.group(1)) and m.group(1) not in servers:
                            servers.append(m.group(1))
            except OSError:
                continue
            if servers and not all(s.startswith("127.") for s in servers):
                break
    return [s for s in servers if not s.startswith("127.")] or servers, source


def _is_ip(s):
    try:
        ipaddress.ip_address(s)
        return True
    except ValueError:
        return False


def describe_dns(ip, gateways=()):
    if ip in KNOWN_DNS:
        return KNOWN_DNS[ip]
    a = ipaddress.ip_address(ip)
    if a.is_loopback:
        return "Cache local deste computador"
    if ip in gateways:
        return "Roteador (repassa para o DNS do provedor)"
    if a.is_private:
        return "Servidor da rede local"
    return "DNS do provedor"


# ===================================================================== DNS que de fato responde
def _txt_query(name, server, timeout=3.0):
    tid = random.randint(0, 0xFFFF)
    q = struct.pack("!HHHHHH", tid, 0x0100, 1, 0, 0, 0) + \
        b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack("!HH", 16, 1)
    fam = socket.AF_INET6 if ":" in server else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(q, (server, 53))
        end = timeout
        r, _, _ = select.select([s], [], [], end)
        if not r:
            return []
        data, _ = s.recvfrom(4096)
    except OSError:
        return []
    finally:
        s.close()
    return parse_txt(data, tid)


def parse_txt(data, tid=None):
    from .probes import _dns_name
    try:
        rid, _flags, qd, an = struct.unpack("!HHHH", data[:8])
        if tid is not None and rid != tid:
            return []
        off = 12
        for _ in range(qd):
            _, off = _dns_name(data, off)
            off += 4
        out = []
        for _ in range(an):
            _, off = _dns_name(data, off)
            typ, _c, _ttl, rdl = struct.unpack("!HHIH", data[off:off + 10])
            off += 10
            if typ == 16:
                p, end = off, off + rdl
                while p < end:
                    ln = data[p]
                    out.append(data[p + 1:p + 1 + ln].decode("utf-8", "replace"))
                    p += 1 + ln
            off += rdl
        return out
    except (IndexError, struct.error):
        return []


def resolver_seen_by_internet(server):
    """Pergunta ao Google qual servidor chegou até ele: revela o DNS real por trás do roteador."""
    for t in _txt_query("o-o.myaddr.l.google.com", server):
        t = t.strip()
        if _is_ip(t):
            return t
    return None


# ===================================================================== provedor
def _get_json(url, timeout=5):
    req = urllib.request.Request(url, headers={"User-Agent": "NetScope/1.3", "Accept": "application/json"})
    ctx = _ssl_ctx() if url.startswith("https") else None
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:  # noqa: S310
        return json.loads(r.read(65536).decode("utf-8", "replace"))


def friendly_isp(org):
    low = " " + (org or "").lower() + " "
    for k, v in ISP_NAMES:
        if k in low:
            return v
    name = re.sub(r"^AS\d+\s+", "", org or "").strip()
    name = re.sub(r"\b(S\.?A\.?|LTDA\.?|Ltda\.?|EIRELI|ME|EPP|Inc\.?|LLC)\b", "", name).strip(" ,.-")
    return name[:40]


def parse_ipinfo(d):
    org = d.get("org", "")
    m = re.match(r"(AS\d+)\s+(.*)", org)
    return {"ip": d.get("ip", ""), "asn": m.group(1) if m else "", "org": m.group(2) if m else org,
            "name": friendly_isp(org), "city": d.get("city", ""), "region": d.get("region", ""),
            "country": d.get("country", ""), "hostname": d.get("hostname", "")}


def parse_ipapi(d):
    asn = (d.get("as") or "").split(" ")[0]
    org = d.get("isp") or d.get("org") or ""
    return {"ip": d.get("query", ""), "asn": asn, "org": org, "name": friendly_isp(org), "city": d.get("city", ""),
            "region": d.get("regionName", ""), "country": d.get("countryCode", ""), "hostname": ""}


def provider(ip=None, timeout=5):
    """Provedor do IP público desta conexão (ou de `ip`). Usa ipinfo.io e, se falhar, ip-api.com."""
    errors = []
    try:
        d = _get_json(f"https://ipinfo.io/{ip + '/' if ip else ''}json", timeout)
        if d.get("ip") or d.get("org"):
            return parse_ipinfo(d)
    except Exception as e:
        errors.append(f"ipinfo: {e}")
    try:
        d = _get_json(f"http://ip-api.com/json/{ip or ''}?fields=status,query,isp,org,as,city,regionName,countryCode",
                      timeout)
        if d.get("status") == "success":
            return parse_ipapi(d)
    except Exception as e:
        errors.append(f"ip-api: {e}")
    return {"error": "; ".join(errors)[:200] or "sem resposta"}


def dns_report(gateways=()):
    """DNS configurados (com nome) + o servidor que realmente responde na internet e de quem ele é."""
    servers, source = configured_dns()
    rep = {"source": source, "servers": [{"ip": s, "name": describe_dns(s, gateways)} for s in servers]}
    seen = None
    for s in servers[:2] + ["127.0.0.53"]:
        seen = resolver_seen_by_internet(s)
        if seen:
            break
    if seen:
        info = {"ip": seen, "name": KNOWN_DNS.get(seen, "")}
        if not info["name"]:
            p = provider(seen, 4)
            if not p.get("error"):
                info["name"] = p["name"] or p["org"]
                info["org"] = p.get("org", "")
        rep["effective"] = info
    return rep
