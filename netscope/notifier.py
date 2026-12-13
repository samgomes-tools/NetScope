"""Notificações da área de trabalho (KDE, GNOME, XFCE...) via notify-send ou, na falta dele, gdbus."""
import os
import shutil
import subprocess

from . import actions, store

_icon = None


def icon_path():
    """Grava o ícone do app em ~/.cache para a notificação mostrar o logo."""
    global _icon
    if _icon and os.path.exists(_icon):
        return _icon
    try:
        from . import icons
        d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "netscope")
        os.makedirs(d, exist_ok=True)
        _icon = os.path.join(d, "netscope.png")
        if not os.path.exists(_icon):
            icons.logo_pixmap(128).save(_icon)
        return _icon
    except Exception:
        return "network-wired"


def command(title, body, urgency="normal"):
    """Monta o comando de notificação (ou None se não houver como notificar)."""
    ic = icon_path()
    if shutil.which("notify-send"):
        return ["notify-send", "-a", "NetScope", "-i", ic, "-u", urgency, title, body]
    if shutil.which("gdbus"):
        hints = "{'urgency': <byte %d>}" % {"low": 0, "normal": 1, "critical": 2}.get(urgency, 1)
        return ["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications",
                "--object-path", "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.Notify",
                "NetScope", "0", ic, title, body, "[]", hints, "8000"]
    return None


def notify(title, body, urgency="normal"):
    if not store.settings().get("monitor", {}).get("notify", True):
        return False
    cmd = command(title, body, urgency)
    if not cmd:
        return False
    try:
        subprocess.Popen(cmd, env=actions._env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


def available():
    return bool(shutil.which("notify-send") or shutil.which("gdbus"))
