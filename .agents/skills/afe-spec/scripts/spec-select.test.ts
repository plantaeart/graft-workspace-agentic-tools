#!/usr/bin/env node
// Tests of the file graph, the test selection and the context page, on throwaway projects (node --test).
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { after, describe, it } from 'node:test';
import { loadProject } from './spec-core.ts';
import { contextPack, testRange } from './spec-context.ts';
import { selectTests, type Plan } from './spec-select.ts';
import { main } from './spec.ts';

const template = (select: object = { hub: 1 }) => ({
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
		kinds: {
			UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts', style: 'title' },
			E2E: { description: 'e2e', roots: ['e2e'], suffix: '.e2e.ts', style: 'title' },
			PY: { description: 'python', roots: ['tests'], suffix: '.py', style: 'name' }
		}
	},
	risk: { levels: ['critical', 'high', 'normal'] },
	sections: [
		{ id: 'intent', heading: 'Intent', required: true, kind: 'text' },
		{ id: 'rules', heading: 'Rules', required: true, kind: 'items', prefix: 'R' },
		{ id: 'acceptance', heading: 'Acceptance', required: true, kind: 'items', prefix: 'A' }
	],
	frontmatter: { titleMax: 80, summaryMax: 140 },
	select
});

const dirs: string[] = [];
after(() => dirs.forEach((d) => rmSync(d, { recursive: true, force: true })));

function put(root: string, file: string, text: string): void {
	mkdirSync(dirname(join(root, file)), { recursive: true });
	writeFileSync(join(root, file), text);
}

const spec = (n: number, refs: string[], tests: string[], risk?: string) =>
	[
		'---',
		`code: S-CORE-00${n}`,
		'title: "A capability"',
		'type: CORE',
		'status: implemented',
		'summary: One line.',
		...(risk ? [`risk: ${risk}`] : []),
		'refs:',
		...refs.map((r) => `  - ${r}`),
		'related:',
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

/** src/a.ts <- src/b.ts <- src/b.test.ts (T-UNIT-001); src/a.test.ts (T-UNIT-002); src/c.ts <- src/c.test.ts (T-UNIT-003). */
function base(select?: object): string {
	const root = mkdtempSync(join(tmpdir(), 'afe-select-'));
	dirs.push(root);
	put(root, 'specs/spec-template.json', JSON.stringify(template(select)));
	put(root, 'src/a.ts', 'export const a = 1;\n');
	put(root, 'src/b.ts', "import { a } from './a.ts';\nexport const b = a + 1;\n");
	put(root, 'src/c.ts', 'export const c = 3;\n');
	put(root, 'src/b.test.ts', "import { b } from './b.ts';\nit('T-UNIT-001 b', () => b);\n");
	put(root, 'src/a.test.ts', "import { a } from './a';\nit('T-UNIT-002 a', () => a);\n");
	put(root, 'src/c.test.ts', "import { c } from './c.ts';\nit('T-UNIT-003 c', () => c);\n");
	return root;
}

const plan = (root: string, paths: string[], extra: object = {}) =>
	selectTests(loadProject(root), { paths, ...extra });
const files = (p: Plan) => p.tests.map((t) => t.file);

describe('selection by imports', () => {
	it('selects the test files that import the changed file, directly or through another file', () => {
		assert.deepEqual(files(plan(base(), ['src/a.ts'])), ['src/a.test.ts', 'src/b.test.ts']);
	});

	it('leaves out tests that cannot reach the change', () => {
		assert.deepEqual(files(plan(base(), ['src/c.ts'])), ['src/c.test.ts']);
	});

	it('does not follow `import type`, nor a path written in a comment', () => {
		const root = base();
		put(root, 'src/e.ts', "import type { a } from './a.ts';\n// see ./c.ts for details\nexport const e = 1;\n");
		put(root, 'src/e.test.ts', "import { e } from './e.ts';\nit('T-UNIT-004 e', () => e);\n");
		assert.deepEqual(files(plan(root, ['src/a.ts'])), ['src/a.test.ts', 'src/b.test.ts']);
		assert.deepEqual(files(plan(root, ['src/c.ts'])), ['src/c.test.ts']);
	});

	it('resolves a package.json import alias', () => {
		const root = base();
		put(root, 'package.json', JSON.stringify({ imports: { '#lib/*': './src/*' } }));
		put(root, 'src/d.test.ts', "import { c } from '#lib/c.ts';\nit('T-UNIT-004 d', () => c);\n");
		assert.deepEqual(files(plan(root, ['src/c.ts'])), ['src/c.test.ts', 'src/d.test.ts']);
	});

	it('selects every test when a project-wide file changed', () => {
		const root = base({ hub: 1, full: ['package.json'] });
		const p = plan(root, ['package.json']);
		assert.equal(p.tests.length, 3);
		assert.match(p.notes.join('\n'), /project-wide/);
	});

	it('a file reached by most test files is a hub: only the files naming it, plus high-risk tests among the rest', () => {
		const root = base({ hub: 0.5, hubTier: 'high' });
		put(root, 'src/k.ts', 'export const k = 1;\n');
		put(root, 'src/a.ts', "import { k } from './k.ts';\nexport const a = k;\n");
		put(root, 'src/c.ts', "import { k } from './k.ts';\nexport const c = k;\n");
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['src/b.ts'], ['T-UNIT-001'], 'high'));
		// k reaches a.test, b.test (through a) and c.test: 3 of 3 test files, a hub
		const hub = plan(root, ['src/k.ts']);
		assert.deepEqual(hub.tests.filter((t) => t.whole).map((t) => t.file), []);
		assert.deepEqual(hub.tests.flatMap((t) => t.codes), ['T-UNIT-001']);
		assert.match(hub.notes.join('\n'), /is a hub/);
		const wide = plan(root, ['src/k.ts'], { transitive: true });
		assert.equal(wide.tests.length, 3);
	});
});

