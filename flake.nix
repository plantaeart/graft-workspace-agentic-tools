{
  description = "pptx-agentic: agent skills and tooling to read, edit, create and check PowerPoint decks";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" "x86_64-darwin" "aarch64-darwin" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      devShells = forAll (pkgs:
        let
          # Versioned attributes: `nix flake update` brings patches/minors, never a silent major jump.
          python = pkgs.python314.withPackages (p: [ p.python-pptx p.lxml p.pillow p.pytest p.types-lxml ]);
          base = [
                    python
                    pkgs.ruff
                    pkgs.basedpyright
                    pkgs.nodejs_26
                    pkgs.just
                    pkgs.git
                    pkgs.nil     # Nix language servers for flake.nix
                    pkgs.nixd ];
        in
        {
          default = pkgs.mkShell { packages = base; };
          # LibreOffice is large: only pulled when the fallback renderer is used (scripts/render.sh).
          render = pkgs.mkShell { packages = base ++ [ pkgs.libreoffice pkgs.poppler-utils ]; };
        });
    };
}
