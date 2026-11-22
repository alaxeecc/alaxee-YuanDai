// Read-only readiness checks: isolated synthetic stores, no real data roots.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, readdirSync, lstatSync, readlinkSync, rmSync, symlinkSync, linkSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { spawnSync } from 'node:child_process';
import { inspectMemory, _inspectionIO } from './mcp/inspect.mjs';
import { createTools, _reader, _writer } from './mcp/server.mjs';
import { runInspectionExample } from './demo/inspection_examples.mjs';

const record = (id = 'private-id-marker', value = 'private-value-marker') => ({ fact_id: id, value, history: [] });
function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'pi-readiness-private-root-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(join(root, 'memory'));
  return { root, memory: join(root, 'memory'), seed(name, content) {
    const path = join(root, 'memory', name);
    mkdirSync(join(path, '..'), { recursive: true });
    writeFileSync(path, Buffer.isBuffer(content) || typeof content === 'string' ? content : JSON.stringify(content) + '\n');
    return path;
  }, check: options => inspectMemory({ dataDir: root, ...options }) };
}
function tree(root) {
  const result = {};
  for (const entry of readdirSync(root, { withFileTypes: true })) {
    const path = join(root, entry.name), stat = lstatSync(path);
    if (entry.isSymbolicLink()) result[entry.name] = ['link', readlinkSync(path), stat.ino];
    else if (entry.isDirectory()) result[entry.name] = ['directory', stat.ino, stat.mtimeMs, tree(path)];
    else result[entry.name] = ['file', stat.ino, stat.mtimeMs, readFileSync(path).toString('base64')];
  }
  return result;
}
const codes = report => report.issues.map(issue => issue.code);
function privateOutput(report, f) {
  const output = JSON.stringify(report);
  for (const value of [f?.root, 'private-id-marker', 'private-value-marker', 'private-file-marker', 'synthetic-only', '示例 A', '示例 B'].filter(Boolean)) {
    assert.equal(output.includes(value), false, 'inspection must not expose private input: ' + value);
  }
  assert.equal(report.read_only, true);
  assert.equal(report.write_certified, false);
  assert.equal(report.consistency, 'best_effort');
}

test('explicit trusted absolute root is mandatory; no implicit real data directory', () => {
  for (const options of [undefined, {}, { dataDir: 'relative' }, { dataDir: '/tmp', repair: true }, { dataDir: '/tmp', maxFiles: 0 }, { dataDir: '/tmp', maxBytes: Infinity }]) {
    assert.throws(() => inspectMemory(options), { code: 'INVALID_PARAMS' });
  }
});

test('current facts and merged history use production reads; inspection never writes or acquires a lock', t => {
  const f = fixture(t), tools = createTools({ dataDir: f.root });
  tools.memory_record({ fact_id: 'private-id-marker', entity_id: 'synthetic', name: 'example', value: 0 });
  tools.memory_update({ fact_id: 'private-id-marker', new_value: 1 });
  tools.memory_update({ fact_id: 'private-id-marker', new_value: 2 });
  const before = tree(f.root), originals = { ..._writer };
  for (const key of Object.keys(_writer)) _writer[key] = () => { throw new Error('inspection must not call a writer'); };
  let report;
  try { report = f.check(); } finally { Object.assign(_writer, originals); }
  assert.equal(report.status, 'clear');
  assert.equal(report.counts.current_facts, 1);
  assert.equal(report.counts.history_events, 2);
  assert.equal(report.counts.physical_records, 3);
  assert.equal(report.counts.version_rows, 2);
  assert.equal(report.counts_complete, true);
  assert.deepEqual(tree(f.root), before);
  privateOutput(report, f);
});

test('report contains no values, fact IDs, filenames, paths or internal hashes', t => {
  const f = fixture(t); f.seed('private-file-marker.jsonl', record());
  const report = f.check();
  assert.equal(report.status, 'clear'); privateOutput(report, f);
  assert.equal(JSON.stringify(report).includes('sha256'), false);
});

test('only memory is inspected; models and machine identifiers are not read', t => {
  const f = fixture(t); f.seed('facts.jsonl', record());
  mkdirSync(join(f.root, 'machine')); mkdirSync(join(f.root, 'models'));
  writeFileSync(join(f.root, 'machine/machine_id.txt'), 'private-machine-marker');
  writeFileSync(join(f.root, 'models/assets.jsonl'), Buffer.from([0xff]));
  const report = f.check();
  assert.equal(report.status, 'clear');
  assert.equal(JSON.stringify(report).includes('private-machine-marker'), false);
});

