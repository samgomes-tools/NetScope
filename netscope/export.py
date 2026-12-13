"""Exportação dos resultados: CSV (abre no Excel/LibreOffice), HTML e JSON."""
import csv
import html
import json
import time

FIELDS = [("Status", lambda h: "Online" if h.alive else "Sem resposta"), ("Nome", lambda h: h.name),
          ("IP", lambda h: h.ip), ("Tipo", lambda h: h.kind_text), ("Fabricante", lambda h: h.vendor), ("Modelo", lambda h: h.model),
          ("MAC", lambda h: h.mac.upper()), ("Latência (ms)", lambda h: "" if h.latency is None else f"{h.latency:.1f}"),
          ("NetBIOS", lambda h: h.netbios), ("Grupo", lambda h: h.workgroup), ("mDNS", lambda h: h.mdns),
          ("DNS", lambda h: h.dns),
          ("Serviços", lambda h: "; ".join(f"{v['name']} {p}" + (f" ({v['info']})" if v['info'] else "")
                                         for p, v in sorted(h.ports.items(), key=lambda x: int(x[0])))),
          ("Compartilhamentos", lambda h: "; ".join(s["name"] for s in h.shares)),
          ("Local (SNMP)", lambda h: (h.snmp or {}).get("location", "")),
          ("Tinta/toner", lambda h: "; ".join(f"{s['name']} {s['pct']}%" for s in (h.snmp or {}).get("supplies", [])
                                              if s.get("pct") is not None)),
          ("Conflito de IP", lambda h: ", ".join(m.upper() for m in h.conflict)),
          ("Comentário", lambda h: h.comment), ("Novo", lambda h: "sim" if h.is_new else "")]


def to_csv(hosts, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([n for n, _ in FIELDS])
        for h in hosts:
            w.writerow([fn(h) for _, fn in FIELDS])


def to_json(hosts, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump([h.to_dict() for h in hosts], f, ensure_ascii=False, indent=2)


def to_html(hosts, path, title="Varredura de rede"):
    rows = "\n".join("<tr>" + "".join(f"<td>{html.escape(str(fn(h)))}</td>" for _, fn in FIELDS) + "</tr>" for h in hosts)
    head = "".join(f"<th>{html.escape(n)}</th>" for n, _ in FIELDS)
    doc = f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{background:#1b2838;color:#c7d5e0;font-family:"Noto Sans","Segoe UI",Arial,sans-serif;margin:24px}}
h1{{color:#fff;letter-spacing:3px;font-size:20px}} p{{color:#8f98a0}}
table{{border-collapse:collapse;width:100%;font-size:13px;background:#16202d}}
th{{background:#1f2c3b;color:#8f98a0;text-transform:uppercase;font-size:11px;text-align:left;padding:7px}}
td{{padding:6px 7px;border-top:1px solid #223246}} tr:nth-child(even) td{{background:#1a2533}}
td:first-child{{color:#a4d007}}</style></head><body>
<h1>NETSCOPE · {html.escape(title.upper())}</h1>
<p>Gerado em {time.strftime('%d/%m/%Y %H:%M')} · {len(hosts)} aparelhos · Desenvolvido por Samuel Gomes</p>
<table><thead><tr>{head}</tr></thead><tbody>
{rows}
</tbody></table></body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)


def export(hosts, path, title="Varredura de rede"):
    p = path.lower()
    if p.endswith(".json"):
        to_json(hosts, path)
    elif p.endswith((".html", ".htm")):
        to_html(hosts, path, title)
    else:
        to_csv(hosts, path)
