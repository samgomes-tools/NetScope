"""Modo avançado: executa as sondas de rootprobe com privilégio.

- Se o app já tem permissão (rodando como root), roda direto.
- Senão, abre UM ajudante via pkexec (a senha é pedida uma vez por sessão), usando o python3 do sistema.
  O código vai como argumento (-c), sem arquivo temporário que pudesse ser trocado no caminho.
"""
import inspect
import json
import os
import shutil
import subprocess
import threading

from . import rootprobe

SYSTEM_PYTHONS = ("/usr/bin/python3", "/bin/python3", "/usr/local/bin/python3")


def system_python():
    for p in SYSTEM_PYTHONS:
        if os.path.exists(p) and os.access(p, os.X_OK):
            return p
    return None


class RootHelper:
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()
        self.local = rootprobe.can_raw()
        self.last_error = ""

    @property
    def active(self):
        return self.local or (self.proc is not None and self.proc.poll() is None)

    def availability(self):
        """Texto curto sobre o que falta para ativar."""
        if self.local:
            return "ok"
        if not shutil.which("pkexec"):
            return "Falta o pkexec (polkit) para pedir a senha de administrador."
        if not system_python():
            return "Falta o Python do sistema (pacote python / python3)."
        return "ok"

    def start(self):
        """Inicia o ajudante (pede a senha). Bloqueia até a resposta; chame fora da thread da interface."""
        if self.active:
            return True
        if self.availability() != "ok":
            self.last_error = self.availability()
            return False
        code = inspect.getsource(rootprobe)  # termina chamando serve() (bloco __main__)
        env = {k: v for k, v in os.environ.items() if k in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY",
                                                             "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "LANG")}
        env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        try:
            self.proc = subprocess.Popen(["pkexec", system_python(), "-I", "-c", code], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                                         env=env, start_new_session=True)
        except OSError as e:
            self.last_error = str(e)
            self.proc = None
            return False
        r = self._call({"cmd": "hello"}, timeout=180)
        if not r or not r.get("ok"):
            err = ""
            if self.proc and self.proc.poll() is not None:
                err = (self.proc.stderr.read() or "").strip()
                code_ = self.proc.returncode
                self.last_error = "Autorização cancelada." if code_ in (126, 127) else (err or f"código {code_}")
            self.stop()
            return False
        return True

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.close()
                p.wait(timeout=2)
            except Exception:
                p.kill()

    def _call(self, req, timeout=15):
        with self.lock:
            p = self.proc
            if p is None or p.poll() is not None:
                return None
            try:
                p.stdin.write(json.dumps(req) + "\n")
                p.stdin.flush()
            except (BrokenPipeError, OSError):
                return None
            result = {}

            def rd():
                result["line"] = p.stdout.readline()

            t = threading.Thread(target=rd, daemon=True)
            t.start()
            t.join(timeout)
            line = result.get("line")
            if not line:
                return None
            try:
                return json.loads(line)
            except ValueError:
                return None

    def call(self, req, timeout=15):
        if self.local:
            try:
                return rootprobe.handle(req)
            except Exception as e:
                return {"error": str(e)}
        return self._call(req, timeout)

    # ------------------------------------------------------------ atalhos
    def arp(self, iface, ips, timeout=1.5):
        if not self.active or not ips:
            return None
        r = self.call({"cmd": "arp", "iface": iface, "ips": ips, "timeout": timeout}, timeout + 10)
        return (r or {}).get("replies")

    def dhcp(self, iface, timeout=4.0):
        if not self.active:
            return None
        return self.call({"cmd": "dhcp", "iface": iface, "timeout": timeout}, timeout + 10)


HELPER = RootHelper()
