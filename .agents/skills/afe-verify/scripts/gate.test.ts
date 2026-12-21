#!/usr/bin/env node
// Tests of gate.ts through its command line, on throwaway git repositories (node --test). Steps are small node
// scripts. Real child processes are the point here: they meet each other, hang, ignore signals and leave grandchildren
// behind, so a few of them wait for a marker file with a real (bounded) pause; fake timers cannot make two processes overlap.
import assert from 'node:assert/strict';
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { after, describe, it } from 'node:test';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const GATE = join(dirname(fileURLToPath(import.meta.url)), 'gate.ts');
const dirs: string[] = [];
after(() => dirs.forEach((d) => rmSync(d, { recursive: true, force: true })));

function repo(): string {
	const root = mkdtempSync(join(tmpdir(), 'afe-gate-'));
	dirs.push(root, `${root}-logs`);
	execFileSync('git', ['init', '-q'], { cwd: root });
	return root;
}
function put(root: string, file: string, text: string): void {
	mkdirSync(dirname(join(root, file)), { recursive: true });
	writeFileSync(join(root, file), text);
}
const PRELUDE = `import { appendFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';
const ev = (s) => appendFileSync('.git/events.log', s + '\\n');
const hang = () => new Promise(() => setInterval(() => {}, 1000));
const meet = async (me, other) => {
  writeFileSync('marker-' + me, '');
  for (let i = 0; i < 100 && !existsSync('marker-' + other); i++) await sleep(100);
  return existsSync('marker-' + other);
};
`;
/** steps/<name>.mjs: the body runs after a prelude with `ev` (log an event), `hang` and `meet`. */
function script(root: string, name: string, body: string): void {
	put(root, `steps/${name}.mjs`, `${PRELUDE}${body}\n`);
}
/** A step that logs its start and end, and ends with `code`. */
const simple = (root: string, name: string, code = 0, extra = '') =>
	script(root, name, `ev('start ${name}'); ${extra}\nev('end ${name}'); process.exit(${code});`);
const config = (root: string, yaml: string) => put(root, '.agents/skills.config.yaml', `verify:\n${yaml}`);
const events = (root: string): string[] =>
	existsSync(join(root, '.git/events.log')) ? readFileSync(join(root, '.git/events.log'), 'utf8').trim().split('\n') : [];

function env(root: string, extra: Record<string, string> = {}): NodeJS.ProcessEnv {
	const clean = Object.fromEntries(
		Object.entries(process.env).filter(([k]) => !k.startsWith('GATE_') && k !== 'GITHUB_STEP_SUMMARY')
	);
	return { ...clean, GATE_LOGS: `${root}-logs`, GATE_KILL_GRACE: '1', ...extra };
}
function gate(root: string, args: string[] = [], extra: Record<string, string> = {}) {
	const r = spawnSync(process.execPath, [GATE, ...args], { cwd: root, env: env(root, extra), encoding: 'utf8', timeout: 60000 });
	return { code: r.status, out: `${r.stdout}${r.stderr}` };
}

