#!/usr/bin/env node
// Spec-driven development of any project: `node spec.ts [--root <project>] <command>` (plain node with type stripping, no dependency).
// The rules are data (specs/spec-template.yaml of the project); the method is the afe-spec skill. The library is spec-core.ts.
import { realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
	GENERATED,
	changedPaths,
	check,
	checkIndex,
	impact,
	loadProject,
	newSpec,
	nextTestCode,
	removeSpec,
	setStatus,
	showSpec,
	writeIndex
} from './spec-core.ts';
import { auditProject, gitInfo, renderAudit } from './spec-audit.ts';
import { contextPack } from './spec-context.ts';
import { renderRun, run, runPlan } from './spec-run.ts';
import { renderPlan, selectTests } from './spec-select.ts';
import { unitsFor } from './spec-units.ts';

const USAGE = `usage: node spec.ts [--root <project>] <command>
  check                    validate every spec, test code and the generated files (exit 1 on any problem)
  index [--check]          regenerate specs/INDEX.md and specs/TESTS.md; --check: exit 1 unless both are current
  new <TYPE> "<title>"     scaffold the next spec of a type (a draft)
  next-test <KIND>         print the next free test code of a kind
  show <code>              a spec in full, plus a line per related spec
  impact [path...] [--base <ref>]
                           specs whose refs cover the paths (default: files changed in git since <ref>, default HEAD)
  tests [path...] [--all] [--tier <risk>] [--kind <K,K>] [--transitive] [--whole] [--base <ref>] [--json] [--run [--dry-run]]
                           the tests a change needs: test files that reach the paths through imports, then the tests of
                           the specs covering them (default paths: files changed in git); lists, never runs
  context <spec|test|path> one page: the rules, where each is proved (file:lines), refs, related specs
  codes                    JSON: every test code a test file defines, with its file, kind and whether it is skipped
  units [--codes <T-code,T-code>] [--files]
                           JSON: for each test, the units it depends on (its file and spec, what it uses, the spec refs,
                           related specs) with an own and a closure fingerprint; symbol precision when the project's
                           TypeScript is found, else whole files (--files forces that). Read by afe-test-ledger
  audit [--all] [--drift] [--strict]
                           what no spec covers yet, specs that may be stale or too big, untagged and duplicate tests;
                           never a gate unless --strict (exit 1 on a warning)
  status <code> <status>   move a spec along the lifecycle (checked)
  remove <code> --reason "..." [--replaced-by <code>]   turn a spec into a tombstone; prints the tests to delete`;

