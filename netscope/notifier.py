"""Notificações da área de trabalho, nativas do KDE Plasma (e de qualquer área de trabalho que siga o padrão
freedesktop: GNOME, XFCE, Cinnamon...).

A notificação é enviada pelo D-Bus (org.freedesktop.Notifications, com `gdbus`, que garante os tipos que o
Plasma exige) com botões de ação: clicar abre o NetScope direto na página certa (Monitor, aparelho, mapa…).
Os cliques chegam de volta pelo sinal ActionInvoked, ouvido pelo QtDBus.

Na falta do gdbus usa o `notify-send` (sem botões) e, por último, o balão do ícone da bandeja.
Vários alertas em sequência (ex.: 5 aparelhos desconhecidos numa varredura) viram uma notificação só.
"""
import os
import re
import shutil
import subprocess

from PySide6.QtCore import QObject, QProcess, QTimer, Slot, SLOT

from . import actions, store

DBUS_NAME = "org.freedesktop.Notifications"
DBUS_PATH = "/org/freedesktop/Notifications"
GROUP_MS = 1500           # alertas que chegam juntos dentro deste tempo viram uma notificação só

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


def enabled():
    """Chave geral 'Mostrar notificações do sistema' (Configurações → Bandeja e notificações)."""
    return bool(store.settings().get("monitor", {}).get("notify", True))


def available():
    return bool(shutil.which("gdbus") or shutil.which("notify-send"))


def _gv(s):
    """Texto como string GVariant (entre aspas, com escapes) para a linha de comando do gdbus."""
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def gdbus_args(title, body, urgency="normal", actions_=(), category="", icon=None, timeout=-1):
    """Argumentos do `gdbus call` para org.freedesktop.Notifications.Notify (assinatura susssasa{sv}i)."""
    acts = "[" + ", ".join(_gv(x) for k, lb in actions_ for x in (k, lb)) + "]"
    hints = {"urgency": "<byte %d>" % {"low": 0, "normal": 1, "critical": 2}.get(urgency, 1),
             "desktop-entry": "<%s>" % _gv("netscope")}
    if category:
        hints["category"] = "<%s>" % _gv(category)
    hint_s = "{" + ", ".join(f"{_gv(k)}: {v}" for k, v in hints.items()) + "}"
    return ["call", "--session", "--dest", DBUS_NAME, "--object-path", DBUS_PATH,
            "--method", DBUS_NAME + ".Notify", "NetScope", "uint32 0", icon or icon_path(), title, body,
            acts, hint_s, "int32 %d" % timeout]


def command(title, body, urgency="normal"):
    """Comando simples (sem botões), usado na falta do gdbus."""
    if shutil.which("gdbus"):
        return ["gdbus"] + gdbus_args(title, body, urgency)
    if shutil.which("notify-send"):
        return ["notify-send", "-a", "NetScope", "-i", icon_path(), "-u", urgency, title, body]
    return None


def parse_id(out):
    """'(uint32 42,)' -> 42."""
    m = re.search(r"uint32\s+(\d+)", out or "")
    return int(m.group(1)) if m else None


