"""Temas dos apps *Scope.

Além do tema clássico (azul escuro), traz o visual do KDE Plasma 6 (Breeze escuro e claro). No modo
automático segue o esquema de cores do Plasma (~/.config/kdeglobals): claro/escuro e cor de destaque.

O código dos apps escreve cores com os valores do tema clássico (ex.: "#a4d007" = verde/positivo) e as
passa por `c()`, que devolve a cor equivalente do tema em uso. Assim um único código serve a todos os temas.
"""
import configparser
import json
import os
import re
import tempfile

# ------------------------------------------------------------------ esquemas
# Papéis de cor usados pela folha de estilo. "classic" é o visual original dos apps *Scope.
SCHEMES = {
    "classic": {
        "bg": "#1b2838", "header": "#171a21", "toolbar": "#1f2c3b", "panel": "#16202d", "panel_alt": "#1a2533",
        "input": "#0f1620", "border": "#2a3f5a", "line": "#0e141b", "grid": "#223246", "text": "#c7d5e0",
        "muted": "#8f98a0", "dim": "#4f5a66", "title": "#ffffff", "accent": "#66c0f4", "accent2": "#1a9fff",
        "green": "#a4d007", "warn": "#ffcf6b", "error": "#ff6b6b", "button": "#2a3f5a", "button_text": "#66c0f4",
        "hover": "#223246", "selection": "#3d6c8d", "selection_text": "#ffffff", "tooltip": "#3d4450",
        "menu": "#3d4450", "console": "#0b0f14", "dark": True,
    },
    "breeze-dark": {
        # Breeze Escuro (Plasma 6)
        "bg": "#202326", "header": "#2a2e32", "toolbar": "#202326", "panel": "#141618", "panel_alt": "#1a1c1e",
        "input": "#141618", "border": "#43474d", "line": "#0f1012", "grid": "#2b2e32", "text": "#fcfcfc",
        "muted": "#a1a9b1", "dim": "#6e7378", "title": "#ffffff", "accent": "#3daee9", "accent2": "#3daee9",
        "green": "#27ae60", "warn": "#f67400", "error": "#da4453", "button": "#292c30", "button_text": "#fcfcfc",
        "hover": "#1d3a4b", "selection": "#3daee9", "selection_text": "#ffffff", "tooltip": "#292c30",
        "menu": "#292c30", "console": "#0e0f10", "dark": True,
    },
    "breeze-light": {
        # Breeze Claro (Plasma 6)
        "bg": "#eff0f1", "header": "#dee0e2", "toolbar": "#eff0f1", "panel": "#ffffff", "panel_alt": "#f7f7f7",
        "input": "#ffffff", "border": "#bcc0c5", "line": "#c8cbcf", "grid": "#e3e5e7", "text": "#232629",
        "muted": "#707d8a", "dim": "#a5adb4", "title": "#232629", "accent": "#3daee9", "accent2": "#3daee9",
        "green": "#1f8f4e", "warn": "#d06100", "error": "#da4453", "button": "#fcfcfc", "button_text": "#232629",
        "hover": "#d6ecf8", "selection": "#3daee9", "selection_text": "#ffffff", "tooltip": "#f7f7f7",
        "menu": "#ffffff", "console": "#fcfcfc", "dark": False,
    },
}

NAMES = {"auto": "Automático (segue o Plasma)", "breeze-dark": "Breeze Escuro", "breeze-light": "Breeze Claro",
         "classic": "Clássico (azul)"}

# Cores literais do tema clássico -> papel (ou função) no tema atual.
_LEGACY = {
    "#1b2838": "bg", "#171a21": "header", "#16202d": "panel", "#1a2533": "panel_alt", "#0f1620": "input",
    "#2a3f5a": "border", "#c7d5e0": "text", "#8f98a0": "muted", "#ffffff": "title", "#66c0f4": "accent",
    "#1a9fff": "accent2", "#47bfff": "accent", "#a4d007": "green", "#ffcf6b": "warn", "#ff6b6b": "error",
    "#5f6b78": "dim", "#4f5a66": "dim", "#223246": "grid", "#2a3441": "grid", "#1f2c3b": "toolbar",
    "#dcdedf": "text", "#4e5664": "border",
    # tons derivados (fundos e variações)
    "#ff8a8a": ("error", "lighter"), "#ffb3b3": ("error", "lighter2"), "#8f2424": ("error", "darker"),
    "#3a1c1c": ("error", "bg"), "#2a1a1e": ("error", "bg"), "#1c2f44": ("accent", "bg"), "#3a2f1c": ("warn", "bg"),
    "#1f3a20": ("green", "bg"), "#c792ea": ("purple", None), "#ff8a65": ("orange", None),
}
_EXTRA = {"classic": {"purple": "#c792ea", "orange": "#ff8a65"},
          "breeze-dark": {"purple": "#9b59b6", "orange": "#f47750"},
          "breeze-light": {"purple": "#8e44ad", "orange": "#e05e2a"}}

FONT = '"Noto Sans", "Segoe UI", "Cantarell", "Arial"'
MONO = '"Hack", "JetBrains Mono", "DejaVu Sans Mono", monospace'

_state = {"name": None, "pal": None, "settings": None, "accent": None, "anim": 1.0, "kde_accent": True}


# ------------------------------------------------------------------ utilidades de cor
def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in rgb)


def mix(a, b, t):
    """Mistura duas cores (t=0 -> a, t=1 -> b)."""
    ra, rb = _rgb(a), _rgb(b)
    return _hex([ra[i] + (rb[i] - ra[i]) * t for i in range(3)])


def luminance(h):
    r, g, b = _rgb(h)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


# ------------------------------------------------------------------ integração com o KDE Plasma
def _kdeglobals_paths():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    real = os.path.expanduser("~/.config")
    seen = []
    for p in (os.path.join(home, "kdeglobals"), os.path.join(real, "kdeglobals")):
        if p not in seen:
            seen.append(p)
    return seen


def kde_globals():
    """Lê o kdeglobals do Plasma (esquema de cores, destaque e velocidade das animações)."""
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    for p in _kdeglobals_paths():
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                cp.read_string(f.read())
            break
        except (OSError, configparser.Error):
            continue
    return cp


