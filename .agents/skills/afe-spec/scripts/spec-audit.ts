#!/usr/bin/env node
// The softer checks that `check` cannot make a gate of: where the specs do not reach yet, and where they may have
// fallen behind. Reads the project only; git (optional) adds the drift of refs changed after their spec.
import { execFileSync } from 'node:child_process';
import { readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { namedTests, type Project } from './spec-core.ts';
import { listFiles, under } from './spec-graph.ts';
import { isLive, kindOfFile } from './spec-select.ts';

export interface Finding {
	/** `warn`: something to fix or decide; `info`: coverage still to build (specs do not cover everything yet). */
	level: 'warn' | 'info';
	rule: string;
	/** A spec code, or a file path. */
	subject: string;
	message: string;
}

export interface Stats {
	specs: number;
	sourceFiles: number;
	sourceCovered: number;
	docs: number;
	docsCovered: number;
	testFiles: number;
	testFilesTagged: number;
	/** Live specs per risk level, most severe first. */
	risk: [level: string, specs: number][];
}

export interface AuditResult {
	findings: Finding[];
	stats: Stats;
}

/** When a path last changed, in epoch ms (uncommitted changes count as now); undefined when git does not know it. */
export interface GitInfo {
	lastChange(path: string): number | undefined;
}

const DEFAULTS = {
	maxRules: 10,
	sharedRefs: 5,
	similarTitle: 0.8,
	sourceRoots: ['src'],
	sourceExts: ['.ts', '.js', '.svelte', '.vue', '.py', '.go', '.rs'],
	ignoreSuffixes: ['.test.ts', '.spec.ts', '.d.ts'],
	docsDir: 'docs'
};

/** Last change of a path from git: Infinity while it has uncommitted changes; undefined when git does not track it. */
export function gitInfo(root: string): GitInfo {
	const run = (...args: string[]) =>
		execFileSync('git', args, { cwd: root, encoding: 'utf8', stdio: 'pipe' }).trim();
	const cache = new Map<string, number | undefined>();
	return {
		lastChange(path) {
			if (!cache.has(path)) {
				let when: number | undefined;
				try {
					const log = run('log', '-1', '--format=%ct', '--', path);
					if (log) when = run('status', '--porcelain', '--', path) ? Infinity : Number(log) * 1000;
				} catch {
					when = undefined;
				}
				cache.set(path, when);
			}
			return cache.get(path);
		}
	};
}

const TEST_CALL = /\b(?:it|test)(?:\.[a-z]+)?\s*\(/g;
const TEST_FUNCTION = /\b(?:def|func|fn|function)\s+test_/g;
const TITLE = /^\s*(?:it|test)(?:\.[a-z]+)?\(\s*(['"`])((?:(?!\1).)*)\1/gm;

/** The words of a test title, without its test code. */
const words = (title: string, prefix: string) =>
	new Set(
		title
			.replace(new RegExp(`^${prefix}-[A-Z0-9]+-\\d+\\s*`), '')
			.toLowerCase()
			.match(/[a-z]{3,}/g) ?? []
	);

/**
 * Tests of different files whose titles say nearly the same: the same behavior proved twice, or two copies of one test.
 * Titles of five words or fewer are too short to compare. Only quoted-title tests have a title to read.
 */
function similarTitles(project: Project, files: string[], threshold: number): [string, string, string][] {
	const prefix = project.template.testCode.prefix;
	const titles: { file: string; title: string; words: Set<string> }[] = [];
	for (const file of files)
		if (project.template.testCode.kinds[kindOfFile(project.template, file)!]?.style === 'title')
			for (const m of readFileSync(join(project.root, file), 'utf8').matchAll(TITLE))
				titles.push({ file, title: m[2]!, words: words(m[2]!, prefix) });
	const byWord = new Map<string, number[]>();
	titles.forEach((t, i) => {
		for (const w of t.words) byWord.set(w, [...(byWord.get(w) ?? []), i]);
	});
	const out: [string, string, string][] = [];
	titles.forEach((a, i) => {
		if (a.words.size < 5) return;
		const shared = new Map<number, number>();
		for (const w of a.words)
			for (const j of byWord.get(w)!) if (j > i) shared.set(j, (shared.get(j) ?? 0) + 1);
		for (const [j, n] of shared) {
			const b = titles[j]!;
			if (b.file !== a.file && n / (a.words.size + b.words.size - n) >= threshold)
				out.push([a.file, b.file, a.title.replace(new RegExp(`^${prefix}-[A-Z0-9]+-\\d+\\s*`), '')]);
		}
	});
	return out;
}

export function auditProject(project: Project, opts: { git?: GitInfo } = {}): AuditResult {
	const { root, template, specs, tests } = project;
	const cfg = { ...DEFAULTS, ...template.audit };
	const findings: Finding[] = [];
	const add = (level: Finding['level'], rule: string, subject: string, message: string) =>
		findings.push({ level, rule, subject, message });

	const live = specs.filter((s) => s.fm && isLive(project, s.fm.status));
	const refs = live.flatMap((s) => s.fm!.refs);
	const covered = (path: string) => refs.some((ref) => under(path, ref));
	const refUsers = new Map<string, number>();
	for (const ref of refs) refUsers.set(ref, (refUsers.get(ref) ?? 0) + 1);

	for (const spec of live) {
		const fm = spec.fm!;
		const ruleCount = spec.sections.find((s) => s.def?.id === 'rules')?.items.length ?? 0;
		if (ruleCount > cfg.maxRules)
			add('warn', 'spec-large', fm.code, `${ruleCount} rules (more than ${cfg.maxRules}): split it into capabilities`);

		const specTime = opts.git?.lastChange(spec.file);
		if (specTime !== undefined) {
			// A folder's last change is the last change of any file in it: it would flag the spec after every edit there.
			// A ref many specs share (a concept doc, a hub file) changes for reasons that are not this spec's.
			const files = fm.refs.filter((ref) => {
				try {
					return (refUsers.get(ref) ?? 0) <= cfg.sharedRefs && !statSync(join(root, ref)).isDirectory();
				} catch {
					return false; // a missing ref is `check`'s to report
				}
			});
			const newer = files.filter((ref) => (opts.git!.lastChange(ref) ?? 0) > specTime);
			if (newer.length)
				add('warn', 'spec-drift', fm.code, `${newer.join(', ')} changed after this spec: is it still true?`);
		}

		if (!template.statuses[fm.status]?.testsExist) {
			const planned = namedTests(spec).filter((c) => !tests.some((d) => d.code === c));
			if (planned.length)
				add('info', 'spec-planned', fm.code, `${fm.status}; tests still to write: ${planned.join(', ')}`);
		}
	}

	const all = listFiles(root);
	const code = all
		.filter((f) => cfg.sourceRoots.some((r) => under(f, r)))
		.filter((f) => cfg.sourceExts.some((e) => f.endsWith(e)))
		.filter((f) => !cfg.ignoreSuffixes.some((s) => f.endsWith(s)) && !kindOfFile(template, f))
		.sort();
	for (const file of code)
		if (!covered(file)) add('info', 'code-unspecified', file, 'no spec lists it (or its folder) in refs');

	const docs = all.filter((f) => under(f, cfg.docsDir) && f.endsWith('.md')).sort();
	for (const file of docs)
		if (!covered(file)) add('info', 'doc-unspecified', file, 'no spec lists it in refs');

	const testFiles = all.filter((f) => kindOfFile(template, f)).sort();
	const counted = testFiles.map((file) => {
		const style = template.testCode.kinds[kindOfFile(template, file)!]!.style;
		const text = readFileSync(join(root, file), 'utf8');
		return {
			file,
			tests: [...text.matchAll(style === 'title' ? TEST_CALL : TEST_FUNCTION)].length,
			codes: tests.filter((d) => d.file === file).length
		};
	});
	const withTests = counted.filter((f) => f.tests > 0);
	for (const f of withTests)
		if (!f.codes) add('info', 'test-untagged', f.file, `${f.tests} test(s), none carries a code`);

	for (const [a, b, title] of similarTitles(project, testFiles, cfg.similarTitle))
		add('info', 'test-similar', `${a} ~ ${b}`, title);

	findings.sort((a, b) => a.rule.localeCompare(b.rule) || a.subject.localeCompare(b.subject));
	return {
		findings,
		stats: {
			specs: specs.length,
			sourceFiles: code.length,
			sourceCovered: code.filter(covered).length,
			docs: docs.length,
			docsCovered: docs.filter(covered).length,
			testFiles: withTests.length,
			testFilesTagged: withTests.filter((f) => f.codes > 0).length,
			risk: template.risk.levels.map((level): [string, number] => [
				level,
				live.filter((s) => (s.fm!.risk ?? template.risk.levels.at(-1)) === level).length
			])
		}
	};
}

const FILE_RULES = new Set(['code-unspecified', 'doc-unspecified', 'test-untagged']);

/** The audit as text: coverage lines, every warning, then what is still unspecified grouped by folder (`all`: file by file). */
export function renderAudit(
	{ findings, stats }: AuditResult,
	{ all = false, drift = false }: { all?: boolean; drift?: boolean } = {}
): string {
	const part = (n: number, of: number) => `${n}/${of}${of ? ` (${Math.round((100 * n) / of)}%)` : ''}`;
	const out = [
		'spec audit',
		`  specs                        ${stats.specs}`,
		`  code files named in refs     ${part(stats.sourceCovered, stats.sourceFiles)}`,
		`  docs named in refs           ${part(stats.docsCovered, stats.docs)}`,
		`  test files with a test code  ${part(stats.testFilesTagged, stats.testFiles)}`,
		`  specs by risk                ${stats.risk.map(([level, n]) => `${level} ${n}`).join(', ')}`
	];
	const warns = findings.filter((f) => f.level === 'warn');
	const drifting = warns.filter((f) => f.rule === 'spec-drift');
	const shown = drift ? warns : warns.filter((f) => f.rule !== 'spec-drift');
	out.push('', warns.length ? 'warnings:' : 'no warnings');
	for (const f of shown) out.push(`  ${f.rule}  ${f.subject}  ${f.message}`);
	if (drifting.length && !drift)
		out.push(
			`  spec-drift  ${drifting.length} spec(s) have a ref that changed after them (--drift lists them; \`spec.ts impact\` names the specs of your own change)`
		);

	const infos = findings.filter((f) => f.level === 'info');
	if (infos.length) out.push('', `still to specify (${all ? 'every file' : 'by folder; --all lists files'}):`);
	for (const rule of new Set(infos.map((f) => f.rule))) {
		const of = infos.filter((f) => f.rule === rule);
		out.push(`  ${rule}: ${of.length}`);
		if (!FILE_RULES.has(rule) || all) {
			for (const f of of) out.push(`    ${f.subject}${FILE_RULES.has(rule) ? '' : `  ${f.message}`}`);
			continue;
		}
		const folders = new Map<string, number>();
		for (const f of of) {
			const folder = f.subject.split('/').slice(0, -1).slice(0, 3).join('/') || '.';
			folders.set(folder, (folders.get(folder) ?? 0) + 1);
		}
		for (const [folder, n] of [...folders].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])))
			out.push(`    ${folder}/  ${n}`);
	}
	return `${out.join('\n')}\n`;
}
