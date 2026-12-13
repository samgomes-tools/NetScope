"""Configurações, favoritos, aparelhos conhecidos e histórico em ~/.config/netscope."""
import json
import os
import time

from .model import Host

DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "netscope")
MAX_HISTORY = 30


def _path(name):
    return os.path.join(DIR, name)


def _load(name, default):
    try:
        with open(_path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(name, data):
    os.makedirs(DIR, exist_ok=True)
    tmp = _path(name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _path(name))


# ------------------------------------------------------------------ configurações
def settings():
    return _load("settings.json", {})


def save_settings(d):
    _save("settings.json", d)


# ------------------------------------------------------------------ aparelhos conhecidos (nome/comentário do usuário)
class Known:
    """Guarda, por MAC (ou IP), quando o aparelho foi visto pela 1ª vez e o nome/comentário dado pelo usuário."""

    def __init__(self):
        self.data = _load("known.json", {})

    def apply(self, h: Host, mark_new=True):
        k = h.key()
        rec = self.data.get(k) or (self.data.get(h.ip) if h.mac else None)
        if rec:
            h.first_seen = rec.get("first", 0)
            h.custom_name = rec.get("name", "")
            h.comment = rec.get("comment", "")
            h.is_new = False
        elif h.alive:
            h.first_seen = h.first_seen or time.time()
            h.is_new = mark_new and bool(self.data)  # primeira varredura da vida não marca tudo como novo
        return h

    def remember(self, hosts):
        changed = False
        for h in hosts:
            if not h.alive:
                continue
            k = h.key()
            rec = self.data.setdefault(k, {"first": h.first_seen or time.time()})
            rec["last"] = time.time()
            rec["ip"] = h.ip
            changed = True
        if changed:
            _save("known.json", self.data)

    def set_label(self, h: Host, name=None, comment=None):
        rec = self.data.setdefault(h.key(), {"first": h.first_seen or time.time(), "ip": h.ip})
        if name is not None:
            rec["name"] = name
            h.custom_name = name
        if comment is not None:
            rec["comment"] = comment
            h.comment = comment
        _save("known.json", self.data)


# ------------------------------------------------------------------ favoritos
def favorites():
    return [Host.from_dict(d) for d in _load("favorites.json", [])]


def save_favorites(hosts):
    _save("favorites.json", [h.to_dict() for h in hosts])


# ------------------------------------------------------------------ histórico
def history():
    return _load("history.json", [])


def add_history(range_text, hosts, summary):
    hist = history()
    alive = [h for h in hosts if h.alive]
    entry = {"time": time.time(), "range": range_text, "alive": len(alive), "total": summary.get("total", 0),
             "seconds": summary.get("seconds", 0), "new": sum(1 for h in alive if h.is_new),
             "hosts": [h.to_dict() for h in alive]}
    hist.insert(0, entry)
    _save("history.json", hist[:MAX_HISTORY])
    return entry


def clear_history():
    _save("history.json", [])


def previous_for(range_text, before_time):
    for e in history():
        if e["range"] == range_text and e["time"] < before_time:
            return e
    return None
