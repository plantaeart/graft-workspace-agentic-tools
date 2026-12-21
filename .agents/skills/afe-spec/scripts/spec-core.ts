#!/usr/bin/env node
// The library of the spec tool (spec.ts is its command line): template, spec parser, checks, index, new, status, remove, impact.
// Plain node with type stripping, no dependency. The rules are data (specs/spec-template.yaml of the project).
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, posix } from 'node:path';
import { parseConfig } from './yaml-lite.ts';

export interface Diagnostic {
	file: string;
	line: number;
	rule: string;
	message: string;
}

export interface SectionDef {
	id: string;
	heading: string;
	required: boolean;
	kind: 'text' | 'items' | 'list' | 'keys';
	prefix?: string;
	/** `keys` sections: a command (run from the project root) that prints the valid keys, one per line. */
	source?: string[];
}

/** How a project runs its tests. Placeholders: `{pattern}` in `byCode` is a regex over the codes to run. */
export interface Runner {
	/** Program and arguments, the files are appended. */
	command: string[];
	/** Arguments that restrict a run to some tests by title; without it a file always runs whole. */
	byCode?: string[];
	env?: Record<string, string>;
	/** Runs once before the runner's commands (a build); not when the environment variable `skipIfEnv` is set. */
	prepare?: { command: string[]; skipIfEnv?: string; setEnv?: Record<string, string> };
	/** Commands run per group, groups at the same time. A file goes to the first group listing it, else to `rest`. */
	groups?: Record<string, { files?: string[]; rest?: boolean; env?: Record<string, string> }>;
}

export interface Template {
	specCode: { prefix: string; minDigits: number };
	types: Record<string, { dir: string; description: string }>;
	statuses: Record<
		string,
		{ next: string[]; coverage?: boolean; testsExist?: boolean; tombstone?: boolean }
	>;
	testCode: {
		prefix: string;
		minDigits: number;
		kinds: Record<
			string,
			{
				description: string;
				roots: string[];
				suffix: string;
				/** Files ending like this are not this kind's even when they end with `suffix` (a narrower kind's files). */
				excludeSuffix?: string;
				style: TestStyle;
				/** The key of `runners` that runs this kind's files. */
				runner?: string;
				/**
				 * Only files ending like this are run; the other files of the kind (shared helpers) define tests that run
				 * through the files that import them.
				 */
				runSuffix?: string;
			}
		>;
	};
	runners?: Record<string, Runner>;
	risk: { levels: string[] };
	sections: SectionDef[];
	frontmatter: { titleMax: number; summaryMax: number };
	/** What `audit` looks at; every key is optional. */
	audit?: {
		/** A spec with more rules than this should be split (default 10). */
		maxRules?: number;
		/** A ref named by more specs than this is shared: its changes never count as drift (default 5). */
		sharedRefs?: number;
		/** Titles of tests in different files sharing at least this share of their words are listed (0 to 1, default 0.8). */
		similarTitle?: number;
		/** Code under these folders, with one of `sourceExts`, minus `ignoreSuffixes`, should be a ref of some spec. */
		sourceRoots?: string[];
		sourceExts?: string[];
		ignoreSuffixes?: string[];
		/** Concept docs: each `.md` under it should be a ref of some spec (default `docs`). */
		docsDir?: string;
	};
	/** How `tests` picks tests for a change; every key is optional. */
	select?: {
		/** A file reached by more than this share of the test files is a hub (default 0.25). */
		hub?: number;
		/** The tests of this risk level and above among the others that reach a hub also run (default `high`). */
		hubTier?: string;
		/** A hub under one of these paths (catalogues, constants, enums: a change there is rarely logic) takes `hubDataTier`. */
		hubData?: string[];
		hubDataTier?: string;
		/** A change to one of these paths selects every test (lockfile, root config). */
		full?: string[];
		/** Per test kind, paths whose change can break any test of that kind (its fixtures, its servers): all of them run. */
		harness?: Record<string, string[]>;
		/** Test files whose tests need an earlier test of the same file: a run by code runs the whole file. */
		ordered?: string[];
		/**
		 * The app's entry points: every feature is wired through them, so a change there runs the tests of `kinds` (default
		 * every kind) at risk `tier` and above (default the first level), on top of what the refs select. A file under
		 * `fallback` that no test and no spec reaches (a route) is treated the same.
		 */
		shell?: { paths?: string[]; tier?: string; fallback?: string[]; kinds?: string[] };
		/** File extensions read for imports (default: the JS family, svelte, vue). */
		extensions?: string[];
		/** Only files under these folders are read for imports (default: the whole project). */
		roots?: string[];
	};
}

/**
 * How a test file names a test by its code:
 * - `title`: the code opens a quoted title, `it('T-UNIT-001 adds', ...)`;
 * - `name`: the code is in the function name, `func|def|fn|function test_t_unit_001_adds` (any case, underscores).
 */
export type TestStyle = 'title' | 'name';
const STYLES: readonly string[] = ['title', 'name'];

export interface Frontmatter {
	code: string;
	title: string;
	type: string;
	status: string;
	summary: string;
	risk?: string;
	reason?: string;
	replaced_by?: string;
	refs: string[];
	related: string[];
	tests: string[];
}

export interface Item {
	/** `R1`, `A2`; empty for a line that is not `- <prefix><n> text`. */
	id: string;
	line: number;
	text: string;
	/** Acceptance only: the rules and invariants the item covers. */
	covers: string[];
	/** Acceptance only: the test codes that prove it. */
	tests: string[];
}

export interface Section {
	def: SectionDef | undefined;
	heading: string;
	line: number;
	items: Item[];
	/** The lines of the body, list items included. */
	lines: string[];
}

export interface Spec {
	file: string;
	text: string;
	fm: Frontmatter | undefined;
	/** Line of each frontmatter key (1-based), for diagnostics. */
	keyLine: Record<string, number>;
	sections: Section[];
	/** Problems found while reading the file itself. */
	problems: Diagnostic[];
}

export interface TestDef {
	code: string;
	kind: string;
	file: string;
	line: number;
	/** The test is skipped, todo or pending: it runs nothing and proves nothing. */
	pending: boolean;
}

export interface Project {
	root: string;
	template: Template;
	specs: Spec[];
	tests: TestDef[];
	/** Problems found while reading the files (not the rules between them). */
	reading: Diagnostic[];
}

type Report = (spec: Spec, line: number, rule: string, message: string) => void;

const SPECS_DIR = 'specs';
const TEMPLATE_FILES = ['yaml', 'yml', 'json'].map((ext) => `${SPECS_DIR}/spec-template.${ext}`);

