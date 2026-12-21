#!/usr/bin/env node
// Deterministic quality gate: runs the project's steps (typecheck, lint, build, unit, e2e, whatever it defines) and reports
// PASS/FAIL per step with the first failure. It knows no toolchain: the project supplies each command, in the `verify:`
// section of .agents/skills.config.yaml or, for the first version's interface, in GATE_* variables (see gate-config.ts).
// Plain node with type stripping, no dependency.
//
//   node gate.ts [--fail-fast] [--skip <step,...>] [--no-e2e (steps named e2e or e2e-*)] [--changed] [--config <file>]
//
// Every step runs in its own process group: a step that outlives its timeout is killed with everything it started, an
// interrupted gate interrupts them (a test runner shuts its servers down on SIGINT), and the `cleanup` command runs once
// at the end, whatever the outcome. Exit 0 all passed, 1 a step failed, 2 usage or configuration, 130 interrupted.
import { execFileSync, spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { appendFileSync, closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, realpathSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ConfigError, loadConfig, type Step } from './gate-config.ts';
import { parseFailures, retryArgv } from './gate-parsers.ts';

const USAGE = 'usage: gate.sh [--fail-fast] [--skip <step,...>] [--no-e2e (steps named e2e or e2e-*)] [--changed] [--config <file>]';

type Result = 'PASS' | 'FAIL' | 'FLAKE' | 'CACHED' | 'SKIP' | 'NOT-RUN' | 'STOP';

interface Job {
	step: Step;
	argv: string[];
	log: string;
	result?: Result;
	/** Seconds into the gate at which it started, and seconds it ran. */
	began?: number;
	secs?: number;
	fingerprint?: string;
	/** Interrupted by the gate (fail-fast, a signal): no verdict. */
	stopped?: boolean;
}

const git = (args: string[]): string =>
	execFileSync('git', args, { encoding: 'utf8', maxBuffer: 1 << 28, stdio: ['ignore', 'pipe', 'ignore'] });

// --- what a step reads, as a hash

const hashes = new Map<string, { sig: string; hash: string }>();
function fileHash(path: string): string | undefined {
	try {
		const st = statSync(path);
		if (!st.isFile()) return undefined;
		const sig = `${st.mtimeMs}:${st.size}`;
		const hit = hashes.get(path);
		if (hit?.sig === sig) return hit.hash;
		const hash = createHash('sha256').update(readFileSync(path)).digest('hex');
		hashes.set(path, { sig, hash });
		return hash;
	} catch {
		return undefined;
	}
}

/** The content of the files git does not ignore (committed or not, untracked included) under `inputs`. */
function digest(prefix: string, inputs: string[] | undefined): string {
	const args = ['ls-files', '-coz', '--exclude-standard', ...(inputs ? ['--', ...inputs] : [])];
	const h = createHash('sha256').update(prefix);
	for (const path of git(args).split('\0').filter(Boolean)) {
		const hash = fileHash(path);
		if (hash) h.update(`${hash}  ${path}\n`);
	}
	return h.digest('hex').slice(0, 24);
}

/** The whole tree; the afe-commit ship script computes the same value from `sha256sum`. */
const treeHash = () => digest('', undefined);
const stepFingerprint = (step: Step, argv: string[]) => digest(`${argv.join('\0')}\n`, step.inputs);

// --- processes

const groups = new Set<number>();
const killGroup = (pid: number, signal: NodeJS.Signals) => {
	try {
		process.kill(-pid, signal);
	} catch {
		// already gone
	}
};
const groupAlive = (pid: number) => {
	try {
		process.kill(-pid, 0);
		return true;
	} catch (e) {
		return (e as NodeJS.ErrnoException).code === 'EPERM';
	}
};

interface Outcome {
	code: number;
	timedOut: boolean;
}

/** Runs a command in a process group of its own, its output to `log`; killed with its children after `seconds`. */
function execute(argv: string[], env: NodeJS.ProcessEnv, cwd: string, log: string, seconds: number, grace: number): Promise<Outcome> {
	const { promise, resolve } = Promise.withResolvers<Outcome>();
	const fd = openSync(log, 'w');
	let timedOut = false;
	let done = false;
	const finish = (code: number) => {
		if (done) return;
		done = true;
		clearTimeout(timer);
		resolve({ code, timedOut });
	};
	const child = spawn(argv[0]!, argv.slice(1), { cwd, env, detached: true, stdio: ['ignore', fd, fd] });
	closeSync(fd);
	if (child.pid) groups.add(child.pid);
	const timer = setTimeout(() => {
		timedOut = true;
		appendFileSync(log, `\nstep timed out after ${seconds}s\n`);
		killGroup(child.pid!, 'SIGTERM');
		setTimeout(() => killGroup(child.pid!, 'SIGKILL'), grace * 1000).unref();
	}, seconds * 1000);
	child.on('error', (e) => {
		appendFileSync(log, `cannot run ${argv[0]}: ${e.message}\n`);
		finish(127);
	});
	child.on('exit', (code, signal) => finish(code ?? (signal ? 128 : 1)));
	return promise;
}

/** Interrupt what is left of every group, wait for them to go, then force. A server a step started outlives the step. */
async function sweep(grace: number): Promise<void> {
	for (const pid of groups) killGroup(pid, 'SIGINT');
	const until = Date.now() + grace * 1000;
	while ([...groups].some(groupAlive) && Date.now() < until) await new Promise((r) => setTimeout(r, 100));
	for (const pid of groups) killGroup(pid, 'SIGKILL');
}

// --- the report

const ANSI = new RegExp(`${String.fromCharCode(27)}\\[[0-9;]*m`, 'g');
const plain = (text: string) => text.replace(ANSI, '');

/** The lines that explain a failure: the failing tests first, then any line that says error or failed, else the end. */
function excerpt(log: string): string[] {
	const lines = plain(readFileSync(log, 'utf8')).split('\n');
	const tests = lines.filter((l) => /^\s*(×|✖)|^ FAIL |^\s+\d+\) |AssertionError|\[warn\]/.test(l)).slice(0, 40);
	if (tests.length) return tests;
	const words = lines.filter((l) => /error|fail|✘|panic|exception|timed out/i.test(l)).slice(0, 25);
	return words.length ? words : lines.filter((l, i) => l !== '' || i < lines.length - 1).slice(-25);
}

