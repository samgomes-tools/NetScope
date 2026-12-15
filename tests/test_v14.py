"""Testes da versão 1.4: tema Breeze (Plasma 6), animações e atualização automática."""
import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()

from scopekit import theme, updater  # noqa: E402


def test_versions():
    assert updater.parse_version("v1.4.0") == (1, 4, 0, 1)
    assert updater.parse_version("1.4") == (1, 4, 0, 1)
    assert updater.is_newer("v1.4.0", "1.3.1")
    assert updater.is_newer("1.10.0", "1.9.9")
    assert not updater.is_newer("v1.3.1", "1.3.1")
    assert not updater.is_newer("1.4.0-beta", "1.4.0")
    assert not updater.is_newer("lixo", "1.0.0")


def test_pick_asset():
    assets = [{"name": "NetScope-1.4.0-aarch64.AppImage"}, {"name": "NetScope-1.4.0-x86_64.AppImage"},
              {"name": "NetScope-1.4.0-x86_64.AppImage.sha256"}]
    assert updater.pick_asset(assets, "x86_64")["name"] == "NetScope-1.4.0-x86_64.AppImage"
    assert updater.pick_asset([{"name": "codigo.zip"}], "x86_64") is None


def test_sentence_case():
    theme.configure({"theme": "breeze-dark"})
    assert theme.sentence("VERIFICAR DHCP AGORA") == "Verificar DHCP agora"
    assert theme.sentence("▶  INICIAR MONITOR") == "▶  Iniciar monitor"
    assert theme.sentence("● PRONTO") == "● Pronto"
    assert theme.sentence("VARRENDO 46%") == "Varrendo 46%"
    assert theme.sentence("Já normal") == "Já normal"
    assert theme.sentence("WAKE-ON-LAN") == "Wake-on-LAN"
    theme.configure({"theme": "classic"})
    assert theme.sentence("VERIFICAR DHCP AGORA") == "VERIFICAR DHCP AGORA"


def test_color_mapping():
    theme.configure({"theme": "classic"})
    assert theme.c("#a4d007") == "#a4d007"
    theme.configure({"theme": "breeze-dark", "kde_accent": False})
    assert theme.c("#a4d007") == "#27ae60"
    assert theme.c("#66c0f4") == "#3daee9"
    assert theme.css("color:#ff6b6b; x") == "color:#da4453; x"
    theme.configure({"theme": "breeze-light", "kde_accent": False})
    assert theme.c("#ffffff") == "#232629"  # texto forte fica escuro no tema claro
    assert theme.c("#123456") == "#123456"  # cores desconhecidas passam direto