/** The project's template file (`specs/spec-template.yaml`, `.yml` or `.json`): exactly one must exist. */
export function templateFile(root: string): string {
	const found = TEMPLATE_FILES.filter((f) => existsSync(join(root, f)));
	if (found.length > 1) throw new Error(`two spec templates: ${found.join(' and ')}; keep one`);
	if (!found.length)
		throw new Error(`no ${TEMPLATE_FILES[0]}: copy templates/spec-template.yaml of the afe-spec skill there`);
	return found[0]!;
}
export const GENERATED = [`${SPECS_DIR}/INDEX.md`, `${SPECS_DIR}/TESTS.md`];
const NOTICE =
	'<!-- Generated by `spec.ts index` from specs/. Do not edit: change the specs, then run it again. -->';
const Id = /^[A-Z][A-Z0-9]*$/;
const CODE_PREFIX = /^[A-Z][A-Z0-9-]*$/;
const KEYS: Record<string, true> = {
	code: true,
	title: true,
	type: true,
	status: true,
	summary: true,
	risk: true,
	reason: true,
	replaced_by: true,
	refs: true,
	related: true,
	tests: true
};
const LISTS: Record<string, true> = { refs: true, related: true, tests: true };

/** `T-UNIT-001`: the capturing groups are the kind and the number. */
export const testCodeFormat = (t: Template): RegExp =>
	new RegExp(
		`^${t.testCode.prefix}-(${Object.keys(t.testCode.kinds).join('|')})-(\\d{${t.testCode.minDigits},})$`
	);

/** Every test code a spec names, in its frontmatter and in Acceptance; placeholders are not codes. */
export const namedTests = (spec: Spec): string[] =>
	[
		...new Set([
			...(spec.fm?.tests ?? []),
			...spec.sections.flatMap((s) =>
				s.def?.id === 'acceptance' ? s.items.flatMap((i) => i.tests) : []
			)
		])
	].filter((code) => !code.includes('<fill:'));

