nix-strays
===

Finds packages you keep using on NixOS without having them in your configuration, e.g. through
`nix-shell -p`, so you can decide which ones to add.

An eBPF probe reports every program started from a login session, so it works with any shell and
any way of getting a package: `nix-shell -p`, `nix shell`, `nix run`, comma or a Nix profile. The
agent counts, per day:
- **requests:** packages asked for by name. A request that fails, such as a wrong name, isn't counted.
- **uses:** runs of a requested package, or of any program outside the running system's closure.

Programs from project shells (`nix develop`, `shell.nix`, direnv) and those started by Claude Code
are counted separately, and hidden from the report unless you pass `--all`.

An optional collector gathers the counts from several hosts, and has a page for deciding which
packages to add and where. It only records the choices; it never edits your configuration.

Use
---

```nix
{
  inputs.nix-strays.url = "github:mingaleg/nix-strays";
  # in the host's modules:
  imports = [ nix-strays.nixosModules.default ];
  services.nix-strays.enable = true;
}
```

Then run `nix-strays report`.

For several hosts, run the collector on one of them:

```nix
{
  imports = [ nix-strays.nixosModules.collector ];
  services.nix-strays-collector = {
    enable = true;
    # Where a package can go, and which hosts then get it. The page suggests
    # the place that covers the hosts it was used on and the fewest others.
    places = [
      { name = "hosts/laptop.nix"; hosts = [ "laptop" ]; }
      { name = "common.nix"; hosts = [ "laptop" "server" ]; }
    ];
  };
}
```

It listens on `127.0.0.1:8094` and has **no login**, so put a reverse proxy that restricts access
in front of it. Then set `services.nix-strays.collectorUrl` on every host, which sends the counts
every hour. A host that can't reach the collector catches up later.

A package counts as configured once it, or a command of the same name, is in the host's system
packages or a user's profile there.
Choices are at `GET /api/packages`, for scripts.

Privacy
---

The probe sees full command lines and environments, but the agent keeps only daily counts per
package name, in `/var/lib/nix-strays/usage.db`. Any local user can read that file. The agent has
no network access. Only with `collectorUrl` set does a separate unit send the counts, and the names
of the host's configured packages and commands, to that URL.

Limits
---

- The kernel needs BTF and audit support (`CONFIG_DEBUG_INFO_BTF`, `CONFIG_AUDITSYSCALL`).
- A program run directly, without being requested, isn't counted if the system already contains it
  as a dependency of something else.
- Shells that were open before the agent started aren't recognised as such.

Tests
---

`nix flake check` runs the unit tests, and a VM test with the real probe and real nix commands.
