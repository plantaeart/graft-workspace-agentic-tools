#!/usr/bin/env node
// A small YAML reader for project config files, with no dependency. Plain node with type stripping.
// It reads what such files use: comments, block maps and lists (nested by indentation), one-line flow maps and lists
// (`{ a: 1, b: [x, y] }`), quoted and plain strings, numbers, booleans and null. It refuses, with the line number,
// everything else (anchors, tags, block scalars `|` and `>`, multi-line flow collections, tabs as indentation, duplicate
// keys) instead of guessing. A `.json` file is read as JSON.
// This file is copied, byte for byte, into every skill that reads config; a repository check keeps the copies equal.
import { fileURLToPath } from 'node:url';

interface Line {
	no: number;
	indent: number;
	text: string;
}

class YamlError extends Error {
	constructor(no: number, message: string) {
		super(`yaml line ${no}: ${message}`);
	}
}

/** The text without its trailing comment: a `#` starts one at the start of the text or after a space, outside quotes. */
function stripComment(raw: string): string {
	let quote = '';
	for (let i = 0; i < raw.length; i++) {
		const c = raw[i]!;
		const before = raw[i - 1];
		if (quote) {
			if (c === '\\' && quote === '"') i++;
			else if (c === quote) quote = '';
		} else if ((c === '"' || c === "'") && (i === 0 || /[\s[{,:-]/.test(before!))) quote = c;
		else if (c === '#' && (i === 0 || /\s/.test(before!))) return raw.slice(0, i);
	}
	return raw;
}

function linesOf(text: string): Line[] {
	const out: Line[] = [];
	text.split(/\r?\n/).forEach((raw, i) => {
		const no = i + 1;
		const body = stripComment(raw).trimEnd();
		if (!body.trim()) return;
		const lead = /^[ \t]*/.exec(body)![0];
		if (lead.includes('\t')) throw new YamlError(no, 'a tab in the indentation (use spaces)');
		out.push({ no, indent: lead.length, text: body.slice(lead.length) });
	});
	return out;
}

const UNSUPPORTED = /^(?:[&*!]|[|>][-+0-9]*$)/;

function resolve(text: string): unknown {
	if (text === '' || text === 'null' || text === '~') return null;
	if (text === 'true' || text === 'True') return true;
	if (text === 'false' || text === 'False') return false;
	if (/^-?\d+$/.test(text)) return Number(text);
	if (/^-?(?:\d+\.\d*|\.\d+)(?:[eE][-+]?\d+)?$|^-?\d+[eE][-+]?\d+$/.test(text)) return Number(text);
	return text;
}

/** A quoted string starting at `at` in `src`; returns it and the index after the closing quote. */
function quoted(src: string, at: number, no: number): [string, number] {
	const q = src[at]!;
	let out = '';
	for (let i = at + 1; i < src.length; i++) {
		const c = src[i]!;
		if (q === '"' && c === '\\') {
			const e = src[++i];
			const map: Record<string, string> = { n: '\n', t: '\t', r: '\r', '"': '"', '\\': '\\', '/': '/' };
			if (e === undefined || !(e in map)) throw new YamlError(no, `unknown escape \\${e ?? ''}`);
			out += map[e];
		} else if (q === "'" && c === "'" && src[i + 1] === "'") {
			out += "'";
			i++;
		} else if (c === q) return [out, i + 1];
		else out += c;
	}
	throw new YamlError(no, 'unterminated string');
}

/** A one-line flow collection or scalar. */
function flow(src: string, no: number): unknown {
	let i = 0;
	const ws = () => {
		while (i < src.length && /\s/.test(src[i]!)) i++;
	};
	const scalar = (stops: string): unknown => {
		ws();
		if (src[i] === '"' || src[i] === "'") {
			const [s, next] = quoted(src, i, no);
			i = next;
			return s;
		}
		const start = i;
		while (i < src.length && !stops.includes(src[i]!)) i++;
		const text = src.slice(start, i).trim();
		if (UNSUPPORTED.test(text)) throw new YamlError(no, `${text[0]} is not supported`);
		return resolve(text);
	};
	const value = (): unknown => {
		ws();
		if (src[i] === '{') {
			i++;
			const out: Record<string, unknown> = {};
			for (;;) {
				ws();
				if (src[i] === '}') {
					i++;
					return out;
				}
				if (i >= src.length) throw new YamlError(no, 'unterminated flow map');
				const key = String(scalar(':,}'));
				ws();
				if (src[i] !== ':') throw new YamlError(no, `expected ":" after ${key}`);
				i++;
				if (key in out) throw new YamlError(no, `duplicate key ${key}`);
				out[key] = value();
				ws();
				if (src[i] === ',') i++;
				else if (src[i] !== '}') throw new YamlError(no, src[i] === undefined ? 'unterminated flow map' : `unexpected ${src[i]}`);
			}
		}
		if (src[i] === '[') {
			i++;
			const out: unknown[] = [];
			for (;;) {
				ws();
				if (src[i] === ']') {
					i++;
					return out;
				}
				if (i >= src.length) throw new YamlError(no, 'unterminated flow list');
				out.push(value());
				ws();
				if (src[i] === ',') i++;
				else if (src[i] !== ']') throw new YamlError(no, src[i] === undefined ? 'unterminated flow list' : `unexpected ${src[i]}`);
			}
		}
		return scalar(',]}');
	};
	const result = value();
	ws();
	if (i < src.length) throw new YamlError(no, `unexpected ${src.slice(i)}`);
	return result;
}

/** The value written on the same line as its key or dash. */
function inline(text: string, no: number): unknown {
	const t = text.trim();
	if (UNSUPPORTED.test(t)) throw new YamlError(no, `${t[0]} is not supported (anchors, tags and block scalars are not read)`);
	if (t.startsWith('{') || t.startsWith('[') || t.startsWith('"') || t.startsWith("'")) return flow(t, no);
	if (/(?:^|\s):(?:\s|$)/.test(t)) throw new YamlError(no, 'a "key: value" is not allowed here');
	return resolve(t);
}

/** `key: rest` split at the first `:` that ends a key; undefined when the text is not a map entry. */
function entry(text: string): { key: string; rest: string } | undefined {
	if (text.startsWith('{') || text.startsWith('[')) return undefined;
	let key: string;
	let from: number;
	if (text[0] === '"' || text[0] === "'") {
		try {
			[key, from] = quoted(text, 0, 0);
		} catch {
			return undefined;
		}
		if (text[from] !== ':' || (text[from + 1] !== undefined && text[from + 1] !== ' ')) return undefined;
		return { key, rest: text.slice(from + 1).trim() };
	}
	const m = /^(.*?):(?:\s+(.*))?$/.exec(text);
	if (!m || /^\s*$/.test(m[1]!)) return undefined;
	return { key: m[1]!.trim(), rest: (m[2] ?? '').trim() };
}

const isSeq = (text: string) => text === '-' || text.startsWith('- ');

export function parseYaml(text: string): unknown {
	const lines = linesOf(text);
	let pos = 0;

	const node = (): unknown => {
		const line = lines[pos]!;
		if (isSeq(line.text)) return seq(line.indent);
		if (entry(line.text)) return map(line.indent);
		throw new YamlError(line.no, 'expected a "key: value" or a "- item"');
	};

	/** The block under a key or dash: deeper lines, or null. */
	const child = (indent: number, allowSameIndentList: boolean): unknown => {
		const next = lines[pos];
		if (next && next.indent > indent) return node();
		if (next && allowSameIndentList && next.indent === indent && isSeq(next.text)) return seq(indent);
		return null;
	};

	const map = (indent: number): Record<string, unknown> => {
		const out: Record<string, unknown> = {};
		while (pos < lines.length) {
			const line = lines[pos]!;
			if (line.indent < indent) break;
			if (line.indent > indent) throw new YamlError(line.no, 'unexpected indentation');
			if (isSeq(line.text)) break;
			const e = entry(line.text);
			if (!e) throw new YamlError(line.no, 'expected a "key: value"');
			if (e.key in out) throw new YamlError(line.no, `duplicate key ${e.key}`);
			pos++;
			out[e.key] = e.rest ? inline(e.rest, line.no) : child(indent, true);
		}
		return out;
	};

	const seq = (indent: number): unknown[] => {
		const out: unknown[] = [];
		while (pos < lines.length) {
			const line = lines[pos]!;
			if (line.indent < indent) break;
			if (line.indent > indent) throw new YamlError(line.no, 'unexpected indentation');
			if (!isSeq(line.text)) break;
			const rest = line.text.slice(1).trimStart();
			if (!rest) {
				pos++;
				out.push(child(indent, false));
			} else if (isSeq(rest) || entry(rest)) {
				// `- key: v` or `- - x`: the item is a block whose first line sits after the dash
				const offset = line.text.length - rest.length;
				lines[pos] = { no: line.no, indent: indent + offset, text: rest };
				out.push(isSeq(rest) ? seq(indent + offset) : map(indent + offset));
			} else {
				pos++;
				out.push(inline(rest, line.no));
			}
		}
		return out;
	};

	if (!lines.length) return null;
	const result = node();
	if (pos < lines.length) throw new YamlError(lines[pos]!.no, 'unexpected indentation');
	return result;
}

/** A config file: JSON when the name ends in `.json`, else YAML; an empty file is an empty map. Errors name the file. */
export function parseConfig(text: string, file: string): unknown {
	try {
		if (file.endsWith('.json')) return JSON.parse(text);
		return parseYaml(text) ?? {};
	} catch (e) {
		throw new Error(`${file}: ${e instanceof Error ? e.message : e}`, { cause: e });
	}
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
	console.error('yaml-lite.ts is a library: import parseConfig or parseYaml');
	process.exitCode = 2;
}
