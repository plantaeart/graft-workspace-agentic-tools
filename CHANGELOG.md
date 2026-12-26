# Changelog

All notable changes to this Graft. Versions are git tags (`v1.2.3`), newest section first.

## [Unreleased]

## [0.1.3] - 2026-12-26

- Security: the file name of a crafted attachment could put live code into the script a decompiler writes (`.docx`, `.xlsx`, `.odp`, `.odt`, `.ods`)

## [0.1.2] - 2026-12-26

- Security: a crafted document could put live code into the script `just decompile` writes (`.pptx` shape names and connector data, `.docx` headings and header types, `.xlsx` sheet names, `.odp` image links and shape names). Decompile again before running a script made from a file you did not write.
- New `afe-graft-security` skill and a `.agents/scripts/skills.sh` helper with a pinned `skills` version; refreshed `afe-modules` skill

## [0.1.1] - 2026-12-20

- Add CI, MIT licence and community files before going public
- A version is now a git tag (`v0.1.1`): AFE installs and updates a Graft to a tag, and `afe graft publish` creates the next one.
