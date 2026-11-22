// PI-0.2: production behavior only, synthetic stores and controlled IO failures.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, readdirSync, rmSync, appendFileSync, statSync, rmdirSync, unlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { createTools, readJsonl, _reader, _writer } from './mcp/server.mjs';

const cases = readFileSync(new URL('./test_update_data.jsonl', import.meta.url), 'utf8').trim().split('\n').map(JSON.parse);
function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'pi02-update-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  for (const dir of ['memory', 'models', 'machine']) mkdirSync(join(root, dir));
  writeFileSync(join(root, 'models/assets.jsonl'), '[]');
  return { root, memory: join(root, 'memory'), tools: createTools({ dataDir: root }) };
}
function snapshot(dir) {
  const state = {};
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      state[entry.name + '/'] = 'directory';
      for (const [path, value] of Object.entries(snapshot(join(dir, entry.name)))) state[entry.name + '/' + path] = value;
    } else if (entry.isFile()) state[entry.name] = readFileSync(join(dir, entry.name)).toString('base64');
  }
  return state;
}
const noScratch = f => assert.equal(Object.keys(snapshot(f.memory)).some(path => path.split('/').some(part => part.startsWith('.pi-write'))), false);
const basic = value => ({ fact_id: 'target', name: 'synthetic', value, history: [] });
function seed(f, files) {
  for (const [name, records] of Object.entries(files)) {
    const path = join(f.memory, name);
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, typeof records === 'string' ? records : records.map(record => JSON.stringify(record)).join('\n') + '\n');
  }
}

test('shared update fixture set is complete and uniquely named', () => {
  assert.equal(cases.length, 18);
  assert.equal(new Set(cases.map(row => row.name)).size, cases.length);
});
for (const row of cases) test('shared update: ' + row.name, t => {
  const f = fixture(t);
  seed(f, row.files);
  const before = snapshot(f.memory);
  if (row.read_error) assert.throws(() => f.tools.memory_get('target'), { code: row.read_error });
  else {
    const current = f.tools.memory_get('target').fact;
    if (row.missing_value) assert.equal(Object.hasOwn(current, 'value'), false);
    else assert.deepEqual(current.value, row.expected_value);
    assert.deepEqual(current.history, row.expected_history);
  }
  const args = { fact_id: 'target', ...row.action };
  if (row.write_error) {
    assert.throws(() => f.tools.memory_update(args), { code: row.write_error });
    assert.deepEqual(snapshot(f.memory), before);
  } else {
    assert.deepEqual(f.tools.memory_update(args), { status: row.expected_status, fact_id: 'target' });
    const current = f.tools.memory_get('target').fact;
    assert.deepEqual(current.value, row.action.new_value);
    if (row.expected_status === 'unchanged') {
      assert.deepEqual(snapshot(f.memory), before);
      assert.deepEqual(current.history, row.expected_history);
    } else {
      assert.deepEqual(current.history.slice(0, -1), row.expected_history);
      const event = current.history.at(-1);
      assert.deepEqual(event.old_value, row.expected_value);
      assert.deepEqual(event.new_value, row.action.new_value);
      assert.match(event.timestamp, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
      assert.equal(event.source, 'memory_update');
    }
    if (row.expected_current_status) assert.equal(current.current_status, row.expected_current_status);
  }
  noScratch(f);
});

test('five updates read current values and return exactly one searchable fact', t => {
  const f = fixture(t);
  f.tools.memory_record({ fact_id: 'target', entity_id: 'example', name: 'note', value: 'retired-marker' });
  for (let value = 1; value <= 5; value++) {
    f.tools.memory_update({ fact_id: 'target', new_value: 'current-' + value });
    assert.equal(f.tools.memory_get('target').fact.value, 'current-' + value);
    assert.equal(f.tools.memory_history({ fact_id: 'target' }).history.length, value);
    assert.equal(f.tools.memory_status().facts_count, 1);
    assert.equal(f.tools.memory_search({ query: 'current-' + value }).count, 1);
  }
  assert.equal(f.tools.memory_search({ query: 'retired-marker' }).count, 0);
  assert.equal(f.tools.memory_search({ query: 'current-1' }).count, 0);
  assert.equal(readJsonl(join(f.memory, 'facts.jsonl')).length, 6);
  noScratch(f);
});

test('no-op retains bytes and inode without entering file replacement', t => {
  const f = fixture(t);
  seed(f, { 'facts.jsonl': [basic({ a: 1, b: 2 })] });
  const path = join(f.memory, 'facts.jsonl'), before = readFileSync(path), inode = statSync(path).ino;
  const original = _writer.writeSync;
  _writer.writeSync = () => { throw new Error('No-op must not write'); };
  try { assert.equal(f.tools.memory_update({ fact_id: 'target', new_value: { b: 2, a: 1 } }).status, 'unchanged'); }
  finally { _writer.writeSync = original; }
  assert.deepEqual(readFileSync(path), before);
  assert.equal(statSync(path).ino, inode);
  noScratch(f);
});

for (const phase of ['writeSync', 'fsyncSync', 'renameSync']) test(`atomic ${phase} failure preserves original bytes and cleans scratch`, t => {
  const f = fixture(t);
  seed(f, { 'facts.jsonl': [basic(0)] });
  const before = snapshot(f.memory), original = _writer[phase];
  let calls = 0;
  _writer[phase] = (...args) => {
    if (phase === 'writeSync' && calls++ === 0) return original(args[0], args[1], args[2], 7);
    const error = new Error('synthetic ' + phase + ' failure'); error.code = 'ENOSPC'; throw error;
  };
  try { assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 1 }), { code: 'FILE_WRITE_ERROR' }); }
  finally { _writer[phase] = original; }
  assert.deepEqual(snapshot(f.memory), before);
  assert.equal(f.tools.memory_get('target').fact.value, 0);
  noScratch(f);
});