describe('selection by specs', () => {
	it('adds the tests of a spec whose refs cover the change, even with no import link', () => {
		const root = base();
		put(root, 'docs/rules.md', 'rules\n');
		put(root, 'src/d.test.ts', "it('T-UNIT-004 d', () => 1);\nit('T-UNIT-005 e', () => 1);\n");
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['docs/rules.md'], ['T-UNIT-004']));
		const p = plan(root, ['docs/rules.md']);
		assert.deepEqual(p.tests, [
			{ kind: 'UNIT', file: 'src/d.test.ts', codes: ['T-UNIT-004'], whole: false }
		]);
	});

	it('a folder in refs covers the files under it, and a removed spec covers nothing', () => {
		const root = base();
		put(root, 'src/d.test.ts', "it('T-UNIT-004 d', () => 1);\n");
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['lib'], ['T-UNIT-004']));
		put(root, 'lib/x.md', 'x\n');
		assert.deepEqual(plan(root, ['lib/x.md']).tests.map((t) => t.codes), [['T-UNIT-004']]);
		put(root, 'specs/core/S-CORE-001.md', '---\ncode: S-CORE-001\ntitle: "t"\ntype: CORE\nstatus: removed\nsummary: s\nreason: "gone"\n---\n');
		assert.deepEqual(plan(root, ['lib/x.md']).tests, []);
	});

	it('--tier keeps the tests of that risk and above; --kind keeps a kind', () => {
		const root = base();
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['src/a.ts'], ['T-UNIT-002'], 'critical'));
		const tiered = plan(root, ['src/a.ts'], { tier: 'critical' });
		assert.deepEqual(tiered.tests.flatMap((t) => t.codes), ['T-UNIT-002']);
		put(root, 'e2e/flow.e2e.ts', "import { a } from '../src/a.ts';\nit('T-E2E-001 flow', () => a);\n");
		assert.deepEqual(files(plan(root, ['src/a.ts'], { kinds: ['e2e'] })), ['e2e/flow.e2e.ts']);
	});

	it('says why when nothing is selected, and rejects an unknown tier', () => {
		const root = base();
		assert.match(plan(root, []).notes.join('\n'), /no changed file/);
		put(root, 'notes.txt', 'x\n');
		assert.match(plan(root, ['notes.txt']).notes.join('\n'), /only typecheck and lint cover it/);
		assert.throws(() => plan(root, ['src/a.ts'], { tier: 'nope' }), /unknown tier/);
	});

	it('names a deleted path instead of failing', () => {
		assert.match(plan(base(), ['src/gone.ts']).notes.join('\n'), /gone from disk/);
	});
});

