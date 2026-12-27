# Runs the real probe in a real kernel, against real nix commands.
{
  pkgs,
  self,
  nixpkgs,
}:

let
  # What `nix-shell -p` builds in the offline VM.
  shellFor =
    p: (pkgs.runCommandCC "shell" { buildInputs = p; } "").inputDerivation;
in
pkgs.testers.runNixOSTest {
  name = "nix-strays";

  nodes.machine = {
    imports = [
      self.nixosModules.default
      self.nixosModules.collector
    ];
    services.nix-strays = {
      enable = true;
      collectorUrl = "http://127.0.0.1:8094";
    };
    services.nix-strays-collector = {
      enable = true;
      places = [
        {
          name = "everywhere";
          hosts = [
            "machine"
            "other"
          ];
        }
        {
          name = "machine";
          hosts = [ "machine" ];
        }
      ];
    };
    virtualisation.memorySize = 3072;
    virtualisation.writableStore = true;
    # In the store, but not in the system's closure.
    virtualisation.additionalPaths =
      pkgs.lib.concatMap (p: p.all) [
        pkgs.hello
        pkgs.cowsay
        pkgs.jq
        pkgs.figlet
        pkgs.bashInteractive
      ]
      ++ [
      (shellFor [ pkgs.hello ])
      (shellFor [ pkgs.jq ])
    ];
    nix.settings = {
      substituters = pkgs.lib.mkForce [ ];
      flake-registry = ""; # offline
      experimental-features = [
        "nix-command"
        "flakes"
      ];
    };
    nix.nixPath = [ "nixpkgs=${nixpkgs}" ];
    nix.registry.nixpkgs.flake = nixpkgs;
    users.users.alice = {
      isNormalUser = true;
      password = "alice";
    };
  };

  testScript = ''
    import json
    import shlex

    machine.wait_for_unit("nix-strays.service")
    machine.wait_until_succeeds("journalctl -u nix-strays | grep 'watching program starts'")

    # pam_loginuid only runs for real logins, so log in on a console.
    machine.wait_until_tty_matches("1", "login: ")
    machine.send_chars("alice\n")
    machine.wait_until_tty_matches("1", "Password: ")
    machine.send_chars("alice\n")
    machine.wait_until_succeeds("pgrep -u alice bash")

    count = 0
    def typed(command, ok=True):
        """Run a command in alice's login shell."""
        global count
        count += 1
        machine.succeed(f"cat > /tmp/cmd{count}.sh <<'EOF'\n{command}\nEOF")
        machine.send_chars(f"sh /tmp/cmd{count}.sh > /tmp/out{count} 2>&1; echo $? > /tmp/done{count}\n")
        machine.wait_until_succeeds(f"test -s /tmp/done{count}", timeout=300)
        status = machine.succeed(f"cat /tmp/done{count}").strip()
        output = machine.succeed(f"cat /tmp/out{count}")
        print(command, "->", status, output)
        assert (status == "0") == ok, output

    typed("nix-shell -p hello --run 'hello; hello'")
    typed("nix shell nixpkgs#cowsay -c cowsay moo")
    typed("nix run nixpkgs#figlet hi")
    typed("CLAUDECODE=1 nix-shell -p jq --run 'jq --version'")
    typed("nix-shell -p nosuchpackage --run true", ok=False)
    typed("${pkgs.hello}/bin/hello")
    typed("DIRENV_DIR=-/p ${pkgs.figlet}/bin/figlet hi")
    # Configured programs, and dependencies of them, are not strays.
    typed("ls /; nix --version")

    query = (
        "${pkgs.sqlite}/bin/sqlite3 /var/lib/nix-strays/usage.db "
        + shlex.quote("select kind, package, actor, requests, uses from usage order by 1, 2")
    )
    machine.sleep(2)
    got = machine.succeed(query).strip().splitlines()
    print(machine.succeed("nix-strays report --all"))
    expected = [
        "nix run|figlet|user|1|1",
        "nix shell|cowsay|user|1|1",
        "nix-shell|hello|user|1|2",
        "nix-shell|jq|claude|1|1",
        "other|hello|user|0|1",
        "project|figlet|user|0|1",
    ]
    assert got == expected, f"got {got}"
    machine.fail("journalctl -u nix-strays | grep -i dropped")

    # The counts reach the collector, twice without doubling.
    machine.wait_for_open_port(8094)
    machine.succeed("systemctl start nix-strays-push.service")
    machine.succeed("systemctl start nix-strays-push.service")
    view = json.loads(machine.succeed("curl -sf http://127.0.0.1:8094/api/packages"))
    print(view)
    packages = {p["package"]: p for p in view["packages"]}
    assert set(packages) == {"hello", "cowsay", "figlet"}, packages
    assert packages["hello"]["requests"] == 1 and packages["hello"]["uses"] == 3, packages
    assert packages["hello"]["suggested"] == "machine", packages
    assert packages["hello"]["state"] == "open", packages
    machine.succeed("curl -sf http://127.0.0.1:8094/ | grep -q 'Nix strays'")
    machine.succeed("curl -sf http://127.0.0.1:8094/dist/main.js > /dev/null")

    # An unreachable collector is not a failed unit.
    machine.succeed("systemctl stop nix-strays-collector.service")
    machine.succeed("systemctl start nix-strays-push.service")
  '';
}