test('short successful writes are retried until the complete version is stored', t => {
  const f = fixture(t); seed(f, { 'facts.jsonl': [basic(0)] });
  const original = _writer.writeSync; let calls = 0;
  _writer.writeSync = (fd, buffer, offset, length) => { calls++; return original(fd, buffer, offset, Math.min(length, 11)); };
  try { assert.equal(f.tools.memory_update({ fact_id: 'target', new_value: 'complete-version' }).status, 'ok'); }
  finally { _writer.writeSync = original; }
  assert.ok(calls > 1);
  assert.equal(f.tools.memory_get('target').fact.value, 'complete-version');
  assert.equal(readJsonl(join(f.memory, 'facts.jsonl')).length, 2);
  noScratch(f);
});

test('failed first creation leaves no facts file and no orphan temporary file', t => {
  const f = fixture(t), original = _writer.writeSync;
  _writer.writeSync = () => { const error = new Error('synthetic disk full'); error.code = 'ENOSPC'; throw error; };
  try {
    assert.throws(() => f.tools.memory_record({ fact_id: 'target', entity_id: 'e', name: 'n', value: 0 }), { code: 'FILE_WRITE_ERROR' });
  } finally { _writer.writeSync = original; }
  assert.deepEqual(snapshot(f.memory), {});
});

test('zero-length OS write cannot be mistaken for successful replacement', t => {
  const f = fixture(t); seed(f, { 'facts.jsonl': [basic(0)] });
  const before = snapshot(f.memory), original = _writer.writeSync;
  _writer.writeSync = () => 0;
  try { assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 1 }), { code: 'FILE_WRITE_ERROR' }); }
  finally { _writer.writeSync = original; }
  assert.deepEqual(snapshot(f.memory), before);
});

test('shared writer lock blocks changes but not reads, and is never stolen', t => {
  const f = fixture(t); seed(f, { 'facts.jsonl': [basic(0)] });
  const lock = join(f.memory, '.pi-write.lock'); mkdirSync(lock);
  const before = snapshot(f.memory);
  assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 1 }), { code: 'WRITE_BUSY' });
  assert.throws(() => f.tools.memory_record({ fact_id: 'other', entity_id: 'e', name: 'n', value: 0 }), { code: 'WRITE_BUSY' });
  assert.deepEqual(snapshot(f.memory), before);
  assert.equal(f.tools.memory_get('target').fact.value, 0);
  rmdirSync(lock);
  assert.equal(f.tools.memory_update({ fact_id: 'target', new_value: 1 }).status, 'ok');
  noScratch(f);
});

