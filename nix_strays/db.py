"""Daily counts per package. No command lines, paths or times are kept."""

from __future__ import annotations

import sqlite3
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS usage (
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    package TEXT NOT NULL,
    actor TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    uses INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, kind, package, actor)
)
"""


class Db:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path)
        self.conn.execute(SCHEMA)

    def record(self, kind: str, package: str, actor: str, what: str) -> None:
        requests, uses = (1, 0) if what == "request" else (0, 1)
        with self.conn:
            self.conn.execute(
                "INSERT INTO usage VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET"
                " requests = requests + excluded.requests, uses = uses + excluded.uses",
                (date.today().isoformat(), kind, package, actor, requests, uses),
            )


def report(path: str, everything: bool) -> list[tuple]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    where = "" if everything else "WHERE actor = 'user' AND kind != 'project'"
    return conn.execute(
        "SELECT package, group_concat(DISTINCT kind), group_concat(DISTINCT actor),"
        " count(DISTINCT day) AS days, sum(requests), sum(uses), max(day)"
        f" FROM usage {where} GROUP BY package ORDER BY days DESC, sum(requests) DESC, sum(uses) DESC, package"
    ).fetchall()
