{ self }:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.nix-strays;
in
{
  options.services.nix-strays = {
    enable = lib.mkEnableOption "nix-strays, which counts packages used without being configured";
    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
      defaultText = lib.literalExpression "nix-strays.packages.\${system}.default";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ]; # for `nix-strays report`

    systemd.services.nix-strays = {
      description = "Count packages used without being configured";
      wantedBy = [ "multi-user.target" ];
      path = [ config.nix.package ];
      serviceConfig = {
        ExecStart = "${lib.getExe cfg.package} agent";
        Restart = "on-failure";
        RestartSec = 10;
        StateDirectory = "nix-strays";
        # Loading the probe and reading what it sees is all it may do.
        # DAC_READ_SEARCH resolves programs started from users' nix profiles.
        CapabilityBoundingSet = [
          "CAP_BPF"
          "CAP_PERFMON"
          "CAP_DAC_READ_SEARCH"
        ];
        NoNewPrivileges = true;
        PrivateNetwork = true;
        PrivateTmp = true;
        ProtectHome = "read-only";
        ProtectSystem = "strict";
        ProtectKernelModules = true;
        MemoryMax = "256M";
      };
    };
  };
}