for (const [name, status, code] of [
  ['healthy', 'clear', null], ['conflict', 'blocked', 'MEMORY_CONFLICT'], ['locked', 'attention', 'WRITE_LOCK_OBSERVED'],
  ['invalid', 'incomplete', 'FILE_DECODE_ERROR'], ['legacy', 'attention', 'LEGACY_ARRAY_FORMAT'],
]) test('fixed inspection example: ' + name, () => {
  const report = runInspectionExample(name);
  assert.equal(report.status, status);
  if (code) assert.ok(codes(report).includes(code));
  privateOutput(report);
});

test('unknown example ID is rejected rather than treated as a file or command', () => {
  for (const value of ['../data', 'memory_sync', '', { dataDir: '/arbitrary' }]) assert.throws(() => runInspectionExample(value), { code: 'INVALID_PARAMS' });
});

test('identical multi-file copies are readable but flagged as not directly updatable', t => {
  const f = fixture(t); f.seed('a.jsonl', record()); f.seed('.hidden/z.jsonl', record());
  const before = tree(f.root), report = f.check();
  assert.equal(report.status, 'attention');
  assert.equal(report.checks.current_view, 'pass');
  assert.equal(report.counts.current_facts, 1);
  assert.equal(report.counts.cross_file_fact_ids, 1);
  assert.ok(codes(report).includes('MULTI_FILE_COPIES'));
  assert.deepEqual(tree(f.root), before);
});

test('schema failure is not reported as an empty or healthy current view', t => {
  const f = fixture(t); f.seed('facts.jsonl', { ...record(), history: null });
  const report = f.check();
  assert.equal(report.status, 'blocked'); assert.ok(codes(report).includes('RECORD_SCHEMA'));
  assert.equal(report.counts.current_facts, null); assert.equal(report.counts.history_events, null);
  assert.equal(report.checks.current_view, 'fail'); privateOutput(report, f);
});

test('fatal numeric input leaves total/current counts unknown, not zero', t => {
  const f = fixture(t); f.seed('a.jsonl', record()); f.seed('z.jsonl', '{"value":NaN}');
  const before = tree(f.root), report = f.check();
  assert.equal(report.status, 'incomplete'); assert.ok(codes(report).includes('NUMERIC_CONTRACT'));
  assert.equal(report.counts_complete, false); assert.equal(report.counts.fact_ids, null);
  assert.equal(report.counts.physical_records, null); assert.equal(report.counts.readable_files, 1);
  assert.deepEqual(tree(f.root), before);
});

test('nonempty unrecoverable input is not a healthy empty database', t => {
  const f = fixture(t); f.seed('facts.jsonl', '{"unclosed":');
  const report = f.check();
  assert.equal(report.status, 'blocked'); assert.ok(codes(report).includes('UNRECOVERED_CONTENT'));
  assert.ok(codes(report).includes('LEGACY_RECOVERY_USED'));
});

test('true empty directories and whitespace-only files are valid empty observations', t => {
  const f = fixture(t);
  assert.equal(f.check().status, 'clear');
  f.seed('empty.jsonl', '\ufeff \n');
  const report = f.check(); assert.equal(report.status, 'clear'); assert.equal(report.counts.fact_ids, 0);
});

test('legacy recovery and non-fact rows remain visible as review items', t => {
  const f = fixture(t);
  f.seed('facts.jsonl', JSON.stringify(record(), null, 2) + '\n' + JSON.stringify({ fact_id: 'other-synthetic', value: 2 }, null, 2));
  f.seed('scalars.jsonl', 'null\n');
  const before = tree(f.root), report = f.check();
  assert.equal(report.status, 'attention'); assert.ok(codes(report).includes('LEGACY_RECOVERY_USED'));
  assert.ok(codes(report).includes('NON_FACT_RECORDS')); assert.equal(report.counts.non_fact_records, 1);
  assert.deepEqual(tree(f.root), before);
});

test('lock and nested temporary artifacts are reported but never opened, removed or declared stale', t => {
  const f = fixture(t); f.seed('facts.jsonl', record());
  mkdirSync(join(f.memory, '.pi-write.lock')); f.seed('nested/.pi-write-private-marker.tmp', Buffer.from([0xff]));
  const before = tree(f.root), report = f.check();
  assert.equal(report.status, 'attention'); assert.equal(report.checks.writer_lock, 'attention');
  assert.equal(report.counts.temporary_files, 1); assert.equal(report.counts.current_facts, 1);
  assert.ok(codes(report).includes('WRITER_TEMP_OBSERVED')); assert.ok(codes(report).includes('WRITE_LOCK_OBSERVED'));
  assert.equal(JSON.stringify(report).includes('stale'), false); assert.deepEqual(tree(f.root), before);
});

