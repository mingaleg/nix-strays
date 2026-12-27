"""What a nix command line asks for.

Only package names ever leave this module: anything else on a command line may
be private, so expressions and foreign flakes come out as no name at all.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

ATTR = re.compile(r"[A-Za-z_][A-Za-z0-9_'+-]*(\.[A-Za-z_][A-Za-z0-9_'+-]*)*")
NIXPKGS = re.compile(r"(flake:)?nixpkgs(/[^#]*)?|github:NixOS/nixpkgs(/[^#]*)?", re.I)
OUTPUT = re.compile(r"\.(out|bin|dev|lib|man|doc|info)$")

# Options that consume the arguments after them.
NIX_ARITY = {
    "--option": 2, "--arg": 2, "--argstr": 2, "--arg-from-file": 2, "--override-input": 2,
    "--arg-from-stdin": 1, "--extra-experimental-features": 1, "--experimental-features": 1,
    "-I": 1, "--include": 1, "--inputs-from": 1, "--expr": 1, "-f": 1, "--file": 1,
    "-k": 1, "--keep-env-var": 1, "--keep": 1, "-u": 1, "--unset-env-var": 1, "--unset": 1,
    "-s": 2, "--set-env-var": 2, "--log-format": 1, "-j": 1, "--max-jobs": 1, "--cores": 1,
    "--store": 1, "--profile": 1, "--priority": 1, "--reference-lock-file": 1,
    "--output-lock-file": 1, "--update-input": 1, "--eval-store": 1, "--builders": 1,
    "--substituters": 1, "--extra-substituters": 1,
}  # fmt: skip
SHELL_ARITY = NIX_ARITY | {"--run": 1, "--command": 1, "-A": 1, "--attr": 1, "-i": 1, "-o": 1}
ENV_ARITY = NIX_ARITY | {"-p": 1}


@dataclass
class Command:
    # nix-shell, nix shell, nix run, comma: a session whose descendants use it.
    # install: put in a profile. project: tools some project declares.
    kind: str
    names: list[str]


def _split(args: list[str], arity: dict[str, int], stop: tuple[str, ...] = ()) -> tuple[list[str], set[str]]:
    """Positional arguments and the options seen."""
    positional, seen, i = [], set(), 0
    while i < len(args):
        a = args[i]
        if a in stop:
            break
        if a.startswith("-") and a != "-":
            seen.add(a)
            i += arity.get(a, 0)
        else:
            positional.append(a)
        i += 1
    return positional, seen


def _attr(name: str) -> str | None:
    name = OUTPUT.sub("", name.split("^", 1)[0])
    name = re.sub(r"^(legacyPackages|packages)\.[^.]+\.", "", name)
    return name if ATTR.fullmatch(name) else None


def _attrs(names: list[str]) -> list[str]:
    return [a for a in map(_attr, names) if a]


def _installables(refs: list[str], opts: set[str]) -> list[str]:
    if "--expr" in opts:
        return []
    if opts & {"-f", "--file"}:
        return _attrs(refs)
    names = []
    for ref in refs:
        flake, _, attr = ref.partition("#")
        if attr and NIXPKGS.fullmatch(flake):
            names.append(attr)
    return _attrs(names)


def _nix_shell(args: list[str]) -> Command:
    names, i, packages = [], 0, False
    while i < len(args):
        a = args[i]
        if a in ("-p", "--packages"):
            packages = True
        elif a.startswith("-"):
            i += SHELL_ARITY.get(a, 0)
        elif packages:
            names.append(a)
        i += 1
    return Command("nix-shell", _attrs(names)) if packages else Command("project", [])


def _nix(args: list[str]) -> Command | None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 1 + NIX_ARITY.get(args[i], 0)
    if i >= len(args):
        return None
    global_opts = set(args[:i])
    sub, rest = args[i], args[i + 1 :]
    if sub == "develop":
        return Command("project", [])
    if sub in ("shell", "env"):
        if sub == "env":
            if rest[:1] != ["shell"]:
                return None
            rest = rest[1:]
        refs, opts = _split(rest, NIX_ARITY, ("-c", "--command"))
    elif sub == "run":
        refs, opts = _split(rest, NIX_ARITY, ("--",))
        refs = refs[:1]
    elif sub == "profile" and rest[:1] and rest[0] in ("install", "add"):
        refs, opts = _split(rest[1:], NIX_ARITY)
        return Command("install", _installables(refs, opts | global_opts))
    else:
        return None
    names = _installables(refs, opts | global_opts)
    if not names:
        return Command("project", [])
    return Command("nix run" if sub == "run" else "nix shell", names)


def _nix_env(args: list[str]) -> Command | None:
    # -iA nixos.foo; the channel name in front is not part of the attribute.
    # Plain -i takes package names rather than attributes, near enough.
    refs, opts = _split(args, ENV_ARITY)
    if not opts & {"-i", "-iA", "-iAP", "--install"}:
        return None
    return Command("install", _attrs([re.sub(r"^(nixos|nixpkgs)\.", "", r) for r in refs]))


def parse(filename: str, argv: list[str]) -> Command | None:
    """None unless this starts a shell, runs or installs something."""
    # Resolved symlinks make every nix tool `nix`, so argv[0] decides.
    tool = os.path.basename(argv[0]) if argv else ""
    if tool not in ("nix", "nix-shell", "nix-env", ",", "comma"):
        tool = os.path.basename(filename)
    args = argv[1:]
    if tool == "nix-shell":
        return _nix_shell(args)
    if tool == "nix":
        return _nix(args)
    if tool == "nix-env":
        return _nix_env(args)
    if tool in (",", "comma"):
        return Command("comma", [])
    return None
