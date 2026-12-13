"""Teste de conexão: qualidade até o roteador (rede interna), DNS e internet, provedor e DNS em uso.
O resultado aponta onde está o problema: rede interna (Wi-Fi/cabo/roteador) ou provedor."""
import os
import select
import socket
import statistics
import struct
import subprocess
import threading
import time

from . import net, probes

INTERNET_TARGETS = [("Cloudflare", "1.1.1.1"), ("Google", "8.8.8.8")]
DNS_NAMES = ["www.google.com", "www.cloudflare.com", "www.ifood.com.br", "www.gov.br"]


# ======================================================================== ping em rajada
def ping_burst(ip, count=40, interval=0.05, timeout=1.0, stop=None, mode=None):
    """Envia `count` ecos e mede latência, oscilação (jitter) e perda."""
    mode = mode or probes.icmp_mode()
    if mode == "ping":
        return _ping_cmd(ip, min(count, 25), max(interval, 0.2), timeout)
    kind = socket.SOCK_DGRAM if mode == "socket" else socket.SOCK_RAW
    s = socket.socket(socket.AF_INET, kind, socket.IPPROTO_ICMP)
    s.setblocking(False)
    ident = (os.getpid() + hash(ip)) & 0xFFFF
    sent, rtts = {}, {}
    nxt = time.monotonic()
    i = 0
    deadline = None
    while True:
        if stop and stop.is_set():
            break
        now = time.monotonic()
        if i < count and now >= nxt:
            payload = b"NetScopeQ" + struct.pack("!d", now)
            hdr = struct.pack("!BBHHH", 8, 0, 0, ident, i)
            pkt = struct.pack("!BBHHH", 8, 0, probes._checksum(hdr + payload), ident, i) + payload
            try:
                s.sendto(pkt, (ip, 0))
                sent[i] = now
            except OSError:
                pass
            i += 1
            nxt += interval
            if i == count:
                deadline = time.monotonic() + timeout
        wait = max(0.0, min(nxt - time.monotonic(), 0.05)) if i < count else max(0.0, deadline - time.monotonic())
        r, _, _ = select.select([s], [], [], wait)
        if r:
            while True:
                try:
                    data, addr = s.recvfrom(2048)
                except (BlockingIOError, InterruptedError, OSError):
                    break
                if mode == "raw":
                    data = data[(data[0] & 0x0F) * 4:]
                if len(data) < 8 or data[0] != 0 or addr[0] != ip:
                    continue
                seq = struct.unpack("!H", data[6:8])[0]
                if mode == "raw" and struct.unpack("!H", data[4:6])[0] != ident:
                    continue
                if seq in sent and seq not in rtts:
                    rtts[seq] = (time.monotonic() - sent[seq]) * 1000
        if i >= count and (time.monotonic() >= deadline or len(rtts) >= len(sent)):
            break
    s.close()
    return summarize([rtts.get(k) for k in sorted(sent)], len(sent))


def _ping_cmd(ip, count, interval, timeout):
    try:
        r = subprocess.run(["ping", "-n", "-c", str(count), "-i", str(interval), "-W", str(max(1, int(timeout))), ip],
                           capture_output=True, text=True, timeout=count * interval + timeout + 5)
    except Exception:
        return summarize([], count)
    import re
    got = {int(m.group(1)): float(m.group(2)) for m in re.finditer(r"icmp_seq=(\d+).*?time=([\d.]+)", r.stdout)}
    return summarize([got.get(k) for k in range(1, count + 1)], count)


def summarize(seq, sent):
    ok = [x for x in seq if x is not None]
    if not sent:
        return {"sent": 0, "recv": 0, "loss": 100.0, "avg": None, "min": None, "max": None, "jitter": None}
    jit = None
    if len(ok) >= 2:
        jit = statistics.mean(abs(b - a) for a, b in zip(ok, ok[1:]))
    return {"sent": sent, "recv": len(ok), "loss": round(100.0 * (sent - len(ok)) / sent, 1),
            "avg": round(statistics.mean(ok), 1) if ok else None, "min": round(min(ok), 1) if ok else None,
            "max": round(max(ok), 1) if ok else None, "jitter": round(jit, 1) if jit is not None else None}