test('file and byte limits yield explicit incomplete results before reading disallowed inputs', t => {
  const f = fixture(t); f.seed('a.jsonl', record()); f.seed('b.jsonl', record('another', 2));
  const original = _inspectionIO.readFileSync;
  _inspectionIO.readFileSync = () => { throw new Error('preflight limits must stop file reads'); };
  try {
    for (const limits of [{ maxFiles: 1 }, { maxBytes: 1 }]) {
      const report = f.check(limits);
      assert.equal(report.status, 'incomplete'); assert.ok(codes(report).includes('INSPECTION_LIMIT'));
      assert.equal(report.counts.current_facts, null); assert.equal(report.counts.readable_files, 0);
    }
  } finally { _inspectionIO.readFileSync = original; }
});

test('filesystem error text is sanitized and missing root is not created', t => {
  const f = fixture(t), missing = join(f.root, 'not-created');
  const report = inspectMemory({ dataDir: missing });
  assert.equal(report.status, 'incomplete'); assert.ok(codes(report).includes('FILE_READ_ERROR'));
  assert.deepEqual(readdirSync(f.root), ['memory']); privateOutput(report, f);
  f.seed('private-file-marker.jsonl', record()); const original = _inspectionIO.readFileSync;
  _inspectionIO.readFileSync = () => { throw Object.assign(new Error(f.root + ': private-value-marker'), { code: 'EACCES' }); };
  try { const result = f.check(); assert.ok(codes(result).includes('FILE_READ_ERROR')); privateOutput(result, f); }
  finally { _inspectionIO.readFileSync = original; }
});

for (const change of ['bytes', 'catalog']) test('observed concurrent ' + change + ' change invalidates totals', t => {
  const f = fixture(t), path = f.seed('facts.jsonl', record());
  const original = _reader.readFileSync; let calls = 0;
  _reader.readFileSync = (...args) => {
    const result = original(...args);
    if (args[0] === path && ++calls === 2) {
      if (change === 'bytes') writeFileSync(path, JSON.stringify(record('private-id-marker', 9)));
      else f.seed('new.jsonl', record('new-synthetic', 3));
    }
    return result;
  };
  let report; try { report = f.check(); } finally { _reader.readFileSync = original; }
  assert.equal(report.status, 'incomplete'); assert.ok(codes(report).includes('INSPECTION_CHANGED'));
  assert.equal(report.counts_complete, false); assert.equal(report.counts.current_facts, null);
});

test('symbolic links are not followed and a linked root is refused', t => {
  const f = fixture(t); f.seed('facts.jsonl', record());
  const external = join(f.root, 'synthetic-external'); mkdirSync(external);
  writeFileSync(join(external, 'corrupt.jsonl'), Buffer.from([0xff]));
  try { symlinkSync(external, join(f.memory, 'linked'), 'dir'); symlinkSync(f.root, join(f.root, 'linked-root'), 'dir'); }
  catch (error) { if (['EPERM', 'EACCES', 'ENOTSUP'].includes(error.code)) { t.skip('symlink creation unavailable'); return; } throw error; }
  assert.equal(f.check().status, 'clear');
  const linked = inspectMemory({ dataDir: join(f.root, 'linked-root') });
  assert.equal(linked.status, 'incomplete'); assert.ok(codes(linked).includes('FILE_READ_ERROR'));
});

test('hardlinked readable files are flagged without unlinking them', t => {
  const f = fixture(t), path = f.seed('a.jsonl', record());
  try { linkSync(path, join(f.memory, 'b.jsonl')); }
  catch (error) { if (['EPERM', 'EACCES', 'ENOTSUP'].includes(error.code)) { t.skip('hardlink creation unavailable'); return; } throw error; }
  const before = tree(f.root), report = f.check();
  assert.equal(report.status, 'attention'); assert.ok(codes(report).includes('HARDLINK_TARGETS'));
  assert.deepEqual(tree(f.root), before);
});

test('later readable files do not turn an incomplete hidden-file scan into a pass', t => {
  const f = fixture(t); f.seed('.hidden/a.jsonl', Buffer.from([0xff])); f.seed('z.jsonl', record());
  const before = tree(f.root), report = f.check();
  assert.equal(report.status, 'incomplete'); assert.equal(report.counts.readable_files, 1);
  assert.equal(report.counts.files, 2); assert.equal(report.counts.physical_records, null);
  assert.ok(codes(report).includes('FILE_DECODE_ERROR')); privateOutput(report, f);
  assert.deepEqual(tree(f.root), before);
});

