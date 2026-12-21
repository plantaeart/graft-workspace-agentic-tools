#!/usr/bin/env node
// Which tests a change needs: the test files that reach the changed files through imports, then the tests of the specs
// that list those files in `refs`, then what the project's `select` rules add (app entry points, harness files, hubs
// of data). It lists tests, it never runs them: `tests --run` does that from the template's `runners`.
import { namedTests, type Project, type Template } from './spec-core.ts';
import { buildGraph, reaching, under, type Graph } from './spec-graph.ts';

export interface Selected {
	kind: string;
	file: string;
	/** The test codes to run in this file (every code the file defines when `whole`). */
	codes: string[];
	/** The whole file is run as is. Otherwise only `codes`, by filter. */
	whole: boolean;
}

export interface Plan {
	tests: Selected[];
	/** Per changed path: why tests were or were not found for it. */
	notes: string[];
}

export interface SelectOptions {
	/** Changed paths. */
	paths: string[];
	/** Every test instead of the ones the paths need; with no paths and no `all`, nothing is selected. */
	all?: boolean;
	/** A risk level: only tests of that level and more severe. */
	tier?: string;
	/** Test kinds to keep (`UNIT`, `E2E`); none = all. */
	kinds?: string[];
	/** Follow imports all the way even for a hub file. */
	transitive?: boolean;
	/** Run the whole files that hold the chosen tests, not only the tests chosen by code. */
	whole?: boolean;
}

const DEFAULTS = { hub: 0.25, hubTier: 'high' };

/** The kind of test file `file` is, by the template's roots and suffixes; undefined when it is no test file. */
export function kindOfFile(template: Template, file: string): string | undefined {
	return Object.entries(template.testCode.kinds).find(
		([, k]) =>
			k.roots.some((r) => under(file, r)) &&
			file.endsWith(k.suffix) &&
			!(k.excludeSuffix && file.endsWith(k.excludeSuffix))
	)?.[0];
}

export const isLive = (project: Project, status: string): boolean =>
	!project.template.statuses[status]?.tombstone;

/** Test codes -> their most severe risk rank (0 = most severe), and the rank of a spec without `risk`. */
export function riskRanks(project: Project): { rank: Map<string, number>; none: number } {
	const { levels } = project.template.risk;
	const none = levels.length - 1;
	const rank = new Map<string, number>();
	for (const s of project.specs) {
		if (!s.fm || !isLive(project, s.fm.status)) continue;
		const r = s.fm.risk === undefined ? none : levels.indexOf(s.fm.risk);
		for (const code of namedTests(s)) rank.set(code, Math.min(rank.get(code) ?? none, r));
	}
	return { rank, none };
}

export function liveSpecsCovering(project: Project, path: string) {
	return project.specs.filter(
		(s) => s.fm && isLive(project, s.fm.status) && s.fm.refs.some((r) => under(path, r))
	);
}

