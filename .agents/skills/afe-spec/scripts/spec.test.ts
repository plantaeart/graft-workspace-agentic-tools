#!/usr/bin/env node
// Tests of spec.ts on throwaway projects (node --test). The template is part of the fixture: the tool has no
// built-in rules, so these tests also prove it works with a project's own types, test kinds and styles.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { after, describe, it } from 'node:test';
import {
	check,
	changedPaths,
	impact,
	loadTemplate,
	newSpec,
	nextTestCode,
	removeSpec,
	setStatus,
	writeIndex
} from './spec-core.ts';
import { main } from './spec.ts';

const TEMPLATE = {
	specCode: { prefix: 'S', minDigits: 3 },
	types: { CORE: { dir: 'core', description: 'Core behavior.' } },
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
			UNIT: { description: 'quoted title', roots: ['src'], suffix: '.test.ts', style: 'title' },
			SCRIPT: { description: 'function name', roots: ['tests'], suffix: '.py', style: 'name' }
		}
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

const spec = (code: string, status: string, tests: string[], refs = ['src/add.ts']) =>
	[
		'---',
		`code: ${code}`,
		'title: "Adds numbers"',
		'type: CORE',
		`status: ${status}`,
		'summary: Adds two numbers.',
		'refs:',
		...refs.map((r) => `  - ${r}`),
		'related:',
		'tests:',
		...tests.map((t) => `  - ${t}`),
		'---',
		'',
		'## Intent',
		'',
		'Add numbers.',
		'',
		'## Rules',
		'',
		'- R1 When two numbers are given, the system shall return their sum.',
		'',
		'## Acceptance',
		'',
		`- A1 (R1) Given 1 and 2, When added, Then 3 is returned. [${tests.join(', ')}]`,
		''
	].join('\n');

/** A project with one implemented spec, its test and its ref, and a current index. */
function project(opts: { test?: string; specTests?: string[]; template?: object } = {}): string {
	const root = mkdtempSync(join(tmpdir(), 'afe-spec-'));
	dirs.push(root);
	put(root, 'specs/spec-template.json', JSON.stringify(opts.template ?? TEMPLATE));
	put(root, 'src/add.ts', 'export const add = (a: number, b: number) => a + b;\n');
	put(
		root,
		'src/add.test.ts',
		opts.test ?? "it('T-UNIT-001 adds two numbers', () => {});\n"
	);
	put(root, 'specs/core/S-CORE-001.md', spec('S-CORE-001', 'implemented', opts.specTests ?? ['T-UNIT-001']));
	writeIndex(root);
	return root;
}

const rules = (root: string) => check(root).map((d) => d.rule);

