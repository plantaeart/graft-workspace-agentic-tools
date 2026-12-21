#!/usr/bin/env node
// Tests of config-get.ts (node --test): what a bash script gets back from .agents/skills.config.yaml.
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, describe, it } from 'node:test';
import { main } from './config-get.ts';

const dirs: string[] = [];
after(() => dirs.forEach((d) => rmSync(d, { recursive: true, force: true })));

const CONFIG = `# shared by the afe skills
project:
  versionFile: package.json
  tagPrefix: v
  tagVariants: { release: "+release", beta: -beta }
  flag: true
version:
  tool: [bun, pm, version, "{level}", --no-git-tag-version]
  count: 3
`;

function run(args: string[], text: string | null = CONFIG, env: Record<string, string> = {}) {
	const root = mkdtempSync(join(tmpdir(), 'afe-cfg-'));
	dirs.push(root);
	if (text !== null) {
		mkdirSync(join(root, '.agents'), { recursive: true });
		writeFileSync(join(root, '.agents/skills.config.yaml'), text);
	}
	const out: string[] = [];
	const err: string[] = [];
	const log = console.log;
	const error = console.error;
	const cwd = process.cwd();
	console.log = (s = '') => void out.push(String(s));
	console.error = (s = '') => void err.push(String(s));
	process.chdir(root);
	try {
		return { code: main(args, env), out, err };
	} finally {
		process.chdir(cwd);
		console.log = log;
		console.error = error;
	}
}

describe('reading a value', () => {
	it('prints a scalar as text, booleans and numbers included', () => {
		assert.deepEqual(run(['project.tagPrefix']).out, ['v']);
		assert.deepEqual(run(['project.flag']).out, ['true']);
		assert.deepEqual(run(['version.count']).out, ['3']);
	});

	it('prints a list one item per line, so a script can read it into an array', () => {
		assert.deepEqual(run(['version.tool']).out, ['bun', 'pm', 'version', '{level}', '--no-git-tag-version']);
	});

	it('prints a map as key=value lines', () => {
		assert.deepEqual(run(['project.tagVariants']).out, ['release=+release', 'beta=-beta']);
	});

	it('prints nothing, and exits 0, for a key, a section or a file that is not there', () => {
		for (const r of [run(['project.nope']), run(['nope.key']), run(['project.tagPrefix'], null)]) {
			assert.equal(r.code, 0);
			assert.deepEqual(r.out, []);
		}
	});

	it('reads the file named by --file or SKILLS_CONFIG instead of the default', () => {
		const root = mkdtempSync(join(tmpdir(), 'afe-cfg-'));
		dirs.push(root);
		writeFileSync(join(root, 'other.yaml'), 'project:\n  tagPrefix: rel-\n');
		assert.deepEqual(run(['--file', join(root, 'other.yaml'), 'project.tagPrefix']).out, ['rel-']);
		assert.deepEqual(run(['project.tagPrefix'], CONFIG, { SKILLS_CONFIG: join(root, 'other.yaml') }).out, ['rel-']);
	});

	it('fails with exit 2 and the line on a file it cannot read, and on a usage error', () => {
		const bad = run(['project.tagPrefix'], 'project:\n  tagPrefix: &a v\n');
		assert.equal(bad.code, 2);
		assert.match(bad.err.join('\n'), /line 2/);
		assert.equal(run([]).code, 2);
	});
});

describe('--check', () => {
	it('passes a section whose keys are all allowed, or absent', () => {
		assert.equal(run(['--check', 'project', 'versionFile,tagPrefix,tagVariants,flag']).code, 0);
		assert.equal(run(['--check', 'release', 'image']).code, 0);
		assert.equal(run(['--check', 'project', 'x'], null).code, 0);
	});

	it('refuses an unknown key and lists the allowed ones, so a typo never turns a setting off', () => {
		const r = run(['--check', 'project', 'versionFile,tagPrefix,tagVariants']);
		assert.equal(r.code, 2);
		assert.match(r.err.join('\n'), /project: unknown key flag \(allowed: versionFile, tagPrefix, tagVariants\)/);
	});
});