/** The command line: returns the exit code (0 ok, 1 problems, 2 usage or a refused command). */
export function main(argv: string[]): number | Promise<number> {
	const args = [...argv];
	const rootAt = args.indexOf('--root');
	const root = rootAt >= 0 ? (args.splice(rootAt, 2)[1] ?? '.') : '.';
	const [command, ...rest] = args;
	const option = (name: string): string | undefined => {
		const at = rest.indexOf(name);
		return at < 0 ? undefined : rest.splice(at, 2)[1];
	};
	const need = (count: number) => {
		if (rest.length < count) throw new Error(USAGE);
	};
	try {
		switch (command) {
			case 'check': {
				const diagnostics = check(root);
				for (const d of diagnostics) console.log(`${d.file}:${d.line}  ${d.rule}  ${d.message}`);
				if (diagnostics.length) {
					console.log(
						`spec check: ${diagnostics.length} problem${diagnostics.length === 1 ? '' : 's'}`
					);
					return 1;
				}
				const { specs, tests } = loadProject(root);
				console.log(
					`spec check: ok (${specs.length} specs, ${new Set(tests.map((d) => d.code)).size} test codes)`
				);
				return 0;
			}
			case 'index': {
				if (!rest.includes('--check')) {
					writeIndex(root);
					console.log(`wrote ${GENERATED.join(' and ')}`);
					return 0;
				}
				const stale = checkIndex(loadProject(root));
				console.log(
					stale.length
						? stale.map((d) => `${d.file}:${d.line}  ${d.rule}  ${d.message}`).join('\n')
						: 'spec index: up to date'
				);
				return stale.length ? 1 : 0;
			}
			case 'new':
				need(2);
				console.log(newSpec(root, rest[0]!, rest[1]!));
				return 0;
			case 'next-test':
				need(1);
				console.log(nextTestCode(root, rest[0]!));
				return 0;
			case 'show':
				need(1);
				console.log(showSpec(root, rest[0]!));
				return 0;
			case 'impact': {
				const base = option('--base');
				const hits = impact(root, rest.length ? rest : changedPaths(root, base)).filter(
					(h) => h.specs.length
				);
				if (!hits.length) console.log('no spec refers to these paths');
				else for (const hit of hits) console.log(`${hit.path}  ->  ${hit.specs.join(' ')}`);
				return 0;
			}
			case 'tests': {
				const flag = (name: string): boolean => {
					const at = rest.indexOf(name);
					if (at >= 0) rest.splice(at, 1);
					return at >= 0;
				};
				const json = flag('--json');
				const all = flag('--all');
				const transitive = flag('--transitive');
				const whole = flag('--whole');
				const tier = option('--tier');
				const kinds = option('--kind')?.split(',');
				const base = option('--base');
				const doRun = flag('--run');
				const dry = flag('--dry-run');
				const project = loadProject(root);
				const plan = selectTests(project, {
					paths: rest.length ? rest : all ? [] : changedPaths(root, base),
					all,
					tier,
					kinds,
					transitive,
					whole
				});
				if (doRun) {
					const commands = runPlan(project, plan);
					console.log(renderPlan(plan).trimEnd());
					if (dry || !commands.invocations.length) {
						console.log(renderRun(commands));
						return 0;
					}
					return run(root, commands).catch((e: unknown) => {
						console.error(`FAIL: ${e instanceof Error ? e.message : e}`);
						return 2;
					});
				}
				if (!project.template.runners) {
					console.log(json ? JSON.stringify(plan, null, 2) : renderPlan(plan).trimEnd());
					return 0;
				}
				const commands = runPlan(project, plan);
				console.log(
					json
						? JSON.stringify({ ...plan, run: commands }, null, 2)
						: `${renderPlan(plan)}run:\n${renderRun(commands)
								.split('\n')
								.map((l) => `  ${l}`)
								.join('\n')}`
				);
				return 0;
			}
			case 'codes':
				console.log(
					JSON.stringify(
						loadProject(root).tests.map(({ code, file, kind, pending }) => ({ code, file, kind, pending })),
						null,
						2
					)
				);
				return 0;
			case 'units': {
				const files = rest.includes('--files');
				if (files) rest.splice(rest.indexOf('--files'), 1);
				const codes = option('--codes')?.split(',').filter(Boolean);
				console.log(JSON.stringify(unitsFor(loadProject(root), { codes, files }), null, 2));
				return 0;
			}
			case 'audit': {
				const flag = (name: string): boolean => {
					const at = rest.indexOf(name);
					if (at >= 0) rest.splice(at, 1);
					return at >= 0;
				};
				const result = auditProject(loadProject(root), { git: gitInfo(root) });
				const strict = flag('--strict');
				console.log(
					renderAudit(result, { all: flag('--all'), drift: flag('--drift') }).trimEnd()
				);
				return strict && result.findings.some((f) => f.level === 'warn') ? 1 : 0;
			}
			case 'context':
				need(1);
				process.stdout.write(contextPack(loadProject(root), rest[0]!));
				return 0;
			case 'status':
				need(2);
				setStatus(root, rest[0]!, rest[1]!);
				console.log(`${rest[0]} is now ${rest[1]}. Run \`spec.ts index\`.`);
				return 0;
			case 'remove': {
				need(1);
				const orphans = removeSpec(
					root,
					rest[0]!,
					option('--reason') ?? '',
					option('--replaced-by')
				);
				console.log(
					`${rest[0]} removed. Run \`spec.ts index\`${orphans.length ? ` and delete its tests: ${orphans.join(', ')}` : ''}.`
				);
				return 0;
			}
			default:
				console.log(USAGE);
				return command ? 2 : 0;
		}
	} catch (e) {
		console.error(`FAIL: ${e instanceof Error ? e.message : e}`);
		return 2;
	}
}

if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url))
	process.exitCode = await main(process.argv.slice(2));
