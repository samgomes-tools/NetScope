"""Gráfico de disponibilidade (faixa online/offline + latência) dos favoritos."""
import time

from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath, QFont
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout

from scopekit.ui import btn, label, repolish
from . import db
from scopekit.theme import c as tc, css

COL = {"up": QColor(tc("#a4d007")), "down": QColor(tc("#ff6b6b")), "mixed": QColor(tc("#ffcf6b")), None: QColor(tc("#2a3441"))}
PERIODS = {"24h": (86400, 96), "7d": (7 * 86400, 84), "30d": (30 * 86400, 90)}


class UptimeBar(QWidget):
    def __init__(self):
        super().__init__()
        self.data = []
        self.since = self.until = 0
        self.setMinimumHeight(86)
        self.setMouseTracking(True)

    def set_data(self, rows, since, until, n):
        self.since, self.until = since, until
        self.data = db.buckets(rows, since, until, n)
        self.update()

    def mouseMoveEvent(self, e):
        if not self.data:
            return
        i = int(e.position().x() / max(1, self.width()) * len(self.data))
        if 0 <= i < len(self.data):
            st, lat = self.data[i]
            step = (self.until - self.since) / len(self.data)
            a = time.strftime("%d/%m %H:%M", time.localtime(self.since + i * step))
            b = time.strftime("%H:%M", time.localtime(self.since + (i + 1) * step))
            txt = {"up": "online", "down": "fora do ar", "mixed": "instável (caiu e voltou)", None: "sem dados (app fechado)"}[st]
            self.setToolTip(f"{a}–{b}: {txt}" + (f" · {lat:.0f} ms" if lat is not None else ""))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        n = len(self.data) or 1
        bw = w / n
        bar_h = 22
        for i, (st, _) in enumerate(self.data):
            p.fillRect(QRectF(i * bw + 0.5, 0, max(1.0, bw - 1), bar_h), COL[st])
        # latência
        top, bottom = bar_h + 10, h - 16
        lats = [lat for _, lat in self.data if lat is not None]
        p.setPen(QPen(QColor(tc("#223246")), 1))
        p.drawLine(QPointF(0, bottom), QPointF(w, bottom))
        if lats:
            mx = max(max(lats), 1.0)
            path = QPainterPath()
            started = False
            for i, (_, lat) in enumerate(self.data):
                if lat is None:
                    started = False
                    continue
                x = i * bw + bw / 2
                y = bottom - (bottom - top) * min(1.0, lat / mx)
                if not started:
                    path.moveTo(x, y)
                    started = True
                else:
                    path.lineTo(x, y)
            p.setPen(QPen(QColor(tc("#66c0f4")), 1.6))
            p.drawPath(path)
            f = QFont(self.font())
            f.setPointSizeF(7.5)
            p.setFont(f)
            p.setPen(QColor(tc("#8f98a0")))
            p.drawText(QRectF(0, top - 9, w, 12), Qt.AlignRight, f"latência máx. {mx:.0f} ms")
        f = QFont(self.font())
        f.setPointSizeF(7.5)
        p.setFont(f)
        p.setPen(QColor(tc("#8f98a0")))
        fmt = "%H:%M" if self.until - self.since <= 86400 else "%d/%m"
        p.drawText(QRectF(0, h - 13, w / 2, 13), Qt.AlignLeft, time.strftime(fmt, time.localtime(self.since)))
        p.drawText(QRectF(w / 2, h - 13, w / 2, 13), Qt.AlignRight, "agora")
        p.end()


class UptimeWidget(QWidget):
    """Seção 'Disponibilidade' do painel lateral."""

    def __init__(self, key, period="24h"):
        super().__init__()
        self.key = key
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.btns = {}
        for k, t in (("24h", "24 horas"), ("7d", "7 dias"), ("30d", "30 dias")):
            b = btn(t, "tool", lambda _=False, kk=k: self.set_period(kk))
            b.setMinimumHeight(26)
            self.btns[k] = b
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.bar = UptimeBar()
        v.addWidget(self.bar)
        self.stats = label("", muted=True)
        v.addWidget(self.stats)
        self.set_period(period)

    def set_period(self, k):
        self.period = k
        for kk, b in self.btns.items():
            b.setStyleSheet(css("color:#66c0f4; border-bottom:2px solid #1a9fff;" if kk == k else ""))
            repolish(b)
        secs, n = PERIODS[k]
        now = time.time()
        rows = db.get().samples(self.key, now - secs)
        self.bar.set_data(rows, now - secs, now, n)
        st = db.uptime_stats(rows, now - secs, now)
        parts = []
        if st["pct"] is None:
            parts.append("Ainda sem medições neste período.")
        else:
            pct = st["pct"]
            col = tc("#a4d007") if pct >= 99 else tc("#ffcf6b") if pct >= 95 else tc("#ff6b6b")
            parts.append(f"<span style='color:{col}; font-weight:700; font-size:12pt'>{pct:.1f}%</span> disponível"
                         f" · medido por {fmt_h(st['covered'])}")
            if st["lat_avg"] is not None:
                parts.append(f"Latência média {st['lat_avg']:.0f} ms · máxima {st['lat_max']:.0f} ms")
            outs = [o for o in st["outages"] if o]
            if outs:
                a, b = outs[-1]
                when = time.strftime("%d/%m %H:%M", time.localtime(a))
                dur = fmt_h((b or now) - a)
                parts.append(f"{len(outs)} queda(s) · última em {when} ({'ainda fora' if b is None else dur})")
            else:
                parts.append("Nenhuma queda registrada.")
        self.stats.setText("<br>".join(parts))
        self.stats.setTextFormat(Qt.RichText)


def fmt_h(s):
    s = int(s)
    if s < 3600:
        return f"{max(1, s // 60)} min"
    if s < 86400:
        return f"{s // 3600} h {s % 3600 // 60:02d}"
    return f"{s // 86400} d {s % 86400 // 3600} h"

