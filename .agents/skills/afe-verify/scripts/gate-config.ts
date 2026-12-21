#!/usr/bin/env node
// The gate's configuration: the `verify:` section of `.agents/skills.config.yaml`, or, when the project has none, the
// GATE_* variables of the first version of this skill (typecheck, lint, build, unit, e2e). Both give the same steps.
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { PARSERS, type Parser } from './gate-parsers.ts';
import { parseConfig } from './yaml-lite.ts';

export const DEFAULT_CONFIG = '.agents/skills.config.yaml';

export interface Step {
	name: string;
	/** Program and arguments. Empty: the step is not configured (a legacy variable that is unset), reported SKIP. */
	command: string[];
	/** Git pathspecs the step reads; a step that passed on the same files and command is not run again. */
	inputs: string[];
	cache: boolean;
	/** With parallel steps: runs alone before the others, which read its output; if it fails the others do not start. */
	first: boolean;
	/** When `jobs` limits the steps: runs alone, before the others (a step that fails under load). */
	heavy: boolean;
	timeout?: number;
	env: Record<string, string>;
	/** After every step ended, a failed step is rerun alone with this command (plus the failures a parser read). */
	retry?: { command: string[]; parser?: Parser };
	/** With --changed: run this instead, or `skip` to leave the step out. */
	changed?: string[] | 'skip';
}

export interface Config {
	steps: Step[];
	jobs: number;
	stepTimeout: number;
	failFast: boolean;
	cleanup?: string[];
	/** The file the steps came from, or `GATE_* variables`. */
	source: string;
}

export class ConfigError extends Error {}

const record = (value: unknown): Record<string, unknown> =>
	value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};

function only(where: string, value: Record<string, unknown>, allowed: string[]): void {
	const extra = Object.keys(value).filter((k) => !allowed.includes(k));
	if (extra.length) throw new ConfigError(`${where}: unknown key ${extra.join(', ')} (allowed: ${allowed.join(', ')})`);
}

const isCommand = (v: unknown): v is string[] =>
	Array.isArray(v) && v.length > 0 && v.every((x) => typeof x === 'string' && x !== '');

function command(where: string, v: unknown): string[] {
	if (!isCommand(v)) throw new ConfigError(`${where}: a command is a list [program, args...] of non-empty strings`);
	return v;
}

function stringMap(where: string, v: unknown): Record<string, string> {
	if (v === undefined) return {};
	const map = record(v);
	if (v === null || typeof v !== 'object' || Array.isArray(v)) throw new ConfigError(`${where}: a map of name: value`);
	return Object.fromEntries(
		Object.entries(map).map(([k, x]) => {
			if (!['string', 'number', 'boolean'].includes(typeof x)) throw new ConfigError(`${where}.${k}: a string, number or boolean`);
			return [k, String(x)];
		})
	);
}

const STEP_KEYS = ['command', 'inputs', 'cache', 'first', 'heavy', 'timeout', 'env', 'retry', 'changed'];

function step(name: string, raw: unknown): Step {
	const where = `verify.steps.${name}`;
	const s = record(raw);
	only(where, s, STEP_KEYS);
	if (s.command === undefined) throw new ConfigError(`${where}: command is required`);
	const flag = (key: string, fallback: boolean) => {
		if (s[key] === undefined) return fallback;
		if (typeof s[key] !== 'boolean') throw new ConfigError(`${where}.${key}: true or false`);
		return s[key] as boolean;
	};
	const inputs = s.inputs ?? ['.'];
	if (!Array.isArray(inputs) || !inputs.length || !inputs.every((p) => typeof p === 'string'))
		throw new ConfigError(`${where}.inputs: a list of git pathspecs`);
	if (s.timeout !== undefined && !(Number.isInteger(s.timeout) && (s.timeout as number) > 0))
		throw new ConfigError(`${where}.timeout: a number of seconds`);
	let retry: Step['retry'];
	if (s.retry !== undefined) {
		const r = record(s.retry);
		only(`${where}.retry`, r, ['command', 'parser']);
		if (r.parser !== undefined && !PARSERS.includes(r.parser as Parser))
			throw new ConfigError(`${where}.retry.parser: one of ${PARSERS.join(', ')}`);
		retry = { command: command(`${where}.retry.command`, r.command), parser: r.parser as Parser | undefined };
	}
	let changed: Step['changed'];
	if (s.changed === 'skip') changed = 'skip';
	else if (s.changed !== undefined) changed = command(`${where}.changed`, s.changed);
	return {
		name,
		command: command(`${where}.command`, s.command),
		inputs: inputs as string[],
		cache: flag('cache', true),
		first: flag('first', false),
		heavy: flag('heavy', false),
		timeout: s.timeout as number | undefined,
		env: stringMap(`${where}.env`, s.env),
		retry,
		changed
	};
}

