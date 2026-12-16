#!/usr/bin/env python3
# Session retrospective metrics (skill afe-retro). Needs an agent whose eval tool (Python) exposes the session history API
# as the global `archive` (oh-my-pi does). Load it there and call `await retro_metrics()`:
#   %load "<path to this file>"
#   row = await retro_metrics()            # the newest session of the current project
#   row = await retro_metrics("01a23ce0")  # any id prefix
# It reads the transcript only through `archive` (never the .jsonl), prints a fixed report and ends with one
# `LEDGER_ROW {...}` line that `node ledger.ts add` takes. Everything it measures is a cost the next session can cut.
import collections
import json
import re
from datetime import datetime

# Bash command categories, first match wins. Keep the names stable: the ledger compares sessions by them.
_BASH_RULES = [
    # Runs first: a command that tests and also reads a file is a run.
    ("verify", r"\b(verify|check-all|ci)\b|\bmake (check|ci)\b"),
    ("e2e", r"e2e|playwright|cypress"),
    ("unit-tests", r"vitest|jest|pytest|cargo test|go test|npm (run )?test|bun test|node --test"),
    ("typecheck", r"typecheck|svelte-check|\btsc\b|mypy|pyright"),
    ("lint", r"eslint|oxlint|ruff|clippy|shellcheck|\blint\b"),
    ("edit-by-script", r"python3? +- *<<|python3? +-c|\bsed -i\b|\bperl -p?i"),
    ("read-by-bash", r"(^|[;&|] *)(cat|head|tail|sed -n|less|nl) "),
    ("search-by-bash", r"(^|[;&|] *)(grep|rg|find|ls) "),
    ("git", r"(^|[;&|] *)git "),
]
_WAIT_GAP_S = 60
_LONG_GAP_S = 300


def _cmd(call):
    args = call["args"]
    return (args.get("command") if isinstance(args, dict) else str(args)) or ""


def _time(call):
    return datetime.fromisoformat(call["at"].replace("Z", "+00:00"))


def _bash_kind(command):
    for name, pattern in _BASH_RULES:
        if re.search(pattern, command):
            return name
    return "other"


def _read_targets(call):
    """Project files a call read, from `read` paths and from cat/sed/head/tail arguments."""
    args = call["args"]
    if call["tool"] == "read" and isinstance(args, dict):
        return [str(args.get("path", "")).split(":")[0]]
    if call["tool"] == "bash":
        return re.findall(
            r"(?:sed -n [\d,p]+|cat|head -\d+|tail -\d+)\s+([\w.][\w./\[\]@-]*/[\w./\[\]@-]+)",
            _cmd(call),
        )
    return []