describe('check', () => {
	it('passes a spec whose test exists, with a current index', () => {
		assert.deepEqual(check(project()), []);
	});

	it('finds a test by its quoted title (title style)', () => {
		const root = project({ test: "describe('x', () => { it(\"T-UNIT-001 adds\", () => {}); });\n" });
		assert.deepEqual(rules(root), []);
	});

	it('finds a test by its function name (name style), underscores and any case', () => {
		const root = project({
			test: '',
			specTests: ['T-SCRIPT-001']
		});
		put(root, 'tests/test_add.py', 'def test_t_script_001_adds_numbers():\n    assert 1 + 2 == 3\n');
		writeIndex(root);
		assert.deepEqual(rules(root), []);
	});

	it('refuses an implemented spec whose test code names no test', () => {
		assert.ok(rules(project({ test: '' })).includes('test-missing'));
	});

	it('refuses a spec whose only test is skipped, pending or marked skip', () => {
		assert.ok(
			rules(project({ test: "it.skip('T-UNIT-001 adds', () => {});\n" })).includes('test-skipped')
		);
		const root = project({ test: '', specTests: ['T-SCRIPT-001'] });
		put(root, 'tests/test_add.py', 'def test_t_script_001_adds():\n    pytest.skip("later")\n');
		writeIndex(root);
		assert.ok(rules(root).includes('test-skipped'));
	});

	it('reads the tests of an acceptance item from the last bracket group, also with several codes and a stray `[`', () => {
		const root = project({ test: "it('T-UNIT-001 a', () => {});\nit('T-UNIT-002 b', () => {});\n", specTests: ['T-UNIT-001', 'T-UNIT-002'] });
		const file = 'specs/core/S-CORE-001.md';
		const text = readFileSync(join(root, file), 'utf8').replace(
			/- A1 .*\n/,
			'- A1 (R1) Given a column, Then no pin button or `[` key exists. [T-UNIT-001, T-UNIT-002]\n'
		);
		put(root, file, text);
		writeIndex(root);
		assert.deepEqual(rules(root), []);
	});

	it('counts a test inside a skipped describe as skipped, and one after it as live', () => {
		const root = project({
			test: "describe.skip('group', () => {\n\tit('T-UNIT-001 a', () => {});\n});\n\nit('T-UNIT-002 b', () => {});\n",
			specTests: ['T-UNIT-001']
		});
		const skipped = check(root).filter((d) => d.rule === 'test-skipped');
		assert.equal(skipped.length, 1);
		assert.match(skipped[0]!.message, /T-UNIT-001/);
	});

	it('flags a test code that no spec names (orphan) and a code defined twice', () => {
		const root = project({
			test: "it('T-UNIT-001 a', () => {});\nit('T-UNIT-002 b', () => {});\nit('T-UNIT-001 c', () => {});\n"
		});
		const found = rules(root);
		assert.ok(found.includes('test-orphan'));
		assert.ok(found.includes('test-duplicate'));
	});

	it('does not take a code mentioned in a comment or a longer string for a definition', () => {
		const root = project({
			test: "// T-UNIT-001 is described here\nit('T-UNIT-001 adds', () => {});\nconst s = 'see T-UNIT-009 later';\n"
		});
		assert.deepEqual(rules(root), []);
	});

	it('flags a ref to a file that does not exist and a stale index', () => {
		const root = project();
		put(root, 'specs/core/S-CORE-002.md', spec('S-CORE-002', 'draft', ['<fill: a code>'], ['src/nope.ts']));
		const found = rules(root);
		assert.ok(found.includes('ref-missing'));
		assert.ok(found.includes('stale-index'));
	});

	it('refuses a rule that no acceptance item covers and an acceptance item with no test', () => {
		const root = project();
		const file = 'specs/core/S-CORE-001.md';
		const text = readFileSync(join(root, file), 'utf8')
			.replace('## Acceptance', '- R2 When x, the system shall y.\n\n## Acceptance')
			.replace(' [T-UNIT-001]', '');
		put(root, file, text);
		writeIndex(root);
		const found = rules(root);
		assert.ok(found.includes('uncovered'));
		assert.ok(found.includes('no-test'));
	});
});

describe('a template key the tool does not know', () => {
	const tooled = (extra: object) => () => project({ template: { ...TEMPLATE, ...extra } });

	it('is refused at the top level, in select, in the shell rule, in audit and in a runner', () => {
		assert.throws(tooled({ version: 1 }), /template: unknown key version/);
		assert.throws(tooled({ select: { hubdata: ['src/'] } }), /select: unknown key hubdata/);
		assert.throws(tooled({ select: { shell: { path: ['a'] } } }), /select\.shell: unknown key path/);
		assert.throws(tooled({ audit: { maxRule: 3 } }), /audit: unknown key maxRule/);
		const unit = { command: ['node'] };
		assert.throws(tooled({ runners: { unit: { ...unit, byCodes: ['x'] } } }), /runners\.unit: unknown key byCodes/);
		assert.throws(tooled({ runners: { unit: { ...unit, groups: { a: { rest: true, file: [] } } } } }), /runners\.unit\.groups\.a: unknown key file/);
		assert.throws(tooled({ runners: { unit: { ...unit, prepare: { command: ['x'], skip: 'A' } } } }), /runners\.unit\.prepare: unknown key skip/);
	});

	it('names the keys that are allowed', () => {
		assert.throws(tooled({ select: { e2e: ['tests/'] } }), /allowed: hub, hubTier/);
	});
});

