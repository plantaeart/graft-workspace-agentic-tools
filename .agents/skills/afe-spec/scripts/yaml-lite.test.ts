#!/usr/bin/env node
// Tests of the small YAML reader (node --test): the subset project config files use, and the errors for the rest.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { parseConfig, parseYaml } from './yaml-lite.ts';

describe('scalars', () => {
	it('reads strings, numbers, booleans and null', () => {
		assert.deepEqual(
			parseYaml(
				['a: text', 'b: 12', 'c: -3', 'd: 0.25', 'e: true', 'f: false', 'g: null', 'h: ~', 'i:', 'j: S-AFE', 'k: .ts'].join('\n')
			),
			{ a: 'text', b: 12, c: -3, d: 0.25, e: true, f: false, g: null, h: null, i: null, j: 'S-AFE', k: '.ts' }
		);
	});

	it('reads quoted strings with their escapes, and keeps what looks like another type as text', () => {
		assert.deepEqual(parseYaml(['a: "x: y # z"', "b: 'it''s'", 'c: "tab\\there \\"q\\""', 'd: "12"', "e: 'true'"].join('\n')), {
			a: 'x: y # z',
			b: "it's",
			c: 'tab\there "q"',
			d: '12',
			e: 'true'
		});
	});

	it('takes a colon without a space, a # without a space before it, and a dash inside a word as plain text', () => {
		assert.deepEqual(parseYaml(['url: http://x.y/z', 'tag: a#b', 'name: some-thing', 'time: 10:30'].join('\n')), {
			url: 'http://x.y/z',
			tag: 'a#b',
			name: 'some-thing',
			time: '10:30'
		});
	});
});

describe('comments and blank lines', () => {
	it('ignores whole-line and trailing comments, not a # inside quotes', () => {
		assert.deepEqual(parseYaml(['# header', '', 'a: 1 # one', '  # indented comment', 'b: "x # not a comment"'].join('\n')), {
			a: 1,
			b: 'x # not a comment'
		});
	});
});

describe('block collections', () => {
	it('nests maps by indentation and returns to an outer level', () => {
		assert.deepEqual(parseYaml(['a:', '  b:', '    c: 1', '  d: 2', 'e: 3'].join('\n')), { a: { b: { c: 1 }, d: 2 }, e: 3 });
	});

	it('reads lists of scalars, lists of maps and lists inside maps, with or without indent under the key', () => {
		assert.deepEqual(
			parseYaml(['a:', '  - x', '  - y', 'b:', '- 1', '- 2', 'c:', '  - name: n1', '    v: 1', '  - name: n2', '    v: 2'].join('\n')),
			{ a: ['x', 'y'], b: [1, 2], c: [{ name: 'n1', v: 1 }, { name: 'n2', v: 2 }] }
		);
	});

	it('reads a list item that holds a nested list or map on the following lines', () => {
		assert.deepEqual(parseYaml(['a:', '  -', '    k: v', '  - - 1', '    - 2'].join('\n')), { a: [{ k: 'v' }, [1, 2]] });
	});

	it('reads quoted keys and keys with spaces and dots', () => {
		assert.deepEqual(parseYaml(['"a b": 1', "'c.d': 2", 'e f: 3'].join('\n')), { 'a b': 1, 'c.d': 2, 'e f': 3 });
	});
});

describe('flow collections', () => {
	it('reads one-line maps and lists, nested, with quoted and empty items', () => {
		assert.deepEqual(
			parseYaml(
				[
					'a: { next: [approved, removed], coverage: true }',
					'b: [src, bin]',
					'c: { x: { y: [1, 2] }, z: "q, r" }',
					'd: []',
					'e: {}',
					'f: [{ id: a, n: 1 }, { id: b, n: 2 }]'
				].join('\n')
			),
			{
				a: { next: ['approved', 'removed'], coverage: true },
				b: ['src', 'bin'],
				c: { x: { y: [1, 2] }, z: 'q, r' },
				d: [],
				e: {},
				f: [{ id: 'a', n: 1 }, { id: 'b', n: 2 }]
			}
		);
	});

	it('reads a flow collection inside a list item', () => {
		assert.deepEqual(parseYaml(['s:', '  - { id: intent, kind: text }', '  - { id: rules, prefix: R }'].join('\n')), {
			s: [{ id: 'intent', kind: 'text' }, { id: 'rules', prefix: 'R' }]
		});
	});
});