/** Reads the project's spec template and refuses one the checker cannot trust. */
export function loadTemplate(root: string): Template {
	const TEMPLATE_FILE = templateFile(root);
	const parsed: unknown = parseConfig(readFileSync(join(root, TEMPLATE_FILE), 'utf8'), TEMPLATE_FILE);
	const t = (parsed ?? {}) as Record<string, unknown>;
	const record = (value: unknown): Record<string, unknown> =>
		value && typeof value === 'object' && !Array.isArray(value)
			? (value as Record<string, unknown>)
			: {};
	const problems: string[] = [];
	const need = (ok: boolean, message: string) => {
		if (!ok) problems.push(message);
	};

	const specCode = record(t.specCode);
	need(
		CODE_PREFIX.test(String(specCode.prefix)) && Number.isInteger(specCode.minDigits),
		'specCode: { prefix: S-XXX, minDigits: 3 } with an uppercase prefix'
	);
	const types = record(t.types);
	const typeNames = Object.keys(types);
	need(
		typeNames.length > 0 &&
			typeNames.every(
				(name) =>
					Id.test(name) &&
					/^[a-z0-9-]+$/.test(String(record(types[name]).dir)) &&
					typeof record(types[name]).description === 'string'
			),
		'types: { TYPE: { dir, description } } with uppercase TYPE ids and lowercase dirs'
	);
	need(
		new Set(typeNames.map((name) => record(types[name]).dir)).size === typeNames.length,
		'types: two types share a dir'
	);
	const statuses = record(t.statuses);
	const statusNames = Object.keys(statuses);
	const nextOf = (name: string): string[] => {
		const next = record(statuses[name]).next;
		return Array.isArray(next) ? (next as string[]) : [];
	};
	const isTombstone = (name: string): boolean => record(statuses[name]).tombstone === true;
	need(
		statusNames.length > 0 &&
			statusNames.every(
				(name) =>
					/^[a-z]+$/.test(name) &&
					(isTombstone(name) || nextOf(name).length > 0) &&
					nextOf(name).every((target) => statusNames.includes(target))
			),
		'statuses: { name: { next: [known statuses] } }'
	);
	need(statusNames.filter(isTombstone).length === 1, 'statuses: exactly one is the tombstone');
	need(!record(statuses.draft).coverage, 'statuses: draft allows placeholders (no coverage)');
	const testCode = record(t.testCode);
	const kinds = record(testCode.kinds);
	const kindNames = Object.keys(kinds);
	need(
		CODE_PREFIX.test(String(testCode.prefix)) && Number.isInteger(testCode.minDigits),
		'testCode: { prefix: T-XXX, minDigits: 3 } with an uppercase prefix'
	);
	need(
		kindNames.length > 0 &&
			kindNames.every((name) => {
				const kind = record(kinds[name]);
				return (
					Id.test(name) &&
					typeof kind.suffix === 'string' &&
					(kind.excludeSuffix === undefined || typeof kind.excludeSuffix === 'string') &&
					(kind.runSuffix === undefined || typeof kind.runSuffix === 'string') &&
					(kind.style === undefined || STYLES.includes(String(kind.style))) &&
					Array.isArray(kind.roots) &&
					kind.roots.length > 0
				);
			}),
		`testCode.kinds: { KIND: { roots: [folders], suffix, excludeSuffix?, style?: ${STYLES.join('|')} (default title) } } with uppercase KIND ids`
	);
	const levels = record(t.risk).levels;
	need(
		Array.isArray(levels) &&
			levels.length > 0 &&
			levels.every((level) => typeof level === 'string'),
		'risk: { levels: [critical, high, normal] }'
	);
	const sections = Array.isArray(t.sections) ? (t.sections as Record<string, unknown>[]) : [];
	const sectionIds = sections.map((s) => String(s.id));
	need(
		sections.length > 0 &&
			new Set(sectionIds).size === sections.length &&
			new Set(sections.map((s) => String(s.heading))).size === sections.length &&
			sections.every(
				(s) =>
					typeof s.id === 'string' &&
					typeof s.heading === 'string' &&
					typeof s.required === 'boolean' &&
					['text', 'items', 'list', 'keys'].includes(String(s.kind)) &&
					(s.kind !== 'items' || typeof s.prefix === 'string') &&
					(s.source === undefined ||
						(s.kind === 'keys' &&
							Array.isArray(s.source) &&
							s.source.length > 0 &&
							s.source.every((x) => typeof x === 'string' && x !== '')))
			),
		'sections: [{ id, heading, required, kind: text|items|list|keys, prefix for items, source (a command) for keys }] with unique ids and headings'
	);
	need(
		['rules', 'acceptance'].every((id) => sectionIds.includes(id)),
		'sections: the checker needs a rules section and an acceptance section'
	);
	const audit = record(t.audit);
	need(
		['maxRules', 'sharedRefs', 'similarTitle'].every(
			(k) => audit[k] === undefined || typeof audit[k] === 'number'
		) &&
			['sourceRoots', 'sourceExts', 'ignoreSuffixes'].every(
				(k) =>
					audit[k] === undefined ||
					(Array.isArray(audit[k]) && (audit[k] as unknown[]).every((v) => typeof v === 'string'))
			) &&
			(audit.docsDir === undefined || typeof audit.docsDir === 'string'),
		'audit: { maxRules, sharedRefs, similarTitle: numbers; sourceRoots, sourceExts, ignoreSuffixes: lists of strings; docsDir: a folder } (every key optional)'
	);
	const only = (where: string, value: unknown, allowed: string[]) => {
		const extra = Object.keys(record(value)).filter((k) => !allowed.includes(k));
		need(!extra.length, `${where}: unknown key ${extra.join(', ')} (allowed: ${allowed.join(', ')})`);
	};
	only('template', t, ['specCode', 'types', 'statuses', 'testCode', 'runners', 'risk', 'sections', 'frontmatter', 'select', 'audit']);
	const select = record(t.select);
	only('select', select, ['hub', 'hubTier', 'hubData', 'hubDataTier', 'full', 'harness', 'ordered', 'shell', 'extensions', 'roots']);
	only('select.shell', select.shell, ['paths', 'tier', 'fallback', 'kinds']);
	only('audit', t.audit, ['maxRules', 'sharedRefs', 'similarTitle', 'sourceRoots', 'sourceExts', 'ignoreSuffixes', 'docsDir']);
	const strings = (value: unknown) =>
		value === undefined || (Array.isArray(value) && value.every((v) => typeof v === 'string'));
	const isLevel = (value: unknown) => value === undefined || (Array.isArray(levels) && levels.includes(value));
	need(
		(select.hub === undefined ||
			(typeof select.hub === 'number' && select.hub >= 0 && select.hub <= 1)) &&
			isLevel(select.hubTier) &&
			isLevel(select.hubDataTier) &&
			strings(select.full) &&
			strings(select.hubData) &&
			strings(select.ordered) &&
			strings(select.extensions) &&
			strings(select.roots),
		'select: { hub: 0..1, hubTier and hubDataTier: a risk level, full, hubData, ordered, extensions, roots: lists of strings } (every key optional)'
	);
	const shell = record(select.shell);
	need(isLevel(shell.tier), `select.shell.tier must be one of the risk levels (${Array.isArray(levels) ? levels.join(', ') : ''})`);
	need(
		strings(shell.paths) && strings(shell.fallback) && strings(shell.kinds) && (shell.kinds as string[] | undefined ?? []).every((k) => kindNames.includes(k)),
		`select.shell: { paths, fallback: lists of paths; kinds: test kinds (${kindNames.join(', ')}); tier: a risk level }`
	);
	need(
		Object.entries(record(select.harness)).every(([kind, paths]) => kindNames.includes(kind) && strings(paths)),
		`select.harness: { <test kind>: [paths] } with a kind of ${kindNames.join(', ')}`
	);
	const isEnv = (v: unknown) =>
		v === undefined ||
		(typeof v === 'object' && v !== null && !Array.isArray(v) && Object.values(v).every((x) => typeof x === 'string'));
	const isCommand = (v: unknown): v is string[] =>
		Array.isArray(v) && v.length > 0 && v.every((x) => typeof x === 'string' && x !== '');
	const runners = record(t.runners);
	for (const [name, value] of Object.entries(runners)) {
		const r = record(value);
		const prepare = record(r.prepare);
		const groups = Object.values(record(r.groups)).map(record);
		only(`runners.${name}`, r, ['command', 'byCode', 'env', 'prepare', 'groups']);
		only(`runners.${name}.prepare`, r.prepare, ['command', 'skipIfEnv', 'setEnv']);
		for (const [group, g] of Object.entries(record(r.groups))) only(`runners.${name}.groups.${group}`, g, ['files', 'rest', 'env']);
		need(
			isCommand(r.command) &&
				(r.byCode === undefined || (isCommand(r.byCode) && r.byCode.includes('{pattern}'))) &&
				isEnv(r.env) &&
				(r.prepare === undefined ||
					(isCommand(prepare.command) &&
						(prepare.skipIfEnv === undefined || typeof prepare.skipIfEnv === 'string') &&
						isEnv(prepare.setEnv))) &&
				groups.every(
					(g) =>
						strings(g.files) &&
						isEnv(g.env) &&
						(g.rest === undefined || typeof g.rest === 'boolean') &&
						(g.rest === true || (Array.isArray(g.files) && g.files.length > 0))
				),
			`runners.${name}: { command: [program, args...], byCode?: [args, one with {pattern}], env?: {K: v}, prepare?: { command, skipIfEnv?, setEnv?: {K: v} }, groups?: { NAME: { files: [paths] or rest: true, env? } } }`
		);
		need(
			groups.filter((g) => g.rest === true).length <= 1,
			`runners.${name}.groups: one group with \`rest\` at most`
		);
	}
	for (const [name, kind] of Object.entries(kinds)) {
		only(`testCode.kinds.${name}`, kind, ['description', 'roots', 'suffix', 'excludeSuffix', 'runSuffix', 'style', 'runner']);
		const runner = record(kind).runner;
		need(
			runner === undefined || (typeof runner === 'string' && Object.hasOwn(runners, runner)),
			`kind ${name} names runner ${String(runner)}, which \`runners\` does not declare`
		);
	}
	const frontmatter = record(t.frontmatter);
	need(
		Number.isInteger(frontmatter.titleMax) && Number.isInteger(frontmatter.summaryMax),
		'frontmatter: { titleMax, summaryMax }'
	);
	if (problems.length) throw new Error(`${TEMPLATE_FILE} is invalid:\n  ${problems.join('\n  ')}`);
	const template = parsed as Template; // validated above
	for (const kind of Object.values(template.testCode.kinds)) kind.style ??= 'title';
	return template;
}

function parseItem(line: string, at: number, acceptance: boolean, token: RegExp): Item {
	const text = line.slice(2);
	const item: Item = {
		id: /^([A-Z]+\d+) /.exec(text)?.[1] ?? '',
		line: at,
		text,
		covers: [],
		tests: []
	};
	if (!acceptance) return item;
	item.covers = (/^\(([^)]*)\)\s*/.exec(text.replace(/^[A-Z]+\d+\s*/, ''))?.[1] ?? '')
		.split(',')
		.map((id) => id.trim())
		.filter(Boolean);
	// `[T-UNIT-001]` or `[T-UNIT-001, T-E2E-002]`; a lone `[` in the sentence ("no `[` key") is text, not a group
	item.tests = [...text.matchAll(/\[([^[\]]+)\]/g)]
		.flatMap((m) => m[1]!.split(/[\s,]+/))
		.filter((code) => token.test(code));
	return item;
}

