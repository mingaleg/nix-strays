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
);
-- What requested names install as (dig is bind), to tell if one is configured.
CREATE TABLE IF NOT EXISTS names (
    package TEXT NOT NULL,
    pname TEXT NOT NULL,
    PRIMARY KEY (package, pname)
);
"""


class Db:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def record(self, kind: str, package: str, actor: str, what: str) -> None:
        requests, uses = (1, 0) if what == "request" else (0, 1)
        with self.conn:
            self.conn.execute(
                "INSERT INTO usage VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET"
                " requests = requests + excluded.requests, uses = uses + excluded.uses",
                (date.today().isoformat(), kind, package, actor, requests, uses),
            )

    def alias(self, package: str, pname: str) -> None:
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO names VALUES (?, ?)", (package, pname))


def _read_only(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def export(path: str) -> dict:
    """Everything recorded, as `nix-strays push` sends it."""
    conn = _read_only(path)
    columns = ("day", "kind", "package", "actor", "requests", "uses")
    usage = [dict(zip(columns, r)) for r in conn.execute(f"SELECT {', '.join(columns)} FROM usage")]
    names: dict[str, list[str]] = {}
    for package, pname in conn.execute("SELECT package, pname FROM names ORDER BY 1, 2"):
        names.setdefault(package, []).append(pname)
    return {"usage": usage, "names": names}


def report(path: str, everything: bool) -> list[tuple]:
    conn = _read_only(path)
    where = "" if everything else "WHERE actor = 'user' AND kind != 'project'"
    return conn.execute(
        "SELECT package, group_concat(DISTINCT kind), group_concat(DISTINCT actor),"
        " count(DISTINCT day) AS days, sum(requests), sum(uses), max(day)"
        f" FROM usage {where} GROUP BY package ORDER BY days DESC, sum(requests) DESC, sum(uses) DESC, package"
    ).fetchall()
