#!/usr/bin/env node
// Tests of `runners` and `groups`: turning a selection into runner commands, and running them (node --test).
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { after, describe, it } from 'node:test';
import { loadProject } from './spec-core.ts';
import { renderRun, run, runPlan } from './spec-run.ts';
import { selectTests } from './spec-select.ts';
import { main } from './spec.ts';

const runners = (extra: Record<string, unknown> = {}) => ({
	unit: { command: ['node', 'run.mjs', 'unit'], byCode: ['--grep', '{pattern}'] },
	e2e: {
		command: ['node', 'run.mjs', 'e2e'],
		byCode: ['-g', '{pattern}'],
		env: { MODE: 'ci' },
		groups: {
			one: { files: ['e2e/a.e2e.ts'], env: { PROJ: 'one', OTHER: 'two' } },
			two: { rest: true, env: { PROJ: 'two', OTHER: 'one' } }
		}
	},
	...extra
});

const template = (r: object = runners(), kinds?: object) => ({
	specCode: { prefix: 'S', minDigits: 3 },
	types: { CORE: { dir: 'core', description: 'Core.' } },
	statuses: {
		draft: { next: ['approved', 'removed'] },
		approved: { next: ['draft', 'implemented', 'removed'], coverage: true },
		implemented: { next: ['approved', 'removed'], coverage: true, testsExist: true },
		removed: { next: [], tombstone: true }
	},
	testCode: {
		prefix: 'T',
		minDigits: 3,
		kinds: kinds ?? {
			UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts', style: 'title', runner: 'unit' },
			E2E: { description: 'e2e', roots: ['e2e'], suffix: '.e2e.ts', style: 'title', runner: 'e2e' }
		}
	},
	risk: { levels: ['critical', 'high', 'normal'] },
	sections: [
		{ id: 'intent', heading: 'Intent', required: true, kind: 'text' },
		{ id: 'rules', heading: 'Rules', required: true, kind: 'items', prefix: 'R' },
		{ id: 'acceptance', heading: 'Acceptance', required: true, kind: 'items', prefix: 'A' }
	],
	frontmatter: { titleMax: 80, summaryMax: 140 },
	select: { hub: 1 },
	runners: r
});