def test_kde_globals(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "kdeglobals").write_text("[General]\nAccentColor=233,100,33\nColorScheme=BreezeLight\n"
                                    "[Colors:Window]\nBackgroundNormal=239,240,241\n[KDE]\nAnimationDurationFactor=0.5\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    info = theme.kde_info()
    assert info == {"dark": False, "accent": "#e96421", "anim": 0.5}
    assert theme.configure({"theme": "auto"}) == "breeze-light"
    assert theme.pal()["accent"] == "#e96421"
    assert theme.animation_factor() == 0.5
    theme.configure({"theme": "auto", "animations": False})
    assert theme.animation_factor() == 0


class _Server:
    """Servidor HTTP local que imita a API de lançamentos do GitHub."""

    def __init__(self, payload, blob):
        self.blob = blob
        self.sha = hashlib.sha256(blob).hexdigest()  # soma publicada (fixa, mesmo se o arquivo mudar)
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.startswith("/api"):
                    body = json.dumps(outer.payload).encode()
                elif self.path.endswith(".sha256"):
                    body = f"{outer.sha}  NetScope-9.9.9-x86_64.AppImage\n".encode()
                else:
                    body = outer.blob
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.payload = payload(self.url)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


def test_check_download_install(tmp_path, monkeypatch):
    blob = b"\x7fELF" + os.urandom(300_000)
    srv = _Server(lambda u: {
        "tag_name": "v9.9.9", "name": "NetScope 9.9.9", "body": "* novidade", "html_url": u + "/page",
        "assets": [{"name": "NetScope-9.9.9-x86_64.AppImage", "size": len(blob),
                    "browser_download_url": u + "/NetScope-9.9.9-x86_64.AppImage"},
                   {"name": "NetScope-9.9.9-x86_64.AppImage.sha256", "size": 90,
                    "browser_download_url": u + "/NetScope-9.9.9-x86_64.AppImage.sha256"}]}, blob)
    monkeypatch.setattr(updater, "API", srv.url + "/api/{repo}")
    monkeypatch.setattr(updater, "_arch", lambda: "x86_64")
    monkeypatch.setattr(updater, "_ssl_ctx", lambda: None)
    current = tmp_path / "NetScope.AppImage"
    current.write_bytes(b"\x7fELFvelho")
    current.chmod(0o755)
    monkeypatch.setenv("APPIMAGE", str(current))

    assert updater.check("x/y", "9.9.9") is None
    info = updater.check("x/y", "1.4.0")
    assert info["version"] == "9.9.9" and info["sha256_url"]
    seen = []
    tmp = updater.download(info, lambda d, t: seen.append((d, t)))
    assert os.path.dirname(tmp) == str(tmp_path)
    assert seen[-1] == (len(blob), len(blob))
    path = updater.install(tmp)
    assert path == str(current)
    assert current.read_bytes() == blob
    assert os.access(current, os.X_OK)
    assert [p.name for p in tmp_path.iterdir()] == ["NetScope.AppImage"]

    # soma errada: não instala e não deixa lixo
    srv.blob = blob + b"x"
    srv.payload["assets"][0]["size"] = len(srv.blob)
    try:
        updater.download(updater.check("x/y", "1.4.0"))
        raise AssertionError("deveria falhar")
    except updater.UpdateError as e:
        assert "SHA-256" in str(e)
    assert [p.name for p in tmp_path.iterdir()] == ["NetScope.AppImage"]
    srv.httpd.shutdown()


def test_map_layout():
    from netscope.model import Host
    from netscope.pages import map as m
    hosts = [Host(ip="192.168.0.1", alive=True, kind="router", is_gateway=True)]
    kinds = ["windows", "phone", "phone", "tv", "printer", "iot", "nas", "device", "linux"] * 4
    for i, k in enumerate(kinds):
        hosts.append(Host(ip=f"192.168.0.{10 + i}", alive=True, kind=k, vendor="Acme"))
    gw, pos, groups, _ = m.layout(hosts, "type")
    assert gw is hosts[0]
    assert len(pos) == len(kinds) and "192.168.0.1" not in pos
    assert sum(len(g[3]) for g in groups) == len(kinds)
    pts = list(pos.values())
    # nenhum par de aparelhos encavalado
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            d = ((pts[i].x() - pts[j].x()) ** 2 + (pts[i].y() - pts[j].y()) ** 2) ** 0.5
            assert d > m.NODE * 1.5, (i, j, d)
    gw, pos, groups, _ = m.layout(hosts, "vendor")
    assert [g[1] for g in groups] == ["Acme"]
    # árvore: todos os aparelhos abaixo do roteador, sem encavalar
    gw, pos, groups, inet = m.layout(hosts, "type", "tree")
    assert len(pos) == len(kinds) and inet.y() < 0
    pts = list(pos.values())
    assert all(p.y() > 0 for p in pts)
    assert len({(round(p.x()), round(p.y())) for p in pts}) == len(pts)


def test_status_states():
    from netscope.model import Host
    from netscope import status as s
    mk = lambda **k: Host(ip="10.0.0.5", **k)  # noqa: E731
    assert s.state(mk(alive=True, method="ICMP", latency=3)) == s.OK
    assert s.state(mk(alive=True, method="ICMP", latency=45)) == s.SLOW
    assert s.state(mk(alive=True, method="ICMP", latency=250)) == s.LAG
    assert s.state(mk(alive=True, method="ARP")) == s.NOPING
    assert s.state(mk(alive=True, method="TCP")) == s.NOPING
    assert s.state(mk(alive=False)) == s.OFF
    h = mk(alive=True, method="ICMP", latency=250)
    h.is_new = True
    assert s.state(h) == s.NEW and s.link_state(h) == s.LAG  # bolinha "novo", ligação continua "ping alto"
    h.conflict = ["aa:bb:cc:dd:ee:ff", "11:22:33:44:55:66"]
    assert s.state(h) == s.CONFLICT
    # cada estado tem cor, texto e desenho próprios
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtCore import QPointF
    assert len({s.color(x).name() for x in (s.OK, s.SLOW, s.LAG, s.NOPING, s.OFF, s.NEW)}) == 6
    img = QImage(40, 40, QImage.Format_ARGB32)
    for st in (s.OK, s.SLOW, s.LAG, s.NOPING, s.OFF, s.NEW, s.CONFLICT):
        img.fill(0)
        p = QPainter(img)
        s.paint_dot(p, QPointF(20, 20), 5, st)
        p.end()
        assert s.TEXT[st] and any(img.pixel(x, y) for x in range(10, 31) for y in range(10, 31))


def test_status_shapes_distinct():
    """Cada estado tem forma própria (sem animação): os desenhos não podem ser iguais."""
    from netscope import status as s
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtCore import QPointF
    shapes = set()
    for st in (s.OK, s.SLOW, s.LAG, s.NOPING, s.OFF, s.NEW, s.CONFLICT):
        img = QImage(30, 30, QImage.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        s.paint_dot(p, QPointF(15, 15), 6, st)
        p.end()
        shapes.add(tuple(img.pixel(x, y) >> 24 > 100 for x in range(30) for y in range(30)))
    assert len(shapes) == 7
