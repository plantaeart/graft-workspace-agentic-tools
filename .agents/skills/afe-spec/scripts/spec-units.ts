#!/usr/bin/env node
// What each test depends on, as fingerprints: the contract a ledger reads to know when a passed test is stale.
// A dependency is a unit (see spec-symbols.ts) with a role:
//   own      the test's file and the spec(s) that name it: a change there is a change to the test itself;
//   use      what the test file uses of the project (symbols, or files without TypeScript);
//   ref      the `refs` of the spec(s) that name it: the code the spec describes. A ref file the test already uses
//            (through its symbols) is left out: those symbols track it more closely than the whole file would;
//   related  the spec files and refs of the specs they list in `related`: a connection, never the test's own.
// A reader compares two reports: `own` differs -> the unit itself changed; only `closure` differs -> something it
// uses changed (a connection).
import { namedTests, type Project, type Spec } from './spec-core.ts';
import { buildGraph, type Graph } from './spec-graph.ts';
import { UnitIndex, loadTypeScript, type Precision, type Unit } from './spec-symbols.ts';

export type Role = 'own' | 'use' | 'ref' | 'related';
export interface Dep extends Unit {
	role: Role;
}
export interface TestUnits {
	file: string;
	deps: Dep[];
}
export interface UnitsReport {
	precision: Precision;
	tests: Record<string, TestUnits>;
	/** Codes asked for that no test file defines. */
	missing: string[];
}

export interface UnitsOptions {
	/** Test codes to report; none = every code a test file defines. */
	codes?: string[];
	/** Use whole files even when TypeScript is available. */
	files?: boolean;
	graph?: Graph;
}

/** A unit that is itself, not its closure: a test file or a spec has no closure of its own to follow. */
const alone = (u: Unit): Unit => ({ unit: u.unit, own: u.own, closure: u.own });

export function unitsFor(project: Project, opts: UnitsOptions = {}): UnitsReport {
	const { root, template } = project;
	const graph = opts.graph ?? buildGraph(root, template);
	const index = new UnitIndex(root, graph, opts.files ? undefined : loadTypeScript(root));
	const wanted = opts.codes ?? [...new Set(project.tests.map((t) => t.code))];
	const report: UnitsReport = { precision: index.precision, tests: {}, missing: [] };
	const live = (s: Spec) => !!s.fm && !template.statuses[s.fm.status]?.tombstone;

	for (const code of wanted) {
		const def = project.tests.find((t) => t.code === code);
		if (!def) {
			report.missing.push(code);
			continue;
		}
		const deps: Dep[] = [];
		const seen = new Set<string>();
		const add = (role: Role, u: Unit) => {
			const key = `${role}:${u.unit}`;
			if (!seen.has(key)) {
				seen.add(key);
				deps.push({ ...u, role });
			}
		};
		add('own', alone(index.fileUnit(def.file)));
		const specs = project.specs.filter((s) => live(s) && namedTests(s).includes(code));
		for (const s of specs) add('own', alone(index.fileUnit(s.file)));
		for (const u of index.usedBy(def.file)) add('use', u);
		const usedFiles = new Set(deps.filter((d) => d.role === 'use').map((d) => d.unit.split('#')[0]));
		for (const s of specs)
			for (const ref of s.fm!.refs) if (!usedFiles.has(ref)) add('ref', index.refUnit(ref));
		for (const s of specs)
			for (const rel of s.fm!.related) {
				const other = project.specs.find((x) => x.fm?.code === rel && live(x));
				if (!other) continue;
				add('related', alone(index.fileUnit(other.file)));
				for (const ref of other.fm!.refs) add('related', index.refUnit(ref));
			}
		report.tests[code] = { file: def.file, deps };
	}
	return report;
}