describe('command line', () => {
	it('tests --json prints the plan for the given paths, and exits 0', () => {
		const root = base();
		const lines: string[] = [];
		const log = console.log;
		console.log = (s: string) => void lines.push(s);
		try {
			assert.equal(main(['--root', root, 'tests', 'src/c.ts', '--json']), 0);
		} finally {
			console.log = log;
		}
		assert.deepEqual(
			(JSON.parse(lines.join('\n')) as Plan).tests.map((t) => t.file),
			['src/c.test.ts']
		);
	});
});

describe('context', () => {
	const withSpec = () => {
		const root = base();
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['src/b.ts'], ['T-UNIT-001']));
		return loadProject(root);
	};

	it('a spec code gives its rules and the file and lines of the test that proves each', () => {
		const text = contextPack(withSpec(), 'S-CORE-001');
		assert.match(text, /S-CORE-001 \[implemented, normal\]/);
		assert.match(text, /- R1 When x, the system shall y\./);
		assert.match(text, /A1 \(R1\): T-UNIT-001 src\/b\.test\.ts:2-2/);
	});

	it('a test code gives its lines and the specs that name it', () => {
		const text = contextPack(withSpec(), 'T-UNIT-001');
		assert.match(text, /read it with: read src\/b\.test\.ts:2-2/);
		assert.match(text, /## S-CORE-001/);
	});

	it('a path gives the test files that reach it and the specs that cover it', () => {
		const text = contextPack(withSpec(), 'src/a.ts');
		assert.match(text, /test files that reach it \(2\): src\/a\.test\.ts, src\/b\.test\.ts/);
		assert.match(text, /no spec lists it in refs/);
	});

	it('refuses an unknown code', () => {
		assert.throws(() => contextPack(withSpec(), 'S-CORE-099'), /no live spec/);
		assert.throws(() => contextPack(withSpec(), 'T-UNIT-099'), /no test/);
	});
});

describe('testRange', () => {
	it('title style: from the it( line to the line that closes it, also when the title wraps', () => {
		const root = mkdtempSync(join(tmpdir(), 'afe-select-'));
		dirs.push(root);
		put(root, 'a.test.ts', "describe('x', () => {\n\tit('T-UNIT-001 a', () => {\n\t\texpect(1).toBe(1);\n\t});\n});\n");
		assert.deepEqual(testRange(root, 'a.test.ts', 2, 'title'), [2, 4]);
		put(root, 'b.test.ts', "it(\n\t'T-UNIT-001 a long title',\n\t() => {\n\t\tdo();\n\t}\n);\n");
		assert.deepEqual(testRange(root, 'b.test.ts', 2, 'title')[0], 1);
	});

	it('name style: the function and its deeper lines, up to the next line at its indentation', () => {
		const root = mkdtempSync(join(tmpdir(), 'afe-select-'));
		dirs.push(root);
		put(root, 't.py', 'def test_t_py_001_a():\n    x = 1\n\n    assert x\n\n\ndef test_t_py_002_b():\n    pass\n');
		assert.deepEqual(testRange(root, 't.py', 1, 'name'), [1, 4]);
	});
});

