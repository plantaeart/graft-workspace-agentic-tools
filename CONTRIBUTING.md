# Contributing

1. Open the Nix shell: `direnv allow` (or `nix develop`). `just setup` checks the tools.
2. Branch from `main`; one change per PR.
3. Before pushing, run `just lint` and `just test`. CI runs the same checks plus the skills validator.
4. Commit message: one line, `type: summary` (`feat`, `fix`, `refactor`, `chore`, `docs`).
5. Fill the PR template (WHAT / HOW). `main` takes squash or rebase merges once the checks are green and every review thread is resolved.

Working folders (`work/`) hold client documents and are git-ignored: never commit them.
