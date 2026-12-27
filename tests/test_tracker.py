import struct
from io import BytesIO

from nix_strays import events
from nix_strays.events import Exec
from nix_strays.tracker import Tracker, pname

H = "a" * 32
BASH = f"/nix/store/{H}-bash-5.3/bin/bash"
NIX = "/run/current-system/sw/bin/"


def sp(name):
    return f"/nix/store/{H}-{name}"


class World:
    def __init__(self, configured=()):
        self.records = []
        self.tracker = Tracker(lambda *r: self.records.append(r), lambda: set(configured))

    def run(self, pid, filename, argv=None, parents=(), **env):
        self.tracker.handle(Exec((pid, 1), [(p, 1) for p in parents], filename, argv or [filename], env))


def test_pname():
    assert pname(sp("hello-2.12.3/bin/hello")) == "hello"
    assert pname(sp("curl-8.23.0-bin/bin/curl")) == "curl"
    assert pname(sp("gtk+3-3.24")) == "gtk+3"
    assert pname("/usr/bin/x") is None


def test_nix_shell_counts_requested_not_helpers():
    w = World()
    w.run(10, NIX + "nix-shell", ["nix-shell", "-p", "dig"], [5])
    w.run(10, BASH, buildInputs=sp("bind-9.20-dev"))
    w.run(11, sp("bind-9.20-dnsutils/bin/dig"), parents=[10, 5])
    w.run(12, sp("gcc-15/bin/gcc"), parents=[10, 5])
    assert w.records == [("nix-shell", "dig", "user", "request"), ("nix-shell", "dig", "user", "use")]


def test_alias_from_requested_name_to_pname():
    aliases = []
    w = World()
    w.tracker.alias = lambda *a: aliases.append(a)
    w.run(10, NIX + "nix-shell", ["nix-shell", "-p", "dig"])
    w.run(10, BASH, buildInputs=sp("bind-9.20-dev"))
    assert aliases == [("dig", "bind")]


def test_wrong_name_is_not_recorded():
    w = World()
    w.run(10, NIX + "nix-shell", ["nix-shell", "-p", "lsusb"])
    assert w.records == []


def test_requested_package_that_is_a_system_dependency():
    w = World(configured=[sp("jq-1.8-bin")])
    w.run(10, NIX + "nix-shell", ["nix-shell", "-p", "jq"])
    w.run(10, BASH, buildInputs=sp("jq-1.8-dev"))
    w.run(11, sp("jq-1.8-bin/bin/jq"), parents=[10])
    assert w.records[-1] == ("nix-shell", "jq", "user", "use")


def test_nix_shell_flake_uses_path_difference():
    w = World()
    w.run(10, NIX + "nix", ["nix", "shell", "nixpkgs#dig", "nixpkgs#jq"], PATH="/a:/b")
    w.run(10, BASH, PATH=f"{sp('bind-9.20-dnsutils/bin')}:{sp('jq-1.8-bin/bin')}:/a:/b")
    w.run(11, sp("bind-9.20-dnsutils/bin/dig"), parents=[10])
    assert [r[1:] for r in w.records] == [
        ("dig", "user", "request"),
        ("jq", "user", "request"),
        ("dig", "user", "use"),
    ]


def test_nix_run_and_claude():
    w = World()
    w.run(10, NIX + "nix", ["nix", "run", "nixpkgs#cowsay"], CLAUDECODE="1")
    w.run(10, sp("cowsay-3.8/bin/cowsay"))
    assert w.records == [("nix run", "cowsay", "claude", "request"), ("nix run", "cowsay", "claude", "use")]


def test_wrapper_is_one_use():
    w = World()
    w.run(10, NIX + "nix", ["nix", "run", "nixpkgs#cowsay"])
    w.run(10, sp("cowsay-3.8/bin/cowsay"))
    w.run(10, sp("cowsay-3.8/bin/.cowsay-wrapped"))
    assert [r[3] for r in w.records] == ["request", "use"]


def test_comma_fresh_and_cached():
    w = World()
    w.run(10, "/x/bin/,", [",", "dig"])
    w.run(11, NIX + "nix", ["nix", "build", "nixpkgs#dig.out"], [10])
    w.run(10, sp("bind-9.20-dnsutils/bin/dig"), ["dig"])
    assert w.records == [("comma", "bind", "user", "request"), ("comma", "bind", "user", "use")]


def test_project_and_nested_adhoc():
    w = World()
    w.run(10, NIX + "nix", ["nix", "develop"])
    w.run(10, BASH)
    w.run(11, sp("nodejs-24/bin/node"), parents=[10])
    w.run(12, NIX + "nix-shell", ["nix-shell", "-p", "jq"], [10])
    w.run(12, BASH, parents=[10], buildInputs=sp("jq-1.8-dev"))
    w.run(13, sp("jq-1.8-bin/bin/jq"), parents=[12, 10])
    assert ("project", "nodejs", "user", "use") in w.records
    assert w.records[-1] == ("nix-shell", "jq", "user", "use")


def test_direnv_other_and_configured():
    w = World(configured=[sp("vim-9")])
    w.run(11, sp("nodejs-24/bin/node"), DIRENV_DIR="-/p")
    w.run(12, sp("vim-9/bin/vim"))
    w.run(13, sp("stray-1/bin/stray"))
    assert w.records == [("project", "nodejs", "user", "use"), ("other", "stray", "user", "use")]


def test_event_layout():
    raw = events.PROC.pack(99, 10, 0) + events.HEAD.pack(1000, 1, 6, 4)
    raw += events.PROC.pack(98, 5, 0) + bytes(events.PROC.size * 23)
    raw += b"/bin/ls".ljust(256, b"\0") + b"ls\0-l\0".ljust(4096, b"\0") + b"A=b\0"
    [e] = events.read(BytesIO(struct.pack("=I", len(raw)) + raw))
    assert e == Exec((10, 99), [(5, 98)], "/bin/ls", ["ls", "-l"], {"A": "b"})
