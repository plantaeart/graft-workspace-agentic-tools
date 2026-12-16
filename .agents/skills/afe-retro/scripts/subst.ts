#!/usr/bin/env node
// Guarded substitution (skill afe-retro): replaces text in files and FAILS, writing nothing, unless every `find` matches
// exactly `count` times (default 1). It replaces `python3 - <<EOF ... s.replace(...)` edits, whose `replace` does nothing
// when the text is not there and is found only later by the typecheck.
//   node subst.ts plan.json          plan.json: [{ "file": "a.ts", "edits": [{ "find": "x", "replace": "y", "count": 1 }] }]
//   node subst.ts - < plan.json      the plan on stdin
//   node subst.ts --dry plan.json    report only
// An edit may carry "regex": true (find is a pattern, `replace` can use $1) and "all": true (any number of matches, at least one).
import { readFileSync, writeFileSync } from 'node:fs';

type Edit = { find: string; replace: string; count?: number; regex?: boolean; all?: boolean };
type Plan = { file: string; edits: Edit[] }[];

const args = process.argv.slice(2);
const dry = args.includes('--dry');
const source = args.find((a) => a !== '--dry');
if (!source) {
	console.error('usage: node subst.ts [--dry] <plan.json | ->');
	process.exit(2);
}
const plan: Plan = JSON.parse(readFileSync(source === '-' ? 0 : source, 'utf8'));
const results: { file: string; text: string }[] = [];
let failed = false;
for (const { file, edits } of plan) {
	let text = readFileSync(file, 'utf8');
	edits.forEach((edit, i) => {
		const pattern = edit.regex ? new RegExp(edit.find, 'g') : undefined;
		const found = pattern ? [...text.matchAll(pattern)].length : text.split(edit.find).length - 1;
		const want = edit.count ?? 1;
		const ok = edit.all ? found >= 1 : found === want;
		console.log(
			`${ok ? 'ok  ' : 'FAIL'} ${file} #${i + 1}: ${found} match(es), wanted ${edit.all ? 'at least 1' : want}`
		);
		if (!ok) return void (failed = true);
		text = pattern
			? text.replace(pattern, edit.replace)
			: text.replaceAll(edit.find, () => edit.replace);
	});
	results.push({ file, text });
}
if (failed) {
	console.error('nothing written: fix the failing edits');
	process.exit(1);
}
if (!dry) for (const r of results) writeFileSync(r.file, r.text);
console.log(dry ? 'dry run: nothing written' : `wrote ${results.length} file(s)`);
