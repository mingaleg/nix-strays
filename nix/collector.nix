{
  lib,
  python3Packages,
  stdenvNoCC,
  typescript,
}:

let
  frontend = stdenvNoCC.mkDerivation {
    pname = "nix-strays-frontend";
    version = "0.1.0";
    src = ../collector/frontend;
    nativeBuildInputs = [ typescript ];
    buildPhase = ''
      runHook preBuild
      tsc -p .
      runHook postBuild
    '';
    installPhase = ''
      runHook preInstall
      mkdir -p $out/dist
      cp index.html styles.css $out/
      cp dist/*.js $out/dist/
      runHook postInstall
    '';
  };
in
python3Packages.buildPythonApplication {
  pname = "nix-strays-collector";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ../collector;
    fileset = lib.fileset.unions [
      ../collector/pyproject.toml
      (lib.fileset.fileFilter (f: f.hasExt "py") ../collector)
    ];
  };

  build-system = [ python3Packages.setuptools ];
  dependencies = with python3Packages; [
    fastapi
    uvicorn
    pydantic
  ];
  nativeCheckInputs = with python3Packages; [
    pytestCheckHook
    httpx
  ];

  passthru = { inherit frontend; };

  meta = {
    description = "Collects nix-strays counts from several hosts and helps to decide where packages go";
    mainProgram = "nix-strays-collector";
  };
}