export async function main(argv: string[], env: NodeJS.ProcessEnv = process.env): Promise<number> {
	let failFast = false;
	let changed = false;
	let configFile: string | undefined;
	const skipped = new Set<string>();
	let noE2e = false;
	const args = [...argv];
	while (args.length) {
		const arg = args.shift()!;
		if (arg === '--fail-fast') failFast = true;
		else if (arg === '--changed') changed = true;
		else if (arg === '--no-e2e') noE2e = true;
		else if (arg === '--skip' && args.length) for (const n of args.shift()!.split(',')) skipped.add(n);
		else if (arg === '--config' && args.length) configFile = args.shift();
		else {
			console.error(USAGE);
			return 2;
		}
	}

	let root: string;
	try {
		root = git(['rev-parse', '--show-toplevel']).trim();
		process.chdir(root);
	} catch {
		root = process.cwd();
	}
	let config;
	try {
		config = loadConfig(root, configFile, env);
	} catch (e) {
		if (!(e instanceof ConfigError) && !(e instanceof SyntaxError)) throw e;
		console.error(e.message);
		return 2;
	}
	const names = config.steps.map((s) => s.name);
	// --no-e2e leaves out every step named `e2e` or `e2e-<project>`, if there is any; a --skip name no step has is a typo.
	if (noE2e) for (const n of names) if (/^e2e(-|$)/.test(n)) skipped.add(n);
	const unknown = [...skipped].filter((n) => !names.includes(n));
	if (unknown.length) {
		console.error(`--skip names no step: ${unknown.join(', ')} (steps: ${names.join(', ')})`);
		return 2;
	}

	/** What each step runs this time; a step with nothing to run is SKIP. */
	const jobs: Job[] = config.steps.map((step) => {
		const command = changed ? (step.changed === 'skip' ? [] : (step.changed ?? step.command)) : step.command;
		return { step, argv: skipped.has(step.name) ? [] : command, log: '' };
	});
	const active = jobs.filter((j) => j.argv.length);
	if (!active.length) {
		console.error(
			config.source === 'GATE_* variables'
				? "No step configured: set GATE_TYPECHECK, GATE_LINT, GATE_BUILD, GATE_UNIT and/or GATE_E2E to the project's commands, or add a `verify:` section to .agents/skills.config.yaml."
				: 'Every step is left out: nothing to run.'
		);
		return 2;
	}

	const logs = env.GATE_LOGS ?? mkdtempSync(join(tmpdir(), 'afe-gate-'));
	mkdirSync(logs, { recursive: true });
	for (const j of jobs) j.log = join(logs, `${j.step.name}.log`);
	let cacheDir: string | undefined = env.GATE_CACHE;
	if (!cacheDir) {
		try {
			cacheDir = join(git(['rev-parse', '--absolute-git-dir']).trim(), 'afe-gate-cache');
		} catch {
			cacheDir = undefined; // no git: no cache
		}
	}
	const grace = Number(env.GATE_KILL_GRACE ?? 30);
	const treeBefore = cacheDir ? treeHash() : '';

	// A step that passed on the exact same files and command is not run again.
	const queue: Job[] = [];
	for (const job of active) {
		if (!changed && cacheDir && job.step.cache) {
			job.fingerprint = stepFingerprint(job.step, job.argv);
			let last = '';
			try {
				last = readFileSync(join(cacheDir, job.step.name), 'utf8').trim();
			} catch {
				// never passed here
			}
			if (!env.GATE_FRESH && last === job.fingerprint) {
				console.log(`CACHED ${job.step.name} (passed on these exact files; GATE_FRESH=1 runs it again)`);
				job.result = 'CACHED';
				job.secs = 0;
				continue;
			}
		}
		queue.push(job);
	}

	const started = Date.now();
	const elapsed = () => Math.round((Date.now() - started) / 1000);
	const parallel = config.jobs > 1;
	const limited = config.jobs < queue.length;
	/** Runs alone: nothing else runs while it does. */
	const alone = (j: Job) => parallel && (j.step.first || (limited && j.step.heavy));
	const pending = parallel
		? [...queue.filter((j) => j.step.first), ...queue.filter((j) => !j.step.first && limited && j.step.heavy), ...queue.filter((j) => !alone(j))]
		: [...queue];
	const running = new Map<Job, Promise<void>>();
	let noMoreStarts = false;
	let interrupted = false;

	const stopRunning = () => {
		for (const job of running.keys()) job.stopped = true;
		for (const pid of groups) killGroup(pid, 'SIGINT');
	};
	const onSignal = () => {
		interrupted = true;
		noMoreStarts = true;
		stopRunning();
	};
	process.on('SIGINT', onSignal);
	process.on('SIGTERM', onSignal);

	const start = (job: Job) => {
		job.began = elapsed();
		const t0 = Date.now();
		const p = (async () => {
			const out = await execute(job.argv, { ...process.env, ...job.step.env }, root, job.log, job.step.timeout ?? config.stepTimeout, grace);
			job.secs = Math.round((Date.now() - t0) / 1000);
			job.result = job.stopped ? 'STOP' : out.code === 0 ? 'PASS' : 'FAIL';
			console.log(`${job.result} ${job.step.name} (${job.secs}s)`);
			// The first failures at once, not only at the end: a long run shows what broke while the other steps still run.
			if (job.result === 'FAIL') for (const line of excerpt(job.log).slice(0, 6)) console.log(`  ${line.trim().slice(0, 200)}`);
			if (job.result === 'FAIL') {
				if (job.step.first && parallel) noMoreStarts = true; // the others read its output
				if (failFast || config.failFast) {
					noMoreStarts = true;
					stopRunning();
				}
			}
			running.delete(job);
		})();
		running.set(job, p);
	};

	while (true) {
		while (!noMoreStarts && pending.length) {
			const next = pending[0]!;
			if (running.size >= config.jobs) break;
			if (running.size && (alone(next) || [...running.keys()].some(alone))) break;
			start(pending.shift()!);
		}
		if (!running.size) break;
		await Promise.race(running.values());
	}

	// Failed steps once more, alone and one at a time, on a machine with nothing else running: a failure that passes
	// alone is a load flake, not a failure.
	if (!interrupted) {
		for (const job of active) {
			const retry = job.step.retry;
			if (job.result !== 'FAIL' || !retry) continue;
			let command = retry.command;
			if (retry.parser) {
				const found = parseFailures(retry.parser, readFileSync(job.log, 'utf8'));
				if (!found.found || found.found !== found.expected) {
					console.log(`retry ${job.step.name}: not attempted (the log names ${found.found} failure(s), its summary counts ${found.expected})`);
					continue;
				}
				command = retryArgv(retry.parser, retry.command, found);
			}
			console.log(`retry ${job.step.name} alone: ${command.join(' ')}`);
			const out = await execute(command, { ...process.env, ...job.step.env }, root, join(logs, `${job.step.name}.retry.log`), job.step.timeout ?? config.stepTimeout, grace);
			if (out.code === 0) job.result = 'FLAKE';
			console.log(`retry ${job.step.name}: ${out.code === 0 ? 'passed alone (a load flake)' : 'failed again'}`);
		}
	}

	// Remember the first-time passes, if the files did not change while the step ran (a pass seen on a half-edited
	// tree says nothing about the tree it started from).
	if (!changed && cacheDir) {
		for (const job of queue) {
			if (job.result !== 'PASS' || !job.fingerprint || stepFingerprint(job.step, job.argv) !== job.fingerprint) continue;
			mkdirSync(cacheDir, { recursive: true });
			writeFileSync(join(cacheDir, job.step.name), `${job.fingerprint}\n`);
		}
	}

	process.off('SIGINT', onSignal);
	process.off('SIGTERM', onSignal);
	await sweep(grace);
	if (config.cleanup) {
		const out = await execute(config.cleanup, process.env, root, join(logs, 'cleanup.log'), config.stepTimeout, grace);
		if (out.code !== 0) console.log(`WARN: cleanup failed (log: ${join(logs, 'cleanup.log')})`);
	}

	const resultOf = (j: Job): Result => j.result ?? (j.argv.length ? 'NOT-RUN' : 'SKIP');
	if (env.GITHUB_STEP_SUMMARY) {
		const rows = jobs.map((j) => {
			const r = resultOf(j);
			const ran = j.secs === undefined ? '-' : j.secs;
			return `| ${j.step.name} | ${r} | ${ran} | ${j.began === undefined ? '-' : j.began} |`;
		});
		appendFileSync(env.GITHUB_STEP_SUMMARY, ['### gate', '', '| Step | Result | Ran (s) | Waited for a slot (s) |', '| --- | --- | ---: | ---: |', ...rows, '', `Total: ${elapsed()}s`, ''].join('\n'));
	}

	console.log();
	for (const j of jobs) console.log(resultOf(j) === 'SKIP' ? `SKIP ${j.step.name}` : resultOf(j) === 'NOT-RUN' ? `NOT-RUN ${j.step.name}` : `${resultOf(j)} ${j.step.name} (${j.secs ?? 0}s)`);
	const failed = jobs.find((j) => j.result === 'FAIL');
	if (interrupted) return 130;
	if (failed) {
		console.log(`\nFirst failure: ${failed.step.name} (full log: ${failed.log})`);
		for (const line of excerpt(failed.log)) console.log(line);
		return 1;
	}
	if (changed) {
		console.log('GATE PASS (--changed: a loop between edits, not the gate: run it without the flag before handing over)');
		return 0;
	}
	if (skipped.size === 0 && cacheDir && treeHash() === treeBefore) {
		mkdirSync(cacheDir, { recursive: true });
		writeFileSync(join(cacheDir, '_gate-pass'), `${treeBefore}\n`);
	}
	console.log('GATE PASS');
	return 0;
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url))
	process.exitCode = await main(process.argv.slice(2));
