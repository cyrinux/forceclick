{
  description = "Force click (deep press) for haptic pressure-pad trackpads on Linux";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems
        (system: f nixpkgs.legacyPackages.${system});
    in
    {
      overlays.default = final: _prev: {
        forceclick = final.callPackage ./package.nix { };
      };

      packages = forAllSystems (pkgs: rec {
        forceclick = pkgs.callPackage ./package.nix { };
        default = forceclick;
      });

      # The package build runs the C and Python unit tests (doCheck).
      checks = forAllSystems (pkgs: {
        build = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
      });

      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          inputsFrom = [ self.packages.${pkgs.stdenv.hostPlatform.system}.default ];
        };
      });

      formatter = forAllSystems (pkgs: pkgs.nixpkgs-fmt);
    };
}
