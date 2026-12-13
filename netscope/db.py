"""Banco local (SQLite) para disponibilidade dos favoritos, eventos do monitor e testes de conexão."""
import json
import os
import sqlite3
import threading
import time

from . import store

KEEP_DAYS = 30


class DB:
    def __init__(self, path=None):
        os.makedirs(store.DIR, exist_ok=True)
        self.path = path or os.path.join(store.DIR, "netscope.db")
        self.lock = threading.Lock()
        self.con = sqlite3.connect(self.path, check_same_thread=False, timeout=10)
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript("""
            CREATE TABLE IF NOT EXISTS samples (key TEXT, ts REAL, online INTEGER, latency REAL);
            CREATE INDEX IF NOT EXISTS i_samples ON samples(key, ts);
            CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, level TEXT,
                ip TEXT, mac TEXT, title TEXT, detail TEXT);
            CREATE INDEX IF NOT EXISTS i_events ON events(ts);
            CREATE TABLE IF NOT EXISTS speedtests (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, data TEXT);
        """)
        self.con.commit()
        self._last_prune = 0

    # ------------------------------------------------------------ disponibilidade
    def add_samples(self, rows, ts=None):
        """rows: [(key, online, latency)]"""
        ts = ts or time.time()
        with self.lock:
            self.con.executemany("INSERT INTO samples VALUES (?,?,?,?)",
                                 [(k, ts, 1 if on else 0, lat) for k, on, lat in rows])
            self.con.commit()
        if ts - self._last_prune > 6 * 3600:
            self.prune()

    def samples(self, key, since):
        with self.lock:
            return self.con.execute("SELECT ts, online, latency FROM samples WHERE key=? AND ts>=? ORDER BY ts",
                                    (key, since)).fetchall()

    def has_samples(self, key):
        with self.lock:
            return self.con.execute("SELECT 1 FROM samples WHERE key=? LIMIT 1", (key,)).fetchone() is not None

    def rename_key(self, old, new):
        with self.lock:
            self.con.execute("UPDATE samples SET key=? WHERE key=?", (new, old))
            self.con.commit()

    def prune(self):
        cut = time.time() - KEEP_DAYS * 86400
        with self.lock:
            self.con.execute("DELETE FROM samples WHERE ts<?", (cut,))
            self.con.execute("DELETE FROM events WHERE ts<?", (time.time() - 90 * 86400,))
            self.con.commit()
        self._last_prune = time.time()

    # ------------------------------------------------------------ eventos
    def add_event(self, kind, level, title, detail="", ip="", mac="", ts=None):
        ts = ts or time.time()
        with self.lock:
            cur = self.con.execute("INSERT INTO events (ts, kind, level, ip, mac, title, detail) VALUES (?,?,?,?,?,?,?)",
                                   (ts, kind, level, ip, mac, title, detail))
            self.con.commit()
            return {"id": cur.lastrowid, "ts": ts, "kind": kind, "level": level, "ip": ip, "mac": mac,
                    "title": title, "detail": detail}

    def events(self, limit=500):
        with self.lock:
            rows = self.con.execute("SELECT id, ts, kind, level, ip, mac, title, detail FROM events ORDER BY ts DESC LIMIT ?",
                                    (limit,)).fetchall()
        keys = ("id", "ts", "kind", "level", "ip", "mac", "title", "detail")
        return [dict(zip(keys, r)) for r in rows]

    def clear_events(self):
        with self.lock:
            self.con.execute("DELETE FROM events")
            self.con.commit()

    # ------------------------------------------------------------ testes de conexão
    def add_speedtest(self, data):
        with self.lock:
            self.con.execute("INSERT INTO speedtests (ts, data) VALUES (?, ?)", (data.get("ts", time.time()), json.dumps(data)))
            self.con.commit()

    def speedtests(self, limit=100):
        with self.lock:
            rows = self.con.execute("SELECT data FROM speedtests ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def clear_speedtests(self):
        with self.lock:
            self.con.execute("DELETE FROM speedtests")
            self.con.commit()


def uptime_stats(rows, since, until=None, gap=180):
    """Resumo de disponibilidade a partir de amostras (ts, online, latency).
    Intervalos sem amostra por mais de `gap` segundos contam como 'sem dados', não como queda."""
    until = until or time.time()
    up = down = 0.0
    lats = []
    outages = []
    cur_out = None
    prev = None
    for ts, on, lat in rows:
        if prev is not None:
            dt = ts - prev[0]
            if dt <= gap:
                if prev[1]:
                    up += dt
                else:
                    down += dt
        if on and lat is not None:
            lats.append(lat)
        if not on and cur_out is None:
            cur_out = ts
        elif on and cur_out is not None:
            outages.append((cur_out, ts))
            cur_out = None
        prev = (ts, on)
    if prev is not None and until - prev[0] <= gap:
        if prev[1]:
            up += until - prev[0]
        else:
            down += until - prev[0]
    if cur_out is not None:
        outages.append((cur_out, None))
    total = up + down
    return {"pct": (100.0 * up / total) if total > 0 else None, "covered": total, "up": up, "down": down,
            "lat_avg": (sum(lats) / len(lats)) if lats else None, "lat_max": max(lats) if lats else None,
            "outages": outages}


def buckets(rows, since, until, n):
    """Divide o período em n faixas: 'up', 'down', 'mixed' ou None (sem dados) + latência média de cada faixa."""
    step = (until - since) / n
    res = [[0, 0, []] for _ in range(n)]
    for ts, on, lat in rows:
        i = int((ts - since) / step)
        if 0 <= i < n:
            res[i][0 if on else 1] += 1
            if on and lat is not None:
                res[i][2].append(lat)
    out = []
    for u, d, l in res:
        st = None if u + d == 0 else "up" if d == 0 else "down" if u == 0 else "mixed"
        out.append((st, (sum(l) / len(l)) if l else None))
    return out


_db = None


def get():
    global _db
    if _db is None:
        _db = DB()
    return _db