describe('the steps and the report', () => {
	it('runs the steps in order, reports each, the first failure with the lines that explain it, and exits 1', () => {
		const root = repo();
		simple(root, 'a');
		script(root, 'b', "console.log('noise'); console.log('AssertionError: expected 1 to be 2'); process.exit(1);");
		simple(root, 'c');
		config(root, '  steps:\n    a: { command: [node, steps/a.mjs] }\n    b: { command: [node, steps/b.mjs] }\n    c: { command: [node, steps/c.mjs] }\n');
		const r = gate(root);
		assert.equal(r.code, 1);
		assert.match(r.out, /PASS a \(\d+s\)[\s\S]*FAIL b \(\d+s\)[\s\S]*PASS c \(\d+s\)/);
		assert.match(r.out, /First failure: b \(full log: .*b\.log\)\nAssertionError: expected 1 to be 2/);
		assert.deepEqual(events(root), ['start a', 'end a', 'start c', 'end c']);
	});

	it('prints GATE PASS and exits 0 when every step passes; a skipped step says SKIP', () => {
		const root = repo();
		simple(root, 'a');
		simple(root, 'b');
		config(root, '  steps:\n    a: { command: [node, steps/a.mjs] }\n    b: { command: [node, steps/b.mjs] }\n');
		const r = gate(root, ['--skip', 'b']);
		assert.equal(r.code, 0);
		assert.match(r.out, /PASS a[\s\S]*SKIP b[\s\S]*GATE PASS/);
		assert.deepEqual(events(root), ['start a', 'end a']);
	});

	it('refuses a configuration it cannot trust: no step, an unknown key, no command', () => {
		const root = repo();
		config(root, '  jobs: 2\n');
		assert.equal(gate(root).code, 2);
		config(root, '  steps:\n    a: { comand: [node] }\n');
		assert.match(gate(root).out, /verify\.steps\.a: unknown key comand \(allowed: command, /);
		config(root, '  steps:\n    a: { inputs: [src] }\n');
		assert.match(gate(root).out, /verify\.steps\.a: command is required/);
		assert.equal(gate(root).code, 2);
	});

	it('writes a table of the steps to the CI summary file', () => {
		const root = repo();
		simple(root, 'a');
		script(root, 'b', 'process.exit(1);');
		config(root, '  steps:\n    a: { command: [node, steps/a.mjs] }\n    b: { command: [node, steps/b.mjs] }\n');
		const summary = join(root, 'summary.md');
		gate(root, [], { GITHUB_STEP_SUMMARY: summary });
		const text = readFileSync(summary, 'utf8');
		assert.match(text, /\| Step \| Result \| Ran \(s\) \| Waited for a slot \(s\) \|/);
		assert.match(text, /\| a \| PASS \| \d+ \| \d+ \|/);
		assert.match(text, /\| b \| FAIL \| \d+ \| \d+ \|/);
	});
});

describe('scheduling', () => {
	it('a `first` step runs alone before the others when steps run in parallel, wherever it is declared', () => {
		const root = repo();
		simple(root, 'x');
		simple(root, 'y');
		simple(root, 'build');
		config(root, '  jobs: 3\n  steps:\n    x: { command: [node, steps/x.mjs] }\n    y: { command: [node, steps/y.mjs] }\n    build: { command: [node, steps/build.mjs], first: true }\n');
		assert.equal(gate(root).code, 0);
		const ev = events(root);
		assert.equal(ev[0], 'start build');
		assert.equal(ev[1], 'end build');
	});

	it('a failed `first` step stops the gate: the others are NOT-RUN', () => {
		const root = repo();
		simple(root, 'x');
		simple(root, 'build', 1);
		config(root, '  jobs: 3\n  steps:\n    x: { command: [node, steps/x.mjs] }\n    build: { command: [node, steps/build.mjs], first: true }\n');
		const r = gate(root);
		assert.equal(r.code, 1);
		assert.match(r.out, /NOT-RUN x/);
		assert.deepEqual(events(root), ['start build', 'end build']);
	});

	it('runs steps at the same time up to `jobs`: two steps that wait for each other pass only together', () => {
		const root = repo();
		script(root, 'meet', "process.exit((await meet(process.argv[2], process.argv[3])) ? 0 : 3);");
		config(root, '  jobs: 2\n  steps:\n    p: { command: [node, steps/meet.mjs, p, q] }\n    q: { command: [node, steps/meet.mjs, q, p] }\n');
		assert.equal(gate(root).code, 0);
		rmSync(join(root, 'marker-p'));
		rmSync(join(root, 'marker-q'));
		config(root, '  jobs: 1\n  steps:\n    p: { command: [node, steps/meet.mjs, p, q] }\n    q: { command: [node, steps/meet.mjs, q, p] }\n');
		assert.equal(gate(root, [], { GATE_FRESH: '1' }).code, 1, 'one at a time, the first never meets the second');
	});

	it('a `heavy` step runs alone, before the others, when `jobs` limits the steps, and not otherwise', () => {
		const root = repo();
		simple(root, 'x');
		simple(root, 'y');
		simple(root, 'h');
		const steps = '  steps:\n    x: { command: [node, steps/x.mjs] }\n    y: { command: [node, steps/y.mjs] }\n    h: { command: [node, steps/h.mjs], heavy: true }\n';
		config(root, `  jobs: 2\n${steps}`);
		assert.equal(gate(root).code, 0);
		const ev = events(root);
		assert.ok(ev.indexOf('end h') < ev.indexOf('start x') && ev.indexOf('end h') < ev.indexOf('start y'), ev.join(','));
		script(root, 'meet', "process.exit((await meet(process.argv[2], process.argv[3])) ? 0 : 3);");
		config(root, '  jobs: 99\n  steps:\n    x: { command: [node, steps/meet.mjs, x, h] }\n    h: { command: [node, steps/meet.mjs, h, x], heavy: true }\n');
		assert.equal(gate(root, [], { GATE_FRESH: '1' }).code, 0, 'no limit: a heavy step runs with the others');
	});
});

describe('stopping', () => {
	it('kills a step that outlives its timeout together with every process it started, and fails it', async () => {
		const root = repo();
		script(root, 'hang', "import { spawn } from 'node:child_process';\nconst c = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' });\nwriteFileSync('grandchild.pid', String(c.pid));\nawait hang();");
		config(root, '  steps:\n    t: { command: [node, steps/hang.mjs], timeout: 1 }\n');
		const r = gate(root);
		assert.equal(r.code, 1);
		assert.match(r.out, /FAIL t/);
		assert.match(r.out, /step timed out after 1s/);
		const pid = Number(readFileSync(join(root, 'grandchild.pid'), 'utf8'));
		let alive = true;
		for (let i = 0; i < 20 && alive; i++) {
			try { process.kill(pid, 0); await sleep(100); } catch { alive = false; }
		}
		assert.equal(alive, false, 'the grandchild is gone');
	});

	it('--fail-fast stops the steps still running at the first failure', () => {
		const root = repo();
		script(root, 'bad', "await meet('bad', 'slow'); process.exit(1);");
		script(root, 'slow', "writeFileSync('marker-slow', ''); await hang();");
		config(root, '  jobs: 2\n  steps:\n    bad: { command: [node, steps/bad.mjs] }\n    slow: { command: [node, steps/slow.mjs] }\n');
		const started = Date.now();
		const r = gate(root, ['--fail-fast']);
		assert.equal(r.code, 1);
		assert.match(r.out, /FAIL bad/);
		assert.match(r.out, /STOP slow/);
		assert.ok(Date.now() - started < 30000);
	});

	it('runs the cleanup command once after the last step, passed or failed', () => {
		const root = repo();
		simple(root, 'a');
		simple(root, 'b', 1);
		script(root, 'cleanup', "ev('cleanup');");
		config(root, '  cleanup: [node, steps/cleanup.mjs]\n  steps:\n    a: { command: [node, steps/a.mjs] }\n');
		gate(root);
		assert.deepEqual(events(root), ['start a', 'end a', 'cleanup']);
		rmSync(join(root, '.git/events.log'));
		config(root, '  cleanup: [node, steps/cleanup.mjs]\n  steps:\n    b: { command: [node, steps/b.mjs] }\n');
		gate(root);
		assert.deepEqual(events(root), ['start b', 'end b', 'cleanup']);
	});

	it('on SIGINT interrupts the steps (so a server can shut down), runs the cleanup and exits 130', async () => {
		const root = repo();
		script(root, 'server', "process.on('SIGINT', () => { ev('step got SIGINT'); process.exit(0); });\nwriteFileSync('marker-up', '');\nawait hang();");
		script(root, 'cleanup', "ev('cleanup');");
		config(root, '  cleanup: [node, steps/cleanup.mjs]\n  steps:\n    s: { command: [node, steps/server.mjs] }\n');
		const child = spawn(process.execPath, [GATE], { cwd: root, env: env(root), stdio: 'ignore' });
		const done = new Promise<number | null>((resolve) => child.on('close', resolve));
		for (let i = 0; i < 100 && !existsSync(join(root, 'marker-up')); i++) await sleep(100);
		assert.ok(existsSync(join(root, 'marker-up')), 'the step started');
		child.kill('SIGINT');
		assert.equal(await done, 130);
		assert.deepEqual(events(root), ['step got SIGINT', 'cleanup']);
	});
});

describe('the cache', () => {
	const counting = (root: string, name: string) =>
		script(root, name, `const f = '.git/${name}.count'; writeFileSync(f, String(Number(existsSync(f) ? readFileSync(f, 'utf8') : 0) + 1));`);
	const runs = (root: string, name: string) => Number(readFileSync(join(root, `.git/${name}.count`), 'utf8'));

	it('skips a step that passed on the same files and command; a change to a file it reads runs it again', () => {
		const root = repo();
		counting(root, 'u');
		put(root, 'src/a.txt', 'one\n');
		config(root, '  steps:\n    u: { command: [node, steps/u.mjs], inputs: [src] }\n');
		gate(root);
		assert.match(gate(root).out, /CACHED u/);
		assert.equal(runs(root, 'u'), 1);
		put(root, 'src/a.txt', 'two\n');
		assert.match(gate(root).out, /PASS u/);
		assert.equal(runs(root, 'u'), 2);
		assert.match(gate(root, [], { GATE_FRESH: '1' }).out, /PASS u/);
		assert.equal(runs(root, 'u'), 3);
	});

	it('a step reads only its inputs: an excluded path and files outside them leave it cached', () => {
		const root = repo();
		counting(root, 'u');
		put(root, 'src/a.txt', 'one\n');
		put(root, 'docs/x.md', 'one\n');
		put(root, 'other/b.txt', 'one\n');
		config(root, '  steps:\n    u: { command: [node, steps/u.mjs], inputs: [".", ":(exclude)docs"] }\n    v: { command: [node, steps/u.mjs], inputs: [src] }\n');
		gate(root);
		put(root, 'docs/x.md', 'two\n');
		assert.match(gate(root).out, /CACHED u/);
		put(root, 'other/b.txt', 'two\n');
		const r = gate(root);
		assert.match(r.out, /PASS u/);
		assert.match(r.out, /CACHED v/);
	});

	it('never caches a failed step, nor a step with `cache: false`', () => {
		const root = repo();
		simple(root, 'bad', 1);
		simple(root, 'ok');
		config(root, '  steps:\n    bad: { command: [node, steps/bad.mjs] }\n    ok: { command: [node, steps/ok.mjs], cache: false }\n');
		gate(root);
		const r = gate(root);
		assert.doesNotMatch(r.out, /CACHED/);
	});

	it('records the tree of a full pass for the ship script, and only for a full pass', () => {
		const root = repo();
		simple(root, 'a');
		simple(root, 'b');
		put(root, 'src/a.txt', 'one\n');
		config(root, '  steps:\n    a: { command: [node, steps/a.mjs] }\n    b: { command: [node, steps/b.mjs] }\n');
		const pass = join(root, '.git/afe-gate-cache/_gate-pass');
		gate(root, ['--skip', 'b']);
		assert.equal(existsSync(pass), false, 'a skipped step is not a full pass');
		gate(root, ['--changed']);
		assert.equal(existsSync(pass), false, '--changed is not the gate');
		gate(root, [], { GATE_FRESH: '1' });
		const tree = execFileSync('bash', ['-c', 'git ls-files -coz --exclude-standard | xargs -0 sha256sum 2>/dev/null | sha256sum | cut -c1-24'], { cwd: root, encoding: 'utf8' }).trim();
		assert.equal(readFileSync(pass, 'utf8').trim(), tree);
	});
});

describe('rerun alone', () => {
	const failingVitest = (root: string, lines: string) => script(root, 'unit', `console.log(${JSON.stringify(lines)}); process.exit(1);`);
	const retry = (root: string) => script(root, 'retry', "writeFileSync('retry-args.json', JSON.stringify(process.argv.slice(2)));");
	const setup = (root: string, retryYaml: string) =>
		config(root, `  steps:\n    unit: { command: [node, steps/unit.mjs], ${retryYaml} }\n`);

	it('a failed step whose failed files pass alone is a FLAKE: the gate passes', () => {
		const root = repo();
		failingVitest(root, ' FAIL  src/a.spec.ts > x\n FAIL  src/b.spec.ts > y\n Test Files  2 failed | 3 passed (5)');
		retry(root);
		setup(root, 'retry: { parser: vitest, command: [node, steps/retry.mjs] }');
		const r = gate(root);
		assert.equal(r.code, 0);
		assert.match(r.out, /FLAKE unit/);
		assert.deepEqual(JSON.parse(readFileSync(join(root, 'retry-args.json'), 'utf8')), ['src/a.spec.ts', 'src/b.spec.ts']);
		assert.match(gate(root).out, /FLAKE unit|PASS unit/, 'a flake is never cached');
	});

	it('does not retry when the log does not account for every failure, and the step stays FAIL', () => {
		const root = repo();
		failingVitest(root, ' FAIL  src/a.spec.ts > x\n Test Files  2 failed | 3 passed (5)');
		retry(root);
		setup(root, 'retry: { parser: vitest, command: [node, steps/retry.mjs] }');
		const r = gate(root);
		assert.equal(r.code, 1);
		assert.equal(existsSync(join(root, 'retry-args.json')), false);
	});

	it('a retry without a parser is the command as it is, and a retry that fails keeps the step failed', () => {
		const root = repo();
		failingVitest(root, 'anything');
		retry(root);
		setup(root, 'retry: { command: [node, steps/retry.mjs, again] }');
		assert.match(gate(root).out, /FLAKE unit/);
		assert.deepEqual(JSON.parse(readFileSync(join(root, 'retry-args.json'), 'utf8')), ['again']);
		script(root, 'retry', 'process.exit(1);');
		assert.equal(gate(root, [], { GATE_FRESH: '1' }).code, 1);
	});

	it('the retries run after every step has ended, one at a time', () => {
		const root = repo();
		failingVitest(root, ' FAIL  src/a.spec.ts > x\n Test Files  1 failed (1)');
		simple(root, 'other');
		script(root, 'retry', "ev('retry');");
		config(root, '  jobs: 2\n  steps:\n    unit: { command: [node, steps/unit.mjs], retry: { parser: vitest, command: [node, steps/retry.mjs] } }\n    other: { command: [node, steps/other.mjs] }\n');
		gate(root);
		assert.equal(events(root).at(-1), 'retry');
	});
});

describe('--changed and the flags', () => {
	it('--changed runs the `changed` command instead, leaves out a step marked `changed: skip`, never reads the cache', () => {
		const root = repo();
		simple(root, 'lint');
		script(root, 'lint-changed', "ev('lint changed');");
		simple(root, 'slow');
		simple(root, 'unit');
		config(root, '  steps:\n    lint: { command: [node, steps/lint.mjs], changed: [node, steps/lint-changed.mjs] }\n    slow: { command: [node, steps/slow.mjs], changed: skip }\n    unit: { command: [node, steps/unit.mjs] }\n');
		const r = gate(root, ['--changed']);
		assert.equal(r.code, 0);
		assert.match(r.out, /SKIP slow/);
		assert.match(r.out, /GATE PASS \(--changed/);
		assert.deepEqual(events(root), ['lint changed', 'start unit', 'end unit']);
		assert.doesNotMatch(gate(root, ['--changed']).out, /CACHED/);
	});

	it('--no-e2e leaves out every step named e2e or e2e-<project>, and nothing else', () => {
		const root = repo();
		for (const name of ['unit', 'e2e-main', 'e2e-other', 'e2ex']) simple(root, name);
		config(root, '  steps:\n    unit: { command: [node, steps/unit.mjs] }\n    e2e-main: { command: [node, steps/e2e-main.mjs] }\n    e2e-other: { command: [node, steps/e2e-other.mjs] }\n    e2ex: { command: [node, steps/e2ex.mjs] }\n');
		const r = gate(root, ['--no-e2e']);
		assert.equal(r.code, 0);
		assert.match(r.out, /SKIP e2e-main\nSKIP e2e-other\nPASS e2ex/);
		assert.deepEqual(events(root).filter((e) => e.startsWith('start')).sort(), ['start e2ex', 'start unit']);
		assert.equal(gate(root, ['--no-e2e']).code, 0, 'a project with no e2e step needs no flag change');
	});

	it('--no-e2e skips a single step named e2e; an unknown step in --skip is a usage error', () => {
		const root = repo();
		simple(root, 'e2e');
		simple(root, 'unit');
		config(root, '  steps:\n    unit: { command: [node, steps/unit.mjs] }\n    e2e: { command: [node, steps/e2e.mjs] }\n');
		assert.match(gate(root, ['--no-e2e']).out, /SKIP e2e/);
		const r = gate(root, ['--skip', 'nope']);
		assert.equal(r.code, 2);
		assert.match(r.out, /--skip names no step: nope \(steps: unit, e2e\)/);
	});

	it('--config reads another file', () => {
		const root = repo();
		simple(root, 'a');
		put(root, 'ci/gate.yaml', 'verify:\n  steps:\n    a: { command: [node, steps/a.mjs] }\n');
		assert.equal(gate(root, ['--config', 'ci/gate.yaml']).code, 0);
	});
});

describe('the GATE_* variables when there is no configuration', () => {
	it('become the steps typecheck, lint, build, unit, e2e; an unset one is SKIP; nothing set is a usage error', () => {
		const root = repo();
		simple(root, 'ok');
		const r = gate(root, [], { GATE_UNIT: 'node steps/ok.mjs' });
		assert.equal(r.code, 0);
		assert.match(r.out, /SKIP typecheck[\s\S]*PASS unit[\s\S]*SKIP e2e[\s\S]*GATE PASS/);
		assert.equal(gate(root).code, 2);
	});
});
