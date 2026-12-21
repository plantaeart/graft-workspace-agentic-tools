#!/usr/bin/env node
// Tests of the audit on throwaway projects (node --test).
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { after, describe, it } from 'node:test';
import { loadProject } from './spec-core.ts';
import { auditProject, renderAudit, type GitInfo } from './spec-audit.ts';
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
		kinds: {
			UNIT: { description: 'unit', roots: ['src'], suffix: '.test.ts', style: 'title' },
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
	audit: {
		maxRules: 1,
		sharedRefs: 1,
		similarTitle: 0.8,
		sourceRoots: ['src'],
		sourceExts: ['.ts'],
		ignoreSuffixes: ['.test.ts'],
		docsDir: 'docs'
	}
};

const dirs: string[] = [];
after(() => dirs.forEach((d) => rmSync(d, { recursive: true, force: true })));

function put(root: string, file: string, text: string): void {
	mkdirSync(dirname(join(root, file)), { recursive: true });
	writeFileSync(join(root, file), text);
}

const spec = (n: number, status: string, refs: string[], tests: string[], rules = 1) =>
	[
		'---',
		`code: S-CORE-00${n}`,
		'title: "A capability"',
		'type: CORE',
		`status: ${status}`,
		'summary: One line.',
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
		...Array.from({ length: rules }, (_, i) => `- R${i + 1} When x, the system shall y.`),
		'',
		'## Acceptance',
		'',
		`- A1 (R1) Given a, When b, Then c. [${tests.join(', ')}]`,
		''
	].join('\n');

function project(): string {
	const root = mkdtempSync(join(tmpdir(), 'afe-audit-'));
	dirs.push(root);
	put(root, 'specs/spec-template.json', JSON.stringify(TEMPLATE));
	put(root, 'src/a.ts', 'export const a = 1;\n');
	put(root, 'src/a.test.ts', "it('T-UNIT-001 a', () => {});\n");
	put(root, 'specs/core/S-CORE-001.md', spec(1, 'implemented', ['src/a.ts'], ['T-UNIT-001']));
	return root;
}

const audit = (root: string, git?: GitInfo) => auditProject(loadProject(root), { git });
const subjects = (root: string, rule: string, git?: GitInfo) =>
	audit(root, git)
		.findings.filter((f) => f.rule === rule)
		.map((f) => f.subject);

describe('coverage', () => {
	it('lists code and docs that no spec names in refs, and counts what is covered', () => {
		const root = project();
		put(root, 'src/b.ts', 'export const b = 2;\n');
		put(root, 'docs/guide.md', 'guide\n');
		assert.deepEqual(subjects(root, 'code-unspecified'), ['src/b.ts']);
		assert.deepEqual(subjects(root, 'doc-unspecified'), ['docs/guide.md']);
		const { stats } = audit(root);
		assert.equal(stats.sourceFiles, 2);
		assert.equal(stats.sourceCovered, 1);
	});

	it('a folder in refs covers the files under it; test files are not code', () => {
		const root = project();
		put(root, 'src/sub/x.ts', 'export const x = 1;\n');
		put(root, 'specs/core/S-CORE-002.md', spec(2, 'approved', ['src/sub'], ['T-UNIT-002']));
		assert.deepEqual(subjects(root, 'code-unspecified'), []);
	});

	it('reports tests still to write for a spec that is not implemented yet', () => {
		const root = project();
		put(root, 'specs/core/S-CORE-002.md', spec(2, 'approved', ['src/a.ts'], ['T-UNIT-002']));
		assert.deepEqual(subjects(root, 'spec-planned'), ['S-CORE-002']);
	});
});

describe('quality', () => {
	it('flags a spec with more rules than the template allows', () => {
		const root = project();
		put(root, 'specs/core/S-CORE-002.md', spec(2, 'approved', ['src/a.ts'], ['T-UNIT-002'], 2));
		assert.deepEqual(subjects(root, 'spec-large'), ['S-CORE-002']);
	});

	it('flags test files whose tests carry no code, in both test styles', () => {
		const root = project();
		put(root, 'src/loose.test.ts', "it('works', () => {});\n");
		put(root, 'tests/test_loose.py', 'def test_works():\n    pass\n');
		assert.deepEqual(subjects(root, 'test-untagged'), ['src/loose.test.ts', 'tests/test_loose.py']);
		assert.equal(audit(root).stats.testFiles, 3);
		assert.equal(audit(root).stats.testFilesTagged, 1);
	});

	it('flags the same long title in two files, but not a short one nor twice in one file', () => {
		const root = project();
		const title = 'refuses a payment when the card has expired last month';
		put(root, 'src/p1.test.ts', `it('T-UNIT-002 ${title}', () => {});\nit('T-UNIT-003 ${title}', () => {});\n`);
		put(root, 'src/p2.test.ts', `it('T-UNIT-004 ${title}', () => {});\nit('T-UNIT-005 adds a b', () => {});\nit('T-UNIT-006 adds a b', () => {});\n`);
		const similar = subjects(root, 'test-similar');
		assert.deepEqual(similar, ['src/p1.test.ts ~ src/p2.test.ts', 'src/p1.test.ts ~ src/p2.test.ts']);
	});
});

describe('drift', () => {
	const git = (times: Record<string, number>): GitInfo => ({ lastChange: (p) => times[p] });

	it('warns when a ref changed after its spec, and not the other way round', () => {
		const root = project();
		const stale = git({ 'specs/core/S-CORE-001.md': 100, 'src/a.ts': 200 });
		assert.deepEqual(subjects(root, 'spec-drift', stale), ['S-CORE-001']);
		const fresh = git({ 'specs/core/S-CORE-001.md': 300, 'src/a.ts': 200 });
		assert.deepEqual(subjects(root, 'spec-drift', fresh), []);
	});

	it('ignores a ref that many specs share and a ref git does not know', () => {
		const root = project();
		put(root, 'specs/core/S-CORE-002.md', spec(2, 'approved', ['src/a.ts'], ['T-UNIT-002']));
		const times = git({ 'specs/core/S-CORE-001.md': 100, 'specs/core/S-CORE-002.md': 100, 'src/a.ts': 200 });
		assert.deepEqual(subjects(root, 'spec-drift', times), []); // shared by two specs, sharedRefs is 1
		const solo = project();
		assert.deepEqual(subjects(solo, 'spec-drift', git({})), []);
	});
});

describe('render and command', () => {
	it('prints the coverage lines and the warnings; drift only on request', () => {
		const root = project();
		put(root, 'specs/core/S-CORE-002.md', spec(2, 'approved', ['src/a.ts'], ['T-UNIT-002'], 2));
		const text = renderAudit(audit(root));
		assert.match(text, /code files named in refs\s+1\/1 \(100%\)/);
		assert.match(text, /spec-large {2}S-CORE-002/);
	});

	it('--strict exits 1 on a warning; without it the audit never fails', () => {
		const root = project();
		const quiet = (args: string[]) => {
			const log = console.log;
			console.log = () => {};
			try {
				return main(args);
			} finally {
				console.log = log;
			}
		};
		assert.equal(quiet(['--root', root, 'audit', '--strict']), 0);
		put(root, 'specs/core/S-CORE-002.md', spec(2, 'approved', ['src/a.ts'], ['T-UNIT-002'], 2));
		assert.equal(quiet(['--root', root, 'audit']), 0);
		assert.equal(quiet(['--root', root, 'audit', '--strict']), 1);
	});
});
