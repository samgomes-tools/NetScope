"""Testes das funções da versão 1.1 (SNMP, UPnP, DHCP/ARP, disponibilidade, conexão, monitor)."""
import os
import struct
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()

from netscope import snmp, upnp, rootprobe, db, conntest  # noqa: E402
from netscope.model import Host  # noqa: E402


def test_snmp_roundtrip():
    pkt = snmp.build_get([snmp.SYS_DESCR, snmp.SYS_NAME], "public", 4242)
    # monta a resposta como um agente faria e confere a leitura
    _, msg, _ = snmp.read_tlv(pkt, 0)
    assert pkt[0] == 0x30 and b"public" in msg
    vbs = snmp.tlv(0x30, snmp.enc_oid(snmp.SYS_DESCR) + snmp.tlv(0x04, "Impressora Ação".encode())) + \
        snmp.tlv(0x30, snmp.enc_oid(snmp.SYS_NAME) + b"\x81\x00") + \
        snmp.tlv(0x30, snmp.enc_oid(snmp.SYS_UPTIME) + snmp.tlv(0x43, (123456).to_bytes(3, "big")))
    body = snmp.enc_int(4242) + snmp.enc_int(0) + snmp.enc_int(0) + snmp.tlv(0x30, vbs)
    resp = snmp.tlv(0x30, snmp.enc_int(1) + snmp.tlv(0x04, b"public") + snmp.tlv(0xA2, body))
    rid, err, out = snmp.parse_response(resp)
    assert rid == 4242 and err == 0
    d = dict(out)
    assert d[snmp.SYS_DESCR] == "Impressora Ação" and d[snmp.SYS_NAME] is None and d[snmp.SYS_UPTIME] == 123456


def test_snmp_long_length_and_oid():
    big = "x" * 300
    t = snmp.tlv(0x04, big.encode())
    tag, val, nxt = snmp.read_tlv(t, 0)
    assert tag == 4 and len(val) == 300 and nxt == len(t)
    o = "1.3.6.1.4.1.8072.3.2.10"
    assert snmp.dec_oid(snmp.enc_oid(o)[2:]) == o


def test_supplies():
    v = {snmp.SUP_DESC + "1": "Black Toner", snmp.SUP_MAX + "1": 2000, snmp.SUP_LEVEL + "1": 300,
         snmp.SUP_DESC + "2": "Waste", snmp.SUP_MAX + "2": -2, snmp.SUP_LEVEL + "2": -3}
    s = snmp.parse_supplies(v)
    assert s[0]["pct"] == 15 and s[1]["pct"] is None and s[1]["state"] == "há suprimento"


def test_upnp_parse():
    h = upnp.parse_ssdp(b"HTTP/1.1 200 OK\r\nLOCATION: http://10.0.0.5:80/d.xml\r\nST: upnp:rootdevice\r\n\r\n")
    assert h["location"] == "http://10.0.0.5:80/d.xml"
    xml = b"""<root xmlns="urn:schemas-upnp-org:device-1-0"><device><deviceType>urn:schemas-upnp-org:device:
    InternetGatewayDevice:1</deviceType><friendlyName>Roteador</friendlyName><manufacturer>TP-Link</manufacturer>
    <modelName>Archer C6</modelName><presentationURL>/admin</presentationURL></device></root>"""
    i = upnp.parse_description(xml, "http://10.0.0.1:1900/d.xml")
    assert i["model"] == "Archer C6" and i["url"] == "http://10.0.0.1:1900/admin"
    assert upnp.guess_kind(i) == "router"
    h = Host("10.0.0.1", alive=True, upnp=i)
    assert h.name == "Roteador" and h.model.startswith("TP-Link Archer") and h.classify() == "router"


