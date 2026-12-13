# Spec file shape (use only when the project has no template of its own)

Suggested location: `specs/<area>/S-<AREA>-NNN.md` plus a generated or hand-kept `specs/INDEX.md` (one row per spec: code, title, status, summary).

```md
---
code: S-CHAT-001
title: A chat loads at most 12 plugins           # 80 characters at most
type: CHAT                                       # equals the AREA in the code
status: draft                                    # draft | approved | implemented | deprecated | removed
summary: One line, 140 characters at most.
risk: high                                       # optional: critical | high (omit = normal)
refs:                                            # code and docs described; paths must exist
  - docs/chats.md
related:                                         # other spec codes
  - S-PLUGIN-003
tests:                                           # exactly the codes named in Acceptance
  - T-UNIT-021
---

## Intent

Why this capability exists, in a few lines.

## Rules

- R1 When a user adds a 13th plugin, the system shall refuse it with the `plugins.max` error.

## Invariants

- I1 No plugin hosts a chat.

## Acceptance

- A1 (R1, I1) Given 12 loaded plugins, When a 13th is added, Then the add is refused and the 12 stay loaded. [T-UNIT-021]

## Decisions

- D1 The limit is 12. Why: more makes the context window unusable.

## Out of scope

- Reordering plugins.
```

Removed spec (tombstone) keeps only the frontmatter: `status: removed`, `reason: ...`, `replaced_by: S-...`.

Validator expectations worth enforcing (by script or by review): unique codes; every rule and invariant covered by an Acceptance item; every item names a test; `tests:` equals the codes named; every `implemented` spec's test codes exist as test titles; no placeholder text outside drafts; no `related` to a removed spec.
