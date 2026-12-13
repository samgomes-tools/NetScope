"""Testes do núcleo (rodar: python3 -m pytest tests)."""
import os
import socket
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from netscope import net, probes, oui, actions, export, deps  # noqa: E402
from netscope.model import Host  # noqa: E402
from netscope.dialogs import parse_ports  # noqa: E402


def test_parse_targets():
    ips, err = net.parse_targets("192.168.0.1-3, 10.0.0.0/30;172.16.0.9 192.168.0.2")
    assert ips == ["192.168.0.1", "192.168.0.2", "192.168.0.3", "10.0.0.1", "10.0.0.2", "172.16.0.9"] and not err
    ips, err = net.parse_targets("10.0.0.250-10.0.1.2")
    assert len(ips) == 9 and ips[-1] == "10.0.1.2"
    _, err = net.parse_targets("10.0.0.0/8")
    assert err
    _, err = net.parse_targets("999.1.1.1-2")
    assert err


def test_range_text():
    import ipaddress
    assert net.range_text(ipaddress.ip_network("192.168.1.0/24")) == "192.168.1.1-254"
    assert net.range_text(ipaddress.ip_network("10.0.0.0/22")) == "10.0.0.1-10.0.3.254"


def test_oui():
    assert oui.vendor("b8:27:eb:00:00:01") == "Raspberry Pi"
    assert oui.vendor("00:0a:eb:00:00:01") == "TP-Link"
    assert "aleatório" in oui.vendor("da:a1:19:00:00:01")
    assert oui.vendor("52:54:00:12:34:56") == "QEMU/KVM"


def test_ports():
    assert parse_ports("22, 80-82,443") == [22, 80, 81, 82, 443]
    assert parse_ports("0") is None and parse_ports("abc") is None


def test_netbios_parse():
    # resposta NBSTAT montada à mão: PC01 (único), GRUPO (grupo), MAC 00:11:22:33:44:55
    def nm(n, suf, flags):
        return n.ljust(15).encode() + bytes([suf]) + flags.to_bytes(2, "big")
    body = bytes([3]) + nm("PC01", 0, 0x0400) + nm("GRUPO", 0, 0x8400) + nm("PC01", 0x20, 0x0400) + bytes.fromhex("001122334455")
    pkt = b"\x00\x01\x84\x00\x00\x00\x00\x01\x00\x00\x00\x00" + b"\x20" + b"A" * 32 + b"\x00" + b"\x00\x21\x00\x01" + \
        b"\x00\x00\x00\x00" + len(body).to_bytes(2, "big") + body
    r = probes.parse_nbstat(pkt)
    assert r == {"name": "PC01", "workgroup": "GRUPO", "mac": "00:11:22:33:44:55"}


def test_http_parse():
    r = probes.parse_http(b"HTTP/1.1 200 OK\r\nServer: lighttpd\r\nContent-Type: text/html; charset=iso-8859-1\r\n\r\n"
                          b"<html><title>Configura\xe7\xe3o  do\n roteador</title>")
    assert r["title"] == "Configuração do roteador" and r["server"] == "lighttpd" and r["status"] == 200


def test_magic_packet_and_send():
    pkt = actions.magic_packet("AA:BB:CC:DD:EE:FF")
    assert len(pkt) == 102 and pkt[:6] == b"\xff" * 6 and pkt[6:12] == bytes.fromhex("aabbccddeeff")
    r = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    r.bind(("127.0.0.1", 0))
    port = r.getsockname()[1]
    r.settimeout(2)
    assert actions.wake("aa:bb:cc:dd:ee:ff", "127.0.0.1", port) >= 1
    data, _ = r.recvfrom(200)
    assert data == pkt


def test_classify():
    h = Host("10.0.0.5", alive=True, vendor="Epson", ports={"9100": {"name": "x", "info": ""}})
    assert h.classify() == "printer"
    h = Host("10.0.0.6", alive=True, netbios="PC", ports={"445": {}, "3389": {}})
    assert h.classify() == "windows"
    h = Host("10.0.0.7", alive=True, vendor="MAC privado (aleatório)")
    assert h.classify() == "phone"


def test_export(tmp_path=None):
    d = tempfile.mkdtemp()
    hs = [Host("10.0.0.5", alive=True, netbios="CAIXA", mac="00:11:22:33:44:55", vendor="Dell",
               ports={"445": {"name": "SMB", "info": ""}})]
    for ext in ("csv", "html", "json"):
        p = os.path.join(d, "x." + ext)
        export.export(hs, p)
        txt = open(p, encoding="utf-8-sig").read()
        assert "CAIXA" in txt


def test_deps_structure():
    for d in deps.status():
        assert d["key"] and d["desc"]
