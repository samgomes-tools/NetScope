import os

VERSION = "1.4.2"
APP_NAME = "NetScope"
GITHUB_REPO = "samgomes-tools/NetScope"


def _config_theme():
    """Configura o tema antes de qualquer tela ser criada (as cores dependem dele)."""
    from scopekit import theme
    cfg = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "netscope",
                       "settings.json")
    theme.configure(theme.load_settings_file(cfg))


_config_theme()
