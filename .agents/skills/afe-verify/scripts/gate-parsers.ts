#!/usr/bin/env node
// What failed in a test runner's log, and the command that reruns exactly that. The log is read, never the runner: a
// project that wants another runner gives `retry.command` alone (the whole command, run as it is).
// Each parser also counts the failures the log's own summary reports: a rerun that would not cover them all is refused.

export const PARSERS = ['vitest', 'playwright', 'pytest'] as const;
export type Parser = (typeof PARSERS)[number];

export interface Failures {
	/** Failed test files (vitest, playwright) or test ids (pytest), sorted, once each. */
	files: string[];
	/** Playwright: the [file, title] of each failed test, sorted. */
	titles: [string, string][];
	/** How many failures the log's summary counts. */
	expected: number;
	/** How many failures were found in the log; a retry is only sound when it equals `expected`. */
	found: number;
}

const ANSI = new RegExp(`${String.fromCharCode(27)}\\[[0-9;]*m`, 'g');
const plain = (log: string) => log.replace(ANSI, '');
const unique = (items: string[]) => [...new Set(items)].sort();

function vitest(lines: string[]): Failures {
	const files = unique(
		lines.flatMap((l) => /^ FAIL +(?:\|[^|]*\| )?([^ >]+\.[a-z]+)(?: >.*)?$/.exec(l)?.[1] ?? [])
	);
	const counted = lines.flatMap((l) => /^ *Test Files +(\d+) failed/.exec(l)?.[1] ?? []);
	return { files, titles: [], expected: Number(counted[0] ?? 0), found: files.length };
}

function playwright(lines: string[]): Failures {
	const rows = lines.flatMap((l) => {
		const m = /^ +\[[a-z0-9]+\] › ([^:]+):\d+:\d+ › (.*[^ ]) *$/.exec(l);
		return m ? [`${m[1]}\t${m[2]}`] : [];
	});
	const titles = unique(rows).map((r) => r.split('\t') as [string, string]);
	const expected = lines.reduce((sum, l) => sum + Number(/^ +(\d+) (?:failed|flaky)$/.exec(l)?.[1] ?? 0), 0);
	return { files: unique(titles.map(([file]) => file)), titles, expected, found: titles.length };
}

function pytest(lines: string[]): Failures {
	const files = unique(lines.flatMap((l) => /^(?:FAILED|ERROR) (\S+)(?: - .*)?$/.exec(l)?.[1] ?? []));
	const summary = lines.filter((l) => /^=+ .* =+$/.test(l)).at(-1) ?? '';
	const expected = [...summary.matchAll(/(\d+) (?:failed|errors?)\b/g)].reduce((sum, m) => sum + Number(m[1]), 0);
	return { files, titles: [], expected, found: files.length };
}

export function parseFailures(parser: Parser, log: string): Failures {
	const lines = plain(log).split('\n');
	return { vitest, playwright, pytest }[parser](lines);
}

const escapeRegex = (s: string) => s.replace(/[\][\\.*^$(){}?+|/]/g, '\\$&');

/** The retry command: the project's `command` plus what to rerun. */
export function retryArgv(parser: Parser, command: string[], failures: Failures): string[] {
	if (parser === 'playwright')
		return [...command, ...failures.files, '-g', failures.titles.map(([, t]) => escapeRegex(t)).join('|'), '--retries=0'];
	return [...command, ...failures.files];
}