test('production directory scan failures stay fatal and their details are sanitized', t => {
  const f = fixture(t); f.seed('.hidden/facts.jsonl', record());
  const before = tree(f.root), original = _reader.readdirSync;
  _reader.readdirSync = (path, ...args) => {
    if (path === join(f.memory, '.hidden')) throw Object.assign(new Error(f.root + ': private-value-marker'), { code: 'EACCES' });
    return original(path, ...args);
  };
  let report; try { report = f.check(); } finally { _reader.readdirSync = original; }
  assert.equal(report.status, 'incomplete'); assert.ok(codes(report).includes('FILE_READ_ERROR'));
  assert.equal(report.counts.files, null); assert.equal(report.counts.current_facts, null);
  privateOutput(report, f); assert.deepEqual(tree(f.root), before);
});

test('latest valid version cannot hide an older invalid history', t => {
  const f = fixture(t); f.seed('facts.jsonl', JSON.stringify({ ...record(), history: null }) + '\n' + JSON.stringify(record()));
  const before = tree(f.root), report = f.check();
  assert.equal(report.status, 'blocked'); assert.ok(codes(report).includes('RECORD_SCHEMA'));
  assert.equal(report.counts.current_facts, null); assert.equal(report.counts.history_events, null);
  assert.deepEqual(tree(f.root), before);
});

test('writer artifacts appearing after initial observation are reported, never cleaned', t => {
  const f = fixture(t), path = f.seed('facts.jsonl', record());
  const original = _reader.readFileSync; let calls = 0;
  _reader.readFileSync = (...args) => {
    const result = original(...args);
    if (args[0] === path && ++calls === 2) {
      mkdirSync(join(f.memory, '.pi-write.lock'));
      f.seed('.pi-write-synthetic.tmp', 'not a memory record');
    }
    return result;
  };
  let report; try { report = f.check(); } finally { _reader.readFileSync = original; }
  assert.equal(report.status, 'attention'); assert.equal(report.counts.current_facts, 1);
  assert.ok(codes(report).includes('WRITE_LOCK_OBSERVED')); assert.ok(codes(report).includes('WRITER_TEMP_OBSERVED'));
  assert.equal(lstatSync(join(f.memory, '.pi-write.lock')).isDirectory(), true);
  assert.equal(readFileSync(join(f.memory, '.pi-write-synthetic.tmp'), 'utf8'), 'not a memory record');
});

test('growth beyond the observed byte budget produces incomplete results, not partial totals', t => {
  const f = fixture(t); f.seed('facts.jsonl', record());
  const before = tree(f.root), original = _inspectionIO.readFileSync;
  // Simulate growth between stat and read without changing a real store.
  _inspectionIO.readFileSync = () => Buffer.alloc(129);
  let report; try { report = f.check({ maxBytes: 128 }); } finally { _inspectionIO.readFileSync = original; }
  assert.equal(report.status, 'incomplete'); assert.ok(codes(report).includes('INSPECTION_LIMIT'));
  assert.equal(report.counts.readable_files, 0); assert.equal(report.counts.current_facts, null);
  assert.deepEqual(tree(f.root), before);
});

test('unexpected thrown values cannot leak details or escape as a successful report', t => {
  const f = fixture(t); f.seed('facts.jsonl', record()); const original = _inspectionIO.readFileSync;
  for (const failure of [null, { code: 5, message: f.root + ' private-value-marker' }]) {
    _inspectionIO.readFileSync = () => { throw failure; };
    try {
      const report = f.check(); assert.equal(report.status, 'incomplete');
      assert.ok(codes(report).includes('INSPECTION_FAILED')); privateOutput(report, f);
    } finally { _inspectionIO.readFileSync = original; }
  }
});

test('CLI has no default root, never echoes paths, and exit codes distinguish findings', t => {
  const f = fixture(t); f.seed('facts.jsonl', record()); const before = tree(f.root);
  const cli = new URL('./scripts/check_memory.mjs', import.meta.url).pathname;
  for (const [args, code, expectedStatus] of [
    [[], 2], [['--example', 'healthy'], 0, 'clear'], [['--example', 'conflict'], 1, 'blocked'],
    [['--example', 'locked'], 1, 'attention'], [['--example', 'invalid'], 1, 'incomplete'], [['--example', 'legacy'], 1, 'attention'],
    [['--data-dir', f.root], 0, 'clear'], [['--data-dir', join(f.root, 'not-created')], 1, 'incomplete'],
    [['--data-dir', 'relative-private-marker'], 2], [['--example', 'private-id-marker'], 2],
  ]) {
    const child = spawnSync(process.execPath, [cli, ...args], { encoding: 'utf8', timeout: 15000 });
    assert.equal(child.status, code, child.stderr);
    for (const marker of ['relative-private-marker', 'private-id-marker', f.root]) assert.equal((child.stdout + child.stderr).includes(marker), false);
    if (expectedStatus) { const report = JSON.parse(child.stdout); assert.equal(report.status, expectedStatus); privateOutput(report, f); }
  }
  assert.deepEqual(tree(f.root), before);
});
