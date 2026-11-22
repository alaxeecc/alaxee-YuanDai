#!/usr/bin/env node
/**
 * Supported PI-0.1 validation, standard libraries only.
 * Copies an explicit source/test allowlist, NEVER data/, into a synthetic store.
 * Python is opt-in by verified absolute executable path; it is not auto-probed.
 */
import {
  accessSync, constants, copyFileSync, mkdirSync, mkdtempSync,
  readFileSync, rmSync, statSync, writeFileSync,
} from 'node:fs';
import { createHash } from 'node:crypto';
import { tmpdir } from 'node:os';
import { dirname, isAbsolute, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root = fileURLToPath(new URL('../', import.meta.url));
const files = [
  'mcp/server.mjs', 'mcp/server.py', 'test_data.jsonl', 'test_request_data.jsonl',
  'test_nodejs_read.mjs', 'test_v2_nodejs.mjs', 'test_memory_safety.mjs',
  'test_python_read.py', 'test_v2_python.py', 'test_memory_safety.py',
];
const hash = path => createHash('sha256').update(readFileSync(join(root, path))).digest('hex');
const fingerprint = () => Object.fromEntries([...files, 'scripts/verify_pi01.mjs'].map(path => [path, hash(path)]));
function executable(path) {
  if (!isAbsolute(path) || !statSync(path).isFile()) throw new Error('Runtime must be an existing absolute executable path');
  accessSync(path, constants.X_OK);
}
function requireMatch(text, regex, label) {
  const match = text.match(regex);
  if (!match) throw new Error(`Missing/non-discoverable ${label} summary`);
  return match;
}
function unittestSummary(text) {
  const total = Number(requireMatch(text, /Ran (\d+) tests? in /, 'unittest')[1]);
  const skipped = Number(text.match(/OK \(skipped=(\d+)\)/)?.[1] ?? 0);
  if (!total || !/^OK(?: \(skipped=\d+\))?\s*$/m.test(text)) throw new Error('Python validation did not finish successfully');
  return { unit: 'test_methods', total, passed: total - skipped, skipped };
}

let staged;
let reportPath;
const report = { scope: 'PI-0.1 local working-tree snapshot', started_utc: new Date().toISOString(),
  environment: { platform: process.platform, arch: process.arch, node: process.version },
  suites: {}, runner_controls: [], exclusions: ['real runtime data', 'Windows validation', 'CI', 'concurrency/crash recovery', 'cloud/sync'] };
try {
  let python;
  for (let i = 2; i < process.argv.length; i++) {
    const arg = process.argv[i];
    if (arg === '--python' && process.argv[i + 1]) python = process.argv[++i];
    else if (arg === '--report' && process.argv[i + 1]) reportPath = resolve(process.argv[++i]);
    else throw new Error('Usage: node scripts/verify_pi01.mjs [--python /absolute/executable] [--report path.json]');
  }
  executable(process.execPath);
  if (python) executable(python);
  report.inputs_sha256 = fingerprint();
  staged = mkdtempSync(join(tmpdir(), 'pi01-verified-copy-'));
  for (const file of files) {
    const path = join(staged, file);
    mkdirSync(dirname(path), { recursive: true });
    copyFileSync(join(root, file), path);
  }
  for (const dir of ['memory', 'models', 'machine']) mkdirSync(join(staged, 'data', dir), { recursive: true });
  report.fixtures = {
    reader_cases: readFileSync(join(staged, 'test_data.jsonl'), 'utf8').trim().split('\n').length,
    parameter_cases: readFileSync(join(staged, 'test_request_data.jsonl'), 'utf8').trim().split('\n').length,
  };
  function run(runtime, args, expectFailure = false) {
    const child = spawnSync(runtime, args, { cwd: staged, encoding: 'utf8', timeout: 120000,
      maxBuffer: 8 * 1024 * 1024, env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1', PYTHONIOENCODING: 'utf-8' } });
    const output = (child.stdout ?? '') + (child.stderr ?? '');
    if (child.error || child.signal || child.status !== (expectFailure ? 1 : 0)) {
      throw new Error(`Unexpected validation exit (${child.status}): ${args.join(' ')}\n${child.error ?? ''}\n${output}`);
    }
    return output;
  }
  if (python) report.environment.python = run(python, ['--version']).trim();
  else report.environment.python = 'NOT RUN (no --python option; no Python executable was invoked)';
  let text = run(process.execPath, ['test_nodejs_read.mjs']);
  let match = requireMatch(text, /^(\d+)\/(\d+) tests passed$/m, 'Node shared reader');
  report.suites.node_reader = { unit: 'fixture_cases', total: Number(match[2]), passed: Number(match[1]), skipped: 0 };
  text = run(process.execPath, ['test_v2_nodejs.mjs']);
  match = requireMatch(text, /Result: (\d+) \/ (\d+) assertions passed; (\d+) skipped/, 'Node legacy regression');
  report.suites.node_v2 = { unit: 'assertions', total: Number(match[2]) + Number(match[3]), passed: Number(match[1]), skipped: Number(match[3]) };
  text = run(process.execPath, ['--test', 'test_memory_safety.mjs']);
  const tests = Number(requireMatch(text, /^# tests (\d+)$/m, 'Node safety tests')[1]);
  report.suites.node_safety = { unit: 'tests', total: tests,
    passed: Number(requireMatch(text, /^# pass (\d+)$/m, 'Node safety passes')[1]),
    skipped: Number(requireMatch(text, /^# skipped (\d+)$/m, 'Node safety skips')[1]) };
  for (const suite of Object.values(report.suites)) {
    if (!suite.total || suite.total !== suite.passed + suite.skipped) throw new Error('Inconsistent or empty Node validation count');
  }
  if (python) {
    text = run(python, ['-B', '-m', 'unittest', 'discover', '-s', '.', '-p', 'test_*.py', '-v']);
    report.suites.python_discovery = { ...unittestSummary(text), methods_by_module: {} };
    for (const name of ['test_python_read', 'test_v2_python', 'test_memory_safety']) {
      const count = [...text.matchAll(new RegExp(`\\(${name}\\.`, 'g'))].length;
      if (!count) throw new Error(`Python discovery missed ${name}`);
      report.suites.python_discovery.methods_by_module[name] = count;
    }
    const counts = Object.values(report.suites.python_discovery.methods_by_module);
    if (counts.reduce((a, b) => a + b, 0) !== report.suites.python_discovery.total) throw new Error('Python discovery count mismatch');
  }

  // Controlled failures affect ONLY the synthetic copy. A green runner must
  // also notice a deliberately wrong expectation, not merely exit zero always.
  function withEdit(file, change, check) {
    const path = join(staged, file), original = readFileSync(path, 'utf8');
    try { writeFileSync(path, change(original)); check(); }
    finally { writeFileSync(path, original); }
  }
  const replaceOnce = (text, before, after) => {
    if (text.split(before).length !== 2) throw new Error(`Ambiguous runner-control edit: ${before}`);
    return text.replace(before, after);
  };
  function failControl(name, file, change, runtime, args, marker) {
    withEdit(file, change, () => {
      const output = run(runtime, args, true);
      if (!marker.test(output)) throw new Error(`${name} failed for the wrong reason:\n${output}`);
      report.runner_controls.push({ name, exit_code: 1, expected_failure_detected: true });
    });
  }
  const wrongFixture = text => {
    const rows = text.trim().split('\n').map(JSON.parse);
    rows[0].expected = [{ deliberately_wrong_expected_value: true }];
    return rows.map(row => JSON.stringify(row)).join('\n') + '\n';
  };
  failControl('node_reader', 'test_data.jsonl', wrongFixture, process.execPath, ['test_nodejs_read.mjs'], /FAIL: single_prettified_object/);
  failControl('node_v2', 'test_v2_nodejs.mjs', text => replaceOnce(text,
    "assertEqual(trimString('hello'), 'hello', 'no whitespace');",
    "assertEqual(trimString('hello'), 'deliberately wrong', 'no whitespace');"),
  process.execPath, ['test_v2_nodejs.mjs'], /FAIL: no whitespace/);
  failControl('node_safety', 'test_memory_safety.mjs', text => replaceOnce(text,
    'assert.equal(Object.keys(tools).length, 9);', 'assert.equal(Object.keys(tools).length, -1);'),
  process.execPath, ['--test', 'test_memory_safety.mjs'], /^# fail 1$/m);
  if (python) {
    failControl('python_reader', 'test_data.jsonl', wrongFixture, python, ['-B', '-m', 'unittest', 'test_python_read'], /FAILED \(failures=1\)/);
    failControl('python_v2', 'test_v2_python.py', text => replaceOnce(text,
      "self.assertEqual(trim_string('hello'), 'hello')", "self.assertEqual(trim_string('hello'), 'deliberately wrong')"),
    python, ['-B', '-m', 'unittest', 'test_v2_python'], /FAILED \(failures=1\)/);
    failControl('python_safety', 'test_memory_safety.py', text => replaceOnce(text,
      'self.assertEqual(len(tools), 9)', 'self.assertEqual(len(tools), -1)'),
    python, ['-B', '-m', 'unittest', 'test_memory_safety'], /FAILED \(failures=1\)/);
  }
  withEdit('test_v2_nodejs.mjs', text => replaceOnce(text,
    "symlinkSync(join(externalDir, 'external.jsonl'), join(linkDir, 'link.jsonl'));",
    "(() => { const error = new Error('synthetic symlink denial'); error.code = 'EPERM'; throw error; })();"), () => {
    const output = run(process.execPath, ['test_v2_nodejs.mjs']);
    const match = requireMatch(output, /Result: (\d+) \/ (\d+) assertions passed; (\d+) skipped/, 'Node controlled skip');
    if (Number(match[3]) !== 1 || Number(match[1]) !== report.suites.node_v2.passed - (report.suites.node_v2.skipped ? 0 : 1)) {
      throw new Error('Node unavailable symlink was not counted separately');
    }
    report.runner_controls.push({ name: 'node_v2_skip_accounting', skipped: 1, counted_as_pass: false });
  });
  if (python) withEdit('test_v2_python.py', text => replaceOnce(text,
    'os.symlink(external_file, link_file)', "raise OSError(errno.EPERM, 'synthetic symlink denial')"), () => {
    const summary = unittestSummary(run(python, ['-B', '-m', 'unittest', 'test_v2_python']));
    if (summary.skipped !== 1) throw new Error('Python unavailable symlink was not counted separately');
    report.runner_controls.push({ name: 'python_v2_skip_accounting', ...summary, counted_as_pass: false });
  });
  if (JSON.stringify(fingerprint()) !== JSON.stringify(report.inputs_sha256)) throw new Error('Validation inputs changed during run');
  report.success = true;
  for (const [name, suite] of Object.entries(report.suites)) console.log(`${name}: ${suite.passed} passed, ${suite.skipped} skipped / ${suite.total} ${suite.unit}`);
  console.log(`Shared fixtures: ${report.fixtures.reader_cases} reader, ${report.fixtures.parameter_cases} parameter-selection cases per language.`);
  console.log(`Runner integrity: ${report.runner_controls.length} controlled failure/skip checks passed (not product tests).`);
  console.log(`Python: ${report.environment.python}`);
} catch (error) {
  report.success = false;
  report.error = error.message;
  console.error(error.message);
  process.exitCode = 1;
} finally {
  if (staged) rmSync(staged, { recursive: true, force: true });
  report.finished_utc = new Date().toISOString();
  if (reportPath) {
    mkdirSync(dirname(reportPath), { recursive: true });
    writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
    console.log(`Validation report: ${reportPath}`);
  }
}
