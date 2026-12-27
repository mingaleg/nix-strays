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

**Status:** only the per-host agent exists. A service that collects the counts from several hosts
is planned.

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

Privacy
---

The probe sees full command lines and environments, but the agent keeps only daily counts per
package name, in `/var/lib/nix-strays/usage.db`. Any local user can read that file. Nothing is
sent over the network.

Limits
---

- The kernel needs BTF and audit support (`CONFIG_DEBUG_INFO_BTF`, `CONFIG_AUDITSYSCALL`).
- A program run directly, without being requested, isn't counted if the system already contains it
  as a dependency of something else.
- Shells that were open before the agent started aren't recognised as such.

Tests
---

`nix flake check` runs the unit tests, and a VM test with the real probe and real nix commands.
