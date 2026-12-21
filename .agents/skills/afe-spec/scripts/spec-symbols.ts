#!/usr/bin/env node
// Units of code and their fingerprints. A unit is an exported symbol (`src/a.ts#foo`) or a whole file (`src/a.ts`).
// Each has two hashes: `own` (its text alone) and `closure` (its text plus everything it uses, through the files it
// reaches). A change to `foo` changes the closure of every symbol that uses `foo`, and of nothing else.
//
// Symbols need the TypeScript compiler API, which is loaded from the project being read (its own node_modules, or the
// folder in SPEC_TYPESCRIPT): this tool installs nothing. Without it every unit is a whole file (precision `file`).
// Known limits: names are matched without scope analysis (a shadowed name counts as a use: more dirty, never less),
// a class is one unit (not its methods), dynamic imports and property lookups by string are not seen, packages are
// not versioned, and files that are not JS or TS (svelte, vue, json, css) are whole-file units.
import { createHash } from 'node:crypto';
import { readFileSync, statSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join } from 'node:path';
import { listFiles, type Graph } from './spec-graph.ts';

export interface Unit {
	unit: string;
	own: string;
	closure: string;
}
export type Precision = 'symbol' | 'file';
/** The compiler API is loaded at run time from the project: there are no types for it here. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Ts = any;

export const GONE = 'gone';
const sha = (text: string) => createHash('sha256').update(text).digest('hex').slice(0, 16);
const SCRIPT = /\.(?:[cm]?[jt]s|[jt]sx)$/;
const INIT = '#init';

/** The project's TypeScript (its node_modules, else the folder in SPEC_TYPESCRIPT); undefined when there is none. */
export function loadTypeScript(root: string): Ts | undefined {
	const attempts: (() => unknown)[] = [
		() => createRequire(join(root, 'package.json'))('typescript'),
		() => (process.env.SPEC_TYPESCRIPT ? createRequire(import.meta.url)(process.env.SPEC_TYPESCRIPT) : undefined)
	];
	for (const attempt of attempts)
		try {
			const ts = attempt() as Ts;
			if (ts?.createSourceFile) return ts;
		} catch {
			// not there: the next place
		}
	return undefined;
}

interface Decl {
	name: string;
	text: string;
	/** Identifiers used as such. */
	bare: Set<string>;
	/** `base.prop` uses: base -> props. */
	access: Map<string, Set<string>>;
	/** Modules imported only for their effect (`import './setup'`). */
	effects: string[];
}
interface Binding {
	from: string;
	name: string;
}
type ExportRef = { local: string } | { from: string; name: string };
interface FileInfo {
	decls: Map<string, Decl>;
	exports: Map<string, ExportRef>;
	stars: string[];
	imports: Map<string, Binding>;
	/** What the file itself uses, outside any declaration (a test file's body). */
	whole: Decl;
}
interface Node {
	own: string;
	deps: string[];
}

export class UnitIndex {
	readonly precision: Precision;
	private hashes = new Map<string, string>();
	private infos = new Map<string, FileInfo | undefined>();
	private nodes = new Map<string, Node>();
	private closures = new Map<string, string>();
	private root: string;
	private graph: Graph;
	private ts: Ts | undefined;

	// no parameter properties: node's strip-only mode cannot run them
	constructor(root: string, graph: Graph, ts: Ts | undefined) {
		this.root = root;
		this.graph = graph;
		this.ts = ts;
		this.precision = ts ? 'symbol' : 'file';
	}

	private content(path: string): string | undefined {
		try {
			return readFileSync(join(this.root, path), 'utf8');
		} catch {
			return undefined;
		}
	}

	private contentHash(path: string): string {
		let h = this.hashes.get(path);
		if (h === undefined) {
			const text = this.content(path);
			h = text === undefined ? GONE : sha(text);
			this.hashes.set(path, h);
		}
		return h;
	}

	/** A whole file as a unit; a folder as a unit is the hash of its files. */
	fileUnit(path: string): Unit {
		return this.unitOf(`f:${path}`);
	}

	refUnit(ref: string): Unit {
		const clean = ref.replace(/\/$/, '');
		try {
			if (statSync(join(this.root, clean)).isDirectory()) {
				const own = sha(
					listFiles(this.root, clean)
						.sort()
						.map((f) => `${f}:${this.contentHash(f)}`)
						.join('\n')
				);
				return { unit: `${clean}/`, own, closure: own };
			}
		} catch {
			// a missing ref is a file that is gone
		}
		return this.fileUnit(clean);
	}

	/** What a file uses of the rest of the project: the symbols it names (symbol precision) or the files it imports. */
	usedBy(file: string): Unit[] {
		if (this.ts) {
			const info = this.info(file);
			if (info) {
				// the file's own declarations are the file itself, already a unit of its own
				const own = `s:${file}#`;
				return this.refsOf(file, info, info.whole)
					.filter((id) => !id.startsWith(own))
					.map((id) => this.unitOf(id));
			}
		}
		return (this.graph.deps.get(file) ?? []).map((f) => this.fileUnit(f));
	}