/** Reads one spec file: frontmatter (flat `key: value` lines and `- item` lists), sections and items. */
export function parseSpec(file: string, text: string, template: Template): Spec {
	const lines = text.split('\n');
	const end = lines[0]?.trim() === '---' ? lines.indexOf('---', 1) : -1;
	const values: Record<string, string | string[]> = {};
	const keyLine: Record<string, number> = {};
	const problems: Diagnostic[] = [];
	let list: string[] | undefined;
	for (const [i, line] of (end > 0 ? lines.slice(1, end) : []).entries()) {
		const item = /^\s+-\s*(.*)$/.exec(line);
		const entry = /^([A-Za-z_]+):\s*(.*)$/.exec(line);
		const raw = item?.[1] ?? entry?.[2] ?? '';
		const bare = raw
			.replace(/^"(.*)"$/s, '$1')
			.replace(/^'(.*)'$/s, '$1')
			.replaceAll('\\"', '"');
		if (item) {
			if (list) list.push(bare);
		} else if (entry) {
			const key = entry[1]!;
			keyLine[key] = i + 2;
			list = undefined;
			if (KEYS[key] !== true)
				problems.push({
					file,
					line: i + 2,
					rule: 'frontmatter',
					message: `unknown frontmatter key ${key}`
				});
			else if (LISTS[key] === true) {
				list = [];
				values[key] = list;
			} else values[key] = bare;
		}
	}
	let fm: Frontmatter | undefined;
	if (end > 0) {
		const scalar = (key: string): string =>
			typeof values[key] === 'string' ? (values[key] as string) : '';
		const items = (key: string): string[] =>
			Array.isArray(values[key]) ? (values[key] as string[]) : [];
		fm = {
			code: scalar('code'),
			title: scalar('title'),
			type: scalar('type'),
			status: scalar('status'),
			summary: scalar('summary'),
			refs: items('refs'),
			related: items('related'),
			tests: items('tests')
		};
		for (const key of ['risk', 'reason', 'replaced_by'] as const) {
			const value = values[key];
			if (typeof value === 'string') fm[key] = value;
		}
	}
	const token = new RegExp(`^${template.testCode.prefix}-[A-Z0-9]+-\\d+$`);
	const sections: Section[] = [];
	let current: Section | undefined;
	for (const [i, line] of (end > 0 ? lines.slice(end + 1) : lines).entries()) {
		const at = end + i + 2;
		const heading = /^## (.+)$/.exec(line);
		if (heading) {
			current = {
				def: template.sections.find((d) => d.heading === heading[1]),
				heading: heading[1]!,
				line: at,
				items: [],
				lines: []
			};
			sections.push(current);
		} else if (current) {
			current.lines.push(line);
			if (line.startsWith('- '))
				current.items.push(parseItem(line, at, current.def?.id === 'acceptance', token));
		}
	}
	return { file, text, fm, keyLine, sections, problems };
}

export function walk(root: string, dir: string, out: string[]): void {
	let entries;
	try {
		entries = readdirSync(join(root, dir), { withFileTypes: true });
	} catch {
		return; // a root with no test yet
	}
	for (const entry of entries) {
		const path = posix.join(dir, entry.name);
		if (entry.isDirectory()) walk(root, path, out);
		else out.push(path);
	}
}

