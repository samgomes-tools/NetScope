"""Fabricante pelo MAC (base IEEE embutida)."""
import gzip
import os

_DB = None
_SHORT = {
    "TP-LINK": "TP-Link", "TP-Link": "TP-Link", "Intelbras": "Intelbras", "Raspberry Pi": "Raspberry Pi",
    "Apple": "Apple", "Samsung": "Samsung", "Xiaomi": "Xiaomi", "Huawei": "Huawei", "Motorola": "Motorola",
    "Hewlett Packard": "HP", "HP Inc": "HP", "Dell": "Dell", "Lenovo": "Lenovo", "ASUSTek": "ASUS",
    "Intel Corporate": "Intel", "Realtek": "Realtek", "Micro-Star": "MSI", "GIGA-BYTE": "Gigabyte",
    "Seiko Epson": "Epson", "Brother": "Brother", "Canon": "Canon", "Hikvision": "Hikvision",
    "Zhejiang Dahua": "Dahua", "D-Link": "D-Link", "Ubiquiti": "Ubiquiti", "MikroTik": "MikroTik",
    "Routerboard": "MikroTik", "Espressif": "Espressif (IoT)", "Amazon": "Amazon", "Google": "Google",
    "LG Electronics": "LG", "Sony": "Sony", "Nintendo": "Nintendo", "Microsoft": "Microsoft",
    "Cisco": "Cisco", "Netgear": "Netgear", "Tenda": "Tenda", "Multilaser": "Multilaser",
    "Shenzhen Mercury": "Mercusys", "Mercusys": "Mercusys", "Positivo": "Positivo", "Roku": "Roku",
    "Tuya": "Tuya (IoT)", "Synology": "Synology", "QNAP": "QNAP", "VMware": "VMware",
    "PCS Systemtechnik": "VirtualBox", "Oracle": "Oracle", "QEMU": "QEMU/KVM", "Elitegroup": "ECS",
    "Liteon": "Lite-On", "AzureWave": "AzureWave", "Hon Hai": "Foxconn", "Murata": "Murata",
    "Huizhou": "", "Fiberhome": "Fiberhome", "ZTE": "ZTE", "Nokia": "Nokia", "Arcadyan": "Arcadyan",
    "Sagemcom": "Sagemcom", "Technicolor": "Technicolor", "Askey": "Askey", "Mitrastar": "MitraStar",
}
_EXTRA = {"525400": "QEMU/KVM", "080027": "VirtualBox", "000C29": "VMware", "005056": "VMware",
          "00155D": "Microsoft Hyper-V", "0242AC": "Docker"}


def _load():
    global _DB
    if _DB is not None:
        return _DB
    _DB = dict(_EXTRA)
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, "..", "data", "oui.tsv.gz"), os.path.join(here, "data", "oui.tsv.gz")):
        if os.path.exists(path):
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    k, _, v = line.rstrip("\n").partition("\t")
                    _DB.setdefault(k, v)
            break
    return _DB


def prettify(name):
    for key, short in _SHORT.items():
        if key.lower() in name.lower() and short:
            return short
    for suf in (" CO.,LTD.", " Co.,Ltd.", " Co., Ltd.", " CO., LTD.", ", Inc.", " Inc.", " Inc", " Corporation",
                " Corp.", " Ltd.", " LTD", " GmbH", " S.A.", " Limited", " LLC", " Technologies", " Technology"):
        if name.endswith(suf):
            name = name[: -len(suf)]
    return name.strip(" ,.")


def is_random(mac):
    try:
        return bool(int(mac.split(":")[0], 16) & 0x02)
    except (ValueError, IndexError):
        return False


def vendor(mac):
    if not mac:
        return ""
    key = mac.replace(":", "").replace("-", "").upper()[:6]
    name = _load().get(key)
    if name:
        return prettify(name)
    if is_random(mac):
        return "MAC privado (aleatório)"
    return ""
