#!/usr/bin/env node
// Tests of the failure parsers behind `retry.parser` (node --test): what failed in a log, how many failures the log's own
// summary counts, and the command that reruns exactly those.
import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { parseFailures, retryArgv } from './gate-parsers.ts';

const VITEST = `
\x1b[31m FAIL \x1b[39m src/lib/a.spec.ts > a suite > does a thing
AssertionError: expected 1 to be 2
 FAIL  |browser| src/lib/b.svelte.spec.ts > renders
 FAIL  src/lib/a.spec.ts > a suite > does another thing
 Test Files  2 failed | 10 passed (12)
      Tests  3 failed | 40 passed (43)
`;

const PLAYWRIGHT = `
  1) [afe] › tests/e2e/chat.e2e.ts:12:5 › chat › sends a message ───
  2) [afe] › tests/e2e/auth.e2e.ts:30:7 › logs in (a|b) ───

  2 failed
    [afe] › tests/e2e/chat.e2e.ts:12:5 › chat › sends a message
    [afe] › tests/e2e/auth.e2e.ts:30:7 › logs in (a|b)
  3 passed (40s)
`;

const PLAYWRIGHT_LIST = `
  2 failed
    [afe] › tests/e2e/chat.e2e.ts:12:5 › chat › sends a message
    [afe] › tests/e2e/auth.e2e.ts:30:7 › logs in (a|b)
  1 flaky
    [afe] › tests/e2e/x.e2e.ts:3:1 › flaky one
`;

const PYTEST = `
FAILED tests/test_a.py::test_one - AssertionError: nope
FAILED tests/test_a.py::TestK::test_two - ValueError
ERROR tests/test_b.py::test_three - fixture 'x' not found
=========== 2 failed, 1 error, 5 passed in 1.23s ===========
`;

describe('vitest', () => {
	it('lists the failed files once, colors and the project prefix removed, and counts the failed files', () => {
		const f = parseFailures('vitest', VITEST);
		assert.deepEqual(f.files, ['src/lib/a.spec.ts', 'src/lib/b.svelte.spec.ts']);
		assert.equal(f.expected, 2);
	});

	it('finds nothing in a log without a failure line', () => {
		assert.deepEqual(parseFailures('vitest', ' Test Files  3 passed (3)\n').files, []);
	});

	it('reruns the files, nothing else', () => {
		const argv = retryArgv('vitest', ['bunx', 'vitest', '--run'], parseFailures('vitest', VITEST));
		assert.deepEqual(argv, ['bunx', 'vitest', '--run', 'src/lib/a.spec.ts', 'src/lib/b.svelte.spec.ts']);
	});
});

describe('playwright', () => {
	it('lists the failed tests as file and title, and counts failed and flaky ones together', () => {
		const f = parseFailures('playwright', PLAYWRIGHT_LIST);
		assert.deepEqual(f.titles, [
			['tests/e2e/auth.e2e.ts', 'logs in (a|b)'],
			['tests/e2e/chat.e2e.ts', 'chat › sends a message'],
			['tests/e2e/x.e2e.ts', 'flaky one']
		]);
		assert.equal(f.expected, 3);
	});

	it('reruns the files with a title filter that escapes every regex character, and no retries', () => {
		const argv = retryArgv('playwright', ['bunx', 'playwright', 'test'], parseFailures('playwright', PLAYWRIGHT));
		assert.deepEqual(argv.slice(0, 5), ['bunx', 'playwright', 'test', 'tests/e2e/auth.e2e.ts', 'tests/e2e/chat.e2e.ts']);
		assert.equal(argv[5], '-g');
		assert.equal(argv[6], 'logs in \\(a\\|b\\)|chat › sends a message');
		assert.equal(argv[7], '--retries=0');
	});
});

describe('pytest', () => {
	it('lists the failed and errored test ids and counts both', () => {
		const f = parseFailures('pytest', PYTEST);
		assert.deepEqual(f.files, ['tests/test_a.py::TestK::test_two', 'tests/test_a.py::test_one', 'tests/test_b.py::test_three']);
		assert.equal(f.expected, 3);
	});

	it('reruns the ids', () => {
		const argv = retryArgv('pytest', ['pytest', '-q'], parseFailures('pytest', PYTEST));
		assert.deepEqual(argv.slice(0, 2), ['pytest', '-q']);
		assert.equal(argv.length, 5);
	});
});

describe('a retry that would not cover every failure', () => {
	it('is reported by the count, so the gate never calls a half-rerun a pass', () => {
		const f = parseFailures('vitest', ' FAIL  src/a.spec.ts > x\n Test Files  2 failed | 1 passed (3)\n');
		assert.equal(f.files.length, 1);
		assert.equal(f.expected, 2);
	});
});
