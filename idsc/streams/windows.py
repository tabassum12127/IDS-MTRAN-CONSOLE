"""Window features: the 2-second and last-255-connection statistics from KDD.

Semantics follow kdd_windows() in reference/ids_synth/generate_realistic_ids_dataset.py,
checked by tests/streams/test_window_roundtrip.py on the whole dataset:
- The 2-second window holds earlier connections that started at most 2 seconds before this
  one, plus this one. count and the plain rates use connections to the same destination host;
  srv_count and the srv_ rates use connections to the same service. Counts stop at 511.
- The host window holds the last 255 connections to the same destination host, including
  this one. The dst_host_srv_ figures use the connections in that host window that share
  this one's service; dst_host_srv_diff_host_rate is the share of those from another source.
- serror means flags S0, S1, S2 or S3; rerror means REJ, RSTO or RSTR.

peek() returns the features a connection would get without remembering it. The Red Team
Range uses it to thin streams that it shows faster than their natural rate (docs/adr/0011).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

TIME_WINDOW_S = 2.0
HOST_WINDOW = 255
COUNT_CAP = 511
SERROR = {"S0", "S1", "S2", "S3"}
REJ_ERROR = {"REJ", "RSTO", "RSTR"}


@dataclass(frozen=True)
class Conn:
    """The fields of one connection the window engine needs."""

    ts: float
    dst: str
    service: str
    flag: str
    src_port: int
    src: str = ""


def _rate(items, test) -> float:
    return round(sum(1 for c in items if test(c)) / len(items), 2) if items else 0.0


def _serror(c: Conn) -> bool:
    return c.flag in SERROR


def _rerror(c: Conn) -> bool:
    return c.flag in REJ_ERROR


class WindowEngine:
    """Feed connections in start-time order; get the 19 window features for each."""

    def __init__(self) -> None:
        self.host_time: dict[str, deque[Conn]] = {}  # 2-second window per destination
        self.srv_time: dict[str, deque[Conn]] = {}  # 2-second window per service
        self.host_last: dict[str, deque[Conn]] = {}  # last 255 per destination
        self.size = 0  # connections remembered, for the load test

    @staticmethod
    def _prune(q: deque[Conn], ts: float) -> None:
        while q and ts - q[0].ts > TIME_WINDOW_S:
            q.popleft()

    def add(self, c: Conn) -> dict[str, float]:
        """Remember a connection and return its window features."""
        ht = self.host_time.setdefault(c.dst, deque())
        st = self.srv_time.setdefault(c.service, deque())
        hl = self.host_last.setdefault(c.dst, deque(maxlen=HOST_WINDOW))
        self._prune(ht, c.ts)
        self._prune(st, c.ts)
        ht.append(c)
        st.append(c)
        hl.append(c)
        self.size += 1
        return self._features(c, ht, st, hl)

    def peek(self, c: Conn, extra: list[Conn] | None = None) -> dict[str, float]:
        """Return the features c would get, also counting extra, without remembering either.

        extra holds earlier connections of the same session that were not remembered.
        """
        extra = [x for x in (extra or []) if x.ts <= c.ts]
        ht = [x for x in self.host_time.get(c.dst, ()) if c.ts - x.ts <= TIME_WINDOW_S]
        st = [x for x in self.srv_time.get(c.service, ()) if c.ts - x.ts <= TIME_WINDOW_S]
        ht += [x for x in extra if x.dst == c.dst and c.ts - x.ts <= TIME_WINDOW_S] + [c]
        st += [x for x in extra if x.service == c.service and c.ts - x.ts <= TIME_WINDOW_S]
        st.append(c)
        hl = list(self.host_last.get(c.dst, ()))
        hl = (hl + [x for x in extra if x.dst == c.dst] + [c])[-HOST_WINDOW:]
        return self._features(c, ht, st, hl)

    @staticmethod
    def _features(c: Conn, ht, st, hl) -> dict[str, float]:
        h_srv = [x for x in hl if x.service == c.service]
        return {
            "count": min(len(ht), COUNT_CAP),
            "srv_count": min(len(st), COUNT_CAP),
            "serror_rate": _rate(ht, _serror),
            "srv_serror_rate": _rate(st, _serror),
            "rerror_rate": _rate(ht, _rerror),
            "srv_rerror_rate": _rate(st, _rerror),
            "same_srv_rate": _rate(ht, lambda x: x.service == c.service),
            "diff_srv_rate": _rate(ht, lambda x: x.service != c.service),
            "srv_diff_host_rate": _rate(st, lambda x: x.dst != c.dst),
            "dst_host_count": len(hl),
            "dst_host_srv_count": len(h_srv),
            "dst_host_same_srv_rate": _rate(hl, lambda x: x.service == c.service),
            "dst_host_diff_srv_rate": _rate(hl, lambda x: x.service != c.service),
            "dst_host_same_src_port_rate": _rate(hl, lambda x: x.src_port == c.src_port),
            "dst_host_srv_diff_host_rate": _rate(h_srv, lambda x: x.src != c.src),
            "dst_host_serror_rate": _rate(hl, _serror),
            "dst_host_srv_serror_rate": _rate(h_srv, _serror),
            "dst_host_rerror_rate": _rate(hl, _rerror),
            "dst_host_srv_rerror_rate": _rate(h_srv, _rerror),
        }