class Center(QObject):
    """Envia as notificações e trata os cliques nelas. Um por app (veja center())."""

    def __init__(self):
        super().__init__()
        self.tray = None           # QSystemTrayIcon (último recurso para mostrar a notificação)
        self.on_open = None        # função(alvo) chamada ao clicar: abre a janela no lugar certo
        self.pending = {}          # id da notificação -> {chave da ação: alvo}
        self._procs = []
        self._queue = []
        self._group_t = QTimer(self)
        self._group_t.setSingleShot(True)
        self._group_t.timeout.connect(self._flush)
        self.listening = False
        self.scan_requested = False  # varredura pedida pela bandeja: avisa no fim mesmo sem a opção ligada
        self.sent = []             # histórico curto (para os testes e o diagnóstico)
        try:
            from PySide6.QtDBus import QDBusConnection
            bus = QDBusConnection.sessionBus()
            if bus.isConnected():
                self.listening = bus.connect("", DBUS_PATH, DBUS_NAME, "ActionInvoked", self,
                                             SLOT("_invoked(uint,QString)"))
                bus.connect("", DBUS_PATH, DBUS_NAME, "NotificationClosed", self, SLOT("_closed(uint,uint)"))
        except Exception:
            self.listening = False

    # ------------------------------------------------------------ envio
    def send(self, title, body="", urgency="normal", targets=None, category="", force=False, group=False):
        """Mostra uma notificação. targets: [(chave, rótulo do botão, alvo)], a chave 'default' é o clique na
        própria notificação. alvo é passado para on_open (ex.: 'mon', ('host', ip), 'restart').
        group=True junta com outras que chegarem em seguida. Devolve False se não deu para notificar."""
        if not force and not enabled():
            return False
        item = (title, body, urgency, list(targets or []), category)
        if group:
            self._queue.append(item)
            self._group_t.start(GROUP_MS)
            return True
        return self._send(*item)

    def _flush(self):
        q, self._queue = self._queue, []
        if not q:
            return
        if len(q) == 1:
            self._send(*q[0])
            return
        urg = "critical" if any(x[2] == "critical" for x in q) else "normal"
        lines = [x[0] for x in q[:4]] + ([f"… e mais {len(q) - 4}"] if len(q) > 4 else [])
        self._send(f"{len(q)} alertas na rede", "\n".join("• " + t for t in lines), urg,
                   [("default", "Abrir", "mon"), ("mon", "Ver no Monitor", "mon")], "network")

    def _send(self, title, body, urgency, targets, category):
        self.sent = (self.sent + [(title, body, urgency, [t[0] for t in targets])])[-50:]
        acts = [(k, lb) for k, lb, _t in targets]
        if shutil.which("gdbus"):
            p = QProcess(self)
            env = actions._env()
            from PySide6.QtCore import QProcessEnvironment
            pe = QProcessEnvironment()
            for k, v in env.items():
                pe.insert(k, v)
            p.setProcessEnvironment(pe)
            amap = {k: t for k, _lb, t in targets}

            def done(_code, _st, p=p):
                try:
                    out = bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
                except RuntimeError:  # o app está fechando
                    return
                nid = parse_id(out)
                if nid is not None and amap:
                    self.pending[nid] = amap
                    while len(self.pending) > 100:
                        self.pending.pop(next(iter(self.pending)))
                elif _code != 0:  # sem servidor de notificações respondendo: tenta o balão da bandeja
                    self._fallback(title, body, urgency, targets)
                if p in self._procs:
                    self._procs.remove(p)
                p.deleteLater()
            p.finished.connect(done)
            self._procs.append(p)
            p.start("gdbus", gdbus_args(title, body, urgency, acts, category))
            return True
        cmd = command(title, body, urgency)
        if cmd:
            try:
                subprocess.Popen(cmd, env=actions._env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
                return True
            except OSError:
                pass
        return self._fallback(title, body, urgency, targets)

    def _fallback(self, title, body, urgency, targets):
        t = self.tray
        if t is None or not t.isVisible():
            return False
        from PySide6.QtWidgets import QSystemTrayIcon
        icon = QSystemTrayIcon.Critical if urgency == "critical" else QSystemTrayIcon.Information
        default = next((x[2] for x in targets if x[0] == "default"), None)
        t.setProperty("_click_target", default)
        t.showMessage(title, body, icon, 8000)
        return True

    # ------------------------------------------------------------ cliques
    @Slot("uint", str)
    def _invoked(self, nid, key):
        amap = self.pending.get(int(nid))
        if not amap:
            return  # notificação de outro programa
        target = amap.get(key, amap.get("default"))
        if self.on_open and target is not None:
            self.on_open(target)

    @Slot("uint", "uint")
    def _closed(self, nid, _why):
        self.pending.pop(int(nid), None)


_center = None


def center():
    global _center
    if _center is None:
        _center = Center()
    return _center


def notify(title, body="", urgency="normal", **kw):
    """Atalho: notificação simples (respeita a chave geral de notificações, a menos que force=True)."""
    return center().send(title, body, urgency, **kw)
