#!/usr/bin/env node
// Tests of the unit fingerprints on throwaway projects (node --test). The symbol tests need the TypeScript compiler API:
// they use the project's own copy, or the folder in SPEC_TYPESCRIPT; where there is none they are skipped locally and
// fail in CI (CI must not pass a check that never ran).
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { after, describe, it } from 'node:test';
import { loadProject } from './spec-core.ts';
import { loadTypeScript } from './spec-symbols.ts';
import { unitsFor, type Dep } from './spec-units.ts';
import { main } from './spec.ts';

const TEMPLATE = {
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
		kinds: { UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts', style: 'title' } }
	},
	risk: { levels: ['critical', 'high', 'normal'] },
	sections: [
		{ id: 'intent', heading: 'Intent', required: true, kind: 'text' },
		{ id: 'rules', heading: 'Rules', required: true, kind: 'items', prefix: 'R' },
		{ id: 'acceptance', heading: 'Acceptance', required: true, kind: 'items', prefix: 'A' }
	],
	frontmatter: { titleMax: 80, summaryMax: 140 }
};

const dirs: string[] = [];
after(() => dirs.forEach((d) => rmSync(d, { recursive: true, force: true })));

function put(root: string, file: string, text: string): void {
	mkdirSync(dirname(join(root, file)), { recursive: true });
	writeFileSync(join(root, file), text);
}

const spec = (n: number, refs: string[], tests: string[], related: string[] = []) =>
	[
		'---',
		`code: S-CORE-00${n}`,
		'title: "A capability"',
		'type: CORE',
		'status: approved',
		'summary: One line.',
		'refs:',
		...refs.map((r) => `  - ${r}`),
		'related:',
		...related.map((r) => `  - ${r}`),
		'tests:',
		...tests.map((t) => `  - ${t}`),
		'---',
		'',
		'## Intent',
		'',
		'Why.',
		'',
		'## Rules',
		'',
		'- R1 When x, the system shall y.',
		'',
		'## Acceptance',
		'',
		`- A1 (R1) Given a, When b, Then c. [${tests.join(', ')}]`,
		''
	].join('\n');

/** A project whose one test (T-UNIT-001) is in src/t.test.ts and whose spec refs `refs`. */
function project(files: Record<string, string>, refs: string[] = ['src/main.ts']): string {
	const root = mkdtempSync(join(tmpdir(), 'afe-units-'));
	dirs.push(root);
	put(root, 'specs/spec-template.json', JSON.stringify(TEMPLATE));
	put(root, 'specs/core/S-CORE-001.md', spec(1, refs, ['T-UNIT-001']));
	for (const [file, text] of Object.entries(files)) put(root, file, text);
	return root;
}

interface Snap {
	[unit: string]: { role: string; own: string; closure: string };
}
function snap(root: string, files = false): Snap {
	const report = unitsFor(loadProject(root), { codes: ['T-UNIT-001'], files });
	return Object.fromEntries(
		report.tests['T-UNIT-001']!.deps.map((d: Dep) => [d.unit, { role: d.role, own: d.own, closure: d.closure }])
	);
}

const hasTs = (root: string) => loadTypeScript(root) !== undefined;
const symbolTest = (name: string, body: () => void) =>
	it(name, { skip: !hasTs(tmpdir()) && !process.env.CI ? 'TypeScript not found (set SPEC_TYPESCRIPT)' : false }, () => {
		assert.ok(hasTs(tmpdir()), 'TypeScript must be found in CI (SPEC_TYPESCRIPT)');
		body();
	});

