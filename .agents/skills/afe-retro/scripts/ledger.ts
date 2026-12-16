#!/usr/bin/env node
// The retrospective ledger (skill afe-retro): one row per session and the list of improvements, kept in `.retro/`
// (git-ignored: a working file of this checkout, not project history). Run: node ledger.ts <command>
// Set RETRO_DIR to keep the ledger elsewhere.
//   add '<json>' | add -        append a session row (the `LEDGER_ROW` line of metrics.py, or a row you fill by hand)
//   trend [n]                   the last n rows (default 6) with the change from the row before
//   act add "<title>" --metric <key> --want down|up [--note "<why>"]
//   act set <A-NNN> applied|rejected|proposed [--session <id>]
//   actions [all]               the open actions (all: every one)
//   verify                      for each applied action: did its metric move over the sessions after it
//   report <slug>               create .retro/reports/<date>-<slug>.md from a template and print its path
//   clean                       delete the reports (the ledger and the actions stay)
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const DIR = join(process.env.RETRO_DIR ?? '.retro');
const LEDGER = join(DIR, 'LEDGER.md');
const ACTIONS = join(DIR, 'ACTIONS.md');
const REPORTS = join(DIR, 'reports');
const COLUMNS = [
	'session',
	'date',
	'title',
	'wall_min',
	'idle_pct',
	'out_kchars',
	'bash_read_pct',
	'dup_reads',
	'edit_scripts',
	'edit_errors',
	'waits',
	'wait_noise',
	'test_runs',
	'subagents',
	'interjections',
	'rework'
] as const;
type Row = Record<(typeof COLUMNS)[number], string | number | null>;
type Action = {
	id: string;
	title: string;
	status: 'proposed' | 'applied' | 'rejected';
	metric: string;
	want: 'down' | 'up';
	session: string;
	note: string;
};

const fail = (message: string): never => {
	console.error(message);
	process.exit(2);
};
const flag = (args: string[], name: string): string | undefined => {
	const at = args.indexOf(`--${name}`);
	return at >= 0 ? args[at + 1] : undefined;
};
const cell = (v: unknown) =>
	String(v ?? '')
		.replaceAll('|', '/')
		.replaceAll('\n', ' ');

function readRows(): Row[] {
	if (!existsSync(LEDGER)) return [];
	return readFileSync(LEDGER, 'utf8')
		.split('\n')
		.filter((l) => l.startsWith('|') && !l.startsWith('| session') && !l.startsWith('| ---'))
		.map((l) => {
			const cells = l
				.split('|')
				.slice(1, -1)
				.map((c) => c.trim());
			return Object.fromEntries(COLUMNS.map((c, i) => [c, cells[i] ?? ''])) as Row;
		});
}
function writeRows(rows: Row[]) {
	mkdirSync(DIR, { recursive: true });
	const head = `| ${COLUMNS.join(' | ')} |\n| ${COLUMNS.map(() => '---').join(' | ')} |`;
	const body = rows.map((r) => `| ${COLUMNS.map((c) => cell(r[c])).join(' | ')} |`).join('\n');
	writeFileSync(
		LEDGER,
		`# Session ledger\n\nOne row per session (skill afe-retro). Lower is better for every column but subagents.\n\n${head}\n${body}\n`
	);
}
function readActions(): Action[] {
	if (!existsSync(ACTIONS)) return [];
	return readFileSync(ACTIONS, 'utf8')
		.split('\n')
		.flatMap((l) => {
			const m =
				/^- (A-\d+) \[(proposed|applied|rejected)\] (.*?) \| metric: (\w+) (down|up) \| session: (\S*) \| (.*)$/.exec(
					l
				);
			return m
				? [
						{
							id: m[1],
							status: m[2],
							title: m[3],
							metric: m[4],
							want: m[5],
							session: m[6],
							note: m[7]
						} as Action
					]
				: [];
		});
}
function writeActions(list: Action[]) {
	mkdirSync(DIR, { recursive: true });
	const lines = list.map(
		(a) =>
			`- ${a.id} [${a.status}] ${a.title} | metric: ${a.metric} ${a.want} | session: ${a.session || '-'} | ${a.note}`
	);
	writeFileSync(
		ACTIONS,
		`# Improvement actions\n\nStatus: proposed, applied (with the session that applied it), rejected. \`node ledger.ts verify\` checks the applied ones.\n\n${lines.join('\n')}\n`
	);
}
const num = (v: unknown) => (v === '' || v === null || v === undefined ? NaN : Number(v));

