{
  description = "workspace-agentic-tools: agent skills and tooling to read, edit, create and check Office documents (PowerPoint, Word, Excel)";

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
          python = pkgs.python314.withPackages (p: [
            p.python-pptx p.python-docx p.openpyxl p.xlsxwriter   # one library per document format
            p.lxml p.pillow p.pytest p.types-lxml ]);
          base = [
                    python
                    pkgs.ruff
                    pkgs.basedpyright
                    pkgs.nodejs_26
                    pkgs.just
                    pkgs.git
                    pkgs.gh
                    pkgs.poppler-utils   # pdftoppm: PDF pages -> PNG for docx/xlsx renders
                    pkgs.curl    # `just icons` (Python's TLS check rejects some proxy CAs that curl accepts)
                    pkgs.uv      # skills-ref and the skill-check security scan (CI, `just` skill validation)
                    pkgs.nil     # Nix language servers for flake.nix
                    pkgs.nixd ];
        in
        {
          default = pkgs.mkShell { packages = base; };
          # LibreOffice is large: only pulled when the fallback renderer is used (.agents/shared/render.sh).
          render = pkgs.mkShell { packages = base ++ [ pkgs.libreoffice ]; };
        });
    };
}
