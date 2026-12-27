import shlex

import pytest

from nix_strays.nixcmd import parse


@pytest.mark.parametrize(
    "line, kind, names",
    [
        ("nix-shell -p dig jq", "nix-shell", ["dig", "jq"]),
        ("nix-shell --packages python3Packages.requests --run 'curl secret'", "nix-shell", ["python3Packages.requests"]),
        ("nix-shell --run foo -p hello", "nix-shell", ["hello"]),
        ("nix-shell -I nixpkgs=/x -p hello --pure", "nix-shell", ["hello"]),
        ("nix-shell -p 'python3.withPackages (p: [ p.secret ])'", "nix-shell", []),
        ("nix-shell", "project", []),
        ("nix-shell shell.nix -A foo", "project", []),
        ("nix shell nixpkgs#rclone -c rclone config", "nix shell", ["rclone"]),
        ("nix shell nixpkgs/nixos-25.11#jq nixpkgs#curl^bin", "nix shell", ["jq", "curl"]),
        ("nix --extra-experimental-features 'nix-command flakes' shell nixpkgs#dig.out --command dig x", "nix shell", ["dig"]),
        ("nix shell -f '<nixpkgs>' hello", "nix shell", ["hello"]),
        ("nix run nixpkgs#cowsay -- nixpkgs#no", "nix run", ["cowsay"]),
        ("nix run nixpkgs#cowsay nixpkgs#no", "nix run", ["cowsay"]),
        ("nix run github:someone/private#tool", "project", []),
        ("nix develop", "project", []),
        ("nix develop .#x -c make", "project", []),
        ("nix profile install nixpkgs#ripgrep", "install", ["ripgrep"]),
        ("nix-env -iA nixos.htop", "install", ["htop"]),
        (", cowsay hi", "comma", []),
    ],
)
def test_parse(line, kind, names):
    argv = shlex.split(line)
    c = parse("/run/current-system/sw/bin/" + argv[0], argv)
    assert (c.kind, c.names) == (kind, names)


@pytest.mark.parametrize("line", ["nix build .#x", "nix flake check", "nix", "nix-env -q", "ls -l", "nix-store -qR /x"])
def test_not_a_shell(line):
    argv = shlex.split(line)
    assert parse("/bin/" + argv[0], argv) is None
