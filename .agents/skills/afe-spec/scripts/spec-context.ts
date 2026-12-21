#!/usr/bin/env node
// The context of a spec, a test code or a path in one page: the rules, where each is proved (file and line range of the
// test, so the test is read alone), the files and the related specs. Plain node, no dependency.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { namedTests, type Project, type Spec, type TestStyle } from './spec-core.ts';
import { buildGraph, reaching, type Graph } from './spec-graph.ts';
import { kindOfFile, isLive, liveSpecsCovering, riskRanks } from './spec-select.ts';

/** About four characters to a token: enough to tell a 1k pack from a 60k read. */
const tokens = (chars: number) => `~${Math.ceil(chars / 4000)}k tokens`;

/**
 * The first and last line (1-based) of the test that defines a code at `line`. `title` style: from its `it(` to the line
 * that closes it. `name` style: the function, up to the line before the next line at or above its indentation.
 */
export function testRange(
	root: string,
	file: string,
	line: number,
	style: TestStyle
): [number, number] {
	const lines = readFileSync(join(root, file), 'utf8').split('\n');
	let start = line - 1;
	if (style === 'name') {
		const indent = /^\s*/.exec(lines[start] ?? '')![0].length;
		let end = start;
		for (let i = start + 1; i < lines.length; i++) {
			const l = lines[i]!;
			if (!l.trim()) continue;
			// the body is deeper; a closing brace at the function's own indentation still belongs to it
			if (/^\s*/.exec(l)![0].length > indent || (/^\s*[})\]]/.test(l) && /^\s*/.exec(l)![0].length === indent)) end = i;
			else break;
		}
		return [start + 1, end + 1];
	}
	// a formatter wraps a long title below `it(`
	for (
		let back = 0;
		back < 3 && start > 0 && !/\b(?:it|test)(?:\.\w+)?\(/.test(lines[start]!);
		back++
	)
		start--;
	const head = lines[start] ?? '';
	const indent = /^\s*/.exec(head)![0];
	if (/\)\s*;?\s*$/.test(head) && !/[{(]\s*$/.test(head)) return [start + 1, start + 1];
	// a wrapped signature (`}) => {` at the test's own indent) opens the body: the test ends at the closer that does not
	for (let i = start + 1; i < lines.length; i++)
		if (
			lines[i]!.startsWith(indent) &&
			/^[})\]]/.test(lines[i]!.slice(indent.length)) &&
			!/\{\s*$/.test(lines[i]!)
		)
			return [start + 1, i + 1];
	return [start + 1, start + 1];
}

type Live = Spec & { fm: NonNullable<Spec['fm']> };

function describeSpec(project: Project, spec: Live, rank: Map<string, number>, none: number): string[] {
	const { fm } = spec;
	const { levels } = project.template.risk;
	const section = (id: string) => spec.sections.find((s) => s.def?.id === id)?.items ?? [];
	const out = [
		`## ${fm.code} [${fm.status}, ${fm.risk ?? levels[none]}] ${fm.title}`,
		fm.summary,
		`refs: ${fm.refs.join(', ') || '-'}`
	];
	for (const item of [...section('rules'), ...section('invariants')])
		out.push(`- ${item.text}`);
	out.push('Proved by:');
	for (const item of section('acceptance')) {
		const where = item.tests.map((c) => {
			const def = project.tests.find((d) => d.code === c && !d.pending);
			if (!def) return `${c} (planned)`;
			const style = project.template.testCode.kinds[def.kind]!.style;
			const [from, to] = testRange(project.root, def.file, def.line, style);
			const r = levels[rank.get(c) ?? none];
			return `${c} ${def.file}:${from}-${to}${r === levels[none] ? '' : ` [${r}]`}`;
		});
		out.push(`- ${item.id} (${item.covers.join(', ')}): ${where.join('; ')}`);
	}
	const related = fm.related
		.map((c) => project.specs.find((s) => s.fm?.code === c)?.fm)
		.filter((x): x is NonNullable<typeof x> => !!x);
	if (related.length) out.push('Related:', ...related.map((r) => `- ${r.code} ${r.title}`));
	return out;
}

/** The context of a spec code, a test code or a path, sized against the whole files it replaces. */
export function contextPack(project: Project, target: string, graph?: Graph): string {
	const { root, template } = project;
	const { rank, none } = riskRanks(project);
	const live = (s: Spec): s is Live => !!s.fm && isLive(project, s.fm.status);
	let specs: Live[];
	const head: string[] = [];

	if (target.startsWith(`${template.specCode.prefix}-`)) {
		const spec = project.specs.find((s) => s.fm?.code === target);
		if (!spec || !live(spec)) throw new Error(`no live spec ${target}`);
		specs = [spec];
	} else if (target.startsWith(`${template.testCode.prefix}-`)) {
		const def = project.tests.find((d) => d.code === target);
		if (!def) throw new Error(`no test ${target}`);
		const [from, to] = testRange(root, def.file, def.line, template.testCode.kinds[def.kind]!.style);
		specs = project.specs.filter((s): s is Live => live(s) && namedTests(s).includes(target));
		head.push(
			`# ${target} ${def.file}:${from}-${to} [${template.risk.levels[rank.get(target) ?? none]}]${def.pending ? ' (skipped)' : ''}`,
			`read it with: read ${def.file}:${from}-${to}`
		);
	} else {
		const g = graph ?? buildGraph(root, template);
		specs = liveSpecsCovering(project, target).filter(live);
		const files = [...reaching(g, [target])].filter((f) => kindOfFile(template, f)).sort();
		head.push(`# ${target}`);
		head.push(
			files.length
				? `test files that reach it (${files.length}): ${files.join(', ')}`
				: 'no test file reaches it'
		);
		if (!specs.length) head.push('no spec lists it in refs');
	}

	const body = specs.flatMap((s) => ['', ...describeSpec(project, s, rank, none)]);
	const text = [...head, ...body].join('\n');
	const whole = specs.reduce((n, s) => n + s.text.length, 0);
	const footer = specs.length
		? `\n\n(${tokens(text.length)}; the ${specs.length === 1 ? 'spec file is' : 'spec files are'} ${tokens(whole)}: \`spec.ts show <code>\` for Intent, Decisions and Out of scope)`
		: '';
	return `${text}${footer}\n`;
}