def _kde_color(cp, section, key):
    try:
        v = cp.get(section, key)
    except (configparser.Error, KeyError):
        return None
    m = re.match(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", v or "")
    if m:
        return _hex([int(x) for x in m.groups()])
    if v and re.match(r"^#[0-9a-fA-F]{6}$", v.strip()):
        return v.strip().lower()
    return None


def is_plasma():
    return "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper() or bool(os.environ.get("KDE_FULL_SESSION"))


def kde_info():
    """{'dark': bool|None, 'accent': '#rrggbb'|None, 'anim': fator de duração das animações (1.0 = normal)}."""
    cp = kde_globals()
    win = _kde_color(cp, "Colors:Window", "BackgroundNormal")
    accent = _kde_color(cp, "General", "AccentColor") or _kde_color(cp, "Colors:Selection", "BackgroundNormal")
    try:
        anim = float(cp.get("KDE", "AnimationDurationFactor"))
    except (configparser.Error, ValueError, KeyError):
        anim = 1.0
    dark = None
    if win:
        dark = luminance(win) < 0.5
    else:
        scheme = ""
        try:
            scheme = cp.get("General", "ColorScheme")
        except (configparser.Error, KeyError):
            pass
        if scheme:
            dark = "dark" in scheme.lower()
    return {"dark": dark, "accent": accent, "anim": max(0.0, anim)}


def _system_prefers_dark():
    """Fora do Plasma: usa a preferência do sistema (GNOME ou Qt 6.5+) se houver; senão escuro."""
    import shutil
    import subprocess
    if shutil.which("gsettings"):
        try:
            out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                                 capture_output=True, text=True, timeout=2).stdout
            if "prefer-light" in out:
                return False
            if "prefer-dark" in out:
                return True
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtCore import Qt
        app = QGuiApplication.instance()
        if app is not None:
            cs = app.styleHints().colorScheme()
            if cs == Qt.ColorScheme.Light:
                return False
            if cs == Qt.ColorScheme.Dark:
                return True
    except Exception:  # noqa: BLE001 — versões antigas do Qt não têm colorScheme()
        pass
    return True


# ------------------------------------------------------------------ configuração
def configure(settings=None):
    """Define o tema a partir das configurações do app ({'theme', 'kde_accent', 'animations'}).

    Pode ser chamada antes de criar a QApplication; `apply()` usa o resultado.
    """
    s = dict(settings or {})
    _state["settings"] = s
    name = s.get("theme", "auto")
    if name not in NAMES:
        name = "auto"
    kde = kde_info()
    if name == "auto":
        dark = kde["dark"]
        if dark is None:
            dark = _system_prefers_dark()
        name = "breeze-dark" if dark else "breeze-light"
    pal = dict(SCHEMES[name])
    pal.update(_EXTRA[name])
    accent = None
    if name != "classic" and s.get("kde_accent", True) and kde["accent"]:
        accent = kde["accent"]
        pal["accent"] = pal["accent2"] = pal["selection"] = accent
        pal["hover"] = mix(pal["panel"], accent, 0.22 if pal["dark"] else 0.18)
    # velocidade das animações: preferência do app x configuração do Plasma (0 = desligadas)
    anim = kde["anim"] if s.get("animations", True) else 0.0
    _state.update(name=name, pal=pal, accent=accent, anim=anim)
    return name


def current():
    if _state["pal"] is None:
        configure(_state["settings"] or {})
    return _state["name"]


def pal():
    current()
    return _state["pal"]


def is_breeze():
    return current().startswith("breeze")


def animation_factor():
    current()
    return _state["anim"]


def c(color):
    """Converte uma cor do tema clássico para a cor equivalente do tema em uso."""
    p = pal()
    if _state["name"] == "classic" or not isinstance(color, str):
        return color
    key = _LEGACY.get(color.lower())
    if key is None:
        return color
    if isinstance(key, str):
        return p[key]
    role, how = key
    base = p[role]
    if how is None:
        return base
    if how == "bg":
        return mix(p["panel"], base, 0.20 if p["dark"] else 0.12)
    if how == "darker":
        return mix(base, "#000000", 0.35) if p["dark"] else mix(base, "#ffffff", 0.35)
    if how == "lighter":
        return mix(base, "#ffffff", 0.25) if p["dark"] else base
    if how == "lighter2":
        return mix(base, "#ffffff", 0.50) if p["dark"] else mix(base, "#000000", 0.15)
    return base


_HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


def css(text):
    """Converte todas as cores clássicas dentro de um trecho de QSS/HTML."""
    return _HEX.sub(lambda m: c(m.group(0)), text)


# ------------------------------------------------------------------ texto
_ACRONYMS = {"DHCP", "IP", "IPS", "SSH", "MAC", "DNS", "FTP", "SMB", "RDP", "VNC", "SNMP", "CSV", "HTML", "JSON",
             "OK", "LAN", "WAN", "TCP", "UDP", "ARP", "ISP", "URL", "PC", "PCS", "HTTP", "HTTPS", "ICMP", "QR",
             "IPV4", "IPV6", "TV", "TVS", "NAS", "OUI", "IEEE", "GHZ", "MS", "WOL", "API"}
_SPECIAL = {"UPNP": "UPnP", "WAKE-ON-LAN": "Wake-on-LAN", "NETSCOPE": "NetScope", "GITHUB": "GitHub",
            "APPIMAGE": "AppImage", "IPV4": "IPv4", "IPV6": "IPv6", "PLASMA": "Plasma", "KDE": "KDE"}


