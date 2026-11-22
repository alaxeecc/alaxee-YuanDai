#!/usr/bin/env node
/**
 * PI-0.2 standard-library verification. Only the explicit source/test allowlist
 * is copied; NEVER repository data/. Python is opt-in by absolute executable.
 * Main suites, deliberate-failure controls and skip controls are separate.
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
  'mcp/server.mjs', 'mcp/server.py', 'mcp/inspect.mjs', 'test_data.jsonl', 'test_request_data.jsonl', 'test_update_data.jsonl',
  'test_nodejs_read.mjs', 'test_v2_nodejs.mjs', 'test_memory_safety.mjs', 'test_memory_update.mjs', 'test_memory_inspection.mjs', 'test_demo.mjs',
  'test_python_read.py', 'test_v2_python.py', 'test_memory_safety.py', 'test_memory_update.py', 'test_cross_runtime.py',
  'demo/server.mjs', 'demo/index.html', 'demo/inspection_examples.mjs', 'scripts/check_memory.mjs',
];
const pythonModules = ['test_python_read', 'test_v2_python', 'test_memory_safety', 'test_memory_update', 'test_cross_runtime'];
const hash = path => createHash('sha256').update(readFileSync(join(root, path))).digest('hex');
const fingerprint = () => Object.fromEntries([...files, 'scripts/verify_pi02.mjs'].map(path => [path, hash(path)]));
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
function nodeSummary(text) {
  const count = label => Number(requireMatch(text, new RegExp(`^# ${label} (\\d+)$`, 'm'), 'Node ' + label)[1]);
  if (count('fail') || count('cancelled')) throw new Error('Node suite failed or was cancelled');
  return { unit: 'tests', total: count('tests'), passed: count('pass'), skipped: count('skipped') };
}

let staged, reportPath;
const report = { scope: 'PI-0.2 local working-tree snapshot; includes PI-0.1 regressions', started_utc: new Date().toISOString(),
  environment: { platform: process.platform, arch: process.arch, node: process.version },
  suites: {}, runner_controls: [],
  exclusions: ['real runtime data', 'Windows', 'CI', 'power-loss durability/directory fsync', 'automatic crash recovery',
    'arbitrary noncooperating writers', 'full MCP/Agent integration', 'cloud/sync', 'browser (separate optional verifier)'] };
try {
  let python;
  for (let i = 2; i < process.argv.length; i++) {
    const arg = process.argv[i];
    if (arg === '--python' && process.argv[i + 1]) python = process.argv[++i];
    else if (arg === '--report' && process.argv[i + 1]) reportPath = resolve(process.argv[++i]);
    else throw new Error('Usage: node scripts/verify_pi02.mjs [--python /absolute/executable] [--report path.json]');
  }
  executable(process.execPath);
  if (python) executable(python);
  report.inputs_sha256 = fingerprint();
  staged = mkdtempSync(join(tmpdir(), 'pi02-verified-copy-'));
  for (const file of files) {
    const path = join(staged, file);
    mkdirSync(dirname(path), { recursive: true }); copyFileSync(join(root, file), path);
  }
  for (const dir of ['memory', 'models', 'machine']) mkdirSync(join(staged, 'data', dir), { recursive: true });
  report.fixtures = {};
  for (const [key, file] of [['reader_cases', 'test_data.jsonl'], ['parameter_cases', 'test_request_data.jsonl'], ['update_cases', 'test_update_data.jsonl']]) {
    const rows = readFileSync(join(staged, file), 'utf8').trim().split('\n').map(JSON.parse);
    if (!rows.length || new Set(rows.map(row => row.name)).size !== rows.length) throw new Error('Empty or duplicate fixture names: ' + file);
    report.fixtures[key] = rows.length;
  }
  function run(runtime, args, expectFailure = false) {
    const child = spawnSync(runtime, args, { cwd: staged, encoding: 'utf8', timeout: 120000, maxBuffer: 8 * 1024 * 1024,
      env: { ...process.env, PI_TEST_NODE: process.execPath, PYTHONDONTWRITEBYTECODE: '1', PYTHONIOENCODING: 'utf-8' } });
    const output = (child.stdout ?? '') + (child.stderr ?? '');
    if (child.error || child.signal || child.status !== (expectFailure ? 1 : 0)) {
      throw new Error(`Unexpected validation exit (${child.status}): ${args.join(' ')}\n${child.error ?? ''}\n${output}`);
    }
    return output;
  }
  const nodeTests = file => ['--test', '--test-reporter=tap', file];
  if (python) report.environment.python = run(python, ['--version']).trim();
  else report.environment.python = 'NOT RUN (no --python option; no Python executable was invoked)';
  // Syntax checks are separate from behavior/pass counts.
  for (const file of files.filter(path => path.endsWith('.mjs'))) run(process.execPath, ['--check', file]);
  let text = run(process.execPath, ['test_nodejs_read.mjs']);
  let match = requireMatch(text, /^(\d+)\/(\d+) tests passed$/m, 'Node shared reader');
  report.suites.node_reader = { unit: 'fixture_cases', total: Number(match[2]), passed: Number(match[1]), skipped: 0 };
  text = run(process.execPath, ['test_v2_nodejs.mjs']);
  match = requireMatch(text, /Result: (\d+) \/ (\d+) assertions passed; (\d+) skipped/, 'Node legacy regression');
  report.suites.node_v2 = { unit: 'assertions', total: Number(match[2]) + Number(match[3]), passed: Number(match[1]), skipped: Number(match[3]) };
  for (const [name, file] of [['node_safety', 'test_memory_safety.mjs'], ['node_update', 'test_memory_update.mjs'], ['node_inspection', 'test_memory_inspection.mjs'], ['node_demo_http', 'test_demo.mjs']]) {
    report.suites[name] = nodeSummary(run(process.execPath, nodeTests(file)));
  }
  if (python) {
    // Detect shadowed class/method definitions before discovery. No imports or
    // test execution in this inventory; method counts are checked against the run.
    const inventory = run(python, ['-B', '-c', `import ast,json
from pathlib import Path
result={}
def inspect_scope(node):
 names=[item.name for item in node.body if isinstance(item,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef))]
 if len(names)!=len(set(names)):raise AssertionError('Duplicate definition shadows a test')
 for item in node.body:
  if isinstance(item,ast.ClassDef):inspect_scope(item)
for name in ${JSON.stringify(pythonModules)}:
 tree=ast.parse(Path(name+'.py').read_text('utf8'),filename=name+'.py');inspect_scope(tree)
 result[name]=sum(1 for cls in tree.body if isinstance(cls,ast.ClassDef) for item in cls.body if isinstance(item,ast.FunctionDef) and item.name.startswith('test_'))
print(json.dumps(result))`]);
    report.python_ast_methods = JSON.parse(inventory);
    text = run(python, ['-B', '-m', 'unittest', 'discover', '-s', '.', '-p', 'test_*.py', '-v']);
    report.suites.python_discovery = { ...unittestSummary(text), methods_by_module: {} };
    for (const name of pythonModules) {
      const count = [...text.matchAll(new RegExp(`\\(${name}\\.`, 'g'))].length;
      if (!count || count !== report.python_ast_methods[name]) throw new Error(`Python discovery/inventory mismatch: ${name}`);
      report.suites.python_discovery.methods_by_module[name] = count;
    }
    const counts = Object.values(report.suites.python_discovery.methods_by_module);
    if (counts.reduce((a, b) => a + b, 0) !== report.suites.python_discovery.total) throw new Error('Python discovery total mismatch');
  }
  for (const suite of Object.values(report.suites)) {
    if (!suite.total || suite.total !== suite.passed + suite.skipped) throw new Error('Inconsistent or empty validation count');
  }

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
  const wrongReader = text => {
    const rows = text.trim().split('\n').map(JSON.parse); rows[0].expected = [{ deliberately_wrong_expected_value: true }];
    return rows.map(row => JSON.stringify(row)).join('\n') + '\n';
  };
  const wrongUpdate = text => {
    const rows = text.trim().split('\n').map(JSON.parse); rows[0].expected_value = 'deliberately wrong current value';
    return rows.map(row => JSON.stringify(row)).join('\n') + '\n';
  };
  failControl('node_reader', 'test_data.jsonl', wrongReader, process.execPath, ['test_nodejs_read.mjs'], /FAIL: single_prettified_object/);
  failControl('node_v2', 'test_v2_nodejs.mjs', text => replaceOnce(text,
    "assertEqual(trimString('hello'), 'hello', 'no whitespace');", "assertEqual(trimString('hello'), 'deliberately wrong', 'no whitespace');"),
  process.execPath, ['test_v2_nodejs.mjs'], /FAIL: no whitespace/);
  failControl('node_safety', 'test_memory_safety.mjs', text => replaceOnce(text,
    'assert.equal(Object.keys(tools).length, 9);', 'assert.equal(Object.keys(tools).length, -1);'),
  process.execPath, nodeTests('test_memory_safety.mjs'), /^# fail 1$/m);
  failControl('node_update', 'test_update_data.jsonl', wrongUpdate, process.execPath, nodeTests('test_memory_update.mjs'), /^# fail 1$/m);
  failControl('node_inspection', 'test_memory_inspection.mjs', text => replaceOnce(text,
    'assert.equal(report.counts.history_events, 2);', 'assert.equal(report.counts.history_events, -1);'),
  process.execPath, nodeTests('test_memory_inspection.mjs'), /^# fail 1$/m);
  failControl('node_demo_http', 'test_demo.mjs', text => replaceOnce(text,
    "assert.equal(saved.data.state.current, '请优先用中文，回答简洁一些。');", "assert.equal(saved.data.state.current, 'deliberately wrong');"),
  process.execPath, nodeTests('test_demo.mjs'), /^# fail 1$/m);
  if (python) {
    failControl('python_reader', 'test_data.jsonl', wrongReader, python, ['-B', '-m', 'unittest', 'test_python_read'], /FAILED \(failures=1\)/);
    failControl('python_v2', 'test_v2_python.py', text => replaceOnce(text,
      "self.assertEqual(trim_string('hello'), 'hello')", "self.assertEqual(trim_string('hello'), 'deliberately wrong')"),
    python, ['-B', '-m', 'unittest', 'test_v2_python'], /FAILED \(failures=1\)/);
    failControl('python_safety', 'test_memory_safety.py', text => replaceOnce(text,
      'self.assertEqual(len(tools), 9)', 'self.assertEqual(len(tools), -1)'),
    python, ['-B', '-m', 'unittest', 'test_memory_safety'], /FAILED \(failures=1\)/);
    failControl('python_update', 'test_update_data.jsonl', wrongUpdate, python, ['-B', '-m', 'unittest', 'test_memory_update'], /FAILED \(failures=1\)/);
    failControl('python_cross_runtime', 'test_cross_runtime.py', text => replaceOnce(text,
      'self.assertEqual(self.invoke("python", "get")["result"]["fact"]["value"], 2)',
      'self.assertEqual(self.invoke("python", "get")["result"]["fact"]["value"], -1)'),
    python, ['-B', '-m', 'unittest', 'test_cross_runtime'], /FAILED \(failures=1\)/);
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
  console.log(`Shared fixtures per language: ${report.fixtures.reader_cases} reader, ${report.fixtures.parameter_cases} request, ${report.fixtures.update_cases} update cases.`);
  console.log(`Runner integrity: ${report.runner_controls.length} controlled failure/skip checks (not product tests).`);
  console.log(`Python: ${report.environment.python}`);
} catch (error) {
  report.success = false; report.error = error.message; console.error(error.message); process.exitCode = 1;
} finally {
  if (staged) rmSync(staged, { recursive: true, force: true });
  report.finished_utc = new Date().toISOString();
  if (reportPath) {
    mkdirSync(dirname(reportPath), { recursive: true }); writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
    console.log(`Validation report: ${reportPath}`);
  }
}
