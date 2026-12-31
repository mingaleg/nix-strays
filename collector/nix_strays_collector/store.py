"""What the hosts reported, what was decided, and what follows from both."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS hosts (
    name TEXT PRIMARY KEY,
    pushed_at TEXT NOT NULL,
    configured TEXT NOT NULL,  -- JSON list of pnames and commands
    names TEXT NOT NULL        -- JSON object: requested name -> pnames
);
CREATE TABLE IF NOT EXISTS usage (
    host TEXT NOT NULL,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    package TEXT NOT NULL,
    actor TEXT NOT NULL,
    requests INTEGER NOT NULL,
    uses INTEGER NOT NULL,
    PRIMARY KEY (host, day, kind, package, actor)
);
CREATE TABLE IF NOT EXISTS decisions (
    package TEXT PRIMARY KEY,
    place TEXT,                -- NULL: never add it
    decided_at TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Place:
    """Somewhere in the configuration a package can go."""

    name: str
    hosts: frozenset[str]  # that get what is put there


class Unknown(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str, places: list[Place]):
        self.places = places
        self.known_hosts = frozenset().union(*(p.hosts for p in places))
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def push(self, host: str, configured: list[str], names: dict[str, list[str]], usage: list[dict]) -> None:
        if host not in self.known_hosts:
            raise Unknown(f"no place in the configuration covers a host called {host}")
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO hosts VALUES (?, ?, ?, ?)",
                (host, _now(), json.dumps(configured), json.dumps(names)),
            )
            # Replaces rows rather than adding to them, so pushes can repeat.
            # Days the host no longer has (a reinstall) are kept.
            self.conn.executemany(
                "INSERT OR REPLACE INTO usage VALUES (:host, :day, :kind, :package, :actor, :requests, :uses)",
                [{"host": host, **row} for row in usage],
            )

    def decide(self, package: str, place: str | None) -> None:
        if place is not None and place not in {p.name for p in self.places}:
            raise Unknown(f"no such place: {place}")
        with self.lock, self.conn:
            if not self.conn.execute("SELECT 1 FROM usage WHERE package = ?", (package,)).fetchone():
                raise Unknown(f"no host reported {package}")
            self.conn.execute("INSERT OR REPLACE INTO decisions VALUES (?, ?, ?)", (package, place, _now()))

    def undecide(self, package: str) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM decisions WHERE package = ?", (package,))

    def suggest(self, hosts: set[str]) -> str | None:
        """The place reaching all these hosts and the fewest others."""
        fitting = [p for p in self.places if hosts <= p.hosts]
        return min(fitting, key=lambda p: len(p.hosts)).name if fitting else None

    def view(self) -> dict:
        with self.lock:
            hosts = {r["name"]: r for r in self.conn.execute("SELECT * FROM hosts ORDER BY name")}
            decisions = {r["package"]: r for r in self.conn.execute("SELECT * FROM decisions")}
            rows = self.conn.execute(
                "SELECT package, host, day, kind, sum(requests) AS requests, sum(uses) AS uses FROM usage"
                " WHERE actor = 'user' AND kind != 'project' GROUP BY package, host, day, kind"
            ).fetchall()
        configured = {h: set(json.loads(r["configured"])) for h, r in hosts.items()}
        pnames: dict[str, set[str]] = defaultdict(set)
        for r in hosts.values():
            for package, installed in json.loads(r["names"]).items():
                pnames[package].update(installed)

        usage = defaultdict(list)
        for r in rows:
            usage[r["package"]].append(r)
        packages = [
            self._package(name, found, decisions.get(name), pnames[name] | {name}, configured)
            for name, found in usage.items()
        ]
        packages.sort(key=lambda p: (-p["days"], -len(p["hosts"]), -p["requests"], -p["uses"], p["package"]))
        return {
            "hosts": [
                {"name": h, "pushed_at": hosts[h]["pushed_at"] if h in hosts else None}
                for h in sorted(self.known_hosts)
            ],
            "places": [{"name": p.name, "hosts": sorted(p.hosts)} for p in self.places],
            "packages": packages,
        }

    def _package(
        self,
        name: str,
        rows: list[sqlite3.Row],
        decision: sqlite3.Row | None,
        pnames: set[str],
        configured: dict[str, set[str]],
    ) -> dict:
        used_on = {r["host"] for r in rows}
        have = {h for h, c in configured.items() if pnames & c}
        # Where it was used and is still missing; once it is nowhere missing,
        # judge the hosts it was used on.
        missing = used_on - have
        wanted = used_on
        if decision and decision["place"]:
            place = next((p for p in self.places if p.name == decision["place"]), None)
            if place:
                # Hosts that never reported can't confirm it.
                wanted = {h for h in place.hosts if h in configured}
        if decision and decision["place"] is None:
            state = "ignored"
        elif wanted and wanted <= have:
            state = "configured"
        elif decision:
            state = "decided"
        else:
            state = "open"
        return {
            "package": name,
            "state": state,
            "place": decision["place"] if decision else None,
            "suggested": self.suggest(used_on | have) if missing else None,
            "kinds": sorted({r["kind"] for r in rows}),
            "days": len({r["day"] for r in rows}),
            "requests": sum(r["requests"] for r in rows),
            "uses": sum(r["uses"] for r in rows),
            "last": max(r["day"] for r in rows),
            "hosts": [
                {"name": h, "days": len({r["day"] for r in rows if r["host"] == h}), "configured": h in have}
                for h in sorted(used_on)
            ],
        }
