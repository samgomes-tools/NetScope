"""Cliente SNMP v2c mínimo (somente leitura, sem dependências): descrição, nome, local e suprimentos de impressoras."""
import os
import select
import socket
import time

# ------------------------------------------------------------------ BER
NO_SUCH = {0x80: "noSuchObject", 0x81: "noSuchInstance", 0x82: "endOfMibView"}


def _len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def tlv(tag, value):
    return bytes([tag]) + _len(len(value)) + value


def enc_int(v):
    n = max(1, (v.bit_length() + 8) // 8)
    return tlv(0x02, v.to_bytes(n, "big", signed=True))


def enc_oid(oid):
    parts = [int(x) for x in oid.strip(".").split(".")]
    out = bytes([parts[0] * 40 + parts[1]])
    for p in parts[2:]:
        chunk = [p & 0x7F]
        p >>= 7
        while p:
            chunk.append(0x80 | (p & 0x7F))
            p >>= 7
        out += bytes(reversed(chunk))
    return tlv(0x06, out)


def build_get(oids, community="public", reqid=1, pdu=0xA0):
    vbs = b"".join(tlv(0x30, enc_oid(o) + b"\x05\x00") for o in oids)
    body = enc_int(reqid) + enc_int(0) + enc_int(0) + tlv(0x30, vbs)
    return tlv(0x30, enc_int(1) + tlv(0x04, community.encode()) + tlv(pdu, body))


def read_tlv(data, off):
    tag = data[off]
    ln = data[off + 1]
    off += 2
    if ln & 0x80:
        nb = ln & 0x7F
        ln = int.from_bytes(data[off:off + nb], "big")
        off += nb
    if off + ln > len(data):
        raise ValueError("pacote SNMP truncado")
    return tag, data[off:off + ln], off + ln


def dec_oid(b):
    if not b:
        return ""
    parts = [b[0] // 40, b[0] % 40]
    v = 0
    for x in b[1:]:
        v = (v << 7) | (x & 0x7F)
        if not x & 0x80:
            parts.append(v)
            v = 0
    return ".".join(map(str, parts))


def dec_value(tag, b):
    if tag == 0x02:
        return int.from_bytes(b, "big", signed=True) if b else 0
    if tag in (0x41, 0x42, 0x43, 0x46):
        return int.from_bytes(b, "big") if b else 0
    if tag == 0x04:
        try:
            s = b.decode("utf-8")
        except UnicodeDecodeError:
            s = b.decode("latin-1")
        return s.replace("\x00", "").strip()
    if tag == 0x06:
        return dec_oid(b)
    if tag == 0x40 and len(b) == 4:
        return socket.inet_ntoa(b)
    if tag in NO_SUCH or tag == 0x05:
        return None
    return b.hex()


def parse_response(data):
    """Retorna (reqid, erro, [(oid, valor)])."""
    _, msg, _ = read_tlv(data, 0)
    off = 0
    _, _ver, off = read_tlv(msg, off)
    _, _com, off = read_tlv(msg, off)
    tag, pdu, _ = read_tlv(msg, off)
    if tag != 0xA2:
        raise ValueError("não é uma resposta")
    o = 0
    _, rid, o = read_tlv(pdu, o)
    _, err, o = read_tlv(pdu, o)
    _, _eidx, o = read_tlv(pdu, o)
    _, vbl, _ = read_tlv(pdu, o)
    out, p = [], 0
    while p < len(vbl):
        _, vb, p = read_tlv(vbl, p)
        _, oid, q = read_tlv(vb, 0)
        vt, val, _ = read_tlv(vb, q)
        out.append((dec_oid(oid), dec_value(vt, val)))
    return int.from_bytes(rid, "big", signed=True), int.from_bytes(err, "big"), out


# ------------------------------------------------------------------ OIDs úteis
SYS_DESCR = "1.3.6.1.2.1.1.1.0"
SYS_OBJID = "1.3.6.1.2.1.1.2.0"
SYS_UPTIME = "1.3.6.1.2.1.1.3.0"
SYS_CONTACT = "1.3.6.1.2.1.1.4.0"
SYS_NAME = "1.3.6.1.2.1.1.5.0"
SYS_LOCATION = "1.3.6.1.2.1.1.6.0"
HR_DEV_DESCR = "1.3.6.1.2.1.25.3.2.1.3.1"
PRT_PAGES = "1.3.6.1.2.1.43.10.2.1.4.1.1"
SUP_DESC = "1.3.6.1.2.1.43.11.1.1.6.1."
SUP_MAX = "1.3.6.1.2.1.43.11.1.1.8.1."
SUP_LEVEL = "1.3.6.1.2.1.43.11.1.1.9.1."
BASIC = [SYS_DESCR, SYS_OBJID, SYS_UPTIME, SYS_CONTACT, SYS_NAME, SYS_LOCATION, HR_DEV_DESCR, PRT_PAGES]
MAX_SUPPLIES = 8


def _exchange(packets, timeout, stop=None):
    """packets: {ip: [bytes, ...]}. Envia tudo por um socket e junta as respostas por IP."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    replies = {}
    for ip, pkts in packets.items():
        for p in pkts:
            try:
                s.sendto(p, (ip, 161))
            except OSError:
                pass
    expected = sum(len(v) for v in packets.values())
    got = 0
    end = time.monotonic() + timeout
    while got < expected and time.monotonic() < end:
        if stop and stop.is_set():
            break
        r, _, _ = select.select([s], [], [], max(0, end - time.monotonic()))
        if not r:
            break
        try:
            data, addr = s.recvfrom(65535)
        except OSError:
            continue
        try:
            rid, err, vbs = parse_response(data)
        except (ValueError, IndexError):
            continue
        replies.setdefault(addr[0], {})[rid] = (err, vbs)
        got += 1
    s.close()
    return replies


def query(ips, community="public", timeout=1.5, stop=None):
    """Consulta básica em lote + suprimentos para quem respondeu. Retorna {ip: info}."""
    if not ips:
        return {}
    base = int.from_bytes(os.urandom(2), "big") << 8
    rep = _exchange({ip: [build_get(BASIC, community, base + 1)] for ip in ips}, timeout, stop)
    res = {}
    for ip, rr in rep.items():
        err, vbs = rr.get(base + 1, (1, []))
        if err:
            continue
        v = dict(vbs)
        info = {"descr": v.get(SYS_DESCR) or "", "objid": v.get(SYS_OBJID) or "",
                "uptime": v.get(SYS_UPTIME), "contact": v.get(SYS_CONTACT) or "", "name": v.get(SYS_NAME) or "",
                "location": v.get(SYS_LOCATION) or "", "device": v.get(HR_DEV_DESCR) or "",
                "pages": v.get(PRT_PAGES) if isinstance(v.get(PRT_PAGES), int) else None, "supplies": []}
        if not any((info["descr"], info["name"], info["device"])):
            continue
        res[ip] = info
    # suprimentos (impressoras): só para quem respondeu e parece impressora
    printers = [ip for ip, i in res.items() if i["pages"] is not None or "print" in (i["descr"] + i["device"]).lower()]
    if printers:
        oids = []
        for n in range(1, MAX_SUPPLIES + 1):
            oids += [SUP_DESC + str(n), SUP_MAX + str(n), SUP_LEVEL + str(n)]
        rep2 = _exchange({ip: [build_get(oids, community, base + 2)] for ip in printers}, timeout, stop)
        for ip, rr in rep2.items():
            err, vbs = rr.get(base + 2, (1, []))
            if err:
                continue
            res[ip]["supplies"] = parse_supplies(dict(vbs))
    return res


def parse_supplies(v):
    out = []
    for n in range(1, MAX_SUPPLIES + 1):
        desc = v.get(SUP_DESC + str(n))
        if not desc:
            continue
        mx, lv = v.get(SUP_MAX + str(n)), v.get(SUP_LEVEL + str(n))
        pct = None
        state = ""
        if isinstance(lv, int) and isinstance(mx, int) and mx > 0 and lv >= 0:
            pct = max(0, min(100, round(lv * 100 / mx)))
        elif lv == -3:
            state = "há suprimento"
        elif lv == -2 or lv == -1:
            state = "nível desconhecido"
        out.append({"name": desc, "pct": pct, "state": state})
    return out


def guess_kind(info):
    t = (info.get("descr", "") + " " + info.get("device", "")).lower()
    if info.get("pages") is not None or "printer" in t or "impressora" in t:
        return "printer"
    if any(x in t for x in ("routeros", "router", "openwrt", "edgeos", "fortigate", "pfsense")):
        return "router"
    if "switch" in t or "procurve" in t or "catalyst" in t:
        return "switch"
    if "windows" in t:
        return "windows"
    if any(x in t for x in ("synology", "qnap", "diskstation", "truenas")):
        return "nas"
    return ""
