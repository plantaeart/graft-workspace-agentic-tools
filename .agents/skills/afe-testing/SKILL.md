---
name: afe-testing
description: Use when writing, changing or fixing tests, or building a feature or bug fix test-first. Red-green workflow in vertical slices, where each kind of test lives, tests through public seams, mocks only at system boundaries (ports), deterministic async and isolated disk state, scripted fakes for external processes, e2e pitfalls.
license: MIT
---

# Testing

## Workflow (required)

1. **Pick the seam.** The public interface where you can see behavior without reaching inside (a function's return, an HTTP route, a CLI output, a rendered page). Name it before writing the test; if the user must approve where effort goes, confirm the seams first.
2. **Red.** Write one failing test. Run it and see it fail *for the reason you expect*, not a syntax or import error.
3. **Green.** Write the minimum code that passes. No speculative features.
4. **Repeat** one slice at a time (one seam, one test, one implementation per cycle). Do not write all tests first, then all code: bulk tests check the *imagined* shape of things.
5. Run the wider suite, then the verify gate (`afe-verify`). Refactor afterwards, not inside the loop. With spec test codes, `afe-test-ledger` says which tests still need a run.

A bug fix starts with a test that reproduces it, **and you confirm it goes red without the fix** (revert the source change, watch it fail, restore). A test that never went red proves nothing.

Never write the implementation first and back-fill a test. If the project uses spec or test codes (a code in the test title that traces it to a requirement), copy the code from the spec; never invent or reuse one.

## What a good test is

Behavior a user or caller can see, through the public interface. It reads like a specification (`"refuses a 13th item"`, not `"testAdd"`), survives refactors, has one behavior per test.

| Anti-pattern | Tell | Instead |
| --- | --- | --- |
| Implementation-coupled | mocks your own collaborators, tests private methods, asserts call counts or order, verifies through the database instead of the interface | assert the observable result; break the test only when behavior changes |
| Tautological | expected value recomputed the way the code does it (`expect(add(a,b)).toBe(a+b)`) | an independent literal, a worked example, the spec |
| Wiring / wording tests | asserts config copies, labels, constants against themselves | skip them |
| Bare no-throw / `length > 0` | passes for any implementation | assert the value |

Negative assertions pin bug fixes (`expect(out).not.toContain("secret")`). Prefer `toContain` for assembled strings, exact equality for a whole-value contract.

## Where tests live

Follow the project's layout; if there is none, use this split and say so:

| Kind | Proves | Cost |
| --- | --- | --- |
| unit | a function or module alone, no network, no host | milliseconds |
| integration | several modules, real storage in a temp dir, a subprocess | seconds |
| component | one UI component rendered with props | seconds |
| e2e | the built app as a user drives it | slowest, fewest |

Put each test next to its kind's convention (`*.test.*` beside the code, or `tests/unit`, `tests/e2e`). One file per unit under test. Pure logic with a branch or a loop gets a unit test; a port or adapter gets one with a stub; user flows go to e2e.

## Mocks: only at system boundaries

Mock what you do not control: external APIs, the clock, randomness, the network, sometimes the file system or the database (prefer a real throwaway one). Never mock your own classes or internal collaborators.

- Make boundaries injectable: pass the dependency in (a port, an interface, a function parameter) instead of constructing it inside. A hand-written class implementing the port beats a mocking library: small, typed, readable.
- Prefer SDK-style ports (`getUser`, `createOrder`) over one generic `fetch(endpoint, opts)`: each stub returns one shape, with no conditionals in test setup.
- A port that must report failure returns a value (`{ ok: false }`); a throw is a bug in the port.
- Count calls and queue answers in a UI/port stub only to assert *how many times a user was asked*, not to mirror implementation.

## Deterministic and isolated

- **Await the signal, never a timer.** `sleep(10)` makes a test slow and flaky. Wait for the real event, a deferred promise (`Promise.withResolvers`, a channel, a future), or poll an assertion with a timeout as a deadlock guard.
- **Never touch the real home or the real data**: temp dirs per test (`mkdtemp`), an explicit `HOME`/data-dir override for any subprocess, cleanup in `afterEach`, a global sweep for crashed runs. Pass `home` or the data dir as a parameter instead of reading it ambiently.
- **Fix the clock and randomness**; no test depends on the day, the machine, locale or the order of other tests.
- **Own your data.** A test makes the records it needs with unique names; shared servers keep what earlier tests made. One failed test can leave data that breaks later ones: read the first failure.
- Use the project's enums and constants, not raw strings, unless the test is deliberately off-type (persisted old data): then cast and comment why.
- Typecheck and lint are part of the test: most runners do not typecheck, so a signature mismatch passes at runtime and breaks the build.

## Scripted fakes for external processes

For an agent, a server, a CLI or a docker/kubectl-like tool you do not want to run for real, write a small fixture that behaves like it from keywords or flags in the input, started as a real subprocess. Keep its keyword table next to it and in sync. Pitfall: **any input containing a keyword triggers it** (`"before crash"` crashes), so choose neutral words in unrelated tests. Capture the real shapes once (a recorded probe) and have the fake send exactly those.

## Browser / e2e pitfalls

- Strict locators: a text or role name matches as a substring (`'Send'` also matches `"Sends a greeting"`). Scope to a region or use an exact match.
- Wait for state (`expect(...).toBeVisible()`), not time (`waitForTimeout`).
- Never start an `evaluate` that waits for an event without awaiting a setup step first: the action can fire before the listener exists. Store the result on `window`, act, then poll it.
- A disabled control (Send during a running turn) does nothing: wait for the previous state first.
- An id that reaches the URL a moment later: wait for the URL before reloading or reading it.
- Hidden background work (titles, summaries) takes much longer on a loaded machine: give that wait its own timeout.
- Rerun only failed tests while fixing; the full suite once at the end.

## Do not

- Delete a test to make a suite green. If it encodes wrong behavior, fix the behavior and say so; change an assertion only when the requirement changed.
- Use real timers to make async pass, or write outside a temp dir.
- Add tests for wiring, echoes, source text, incidental defaults, tautologies or bare not-throw.