def tcp_burst(ip, port=443, count=10, timeout=2.0):
    """Quando o ping é bloqueado: mede o tempo de abrir conexão TCP (porta 443)."""
    seq = []
    for _ in range(count):
        t0 = time.monotonic()
        try:
            c = socket.create_connection((ip, port), timeout=timeout)
            seq.append((time.monotonic() - t0) * 1000)
            c.close()
        except OSError:
            seq.append(None)
        time.sleep(0.05)
    r = summarize(seq, count)
    r["tcp"] = True
    return r


# ======================================================================== DNS
def dns_test(names=DNS_NAMES):
    times, fails = [], 0
    for n in names:
        t0 = time.monotonic()
        try:
            socket.getaddrinfo(n, 443, socket.AF_INET, socket.SOCK_STREAM)
            times.append((time.monotonic() - t0) * 1000)
        except OSError:
            fails += 1
    return {"ms": round(statistics.median(times), 1) if times else None, "fails": fails, "total": len(names)}


# ======================================================================== Wi-Fi
def wifi_signal():
    """Sinal do Wi-Fi em dBm (de /proc/net/wireless), se a conexão for sem fio."""
    try:
        with open("/proc/net/wireless") as f:
            for line in f.readlines()[2:]:
                p = line.split()
                if len(p) >= 4:
                    return {"iface": p[0].rstrip(":"), "dbm": float(p[3].rstrip(".")), "quality": float(p[2].rstrip("."))}
    except (OSError, ValueError):
        pass
    return None


def wifi_text(dbm):
    if dbm is None:
        return ""
    if dbm >= -55:
        return "excelente"
    if dbm >= -67:
        return "bom"
    if dbm >= -75:
        return "fraco"
    return "muito fraco"


# ======================================================================== teste completo
def run(opts=None, progress=None, stop=None):
    """Mede rede interna, internet e DNS e identifica o provedor e o DNS em uso. progress(fase, texto, fração, extra)."""
    from . import isp
    stop = stop or threading.Event()
    progress = progress or (lambda *a: None)
    res = {"ts": time.time(), "mode": probes.icmp_mode()}
    ifs = net.interfaces()
    gws = sorted(net.gateways())
    gw = gws[0] if gws else None
    ifc = net.iface_for(gw, ifs) if gw else (ifs[0] if ifs else None)
    res["iface"] = ifc["name"] if ifc else ""
    res["wifi"] = (ifc or {}).get("kind") == "wifi"
    res["signal"] = wifi_signal() if res["wifi"] else None
    res["gateway_ip"] = gw

    progress("lan", "Medindo a rede interna, a internet e o DNS…", 0.05, None)
    out = {}

    def job(key, fn):
        try:
            out[key] = fn()
        except Exception as e:  # nunca derruba o teste inteiro
            out[key] = {"error": str(e)}

    ths = []
    if gw:
        ths.append(threading.Thread(target=job, args=("gw", lambda: ping_burst(gw, 50, 0.04, stop=stop))))
    for name, ip in INTERNET_TARGETS:
        ths.append(threading.Thread(target=job, args=(name, lambda i=ip: ping_burst(i, 50, 0.04, stop=stop))))
    ths.append(threading.Thread(target=job, args=("dns", dns_test)))
    ths.append(threading.Thread(target=job, args=("provider", isp.provider)))
    ths.append(threading.Thread(target=job, args=("dns_servers", lambda: isp.dns_report(gws))))
    for t in ths:
        t.start()
    for i, t in enumerate(ths):
        t.join()
        progress("lan", "Medindo…", 0.1 + 0.8 * (i + 1) / len(ths), None)
    res["gateway"] = out.get("gw")
    inet = [out[n] for n, _ in INTERNET_TARGETS if out.get(n) and "sent" in out[n]]
    best = min(inet, key=lambda x: (x["loss"], x["avg"] if x["avg"] is not None else 1e9)) if inet else None
    if best is None or best["recv"] == 0:
        # ping bloqueado na saída? confere por TCP 443 antes de dizer que não há internet
        tb = tcp_burst(INTERNET_TARGETS[0][1])
        if tb["recv"]:
            best = tb
    res["internet"] = best
    res["dns"] = out.get("dns")
    res["provider"] = out.get("provider")
    res["dns_servers"] = out.get("dns_servers")
    res["verdict"] = verdict(res)
    res["stopped"] = stop.is_set()
    progress("done", "Concluído", 1.0, res)
    return res