	private unitOf(id: string): Unit {
		const node = this.node(id);
		const display = id.slice(2);
		return { unit: display, own: node.own, closure: this.closure(id) };
	}

	private node(id: string): Node {
		let node = this.nodes.get(id);
		if (node) return node;
		if (id.startsWith('f:')) {
			const path = id.slice(2);
			node = {
				own: this.contentHash(path),
				deps: (this.graph.deps.get(path) ?? []).map((d) => `f:${d}`)
			};
		} else {
			const [path, name] = [id.slice(2, id.indexOf('#', 2)), id.slice(id.indexOf('#', 2) + 1)];
			const info = this.info(path);
			const decl = info?.decls.get(name);
			node = decl
				? { own: sha(decl.text), deps: this.refsOf(path, info!, decl) }
				: { own: GONE, deps: [] };
		}
		this.nodes.set(id, node);
		return node;
	}

	/** The nodes a declaration uses: same-file declarations, imported symbols, and the file's own top-level code. */
	private refsOf(path: string, info: FileInfo, decl: Decl): string[] {
		const out = new Set<string>();
		const use = (name: string) => {
			if (name !== decl.name && info.decls.has(name)) out.add(`s:${path}#${name}`);
			else {
				const binding = info.imports.get(name);
				const id = binding && this.resolveBinding(path, binding);
				if (id) out.add(id);
			}
		};
		for (const name of decl.bare) use(name);
		for (const [base, props] of decl.access) {
			const binding = info.imports.get(base);
			if (binding?.name === '*') {
				for (const prop of props) {
					const id = this.resolveBinding(path, { from: binding.from, name: prop });
					if (id) out.add(id);
				}
			} else use(base);
		}
		for (const from of decl.effects) {
			const file = this.graph.resolve(path, from)?.file;
			if (file) out.add(`f:${file}`);
		}
		if (decl.name !== INIT && info.decls.has(INIT)) out.add(`s:${path}#${INIT}`);
		return [...out];
	}

	private resolveBinding(path: string, binding: Binding): string | undefined {
		const file = this.graph.resolve(path, binding.from)?.file;
		if (!file) return undefined; // a package: not tracked
		return binding.name === '*' ? `f:${file}` : this.resolveExport(file, binding.name, new Set());
	}

	private resolveExport(file: string, name: string, seen: Set<string>): string {
		const key = `${file}#${name}`;
		if (seen.has(key)) return `f:${file}`;
		seen.add(key);
		const info = this.info(file);
		if (!info) return `f:${file}`;
		const entry = info.exports.get(name);
		if (entry && 'local' in entry)
			return info.decls.has(entry.local) ? `s:${file}#${entry.local}` : `f:${file}`;
		if (entry) {
			const target = this.graph.resolve(file, entry.from)?.file;
			if (!target) return `f:${file}`;
			return entry.name === '*' ? `f:${target}` : this.resolveExport(target, entry.name, seen);
		}
		for (const star of info.stars) {
			const target = this.graph.resolve(file, star)?.file;
			if (target && this.info(target)?.exports.has(name)) return this.resolveExport(target, name, seen);
		}
		return `f:${file}`; // an export the tool cannot place: the whole file, to be safe
	}

	/** The hash of a node and of everything it reaches; a cycle shares one hash (Tarjan's components). */
	private closure(start: string): string {
		const done = this.closures.get(start);
		if (done !== undefined) return done;
		const meta = new Map<string, { index: number; low: number; open: boolean }>();
		const stack: string[] = [];
		let counter = 0;
		const visit = (v: string): void => {
			const m = { index: counter, low: counter, open: true };
			counter++;
			meta.set(v, m);
			stack.push(v);
			const deps = this.node(v).deps;
			for (const w of deps) {
				if (this.closures.has(w)) continue;
				const seen = meta.get(w);
				if (!seen) {
					visit(w);
					m.low = Math.min(m.low, meta.get(w)!.low);
				} else if (seen.open) m.low = Math.min(m.low, seen.index);
			}
			if (m.low !== m.index) return;
			const members: string[] = [];
			let w: string;
			do {
				w = stack.pop()!;
				meta.get(w)!.open = false;
				members.push(w);
			} while (w !== v);
			const inside = new Set(members);
			const owns = members.map((x) => this.node(x).own).sort();
			const outside = [
				...new Set(members.flatMap((x) => this.node(x).deps).filter((d) => !inside.has(d)))
			]
				.map((d) => this.closures.get(d)!)
				.sort();
			const hash = sha(`${owns.join(',')}|${outside.join(',')}`);
			for (const x of members) this.closures.set(x, hash);
		};
		visit(start);
		return this.closures.get(start)!;
	}

	/** The top-level declarations, exports and imports of a script file; undefined for any other file. */
	private info(path: string): FileInfo | undefined {
		if (this.infos.has(path)) return this.infos.get(path);
		const ts = this.ts;
		const text = SCRIPT.test(path) ? this.content(path) : undefined;
		const info = ts && text !== undefined ? this.analyze(ts, path, text) : undefined;
		this.infos.set(path, info);
		return info;
	}