/** Which tests to run for the changed paths. */
export function selectTests(project: Project, opts: SelectOptions, graph?: Graph): Plan {
	const { root, template, tests } = project;
	const g = graph ?? buildGraph(root, template);
	const rules = template.select ?? {};
	const levels = template.risk.levels;
	const { rank, none } = riskRanks(project);
	const tier = opts.tier && opts.tier !== 'all' ? levels.indexOf(opts.tier) : none;
	if (tier < 0) throw new Error(`unknown tier ${opts.tier} (${levels.join(', ')}, all)`);
	const filtered = tier < none;
	const kinds = opts.kinds?.map((k) => k.toUpperCase());
	const notes: string[] = [];

	const hubShare = rules.hub ?? DEFAULTS.hub;
	const hubLimitOf = (path: string) =>
		levels.indexOf(
			(rules.hubData ?? []).some((r) => under(path, r))
				? (rules.hubDataTier ?? levels[0]!)
				: (rules.hubTier ?? DEFAULTS.hubTier)
		);
	const full = rules.full ?? [];
	const ordered = rules.ordered ?? [];

	/** A test file the runner can be given: a file of a kind with a `runSuffix` that lacks it only defines tests. */
	const runnable = (file: string): boolean => {
		const kind = kindOfFile(template, file);
		const run = kind && template.testCode.kinds[kind]?.runSuffix;
		return !!kind && (!run || file.endsWith(run));
	};
	const testFiles = [...g.files].filter(runnable).sort();
	const wanted = (file: string) => !kinds || kinds.includes(kindOfFile(template, file) ?? '');
	const whole = new Set<string>();
	const codeSel = new Set<string>();
	const defined = (file: string) => tests.filter((d) => d.file === file && !d.pending);

	/** The tests of the listed kinds at the shell's risk and above: the app's entry points reach every feature. */
	const addShell = (why: string) => {
		const shell = rules.shell ?? {};
		const shellKinds = shell.kinds ?? Object.keys(template.testCode.kinds);
		const limit = levels.indexOf(shell.tier ?? levels[0]!);
		const codes = tests.filter((d) => !d.pending && shellKinds.includes(d.kind) && (rank.get(d.code) ?? none) <= limit);
		for (const d of codes) codeSel.add(d.code);
		notes.push(
			`${why}: the ${new Set(codes.map((d) => d.code)).size} ${shellKinds.join('/')} tests of ${levels[limit]} risk and above run too`
		);
	};

	if (opts.all) for (const f of testFiles) whole.add(f);
	else if (!opts.paths.length) notes.push('no changed file: nothing to run (--all selects every test)');
	else if (opts.paths.some((p) => full.some((r) => under(p, r)))) {
		notes.push('a project-wide file changed: every test is selected');
		for (const f of testFiles) whole.add(f);
	} else {
		for (const [kind, harness] of Object.entries(rules.harness ?? {}))
			if (opts.paths.some((p) => harness.some((r) => under(p, r)))) {
				notes.push(`the harness of ${kind} changed: every ${kind} test runs`);
				for (const f of testFiles) if (kindOfFile(template, f) === kind) whole.add(f);
			}
		for (const path of opts.paths) {
			const entry = (rules.shell?.paths ?? []).some((r) => under(path, r));
			if (entry) addShell(`${path} is an app entry point`);
			const exists = g.files.has(path);
			let reach = exists ? [...reaching(g, [path])].filter(runnable) : [];
			if (!opts.transitive && reach.length > hubShare * testFiles.length) {
				// A hub is reached by too many test files to run them all: the files that name it, and the tests of the
				// hub's tier and above among the ones that reach it through others.
				const wide = new Set(reach);
				reach = [...reaching(g, [path], true)].filter(runnable);
				const named = new Set(reach);
				const limit = hubLimitOf(path);
				const kept = tests.filter(
					(d) => wide.has(d.file) && !named.has(d.file) && !d.pending && (rank.get(d.code) ?? none) <= limit
				);
				for (const d of kept) codeSel.add(d.code);
				notes.push(
					`${path} is a hub (${wide.size} of ${testFiles.length} test files reach it): the files that name it run, plus ${kept.length} tests of ${levels[limit]} risk and above among the others (--transitive: all)`
				);
			}
			for (const f of reach) whole.add(f);
			const specs = liveSpecsCovering(project, path);
			for (const s of specs) for (const c of namedTests(s)) codeSel.add(c);
			notes.push(
				`${path}: ${exists ? `${reach.length} test file(s) reach it` : 'gone from disk (the typecheck finds who imported it)'}; ${specs.length} spec(s) cover it`
			);
			if (exists && !reach.length && !specs.length && !kindOfFile(template, path)) {
				if (!entry && (rules.shell?.fallback ?? []).some((r) => under(path, r)))
					addShell(`  no test or spec reaches ${path}, a route`);
				else notes.push(`  no test or spec reaches ${path}: only typecheck and lint cover it`);
			}
		}
	}

	const inTier = (code: string) => (rank.get(code) ?? none) <= tier;
	const byFile = new Map<string, Selected>();
	for (const file of [...whole].filter(wanted).sort()) {
		const kind = kindOfFile(template, file)!;
		const codes = defined(file).map((d) => d.code);
		// under a tier filter only the tests of that tier run: by code, not the file as it is
		if (!filtered) byFile.set(file, { kind, file, codes, whole: true });
		else if (codes.some(inTier)) byFile.set(file, { kind, file, codes: codes.filter(inTier), whole: false });
	}
	for (const code of [...codeSel].sort()) {
		const def = tests.find((d) => d.code === code && !d.pending);
		if (!def || !wanted(def.file) || !inTier(code)) continue;
		// A test defined in a helper runs inside the files of its kind that import the helper.
		const homes = runnable(def.file)
			? [def.file]
			: [...reaching(g, [def.file])].filter((f) => runnable(f) && kindOfFile(template, f) === def.kind);
		if (!homes.length)
			notes.push(`${code} is defined in ${def.file}, which no file that runs imports: it does not run`);
		for (const file of homes) {
			const at = byFile.get(file) ?? { kind: def.kind, file, codes: [], whole: false };
			if (!at.whole && !at.codes.includes(code)) at.codes.push(code);
			byFile.set(file, at);
		}
	}
	// A file whose tests need the ones before them, or any file with `whole`, runs as it is.
	for (const s of byFile.values())
		if (!s.whole && (opts.whole || ordered.includes(s.file))) {
			s.whole = true;
			s.codes = defined(s.file).map((d) => d.code);
		}
	return { tests: [...byFile.values()].sort((a, b) => a.file.localeCompare(b.file)), notes };
}

/** How the plan reads in a terminal: the notes, then one line per test file. */
export function renderPlan(plan: Plan): string {
	const lines = plan.notes.map((n) => (n.startsWith(' ') ? n : `- ${n}`));
	if (!plan.tests.length) lines.push('no test to run');
	for (const t of plan.tests)
		lines.push(`${t.kind}  ${t.file}  ${t.whole ? 'whole file' : `${t.codes.length} test(s): ${t.codes.join(' ')}`}`);
	return `${lines.join('\n')}\n`;
}
