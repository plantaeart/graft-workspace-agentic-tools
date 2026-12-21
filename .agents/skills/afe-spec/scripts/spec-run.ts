#!/usr/bin/env node
// Turns a selection (spec-select.ts) into the commands of the project's test runners, and runs them. The runners are
// data in the template: `runners: { NAME: { command, byCode, env, prepare, groups } }`, and a test kind names its
// runner. The tool never knows vitest, playwright or pytest: it builds argv lists and spawns them.
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import type { Project } from './spec-core.ts';
import { under } from './spec-graph.ts';
import type { Plan, Selected } from './spec-select.ts';

export interface Invocation {
	runner: string;
	/** The group of the runner this belongs to; none when the runner has no groups. */
	group?: string;
	argv: string[];
	env: Record<string, string>;
	files: string[];
	/** Every test of `files` runs (otherwise only the codes of the selection, by filter). */
	whole: boolean;
}

export interface Prepare {
	runner: string;
	command: string[];
	skipIfEnv?: string;
	setEnv?: Record<string, string>;
}

export interface RunPlan {
	prepare: Prepare[];
	invocations: Invocation[];
}

const labelOf = (i: { runner: string; group?: string }) => (i.group ? `${i.runner}:${i.group}` : i.runner);

/** The commands for a selection: files of a whole-file selection by name, the others by one filter over their codes. */
export function runPlan(project: Project, plan: Plan): RunPlan {
	const { runners, testCode } = project.template;
	if (!runners) throw new Error('the template declares no `runners`: add them to run tests from the selection');
	const runnerOf = (kind: string): string => {
		const name = testCode.kinds[kind]?.runner;
		if (!name) throw new Error(`kind ${kind} has no runner: set \`runner\` on the kind in the template`);
		return name;
	};
	const filesOfRunner = (runner: string) =>
		new Set(project.tests.filter((t) => runnerOf(t.kind) === runner).map((t) => t.file));

	const selected = new Map<string, Selected[]>();
	for (const s of plan.tests) {
		const runner = runnerOf(s.kind);
		selected.set(runner, [...(selected.get(runner) ?? []), s]);
	}

	const out: RunPlan = { prepare: [], invocations: [] };
	for (const [runner, def] of Object.entries(runners)) {
		const chosen = selected.get(runner);
		if (!chosen) continue;
		if (def.prepare) out.prepare.push({ runner, ...def.prepare });

		const groups = Object.entries(def.groups ?? {});
		const lanes = new Map<string | undefined, Selected[]>();
		for (const s of chosen) {
			let lane: string | undefined;
			if (groups.length) {
				const named = groups.find(([, g]) => g.files?.some((f) => under(s.file, f)));
				lane = (named ?? groups.find(([, g]) => g.rest))?.[0];
				if (!lane) throw new Error(`no group takes ${s.file}: list it in a group's files of runner ${runner}, or give one group \`rest: true\``);
			}
			lanes.set(lane, [...(lanes.get(lane) ?? []), s]);
		}
		const order = groups.length ? groups.map(([name]) => name) : [undefined];
		const every = filesOfRunner(runner);
		for (const group of order) {
			const files = lanes.get(group);
			if (!files) continue;
			const env = { ...def.env, ...(group ? def.groups![group]!.env : undefined) };
			// A runner that cannot filter by title runs the whole file: more than asked, never less.
			const filterable = !!def.byCode;
			const whole = files.filter((s) => s.whole || !filterable);
			const partial = files.filter((s) => !s.whole && filterable);
			if (whole.length) {
				const everything = !group && !partial.length && whole.length === every.size;
				const names = everything ? [] : whole.map((s) => s.file);
				out.invocations.push({ runner, group, argv: [...def.command, ...names], env, files: names, whole: true });
			}
			if (partial.length) {
				const pattern = `(?:${[...new Set(partial.flatMap((s) => s.codes))].join('|')})(?!\\d)`;
				const names = partial.map((s) => s.file);
				const filter = def.byCode!.map((arg) => arg.replaceAll('{pattern}', pattern));
				out.invocations.push({ runner, group, argv: [...def.command, ...names, ...filter], env, files: names, whole: false });
			}
		}
	}
	return out;
}

const quote = (s: string) => (/^[A-Za-z0-9_@%+=:,./-]+$/.test(s) ? s : `'${s.replaceAll("'", "'\\''")}'`);
const shell = (env: Record<string, string>, argv: string[]) => {
	const vars = Object.entries(env).map(([k, v]) => `${k}=${quote(v)}`);
	return `${vars.length ? `env ${vars.join(' ')} ` : ''}${argv.map(quote).join(' ')}`;
};

/** One line per command, behind its label, ready to paste in a shell. */
export function renderRun(rp: RunPlan): string {
	const lines = rp.prepare.map(
		(p) => `${p.runner}:prepare  ${shell({}, p.command)}${p.skipIfEnv ? `  (skipped when ${p.skipIfEnv} is set)` : ''}`
	);
	for (const i of rp.invocations) lines.push(`${labelOf(i)}  ${shell(i.env, i.argv)}`);
	return lines.join('\n');
}

function spawnLines(argv: string[], env: NodeJS.ProcessEnv, cwd: string, label: string, sink: (line: string) => void): Promise<number> {
	const { promise, resolve } = Promise.withResolvers<number>();
	const child = spawn(argv[0]!, argv.slice(1), { cwd, env, stdio: ['ignore', 'pipe', 'pipe'] });
	for (const stream of [child.stdout, child.stderr])
		createInterface({ input: stream }).on('line', (line) => sink(`[${label}] ${line}`));
	child.on('error', (e) => {
		sink(`[${label}] cannot run ${argv[0]}: ${e.message}`);
		resolve(1);
	});
	child.on('close', (code) => resolve(code ?? 1));
	return promise;
}

export interface RunOptions {
	/** Receives every output line, prefixed with its lane; default prints. */
	sink?: (line: string) => void;
	/** Added to the environment of every command (the invocation's own `env` wins). */
	env?: Record<string, string>;
}

/**
 * Runs the plan: per runner, its prepare step first (once, unless `skipIfEnv` is set), then its groups at the same
 * time, each group's commands one after the other, stopping at the first failure. Every runner runs; the exit code is
 * the first non-zero one.
 */
export async function run(root: string, rp: RunPlan, opts: RunOptions = {}): Promise<number> {
	const sink = opts.sink ?? ((line: string) => console.log(line));
	const base = { ...process.env, ...opts.env };
	let code = 0;
	for (const runner of new Set(rp.invocations.map((i) => i.runner))) {
		const prep = rp.prepare.find((p) => p.runner === runner);
		let extra: Record<string, string> = {};
		if (prep && !(prep.skipIfEnv && base[prep.skipIfEnv])) {
			const c = await spawnLines(prep.command, base, root, `${runner}:prepare`, sink);
			if (c) {
				code ||= c;
				continue;
			}
			extra = prep.setEnv ?? {};
		}
		const lanes = new Map<string, Invocation[]>();
		for (const i of rp.invocations.filter((i) => i.runner === runner))
			lanes.set(labelOf(i), [...(lanes.get(labelOf(i)) ?? []), i]);
		const results = await Promise.all(
			[...lanes].map(async ([label, list]) => {
				for (const i of list) {
					const c = await spawnLines(i.argv, { ...base, ...extra, ...i.env }, root, label, sink);
					if (c) return c;
				}
				return 0;
			})
		);
		code ||= results.find((c) => c) ?? 0;
	}
	return code;
}