describe('whole files (no TypeScript needed)', () => {
	const files = {
		'src/t.test.ts': "import { b } from './b.ts';\nit('T-UNIT-001 b', () => b);\n",
		'src/b.ts': "import { a } from './a.ts';\nexport const b = a + 1;\n",
		'src/a.ts': 'export const a = 1;\n',
		'src/main.ts': 'export const main = 1;\n'
	};

	it('lists the test file and its spec as own, the files it imports as use, the spec refs as ref', () => {
		const s = snap(project(files), true);
		assert.equal(s['src/t.test.ts']!.role, 'own');
		assert.equal(s['specs/core/S-CORE-001.md']!.role, 'own');
		assert.equal(s['src/b.ts']!.role, 'use');
		assert.equal(s['src/main.ts']!.role, 'ref');
		assert.equal(s['src/a.ts'], undefined, 'a is reached through b: a connection, not a direct use');
	});

	it('is stable, and a change to a connected file moves the closure of the file that uses it, not its own hash', () => {
		const root = project(files);
		const before = snap(root, true);
		assert.deepEqual(snap(root, true), before);
		put(root, 'src/a.ts', 'export const a = 2;\n');
		const after = snap(root, true);
		assert.equal(after['src/b.ts']!.own, before['src/b.ts']!.own);
		assert.notEqual(after['src/b.ts']!.closure, before['src/b.ts']!.closure);
		assert.equal(after['src/main.ts']!.closure, before['src/main.ts']!.closure);
	});

	it('a change to the used file moves its own hash; a deleted ref is `gone`', () => {
		const root = project(files);
		const before = snap(root, true);
		put(root, 'src/b.ts', "import { a } from './a.ts';\nexport const b = a + 2;\n");
		assert.notEqual(snap(root, true)['src/b.ts']!.own, before['src/b.ts']!.own);
		rmSync(join(root, 'src/main.ts'));
		assert.equal(snap(root, true)['src/main.ts']!.own, 'gone');
	});

	it('a folder in refs is one unit that changes with any file in it', () => {
		const root = project(files, ['lib']);
		put(root, 'lib/x.md', 'x\n');
		const before = snap(root, true)['lib/']!;
		assert.equal(before.role, 'ref');
		put(root, 'lib/y.md', 'y\n');
		assert.notEqual(snap(root, true)['lib/']!.own, before.own);
	});

	it('the specs listed in related are connections: their file and refs, role related', () => {
		const root = project(files);
		put(root, 'specs/core/S-CORE-002.md', spec(2, ['src/other.ts'], ['T-UNIT-002']));
		put(root, 'src/other.ts', 'export const o = 1;\n');
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['src/main.ts'], ['T-UNIT-001'], ['S-CORE-002']));
		const s = snap(root, true);
		assert.equal(s['specs/core/S-CORE-002.md']!.role, 'related');
		assert.equal(s['src/other.ts']!.role, 'related');
	});

	it('reports a code that no test defines instead of failing', () => {
		const root = project(files);
		const report = unitsFor(loadProject(root), { codes: ['T-UNIT-001', 'T-UNIT-099'], files: true });
		assert.deepEqual(report.missing, ['T-UNIT-099']);
		assert.deepEqual(Object.keys(report.tests), ['T-UNIT-001']);
	});

	it('the units command prints the report as JSON', () => {
		const root = project(files);
		const lines: string[] = [];
		const log = console.log;
		console.log = (s: string) => void lines.push(s);
		try {
			assert.equal(main(['--root', root, 'units', '--codes', 'T-UNIT-001', '--files']), 0);
		} finally {
			console.log = log;
		}
		const report = JSON.parse(lines.join('\n'));
		assert.equal(report.precision, 'file');
		assert.ok(report.tests['T-UNIT-001'].deps.length >= 3);
	});
});