describe('a test kind without a style', () => {
	it('is read as title style: the code opens a quoted title', () => {
		const kinds = { UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts' } };
		const root = project({ template: { ...TEMPLATE, testCode: { ...TEMPLATE.testCode, kinds } } });
		assert.equal(loadTemplate(root).testCode.kinds.UNIT!.style, 'title');
		assert.deepEqual(check(root), []);
	});

	it('refuses an unknown style', () => {
		const kinds = { UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts', style: 'regex' } };
		assert.throws(() => project({ template: { ...TEMPLATE, testCode: { ...TEMPLATE.testCode, kinds } } }), /style\?: title\|name/);
	});
});

describe('keys sections', () => {
	const withErrors = (source?: string[]) => ({
		...TEMPLATE,
		sections: [
			...TEMPLATE.sections,
			{ id: 'errors', heading: 'Errors', required: false, kind: 'keys', ...(source ? { source } : {}) }
		]
	});
	/** The implemented spec with a `## Errors` section appended: `body` is its list. */
	function withBody(source: string[] | undefined, body: string[]): string {
		const root = project({ template: withErrors(source) });
		put(root, 'keys.mjs', "console.log('a.b\\n\\nd.e  \\n');\n");
		const file = 'specs/core/S-CORE-001.md';
		put(root, file, `${readFileSync(join(root, file), 'utf8')}\n## Errors\n\n${body.join('\n')}\n`);
		writeIndex(root);
		return root;
	}

	it('accepts the keys the source command prints, one per line', () => {
		const root = withBody(['node', 'keys.mjs'], ['- `a.b` when it fails', '- `d.e`']);
		assert.deepEqual(check(root), []);
	});

	it('names an unknown key and an item that does not start with a `key`, with their lines', () => {
		const root = withBody(['node', 'keys.mjs'], ['- `a.b` ok', '- `x.y` nope', '- plain text']);
		const found = check(root).map((d) => `${d.rule}:${d.line}`);
		const start = readFileSync(join(root, 'specs/core/S-CORE-001.md'), 'utf8').split('\n').findIndex((l) => l === '## Errors') + 1;
		assert.deepEqual(found, [`key-unknown:${start + 3}`, `item-format:${start + 4}`]);
	});

	it('without a source only the format is checked, and an empty section is reported', () => {
		assert.deepEqual(check(withBody(undefined, ['- `anything.goes` ok'])), []);
		assert.deepEqual(rules(withBody(undefined, ['free text'])), ['section-empty']);
	});

	it('fails with the command and its error when the source cannot run', () => {
		const root = withBody(['node', 'missing.mjs'], ['- `a.b`']);
		assert.throws(() => check(root), /## Errors: source `node missing\.mjs` failed/);
	});

	it('refuses a source that is not a command', () => {
		const template = { ...TEMPLATE, sections: [...TEMPLATE.sections, { id: 'errors', heading: 'Errors', required: false, kind: 'keys', source: 'keys.mjs' }] };
		assert.throws(() => project({ template }), /sections:/);
	});
});
describe('a YAML template', () => {
	/** The test template as YAML text, with a comment (the reason to choose YAML). */
	const yaml = (t: object) =>
		`# the rules\n${Object.entries(t)
			.map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
			.join('\n')}\n`;

	it('is read from specs/spec-template.yaml, and the folder check does not take it for a stray file', () => {
		const root = project();
		rmSync(join(root, 'specs/spec-template.json'));
		put(root, 'specs/spec-template.yaml', yaml(TEMPLATE));
		writeIndex(root);
		assert.deepEqual(check(root), []);
		assert.match(readFileSync(join(root, 'specs/INDEX.md'), 'utf8'), /rules are in `specs\/spec-template\.yaml`/);
	});

	it('refuses two templates at once, and names the file of an invalid one', () => {
		const root = project();
		put(root, 'specs/spec-template.yaml', yaml(TEMPLATE));
		assert.throws(() => loadTemplate(root), /spec-template\.yaml and specs\/spec-template\.json/);
		rmSync(join(root, 'specs/spec-template.json'));
		put(root, 'specs/spec-template.yaml', 'specCode: nope\n');
		assert.throws(() => loadTemplate(root), /specs\/spec-template\.yaml is invalid/);
	});

	it('reports a YAML syntax error with the file and the line', () => {
		const root = project();
		rmSync(join(root, 'specs/spec-template.json'));
		put(root, 'specs/spec-template.yaml', 'a: 1\nb: &anchor 2\n');
		assert.throws(() => loadTemplate(root), /spec-template\.yaml: yaml line 2/);
	});
});

describe('kinds that share a suffix', () => {
	it('excludeSuffix keeps a kind from claiming the files of a narrower kind', () => {
		const shared = structuredClone(TEMPLATE) as typeof TEMPLATE & {
			testCode: { kinds: Record<string, Record<string, unknown>> };
		};
		shared.testCode.kinds = {
			UNIT: { description: 'unit', roots: ['src'], suffix: '.spec.ts', excludeSuffix: '.cmp.spec.ts', style: 'title' },
			CMP: { description: 'component', roots: ['src'], suffix: '.cmp.spec.ts', style: 'title' }
		};
		const root = project({ test: "it('T-UNIT-001 a', () => {});\n", template: shared });
		put(root, 'src/add.spec.ts', "it('T-UNIT-001 a', () => {});\n");
		put(root, 'src/view.cmp.spec.ts', "it('T-CMP-001 view', () => {});\n");
		put(root, 'specs/core/S-CORE-002.md', spec('S-CORE-002', 'implemented', ['T-CMP-001']));
		writeIndex(root);
		const found = check(root).filter((d) => d.rule === 'test-kind' || d.rule === 'test-duplicate');
		assert.deepEqual(found, []);
	});
});

describe('template', () => {
	it('ships a default that the checker accepts, and a Godot one in its own skill', () => {
		const here = dirname(new URL(import.meta.url).pathname);
		for (const file of [
			join(here, '../templates/spec-template.yaml'),
			join(here, '../../../domain/afe-godot-spec/templates/spec-template.json')
		]) {
			const root = mkdtempSync(join(tmpdir(), 'afe-spec-'));
			dirs.push(root);
			put(root, `specs/spec-template.${file.split('.').pop()}`, readFileSync(file, 'utf8'));
			assert.doesNotThrow(() => loadTemplate(root), file);
			writeIndex(root);
			assert.deepEqual(check(root), [], file);
		}
	});

	it('is required to be there and valid', () => {
		const root = mkdtempSync(join(tmpdir(), 'afe-spec-'));
		dirs.push(root);
		assert.throws(() => loadTemplate(root), /spec-template\.yaml/);
	});

});

describe('commands', () => {
	it('new makes the next draft of a type, with the project prefix', () => {
		const root = project();
		const file = newSpec(root, 'CORE', 'Subtracts numbers');
		assert.equal(file, 'specs/core/S-CORE-002.md');
		assert.match(readFileSync(join(root, file), 'utf8'), /status: draft/);
	});

	it('next-test gives the next free code of a kind, over tests and specs', () => {
		const root = project();
		assert.equal(nextTestCode(root, 'UNIT'), 'T-UNIT-002');
		assert.equal(nextTestCode(root, 'SCRIPT'), 'T-SCRIPT-001');
		assert.throws(() => nextTestCode(root, 'NOPE'), /unknown test kind/);
	});

	it('impact names the specs whose refs cover a path or a folder', () => {
		const root = project();
		assert.deepEqual(impact(root, ['src/add.ts', 'src', 'README.md']), [
			{ path: 'src/add.ts', specs: ['S-CORE-001'] },
			{ path: 'src', specs: ['S-CORE-001'] },
			{ path: 'README.md', specs: [] }
		]);
	});

	it('status refuses a move the lifecycle forbids, and one that leaves the spec incomplete', () => {
		const root = project();
		assert.throws(() => setStatus(root, 'S-CORE-001', 'draft'), /cannot go from implemented to draft/);
		newSpec(root, 'CORE', 'Half done');
		writeIndex(root);
		assert.throws(() => setStatus(root, 'S-CORE-002', 'approved'));
	});

	it('remove leaves a tombstone and names the tests no other spec needs', () => {
		const root = project();
		const orphans = removeSpec(root, 'S-CORE-001', 'replaced by a library', undefined);
		assert.deepEqual(orphans, ['T-UNIT-001']);
		assert.match(readFileSync(join(root, 'specs/core/S-CORE-001.md'), 'utf8'), /status: removed/);
	});

	it('codes lists every test code with its file, kind and skipped flag, as JSON', () => {
		const root = project({ test: "it('T-UNIT-001 a', () => {});\nit.skip('T-UNIT-002 b', () => {});\n" });
		const lines: string[] = [];
		const log = console.log;
		console.log = (s: string) => void lines.push(s);
		try {
			assert.equal(main(['--root', root, 'codes']), 0);
		} finally {
			console.log = log;
		}
		assert.deepEqual(JSON.parse(lines.join('\n')), [
			{ code: 'T-UNIT-001', file: 'src/add.test.ts', kind: 'UNIT', pending: false },
			{ code: 'T-UNIT-002', file: 'src/add.test.ts', kind: 'UNIT', pending: true }
		]);
	});

	it('main returns 0 when clean, 1 on problems, 2 on a refused command', () => {
		const root = project();
		const quiet = (args: string[]) => {
			const log = console.log;
			const err = console.error;
			console.log = console.error = () => {};
			try {
				return main(args);
			} finally {
				console.log = log;
				console.error = err;
			}
		};
		assert.equal(quiet(['--root', root, 'check']), 0);
		put(root, 'src/add.test.ts', '');
		assert.equal(quiet(['--root', root, 'check']), 1);
		assert.equal(quiet(['--root', root, 'next-test', 'NOPE']), 2);
	});
});

describe('as a program', () => {
	// /home is a symlink on some systems: the entry guard must compare real paths, or the program prints nothing
	it('runs when started through a symlinked folder', () => {
		const base = mkdtempSync(join(tmpdir(), 'afe-spec-'));
		dirs.push(base);
		const link = join(base, 'link');
		symlinkSync(dirname(new URL(import.meta.url).pathname), link);
		const root = project();
		const out = execFileSync(process.execPath, [join(link, 'spec.ts'), '--root', root, 'check'], { encoding: 'utf8' });
		assert.match(out, /spec check: ok/);
	});
});

describe('changed paths against a ref', () => {
	const identity = { GIT_AUTHOR_NAME: 't', GIT_COMMITTER_NAME: 't', GIT_AUTHOR_EMAIL: ['t', 'example.invalid'].join('@'), GIT_COMMITTER_EMAIL: ['t', 'example.invalid'].join('@') };
	const git = (root: string, ...args: string[]) => execFileSync('git', args, { cwd: root, env: { ...process.env, ...identity }, stdio: 'pipe' });

	it('lists what differs from the ref plus untracked files, and refuses a ref that git would read as an option', () => {
		const root = project();
		git(root, 'init', '-q', '-b', 'main');
		git(root, 'add', '-A');
		git(root, 'commit', '-q', '-m', 'one');
		put(root, 'src/add.ts', 'export const add = 2;\n');
		git(root, 'commit', '-q', '-am', 'two');
		put(root, 'notes.txt', 'new\n');
		assert.deepEqual(changedPaths(root, 'HEAD~1'), ['notes.txt', 'src/add.ts']);
		assert.deepEqual(changedPaths(root), ['notes.txt']);
		assert.throws(() => changedPaths(root, '--output=x'), /takes a git ref/);
	});
});
