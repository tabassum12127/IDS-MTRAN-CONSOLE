"""SQLite result store: in memory per browser session, or a file when IDSC_DB is set."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
import time
from typing import Any

from idsc.core.schema import Event, Prediction

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT UNIQUE, ts TEXT, source_kind TEXT, source_id TEXT, src TEXT, dst TEXT,
  src_port INTEGER, dst_port INTEGER, feature_set TEXT, features TEXT, label TEXT,
  novel INTEGER, model TEXT, probs TEXT, pred TEXT, attack_score REAL, novelty_score REAL,
  alert INTEGER, unfamiliar INTEGER, latency_ms REAL, received_at REAL, stored_at REAL,
  verdict TEXT, meta TEXT
);
CREATE INDEX IF NOT EXISTS events_alert ON events(alert);
"""
VERDICTS = ("confirmed", "false_positive")


class Store:
    """Thread-safe store of scored events, keeping only the newest store_max rows."""

    def __init__(self, path: str = ":memory:", store_max: int = 20000) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        columns = {r[1] for r in self.db.execute("PRAGMA table_info(events)")}
        if "meta" not in columns:  # a file store written by version 1
            self.db.execute("ALTER TABLE events ADD COLUMN meta TEXT")
        self.lock = threading.Lock()
        self.store_max = store_max

    def add(self, events: list[Event], preds: list[Prediction]) -> None:
        """Insert scored events and drop rows beyond the retention limit."""
        now = time.time()
        rows = [
            (e.event_id, e.ts_start, e.source_kind, e.source_id, e.src, e.dst, e.src_port,
             e.dst_port, e.feature_set, json.dumps(e.features), e.label, int(e.novel), p.model,
             json.dumps(p.probs), p.pred, p.attack_score, p.novelty_score, int("alert" in p.flags),
             int("novel" in p.flags), p.latency_ms, e.received_at, now,
             json.dumps(e.meta) if e.meta else None)
            for e, p in zip(events, preds, strict=True)
        ]  # fmt: skip
        with self.lock:
            self.db.executemany(
                "INSERT OR REPLACE INTO events (event_id, ts, source_kind, source_id, src, dst,"
                " src_port, dst_port, feature_set, features, label, novel, model, probs, pred,"
                " attack_score, novelty_score, alert, unfamiliar, latency_ms, received_at,"
                " stored_at, meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                rows,
            )
            self.db.execute(
                "DELETE FROM events WHERE seq <= (SELECT MAX(seq) FROM events) - ?",
                (self.store_max,),
            )
            self.db.commit()

    def _query(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def recent(self, n: int = 50) -> list[dict[str, Any]]:
        """Return the newest n events, newest first."""
        return self._query("SELECT * FROM events ORDER BY seq DESC LIMIT ?", (n,))

    def since(
        self, seq: int, limit: int = 600, attacker: str | None = None
    ) -> list[dict[str, Any]]:
        """Return the slim fields of events newer than seq, oldest first, at most the newest limit.

        attacker limits the rows to one Range codename (a red teamer sees only their own).
        """
        where, args = "seq > ?", [seq]
        if attacker is not None:
            where += " AND json_extract(meta, '$.attacker') = ?"
            args.append(attacker)
        rows = self._query(
            "SELECT seq, ts, source_kind, source_id, src, dst, label, pred, attack_score, novelty_score,"
            f" alert, unfamiliar, probs, meta, event_id FROM events WHERE {where}"
            " ORDER BY seq DESC LIMIT ?",
            (*args, limit),
        )
        return rows[::-1]

    def alerts(self, limit: int = 2000) -> list[dict[str, Any]]:
        """Return alerted or unfamiliar events, newest first."""
        return self._query(
            "SELECT * FROM events WHERE alert = 1 OR unfamiliar = 1 ORDER BY seq DESC LIMIT ?",
            (limit,),
        )

    def get(self, event_id: str) -> dict[str, Any] | None:
        """Return one event by id, or None."""
        rows = self._query("SELECT * FROM events WHERE event_id = ?", (event_id,))
        return rows[0] if rows else None

    def set_verdict(self, event_id: str, verdict: str) -> None:
        """Record an analyst verdict: confirmed or false_positive."""
        if verdict not in VERDICTS:
            raise ValueError(f"verdict must be one of {VERDICTS}")
        with self.lock:
            self.db.execute("UPDATE events SET verdict = ? WHERE event_id = ?", (verdict, event_id))
            self.db.commit()

    def feedback_csv(self) -> str:
        """Return analyst verdicts with their features as CSV text."""
        rows = self._query("SELECT * FROM events WHERE verdict IS NOT NULL ORDER BY seq")
        if not rows:
            return ""
        names = list(json.loads(rows[0]["features"]))
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(
            ["event_id", "ts", "source_kind", "model", "pred", "attack_score", "verdict", *names]
        )
        for r in rows:
            feats = json.loads(r["features"])
            w.writerow(
                [
                    r["event_id"],
                    r["ts"],
                    r["source_kind"],
                    r["model"],
                    r["pred"],
                    round(r["attack_score"], 4),
                    r["verdict"],
                    *[feats.get(n, "") for n in names],
                ]
            )
        return out.getvalue()

    def live_lanes(self, n: int = 2000) -> list[dict[str, Any]]:
        """Return destination hash, service, alert and unfamiliar for the newest n live events."""
        return self._query(
            "SELECT dst, json_extract(features, '$.service') AS service, alert, unfamiliar"
            " FROM events WHERE source_kind = 'live' ORDER BY seq DESC LIMIT ?",
            (n,),
        )

    def recent_features(self, n: int = 2000) -> list[dict[str, Any]]:
        """Return the feature dictionaries of the newest n events."""
        rows = self._query("SELECT features FROM events ORDER BY seq DESC LIMIT ?", (n,))
        return [json.loads(r["features"]) for r in rows]

    def latencies(self, n: int = 1000) -> list[float]:
        """Return event-to-store latencies in seconds for the newest n events."""
        rows = self._query(
            "SELECT stored_at - received_at AS d FROM events WHERE received_at > 0"
            " ORDER BY seq DESC LIMIT ?",
            (n,),
        )
        return [r["d"] for r in rows]

    def count(self) -> int:
        """Return the number of rows currently kept."""
        return self._query("SELECT COUNT(*) AS n FROM events")[0]["n"]

    def clear(self) -> None:
        """Delete every stored event."""
        with self.lock:
            self.db.execute("DELETE FROM events")
            self.db.commit()
