"""Detecção da distribuição e instalação de pacotes (Arch, Debian/Ubuntu, Fedora, openSUSE). Sem AUR."""
import os
import shutil


def os_release():
    info = {}
    for path in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            with open(path) as f:
                for line in f:
                    if "=" in line:
                        k, v = line.rstrip("\n").split("=", 1)
                        info[k] = v.strip().strip('"')
            break
        except OSError:
            continue
    return info


def family():
    """Retorna 'arch', 'debian', 'fedora', 'suse' ou 'unknown'."""
    info = os_release()
    ids = (info.get("ID", "") + " " + info.get("ID_LIKE", "")).lower().split()
    if any(i in ids for i in ("arch", "manjaro", "endeavouros", "cachyos", "garuda")):
        return "arch"
    if any(i in ids for i in ("debian", "ubuntu", "linuxmint", "pop", "elementary", "zorin", "kali")):
        return "debian"
    if any(i in ids for i in ("fedora", "rhel", "centos", "rocky", "almalinux", "nobara")):
        return "fedora"
    if any(i in ids for i in ("suse", "opensuse", "opensuse-tumbleweed", "opensuse-leap", "sles")):
        return "suse"
    for fam, tool in (("arch", "pacman"), ("debian", "apt-get"), ("fedora", "dnf"), ("suse", "zypper")):
        if shutil.which(tool):
            return fam
    return "unknown"


def pretty_name():
    return os_release().get("PRETTY_NAME", "Linux")


def install_command(packages):
    """Comando para instalar pacotes na distro atual (deve rodar como root)."""
    fam = family()
    if not packages:
        return None
    if fam == "arch":
        return ["pacman", "-S", "--needed", "--noconfirm", *packages]
    if fam == "debian":
        return ["sh", "-c", "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y " + " ".join(packages)]
    if fam == "fedora":
        return ["dnf", "install", "-y", *packages]
    if fam == "suse":
        return ["zypper", "--non-interactive", "install", *packages]
    return None


def is_appimage():
    return bool(os.environ.get("APPIMAGE"))