def sentence(text):
    """'VERIFICAR DHCP AGORA' -> 'Verificar DHCP agora' (o Plasma não usa rótulos em maiúsculas)."""
    if not text or not is_breeze():
        return text
    letters = [ch for ch in text if ch.isalpha()]
    if not letters or not all(ch.isupper() for ch in letters):
        return text
    out, first = [], True
    for tok in re.split(r"(\s+)", text):
        core = tok.strip("()[]:,.…·●⚠✓✕★▶■⟳⇩!?")
        up = core.upper()
        if not core:
            out.append(tok)
            continue
        if up in _SPECIAL:
            new = tok.replace(core, _SPECIAL[up])
        elif up in _ACRONYMS or any(ch.isdigit() for ch in core) and len(core) <= 5:
            new = tok
        else:
            low = tok.lower()
            if first:
                i = next((k for k, ch in enumerate(low) if ch.isalpha()), None)
                if i is not None:
                    low = low[:i] + low[i].upper() + low[i + 1:]
            new = low
        if any(ch.isalpha() for ch in core):
            first = False
        out.append(new)
    return "".join(out)


# ------------------------------------------------------------------ imagens geradas (setas, marcas)
_IMGS = {}


def _img_dir():
    d = os.path.join(tempfile.gettempdir(), f"scopekit-{os.getuid()}")
    os.makedirs(d, exist_ok=True)
    return d