const UNIT_ONLY = { UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts', style: 'title', runner: 'unit' } };

const dirs: string[] = [];
after(() => dirs.forEach((d) => rmSync(d, { recursive: true, force: true })));
function put(root: string, file: string, text: string): void {
	mkdirSync(dirname(join(root, file)), { recursive: true });
	writeFileSync(join(root, file), text);
}

// The fixture runner is a child process. Groups that wait for each other's marker file prove they ran at the same time;
// that needs a real (short, bounded) wait in the child, fake timers cannot make two processes overlap.
const RUNNER = `
import { appendFileSync, existsSync, writeFileSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';
const [, , name, ...args] = process.argv;
const log = process.env.LOG;
if (log) appendFileSync(log, JSON.stringify({ name, args, env: { PROJ: process.env.PROJ, MODE: process.env.MODE, BUILT: process.env.BUILT } }) + '\\n');
console.log(name + ' ' + args.join(' ') + (process.env.PROJ ? ' PROJ=' + process.env.PROJ : ''));
if (process.env.OTHER) {
  writeFileSync(process.env.SYNC + '/' + process.env.PROJ, '');
  for (let i = 0; i < 50 && !existsSync(process.env.SYNC + '/' + process.env.OTHER); i++) await sleep(100);
  if (!existsSync(process.env.SYNC + '/' + process.env.OTHER)) process.exit(3);
}
if (process.env.FAIL === name) process.exit(1);
`;

/** src/a.test.ts, src/b.test.ts (unit) and e2e/a.e2e.ts, e2e/b.e2e.ts (e2e) with their spec. */
function project(r?: object, kinds?: object): string {
	const root = mkdtempSync(join(tmpdir(), 'afe-run-'));
	dirs.push(root);
	put(root, 'specs/spec-template.json', JSON.stringify(template(r, kinds)));
	put(root, 'run.mjs', RUNNER);
	put(root, 'src/a.test.ts', "it('T-UNIT-001 a', () => 1);\nit('T-UNIT-002 a2', () => 1);\n");
	put(root, 'src/b.test.ts', "it('T-UNIT-003 b', () => 1);\n");
	put(root, 'e2e/a.e2e.ts', "it('T-E2E-001 a', () => 1);\n");
	put(root, 'e2e/b.e2e.ts', "it('T-E2E-002 b', () => 1);\n");
	return root;
}
const planOf = (root: string, paths: string[]) => runPlan(loadProject(root), selectTests(loadProject(root), { paths }));
const all = (root: string) => runPlan(loadProject(root), selectTests(loadProject(root), { paths: [], all: true }));

describe('the commands of a selection', () => {
	it('names the files of a whole-file selection, and the tests of a partial one by a pattern that never matches a longer code', () => {
		const root = project({ unit: runners().unit }, UNIT_ONLY);
		put(root, 'docs/x.md', 'x\n');
		put(root, 'specs/core/S-CORE-001.md', '---\ncode: S-CORE-001\ntitle: "t"\ntype: CORE\nstatus: approved\nsummary: s\nrefs:\n  - docs/x.md\nrelated:\ntests:\n  - T-UNIT-001\n---\n\n## Intent\n\nx\n\n## Rules\n\n- R1 When x, the system shall y.\n\n## Acceptance\n\n- A1 (R1) Given a, When b, Then c. [T-UNIT-001]\n');
		const rp = planOf(root, ['docs/x.md']);
		assert.deepEqual(rp.invocations.map((i) => i.argv), [
			['node', 'run.mjs', 'unit', 'src/a.test.ts', '--grep', '(?:T-UNIT-001)(?!\\d)']
		]);
	});

	it('a selection of every test file of a runner without groups names no file at all', () => {
		const root = project({ unit: runners().unit }, UNIT_ONLY);
		assert.deepEqual(all(root).invocations.map((i) => i.argv), [['node', 'run.mjs', 'unit']]);
	});

	it('a partial selection runs after the whole files, in its own command (a runner cannot filter titles per file)', () => {
		const root = project({ unit: runners().unit }, UNIT_ONLY);
		put(root, 'src/c.test.ts', "import { a } from './a.ts';\nit('T-UNIT-004 c', () => a);\n");
		put(root, 'src/a.test.ts', "import { a } from './a.ts';\nit('T-UNIT-001 a', () => a);\nit('T-UNIT-002 a2', () => 1);\n");
		put(root, 'src/a.ts', 'export const a = 1;\n');
		put(root, 'docs/x.md', 'x\n');
		put(root, 'specs/core/S-CORE-001.md', '---\ncode: S-CORE-001\ntitle: "t"\ntype: CORE\nstatus: approved\nsummary: s\nrefs:\n  - docs/x.md\nrelated:\ntests:\n  - T-UNIT-003\n---\n\n## Intent\n\nx\n\n## Rules\n\n- R1 When x, the system shall y.\n\n## Acceptance\n\n- A1 (R1) Given a, When b, Then c. [T-UNIT-003]\n');
		const rp = planOf(root, ['src/a.ts', 'docs/x.md']);
		assert.deepEqual(rp.invocations.map((i) => i.argv.slice(3)), [
			['src/a.test.ts', 'src/c.test.ts'],
			['src/b.test.ts', '--grep', '(?:T-UNIT-003)(?!\\d)']
		]);
	});

	it('splits a runner into groups: explicit files first, `rest` takes the others, each with its own environment', () => {
		const root = project();
		const rp = all(root);
		const e2e = rp.invocations.filter((i) => i.runner === 'e2e');
		assert.deepEqual(e2e.map((i) => [i.group, i.argv.slice(3), i.env]), [
			['one', ['e2e/a.e2e.ts'], { MODE: 'ci', PROJ: 'one', OTHER: 'two' }],
			['two', ['e2e/b.e2e.ts'], { MODE: 'ci', PROJ: 'two', OTHER: 'one' }]
		]);
	});

	it('leaves out a group none of whose files is selected', () => {
		const root = project();
		put(root, 'src/e.ts', 'export const e = 1;\n');
		put(root, 'e2e/b.e2e.ts', "import { e } from '../src/e.ts';\nit('T-E2E-002 b', () => e);\n");
		const rp = planOf(root, ['src/e.ts']);
		assert.deepEqual(rp.invocations.map((i) => `${i.runner}:${i.group}`), ['e2e:two']);
	});

	it('refuses a test file that no group takes, and a kind whose runner is not declared', () => {
		const solo = { unit: runners().unit, e2e: { ...runners().e2e, groups: { one: { files: ['e2e/a.e2e.ts'] } } } };
		assert.throws(() => all(project(solo)), /no group takes e2e\/b\.e2e\.ts/);
		const noRunner = project(undefined, {
			UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts', style: 'title' }
		});
		assert.throws(() => all(noRunner), /kind UNIT has no runner/);
	});

	it('validates the template: a kind\'s runner must exist, one `rest` group at most, a command is a list', () => {
		const bad = (r: object, kinds?: object) => () => loadProject(project(r, kinds));
		assert.throws(bad({ e2e: { command: [] } }), /runners\.e2e/);
		assert.throws(
			bad({ unit: runners().unit }),
			/kind E2E names runner e2e, which `runners` does not declare/
		);
		assert.throws(
			bad({ ...runners(), e2e: { ...runners().e2e, groups: { a: { rest: true }, b: { rest: true } } } }),
			/one group with `rest`/
		);
	});

	it('plans a prepare step once per runner that runs, unless its skip variable is set', () => {
		const withPrepare = { ...runners(), e2e: { ...runners().e2e, prepare: { command: ['node', 'build.mjs'], skipIfEnv: 'SKIP_BUILD', setEnv: { SKIP_BUILD: '1' } } } };
		const root = project(withPrepare);
		assert.deepEqual(all(root).prepare.map((p) => [p.runner, p.command]), [['e2e', ['node', 'build.mjs']]]);
		put(root, 'src/e.ts', 'export const e = 1;\n');
		put(root, 'src/a.test.ts', "import { e } from './e.ts';\nit('T-UNIT-001 a', () => e);\n");
		assert.deepEqual(planOf(root, ['src/e.ts']).prepare, [], 'no e2e file selected: nothing to prepare');
	});

	it('prints the commands, one line per invocation, behind its group', () => {
		const text = renderRun(all(project()));
		assert.match(text, /unit {2}node run\.mjs unit/);
		assert.match(text, /e2e:one {2}env MODE=ci PROJ=one OTHER=two node run\.mjs e2e e2e\/a\.e2e\.ts/);
	});
});

describe('running them', () => {
	it('stops a lane at its first failing invocation', async () => {
		const root = project({ unit: runners().unit }, UNIT_ONLY);
		put(root, 'src/a.ts', 'export const a = 1;\n');
		put(root, 'src/a.test.ts', "import { a } from './a.ts';\nit('T-UNIT-001 a', () => a);\n");
		put(root, 'docs/x.md', 'x\n');
		put(root, 'specs/core/S-CORE-001.md', '---\ncode: S-CORE-001\ntitle: "t"\ntype: CORE\nstatus: approved\nsummary: s\nrefs:\n  - docs/x.md\nrelated:\ntests:\n  - T-UNIT-003\n---\n\n## Intent\n\nx\n\n## Rules\n\n- R1 When x, the system shall y.\n\n## Acceptance\n\n- A1 (R1) Given a, When b, Then c. [T-UNIT-003]\n');
		const rp = planOf(root, ['src/a.ts', 'docs/x.md']);
		assert.equal(rp.invocations.length, 2, 'a whole file and a partial one');
		const log = join(root, 'log.jsonl');
		assert.equal(await run(root, rp, { sink: () => {}, env: { LOG: log, FAIL: 'unit' } }), 1);
		assert.equal(readFileSync(log, 'utf8').trim().split('\n').length, 1);
	});

	const sink = () => {
		const lines: string[] = [];
		return { lines, write: (s: string) => void lines.push(s.trimEnd()) };
	};
	const sync = () => {
		const d = mkdtempSync(join(tmpdir(), 'afe-sync-'));
		dirs.push(d);
		return d;
	};

	it('prefixes every output line with its group, and is green when every group passes', async () => {
		const root = project();
		const out = sink();
		const code = await run(root, all(root), { sink: out.write, env: { SYNC: sync() } });
		assert.equal(code, 0);
		assert.ok(out.lines.includes('[unit] unit'));
		assert.ok(out.lines.includes('[e2e:one] e2e e2e/a.e2e.ts PROJ=one'));
		assert.ok(out.lines.includes('[e2e:two] e2e e2e/b.e2e.ts PROJ=two'));
	});

	it('runs the groups at the same time (each waits for the other to start) and returns the failing exit code', async () => {
		const root = project();
		const sync1 = sync();
		const ok = await run(root, all(root), { sink: () => {}, env: { SYNC: sync1 } });
		assert.equal(ok, 0, 'two groups that wait for each other only pass together');
		const failing = await run(root, all(root), { sink: () => {}, env: { SYNC: sync(), FAIL: 'unit' } });
		assert.equal(failing, 1);
	});

	it('stops a group at its first failing invocation, and runs the prepare step first, once', async () => {
		const withPrepare = { unit: { ...runners().unit, prepare: { command: ['node', 'run.mjs', 'prepare'], setEnv: { BUILT: '1' } } } };
		const root = project(withPrepare, UNIT_ONLY);
		put(root, 'src/c.test.ts', "it('T-UNIT-004 c', () => 1);\n");
		put(root, 'src/a.ts', 'export const a = 1;\n');
		put(root, 'src/a.test.ts', "import { a } from './a.ts';\nit('T-UNIT-001 a', () => a);\nit('T-UNIT-002 a2', () => 1);\n");
		const log = join(root, 'log.jsonl');
		const code = await run(root, planOf(root, ['src/a.ts']), { sink: () => {}, env: { LOG: log } });
		assert.equal(code, 0);
		const calls = readFileSync(log, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
		assert.equal(calls[0].name, 'prepare');
		assert.equal(calls.filter((c: { name: string }) => c.name === 'prepare').length, 1);
		assert.equal(calls[1].env.BUILT, '1', 'the prepare step\'s `setEnv` environment reaches the runs');
		rmSync(log);
		const broken = await run(root, planOf(root, ['src/a.ts']), { sink: () => {}, env: { LOG: log, FAIL: 'prepare' } });
		assert.equal(broken, 1);
		const names = readFileSync(log, 'utf8').trim().split('\n').map((l) => JSON.parse(l).name);
		assert.deepEqual(names, ['prepare'], 'a failed prepare step runs nothing after it');
	});
});

describe('on the command line', () => {
	const capture = async (args: string[]) => {
		const lines: string[] = [];
		const log = console.log;
		console.log = (s = '') => void lines.push(String(s));
		try {
			return { code: await main(args), out: lines.join('\n') };
		} finally {
			console.log = log;
		}
	};

	it('tests --run --dry-run prints what would run and runs nothing; tests prints the commands under the plan', async () => {
		const root = project();
		const dry = await capture(['--root', root, 'tests', '--all', '--run', '--dry-run']);
		assert.equal(dry.code, 0);
		assert.match(dry.out, /e2e:two/);
		const plain = await capture(['--root', root, 'tests', '--all']);
		assert.match(plain.out, /run:/);
		assert.match(plain.out, /node run\.mjs unit/);
	});

	it('tests --run runs it and returns the runner\'s exit code', async () => {
		const root = project({ unit: runners().unit }, UNIT_ONLY);
		const ok = await capture(['--root', root, 'tests', '--all', '--run']);
		assert.equal(ok.code, 0);
		process.env.FAIL = 'unit';
		try {
			assert.equal((await capture(['--root', root, 'tests', '--all', '--run'])).code, 1);
		} finally {
			delete process.env.FAIL;
		}
	});
});
