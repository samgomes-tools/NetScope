"""Bandeja do sistema e notificações (sem precisar de um servidor de notificações de verdade)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from netscope import notifier, tray  # noqa: E402

app = QApplication.instance() or QApplication([])


def test_gdbus_args_types():
    a = notifier.gdbus_args('Título "x"', "linha 1\nlinha 2", "critical", [("default", "Abrir"), ("mon", "Monitor")],
                            "network.error", icon="ic")
    assert a[:2] == ["call", "--session"]
    i = a.index("NetScope")
    assert a[i + 1] == "uint32 0" and a[i + 2] == "ic"           # replaces_id precisa ser uint32
    assert a[i + 3] == 'Título "x"' and a[i + 4] == "linha 1\nlinha 2"
    assert a[i + 5] == '["default", "Abrir", "mon", "Monitor"]'
    assert "<byte 2>" in a[i + 6] and '"desktop-entry": <"netscope">' in a[i + 6]
    assert '"category": <"network.error">' in a[i + 6]
    assert a[i + 7] == "int32 -1"


def test_parse_id():
    assert notifier.parse_id("(uint32 42,)\n") == 42
    assert notifier.parse_id("Error: ...") is None


def test_group_and_click(monkeypatch):
    c = notifier.Center()
    sent = []
    monkeypatch.setattr(c, "_send", lambda *a: sent.append(a) or True)
    monkeypatch.setattr(notifier, "enabled", lambda: True)
    c.send("A internet caiu", "", "critical", [("default", "Abrir", "mon")], group=True)
    c.send("Aparelho desconhecido", "", "normal", [("default", "Abrir", "mon")], group=True)
    c._flush()
    assert len(sent) == 1 and sent[0][0] == "2 alertas na rede" and sent[0][2] == "critical"
    opened = []
    c.on_open = opened.append
    c.pending[7] = {"default": "mon", "host": ("host", "10.0.0.5")}
    c._invoked(7, "host")
    c._invoked(8, "default")                  # notificação de outro programa: ignora
    assert opened == [("host", "10.0.0.5")]
    c._closed(7, 2)
    assert 7 not in c.pending


def test_disabled_respected(monkeypatch):
    c = notifier.Center()
    monkeypatch.setattr(c, "_send", lambda *a: True)
    monkeypatch.setattr(notifier, "enabled", lambda: False)
    assert c.send("x") is False
    assert c.send("x", force=True) is True


def test_status_icon():
    for st in (None, "ok", "warn", "error", "busy"):
        ic = tray.status_icon(st)
        assert not ic.isNull() and ic.availableSizes()


def test_animations_toggle_live():
    """Configurações → Animações: desligar vale na hora (sem reiniciar)."""
    from scopekit import anim, theme
    theme.set_animations(False)
    assert not anim.enabled() and anim.duration(200) == 0
    theme.set_animations(True)
    assert anim.enabled() == (theme.kde_info()["anim"] > 0)
