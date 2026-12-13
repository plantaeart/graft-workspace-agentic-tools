---
name: afe-spec
description: Spec-first development method. Write or update the spec, get the user to validate it, then write tests carrying the spec codes, then the code; the spec changes in the same change as the behavior. Use when adding a feature, refactoring or fixing a bug, and whenever a spec, spec code, test code or specs folder is involved.
license: MIT
---

# Spec-first development

The spec is the source of truth for what the software does; tests and code follow it, never the other way round. One gate runs through every flow: **the spec changes first, the user validates it, only then tests and code.**

## Find the project's convention first

Before writing anything, look for how this project already specifies behavior: a `specs/`, `docs/specs/`, `rfcs/` or `requirements/` folder, an index file, a template, a checker command, a numbering scheme, rules in AGENTS.md / README / CONTRIBUTING. Use them (template, code format, folder, validator). Only when nothing exists, use `references/spec-template.md` and ask the user where specs should live.

Read the index (or search for the nouns of the change) and the specs the change touches **before** analysis: it replaces re-reading code to learn what exists.

## What a spec is

One capability, 3 to 10 rules, one file with a stable code (e.g. `S-<AREA>-012`). Sections in a fixed order:

- **Intent**: why it exists, a few lines.
- **Rules** (`R1`...): one testable sentence each, `When <trigger>, the system shall <observable result>` or `If <condition>, the system shall <refusal or fallback>`. Observable by a user or caller (status code, message key, state, file), never by reading the code. No implementation detail unless it is the contract (a path, a key, a status code).
- **Invariants** (`I1`...): what must never happen. Each still needs a scenario that tries to break it.
- **Acceptance** (`A1`...): `Given ..., When ..., Then ...`, naming the rules it covers in `( )` and the tests that prove it in `[ ]`. Every rule and invariant is covered; every item names at least one test.
- **Decisions** (`D1`...): choice and why, so nobody undoes it by accident.
- **Out of scope**: what is deliberately not covered.

A spec holds only what is decided. Unknown or disputed behavior is a question to the user while the spec is a draft (see the `grilling` skill if available), or it is left out and named in the hand-over; never written as a guess.

Frontmatter: code, title, type/area, status, one-line summary, `refs` (code and docs the spec describes; paths must exist), `related` (other spec codes), `tests` (exactly the codes named in Acceptance), optional `risk` (`critical` for security, data loss, trust boundaries; `high` for core flows).

## Status

`draft` (being written, placeholders allowed) -> `approved` (user agreed; tests may still be planned) -> `implemented` (code and tests exist, every named test found) -> `deprecated` -> `removed` (a tombstone: the code stays taken, the reason is kept, tests and refs are gone). A spec whose behavior changes goes back to `approved` until its tests match again. Never reuse a code.

## Test codes

A test carries the code of what it proves at the start of its name: `it('T-UNIT-014 refuses a 13th item', ...)`. A code is defined once; a test code is named by a spec (no orphan codes); tests without a code are fine, they are just not on the map. Reserve codes before approval, take consecutive numbers per kind, write them down. Follow the project's code format if it has one.

## The three flows

| Work | Spec step | The user validates |
| --- | --- | --- |
| Feature | new spec, or new rules in the spec of the capability it extends | rules, invariants, acceptance |
| Refactor | only `refs`, `related`, `Decisions` follow the code; rules, invariants, acceptance stay word for word | "no behavior change" plus the spec diff |
| Bug | add the rule or acceptance (and invariant) for the case that broke, even if the spec was silent | the new rule is the intended behavior, not the bug |

Steps (all flows):

1. Read the index, then the specs the change touches (use the project's impact/lookup command if there is one, otherwise search `refs` for the changed paths).
2. Analysis and grilling: settle facts yourself; ask the user only decisions.
3. Spec step from the table, with the **planned test codes** already in it.
4. **STOP.** Show the user the spec in full (rules and acceptance, not a summary) and end your turn of work: no test, no code, no edit outside the specs, no subagent until the user explicitly accepts it. Approval of an earlier plan ("go ahead") is not approval of the spec as written. If the user asks for changes: edit, show again, stop again.
5. Mark `approved`. Write each planned test with its code, run it red for the expected reason, implement, run it green.
6. Mark `implemented` (run the project's spec check if it has one), regenerate any index, run the project's verification.

**Refactor details**: the tagged tests must stay green and **unedited**; needing to change a test body means behavior changed, so switch flow. New tests only for an edge the refactor newly exposes, with its own code and acceptance item.

**Bug details**: the regression test comes first, carries its code, and fails for the bug's reason (not a typo or a missing import). Then the fix at the root cause, then green. No fix without that red test.

**Update**: a behavior change of an existing capability is a feature flow on its spec. A rule removed takes its acceptance items and tests with it; keep no dead codes.

**Remove a capability**: tombstone the spec with a reason (and the replacing code), delete its tests, fix every `related` that names it, regenerate indexes.

**Spec an existing area (no spec yet)**: read code, docs and tests, write what the software really does, tag the tests that prove it; mark `implemented` only if every named test exists.

## Fast loop

- Run the project's spec check after **each** spec edit, not once at the end (over-long summary, reused test code, ref to a file not created yet all fail late).
- List a file in `refs` only once it exists; new files belong in the plan.
- Do not name versions of tools or dependencies in a spec; describe limits by behavior.
- Regenerate generated indexes after every change; never hand-edit them.

## Never

- Change behavior without changing its spec in the same change; mark a spec `implemented` on a guess.
- Reuse a spec or test code, or put a test code in a title that no spec names.
- Write code or tests before the user accepted the spec.