describe('symbols (needs the TypeScript compiler API)', () => {
	const lib = 'export function foo() {\n  return 1;\n}\nexport function bar() {\n  return 2;\n}\n';
	const used = "import { foo } from './lib.ts';\nit('T-UNIT-001 x', () => foo());\n";

	symbolTest('the precision is symbol, and a test depends on the symbols it uses, not the whole file', () => {
		const root = project({ 'src/t.test.ts': used, 'src/lib.ts': lib, 'src/main.ts': 'export {};\n' });
		const report = unitsFor(loadProject(root), { codes: ['T-UNIT-001'] });
		assert.equal(report.precision, 'symbol');
		const s = snap(root);
		assert.equal(s['src/lib.ts#foo']!.role, 'use');
		assert.equal(s['src/lib.ts#bar'], undefined);
		assert.equal(s['src/lib.ts'], undefined);
	});

	symbolTest('a spec ref the test already uses by symbol does not make the whole file a dependency', () => {
		const root = project({ 'src/t.test.ts': used, 'src/lib.ts': lib, 'src/main.ts': 'export {};\n' }, ['src/lib.ts', 'src/main.ts']);
		const before = snap(root);
		assert.equal(before['src/lib.ts'], undefined);
		assert.equal(before['src/main.ts']!.role, 'ref');
		put(root, 'src/lib.ts', lib.replace('return 2;', 'return 22;'));
		assert.deepEqual(snap(root), before);
	});

	symbolTest('changing a symbol the test does not use changes nothing; changing the one it uses changes it', () => {
		const root = project({ 'src/t.test.ts': used, 'src/lib.ts': lib, 'src/main.ts': 'export {};\n' });
		const before = snap(root);
		put(root, 'src/lib.ts', lib.replace('return 2;', 'return 22;'));
		assert.deepEqual(snap(root), before);
		put(root, 'src/lib.ts', lib.replace('return 1;', 'return 11;'));
		const after = snap(root);
		assert.notEqual(after['src/lib.ts#foo']!.own, before['src/lib.ts#foo']!.own);
		assert.notEqual(after['src/lib.ts#foo']!.closure, before['src/lib.ts#foo']!.closure);
	});

	symbolTest('your example: File 2 uses File 1 foo; foo changes, File 2 baz is a connection (closure only)', () => {
		const root = project({
			'src/t.test.ts': "import { baz } from './file2.ts';\nit('T-UNIT-001 x', () => baz());\n",
			'src/file2.ts': "import { foo } from './file1.ts';\nexport function baz() {\n  return foo() + 1;\n}\nexport function other() {\n  return 0;\n}\n",
			'src/file1.ts': 'export function foo() {\n  return 1;\n}\nexport function unrelated() {\n  return 9;\n}\n',
			'src/main.ts': 'export {};\n'
		});
		const before = snap(root);
		put(root, 'src/file1.ts', 'export function foo() {\n  return 100;\n}\nexport function unrelated() {\n  return 9;\n}\n');
		const after = snap(root);
		assert.equal(after['src/file2.ts#baz']!.own, before['src/file2.ts#baz']!.own);
		assert.notEqual(after['src/file2.ts#baz']!.closure, before['src/file2.ts#baz']!.closure);
		put(root, 'src/file1.ts', 'export function foo() {\n  return 100;\n}\nexport function unrelated() {\n  return 10;\n}\n');
		assert.deepEqual(snap(root), after, 'an unrelated export of file 1 changes nothing for the test');
	});

	symbolTest('a same-file helper the symbol calls is part of its closure', () => {
		const withHelper = (n: number) =>
			`function helper() {\n  return ${n};\n}\nexport function foo() {\n  return helper();\n}\n`;
		const root = project({ 'src/t.test.ts': used, 'src/lib.ts': withHelper(1), 'src/main.ts': 'export {};\n' });
		const before = snap(root);
		put(root, 'src/lib.ts', withHelper(2));
		const after = snap(root);
		assert.equal(after['src/lib.ts#foo']!.own, before['src/lib.ts#foo']!.own);
		assert.notEqual(after['src/lib.ts#foo']!.closure, before['src/lib.ts#foo']!.closure);
	});

	symbolTest('comments and formatting change nothing', () => {
		const root = project({ 'src/t.test.ts': used, 'src/lib.ts': lib, 'src/main.ts': 'export {};\n' });
		const before = snap(root);
		put(root, 'src/lib.ts', `// a note\nexport function foo() { return 1; }\n\n/* more */ export function bar() {\n\n\treturn 2; // two\n}\n`);
		assert.deepEqual(snap(root), before);
	});

	symbolTest('follows a barrel re-export, and a namespace import by property', () => {
		const root = project({
			'src/t.test.ts': "import { foo } from './index.ts';\nimport * as lib from './lib.ts';\nit('T-UNIT-001 x', () => foo() + lib.bar());\n",
			'src/index.ts': "export { foo } from './lib.ts';\n",
			'src/lib.ts': lib,
			'src/main.ts': 'export {};\n'
		});
		const s = snap(root);
		assert.ok(s['src/lib.ts#foo'] && s['src/lib.ts#bar']);
		assert.equal(s['src/lib.ts'], undefined);
	});

	symbolTest('an unused import is no dependency; a type-only import neither', () => {
		const root = project({
			'src/t.test.ts': "import { foo, bar } from './lib.ts';\nimport type { Shape } from './types.ts';\nit('T-UNIT-001 x', () => foo());\n",
			'src/lib.ts': lib,
			'src/types.ts': 'export interface Shape {\n  a: number;\n}\n',
			'src/main.ts': 'export {};\n'
		});
		const s = snap(root);
		assert.ok(s['src/lib.ts#foo']);
		assert.equal(s['src/lib.ts#bar'], undefined);
		assert.equal(Object.keys(s).some((u) => u.includes('types.ts')), false);
	});

	symbolTest('a statement that runs when the file loads is part of every symbol of that file', () => {
		const file = (n: number) => `${lib}register(${n});\n`;
		const root = project({ 'src/t.test.ts': used, 'src/lib.ts': file(1), 'src/main.ts': 'export {};\n' });
		const before = snap(root);
		put(root, 'src/lib.ts', file(2));
		const after = snap(root);
		assert.equal(after['src/lib.ts#foo']!.own, before['src/lib.ts#foo']!.own);
		assert.notEqual(after['src/lib.ts#foo']!.closure, before['src/lib.ts#foo']!.closure);
	});

	symbolTest('files that import each other do not loop, and share a change', () => {
		const root = project({
			'src/t.test.ts': "import { ping } from './ping.ts';\nit('T-UNIT-001 x', () => ping(1));\n",
			'src/ping.ts': "import { pong } from './pong.ts';\nexport function ping(n: number): number {\n  return n ? pong(n - 1) : 0;\n}\n",
			'src/pong.ts': "import { ping } from './ping.ts';\nexport function pong(n: number): number {\n  return ping(n);\n}\n",
			'src/main.ts': 'export {};\n'
		});
		const before = snap(root);
		put(root, 'src/pong.ts', "import { ping } from './ping.ts';\nexport function pong(n: number): number {\n  return ping(n) + 1;\n}\n");
		assert.notEqual(snap(root)['src/ping.ts#ping']!.closure, before['src/ping.ts#ping']!.closure);
	});

	symbolTest('a non-script file (json) is a whole-file unit, and a tsconfig path alias resolves', () => {
		const root = project({
			'tsconfig.json': '{ // a comment\n "compilerOptions": { "baseUrl": ".", "paths": { "$lib/*": ["src/lib/*"], }, }, }\n',
			'src/t.test.ts': "import data from './data.json';\nimport { foo } from '$lib/lib.ts';\nit('T-UNIT-001 x', () => foo() + data.n);\n",
			'src/data.json': '{ "n": 1 }\n',
			'src/lib/lib.ts': lib,
			'src/main.ts': 'export {};\n'
		});
		const s = snap(root);
		assert.ok(s['src/data.json']);
		assert.ok(s['src/lib/lib.ts#foo']);
	});
});
