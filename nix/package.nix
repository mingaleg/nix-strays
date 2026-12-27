{
  lib,
  stdenv,
  python3Packages,
  llvmPackages,
  libbpf,
  linuxHeaders,
}:

let
  probe = stdenv.mkDerivation {
    pname = "nix-strays-probe";
    version = "0.1.0";
    src = ../bpf;
    buildInputs = [ libbpf ];
    # Unwrapped: the wrapper's hardening flags don't exist for the bpf target.
    buildPhase = ''
      runHook preBuild
      ${llvmPackages.clang-unwrapped}/bin/clang -target bpf \
        -D__TARGET_ARCH_${if stdenv.hostPlatform.isAarch64 then "arm64" else "x86"} \
        -g -O2 -Wall -Werror -Wno-missing-declarations \
        -I${lib.getDev libbpf}/include -I${linuxHeaders}/include \
        -c exec.bpf.c -o exec.bpf.o
      $CC -O2 -Wall -Werror loader.c -lbpf -o nix-strays-probe
      runHook postBuild
    '';
    installPhase = ''
      runHook preInstall
      install -Dm755 nix-strays-probe $out/bin/nix-strays-probe
      install -Dm644 exec.bpf.o $out/lib/exec.bpf.o
      runHook postInstall
    '';
    # Would strip the BTF the kernel needs to load it.
    dontStrip = true;
  };
in
python3Packages.buildPythonApplication {
  pname = "nix-strays";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ../pyproject.toml
      (lib.fileset.fileFilter (f: f.hasExt "py") ../nix_strays)
      (lib.fileset.fileFilter (f: f.hasExt "py") ../tests)
    ];
  };

  build-system = [ python3Packages.setuptools ];
  nativeCheckInputs = [ python3Packages.pytestCheckHook ];

  makeWrapperArgs = [
    "--set-default NIX_STRAYS_PROBE '${probe}/bin/nix-strays-probe ${probe}/lib/exec.bpf.o'"
  ];

  passthru = { inherit probe; };

  meta = {
    description = "Find packages you use on NixOS without having them in the configuration";
    mainProgram = "nix-strays";
    platforms = lib.platforms.linux;
  };
}