async def retro_metrics(session=None, project=None, rework=None, quiet=False):
    """Print the retrospective report of one session and return its ledger row (a dict).

    `rework`: a number you judge yourself (how many times a decision or design was redone); it is the one field a
    script cannot see. Leave None when unknown.
    """
    # `archive` is the eval kernel's history API: a global of the kernel this file is %load-ed into.
    archive = globals()["archive"]
    rows = await archive.sessions(project=project, limit=20, silent=True)
    if not rows:
        raise RuntimeError("no session found")
    info = next((r for r in rows if session and r["id"].startswith(session)), None) if session else rows[0]
    if info is None:
        raise RuntimeError(f"session {session} not in the newest 20")
    sid = info["id"]
    calls = await archive.calls(project=project, since=info["created"], limit=10000, silent=True)
    calls = [c for c in calls if sid[:13] in str(c["session"])]
    calls.sort(key=lambda c: c["at"])
    if not calls:
        raise RuntimeError("the session has no tool calls in the archive")
    users = await archive.messages(sid, kinds=["user"], limit=500, silent=True)
    user_rows = [u for u in users if isinstance(u, dict)] if isinstance(users, list) else []

    # Time: where the wall clock went.
    gaps = [
        ((_time(b) - _time(a)).total_seconds(), a, b)
        for a, b in zip(calls, calls[1:])
    ]
    wall = (_time(calls[-1]) - _time(calls[0])).total_seconds()
    idle = sum(g for g, _, _ in gaps if g > _WAIT_GAP_S)
    long_gaps = [x for x in gaps if x[0] > _LONG_GAP_S]

    # Output size: the proxy for tokens read (4 characters is about 1 token).
    by_tool = collections.defaultdict(lambda: [0, 0, 0])
    for c in calls:
        row = by_tool[c["tool"]]
        row[0] += 1
        row[1] += 1 if c["isError"] else 0
        row[2] += c["resultChars"] or 0
    out_chars = sum(v[2] for v in by_tool.values())

    bash_calls = [c for c in calls if c["tool"] == "bash"]
    kinds = collections.defaultdict(lambda: [0, 0])
    for c in bash_calls:
        k = kinds[_bash_kind(_cmd(c))]
        k[0] += 1
        k[1] += c["resultChars"] or 0

    reads = collections.Counter()
    for c in calls:
        for target in _read_targets(c):
            reads[target] += 1
    dup_reads = sum(n - 1 for n in reads.values() if n > 1)

    waits = [c for c in calls if c["tool"] == "wait"]
    wait_noise = sum(1 for c in waits if re.search(r"No job finished|Still Running|Nothing to wait", c["result"] or ""))
    tests = sum(kinds[k][0] for k in ("unit-tests", "e2e", "verify", "typecheck", "lint"))
    edit_errors = by_tool["edit"][1] if "edit" in by_tool else 0
    subagents = sum(1 for c in calls if c["tool"] == "task")

    row = {
        "session": sid[:13],
        "date": info["created"][:10],
        "title": (info["title"] or "")[:60],
        "wall_min": round(wall / 60),
        "idle_pct": round(100 * idle / wall) if wall else 0,
        "out_kchars": round(out_chars / 1000),
        "bash_read_pct": round(100 * kinds["read-by-bash"][1] / out_chars) if out_chars else 0,
        "dup_reads": dup_reads,
        "edit_scripts": kinds["edit-by-script"][0],
        "edit_errors": edit_errors,
        "waits": len(waits),
        "wait_noise": wait_noise,
        "test_runs": tests,
        "subagents": subagents,
        "interjections": len(user_rows),
        "rework": rework,
    }
    if not quiet:
        print(f"# Session {sid[:13]}  {info['title']}")
        print(f"wall {row['wall_min']} min, idle {row['idle_pct']}% (gaps over {_WAIT_GAP_S}s), {len(calls)} calls, "
              f"{row['out_kchars']}K chars of tool output (about {round(out_chars / 4000)}K tokens)\n")
        print("## Tools (calls, errors, output chars)")
        for name, (n, e, ch) in sorted(by_tool.items(), key=lambda kv: -kv[1][2]):
            print(f"  {name:10} {n:5} {e:4} {ch:8}")
        print("\n## Bash by kind (calls, output chars)")
        for name, (n, ch) in sorted(kinds.items(), key=lambda kv: -kv[1][1]):
            print(f"  {name:15} {n:4} {ch:8}")
        print(f"\n## Longest gaps over {_LONG_GAP_S}s (what ran before them)")
        for g, a, b in sorted(long_gaps, key=lambda x: -x[0])[:8]:
            what = _cmd(a)[:70].replace("\n", " ") if a["tool"] == "bash" else str(a["args"])[:70]
            print(f"  {g / 60:5.1f} min after {a['tool']}: {what}")
        print(f"\n## Files read more than once ({dup_reads} extra reads, {len(reads)} distinct files)")
        for path, n in reads.most_common(8):
            if n > 1:
                print(f"  {n:3} {path}")
        print(f"\n## Waiting: {len(waits)} wait calls, {wait_noise} returned nothing new")
        print(f"## Edits by script: {row['edit_scripts']} (tool edits that failed: {edit_errors})")
        print(f"## Biggest bash outputs")
        for c in sorted(bash_calls, key=lambda c: -(c["resultChars"] or 0))[:6]:
            print(f"  {c['resultChars']:6} {_cmd(c)[:90]!r}")
        print(f"\n## User messages ({len(user_rows)}): the later ones are where requirements arrived")
        for u in user_rows[-12:]:
            print(f"  {u['at'][11:16]} {u['text'][:100]!r}")
    print("\nLEDGER_ROW " + json.dumps(row))
    return row
