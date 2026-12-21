# Rules for a project's AGENTS.md

A starting list of working rules, taken from projects where an agent does most of the coding. Copy the ones the owner wants into the project's `AGENTS.md`, reword them in the project's terms, and drop the rest. Rules that the owner has not chosen are suggestions, never policy.

## Order of work

- **Analysis, grill, plan, approval, then code.** Read the code and find the cause first. Ask the owner about what is still open (the question tool, a batch of questions with 2-5 options each, the recommended one first). Write the plan down. No edit, no commit before the owner approved it. Smaller or "lite" modes do not skip this gate.
- **Spec first, when the project has specs** (skill `afe-spec`): a behavior change starts with its spec; show it in full and stop until the owner accepts it; tests and code come after.
- **Test first**: the failing test, seen failing for the expected reason, then the code (skill `afe-testing`).
- **A todo list** for any work of three steps or more; each task is marked done the turn it finishes, and a phase is done only when its checks are green.

## Handing over

- When work or a review is done: summarize, report the checks that ran and their results (skill `afe-verify`), name the risks, stop.
- **Never commit, tag, push or open a PR unprompted**, not even to offer it. On the owner's request, follow `afe-commit` (one question per step, the exact command shown first).
- No version bump, release or changelog line unless the owner asked or the change is user-visible and the project keeps a changelog (`afe-version`).

## Code

- No raw domain strings or numbers: put them in the project's enums and constants. No untyped escape hatches (`any`); parse data that comes from outside (files, requests, other programs) at the boundary.
- No raw UI text: every visible string is a key in the message catalogue, with every locale the project ships.
- Skills, docs and comments never name the version of a tool or dependency; say what was observed and how to re-check it.
- Fix the cause, never the test; never delete or weaken an assertion to get green.

## Skills

- Installed skills are read-only copies: a fix goes to the repository they come from, then the project updates them (`afe-sanctuary-skill-maintain`).
- Start a session with the project snapshot (`afe-get-context`) instead of guessing commands.
