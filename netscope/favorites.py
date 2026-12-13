"""Favoritos: aparelhos marcados com a estrela. São vigiados pelo monitor (quedas e disponibilidade)
e aparecem no filtro "Favoritos" da aba Varredura."""
import copy

from . import store


class Favorites:
    def __init__(self, win):
        self.win = win
        self.favs = {h.ip: h for h in store.favorites()}
        for h in self.favs.values():
            h.alive = False
            h.latency = None
            h.is_new = False

    def is_fav(self, h):
        if h.ip in self.favs:
            return True
        return bool(h.mac) and any(f.mac == h.mac for f in self.favs.values())

    def toggle(self, h):
        if self.is_fav(h):
            for ip in [ip for ip, f in self.favs.items() if ip == h.ip or (h.mac and f.mac == h.mac)]:
                self.favs.pop(ip)
            self.win.toast(f"{h.display_name} removido dos favoritos")
        else:
            c = copy.deepcopy(h)
            c.is_new = False
            self.favs[c.ip] = c
            self.win.toast(f"{h.display_name} adicionado aos favoritos — o monitor vai vigiar este aparelho")
            self.win.monitor.pulse()
        self.save()

    def save(self):
        store.save_favorites(list(self.favs.values()))

    def sync_host(self, h):
        """Mantém a cópia do favorito atualizada com o que a varredura encontrou."""
        if h.ip in self.favs and (h.alive or not self.favs[h.ip].alive):
            c = copy.deepcopy(h)
            c.is_new = False
            self.favs[h.ip] = c

    def follow_macs(self, alive):
        """Se um favorito trocou de IP (DHCP), acompanha pelo MAC."""
        by_mac = {h.mac: h for h in alive if h.mac}
        changed = False
        for ip, f in list(self.favs.items()):
            n = by_mac.get(f.mac) if f.mac else None
            if n and n.ip != ip and n.ip not in self.favs:
                self.favs.pop(ip)
                c = copy.deepcopy(n)
                c.is_new = False
                self.favs[c.ip] = c
                changed = True
        self.save()
        if changed:
            self.win.toast("Favoritos atualizados: um aparelho mudou de IP")

    def apply_pulse(self, res):
        """Status a cada minuto (vindo do monitor): atualiza a lista da Varredura e o painel."""
        page = self.win.scan_page
        for ip, (on, lat) in res.items():
            f = self.favs.get(ip)
            if f:
                f.alive = on
                f.latency = lat if on else None
            h = page.tree.hosts.get(ip)
            if h is None or getattr(h, "_gone", False):
                continue
            if on and lat is not None:
                h.latency = lat
            if h.alive != on:
                h.alive = on
                if not on:
                    h.latency = None
            page.tree.update_host(h)
            if page.side.host and page.side.host.ip == ip:
                page.side.set_host(h)