test('writer scratch disappearing during a scan does not break current reads', t => {
  const f = fixture(t); seed(f, { 'facts.jsonl': [basic(0)], '.hidden/other.jsonl': [{ fact_id: 'other', value: 9 }] });
  const lock = join(f.memory, '.pi-write.lock'), temp = join(f.memory, '.pi-write-synthetic.tmp');
  mkdirSync(lock); writeFileSync(temp, 'temporary incomplete bytes');
  const original = _reader.readdirSync; let removed = false;
  _reader.readdirSync = (...args) => {
    const entries = original(...args);
    if (args[0] === f.memory && !removed) { rmdirSync(lock); unlinkSync(temp); removed = true; }
    return entries;
  };
  try { assert.equal(f.tools.memory_get('target').fact.value, 0); }
  finally { _reader.readdirSync = original; }
  assert.equal(removed, true);
  assert.equal(f.tools.memory_get('other').fact.value, 9); // Normal hidden directories still count.
  noScratch(f);
});

test('post-commit lock cleanup warning never falsely claims the write failed', t => {
  const f = fixture(t); seed(f, { 'facts.jsonl': [basic(0)] });
  const original = _writer.rmdirSync;
  _writer.rmdirSync = () => { const error = new Error('synthetic lock cleanup failure'); error.code = 'EACCES'; throw error; };
  try {
    assert.deepEqual(f.tools.memory_update({ fact_id: 'target', new_value: 1 }), {
      status: 'ok', fact_id: 'target', warning: 'WRITE_LOCK_CLEANUP_REQUIRED',
    });
  } finally { _writer.rmdirSync = original; rmdirSync(join(f.memory, '.pi-write.lock')); }
  assert.equal(f.tools.memory_get('target').fact.value, 1);
  noScratch(f);
});

test('observed external modification before replace is not overwritten', t => {
  const f = fixture(t); seed(f, { 'facts.jsonl': [basic(0)] });
  const path = join(f.memory, 'facts.jsonl'), original = _writer.fsyncSync;
  const external = JSON.stringify(basic(9)) + '\n', before = readFileSync(path);
  _writer.fsyncSync = descriptor => { original(descriptor); appendFileSync(path, external); };
  try { assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 1 }), { code: 'MEMORY_CONFLICT' }); }
  finally { _writer.fsyncSync = original; }
  assert.deepEqual(readFileSync(path), Buffer.concat([before, Buffer.from(external)]));
  assert.equal(f.tools.memory_get('target').fact.value, 9);
  noScratch(f);
});

for (const content of ['[]', '[{"fact_id":"target","value":0,"history":[]}]', '{"incomplete":']) test('unsafe legacy extension is refused: ' + content.slice(0, 22), t => {
  const f = fixture(t), path = join(f.memory, 'facts.jsonl'); writeFileSync(path, content);
  const before = snapshot(f.memory);
  const invoke = content.startsWith('[{') ? () => f.tools.memory_update({ fact_id: 'target', new_value: 1 })
    : () => f.tools.memory_record({ fact_id: 'new', entity_id: 'e', name: 'n', value: 0 });
  assert.throws(invoke, { code: 'RECORD_SCHEMA' });
  assert.deepEqual(snapshot(f.memory), before);
});

test('legacy pretty objects and a missing trailing newline extend without rewriting bytes', t => {
  const f = fixture(t), path = join(f.memory, 'nested/facts.jsonl'); mkdirSync(dirname(path));
  const other = { fact_id: 'other', value: 'untouched', unknown_extension: { keep: true }, history: [] };
  const original = JSON.stringify(other, null, 2) + '\n' + JSON.stringify(basic(0), null, 2);
  writeFileSync(path, original);
  f.tools.memory_update({ fact_id: 'target', new_value: 1 });
  assert.equal(readFileSync(path).subarray(0, Buffer.byteLength(original)).toString(), original);
  assert.deepEqual(f.tools.memory_get('other').fact, other);
  assert.equal(f.tools.memory_get('target').fact.value, 1);
  noScratch(f);
});

test('schema error before a later numeric file retains the first fatal category', t => {
  const f = fixture(t);
  seed(f, { 'a.jsonl': [{ ...basic(0), history: null }], 'z.jsonl': '{"n":NaN}' });
  const before = snapshot(f.memory);
  assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 1 }), { code: 'RECORD_SCHEMA' });
  assert.deepEqual(snapshot(f.memory), before);
});