	private analyze(ts: Ts, path: string, text: string): FileInfo {
		const source = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true);
		// The node's tokens, one space apart: layout and comments do not count, a string keeps every character.
		const scanner = ts.createScanner(ts.ScriptTarget.Latest, true, ts.LanguageVariant.Standard);
		const print = (node: Ts): string => {
			scanner.setText(source.text, node.getStart(source), node.end - node.getStart(source));
			const tokens: string[] = [];
			while (scanner.scan() !== ts.SyntaxKind.EndOfFileToken) tokens.push(scanner.getTokenText());
			return tokens.join(' ');
		};
		const info: FileInfo = {
			decls: new Map(),
			exports: new Map(),
			stars: [],
			imports: new Map(),
			whole: { name: '', text: '', bare: new Set(), access: new Map(), effects: [] }
		};
		const initParts: string[] = [];
		const init: Decl = { name: INIT, text: '', bare: new Set(), access: new Map(), effects: [] };

		/** Collects the identifiers a subtree uses into `into`. */
		const collect = (node: Ts, into: Decl): void => {
			if (ts.isImportDeclaration(node) || ts.isInterfaceDeclaration(node) || ts.isTypeAliasDeclaration(node)) return;
			if (ts.isPropertyAccessExpression(node)) {
				if (ts.isIdentifier(node.expression)) {
					const props = into.access.get(node.expression.text) ?? new Set<string>();
					props.add(node.name.text);
					into.access.set(node.expression.text, props);
				} else collect(node.expression, into);
				return;
			}
			if (ts.isIdentifier(node)) into.bare.add(node.text);
			else ts.forEachChild(node, (child: Ts) => collect(child, into));
		};
		const declare = (name: string, node: Ts, extra?: Ts): void => {
			const prior = info.decls.get(name);
			const piece = print(node);
			const decl: Decl = prior ?? { name, text: '', bare: new Set(), access: new Map(), effects: [] };
			decl.text += `${piece}\n`;
			collect(extra ?? node, decl);
			info.decls.set(name, decl);
		};
		const hasModifier = (node: Ts, kind: number) =>
			node.modifiers?.some((m: Ts) => m.kind === kind) ?? false;
		const exported = (node: Ts) => hasModifier(node, ts.SyntaxKind.ExportKeyword);
		const isDefault = (node: Ts) => hasModifier(node, ts.SyntaxKind.DefaultKeyword);
		const bindingNames = (name: Ts): string[] =>
			ts.isIdentifier(name)
				? [name.text]
				: name.elements.flatMap((e: Ts) => (ts.isOmittedExpression(e) ? [] : bindingNames(e.name)));

		for (const statement of source.statements) {
			if (ts.isImportDeclaration(statement)) {
				const from = statement.moduleSpecifier.text as string;
				const clause = statement.importClause;
				if (!clause) init.effects.push(from);
				else if (!clause.isTypeOnly) {
					if (clause.name) info.imports.set(clause.name.text, { from, name: 'default' });
					const bindings = clause.namedBindings;
					if (bindings && ts.isNamespaceImport(bindings))
						info.imports.set(bindings.name.text, { from, name: '*' });
					else if (bindings)
						for (const e of bindings.elements)
							if (!e.isTypeOnly)
								info.imports.set(e.name.text, { from, name: (e.propertyName ?? e.name).text });
				}
			} else if (ts.isExportDeclaration(statement)) {
				if (statement.isTypeOnly) continue;
				const from = statement.moduleSpecifier?.text as string | undefined;
				const clause = statement.exportClause;
				if (!clause && from) info.stars.push(from);
				else if (clause && ts.isNamespaceExport(clause) && from)
					info.exports.set(clause.name.text, { from, name: '*' });
				else if (clause)
					for (const e of clause.elements)
						if (!e.isTypeOnly) {
							const local = (e.propertyName ?? e.name).text as string;
							info.exports.set(e.name.text, from ? { from, name: local } : { local });
						}
			} else if (ts.isInterfaceDeclaration(statement) || ts.isTypeAliasDeclaration(statement)) {
				// erased when the code runs
			} else if (ts.isFunctionDeclaration(statement) || ts.isClassDeclaration(statement) || ts.isEnumDeclaration(statement)) {
				const name = statement.name?.text ?? 'default';
				declare(name, statement);
				if (exported(statement)) info.exports.set(isDefault(statement) ? 'default' : name, { local: name });
			} else if (ts.isVariableStatement(statement)) {
				for (const d of statement.declarationList.declarations)
					for (const name of bindingNames(d.name)) {
						declare(name, d);
						if (exported(statement)) info.exports.set(name, { local: name });
					}
			} else if (ts.isExportAssignment(statement)) {
				declare('default', statement.expression);
				info.exports.set('default', { local: 'default' });
			} else {
				initParts.push(print(statement));
				collect(statement, init);
			}
		}
		if (initParts.length || init.effects.length) {
			init.text = initParts.join('\n');
			info.decls.set(INIT, init);
		}
		for (const statement of source.statements)
			if (!ts.isImportDeclaration(statement)) collect(statement, info.whole);
		info.whole.effects = init.effects;
		return info;
	}
}
