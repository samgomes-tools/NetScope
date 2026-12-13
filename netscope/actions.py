"""Ações sobre um aparelho: abrir web/FTP/compartilhamento, SSH, Wake-on-LAN, desligar remoto."""
import os
import shutil
import socket
import subprocess
import tempfile


def _env():
    """Ambiente limpo para programas externos (sem as variáveis do AppImage)."""
    env = dict(os.environ)
    for k in ("LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
              "QML2_IMPORT_PATH", "PYTHONNOUSERSITE"):
        orig = env.pop("NETSCOPE_ORIG_" + k, None)
        if orig is not None:
            env[k] = orig
        else:
            env.pop(k, None)
    return env


def spawn(cmd):
    try:
        subprocess.Popen(cmd, env=_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return ""
    except OSError as e:
        return str(e)


def open_url(url):
    if shutil.which("xdg-open"):
        return spawn(["xdg-open", url])
    return "xdg-open não encontrado"


def open_share(ip, share=""):
    return open_url(f"smb://{ip}/{share}" if share else f"smb://{ip}/")


TERMINALS = [("konsole", ["konsole", "-e"]), ("gnome-terminal", ["gnome-terminal", "--"]),
             ("kgx", ["kgx", "--"]), ("xfce4-terminal", ["xfce4-terminal", "-x"]),
             ("tilix", ["tilix", "-e"]), ("alacritty", ["alacritty", "-e"]), ("kitty", ["kitty"]),
             ("foot", ["foot"]), ("wezterm", ["wezterm", "start", "--"]), ("lxterminal", ["lxterminal", "-e"]),
             ("mate-terminal", ["mate-terminal", "--"]), ("xterm", ["xterm", "-e"])]


def terminal():
    for name, prefix in TERMINALS:
        if shutil.which(name):
            return prefix
    return None


def in_terminal(args):
    t = terminal()
    if not t:
        return "Nenhum terminal encontrado (Konsole, GNOME Terminal, xterm...)."
    return spawn(t + args)


def ssh(ip, user="", port=22):
    if not shutil.which("ssh"):
        return "O cliente SSH (openssh) não está instalado. Veja a aba Diagnóstico."
    target = f"{user}@{ip}" if user else ip
    args = ["ssh", target] + (["-p", str(port)] if port != 22 else [])
    return in_terminal(args)


# ------------------------------------------------------------------ Wake-on-LAN
def magic_packet(mac):
    m = mac.replace(":", "").replace("-", "").strip()
    if len(m) != 12:
        raise ValueError("MAC inválido")
    return b"\xff" * 6 + bytes.fromhex(m) * 16


def wake(mac, broadcast="255.255.255.255", port=9):
    pkt = magic_packet(mac)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sent = 0
    for addr in {broadcast, "255.255.255.255"}:
        for p in {port, 7}:
            try:
                s.sendto(pkt, (addr, p))
                sent += 1
            except OSError:
                pass
    s.close()
    return sent


# ------------------------------------------------------------------ desligar/reiniciar Windows remoto
def remote_shutdown(ip, user, password, domain="", reboot=False, timeout=30, message="", force=True, abort=False):
    """Usa 'net rpc' do Samba. A senha vai em arquivo temporário (0600), nunca na linha de comando."""
    if not shutil.which("net"):
        return False, "O comando 'net' (Samba) não está instalado. Veja a aba Diagnóstico."
    fd, auth = tempfile.mkstemp(prefix="netscope-auth-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(f"username = {user}\npassword = {password}\n" + (f"domain = {domain}\n" if domain else ""))
        if abort:
            cmd = ["net", "rpc", "abortshutdown", "-I", ip, "-A", auth]
        else:
            cmd = ["net", "rpc", "shutdown", "-I", ip, "-A", auth, "-t", str(timeout)]
            if reboot:
                cmd.append("-r")
            if force:
                cmd.append("-f")
            if message:
                cmd += ["-C", message]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=25, env=dict(os.environ, LC_ALL="C"))
        out = (r.stdout + r.stderr).strip()
        if r.returncode == 0:
            return True, out or "Comando aceito."
        if "ACCESS_DENIED" in out or "LOGON_FAILURE" in out:
            return False, "Acesso negado: confira usuário e senha (precisa ser administrador do PC)."
        if any(x in out for x in ("HOST_UNREACHABLE", "IO_TIMEOUT", "CONNECTION_REFUSED", "Could not connect")):
            return False, "Não consegui conectar: o PC está desligado ou a porta 445 (compartilhamento) está bloqueada."
        if "NOT_SUPPORTED" in out or "RPC_PROCNUM" in out:
            return False, "Este aparelho não aceita desligamento remoto (só PCs Windows aceitam)."
        return False, out or f"Falhou (código {r.returncode})."
    except subprocess.TimeoutExpired:
        return False, "Tempo esgotado: o PC não respondeu."
    finally:
        try:
            os.unlink(auth)
        except OSError:
            pass
