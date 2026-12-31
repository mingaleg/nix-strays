"""Sends the counts to the collector."""

from __future__ import annotations

import glob
import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request

from . import db
from .tracker import pname

# A reverse proxy's answers when the collector behind it is not running.
GATEWAY_ERRORS = {502, 503, 504}

# Environments whose packages are one level further down.
NESTED = {"home-manager-path", "user-environment"}


def _references(path: str) -> list[str]:
    out = subprocess.run(["nix-store", "-q", "--references", path], capture_output=True, text=True, check=True)
    return out.stdout.split()


def _commands(profile: str) -> list[str]:
    try:
        return os.listdir(os.path.join(profile, "bin"))
    except FileNotFoundError:
        return []


def configured() -> list[str]:
    """What is installed for the system and its users: pnames, and the commands.

    The commands because a package can be installed under another name: comma as
    comma-with-db, dust as du-dust, anything wrapped.
    """
    todo = [os.path.realpath("/run/current-system/sw")]
    todo += [os.path.realpath(p) for p in glob.glob("/etc/profiles/per-user/*")]
    names: set[str] = set()
    for profile in todo:
        names.update(_commands(profile))
    while todo:
        for path in _references(todo.pop()):
            name = pname(path)
            if name in NESTED:
                todo.append(path)
            elif name:
                names.add(name)
    return sorted(names)


def push(db_path: str, url: str) -> int:
    if not os.path.exists(db_path):
        print("nothing recorded yet", file=sys.stderr)
        return 0
    # Always everything: it is small, and makes a push that repeats, or that
    # follows a long time offline, the same as any other.
    body = {"host": socket.gethostname(), "configured": configured(), **db.export(db_path)}
    request = urllib.request.Request(
        url.rstrip("/") + "/api/push",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20):
            pass
    except urllib.error.HTTPError as e:
        if e.code in GATEWAY_ERRORS:
            print(f"{url} is down behind its proxy ({e.code}), trying again later", file=sys.stderr)
            return 0
        print(f"{url} refused the counts: {e.code} {e.read(500).decode(errors='replace')}", file=sys.stderr)
        return 1
    except OSError as e:
        # Normal for a laptop away from home; the next push has it all.
        print(f"{url} is not reachable ({e}), trying again later", file=sys.stderr)
        return 0
    print(f"sent {len(body['usage'])} rows")
    return 0
