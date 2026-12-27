{ self }:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.nix-strays-collector;
  stateDir = "/var/lib/nix-strays-collector";
  configFile = pkgs.writeText "nix-strays-collector.json" (
    builtins.toJSON {
      db = "${stateDir}/collector.db";
      staticDir = "${cfg.package.frontend}";
      listenAddress = cfg.listen.address;
      listenPort = cfg.listen.port;
      inherit (cfg) places;
    }
  );
in
{
  options.services.nix-strays-collector = {
    enable = lib.mkEnableOption "the nix-strays collector, which gathers counts from every host";

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.collector;
      defaultText = lib.literalExpression "nix-strays.packages.\${system}.collector";
    };

    places = lib.mkOption {
      description = ''
        Where in the configuration a package can go, in the order the page
        offers them. Only hosts named here may report.
      '';
      example = [
        {
          name = "home/desktop.nix";
          hosts = [
            "laptop"
            "workstation"
          ];
        }
      ];
      type = lib.types.nonEmptyListOf (
        lib.types.submodule {
          options = {
            name = lib.mkOption {
              type = lib.types.str;
              description = "Shown on the page; the file's path works well.";
            };
            hosts = lib.mkOption {
              type = lib.types.nonEmptyListOf lib.types.str;
              description = "Host names that get the packages put there.";
            };
          };
        }
      );
    };

    # No login: put a reverse proxy that restricts access in front.
    listen = {
      address = lib.mkOption {
        type = lib.types.str;
        default = "127.0.0.1";
      };
      port = lib.mkOption {
        type = lib.types.port;
        default = 8094;
      };
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.services.nix-strays-collector = {
      description = "nix-strays collector";
      wantedBy = [ "multi-user.target" ];
      after = [ "network.target" ];
      environment.NIX_STRAYS_COLLECTOR_CONFIG = configFile;
      serviceConfig = {
        ExecStart = lib.getExe cfg.package;
        Restart = "on-failure";
        DynamicUser = true;
        StateDirectory = "nix-strays-collector";
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateDevices = true;
        CapabilityBoundingSet = "";
        RestrictAddressFamilies = [
          "AF_INET"
          "AF_INET6"
          "AF_UNIX"
        ];
      };
    };
  };
}