describe('a test kind with a `runSuffix`', () => {
	/** e2e/helper.ts defines T-E2E-001 and imports src/a.ts; e2e/a.e2e.ts imports the helper; e2e/b.e2e.ts is alone. */
	function withHelper(): string {
		const root = base();
		const t = template();
		const kinds = { ...t.testCode.kinds, E2E: { ...t.testCode.kinds.E2E, suffix: '.ts', runSuffix: '.e2e.ts' } };
		put(root, 'specs/spec-template.json', JSON.stringify({ ...t, testCode: { ...t.testCode, kinds } }));
		put(root, 'e2e/helper.ts', "import { a } from '../src/a.ts';\nexport const shared = () => it('T-E2E-001 shared', () => a);\n");
		put(root, 'e2e/a.e2e.ts', "import { shared } from './helper.ts';\nshared();\nit('T-E2E-002 own', () => 1);\n");
		put(root, 'e2e/b.e2e.ts', "it('T-E2E-003 b', () => 1);\n");
		return root;
	}
	const e2eFiles = (p: Plan) => files(p).filter((f) => f.startsWith('e2e/'));

	it('a change reaching a helper selects the files that run it, never the helper', () => {
		assert.deepEqual(e2eFiles(plan(withHelper(), ['src/a.ts'])), ['e2e/a.e2e.ts']);
	});

	it('a test defined in a helper runs by code inside the files that import it', () => {
		const root = withHelper();
		put(root, 'docs/x.md', 'x\n');
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['docs/x.md'], ['T-E2E-001']));
		const p = plan(root, ['docs/x.md']);
		assert.deepEqual(p.tests.filter((t) => t.kind === 'E2E').map((t) => [t.file, t.codes, t.whole]), [['e2e/a.e2e.ts', ['T-E2E-001'], false]]);
	});

	it('--all selects the files that run, and says so when a helper test has no file to run in', () => {
		const root = withHelper();
		assert.deepEqual(e2eFiles(plan(root, [], { all: true })), ['e2e/a.e2e.ts', 'e2e/b.e2e.ts']);
		put(root, 'e2e/lonely.ts', "it('T-E2E-009 lonely', () => 1);\n");
		put(root, 'docs/y.md', 'y\n');
		put(root, 'specs/core/S-CORE-002.md', spec(2, ['docs/y.md'], ['T-E2E-009']));
		const p = plan(root, ['docs/y.md']);
		assert.deepEqual(e2eFiles(p), []);
		assert.match(p.notes.join('\n'), /T-E2E-009 is defined in e2e\/lonely\.ts, which no file that runs imports/);
	});
});