def test_dhcp_parse():
    xid = b"\x01\x02\x03\x04"
    frame = rootprobe.dhcp_discover_frame(b"\xaa\xbb\xcc\xdd\xee\xff", xid)
    assert len(frame) >= 14 + 20 + 8 + 300 and frame[:6] == b"\xff" * 6
    # oferta montada a partir do pedido
    bootp = bytearray(frame[42:])
    bootp[0] = 2
    bootp[16:20] = bytes([10, 0, 0, 50])
    opts = b"\x63\x82\x53\x63\x35\x01\x02\x36\x04\x0a\x00\x00\x01\x03\x04\x0a\x00\x00\x01\x06\x08\x08\x08\x08\x08\x01\x01\x01\x01\xff"
    payload = bytes(bootp[:236]) + opts
    info = rootprobe.parse_dhcp(payload)
    assert info["type"] == 2 and info["server_id"] == "10.0.0.1" and info["yiaddr"] == "10.0.0.50"
    assert info["dns"] == ["8.8.8.8", "1.1.1.1"] and info["xid"] == xid.hex()


def test_uptime_stats():
    now = 1_000_000.0
    rows = [(now - 3600 + i * 60, not (20 <= i < 30), 2.0) for i in range(60)]
    st = db.uptime_stats(rows, now - 3600, now)
    assert 80 < st["pct"] < 86 and len(st["outages"]) == 1
    b = db.buckets(rows, now - 3600, now, 6)
    assert b[0][0] == "up" and b[2][0] == "down" and b[3][0] == "up"
    # buraco sem dados não conta como queda
    st2 = db.uptime_stats([(now - 3600, True, 1.0), (now - 10, True, 1.0)], now - 3600, now)
    assert st2["pct"] == 100.0


def test_db_events_and_samples():
    d = db.DB(os.path.join(tempfile.mkdtemp(), "t.db"))
    d.add_samples([("aa", True, 1.0), ("aa", False, None)])
    assert d.has_samples("aa") and len(d.samples("aa", 0)) == 2
    d.add_event("novo", "warn", "Teste", "x", "10.0.0.9")
    assert d.events()[0]["title"] == "Teste"
    d.add_speedtest({"ts": time.time(), "verdict": []})
    assert len(d.speedtests()) == 1


def test_conn_summary_and_verdict():
    s = conntest.summarize([1.0, None, 3.0, 2.0], 4)
    assert s["loss"] == 25.0 and s["recv"] == 3 and s["jitter"] == 1.5
    good = conntest.summarize([1.0] * 20, 20)
    bad_lan = conntest.summarize([1.0, None, 40.0, None, 2.0, 60.0] * 5, 30)
    inet_ok = conntest.summarize([20.0] * 20, 20)
    v = conntest.verdict({"gateway": bad_lan, "internet": inet_ok, "wifi": True})
    assert v[0][0] == "error" and "Wi-Fi" in v[0][1]
    v = conntest.verdict({"gateway": good, "internet": conntest.summarize([None] * 10, 10)})
    assert any("provedor" in t for _, t in v)
    v = conntest.verdict({"gateway": good, "internet": inet_ok, "provider": {"name": "Brisanet"}})
    assert any("Brisanet" in t for _, t in v)


def test_monitor_transitions():
    from netscope import monitor
    evs = []

    class Fake:
        cfg = {"misses": 2}

        def _event(self, kind, level, title, detail="", ip="", mac="", notify=True):
            evs.append((level, title))

    f = Fake()
    st = {}
    tr = monitor.Monitor._transition
    tr(f, st, True, 1.0, 100, "PC", "favorito")
    tr(f, st, False, None, 160, "PC", "favorito")       # 1ª falha: ainda não alerta
    assert not evs
    tr(f, st, False, None, 220, "PC", "favorito")       # 2ª falha: caiu
    tr(f, st, True, 1.0, 400, "PC", "favorito")         # voltou
    assert [e[0] for e in evs] == ["error", "ok"] and "3 min" in monitor.fmt_dur(180)


def test_supply_names():
    from netscope.widgets import supply_name
    assert supply_name("Yellow Ink Bottle") == "Tinta amarela" and supply_name("Black Toner Cartridge") == "Toner preto"


def test_icmp_packet_struct():
    assert struct.calcsize("!BBHHH") == 8
