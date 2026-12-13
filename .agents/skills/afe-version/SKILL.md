---
name: afe-version
description: Use when the user asks to bump the version (major, minor, patch/fix), prepare a release, or when a user-visible change needs a changelog line. Semver level rules, one single source of truth for the version, an Unreleased changelog moved under the new version; the bump edits files only and never commits or tags.
license: MIT
---

# Versioning

Follow [semver](https://semver.org): `MAJOR.MINOR.PATCH`. The version lives in **one file** (the manifest: `package.json`, `Cargo.toml`, `pyproject.toml`, `project.godot`, a `VERSION` file…). Everything else reads it from there: the about screen, client info, artifact names, the tag. Find where this project keeps it (README, AGENTS.md, the existing bump script or recipe) and never copy it into a second place by hand.

Bump through the project's own tool (`npm version … --no-git-tag-version`, `cargo set-version`, a `just version` recipe, a script) rather than hand-editing, so lockfiles and derived files stay in step. Hand-edit only when no tool exists.

## While working

Every change a user, integrator or player can notice adds one line under `## [Unreleased]` in `CHANGELOG.md` ([Keep a Changelog](https://keepachangelog.com) groups: `### Added`, `### Changed`, `### Fixed`, `### Removed`). Internal refactors and test-only changes get no line. No changelog yet? Create one with an empty `## [Unreleased]` heading.

## Which level

| Level | When |
| --- | --- |
| `major` | Someone must change something to keep working: a config key, public API, CLI flag, env var, file format or save format removed, renamed or made stricter. |
| `minor` | New capability, backwards compatible: a new option, export, flag, feature. |
| `patch` / `fix` | Bug fixes, wording, styling, performance, dependency bumps with no visible change. |

- While the version is `0.x`, breaking changes bump `minor` (the semver 0.x rule); say so in the changelog entry. `1.0.0` is the first stable public release.
- When unsure between two levels, take the higher one and tell the user why.
- Unclear what the change deserves? Ask `major` / `minor` / `patch` / `no bump`, recommended first. Do not infer from file paths alone.

## Bump

1. The project's verify gate passes (`afe-verify`).
2. `## [Unreleased]` lists the changes.
3. Bump the manifest with the project's tool and read the new version back.
4. Release the changelog notes: `bash scripts/changelog-release.sh <new-version> [CHANGELOG.md]` (this skill's script). It refuses when the heading is missing or empty or when the version already has a section; it renames Unreleased to `## [X.Y.Z] - YYYY-MM-DD` and adds a fresh empty `## [Unreleased]` above. `scripts/changelog-release.test.sh` is its self-check.
5. Print `old -> new` and stop. Review the diff (`git diff`: the manifest, lockfile, `CHANGELOG.md`).

Commit and tag are separate steps (`afe-commit`, `afe-release`): the bump never commits, tags or pushes. A release commit reads `release: vX.Y.Z (<highlights>)`.

## Gotchas

- Run the bump only when the user asks for a release, a bump or a commit; finishing a task is not that request.
- Tag `vX.Y.Z` must equal the manifest version: a registry reads the manifest, not the tag.
- A version already tagged or published is never reused; bump again.
- Pre-release or build metadata (`1.2.0-rc.1`, `+build`) are valid for the script; ordinary releases use plain `X.Y.Z`.
- Monorepos: bump the one package that changed, unless the repo versions everything together.
