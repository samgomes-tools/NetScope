"""Dependências externas por distribuição (Arch, Debian/Ubuntu, Fedora, openSUSE) — sem AUR."""
import shutil

from scopekit import distro

# chave, descrição, comandos que indicam presença, obrigatório?, pacotes por família
DEPS = [
    ("iproute2", "Interfaces, rotas e vizinhos (comando ip)", ["ip"], True,
     {"arch": ["iproute2"], "debian": ["iproute2"], "fedora": ["iproute"], "suse": ["iproute2"]}),
    ("ping", "Ping (usado quando o ping direto do app não é permitido)", ["ping"], True,
     {"arch": ["iputils"], "debian": ["iputils-ping"], "fedora": ["iputils"], "suse": ["iputils"]}),
    ("smbclient", "Listar e abrir compartilhamentos de rede (Windows/Samba)", ["smbclient"], False,
     {"arch": ["smbclient"], "debian": ["smbclient"], "fedora": ["samba-client"], "suse": ["samba-client"]}),
    ("net", "Desligar/reiniciar PCs Windows remotamente (net rpc)", ["net"], False,
     {"arch": ["smbclient"], "debian": ["samba-common-bin"], "fedora": ["samba-common-tools"], "suse": ["samba-client"]}),
    ("traceroute", "Rastrear rota até o aparelho", ["traceroute", "tracepath"], False,
     {"arch": ["traceroute"], "debian": ["traceroute"], "fedora": ["traceroute"], "suse": ["traceroute"]}),
    ("ssh", "Conectar por SSH", ["ssh"], False,
     {"arch": ["openssh"], "debian": ["openssh-client"], "fedora": ["openssh-clients"], "suse": ["openssh-clients"]}),
    ("xdg-open", "Abrir páginas web e pastas de rede", ["xdg-open"], False,
     {"arch": ["xdg-utils"], "debian": ["xdg-utils"], "fedora": ["xdg-utils"], "suse": ["xdg-utils"]}),
    ("notify-send", "Notificações do monitor na área de trabalho", ["notify-send", "gdbus"], False,
     {"arch": ["libnotify"], "debian": ["libnotify-bin"], "fedora": ["libnotify"], "suse": ["libnotify-tools"]}),
    ("python3", "Modo avançado: conflito de IP e DHCP (python do sistema)", ["python3"], False,
     {"arch": ["python"], "debian": ["python3"], "fedora": ["python3"], "suse": ["python3"]}),
    ("pkexec", "Pedir senha de administrador (instalação e modo avançado)", ["pkexec"], False,
     {"arch": ["polkit"], "debian": ["pkexec"], "fedora": ["polkit"], "suse": ["polkit"]}),
]


def status():
    fam = distro.family()
    res = []
    for key, desc, cmds, req, pkgs in DEPS:
        found = next((c for c in cmds if shutil.which(c)), "")
        res.append({"key": key, "desc": desc, "found": found, "required": req,
                    "packages": pkgs.get(fam, []), "family": fam})
    return res


def missing_packages(only=None):
    out = []
    for d in status():
        if not d["found"] and (only is None or d["key"] in only):
            for p in d["packages"]:
                if p not in out:
                    out.append(p)
    return out