/** A test the runner does not run: `it.skip(`, `test.todo(`, `xit(` ... right before the title. */
const SKIPPED = /\b(?:(?:it|test|describe)\.(?:skip|todo|fixme)|xit|xdescribe)\s*\(\s*$/;
/** A skipped group (`describe.skip(...) {`) ends at the next line that closes it at the opening indentation. */
const SKIPPED_GROUP = /^([ \t]*)(?:(?:test\.)?describe\.(?:skip|todo|fixme)|xdescribe)\s*\(/gm;
/** A function whose first statement skips it proves nothing: GUT `pending(`, pytest `pytest.skip(`. */
const PENDING_BODY = /^\s*(?:pending|pytest\.skip)\(/;
const COMMENT_LINE = /^\s*(?:#|\/\/)/;

function skippedGroups(text: string): [number, number][] {
	const ranges: [number, number][] = [];
	for (const m of text.matchAll(SKIPPED_GROUP)) {
		const from = m.index ?? 0;
		const lineEnd = text.indexOf('\n', from);
		const opening = text.slice(from, lineEnd < 0 ? text.length : lineEnd);
		if (!/\{\s*$/.test(opening)) continue; // a one-line group holds no other test
		const end = text.slice(from + m[0].length).search(new RegExp(`^${m[1]}\\}`, 'm'));
		ranges.push([from, end < 0 ? text.length : from + m[0].length + end]);
	}
	return ranges;
}

/**
 * Every test code defined in a test file, by the style of its kind (`title` or `name`, see TestStyle). A code in a
 * comment, or inside a longer string, only mentions a test: it is not a definition.
 */
function scanTests(root: string, template: Template): { defs: TestDef[]; problems: Diagnostic[] } {
	const defs: TestDef[] = [];
	const problems: Diagnostic[] = [];
	const format = testCodeFormat(template);
	const { prefix } = template.testCode;
	for (const [kind, config] of Object.entries(template.testCode.kinds)) {
		const files: string[] = [];
		for (const folder of config.roots) walk(root, folder, files);
		const definition =
			config.style === 'title'
				? new RegExp(`(['"\`])(${prefix}-[A-Z0-9]+-\\d+)(?![\\w-])`, 'g')
				: new RegExp(
						`\\b(?:func|def|fn|function)\\s+test_(${prefix.replaceAll('-', '_')}_[A-Z0-9]+_\\d+)(?![A-Za-z0-9])`,
						'gi'
					);
		for (const file of files.sort()) {
			if (!file.endsWith(config.suffix) || (config.excludeSuffix && file.endsWith(config.excludeSuffix))) continue;
			const text = readFileSync(join(root, file), 'utf8');
			const groups = config.style === 'title' ? skippedGroups(text) : [];
			for (const m of text.matchAll(definition)) {
				const from = m.index ?? 0;
				const line = text.slice(0, from).split('\n').length;
				let code: string;
				let pending: boolean;
				if (config.style === 'title') {
					code = m[2]!;
					const before = text.slice(Math.max(0, from - 40), from); // a formatter may wrap the title below `it.skip(`
					pending =
						SKIPPED.test(before) || groups.some(([start, stop]) => from >= start && from < stop);
				} else {
					code = m[1]!.toUpperCase().replaceAll('_', '-');
					const stop = text.slice(from + m[0].length).search(/\n[ \t]*(?:func|def|fn|function)\s/);
					const body = text.slice(
						from + m[0].length,
						stop < 0 ? undefined : from + m[0].length + stop
					);
					const first = body
						.split('\n')
						.slice(1)
						.find((l) => l.trim() && !COMMENT_LINE.test(l));
					pending = PENDING_BODY.test(first ?? '');
				}
				const parts = format.exec(code);
				if (!parts)
					problems.push({
						file,
						line,
						rule: 'test-code-format',
						message: `${code} is not a valid test code`
					});
				else if (parts[1] !== kind)
					problems.push({
						file,
						line,
						rule: 'test-kind',
						message: `${code} is a ${parts[1]} code but this is a ${kind} test file`
					});
				defs.push({ code, kind, file, line, pending });
			}
		}
	}
	return { defs, problems };
}

export function loadProject(root: string): Project {
	const template = loadTemplate(root);
	const dir = join(root, SPECS_DIR);
	if (!existsSync(dir))
		throw new Error(
			`no ${SPECS_DIR}/ folder in ${root}: is it a project with specs? (afe-spec skill)`
		);
	const specs: Spec[] = [];
	const reading: Diagnostic[] = [];
	for (const rel of readdirSync(dir, { recursive: true, encoding: 'utf8' })) {
		const file = posix.join(SPECS_DIR, rel.split('\\').join('/'));
		if (
			statSync(join(root, file)).isDirectory() ||
			TEMPLATE_FILES.includes(file) ||
			GENERATED.includes(file)
		)
			continue;
		if (!file.endsWith('.md')) {
			reading.push({
				file,
				line: 1,
				rule: 'file-unexpected',
				message:
					'only spec .md files, the generated INDEX.md and TESTS.md, and the template belong in specs/'
			});
			continue;
		}
		specs.push(parseSpec(file, readFileSync(join(root, file), 'utf8'), template));
	}
	const { defs: tests, problems } = scanTests(root, template);
	return {
		root,
		template,
		specs: specs.sort((a, b) => a.file.localeCompare(b.file)),
		tests,
		reading: [...reading, ...problems]
	};
}

/** Line of a `- value` entry under a frontmatter key; the key's own line when the entry is not found. */
function valueLine(spec: Spec, value: string, key: string): number {
	const start = spec.keyLine[key] ?? 1;
	const offset = spec.text
		.split('\n')
		.slice(start)
		.findIndex((l) => l.trim() === `- ${value}`);
	return start + offset + 1;
}

/** The valid keys of a `keys` section: what its `source` command prints, one per line (blank lines ignored). */
function keysFrom(root: string, def: SectionDef): Set<string> {
	const [program, ...args] = def.source!;
	try {
		const out = execFileSync(program!, args, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
		return new Set(out.split('\n').map((l) => l.trim()).filter(Boolean));
	} catch (e) {
		const why = e instanceof Error ? e.message.split('\n')[0] : String(e);
		throw new Error(`## ${def.heading}: source \`${def.source!.join(' ')}\` failed: ${why}`, { cause: e });
	}
}

function checkSections(spec: Spec, template: Template, at: Report, keysOf: (def: SectionDef) => Set<string> | undefined): void {
	const seen = new Set<string>();
	let last = -1;
	for (const section of spec.sections) {
		const index = section.def ? template.sections.indexOf(section.def) : -1;
		if (!section.def || seen.has(section.def.id)) {
			at(
				spec,
				section.line,
				'section-unknown',
				section.def
					? `## ${section.heading} appears twice`
					: `## ${section.heading} is not a section (${template.sections.map((s) => s.heading).join(', ')})`
			);
			continue;
		}
		seen.add(section.def.id);
		if (index < last)
			at(
				spec,
				section.line,
				'section-order',
				`## ${section.heading} is out of order (${template.sections.map((s) => s.heading).join(' → ')})`
			);
		last = Math.max(last, index);
		if (section.def.kind === 'items') {
			const ids = new Set<string>();
			for (const item of section.items) {
				if (!item.id.startsWith(section.def.prefix ?? ''))
					at(
						spec,
						item.line,
						'item-format',
						`items of ## ${section.heading} start with ${section.def.prefix}<n>, as \`${section.def.prefix}1 ...\``
					);
				else if (ids.has(item.id))
					at(
						spec,
						item.line,
						'item-duplicate',
						`${item.id} appears twice in ## ${section.heading}`
					);
				ids.add(item.id);
			}
		}
		if (section.def.kind === 'keys') {
			const valid = keysOf(section.def);
			for (const [n, text] of section.lines.entries()) {
				if (!text.startsWith('- ')) continue;
				const key = /^- `([^`]+)`/.exec(text)?.[1];
				const line = section.line + 1 + n;
				if (!key) at(spec, line, 'item-format', `items of ## ${section.heading} start with a \`key\``);
				else if (valid && !valid.has(key))
					at(spec, line, 'key-unknown', `${key} is not a valid key for ## ${section.heading} (${section.def.source!.join(' ')})`);
			}
		}
		const empty =
			section.def.kind === 'items'
				? !section.items.length
				: section.def.kind === 'keys'
					? !section.lines.some((l) => l.startsWith('- '))
					: !section.lines.some((l) => l.trim());
		if (empty) at(spec, section.line, 'section-empty', `## ${section.heading} is empty`);
	}
	for (const def of template.sections)
		if (def.required && !seen.has(def.id))
			at(spec, 1, 'section-missing', `missing section ## ${def.heading}`);
}

/** Every rule and invariant is covered by an acceptance item; every acceptance item covers something and names a test. */
function checkCoverage(spec: Spec, at: Report): void {
	const ofId = (id: string) => spec.sections.filter((s) => s.def?.id === id);
	const claims = ofId('rules')
		.concat(ofId('invariants'))
		.flatMap((s) => s.items);
	const ids = new Set(claims.map((i) => i.id));
	const covered = new Set(ofId('acceptance').flatMap((s) => s.items.flatMap((i) => i.covers)));
	for (const claim of claims)
		if (!covered.has(claim.id))
			at(spec, claim.line, 'uncovered', `${claim.id} is covered by no acceptance item`);
	for (const item of ofId('acceptance').flatMap((s) => s.items)) {
		const unknown = item.covers.filter((c) => !ids.has(c));
		if (!item.covers.length || unknown.length)
			at(
				spec,
				item.line,
				'uncovered',
				`${item.id} must cover existing rules or invariants${unknown.length ? ` (unknown: ${unknown.join(', ')})` : ''}`
			);
		if (!item.tests.length) at(spec, item.line, 'no-test', `${item.id} names no test code`);
	}
}

function checkTombstone(
	spec: Spec,
	byCode: Map<string, Spec[]>,
	template: Template,
	at: Report
): void {
	const fm = spec.fm!;
	if (!fm.reason?.trim())
		at(spec, spec.keyLine.status ?? 1, 'tombstone', 'a removed spec needs a `reason:`');
	for (const key of ['refs', 'related', 'tests'] as const)
		if (fm[key].length)
			at(spec, spec.keyLine[key] ?? 1, 'tombstone', `a removed spec keeps no ${key}`);
	const target = fm.replaced_by ? byCode.get(fm.replaced_by)?.[0] : undefined;
	if (fm.replaced_by && (!target || template.statuses[target.fm?.status ?? '']?.tombstone))
		at(
			spec,
			spec.keyLine.replaced_by ?? 1,
			'related-missing',
			`replaced_by ${fm.replaced_by} must be an existing, live spec`
		);
}

/** The rules between the files: codes, sections, coverage, tests, refs and tombstones. */
function checkSpecs(project: Project, asSpec?: Spec, asStatus?: string): Diagnostic[] {
	// `asSpec` is checked as if it already had `asStatus`: a move to approved or implemented must leave nothing behind.
	const { root, template, specs, tests } = project;
	const out: Diagnostic[] = [];
	const at: Report = (spec, line, rule, message) =>
		out.push({ file: spec.file, line, rule, message });
	const specCode = new RegExp(
		`^${template.specCode.prefix}-(${Object.keys(template.types).join('|')})-(\\d{${template.specCode.minDigits},})$`
	);
	const testFormat = testCodeFormat(template);
	// A `keys` source runs once per check, and only when a spec has that section.
	const keySets = new Map<string, Set<string>>();
	const keysOf = (def: SectionDef): Set<string> | undefined => {
		if (!def.source) return undefined;
		if (!keySets.has(def.id)) keySets.set(def.id, keysFrom(root, def));
		return keySets.get(def.id);
	};
	const byCode = new Map<string, Spec[]>();
	for (const s of specs)
		if (s.fm?.code) byCode.set(s.fm.code, [...(byCode.get(s.fm.code) ?? []), s]);
	const named = new Set<string>();
	const live = (entries: string[]) => entries.filter((entry) => !entry.includes('<fill:'));
	const tombstone = (spec: Spec | undefined): boolean =>
		!!spec?.fm && template.statuses[spec.fm.status]?.tombstone === true;

	for (const spec of specs) {
		out.push(...spec.problems);
		const fm = spec.fm;
		if (!fm) {
			at(spec, 1, 'frontmatter', 'no frontmatter: the file must open with a --- line');
			continue;
		}
		const line = (key: string) => spec.keyLine[key] ?? 1;
		const parts = specCode.exec(fm.code);
		if (!parts)
			at(
				spec,
				line('code'),
				'code-format',
				`${fm.code || '(none)'} must look like ${template.specCode.prefix}-<TYPE>-${'0'.repeat(template.specCode.minDigits)} (types: ${Object.keys(template.types).join(', ')})`
			);
		if ((byCode.get(fm.code)?.length ?? 0) > 1)
			at(spec, line('code'), 'duplicate-code', `${fm.code} is used by more than one spec`);
		const [, dir = '', name = ''] = /^specs\/([^/]+)\/([^/]+)$/.exec(spec.file) ?? [];
		const home = parts ? template.types[parts[1]!]?.dir : undefined;
		if (home !== undefined && dir !== home)
			at(spec, line('code'), 'file-dir', `a ${parts![1]} spec lives in specs/${home}/`);
		else if (!dir) at(spec, 1, 'file-dir', 'a spec lives in specs/<type dir>/');
		if (name !== `${fm.code}.md`)
			at(spec, line('code'), 'file-name', `the file must be named ${fm.code}.md`);

		for (const key of ['title', 'type', 'status', 'summary'] as const)
			if (!fm[key]) at(spec, line(key), 'frontmatter', `${key}: missing`);
		if (fm.title.length > template.frontmatter.titleMax)
			at(
				spec,
				line('title'),
				'frontmatter',
				`title: ${fm.title.length} characters, at most ${template.frontmatter.titleMax}`
			);
		if (fm.summary.length > template.frontmatter.summaryMax)
			at(
				spec,
				line('summary'),
				'frontmatter',
				`summary: ${fm.summary.length} characters, at most ${template.frontmatter.summaryMax}`
			);
		if (parts && parts[1] !== fm.type)
			at(
				spec,
				line('type'),
				'type-mismatch',
				`type ${fm.type} does not match the code's ${parts[1]}`
			);
		if (!(fm.type in template.types))
			at(
				spec,
				line('type'),
				'frontmatter',
				`type: unknown type ${fm.type} (${Object.keys(template.types).join(', ')})`
			);
		if (fm.risk !== undefined && !template.risk.levels.includes(fm.risk))
			at(
				spec,
				line('risk'),
				'frontmatter',
				`risk: unknown level ${fm.risk} (${template.risk.levels.join(', ')})`
			);
		const statusName = spec === asSpec && asStatus ? asStatus : fm.status;
		const status = template.statuses[statusName];
		if (!status) {
			at(
				spec,
				line('status'),
				'frontmatter',
				`status: unknown status ${statusName} (${Object.keys(template.statuses).join(', ')})`
			);
			continue;
		}
		if (status.tombstone) {
			checkTombstone(spec, byCode, template, at);
			continue;
		}

		checkSections(spec, template, at, keysOf);
		const acceptance = spec.sections.find((s) => s.def?.id === 'acceptance');
		const codes = namedTests(spec);
		for (const code of codes) named.add(code);
		for (const ref of live(fm.refs))
			if (!existsSync(join(root, ref)))
				at(spec, valueLine(spec, ref, 'refs'), 'ref-missing', `ref ${ref} does not exist`);
		for (const rel of live(fm.related)) {
			const target = byCode.get(rel)?.[0];
			const where = valueLine(spec, rel, 'related');
			if (!target || rel === fm.code)
				at(
					spec,
					where,
					'related-missing',
					rel === fm.code ? 'a spec cannot relate to itself' : `related spec ${rel} does not exist`
				);
			else if (tombstone(target))
				at(
					spec,
					where,
					'related-removed',
					`${rel} is removed${target.fm?.replaced_by ? `; see ${target.fm.replaced_by}` : ''}`
				);
		}
		for (const code of live(fm.tests))
			if (!testFormat.test(code))
				at(
					spec,
					valueLine(spec, code, 'tests'),
					'test-code-format',
					`${code} is not a valid test code (${template.testCode.prefix}-<${Object.keys(template.testCode.kinds).join('|')}>-${'0'.repeat(template.testCode.minDigits)})`
				);

		if (!status.coverage) continue;
		const placeholder = spec.text.split('\n').findIndex((l) => l.includes('<fill:'));
		if (placeholder >= 0)
			at(spec, placeholder + 1, 'placeholder', `${statusName} specs have no <fill: ...> left`);
		if (!fm.refs.length)
			at(
				spec,
				line('refs'),
				'refs-empty',
				`${statusName} specs name the files or docs they describe in refs`
			);
		checkCoverage(spec, at);
		const inBody = new Set(acceptance?.items.flatMap((i) => i.tests) ?? []);
		const onlyListed = fm.tests.filter((code) => !inBody.has(code));
		const onlyNamed = [...inBody].filter((code) => !fm.tests.includes(code));
		if (onlyListed.length || onlyNamed.length)
			at(
				spec,
				line('tests'),
				'tests-mismatch',
				`tests: must list exactly the codes named in Acceptance (only in tests: ${onlyListed.join(', ') || 'none'}; only in Acceptance: ${onlyNamed.join(', ') || 'none'})`
			);
		if (status.testsExist)
			for (const code of codes) {
				const defs = tests.filter((d) => d.code === code);
				const where = valueLine(spec, code, 'tests');
				if (!defs.length) at(spec, where, 'test-missing', `${code} is the name of no test`);
				else if (defs.every((d) => d.pending))
					at(
						spec,
						where,
						'test-skipped',
						`${code} is pending (${defs[0]!.file}:${defs[0]!.line}): it proves nothing`
					);
			}
	}

	const defined = new Map<string, number>();
	for (const d of tests) defined.set(d.code, (defined.get(d.code) ?? 0) + 1);
	for (const d of tests) {
		if ((defined.get(d.code) ?? 0) > 1)
			out.push({
				file: d.file,
				line: d.line,
				rule: 'test-duplicate',
				message: `${d.code} is defined more than once`
			});
		if (!named.has(d.code))
			out.push({
				file: d.file,
				line: d.line,
				rule: 'test-orphan',
				message: `${d.code} is named by no spec`
			});
	}
	return out;
}

/** Every file `index` writes and `check` compares: the same specs always give the same bytes. */
export function generatedFiles(project: Project): { file: string; text: string }[] {
	const { template, specs, tests } = project;
	const kinds = Object.keys(template.testCode.kinds);
	const statuses = Object.keys(template.statuses);
	const readable = specs.filter((s) => s.fm !== undefined);
	const ordered = [...readable].sort((a, b) => a.fm!.code.localeCompare(b.fm!.code));
	const index: string[] = [
		'# Spec index',
		'',
		NOTICE,
		'',
		'Read this first to get the project: one row per spec. Then `spec.ts show <code>` for the full spec of what you touch,',
		'`spec.ts impact <path>` for the specs covering a file (`specs/TESTS.md` is the map of every test code, to look one up,',
		'never to read). A status followed by a risk (`implemented, high`) marks a spec whose tests run first. Spec codes are',
		`\`${template.specCode.prefix}-<TYPE>-NNN\`, test codes \`${template.testCode.prefix}-<${kinds.join('|')}>-NNN\` (in the name or title of a test).`,
		`The rules are in \`${templateFile(project.root)}\`; the method is the \`afe-spec\` skill.`,
		'',
		'## Summary',
		'',
		`| Type | ${statuses.join(' | ')} | Total |`,
		`| --- | ${statuses.map(() => '---:').join(' | ')} | ---: |`
	];
	for (const type of Object.keys(template.types)) {
		const of = readable.filter((s) => s.fm!.type === type);
		index.push(
			`| ${type} | ${statuses.map((status) => of.filter((s) => s.fm!.status === status).length).join(' | ')} | ${of.length} |`
		);
	}
	const byKind = kinds.map(
		(kind) => `${kind} ${new Set(tests.filter((d) => d.kind === kind).map((d) => d.code)).size}`
	);
	index.push('', `Test codes in test names: ${byKind.join(', ')}.`);
	for (const [type, def] of Object.entries(template.types)) {
		const of = ordered.filter((s) => s.fm!.type === type);
		if (!of.length) continue;
		index.push(
			'',
			`## ${type}`,
			'',
			def.description,
			'',
			'| Code | Title | Status | Summary |',
			'| --- | --- | --- | --- |'
		);
		for (const { fm } of of) {
			const removed = template.statuses[fm!.status]?.tombstone;
			const summary = removed
				? `${fm!.summary} (removed: ${fm!.reason ?? ''}${fm!.replaced_by ? `; see ${fm!.replaced_by}` : ''})`
				: fm!.summary;
			const cells = [fm!.title, summary].map((text) =>
				text.replaceAll('|', '\\|').replaceAll('\n', ' ')
			);
			const status = fm!.risk ? `${fm!.status}, ${fm!.risk}` : fm!.status;
			index.push(`| \`${fm!.code}\` | ${cells[0]} | ${status} | ${cells[1]} |`);
		}
	}

	const owner = new Map<string, string[]>();
	for (const spec of ordered)
		for (const code of namedTests(spec))
			owner.set(code, [...(owner.get(code) ?? []), spec.fm!.code]);
	const format = testCodeFormat(template);
	const key = (code: string): [number, number] => {
		const m = format.exec(code);
		return [kinds.indexOf(m?.[1] ?? ''), Number(m?.[2])];
	};
	const rows = [...new Set([...owner.keys(), ...tests.map((d) => d.code)])].sort(
		(a, b) => key(a)[0] - key(b)[0] || key(a)[1] - key(b)[1]
	);
	const table: string[] = [
		'# Test codes',
		'',
		NOTICE,
		'',
		'| Test | Defined in | Spec |',
		'| --- | --- | --- |'
	];
	for (const code of rows) {
		const def = tests.find((d) => d.code === code);
		table.push(
			`| \`${code}\` | ${def ? `\`${def.file}\`` : '(planned)'} | ${(owner.get(code) ?? []).map((c) => `\`${c}\``).join(' ')} |`
		);
	}
	return [
		{ file: GENERATED[0]!, text: `${index.join('\n')}\n` },
		{ file: GENERATED[1]!, text: `${table.join('\n')}\n` }
	];
}

export function checkIndex(project: Project): Diagnostic[] {
	return generatedFiles(project).flatMap(({ file, text }) => {
		const path = join(project.root, file);
		const current = existsSync(path) ? readFileSync(path, 'utf8') : undefined;
		const state = current === undefined ? 'missing' : current === text ? '' : 'out of date';
		return state
			? [{ file, line: 1, rule: 'stale-index', message: `${state}: run \`spec.ts index\`` }]
			: [];
	});
}

/** Every problem of a project, sorted by file and line. */
export function check(root: string): Diagnostic[] {
	const project = loadProject(root);
	return [...project.reading, ...checkSpecs(project), ...checkIndex(project)].sort(
		(a, b) => a.file.localeCompare(b.file) || a.line - b.line || a.rule.localeCompare(b.rule)
	);
}

export function writeIndex(root: string): void {
	for (const { file, text } of generatedFiles(loadProject(root)))
		writeFileSync(join(root, file), text);
}

function findSpec(project: Project, code: string): Spec {
	const spec = project.specs.find((s) => s.fm?.code === code);
	if (!spec?.fm) throw new Error(`no spec ${code} in ${project.root}`);
	return spec;
}

export function newSpec(root: string, type: string, title: string): string {
	const template = loadTemplate(root);
	const def = template.types[type];
	if (!def)
		throw new Error(`unknown spec type ${type} (${Object.keys(template.types).join(', ')})`);
	const pattern = new RegExp(`^${template.specCode.prefix}-${type}-(\\d+)\\.md$`);
	const taken: number[] = [];
	try {
		for (const name of readdirSync(join(root, SPECS_DIR, def.dir)))
			taken.push(Number(pattern.exec(name)?.[1]));
	} catch {
		// the first spec of this type
	}
	const code = `${template.specCode.prefix}-${type}-${String(Math.max(0, ...taken) + 1).padStart(template.specCode.minDigits, '0')}`;
	const covers = template.sections
		.filter((s) => s.id === 'rules' || s.id === 'invariants')
		.map((s) => `${s.prefix}1`);
	const kinds = Object.keys(template.testCode.kinds);
	const fills: Record<string, string> = {
		rules: 'When ..., the system shall ...',
		invariants: 'what must never happen',
		acceptance: 'Given ..., When ..., Then ...',
		decisions: 'what was chosen, and why'
	};
	const body: string[] = [];
	for (const section of template.sections) {
		body.push(`## ${section.heading}`, '');
		if (section.kind === 'items')
			body.push(
				section.id === 'acceptance'
					? `- ${section.prefix}1 (${covers.join(', ')}) <fill: ${fills.acceptance}> [<fill: a ${kinds.join('|')} code, from spec.ts next-test>]`
					: `- ${section.prefix}1 <fill: ${fills[section.id] ?? 'one item'}>`,
				''
			);
		else
			body.push(
				`<fill: ${section.kind === 'text' ? 'one paragraph: what this capability gives its users or the team' : 'optional: delete this section when nothing applies'}>`,
				''
			);
	}
	const file = `${SPECS_DIR}/${def.dir}/${code}.md`;
	mkdirSync(dirname(join(root, file)), { recursive: true });
	writeFileSync(
		join(root, file),
		[
			'---',
			`code: ${code}`,
			`title: ${JSON.stringify(title)}`,
			`type: ${type}`,
			'status: draft',
			`summary: <fill: one line, ${template.frontmatter.summaryMax} characters at most>`,
			'refs:',
			'  - <fill: a file or doc of the project this spec describes>',
			'related:',
			'  - <fill: S-...>',
			'tests:',
			'  - <fill: a test code>',
			'---',
			'',
			...body
		].join('\n')
	);
	return file;
}

export function nextTestCode(root: string, kind: string): string {
	const project = loadProject(root);
	const { prefix, minDigits } = project.template.testCode;
	const format = testCodeFormat(project.template);
	if (!project.template.testCode.kinds[kind])
		throw new Error(
			`unknown test kind ${kind} (${Object.keys(project.template.testCode.kinds).join(', ')})`
		);
	const codes = [...project.tests.map((d) => d.code), ...project.specs.flatMap(namedTests)];
	const taken = codes.map((code) => format.exec(code)).filter((m) => m?.[1] === kind);
	return `${prefix}-${kind}-${String(Math.max(0, ...taken.map((m) => Number(m![2]))) + 1).padStart(minDigits, '0')}`;
}

export function setStatus(root: string, code: string, status: string): void {
	const project = loadProject(root);
	const spec = findSpec(project, code);
	const fm = spec.fm!;
	const allowed = project.template.statuses[fm.status]?.next ?? [];
	if (!allowed.includes(status))
		throw new Error(
			`${code} cannot go from ${fm.status} to ${status} (allowed: ${allowed.join(', ') || 'nothing'})`
		);
	if (project.template.statuses[status]?.coverage) {
		const problems = [...project.reading, ...checkSpecs(project, spec, status)];
		if (problems.length)
			throw new Error(
				`${code} is not ready for ${status}:\n${problems.map((d) => `${d.file}:${d.line}  ${d.rule}  ${d.message}`).join('\n')}`
			);
	}
	const lines = spec.text.split('\n');
	lines[spec.keyLine.status! - 1] = `status: ${status}`;
	writeFileSync(join(root, spec.file), lines.join('\n'));
}

export function showSpec(root: string, code: string): string {
	const project = loadProject(root);
	const spec = findSpec(project, code);
	const related = spec.fm!.related.map((rel) => {
		const other = project.specs.find((s) => s.fm?.code === rel)?.fm;
		return other ? `- \`${rel}\` ${other.title} (${other.status})` : `- \`${rel}\` (missing)`;
	});
	return related.length ? `${spec.text}\nRelated:\n${related.join('\n')}\n` : spec.text;
}

/** Turns a spec into a tombstone; returns the test codes that no other spec names (delete their tests). */
export function removeSpec(
	root: string,
	code: string,
	reason: string,
	replacedBy?: string
): string[] {
	const project = loadProject(root);
	const spec = findSpec(project, code);
	const fm = spec.fm!;
	if (!reason.trim()) throw new Error(`${code} needs a reason (--reason "...")`);
	const original = (key: string) =>
		spec.text.split('\n')[spec.keyLine[key] ? spec.keyLine[key] - 1 : 0] ?? key;
	const lines = [
		'---',
		`code: ${fm.code}`,
		original('title'),
		original('type'),
		'status: removed',
		original('summary'),
		`reason: ${JSON.stringify(reason)}`,
		...(replacedBy ? [`replaced_by: ${replacedBy}`] : []),
		'---',
		''
	];
	writeFileSync(join(root, spec.file), lines.join('\n'));
	const others = new Set(project.specs.filter((s) => s !== spec).flatMap(namedTests));
	return namedTests(spec).filter((code2) => !others.has(code2));
}

export function impact(root: string, paths: string[]): { path: string; specs: string[] }[] {
	const project = loadProject(root);
	return paths.map((path) => ({
		path,
		specs: project.specs
			.filter((s) =>
				(s.fm?.refs ?? []).some(
					(ref) => ref === path || ref.startsWith(`${path}/`) || path.startsWith(`${ref}/`)
				)
			)
			.map((s) => s.fm!.code)
	}));
}

/** Files git sees changed in `root` (edited or untracked), paths relative to `root`. */
export function changedPaths(root: string, base = 'HEAD'): string[] {
	if (base.startsWith('-')) throw new Error(`--base takes a git ref, not ${base}`);
	const opts = { cwd: root, encoding: 'utf8' } as const;
	const changed = execFileSync('git', ['diff', '--name-only', base, '--relative'], opts)
		.split('\n')
		.filter(Boolean);
	const untracked = execFileSync('git', ['ls-files', '--others', '--exclude-standard'], opts)
		.split('\n')
		.filter(Boolean);
	return [...new Set([...changed, ...untracked])].sort();
}

