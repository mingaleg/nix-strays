from __future__ import annotations

import argparse
import os
import subprocess
import sys

from . import db, events, push
from .tracker import Tracker

DEFAULT_DB = "/var/lib/nix-strays/usage.db"
SYSTEMS = ("/run/current-system", "/run/booted-system")


class Closure:
    """Store paths of the running system, refreshed after a switch."""

    def __init__(self) -> None:
        self.systems: tuple[str, ...] = ()
        self.paths: set[str] = set()

    def __call__(self) -> set[str]:
        systems = tuple(os.path.realpath(s) for s in SYSTEMS if os.path.exists(s))
        if systems != self.systems:
            out = subprocess.run(["nix-store", "-qR", *systems], capture_output=True, text=True, check=True)
            # Keep the old paths: programs from before the switch still run.
            self.paths |= set(out.stdout.split())
            self.systems = systems
        return self.paths


def agent(args: argparse.Namespace) -> int:
    store = db.Db(args.db)

    def record(kind: str, package: str, actor: str, what: str) -> None:
        store.record(kind, package, actor, what)
        if args.verbose:
            print(f"{what} {package} ({kind}, {actor})", file=sys.stderr, flush=True)

    closure = Closure()
    closure()
    tracker = Tracker(record, closure, store.alias)
    probe = subprocess.Popen(args.probe, stdout=subprocess.PIPE)
    assert probe.stdout
    try:
        for event in events.read(probe.stdout):
            tracker.handle(event)
    except KeyboardInterrupt:
        pass
    finally:
        probe.terminate()
    return probe.wait()


def report(args: argparse.Namespace) -> int:
    rows = db.report(args.db, args.all)
    header = ("PACKAGE", "HOW", "WHO", "DAYS", "REQUESTS", "USES", "LAST")
    table = [header, *[tuple(map(str, r)) for r in rows]]
    widths = [max(len(r[i]) for r in table) for i in range(len(header))]
    for r in table:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="nix-strays", description="Which packages get used without being configured")
    p.add_argument("--db", default=DEFAULT_DB)
    sub = p.add_subparsers(required=True)
    a = sub.add_parser("agent", help="watch program starts (needs CAP_BPF and CAP_PERFMON)")
    a.add_argument("--probe", nargs="+", default=os.environ.get("NIX_STRAYS_PROBE", "").split())
    a.add_argument("--verbose", action="store_true", help="print each record")
    a.set_defaults(run=agent)
    r = sub.add_parser("report", help="show the counts")
    r.add_argument("--all", action="store_true", help="include project shells and Claude's runs")
    r.set_defaults(run=report)
    s = sub.add_parser("push", help="send the counts to a collector")
    s.add_argument("--url", required=True, help="the collector, e.g. http://nix-strays.example")
    s.set_defaults(run=lambda a: push.push(a.db, a.url))
    args = p.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
