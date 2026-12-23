import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS devices(ip TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS observations(
                    ip TEXT, firmware TEXT, command TEXT, captured TEXT, payload TEXT,
                    PRIMARY KEY(ip, firmware, command));
                CREATE TABLE IF NOT EXISTS snapshots(
                    id INTEGER PRIMARY KEY, label TEXT, captured TEXT, payload TEXT);
            """)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def devices(self):
        with self.db() as c:
            return [json.loads(row["payload"]) for row in c.execute("SELECT payload FROM devices ORDER BY ip")]

    def device(self, ip):
        with self.db() as c:
            row = c.execute("SELECT payload FROM devices WHERE ip=?", (ip,)).fetchone()
            return json.loads(row["payload"]) if row else None

    def save_device(self, d):
        with self.db() as c:
            row = c.execute("SELECT payload FROM devices WHERE ip=?", (d["ip"],)).fetchone()
            if row:
                old = json.loads(row["payload"])
                if old.get("uuid") == d.get("uuid") and not d.get("location") and old.get("location"):
                    d["location"] = old["location"]
            c.execute("INSERT OR REPLACE INTO devices VALUES(?,?)", (d["ip"], json.dumps(d)))
            c.commit()

    def record(self, device, reports):
        with self.db() as c:
            for r in reports:
                c.execute("INSERT OR REPLACE INTO observations VALUES(?,?,?,?,?)",
                          (device["ip"], device.get("firmware", ""), r["command"], now(), json.dumps(r)))
            c.commit()

    def observations(self):
        with self.db() as c:
            return [dict(ip=r["ip"], firmware=r["firmware"], captured=r["captured"],
                         **{"result": json.loads(r["payload"])}) for r in c.execute(
                             "SELECT * FROM observations ORDER BY ip, firmware, command")]

    def snapshot(self, label, payload):
        with self.db() as c:
            cursor = c.execute("INSERT INTO snapshots(label,captured,payload) VALUES(?,?,?)",
                               (label, now(), json.dumps(payload)))
            c.commit()
            return cursor.lastrowid

    def snapshots(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("SELECT id,label,captured FROM snapshots ORDER BY id DESC")]

    def get_snapshot(self, id):
        with self.db() as c:
            row = c.execute("SELECT * FROM snapshots WHERE id=?", (id,)).fetchone()
            return {**dict(row), "payload": json.loads(row["payload"])} if row else None


# Ignore common rapidly changing playback counters by default, not whole player status.
VOLATILE = {"curpos", "offset_pts", "uptime", "timestamp", "currentTime", "systemTime", "date", "time", "update_check_count"}
MISSING = object()


def state_diff(before, after, ignore_volatile=True):
    changes = []

    def walk(a, b, path):
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(a.keys() | b.keys()):
                if ignore_volatile and key in VOLATILE:
                    continue
                walk(a.get(key, MISSING), b.get(key, MISSING), path + [key])
        elif isinstance(a, list) and isinstance(b, list):
            for i in range(max(len(a), len(b))):
                walk(a[i] if i < len(a) else MISSING, b[i] if i < len(b) else MISSING, path + [str(i)])
        elif a is MISSING or b is MISSING or type(a) is not type(b) or a != b:
            changes.append({"path": "/" + "/".join(p.replace("~", "~0").replace("/", "~1") for p in path),
                            "kind": "added" if a is MISSING else "removed" if b is MISSING else "changed",
                            "before": None if a is MISSING else a, "after": None if b is MISSING else b})
    walk(before, after, [])
    return changes
