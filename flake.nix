{
  description = "Find packages you use on NixOS without having them in the configuration";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAll (pkgs: rec {
        default = pkgs.callPackage ./nix/package.nix { };
        probe = default.probe;
        collector = pkgs.callPackage ./nix/collector.nix { };
      });

      nixosModules.default = import ./nix/module.nix { inherit self; };
      nixosModules.collector = import ./nix/collector-module.nix { inherit self; };

      checks = forAll (
        pkgs:
        {
          package = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
          collector = self.packages.${pkgs.stdenv.hostPlatform.system}.collector;
        }
        // nixpkgs.lib.optionalAttrs (pkgs.stdenv.hostPlatform.system == "x86_64-linux") {
          vm = import ./nix/vm-test.nix { inherit pkgs self nixpkgs; };
        }
      );
    };
}
