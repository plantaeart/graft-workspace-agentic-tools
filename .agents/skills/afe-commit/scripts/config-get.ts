#!/usr/bin/env node
// Reads one value of the project's .agents/skills.config.yaml for a bash script: plain node with type stripping, no
// dependency. This file is copied, byte for byte, into every skill whose scripts read the config (they install
// separately); a repository check keeps the copies equal.
//   node config-get.ts [--file <path>] <section.key>            a scalar as text, a list one item per line,
//                                                                a map as key=value lines; nothing when absent
//   node config-get.ts [--file <path>] --check <section> <k,k>  exit 2 when the section has a key not in the list
// The file is --file, else $SKILLS_CONFIG, else .agents/skills.config.yaml of the current folder. A missing file is an
// unconfigured project: nothing is printed and the exit is 0. Exit 2 on a file it cannot read or a usage error.
import { existsSync, readFileSync, realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { parseConfig } from './yaml-lite.ts';

const USAGE = 'usage: config-get.ts [--file <path>] <section.key> | --check <section> <key,key,...>';
const DEFAULT = '.agents/skills.config.yaml';

const isScalar = (v: unknown) => ['string', 'number', 'boolean'].includes(typeof v);
const text = (v: unknown) => (isScalar(v) ? String(v) : JSON.stringify(v));

export function main(argv: string[], env: NodeJS.ProcessEnv = process.env): number {
	const args = [...argv];
	let file = env.SKILLS_CONFIG || DEFAULT;
	const at = args.indexOf('--file');
	if (at >= 0) file = args.splice(at, 2)[1] ?? '';
	const check = args[0] === '--check';
	if (!file || (check ? args.length !== 3 : args.length !== 1)) {
		console.error(USAGE);
		return 2;
	}
	let root: Record<string, unknown> = {};
	if (existsSync(file)) {
		try {
			const parsed = parseConfig(readFileSync(file, 'utf8'), file);
			if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) root = parsed as Record<string, unknown>;
		} catch (e) {
			console.error(`FAIL: ${e instanceof Error ? e.message : e}`);
			return 2;
		}
	}
	if (check) {
		const [, section, keys] = args;
		const value = root[section!];
		const allowed = keys!.split(',');
		const extra = value && typeof value === 'object' && !Array.isArray(value) ? Object.keys(value).filter((k) => !allowed.includes(k)) : [];
		if (extra.length) {
			console.error(`${section}: unknown key ${extra.join(', ')} (allowed: ${allowed.join(', ')})`);
			return 2;
		}
		return 0;
	}
	let value: unknown = root;
	for (const part of args[0]!.split('.')) {
		value = value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>)[part] : undefined;
	}
	if (value === undefined || value === null) return 0;
	if (Array.isArray(value)) for (const item of value) console.log(text(item));
	else if (typeof value === 'object') for (const [k, v] of Object.entries(value)) console.log(`${k}=${text(v)}`);
	else console.log(text(value));
	return 0;
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url))
	process.exitCode = main(process.argv.slice(2));
