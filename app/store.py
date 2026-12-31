"""SQLite storage. Every change goes through a proposal that a person approves."""
import json
import math
import sqlite3
import threading
from datetime import date, timedelta

from . import seed
from .schemas import SegmentRule

SCHEMA = """
CREATE TABLE contacts(id INTEGER PRIMARY KEY, city TEXT, open_days INT, orders INT, order_days INT);
CREATE INDEX contacts_open ON contacts(open_days);
CREATE TABLE campaigns(name TEXT, days_ago INT, hour INT, delivered INT, opened INT, clicked INT, sales_k INT);
CREATE TABLE scheduled(id INTEGER PRIMARY KEY, name TEXT, size INT, rate REAL, day INT, hour INT);
CREATE TABLE segments(id INTEGER PRIMARY KEY, name TEXT, rule TEXT, size INT);
CREATE TABLE proposals(id INTEGER PRIMARY KEY, kind TEXT, payload TEXT, status TEXT DEFAULT 'pending');
CREATE TABLE audit(id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP, text TEXT);
"""


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path: str = ":memory:", today: date | None = None):
        self.today = today or date.today()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        data = seed.build()
        self.pattern = data.pattern
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='contacts'").fetchone():
            with self.db:
                self.db.executescript(SCHEMA)
                self.db.executemany("INSERT INTO contacts(city,open_days,orders,order_days) VALUES(?,?,?,?)", data.contacts)
                self.db.executemany("INSERT INTO campaigns VALUES(?,?,?,?,?,?,?)", seed.CAMPAIGNS)
                self.db.executemany("INSERT INTO scheduled VALUES(?,?,?,?,?,?)", seed.SCHEDULED)
        daytime = [v for d in range(7) for v in self.hours(d)[7:23]]
        self.typical = sum(daytime) / len(daytime)

    def rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    # ----- send times -----
    def hours(self, day: int) -> list[float]:
        return self.pattern[(self.today + timedelta(days=day + 1)).isoweekday() % 7]

    def label(self, day: int, hour: int) -> str:
        return f"{self.today + timedelta(days=day + 1):%a} {hour:02d}:00"

    def expected(self, c: dict, day: int, hour: int) -> float:
        return c["size"] * c["rate"] * math.sqrt(self.hours(day)[hour] / self.typical)

    def best_time(self, c: dict) -> tuple[int, int]:
        """Best hour within a day of the planned date, keeping one campaign a day."""
        taken = {s["day"] for s in self.rows("SELECT id,day FROM scheduled") if s["id"] != c["id"]}
        days = [d for d in range(max(0, c["day"] - 1), min(6, c["day"] + 1) + 1) if d not in taken]
        slots = [(d, h) for d in days for h in range(7, 22)] + [(c["day"], c["hour"])]
        return max(slots, key=lambda s: self.expected(c, *s))

    def scheduled(self) -> list[dict]:
        out = []
        for c in self.rows("SELECT * FROM scheduled ORDER BY id"):
            day, hour = self.best_time(c)
            now, best = self.expected(c, c["day"], c["hour"]), self.expected(c, day, hour)
            out.append(c | {"time": self.label(c["day"], c["hour"]), "expected_opens": round(now), "best_day": day,
                            "best_hour": hour, "best_time": self.label(day, hour), "expected_at_best": round(best),
                            "gain": round(best - now)})
        return out

    # ----- segments -----
    def count(self, rule: SegmentRule) -> int:
        where, args = ["1"], []
        if rule.cities:
            where.append(f"city IN ({','.join('?' * len(rule.cities))})")
            args += rule.cities
        for sql, value in [("open_days>=?", rule.not_opened_for), ("open_days<=?", rule.opened_within),
                           ("orders>=?", rule.min_orders), ("orders<=?", rule.max_orders),
                           ("orders>0 AND order_days>=?", rule.not_ordered_for)]:
            if value is not None:
                where.append(sql)
                args.append(value)
        return self.rows(f"SELECT COUNT(*) n FROM contacts WHERE {' AND '.join(where)}", *args)[0]["n"]

    # ----- results -----
    def results(self, days: int = 30) -> dict:
        def totals(a: int, b: int) -> dict | None:
            t = self.rows("SELECT COUNT(*) n,SUM(delivered) d,SUM(opened) o,SUM(clicked) c,SUM(sales_k) s "
                          "FROM campaigns WHERE days_ago>? AND days_ago<=?", a, b)[0]
            return t["n"] and {"campaigns": t["n"], "delivered": t["d"], "open_rate": f"{t['o'] / t['d']:.1%}",
                               "click_rate": f"{t['c'] / t['d']:.1%}", "sales": naira(t["s"])}

        each = [{"name": c["name"], "sent": f"{self.today - timedelta(days=c['days_ago']):%-d %b} {c['hour']:02d}:00",
                 "delivered": c["delivered"], "open_rate": f"{c['opened'] / c['delivered']:.1%}",
                 "click_rate": f"{c['clicked'] / c['delivered']:.1%}", "sales": naira(c["sales_k"])}
                for c in self.rows("SELECT * FROM campaigns WHERE days_ago<=? ORDER BY days_ago", days)]
        return {"days": days, "total": totals(0, days), "previous": totals(days, days * 2) if days <= 45 else None,
                "campaigns": each}

    # ----- proposals -----
    def propose(self, kind: str, payload: dict) -> dict:
        with self.lock, self.db:
            pid = self.db.execute("INSERT INTO proposals(kind,payload) VALUES(?,?)", (kind, json.dumps(payload))).lastrowid
        return {"id": pid, "kind": kind, **payload}

    def approve(self, pid: int) -> dict:
        with self.lock, self.db:
            row = self.db.execute("SELECT * FROM proposals WHERE id=?", (pid,)).fetchone()
            if not row:
                raise NotFound(f"No proposal {pid}")
            if row["status"] != "pending":
                raise Conflict("This proposal was already used")
            p = json.loads(row["payload"])
            if row["kind"] == "move":
                self.move(p["campaign_id"], p["day"], p["hour"])
            elif row["kind"] == "segment":
                self.add_segment(p["name"], SegmentRule(**p["rule"]))
            self.db.execute("UPDATE proposals SET status='approved' WHERE id=?", (pid,))
        return {"id": pid, "status": "approved"}

    def add_segment(self, name: str, rule: SegmentRule) -> dict:
        with self.lock, self.db:
            size = self.count(rule)
            sid = self.db.execute("INSERT INTO segments(name,rule,size) VALUES(?,?,?)", (name, rule.model_dump_json(exclude_none=True), size)).lastrowid
            self.audit(f"Segment saved: {name} ({size:,} contacts)")
        return {"id": sid, "name": name, "size": size}

    def add_campaign(self, name: str, size: int, day: int, hour: int) -> dict:
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM scheduled WHERE day=?", (day,)).fetchone():
                raise Conflict("Another campaign is already booked that day")
            cid = self.db.execute("INSERT INTO scheduled(name,size,rate,day,hour) VALUES(?,?,0.28,?,?)", (name, size, day, hour)).lastrowid
            self.audit(f"{name} scheduled for {self.label(day, hour)}")
        return next(s for s in self.scheduled() if s["id"] == cid)

    def remove_campaign(self, campaign_id: int) -> None:
        with self.lock, self.db:
            c = self.db.execute("SELECT name FROM scheduled WHERE id=?", (campaign_id,)).fetchone()
            if not c:
                raise NotFound(f"No campaign {campaign_id}")
            self.db.execute("DELETE FROM scheduled WHERE id=?", (campaign_id,))
            self.audit(f"{c['name']} taken off the calendar")

    def move(self, campaign_id: int, day: int, hour: int) -> dict:
        with self.lock, self.db:
            c = self.db.execute("SELECT * FROM scheduled WHERE id=?", (campaign_id,)).fetchone()
            if not c:
                raise NotFound(f"No campaign {campaign_id}")
            self.db.execute("UPDATE scheduled SET day=?,hour=? WHERE id=?", (day, hour, campaign_id))
            self.audit(f"{c['name']} moved from {self.label(c['day'], c['hour'])} to {self.label(day, hour)}")
        return next(s for s in self.scheduled() if s["id"] == campaign_id)

    def audit(self, text: str) -> None:
        self.db.execute("INSERT INTO audit(text) VALUES(?)", (text,))


def naira(k: float) -> str:
    return f"₦{k / 1000:.1f}m" if k >= 1000 else f"₦{k:.0f}k"