function fromSection(section: unknown, source: string): Config {
	const v = record(section);
	only('verify', v, ['jobs', 'stepTimeout', 'failFast', 'cleanup', 'steps']);
	const steps = Object.entries(record(v.steps)).map(([name, raw]) => step(name, raw));
	if (!steps.length) throw new ConfigError('verify.steps: at least one step, as { name: { command: [program, args...] } }');
	const positive = (key: string, fallback: number) => {
		if (v[key] === undefined) return fallback;
		if (!Number.isInteger(v[key]) || (v[key] as number) < 1) throw new ConfigError(`verify.${key}: a positive number`);
		return v[key] as number;
	};
	if (v.failFast !== undefined && typeof v.failFast !== 'boolean') throw new ConfigError('verify.failFast: true or false');
	return {
		steps,
		jobs: positive('jobs', 1),
		stepTimeout: positive('stepTimeout', 1500),
		failFast: v.failFast === true,
		cleanup: v.cleanup === undefined ? undefined : command('verify.cleanup', v.cleanup),
		source
	};
}

const words = (text: string | undefined) => (text ?? '').split(/\s+/).filter(Boolean);

/** The first version's interface: GATE_<NAME>, GATE_INPUTS_<NAME>, GATE_RETRY_<NAME>, GATE_<NAME>_CHANGED. */
function fromEnv(env: NodeJS.ProcessEnv): Config {
	const steps = ['typecheck', 'lint', 'build', 'unit', 'e2e'].map((name): Step => {
		const up = name.toUpperCase();
		const retry = words(env[`GATE_RETRY_${up}`]);
		const changed = words(env[`GATE_${up}_CHANGED`]);
		return {
			name,
			command: words(env[`GATE_${up}`]),
			inputs: words(env[`GATE_INPUTS_${up}`]).length ? words(env[`GATE_INPUTS_${up}`]) : ['.'],
			cache: true,
			first: name === 'build',
			heavy: false,
			env: {},
			retry: retry.length ? { command: retry } : undefined,
			// the e2e step is left out of a --changed loop unless the project says what to run
			changed: changed.length ? changed : name === 'e2e' ? 'skip' : undefined
		};
	});
	return { steps, jobs: 1, stepTimeout: 1500, failFast: false, source: 'GATE_* variables' };
}

/** The configuration, with the operational overrides of GATE_JOBS and GATE_STEP_TIMEOUT. */
export function loadConfig(root: string, file: string | undefined, env: NodeJS.ProcessEnv): Config {
	const path = join(root, file ?? DEFAULT_CONFIG);
	let config: Config | undefined;
	if (existsSync(path)) {
		const parsed = record(parseConfig(readFileSync(path, 'utf8'), file ?? DEFAULT_CONFIG));
		if (parsed.verify !== undefined) config = fromSection(parsed.verify, file ?? DEFAULT_CONFIG);
		else if (file) throw new ConfigError(`${file} has no \`verify:\` section`);
	} else if (file) throw new ConfigError(`no such file: ${file}`);
	config ??= fromEnv(env);
	const number = (name: string) => (/^\d+$/.test(env[name] ?? '') ? Number(env[name]) : undefined);
	config.jobs = number('GATE_JOBS') ?? config.jobs;
	config.stepTimeout = number('GATE_STEP_TIMEOUT') ?? config.stepTimeout;
	return config;
}
