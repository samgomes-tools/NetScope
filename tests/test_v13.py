"""Testes da versão 1.3: provedor e DNS em uso."""
import os
import struct
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()

from netscope import isp  # noqa: E402


def test_friendly_isp():
    assert isp.friendly_isp("AS28126 BRISANET SERVICOS DE TELECOMUNICACOES S.A") == "Brisanet"
    assert isp.friendly_isp("AS28573 Claro NXT Telecomunicacoes Ltda") == "Claro"
    assert isp.friendly_isp("AS26599 TELEFONICA BRASIL S.A") == "Vivo"
    assert isp.friendly_isp("AS99999 Fibra Sertão Ltda") == "Fibra Sertão"


def test_parse_providers():
    p = isp.parse_ipinfo({"ip": "177.1.2.3", "org": "AS28126 BRISANET SERVICOS DE TELECOMUNICACOES S.A",
                          "city": "Pereiro", "region": "Ceará"})
    assert p["asn"] == "AS28126" and p["name"] == "Brisanet" and p["ip"] == "177.1.2.3"
    q = isp.parse_ipapi({"query": "189.1.1.1", "isp": "Telemar Norte Leste S.A.", "as": "AS7738 Telemar",
                         "city": "Recife", "regionName": "Pernambuco"})
    assert q["name"] == "Oi" and q["asn"] == "AS7738"


def test_describe_dns():
    assert isp.describe_dns("8.8.8.8") == "Google Public DNS"
    assert isp.describe_dns("1.1.1.1") == "Cloudflare"
    assert isp.describe_dns("192.168.0.1", ["192.168.0.1"]).startswith("Roteador")
    assert isp.describe_dns("10.0.0.5") == "Servidor da rede local"
    assert isp.describe_dns("200.150.1.1") == "DNS do provedor"


def test_parse_txt():
    q = b"\x12\x34\x81\x80\x00\x01\x00\x01\x00\x00\x00\x00"
    name = b"\x03o-o\x06myaddr\x01l\x06google\x03com\x00"
    txt = b"201.17.0.10"
    ans = b"\xc0\x0c" + struct.pack("!HHIH", 16, 1, 60, len(txt) + 1) + bytes([len(txt)]) + txt
    data = q + name + struct.pack("!HH", 16, 1) + ans
    assert isp.parse_txt(data, 0x1234) == ["201.17.0.10"]
    assert isp.parse_txt(data, 0x9999) == []
