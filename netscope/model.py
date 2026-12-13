"""Modelo de dispositivo encontrado e classificação por tipo."""
import time
from dataclasses import dataclass, field, asdict

from . import probes

TYPES = {
    "self": "Este computador", "router": "Roteador", "windows": "Computador Windows",
    "linux": "Linux / servidor", "printer": "Impressora", "camera": "Câmera / DVR",
    "phone": "Celular / tablet", "nas": "Armazenamento (NAS)", "tv": "TV / mídia",
    "iot": "Dispositivo IoT", "vm": "Máquina virtual", "pi": "Raspberry Pi", "switch": "Switch",
    "device": "Dispositivo",
}

_PRINTERS = ("epson", "brother", "canon", "lexmark", "xerox", "kyocera", "ricoh", "konica", "zebra", "elgin")
_CAMERAS = ("hikvision", "dahua", "uniview", "reolink", "ezviz", "axis", "foscam", "imou")
_PHONES = ("apple", "samsung", "xiaomi", "motorola", "huawei", "oneplus", "oppo", "realme", "vivo", "zte", "lg")
_TV = ("roku", "sony", "lg", "tcl", "philips", "hisense", "amazon", "google", "chromecast", "nintendo")
_IOT = ("espressif", "tuya", "shelly", "sonoff", "broadlink", "positivo casa")
_NAS = ("synology", "qnap", "western digital", "asustor")
_VM = ("vmware", "virtualbox", "qemu", "hyper-v", "docker", "proxmox")


@dataclass
class Host:
    ip: str
    alive: bool = False
    method: str = ""           # ICMP, ARP, TCP
    latency: float = None
    mac: str = ""
    vendor: str = ""
    dns: str = ""
    netbios: str = ""
    workgroup: str = ""
    mdns: str = ""
    ports: dict = field(default_factory=dict)      # porta(str) -> {"name","info"}
    shares: list = field(default_factory=list)
    shares_error: str = ""
    http: dict = field(default_factory=dict)       # porta(str) -> info http
    is_self: bool = False
    is_gateway: bool = False
    kind: str = "device"
    first_seen: float = 0.0
    is_new: bool = False
    detail_done: bool = False
    custom_name: str = ""
    comment: str = ""
    snmp: dict = field(default_factory=dict)       # descr, name, location, device, pages, supplies...
    upnp: dict = field(default_factory=dict)       # friendly, manufacturer, model, type, url, server
    conflict: list = field(default_factory=list)   # outros MACs vistos respondendo por este IP

    @property
    def name(self):
        if self.custom_name:
            return self.custom_name
        for n in (self.netbios, self.mdns, self.upnp.get("friendly", ""), self.snmp.get("name", ""), self.dns):
            if n:
                return n.replace(".local", "") if n.endswith(".local") else n
        return ""

    @property
    def display_name(self):
        return self.name or self.ip

    @property
    def model(self):
        """Modelo do aparelho, quando o UPnP ou o SNMP informam."""
        u = self.upnp
        if u.get("model"):
            m = u["model"]
            man = u.get("manufacturer", "")
            if man and man.split()[0].lower() not in m.lower():
                m = f"{man.split()[0]} {m}"
            if u.get("model_number") and u["model_number"] not in m:
                m += f" {u['model_number']}"
            return m[:60]
        d = self.snmp.get("device") or ""
        if d:
            return d[:60]
        d = (self.snmp.get("descr") or "").split("\n")[0].split("\r")[0]
        return d[:60]

    def port_list(self):
        return sorted(int(p) for p in self.ports)

    def services_text(self):
        names = []
        for p in self.port_list():
            n = self.ports[str(p)]["name"]
            if n not in names:
                names.append(n)
        return ", ".join(names)

    def web_url(self):
        for p in self.port_list():
            if p in probes.HTTPS_PORTS:
                return f"https://{self.ip}" + ("" if p == 443 else f":{p}")
            if p in probes.HTTP_PORTS:
                return f"http://{self.ip}" + ("" if p == 80 else f":{p}")
        return ""

    def has(self, *ports):
        return any(str(p) in self.ports for p in ports)

    def classify(self):
        v = (self.vendor or "").lower()
        from . import snmp as _snmp, upnp as _upnp
        hint = _snmp.guess_kind(self.snmp) if self.snmp else ""
        hint = hint or (_upnp.guess_kind(self.upnp) if self.upnp else "")
        if self.is_self:
            self.kind = "self"
        elif self.is_gateway:
            self.kind = "router"
        elif hint:
            self.kind = hint
        elif self.has(9100, 631) or any(x in v for x in _PRINTERS):
            self.kind = "printer"
        elif self.has(554) or any(x in v for x in _CAMERAS):
            self.kind = "camera"
        elif any(x in v for x in _VM):
            self.kind = "vm"
        elif "raspberry" in v:
            self.kind = "pi"
        elif any(x in v for x in _NAS) or self.has(5000) and self.has(445):
            self.kind = "nas"
        elif self.has(3389) or (self.netbios and self.has(445)):
            self.kind = "windows"
        elif self.has(22):
            self.kind = "linux"
        elif any(x in v for x in _IOT):
            self.kind = "iot"
        elif "aleatório" in v or any(v.startswith(x) for x in _PHONES):
            self.kind = "phone"
        elif any(v.startswith(x) for x in _TV):
            self.kind = "tv"
        elif v in ("tp-link", "intelbras", "d-link", "tenda", "mercusys", "mikrotik", "ubiquiti", "netgear",
                   "fiberhome", "zte", "huawei", "nokia", "sagemcom", "technicolor", "askey", "arcadyan", "mitrastar"):
            self.kind = "router" if self.has(80, 443) and not self.has(22) else "device"
        else:
            self.kind = "device"
        return self.kind

    @property
    def kind_text(self):
        return TYPES.get(self.kind, "Dispositivo")

    def key(self):
        """Identidade estável do aparelho: MAC quando houver, senão IP."""
        return self.mac or self.ip

    def merge_from(self, old):
        """Durante uma atualização parcial, mantém o que já se sabia do aparelho."""
        if old is None or self.detail_done:
            return self
        for f in ("mac", "vendor", "dns", "netbios", "workgroup", "mdns"):
            if not getattr(self, f) and getattr(old, f):
                setattr(self, f, getattr(old, f))
        for p, v in old.ports.items():
            self.ports.setdefault(p, v)
        if not self.shares and old.shares:
            self.shares = list(old.shares)
        self.classify()
        return self

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, d):
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        h = cls(**known)
        h.classify()
        return h


def now():
    return time.time()