def verdict(r):
    """Lista de (nível, texto). Nível: ok, warn, error."""
    out = []
    g, i = r.get("gateway"), r.get("internet")
    lan_bad = False
    if g is None:
        out.append(("warn", "Não há roteador (gateway) configurado neste computador."))
    elif g["recv"] == 0:
        out.append(("error", "O roteador não respondeu ao teste. Ele pode bloquear ping ou a rede interna está com problema."))
        lan_bad = True
    else:
        if g["loss"] >= 2 or (g["jitter"] or 0) > 15 or (g["avg"] or 0) > 20:
            lan_bad = True
            where = "no Wi-Fi" if r.get("wifi") else "no cabo, no switch ou no roteador"
            out.append(("error", f"Problema na rede interna: até o roteador há {g['loss']:.0f}% de perda, "
                                 f"{g['avg']} ms de média e oscilação de {g['jitter'] or 0} ms. Provável causa: {where}."))
        else:
            out.append(("ok", f"Rede interna boa: {'menos de 1' if g['avg'] < 1 else g['avg']} ms até o roteador, "
                              "sem perda relevante."))
    sig = r.get("signal")
    if sig:
        txt = wifi_text(sig["dbm"])
        lvl = "ok" if txt in ("excelente", "bom") else "warn"
        out.append((lvl, f"Sinal do Wi-Fi {txt} ({sig['dbm']:.0f} dBm)." +
                    (" Aproxime-se do roteador ou use cabo." if lvl == "warn" else "")))
    prov = r.get("provider") or {}
    pname = prov.get("name") or prov.get("org") or ""
    who = f" ({pname})" if pname else ""
    if i is None or i["recv"] == 0:
        out.append(("error", "Sem resposta da internet (1.1.1.1 e 8.8.8.8)." +
                    ("" if lan_bad else f" A rede interna está boa: o problema é no provedor{who} ou no modem.")))
    else:
        if i["loss"] >= 2 or (i["jitter"] or 0) > 30 or (i["avg"] or 0) > 150:
            src = "" if lan_bad else f" Como a rede interna está boa, o problema é do provedor{who}."
            out.append(("error", f"Internet instável: {i['loss']:.0f}% de perda, {i['avg']} ms de média, oscilação de "
                                 f"{i['jitter'] or 0} ms.{src}"))
        else:
            out.append(("ok", f"Internet estável{who}: {i['avg']} ms de média, {i['loss']:.0f}% de perda." +
                        (" (O ping para fora é bloqueado; medido pela porta 443.)" if i.get("tcp") else "")))
    d = r.get("dns")
    if d and "ms" in d:
        if d["ms"] is None:
            out.append(("error", "O DNS não está resolvendo nomes: sites não abrem mesmo com internet."))
        elif d["ms"] > 300:
            out.append(("warn", f"DNS lento ({d['ms']:.0f} ms). Trocar para 1.1.1.1 ou 8.8.8.8 no roteador pode ajudar."))
    return out
