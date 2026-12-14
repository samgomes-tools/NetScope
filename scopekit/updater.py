"""Atualização automática pelos lançamentos (Releases) do GitHub.

Fluxo: `check()` consulta o último lançamento do repositório; se a versão for maior que a atual e houver um
AppImage x86_64 anexado, `download()` baixa para junto do AppImage em uso (conferindo o SHA-256 quando o
lançamento traz o arquivo .sha256) e `install()` troca o arquivo de forma atômica. `restart()` reabre o app.

Rodando a partir do código-fonte (sem AppImage), o app só avisa e abre a página do lançamento.
"""
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import urllib.error
import urllib.request

API = "https://api.github.com/repos/{repo}/releases/latest"
UA = "scopekit-updater"
CA_FILES = ["/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/cert.pem",
            "/etc/ssl/ca-bundle.pem", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem"]


class UpdateError(Exception):
    pass


def _ssl_ctx():
    import ssl
    for f in CA_FILES:
        if os.path.exists(f):
            try:
                return ssl.create_default_context(cafile=f)
            except (ssl.SSLError, OSError):
                continue
    return ssl.create_default_context()


def parse_version(v):
    """'v1.4.0' -> (1, 4, 0); sufixos como '-beta' contam como versão anterior à final."""
    v = (v or "").strip().lstrip("vV")
    m = re.match(r"(\d+(?:\.\d+)*)(.*)", v)
    if not m:
        return ()
    nums = tuple(int(x) for x in m.group(1).split("."))
    nums += (0,) * (3 - len(nums)) if len(nums) < 3 else ()
    return nums + ((0,) if m.group(2).strip() else (1,))


def is_newer(remote, local):
    r, l_ = parse_version(remote), parse_version(local)
    return bool(r) and r > l_


def appimage_path():
    p = os.environ.get("APPIMAGE")
    return p if p and os.path.isfile(p) else None


def user_apps_dir():
    """Pasta onde o AppImage novo fica quando não dá para trocar o atual (padrão do AppImageLauncher)."""
    return os.path.expanduser("~/Applications")


def install_target(app_name="NetScope"):
    """Onde o AppImage atualizado vai ficar: no lugar do atual ou em ~/Applications."""
    if can_self_update():
        return appimage_path()
    return os.path.join(user_apps_dir(), f"{app_name}-{_arch()}.AppImage")


def can_self_update():
    """Dá para trocar o próprio AppImage? (precisa rodar como AppImage e ter permissão de escrita na pasta)."""
    p = appimage_path()
    return bool(p) and os.access(os.path.dirname(p), os.W_OK) and os.access(p, os.W_OK)


def _get(url, timeout, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_ctx())  # noqa: S310 — URL fixa do GitHub


def _arch():
    import platform
    m = platform.machine().lower()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(m, m)


def pick_asset(assets, arch=None):
    """Escolhe o AppImage da arquitetura atual entre os anexos do lançamento."""
    arch = arch or _arch()
    imgs = [a for a in assets if a.get("name", "").lower().endswith(".appimage")]
    for a in imgs:
        if arch in a["name"].lower():
            return a
    return imgs[0] if len(imgs) == 1 else None


def check(repo, current, timeout=10):
    """Retorna dados do lançamento se houver versão nova; None se já está atualizado.

    Levanta UpdateError em falha de rede/servidor.
    """
    try:
        with _get(API.format(repo=repo), timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None  # ainda não há lançamentos
        raise UpdateError(f"GitHub respondeu {e.code}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"Sem conexão com o GitHub ({getattr(e, 'reason', e)})") from e
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name") or ""
    if not is_newer(tag, current):
        return None
    assets = data.get("assets") or []
    asset = pick_asset(assets)
    sha = None
    if asset:
        sha = next((a for a in assets if a.get("name") in (asset["name"] + ".sha256", asset["name"] + ".sha256sum")),
                   None) or next((a for a in assets if a.get("name", "").lower() in ("sha256sums", "sha256sums.txt")),
                                 None)
    return {
        "version": tag.lstrip("vV"), "tag": tag, "name": data.get("name") or tag,
        "notes": (data.get("body") or "").strip(), "page": data.get("html_url") or "",
        "published": data.get("published_at") or "",
        "asset_name": asset["name"] if asset else None,
        "asset_url": asset["browser_download_url"] if asset else None,
        "size": asset.get("size", 0) if asset else 0,
        "sha256_url": sha["browser_download_url"] if sha else None,
    }


def _expected_sha(info, timeout):
    if not info.get("sha256_url"):
        return None
    try:
        with _get(info["sha256_url"], timeout, accept="application/octet-stream") as r:
            text = r.read(256 * 1024).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(f"Não foi possível baixar a soma de verificação ({e})") from e
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if len(parts) == 1 or parts[-1].lstrip("*") == info["asset_name"]:
            if re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                return parts[0].lower()
    return None


def download(info, progress=None, cancelled=None, timeout=30):
    """Baixa o AppImage novo para a pasta do atual (ou para a pasta temporária). Retorna o caminho.

    progress(baixados, total) é chamado durante o download; cancelled() -> True interrompe.
    """
    if not info.get("asset_url"):
        raise UpdateError("Este lançamento não traz um AppImage para baixar.")
    expected = _expected_sha(info, timeout)
    folder = os.path.dirname(install_target())
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".update-", suffix=".AppImage.part", dir=folder)
    h = hashlib.sha256()
    done = 0
    try:
        with os.fdopen(fd, "wb") as f, _get(info["asset_url"], timeout, accept="application/octet-stream") as r:
            total = int(r.headers.get("Content-Length") or info.get("size") or 0)
            while True:
                if cancelled and cancelled():
                    raise UpdateError("Download cancelado.")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if total and done != total:
            raise UpdateError("Download incompleto. Tente de novo.")
        if expected and h.hexdigest() != expected:
            raise UpdateError("O arquivo baixado não confere com a soma SHA-256 do lançamento.")
        with open(tmp, "rb") as f:
            if f.read(4) != b"\x7fELF":
                raise UpdateError("O arquivo baixado não é um AppImage válido.")
        os.chmod(tmp, 0o755)
        return tmp
    except (urllib.error.URLError, OSError) as e:
        _rm(tmp)
        raise UpdateError(f"Falha no download ({getattr(e, 'reason', e)})") from e
    except BaseException:
        _rm(tmp)
        raise


def _rm(p):
    try:
        os.remove(p)
    except OSError:
        pass


def install(downloaded, app_name="NetScope"):
    """Põe o AppImage baixado no lugar do atual (mesmo nome e local: atalhos e integrações continuam
    valendo) ou, se não houver permissão / o app roda do código-fonte, em ~/Applications.
    Retorna o caminho do AppImage atualizado."""
    target = install_target(app_name)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    mode = (os.stat(target).st_mode if os.path.exists(target) else 0o755) | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    os.chmod(downloaded, mode & 0o7777)
    os.replace(downloaded, target)  # atômico: o AppImage em execução continua funcionando até reiniciar
    return target


def restart(path, args=None):
    """Reabre o app a partir do AppImage novo."""
    args = list(sys.argv[1:] if args is None else args)
    env = dict(os.environ)
    # o AppImage novo monta outro diretório; não herdar caminhos do atual
    for k in ("APPIMAGE", "APPDIR", "ARGV0", "OWD", "LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH",
              "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):
        env.pop(k, None)
    for k, v in list(os.environ.items()):
        if k.startswith("NETSCOPE_ORIG_"):
            env[k[len("NETSCOPE_ORIG_"):]] = v
            env.pop(k, None)
    import subprocess
    subprocess.Popen([path, *args], env=env, start_new_session=True, close_fds=True)