def _arrow_png(direction: str, color: str) -> str:
    """Seta PNG desenhada em tempo de execução; bordas CSS viram quadrados no Qt."""
    key = ("arrow", direction, color)
    if key in _IMGS:
        return _IMGS[key]
    from PySide6.QtGui import QImage, QPainter, QColor, QPen, QPainterPath
    from PySide6.QtCore import QPointF, Qt
    img = QImage(24, 24, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    if is_breeze():
        # setas finas em "V", como as do Breeze
        p.setPen(QPen(QColor(color), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        pts = {"down": [(6, 9), (12, 15), (18, 9)], "up": [(6, 15), (12, 9), (18, 15)],
               "right": [(9, 6), (15, 12), (9, 18)], "left": [(15, 6), (9, 12), (15, 18)]}[direction]
        path = QPainterPath(QPointF(*pts[0]))
        for pt in pts[1:]:
            path.lineTo(QPointF(*pt))
        p.drawPath(path)
    else:
        from PySide6.QtGui import QPolygonF
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        pts = {"down": [(4, 8), (20, 8), (12, 18)], "up": [(4, 16), (20, 16), (12, 6)],
               "right": [(8, 4), (18, 12), (8, 20)], "left": [(16, 4), (6, 12), (16, 20)]}[direction]
        p.drawPolygon(QPolygonF([QPointF(*pt) for pt in pts]))
    p.end()
    path_ = os.path.join(_img_dir(), f"arrow-{direction}-{color.strip('#')}.png")
    img.save(path_)
    _IMGS[key] = path_.replace("\\", "/")
    return _IMGS[key]


def _mark_png(kind: str, color: str) -> str:
    """Tick (caixa de marcar) ou ponto (escolha única), desenhados em tempo de execução."""
    key = ("mark", kind, color)
    if key in _IMGS:
        return _IMGS[key]
    from PySide6.QtGui import QImage, QPainter, QColor, QPen, QPainterPath
    from PySide6.QtCore import Qt, QPointF
    size = 32  # desenhado maior e reduzido pelo Qt: fica nítido em telas com escala
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    if kind == "check":
        pen = QPen(QColor(color), 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        path = QPainterPath(QPointF(8, 16.5))
        path.lineTo(QPointF(13.5, 22))
        path.lineTo(QPointF(24.5, 10))
        p.drawPath(path)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(16, 16), 7.5, 7.5)
    p.end()
    path_ = os.path.join(_img_dir(), f"mark-{kind}-{color.strip('#')}.png")
    img.save(path_)
    _IMGS[key] = path_.replace("\\", "/")
    return _IMGS[key]


# ------------------------------------------------------------------ folhas de estilo
def build_qss() -> str:
    return _breeze_qss() if is_breeze() else _classic_qss()


def _classic_qss() -> str:
    P = pal()
    BG, HEADER, PANEL, PANEL_ALT, INPUT, BORDER = P["bg"], P["header"], P["panel"], P["panel_alt"], P["input"], P["border"]
    TEXT, MUTED, TITLE, ACCENT, GREEN, WARN = P["text"], P["muted"], P["title"], P["accent"], P["green"], P["warn"]
    down, up, right = _arrow_png("down", ACCENT), _arrow_png("up", ACCENT), _arrow_png("right", ACCENT)
    check, dot = _mark_png("check", GREEN), _mark_png("dot", GREEN)
    font = '"Motiva Sans", "Noto Sans", "Segoe UI", "Cantarell", "Arial"'
    return f"""
* {{ font-family: {font}; font-size: 10pt; color: {TEXT}; }}
QWidget {{ background: transparent; }}
QMainWindow, QDialog, QWidget#Root, QMessageBox, QFileDialog {{ background: {BG}; }}
QToolTip {{ background: #3d4450; color: {TEXT}; border: 1px solid #4e5664; padding: 4px 6px; }}

#Header {{ background: {HEADER}; border-bottom: 1px solid #0e141b; }}
#AppName {{ color: {TITLE}; font-size: 13pt; font-weight: 700; letter-spacing: 2px; }}
#Toolbar {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1f2c3b, stop:1 {BG});
            border-bottom: 1px solid #0e141b; }}
#ToolSep {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}
#Side {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #213449, stop:0.35 {BG}); border-left: 1px solid #0e141b; }}
#SideTitle {{ color: {TITLE}; font-size: 17pt; font-weight: 300; }}
#SectionLabel {{ color: {ACCENT}; font-size: 9pt; font-weight: 700; letter-spacing: 1px; }}
#Muted {{ color: {MUTED}; }}
#Danger {{ color: #ff8a8a; }}
#Warnbar {{ background: #3a2f1c; }}
#Warnbar QLabel {{ color: {WARN}; }}
#Updatebar {{ background: #1c2f44; }}
#Updatebar QLabel {{ color: {ACCENT}; }}
#Card {{ background: {PANEL}; border: 1px solid #0e141b; }}
#BigNum {{ color: {TITLE}; font-size: 20pt; font-weight: 300; }}
#NavIndicator {{ background: #1a9fff; }}
#MapButton {{ background: {BORDER}; color: {ACCENT}; border: 1px solid #0e141b; border-radius: 18px;
              font-size: 15pt; font-weight: 700; }}
#MapButton:hover {{ background: {ACCENT}; color: white; }}
#Sidebar {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1f2c3b, stop:0.4 {BG}); border-right: 1px solid #0e141b; }}
#SideHead {{ background: {HEADER}; border-bottom: 1px solid #0e141b; }}
#SideSep {{ background: {BORDER}; }}
#PageTitle {{ color: {TITLE}; font-size: 12.5pt; font-weight: 700; letter-spacing: 1.5px; }}
#PageSub {{ color: {MUTED}; font-size: 9pt; }}
QMenuBar {{ background: {HEADER}; border-bottom: 1px solid #0e141b; padding: 2px 4px; }}
QMenuBar::item {{ background: transparent; color: {TEXT}; padding: 4px 10px; }}
QMenuBar::item:selected, QMenuBar::item:pressed {{ background: {BORDER}; color: white; }}

#DlgHead {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2a475e, stop:1 {BG}); }}
#DlgTitle {{ color: {TITLE}; font-size: 13pt; font-weight: 700; letter-spacing: 1.5px; }}
#Toast {{ background: #3d4450; color: #ffffff; padding: 8px 16px; border: 1px solid #4e5664; font-weight: 600; }}

QPushButton {{ min-height: 32px; padding: 0 16px; border-radius: 3px; font-weight: 600;
               background: {BORDER}; color: {ACCENT}; border: none; }}
QPushButton:hover {{ background: {ACCENT}; color: white; }}
QPushButton:disabled {{ background: #232d39; color: #4f5a66; }}
QPushButton[kind="green"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #75b022, stop:1 #588a1b); color: white; font-weight: 700; }}
QPushButton[kind="green"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8ed629, stop:1 #6aa621); }}
QPushButton[kind="green"]:disabled {{ background: #2c3a1d; color: #5b6a48; }}
QPushButton[kind="blue"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #47bfff, stop:1 #1a44c2); color: white; }}
QPushButton[kind="blue"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #66ccff, stop:1 #2a5ae0); }}
QPushButton[kind="blue"]:disabled {{ background: #1d2c44; color: #4f6080; }}
QPushButton[kind="danger"] {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #c43d3d, stop:1 #8f2424); color: white; }}
QPushButton[kind="danger"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #db4f4f, stop:1 #a62d2d); }}
QPushButton[kind="danger"]:disabled {{ background: #3a2222; color: #7a5050; }}
QPushButton[kind="cancel"] {{ background: #3d4450; color: #dcdedf; }}
QPushButton[kind="cancel"]:hover {{ background: #4e5664; color: white; }}
QPushButton[kind="tool"] {{ background: transparent; color: {TEXT}; min-height: 30px; padding: 0 10px; font-weight: 600; }}
QPushButton[kind="tool"]:hover {{ background: {BORDER}; color: white; }}
QPushButton[kind="tool"]:disabled {{ background: transparent; color: #4f5a66; }}
QPushButton[kind="nav"] {{ background: transparent; border-radius: 0; font-size: 11pt; font-weight: 700;
                          color: #dcdedf; min-height: 54px; padding: 0 11px; border-bottom: 3px solid transparent; }}
QPushButton[kind="nav"]:hover {{ color: white; background: transparent; }}
QPushButton[kind="nav"][active="true"] {{ color: {ACCENT}; }}
QPushButton[kind="big"] {{ min-height: 46px; font-size: 11.5pt; font-weight: 700; letter-spacing: 1px; color: white;
                          background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #75b022, stop:1 #588a1b); }}
QPushButton[kind="big"]:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8ed629, stop:1 #6aa621); }}
QPushButton[kind="big"]:disabled {{ background: #2c3a1d; color: #5b6a48; }}
QPushButton[kind="side"] {{ min-height: 34px; padding: 0 8px; text-align: left; }}
QPushButton[kind="chip"] {{ min-height: 26px; max-height: 26px; padding: 0 12px; border-radius: 13px; font-weight: 600;
                           background: #1f2c3b; color: {TEXT}; border: 1px solid #2a3f5a; }}
QPushButton[kind="chip"]:hover {{ background: #2a3f5a; color: white; }}
QPushButton[kind="chip"]:checked {{ background: #2a475e; color: white; border: 1px solid {ACCENT}; }}
QPushButton[kind="chip"][alert="true"] {{ color: #ff8a8a; border: 1px solid #8f2424; }}
QPushButton[kind="chip"][alert="true"]:checked {{ background: #4a2020; color: white; border: 1px solid #ff6b6b; }}
QPushButton[kind="chip"]:disabled {{ background: transparent; color: #4f5a66; border: 1px solid #232d39; }}
QPushButton[kind="copy"] {{ min-height: 24px; max-height: 24px; padding: 0 9px; border-radius: 3px; font-weight: 600;
                           font-family: {MONO}; font-size: 9pt; background: #16202d; color: {TEXT}; border: 1px solid #2a3f5a; }}
QPushButton[kind="copy"]:hover {{ border: 1px solid {ACCENT}; color: white; background: #1f2c3b; }}
QPushButton[kind="star"] {{ min-height: 30px; max-height: 30px; min-width: 30px; max-width: 30px; padding: 0;
                           font-size: 15pt; background: transparent; color: #4f5a66; border-radius: 15px; }}
QPushButton[kind="star"]:hover {{ color: #ffcf6b; background: #2a3f5a; }}
QPushButton[kind="star"][on="true"] {{ color: #ffcf6b; }}
QPushButton[kind="more"] {{ min-height: 32px; text-align: center; background: transparent; color: {ACCENT};
                           border: 1px solid #2a3f5a; }}
QPushButton[kind="more"]:hover {{ background: #2a3f5a; color: white; }}
QPushButton[kind="more"]::menu-indicator {{ image: none; width: 0; }}
#SideCard {{ background: rgba(15, 22, 32, 0.55); border: 1px solid #0e141b; }}
#Badge {{ background: #c43d3d; color: white; border-radius: 8px; font-size: 7.5pt; font-weight: 700; padding: 0 5px;
          min-height: 16px; max-height: 16px; }}
#ThinBar {{ background: transparent; max-height: 3px; min-height: 3px; border: none; }}
#ThinBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #47bfff, stop:1 #1a44c2); }}
#StatusBar {{ background: #171a21; border-top: 1px solid #0e141b; }}
QLabel[kind="pill"] {{ border-radius: 13px; min-height: 26px; max-height: 26px; padding: 0 12px; font-weight: 700; }}
QLabel[kind="pill"][state="ok"] {{ background: #1f3a20; color: {GREEN}; }}
QLabel[kind="pill"][state="warn"] {{ background: #3a2f1c; color: {WARN}; }}
QLabel[kind="pill"][state="busy"] {{ background: #1c2f44; color: {ACCENT}; }}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {INPUT}; border: 1px solid {BORDER};
       border-radius: 0; padding: 5px 7px; selection-background-color: #3d6c8d; min-height: 20px; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled {{ color: #4f5a66; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({down}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: #3d4450; border: 1px solid #4e5664; selection-background-color: #dcdedf; selection-color: #171a21; }}
QSpinBox::up-button, QSpinBox::down-button {{ border: none; width: 18px; background: #1a2533; }}
QSpinBox::up-arrow {{ image: url({up}); width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ image: url({down}); width: 10px; height: 10px; }}

#Console {{ font-family: {MONO}; font-size: 9pt; background: #0b0f14; color: #a7b6c2; border: 1px solid #0e141b; }}

QTreeView, QTableView, QListView, QTreeWidget, QTableWidget {{ background: {PANEL}; alternate-background-color: {PANEL_ALT};
       border: 1px solid #0e141b; outline: none; gridline-color: #223246; }}
QTreeView::item, QTableView::item {{ padding: 3px 4px; min-height: 26px; }}
QTreeView::item:hover, QTableView::item:hover {{ background: #223246; }}
QTreeView::item:selected, QTableView::item:selected, QListView::item:selected {{
       background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #3d6c8d, stop:1 #2a475e); color: white; }}
QTreeView::branch:has-children:closed {{ image: url({right}); }}
QTreeView::branch:has-children:open {{ image: url({down}); }}
QHeaderView {{ background: #1f2c3b; }}
QHeaderView::section {{ background: #1f2c3b; color: {MUTED}; font-size: 8pt; font-weight: 700; border: none;
       border-right: 1px solid #16202d; padding: 6px 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle {{ background: #3d4b5c; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: #4f6074; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ border: none; }}

QMenu {{ background: #3d4450; border: 1px solid #4e5664; padding: 4px 0; }}
QMenu::item {{ padding: 6px 22px 6px 14px; color: #dcdedf; }}
QMenu::item:selected {{ background: #dcdedf; color: #171a21; }}
QMenu::item:disabled {{ color: #7a828d; }}
QMenu::separator {{ height: 1px; background: #4e5664; margin: 4px 8px; }}

QProgressBar {{ background: {INPUT}; border: none; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #47bfff, stop:1 #1a44c2); }}
QProgressBar[level="high"]::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ff6b6b, stop:1 #c43d3d); }}

QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 15px; height: 15px; background: {INPUT}; border: 1px solid {BORDER}; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked {{ background: #16241a; border: 1px solid {GREEN}; image: url({check}); }}
QRadioButton::indicator:checked {{ background: #16241a; border: 1px solid {GREEN}; image: url({dot}); }}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{ border: 1px solid #4f5a66; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 6px; }}
QMenu::indicator:checked {{ image: url({check}); }}
QMenu::indicator:unchecked {{ image: none; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border: 1px solid {ACCENT}; }}
QSplitter::handle {{ background: #0e141b; }}
QGroupBox {{ border: 1px solid {BORDER}; margin-top: 14px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {ACCENT}; font-weight: 700; }}
"""


def _breeze_qss() -> str:
    P = pal()
    dark = P["dark"]
    BG, HEADER, PANEL, ALT, INPUT = P["bg"], P["header"], P["panel"], P["panel_alt"], P["input"]
    BORDER, LINE, GRID, TEXT, MUTED, DIM = P["border"], P["line"], P["grid"], P["text"], P["muted"], P["dim"]
    TITLE, ACC, GREEN, WARN, ERR = P["title"], P["accent"], P["green"], P["warn"], P["error"]
    BTN, HOVER, SEL, SELT = P["button"], P["hover"], P["selection"], P["selection_text"]
    MENU, TIP = P["menu"], P["tooltip"]
    ACC_BG = mix(PANEL, ACC, 0.22 if dark else 0.15)
    ACC_HOVER = mix(BTN, ACC, 0.25 if dark else 0.15)
    BTN_BORDER = mix(BTN, TEXT, 0.20 if dark else 0.25)
    BTN_DIS = mix(BG, BTN, 0.5)
    TEXT_DIS = mix(BG, TEXT, 0.40)
    FOCUS = ACC
    SCROLL = mix(BG, TEXT, 0.30)
    SCROLL_H = mix(BG, TEXT, 0.50)
    GREEN_BG, WARN_BG, ERR_BG = (mix(PANEL, x, 0.20 if dark else 0.12) for x in (GREEN, WARN, ERR))
    GREEN_BTN_H, ERR_BTN_H = mix(GREEN, "#ffffff", 0.12), mix(ERR, "#ffffff", 0.12)
    ACC_BTN_H = mix(ACC, "#ffffff", 0.12)
    down, up, right = _arrow_png("down", TEXT), _arrow_png("up", TEXT), _arrow_png("right", MUTED)
    check, dot = _mark_png("check", "#ffffff"), _mark_png("dot", "#ffffff")
    mcheck = _mark_png("check", ACC)
    # Raios e medidas do Breeze (Plasma 6): botões e campos 5 px, menus 8 px, foco com contorno no destaque
    return f"""
* {{ font-family: {FONT}; font-size: 10pt; color: {TEXT}; }}
QWidget {{ background: transparent; }}
QMainWindow, QDialog, QWidget#Root, QMessageBox, QFileDialog {{ background: {BG}; }}
QToolTip {{ background: {TIP}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 5px; padding: 5px 8px; }}

#Header {{ background: {HEADER}; border-bottom: 1px solid {LINE}; }}
#AppName {{ color: {TITLE}; font-size: 13pt; font-weight: 600; }}
#Header {{ border-bottom: 1px solid {mix(HEADER, LINE, 0.45)}; }}
#Toolbar {{ background: {HEADER}; border-bottom: 1px solid {LINE}; }}
#ToolSep {{ background: {BORDER}; max-width: 1px; min-width: 1px; }}
#Side {{ background: {BG}; border-left: 1px solid {LINE}; }}
#SideTitle {{ color: {TITLE}; font-size: 16pt; font-weight: 400; }}
#SectionLabel {{ color: {TITLE}; font-size: 10pt; font-weight: 700; }}
#Muted {{ color: {MUTED}; }}
#Danger {{ color: {ERR}; }}
#Warnbar {{ background: {WARN_BG}; border-bottom: 1px solid {mix(WARN_BG, WARN, 0.35)}; }}
#Warnbar QLabel {{ color: {TEXT}; }}
#Updatebar {{ background: {ACC_BG}; border-bottom: 1px solid {mix(ACC_BG, ACC, 0.40)}; }}
#Updatebar QLabel {{ color: {TEXT}; }}
#Card {{ background: {PANEL}; border: 1px solid {mix(PANEL, BORDER, 0.7)}; border-radius: 8px; }}
#BigNum {{ color: {TITLE}; font-size: 19pt; font-weight: 300; }}
#NavIndicator {{ background: {ACC}; border-radius: 1px; }}
#MapButton {{ background: {BTN}; color: {TEXT}; border: 1px solid {BTN_BORDER}; border-radius: 18px;
              font-size: 14pt; font-weight: 500; }}
#MapButton:hover {{ background: {ACC_HOVER}; border: 1px solid {ACC}; color: {ACC}; }}
#Sidebar {{ background: {BG}; border-right: 1px solid {LINE}; }}
#SideHead {{ background: {HEADER}; border-bottom: 1px solid {mix(HEADER, LINE, 0.45)}; }}
#SideSep {{ background: {mix(BG, BORDER, 0.55)}; }}
#PageTitle {{ color: {TITLE}; font-size: 12.5pt; font-weight: 600; }}
#PageSub {{ color: {MUTED}; font-size: 9pt; }}
QMenuBar {{ background: {HEADER}; border-bottom: 1px solid {mix(HEADER, LINE, 0.45)}; padding: 2px 4px; }}
QMenuBar::item {{ background: transparent; color: {TEXT}; padding: 4px 10px; border-radius: 4px; }}
QMenuBar::item:selected {{ background: {ACC_HOVER}; color: {TITLE}; }}
QMenuBar::item:pressed {{ background: {mix(BTN, ACC, 0.40)}; color: {TITLE}; }}

#DlgHead {{ background: {HEADER}; border-bottom: 1px solid {LINE}; }}
#DlgTitle {{ color: {TITLE}; font-size: 13pt; font-weight: 600; }}
#Toast {{ background: {TIP}; color: {TEXT}; padding: 9px 16px; border: 1px solid {BORDER}; border-radius: 8px;
          font-weight: 500; }}

QPushButton {{ min-height: 30px; padding: 0 14px; border-radius: 5px; font-weight: 500;
               background: {BTN}; color: {TEXT}; border: 1px solid {BTN_BORDER}; }}
QPushButton:hover {{ border: 1px solid {ACC}; background: {ACC_HOVER}; }}
QPushButton:pressed {{ background: {mix(BTN, ACC, 0.40)}; }}
QPushButton:focus {{ border: 1px solid {FOCUS}; }}
QPushButton:default {{ border: 1px solid {ACC}; }}
QPushButton:disabled {{ background: {BTN_DIS}; color: {TEXT_DIS}; border: 1px solid {mix(BG, BTN_BORDER, 0.5)}; }}
QPushButton[kind="green"], QPushButton[kind="big"] {{ background: {GREEN}; color: white; border: 1px solid {mix(GREEN, "#000000", 0.2)}; font-weight: 600; }}
QPushButton[kind="green"]:hover, QPushButton[kind="big"]:hover {{ background: {GREEN_BTN_H}; border: 1px solid {GREEN_BTN_H}; }}
QPushButton[kind="green"]:disabled, QPushButton[kind="big"]:disabled {{ background: {mix(BG, GREEN, 0.25)}; color: {TEXT_DIS}; border: 1px solid transparent; }}
QPushButton[kind="blue"] {{ background: {ACC}; color: white; border: 1px solid {mix(ACC, "#000000", 0.2)}; font-weight: 600; }}
QPushButton[kind="blue"]:hover {{ background: {ACC_BTN_H}; border: 1px solid {ACC_BTN_H}; }}
QPushButton[kind="blue"]:disabled {{ background: {mix(BG, ACC, 0.25)}; color: {TEXT_DIS}; border: 1px solid transparent; }}
QPushButton[kind="danger"] {{ background: {ERR}; color: white; border: 1px solid {mix(ERR, "#000000", 0.2)}; font-weight: 600; }}
QPushButton[kind="danger"]:hover {{ background: {ERR_BTN_H}; border: 1px solid {ERR_BTN_H}; }}
QPushButton[kind="danger"]:disabled {{ background: {mix(BG, ERR, 0.25)}; color: {TEXT_DIS}; border: 1px solid transparent; }}
QPushButton[kind="cancel"] {{ background: {BTN}; color: {TEXT}; }}
QPushButton[kind="tool"] {{ background: transparent; color: {TEXT}; min-height: 30px; padding: 0 9px; border: 1px solid transparent; }}
QPushButton[kind="tool"]:hover {{ background: {ACC_HOVER}; border: 1px solid {ACC}; }}
QPushButton[kind="tool"]:disabled {{ background: transparent; color: {TEXT_DIS}; border: 1px solid transparent; }}
QPushButton[kind="nav"] {{ background: transparent; border: none; border-radius: 0; font-size: 10.5pt; font-weight: 500;
                          color: {MUTED}; min-height: 52px; padding: 0 14px; }}
QPushButton[kind="nav"]:hover {{ color: {TEXT}; background: {mix(HEADER, TEXT, 0.06)}; }}
QPushButton[kind="nav"][active="true"] {{ color: {TITLE}; background: {mix(HEADER, ACC, 0.10)}; }}
QPushButton[kind="big"] {{ min-height: 44px; font-size: 11pt; }}
QPushButton[kind="side"] {{ min-height: 32px; padding: 0 10px; text-align: left; }}
QPushButton[kind="chip"] {{ min-height: 26px; max-height: 26px; padding: 0 12px; border-radius: 13px; font-weight: 500;
                           background: {BTN}; color: {TEXT}; border: 1px solid {BTN_BORDER}; }}
QPushButton[kind="chip"]:hover {{ border: 1px solid {ACC}; background: {ACC_HOVER}; }}
QPushButton[kind="chip"]:checked {{ background: {ACC_BG}; color: {TITLE}; border: 1px solid {ACC}; }}
QPushButton[kind="chip"][alert="true"] {{ color: {ERR}; border: 1px solid {mix(BTN, ERR, 0.6)}; }}
QPushButton[kind="chip"][alert="true"]:checked {{ background: {ERR_BG}; color: {TITLE}; border: 1px solid {ERR}; }}
QPushButton[kind="chip"]:disabled {{ background: transparent; color: {TEXT_DIS}; border: 1px solid {mix(BG, BTN_BORDER, 0.4)}; }}
QPushButton[kind="copy"] {{ min-height: 24px; max-height: 24px; padding: 0 9px; border-radius: 4px; font-weight: 500;
                           font-family: {MONO}; font-size: 9pt; background: {INPUT}; color: {TEXT}; border: 1px solid {BORDER}; }}
QPushButton[kind="copy"]:hover {{ border: 1px solid {ACC}; background: {ACC_HOVER}; }}
QPushButton[kind="star"] {{ min-height: 30px; max-height: 30px; min-width: 30px; max-width: 30px; padding: 0;
                           font-size: 15pt; background: transparent; color: {DIM}; border-radius: 15px; border: none; }}
QPushButton[kind="star"]:hover {{ color: #f6c343; background: {ACC_HOVER}; }}
QPushButton[kind="star"][on="true"] {{ color: #f6c343; }}
QPushButton[kind="more"] {{ min-height: 30px; text-align: center; }}
QPushButton[kind="more"]::menu-indicator {{ image: none; width: 0; }}
QPushButton::menu-indicator {{ image: url({down}); width: 10px; height: 10px; subcontrol-position: right center; right: 6px; }}
#SideCard {{ background: {PANEL}; border: 1px solid {mix(PANEL, BORDER, 0.7)}; border-radius: 8px; }}
#Badge {{ background: {ERR}; color: white; border-radius: 8px; font-size: 7.5pt; font-weight: 700; padding: 0 5px;
          min-height: 16px; max-height: 16px; }}
#ThinBar {{ background: transparent; max-height: 3px; min-height: 3px; border: none; }}
#ThinBar::chunk {{ background: {ACC}; border-radius: 1px; }}
#StatusBar {{ background: {HEADER}; border-top: 1px solid {LINE}; }}
QLabel[kind="pill"] {{ border-radius: 13px; min-height: 26px; max-height: 26px; padding: 0 12px; font-weight: 600; }}
QLabel[kind="pill"][state="ok"] {{ background: {GREEN_BG}; color: {GREEN}; border: 1px solid {mix(GREEN_BG, GREEN, 0.4)}; }}
QLabel[kind="pill"][state="warn"] {{ background: {WARN_BG}; color: {WARN}; border: 1px solid {mix(WARN_BG, WARN, 0.4)}; }}
QLabel[kind="pill"][state="busy"] {{ background: {ACC_BG}; color: {ACC}; border: 1px solid {mix(ACC_BG, ACC, 0.4)}; }}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {INPUT}; border: 1px solid {BORDER};
       border-radius: 5px; padding: 4px 8px; selection-background-color: {SEL}; selection-color: {SELT}; min-height: 20px; }}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{ border: 1px solid {mix(BORDER, ACC, 0.6)}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {FOCUS}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {TEXT_DIS}; background: {BTN_DIS}; }}
QComboBox {{ background: {BTN}; }}
QComboBox:editable {{ background: {INPUT}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({down}); width: 11px; height: 11px; }}
QComboBox QAbstractItemView {{ background: {MENU}; border: 1px solid {BORDER}; border-radius: 6px; padding: 4px;
       selection-background-color: {SEL}; selection-color: {SELT}; outline: none; }}
QSpinBox::up-button, QSpinBox::down-button {{ border: none; width: 20px; background: transparent; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {ACC_HOVER}; border-radius: 3px; }}
QSpinBox::up-arrow {{ image: url({up}); width: 10px; height: 10px; }}
QSpinBox::down-arrow {{ image: url({down}); width: 10px; height: 10px; }}

#Console {{ font-family: {MONO}; font-size: 9pt; background: {P["console"]}; color: {TEXT}; border: 1px solid {BORDER};
            border-radius: 5px; }}

QTreeView, QTableView, QListView, QTreeWidget, QTableWidget {{ background: {PANEL}; alternate-background-color: {ALT};
       border: 1px solid {mix(PANEL, BORDER, 0.7)}; outline: none; gridline-color: {GRID}; }}
QTreeView::item, QTableView::item {{ padding: 3px 4px; min-height: 26px; }}
QTreeView::item:hover, QTableView::item:hover, QListView::item:hover {{ background: {HOVER}; }}
QTreeView::item:selected, QTableView::item:selected, QListView::item:selected {{ background: {SEL}; color: {SELT}; }}
QTreeView::item:selected:!active {{ background: {mix(PANEL, SEL, 0.55)}; color: {SELT}; }}
QTreeView::branch:has-children:closed {{ image: url({right}); }}
QTreeView::branch:has-children:open {{ image: url({down}); }}
QTreeView::branch:selected {{ background: {SEL}; }}
QHeaderView {{ background: {BG}; }}
QHeaderView::section {{ background: {BG}; color: {MUTED}; font-size: 9pt; font-weight: 500; border: none;
       border-right: 1px solid {mix(BG, BORDER, 0.6)}; border-bottom: 1px solid {mix(BG, BORDER, 0.8)}; padding: 6px 8px; }}
QHeaderView::section:hover {{ background: {mix(BG, ACC, 0.10)}; color: {TEXT}; }}
QHeaderView::down-arrow {{ image: url({down}); width: 9px; height: 9px; }}
QHeaderView::up-arrow {{ image: url({up}); width: 9px; height: 9px; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle {{ background: {SCROLL}; border-radius: 4px; min-height: 28px; min-width: 28px; margin: 1px; }}
QScrollBar::handle:hover {{ background: {SCROLL_H}; margin: 0; }}
QScrollBar::handle:pressed {{ background: {ACC}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollArea {{ border: none; }}

QMenu {{ background: {MENU}; border: 1px solid {BORDER}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 6px 24px 6px 12px; color: {TEXT}; border-radius: 4px; }}
QMenu::item:selected {{ background: {ACC_HOVER}; color: {TITLE}; border: 1px solid {ACC}; }}
QMenu::item:disabled {{ color: {TEXT_DIS}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 6px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 6px; }}
QMenu::indicator:checked {{ image: url({mcheck}); }}
QMenu::indicator:unchecked {{ image: none; }}

QProgressBar {{ background: {mix(BG, TEXT, 0.12)}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px;
       text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACC}; border-radius: 3px; }}
QProgressBar[level="high"]::chunk {{ background: {ERR}; }}

QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; background: {INPUT}; border: 1px solid {BORDER};
       border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border: 1px solid {ACC}; }}
QCheckBox::indicator:checked {{ background: {ACC}; border: 1px solid {ACC}; image: url({check}); }}
QRadioButton::indicator:checked {{ background: {ACC}; border: 1px solid {ACC}; image: url({dot}); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ background: {BTN_DIS}; border: 1px solid {mix(BG, BORDER, 0.5)}; }}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{ background: {mix(BG, ACC, 0.35)}; }}
QSplitter::handle {{ background: {LINE}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 16px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; color: {TITLE}; font-weight: 600; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 5px; top: -1px; }}
QTabBar::tab {{ padding: 7px 14px; color: {MUTED}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TITLE}; border-bottom: 2px solid {ACC}; }}
"""


def apply(app):
    """Aplica o tema completo: estilo Fusion, paleta (reserva) e a folha de estilo."""
    from PySide6.QtGui import QPalette, QColor
    from PySide6.QtCore import Qt
    current()
    P = pal()
    app.setStyle("Fusion")
    pp = QPalette()
    for role, col in ((QPalette.Window, P["bg"]), (QPalette.WindowText, P["text"]), (QPalette.Base, P["input"]),
                      (QPalette.AlternateBase, P["panel_alt"]), (QPalette.Text, P["text"]),
                      (QPalette.Button, P["button"]), (QPalette.ButtonText, P["button_text"]),
                      (QPalette.ToolTipBase, P["tooltip"]), (QPalette.ToolTipText, P["text"]),
                      (QPalette.Highlight, P["selection"]), (QPalette.HighlightedText, P["selection_text"]),
                      (QPalette.PlaceholderText, P["dim"]), (QPalette.Link, P["accent"]),
                      (QPalette.Accent, P["accent"]) if hasattr(QPalette, "Accent") else (QPalette.Link, P["accent"])):
        pp.setColor(role, QColor(col))
    pp.setColor(QPalette.Disabled, QPalette.Text, QColor(P["dim"]))
    pp.setColor(QPalette.Disabled, QPalette.WindowText, QColor(P["dim"]))
    pp.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(P["dim"]))
    app.setPalette(pp)
    _setup_icon_theme(P["dark"])
    app.setStyleSheet(build_qss())
    # Efeitos de interface que o Plasma usa: menus, listas e dicas surgem com esmaecimento
    on = animation_factor() > 0
    for eff in (Qt.UI_AnimateMenu, Qt.UI_FadeMenu, Qt.UI_AnimateCombo, Qt.UI_AnimateTooltip, Qt.UI_FadeTooltip):
        app.setEffectEnabled(eff, on)


def _setup_icon_theme(dark):
    """Usa o tema de ícones Breeze do sistema (se instalado) nos botões; senão ficam os símbolos de texto."""
    from PySide6.QtGui import QIcon
    paths = [os.path.expanduser("~/.local/share/icons")]
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            paths.append(os.path.join(d, "icons"))
    paths.append("/usr/share/icons")
    QIcon.setThemeSearchPaths(list(dict.fromkeys(QIcon.themeSearchPaths() + paths)))
    names = ["breeze-dark", "breeze"] if dark else ["breeze", "breeze-dark"]
    for n in names:
        if any(os.path.isfile(os.path.join(p_, n, "index.theme")) for p_ in paths):
            QIcon.setThemeName(n)
            return n
    return None


# símbolo no início do texto do botão -> ícone do tema (nomes do padrão freedesktop/Breeze)
ICON_FOR = {"⟳": "view-refresh", "⚙": "configure", "⇩": "document-export", "✕": "edit-clear", "▶": "media-playback-start",
            "■": "media-playback-stop", "⊕": "zoom-in", "⊖": "zoom-out", "⤢": "zoom-fit-best", "↺": "edit-undo"}


def theme_icon_for(text):
    """('⟳ Atualizar') -> (QIcon, 'Atualizar') quando o tema de ícones tem o ícone; senão (None, texto)."""
    t = (text or "").lstrip()
    if not t or t[0] not in ICON_FOR or not is_breeze():
        return None, text
    from PySide6.QtGui import QIcon
    name = ICON_FOR[t[0]]
    if not QIcon.themeName() or not QIcon.hasThemeIcon(name):
        return None, text
    rest = t[1:].strip()
    return QIcon.fromTheme(name), rest


def load_settings_file(path):
    """Ajuda: lê só as chaves de tema de um settings.json."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return {k: d[k] for k in ("theme", "kde_accent", "animations") if k in d}
    except (OSError, ValueError):
        return {}