describe('rules a project declares in `select`', () => {
	const e2e = (root: string) => {
		put(root, 'e2e/a.e2e.ts', "it('T-E2E-001 a', () => 1);\n");
		put(root, 'e2e/b.e2e.ts', "it('T-E2E-002 b', () => 1);\n");
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['docs/a.md'], ['T-E2E-001'], 'high'));
		put(root, 'specs/core/S-CORE-002.md', spec(2, ['docs/b.md'], ['T-E2E-002']));
	};
	const shape = (p: Plan) => p.tests.map((t) => [t.file, t.codes, t.whole]);

	it('an app entry point runs the tests of the listed kinds at the listed risk and above', () => {
		const root = base({ hub: 1, shell: { paths: ['src/entry.ts'], tier: 'high', kinds: ['E2E'] } });
		put(root, 'src/entry.ts', 'export const entry = 1;\n');
		e2e(root);
		const p = plan(root, ['src/entry.ts']);
		assert.deepEqual(shape(p), [['e2e/a.e2e.ts', ['T-E2E-001'], false]]);
		assert.match(p.notes.join('\n'), /src\/entry\.ts is an app entry point/);
	});

	it('a file under `fallback` that no test and no spec reaches is treated like an entry point', () => {
		const root = base({ hub: 1, shell: { paths: [], tier: 'high', fallback: ['src/routes/'], kinds: ['E2E'] } });
		put(root, 'src/routes/api.ts', 'export const api = 1;\n');
		e2e(root);
		const p = plan(root, ['src/routes/api.ts']);
		assert.deepEqual(shape(p), [['e2e/a.e2e.ts', ['T-E2E-001'], false]]);
		assert.match(p.notes.join('\n'), /no test or spec reaches src\/routes\/api\.ts, a route/);
	});

	it('a change to the harness of a kind runs every test file of that kind, whole', () => {
		const root = base({ hub: 1, harness: { E2E: ['e2e/fixtures/'] } });
		put(root, 'e2e/fixtures/x.json', '{}\n');
		e2e(root);
		const p = plan(root, ['e2e/fixtures/x.json']);
		assert.deepEqual(shape(p), [
			['e2e/a.e2e.ts', ['T-E2E-001'], true],
			['e2e/b.e2e.ts', ['T-E2E-002'], true]
		]);
		assert.match(p.notes.join('\n'), /harness of E2E changed/);
	});

	it('a file in `ordered`, or any file with `whole`, runs whole even when only some of its tests were chosen', () => {
		const root = base({ hub: 1, ordered: ['src/d.test.ts'] });
		put(root, 'src/d.test.ts', "it('T-UNIT-004 d', () => 1);\nit('T-UNIT-005 e', () => 1);\n");
		put(root, 'specs/core/S-CORE-001.md', spec(1, ['docs/rules.md'], ['T-UNIT-004', 'T-UNIT-001']));
		assert.deepEqual(
			shape(plan(root, ['docs/rules.md'])),
			[
				['src/b.test.ts', ['T-UNIT-001'], false],
				['src/d.test.ts', ['T-UNIT-004', 'T-UNIT-005'], true]
			]
		);
		assert.deepEqual(shape(plan(root, ['docs/rules.md'], { whole: true })), [
			['src/b.test.ts', ['T-UNIT-001'], true],
			['src/d.test.ts', ['T-UNIT-004', 'T-UNIT-005'], true]
		]);
	});

	it('a hub under `hubData` keeps only the tests of `hubDataTier` and above among the files that reach it indirectly', () => {
		const hub = (extra: object) => {
			const root = base({ hub: 0.5, hubTier: 'high', ...extra });
			put(root, 'src/k.ts', 'export const k = 1;\n');
			put(root, 'src/a.ts', "import { k } from './k.ts';\nexport const a = k;\n");
			put(root, 'src/c.ts', "import { k } from './k.ts';\nexport const c = k;\n");
			put(root, 'specs/core/S-CORE-001.md', spec(1, ['src/nothing.ts'], ['T-UNIT-001'], 'high'));
			put(root, 'specs/core/S-CORE-002.md', spec(2, ['src/nothing.ts'], ['T-UNIT-003'], 'critical'));
			return plan(root, ['src/k.ts']).tests.flatMap((t) => t.codes);
		};
		assert.deepEqual(hub({}), ['T-UNIT-001', 'T-UNIT-003']);
		assert.deepEqual(hub({ hubData: ['src/k.ts'], hubDataTier: 'critical' }), ['T-UNIT-003']);
	});

	it('refuses a rule that names an unknown risk level or kind', () => {
		const bad = (select: object) => {
			const root = base(select);
			return () => plan(root, ['src/a.ts']);
		};
		assert.throws(bad({ shell: { paths: [], tier: 'urgent', kinds: ['E2E'] } }), /select\.shell\.tier/);
		assert.throws(bad({ shell: { paths: [], tier: 'high', kinds: ['NOPE'] } }), /select\.shell: /);
		assert.throws(bad({ harness: { NOPE: ['x/'] } }), /select\.harness/);
	});
});