const [command, ...args] = process.argv.slice(2);
if (command === 'add') {
	const raw = args[0] === '-' ? readFileSync(0, 'utf8') : args[0];
	if (!raw) fail('add needs the JSON row (or - for stdin)');
	let row: Row;
	try {
		row = JSON.parse(raw.replace(/^LEDGER_ROW\s+/, ''));
	} catch (error) {
		fail(`the row is not JSON: ${String(error)}`);
		throw error;
	}
	for (const c of COLUMNS) if (!(c in row)) fail(`the row lacks "${c}"`);
	const rows = readRows().filter((r) => r.session !== row.session);
	rows.push(row);
	writeRows(rows);
	console.log(`ledger: ${rows.length} sessions`);
} else if (command === 'trend') {
	const n = Number(args[0] ?? 6);
	const rows = readRows().slice(-n);
	const keys = COLUMNS.filter((c) => !['session', 'date', 'title', 'subagents'].includes(c));
	console.log(['session', ...keys].join('\t'));
	rows.forEach((r, i) => {
		const before = rows[i - 1];
		console.log(
			[
				r.session,
				...keys.map((k) => {
					const d = before ? num(r[k]) - num(before[k]) : NaN;
					return `${r[k]}${Number.isFinite(d) && d !== 0 ? ` (${d > 0 ? '+' : ''}${d})` : ''}`;
				})
			].join('\t')
		);
	});
} else if (command === 'act') {
	const [sub, ...rest] = args;
	const list = readActions();
	if (sub === 'add') {
		const title = rest[0] ?? fail('act add needs a title');
		const metric = flag(rest, 'metric') ?? fail('--metric <ledger column> is required');
		if (!(COLUMNS as readonly string[]).includes(metric))
			fail(`unknown metric ${metric}; columns: ${COLUMNS.join(', ')}`);
		const want = (flag(rest, 'want') ?? 'down') as 'down' | 'up';
		const id = `A-${String(list.length + 1).padStart(3, '0')}`;
		list.push({
			id,
			title,
			status: 'proposed',
			metric,
			want,
			session: '',
			note: flag(rest, 'note') ?? ''
		});
		writeActions(list);
		console.log(id);
	} else if (sub === 'set') {
		const action = list.find((a) => a.id === rest[0]) ?? fail(`no action ${rest[0]}`);
		const status = rest[1] as Action['status'];
		if (!['proposed', 'applied', 'rejected'].includes(status))
			fail('status: proposed | applied | rejected');
		action.status = status;
		if (status === 'applied')
			action.session = flag(rest, 'session') ?? String(readRows().at(-1)?.session ?? '');
		writeActions(list);
		console.log(`${action.id} ${status}`);
	} else fail('act add | act set');
} else if (command === 'actions') {
	const all = args[0] === 'all';
	for (const a of readActions())
		if (all || a.status === 'proposed')
			console.log(`${a.id} [${a.status}] ${a.title}  (${a.metric} ${a.want})`);
} else if (command === 'verify') {
	const rows = readRows();
	const applied = readActions().filter((a) => a.status === 'applied');
	if (!applied.length) console.log('no applied action to verify');
	for (const a of applied) {
		const at = rows.findIndex((r) => r.session === a.session);
		const before = rows
			.slice(Math.max(0, at - 2), at + 1)
			// `act add` checked that the metric is a ledger column.
			.map((r) => num(r[a.metric as keyof Row]))
			.filter(Number.isFinite);
		const after = rows
			.slice(at + 1)
			.map((r) => num(r[a.metric as keyof Row]))
			.filter(Number.isFinite);
		if (!after.length) {
			console.log(`${a.id} ${a.title}: no session after it yet`);
			continue;
		}
		const mean = (xs: number[]) => xs.reduce((s, x) => s + x, 0) / xs.length;
		const b = mean(before);
		const f = mean(after);
		const better = a.want === 'down' ? f < b : f > b;
		console.log(
			`${a.id} ${a.title}: ${a.metric} ${b.toFixed(1)} -> ${f.toFixed(1)} over ${after.length} session(s): ${better ? 'MOVED' : 'DID NOT MOVE'}`
		);
	}
} else if (command === 'report') {
	const slug = args[0] ?? fail('report needs a slug');
	mkdirSync(REPORTS, { recursive: true });
	const file = join(REPORTS, `${new Date().toISOString().slice(0, 10)}-${slug}.md`);
	if (!existsSync(file))
		writeFileSync(
			file,
			`# Retro ${slug}\n\n## Numbers\n\n(paste the metrics report, or the numbers you measured)\n\n## What was slow\n\n| Class | Evidence | Fix | Kind (guidance not followed / gap / code) |\n| --- | --- | --- | --- |\n\n## Actions\n\n(run: node ledger.ts act add "<title>" --metric <column> --want down)\n`
		);
	console.log(file);
} else if (command === 'clean') {
	if (existsSync(REPORTS))
		for (const f of readdirSync(REPORTS)) rmSync(join(REPORTS, f), { force: true });
	console.log('reports cleaned; ledger and actions kept');
} else {
	console.log(
		readFileSync(import.meta.filename, 'utf8')
			.split('\n')
			.slice(0, 11)
			.join('\n')
	);
	process.exit(command ? 2 : 0);
}