describe('a real template', () => {
	it('reads the shape of a spec template: comments, flow statuses, a list of flow sections', () => {
		const text = [
			'# The rules every spec follows.',
			'version: 1',
			'',
			'specCode:',
			'  prefix: S-AFE',
			'  minDigits: 3',
			'',
			'types:',
			'  CHAT:',
			'    dir: chat',
			'    description: Chats and sessions - create, send, stream.',
			'statuses:',
			'  draft: { next: [approved, removed] }',
			'  implemented: { next: [approved, deprecated, removed], coverage: true, testsExist: true }',
			'  removed: { next: [], tombstone: true }',
			'testCode:',
			'  prefix: T-AFE',
			'  kinds:',
			'    UNIT:',
			'      roots: [src, bin]',
			'      suffix: .spec.ts',
			'      excludeSuffix: .svelte.spec.ts',
			'select:',
			'  hub: 0.25',
			'  hubData: [src/lib/i18n/, src/lib/constants/]',
			'  shell:',
			'    paths: [src/routes/+page.svelte]',
			'    tier: high',
			'sections:',
			'  - { id: intent, heading: Intent, required: true, kind: text }',
			'  - { id: outOfScope, heading: Out of scope, required: false, kind: list }'
		].join('\n');
		// The shape of this fixture, so the assertions below read typed members.
		const t = parseYaml(text) as {
			version: number;
			specCode: { prefix: string };
			statuses: Record<string, unknown>;
			testCode: { kinds: { UNIT: { roots: string[]; excludeSuffix: string } } };
			select: { hub: number; shell: unknown };
			sections: unknown[];
		};
		assert.equal(t.version, 1);
		assert.equal(t.specCode.prefix, 'S-AFE');
		assert.deepEqual(t.statuses.removed, { next: [], tombstone: true });
		assert.deepEqual(t.testCode.kinds.UNIT.roots, ['src', 'bin']);
		assert.equal(t.testCode.kinds.UNIT.excludeSuffix, '.svelte.spec.ts');
		assert.equal(t.select.hub, 0.25);
		assert.deepEqual(t.select.shell, { paths: ['src/routes/+page.svelte'], tier: 'high' });
		assert.deepEqual(t.sections[1], { id: 'outOfScope', heading: 'Out of scope', required: false, kind: 'list' });
	});
});

describe('errors', () => {
	const fails = (text: string, message: RegExp) => assert.throws(() => parseYaml(text), message);

	it('names the line of a tab used as indentation, a bad indent, and a line that is not a key', () => {
		fails('a:\n\tb: 1', /line 2.*tab/);
		fails('a: 1\n  b: 2', /line 2/);
		fails('a: 1\njust text', /line 2.*key/);
		fails('a:\n  - 1\n b: 2', /line 3/);
	});

	it('refuses what the subset does not read, instead of guessing: anchors, tags, block scalars, multi-line flow', () => {
		fails('a: &x 1', /line 1.*not supported/);
		fails('a: !!str 1', /line 1.*not supported/);
		fails('a: |\n  text', /line 1.*not supported/);
		fails('a: >\n  text', /line 1.*not supported/);
		fails('a: [1,\n  2]', /line 1/);
	});

	it('refuses a duplicate key and an unterminated string or collection', () => {
		fails('a: 1\na: 2', /line 2.*duplicate/);
		fails('a: "open', /line 1.*unterminated/);
		fails('a: { x: 1', /line 1/);
	});
});

describe('parseConfig', () => {
	it('reads JSON by file name (multi-line JSON is fine there) and YAML otherwise', () => {
		assert.deepEqual(parseConfig('{\n  "a": [1, 2],\n  "b": { "c": true }\n}\n', 'x.json'), { a: [1, 2], b: { c: true } });
		assert.deepEqual(parseConfig('a: [1, 2]\n', 'x.yaml'), { a: [1, 2] });
		assert.deepEqual(parseConfig('a: 1\n', 'x.yml'), { a: 1 });
	});

	it('puts the file name in an error', () => {
		assert.throws(() => parseConfig('a: &x 1', 'specs/spec-template.yaml'), /specs\/spec-template\.yaml/);
		assert.throws(() => parseConfig('{ nope', 'x.json'), /x\.json/);
	});

	it('an empty file is an empty map', () => {
		assert.deepEqual(parseConfig('# only a comment\n', 'x.yaml'), {});
	});
});
