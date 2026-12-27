"""Decides which program starts are ad-hoc package use."""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from . import nixcmd
from .events import Exec, Proc

STORE = re.compile(r"/nix/store/([a-z0-9]{32})-([^/]+)")
MAX_SESSIONS = 4096


def store_path(path: str) -> str | None:
    m = STORE.match(path)
    return m.group(0) if m else None


def pname(path: str) -> str | None:
    """hello for /nix/store/<hash>-hello-2.12-man/... (as builtins.parseDrvName)."""
    m = STORE.match(path)
    return re.split(r"-(?![A-Za-z])", m.group(2), maxsplit=1)[0] if m else None


@dataclass
class Session:
    """A process that nix (or comma) ran as, and everything below it."""

    kind: str
    names: list[str]
    actor: str
    path: list[str]  # PATH before nix added to it
    entered: bool = False
    pnames: dict[str, str] = field(default_factory=dict)  # pname -> requested name


# kind, package, actor ("user" or "claude"), what ("request" or "use")
Record = Callable[[str, str, str, str], None]
# requested name, pname: `dig` installs as `bind`
Alias = Callable[[str, str], None]


class Tracker:
    def __init__(self, record: Record, configured: Callable[[], set[str]], alias: Alias = lambda *_: None):
        self.record = record
        self.alias = alias
        self.configured = configured  # store paths of the system closure
        self.sessions: dict[Proc, Session] = {}
        self.running: dict[Proc, str] = {}  # package each process last ran

    def handle(self, e: Exec) -> None:
        own = self.sessions.get(e.proc)
        parent = next((s for a in e.ancestors if (s := self.sessions.get(a))), None)
        # A --pure shell drops the environment, so inherit from the session.
        inherited = own or parent
        actor = "claude" if "CLAUDECODE" in e.env or (inherited and inherited.actor == "claude") else "user"

        command = nixcmd.parse(e.filename, e.argv)
        if command:
            if command.kind == "install":
                for name in command.names:
                    self.record("install", name, actor, "request")
                return
            # `comma` becoming `nix shell` is still comma.
            kind = "comma" if own and own.kind == "comma" and command.names else command.kind
            self._add(e.proc, Session(kind, command.names, actor, e.env.get("PATH", "").split(":")))
            return

        # nix execs the shell or program in its own process. If that never
        # happens the request failed (a wrong name, say) and is not recorded.
        if own and not own.entered:
            own.entered = True
            self._enter(own, e)

        self._use(own or parent, e, actor)

    def _add(self, proc: Proc, session: Session) -> None:
        self.sessions.pop(proc, None)
        self.sessions[proc] = session
        while len(self.sessions) > MAX_SESSIONS:
            del self.sessions[next(iter(self.sessions))]

    def _enter(self, s: Session, e: Exec) -> None:
        if s.kind == "project":
            return
        if s.kind in ("nix run", "comma") and (not s.names or s.kind == "nix run"):
            # The program itself is the package (comma's cache gives no name).
            provided = [e.filename]
        elif s.kind == "nix-shell":
            provided = e.env.get("buildInputs", "").split()
        else:
            before = set(s.path)
            provided = [p for p in e.env.get("PATH", "").split(":") if p not in before]
        found = list(dict.fromkeys(filter(None, map(pname, provided))))
        if not s.names:
            s.names = found[:1] if s.kind == "comma" else []
        if len(s.names) == 1:
            s.pnames = {p: s.names[0] for p in found}
        else:
            # In request order when they line up; otherwise match by name only.
            pairs = zip(found, s.names) if len(found) == len(s.names) else ((n, n) for n in s.names)
            s.pnames = dict(pairs)
        for name in s.names:
            self.record(s.kind, name, s.actor, "request")
        for installed, name in s.pnames.items():
            self.alias(name, installed)

    def _use(self, s: Session | None, e: Exec, actor: str) -> None:
        target = e.filename
        if not target.startswith("/nix/store/"):
            # e.g. ~/.nix-profile/bin/foo; system paths resolve into the closure
            target = os.path.realpath(target)
        path, name = store_path(target), pname(target)
        if not path or not name:
            return
        # A wrapper execs the program it wraps in the same process: one use.
        again = self.running.pop(e.proc, None) == name
        self.running[e.proc] = name
        while len(self.running) > MAX_SESSIONS:
            del self.running[next(iter(self.running))]
        if again:
            return
        if s and s.kind != "project":
            # Requested packages count even if the system happens to contain
            # them as a dependency; their helper programs never do.
            if name in s.pnames:
                self.record(s.kind, s.pnames[name], actor, "use")
            return
        if path in self.configured():
            return
        kind = "project" if s or "DIRENV_DIR" in e.env else "other"
        self.record(kind, name, actor, "use")
