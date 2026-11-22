// All stores, CLI copies and fault-injection targets are synthetic temporary data.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  mkdtempSync, mkdirSync, writeFileSync, readFileSync, readdirSync,
  rmSync, existsSync, symlinkSync, linkSync, copyFileSync,
} from 'node:fs';
import { join, dirname } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import {
  createTools, handleRequest, _resolveRequestParams, _INVALID_PARAMS, _reader,
  readJsonl, scanJsonlFiles, FileReadError, FileDecodeError, binary64Compare,
} from './mcp/server.mjs';

function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'pi-memory-safety-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const data = join(root, 'data'), memory = join(data, 'memory');
  for (const sub of ['memory', 'models', 'machine']) mkdirSync(join(data, sub), { recursive: true });
  const tools = createTools({ dataDir: data });
  const write = (name, value) => {
    const path = join(memory, name);
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, Buffer.isBuffer(value) ? value : JSON.stringify(value) + '\n');
    return path;
  };
  return { root, data, memory, tools, write };
}
const fact = (id = 'target', value = 0) => ({ fact_id: id, value, history: [] });
const recordArgs = (id = 'target') => ({ fact_id: id, entity_id: 'synthetic', name: 'test', value: 1 });
function tree(dir) {
  const result = {};
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) {
      for (const [key, val] of Object.entries(tree(path))) result[`${entry.name}/${key}`] = val;
    } else if (entry.isFile()) result[entry.name] = readFileSync(path).toString('base64');
  }
  return result;
}
function makeLink(t, create) {
  try { create(); return true; }
  catch (error) {
    if (!['EPERM', 'EACCES', 'ENOSYS', 'ENOTSUP'].includes(error.code)) throw error;
    t.skip(`Link creation unsupported: ${error.code}`);
    return false;
  }
}

test('initialization has no filesystem side effects', t => {
  const f = fixture(t), missing = join(f.root, 'not-created');
  const tools = createTools({ dataDir: missing });
  assert.equal(Object.keys(tools).length, 9);
  assert.equal(existsSync(missing), false);
});

test('shared six-level parameter selection and dispatch (16 cases)', () => {
  const rows = readFileSync(new URL('./test_request_data.jsonl', import.meta.url), 'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(rows.length, 16);
  for (const row of rows) {
    const [method, args] = _resolveRequestParams(row.request);
    assert.equal(method, row.method, row.name);
    assert.deepEqual(args, row.invalid ? _INVALID_PARAMS : row.args, row.name);
    assert.deepEqual(handleRequest(row.request, { echo: arg => arg }),
      row.invalid ? { error: 'INVALID_PARAMS' } : { result: row.args }, row.name);
  }
});

test('only own registered methods may be dispatched', t => {
  const f = fixture(t);
  for (const method of ['constructor', '__proto__', 'toString']) {
    assert.deepEqual(handleRequest({ method }, f.tools), { error: `unknown method: ${method}` });
  }
  for (const method of [[], {}, 3, true]) {
    assert.deepEqual(handleRequest({ method }, f.tools), { error: 'INVALID_PARAMS' });
  }
});

test('requests cannot supply storage roots to record or update', t => {
  const f = fixture(t), outside = join(f.root, 'outside');
  mkdirSync(outside);
  f.write('facts.jsonl', fact());
  const before = tree(f.memory);
  for (const key of ['__extra_mem_dir', 'dataDir', 'memoryDir']) {
    for (const [method, args] of [['memory_record', recordArgs('new')], ['memory_update', { fact_id: 'target', new_value: 2 }]]) {
      const request = { method, params: { arguments: { ...args, [key]: outside } } };
      assert.deepEqual(handleRequest(request, f.tools), { error: 'INVALID_PARAMS' });
      assert.throws(() => f.tools[method]({ ...args, [key]: outside }), { code: 'INVALID_PARAMS' });
    }
  }
  assert.deepEqual(readdirSync(outside), []);
  assert.deepEqual(tree(f.memory), before);
});

test('separate trusted store instances do not share or redirect data', t => {
  const a = fixture(t), b = fixture(t);
  a.tools.memory_record(recordArgs('a'));
  const before = tree(a.memory);
  b.tools.memory_record(recordArgs('b'));
  assert.deepEqual(tree(a.memory), before);
  assert.equal(a.tools.memory_get('b').status, 'not_found');
  assert.equal(b.tools.memory_get('a').status, 'not_found');
});

test('record writes only after successful scan and duplicate makes no write', t => {
  const f = fixture(t);
  assert.deepEqual(f.tools.memory_record(recordArgs()), { status: 'ok', fact_id: 'target' });
  const before = tree(f.memory);
  assert.deepEqual(f.tools.memory_record(recordArgs()), { status: 'duplicate', fact_id: 'target' });
  assert.deepEqual(tree(f.memory), before);
});

test('all nine tool names retain their synthetic-store call paths', t => {
  const f = fixture(t), model = { model_key: 'synthetic-model', name: 'Test model' };
  writeFileSync(join(f.data, 'models', 'assets.jsonl'), JSON.stringify(model));
  writeFileSync(join(f.data, 'machine', 'machine_id.txt'), 'synthetic-machine\n');
  const invoke = (method, args = {}) => handleRequest({ method, arguments: args }, f.tools).result;
  assert.deepEqual(invoke('memory_record', recordArgs()), { status: 'ok', fact_id: 'target' });
  assert.equal(invoke('memory_get', { fact_id: 'target' }).fact.value, 1);
  assert.equal(invoke('memory_search', { query: 'SYNTHETIC' }).count, 1);
  assert.equal(invoke('memory_search', { q: 'SYNTHETIC' }).count, 1);
  assert.equal(invoke('memory_search', { query: ' ' }).count, 0);
  assert.deepEqual(invoke('memory_history', { fact_id: 'target' }), { status: 'ok', fact_id: 'target', history: [] });
  assert.deepEqual(invoke('model_profile', { model_key: 'synthetic-model' }), { status: 'ok', model });
  assert.equal(invoke('environment_check').machine_id, 'synthetic-machine');
  assert.deepEqual(invoke('memory_status'), {
    status: 'ok', machine_id: 'synthetic-machine', facts_count: 1, models_count: 1, data_dir: f.data,
  });
  const beforeSync = tree(f.data);
  assert.deepEqual(invoke('memory_sync'), { status: 'ok', command: 'scripts\\sync.ps1' });
  assert.deepEqual(tree(f.data), beforeSync);
  invoke('memory_update', { fact_id: 'target', new_value: 2 });
  // PI-0.2 replaces the historical stale-read expectation with current behavior.
  assert.equal(invoke('memory_get', { fact_id: 'target' }).fact.value, 2);
  const history = invoke('memory_history', { fact_id: 'target' }).history;
  assert.equal(history.length, 1);
  assert.equal(history[0].old_value, 1);
  assert.equal(history[0].new_value, 2);
  assert.equal(invoke('memory_status').facts_count, 1);
  assert.equal(readJsonl(join(f.memory, 'facts.jsonl')).at(-1).value, 2);
});

test('updates append at most one version per call, not every historical row', t => {
  const f = fixture(t), path = f.write('facts.jsonl', fact());
  const initial = readFileSync(path);
  const counts = [readJsonl(path).length];
  for (let i = 1; i <= 4; i++) {
    assert.deepEqual(f.tools.memory_update({ fact_id: 'target', new_value: i }), { status: 'ok', fact_id: 'target' });
    counts.push(readJsonl(path).length);
    assert.equal(readJsonl(path).at(-1).value, i);
    assert.equal(readFileSync(path).subarray(0, initial.length).equals(initial), true);
  }
  assert.deepEqual(counts, [1, 2, 3, 4, 5]);
});

test('cross-file ambiguity is explicit and cannot overwrite either copy', t => {
  const f = fixture(t), first = f.write('a.jsonl', fact()), other = f.write('nested/z.jsonl', fact('target', 9));
  const before = tree(f.memory);
  assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 2 }), { code: 'MEMORY_CONFLICT' });
  assert.throws(() => f.tools.memory_get('target'), { code: 'MEMORY_CONFLICT' });
  assert.equal(readJsonl(first).length, 1);
  assert.equal(readJsonl(other).length, 1);
  assert.deepEqual(tree(f.memory), before);
});

for (const kind of ['decode', 'numeric']) {
  for (const order of ['before', 'after']) {
    test(`update ${kind} error ${order} target: scan continues, NO file changes`, t => {
      const f = fixture(t);
      const valid = f.write(order === 'before' ? 'z_valid.jsonl' : 'a_valid.jsonl', fact());
      const bad = f.write(order === 'before' ? 'a_bad.jsonl' : 'z_bad.jsonl',
        kind === 'decode' ? Buffer.from([255, 254]) : Buffer.from('{"value":NaN}'));
      const before = tree(f.memory), reads = [], original = _reader.readFileSync;
      _reader.readFileSync = (path, ...args) => { reads.push(path); return original(path, ...args); };
      try {
        assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 2 }),
          { code: kind === 'decode' ? 'FILE_DECODE_ERROR' : 'NUMERIC_CONTRACT' });
      } finally { _reader.readFileSync = original; }
      assert.deepEqual(reads, order === 'before' ? [bad, valid] : [valid, bad]);
      assert.deepEqual(tree(f.memory), before);
    });
  }
}

test('duplicate does not hide later errors or create a fresh file', t => {
  const f = fixture(t);
  f.write('a_duplicate.jsonl', fact());
  f.write('z_invalid.jsonl', Buffer.from([255]));
  const before = tree(f.memory);
  assert.throws(() => f.tools.memory_record(recordArgs()), { code: 'FILE_DECODE_ERROR' });
  assert.deepEqual(tree(f.memory), before);
  assert.equal(existsSync(join(f.memory, 'facts.jsonl')), false);
});

test('missing target does not hide fatal scan errors', t => {
  const f = fixture(t);
  f.write('invalid.jsonl', Buffer.from('{"n":Infinity}'));
  const before = tree(f.memory);
  assert.throws(() => f.tools.memory_update({ fact_id: 'missing', new_value: 1 }), { code: 'NUMERIC_CONTRACT' });
  assert.deepEqual(tree(f.memory), before);
});

test('first fatal error is retained but later files really are read', t => {
  const f = fixture(t), first = f.write('a.jsonl', Buffer.from('{"n":NaN}')),
    second = f.write('b.jsonl', Buffer.from([255])), last = f.write('z.jsonl', fact());
  const reads = [], original = _reader.readFileSync, before = tree(f.memory);
  _reader.readFileSync = (path, ...args) => { reads.push(path); return original(path, ...args); };
  try {
    assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 2 }), error =>
      error.code === 'NUMERIC_CONTRACT' && error.message.includes(first) && !error.message.includes(second));
  } finally { _reader.readFileSync = original; }
  assert.deepEqual(reads, [first, second, last]);
  assert.deepEqual(tree(f.memory), before);
});

test('directory permission failures abort instead of pretending complete deduplication', t => {
  const f = fixture(t), blocked = join(f.memory, 'blocked');
  f.write('blocked/duplicate.jsonl', fact());
  const before = tree(f.memory), original = _reader.readdirSync;
  _reader.readdirSync = (path, ...args) => {
    if (path === blocked) { const error = new Error('synthetic EACCES'); error.code = 'EACCES'; throw error; }
    return original(path, ...args);
  };
  try {
    assert.throws(() => f.tools.memory_record(recordArgs()), FileReadError);
    assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 2 }), FileReadError);
  } finally { _reader.readdirSync = original; }
  assert.deepEqual(tree(f.memory), before);
});

test('file disappears during read: classified error, no append', t => {
  const f = fixture(t);
  f.write('facts.jsonl', fact());
  const before = tree(f.memory), original = _reader.readFileSync;
  _reader.readFileSync = () => { const error = new Error('synthetic ENOENT'); error.code = 'ENOENT'; throw error; };
  try {
    assert.throws(() => f.tools.memory_record(recordArgs('new')), { code: 'FILE_READ_ERROR' });
    assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 2 }), { code: 'FILE_READ_ERROR' });
  } finally { _reader.readFileSync = original; }
  assert.deepEqual(tree(f.memory), before);
});

test('invalid matched history is a schema error before any append', t => {
  const f = fixture(t);
  f.write('facts.jsonl', { fact_id: 'target', value: 0, history: {} });
  const before = tree(f.memory);
  assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: 2 }), { code: 'RECORD_SCHEMA' });
  assert.deepEqual(tree(f.memory), before);
});

test('invalid parameters and unsafe numeric values fail before scanning', t => {
  const f = fixture(t), before = tree(f.memory), original = _reader.readdirSync;
  let scans = 0;
  _reader.readdirSync = (...args) => { scans++; return original(...args); };
  try {
    for (const value of [NaN, Infinity, -Infinity, 9007199254740992, { nested: Infinity }]) {
      assert.throws(() => f.tools.memory_record({ ...recordArgs(), value }), { code: 'NUMERIC_CONTRACT' });
      assert.throws(() => f.tools.memory_update({ fact_id: 'target', new_value: value }), { code: 'NUMERIC_CONTRACT' });
    }
    for (const args of [{}, { ...recordArgs(), fact_id: '' }, { ...recordArgs(), name: [] }]) {
      assert.deepEqual(handleRequest({ method: 'memory_record', arguments: args }, f.tools), { error: 'INVALID_PARAMS' });
    }
    assert.equal(scans, 0);
  } finally { _reader.readdirSync = original; }
  assert.deepEqual(tree(f.memory), before);
});

test('real invalid UTF-8 differs from a legitimate U+FFFD value', t => {
  const f = fixture(t), bad = f.write('bad.jsonl', Buffer.from([255, 254]));
  assert.throws(() => readJsonl(bad), FileDecodeError);
  const good = f.write('good.jsonl', { value: '\uFFFD' });
  assert.equal(readFileSync(good).includes(Buffer.from([239, 191, 189])), true);
  assert.equal(readJsonl(good)[0].value, '\uFFFD');
});

test('scanner uses actual relative POSIX paths and Unicode codepoint order', t => {
  const f = fixture(t), expected = ['.hidden/x.jsonl', 'a/z.jsonl', '\uE000/x.jsonl', '\u{10000}/x.jsonl'];
  for (const path of [...expected].reverse()) f.write(path, {});
  f.write('skip.JSONL', {}); f.write('skip.json', {});
  assert.deepEqual(scanJsonlFiles(f.memory), expected);
});

test('symlink files and symlink directories are not scanned', t => {
  const f = fixture(t), external = join(f.root, 'external');
  mkdirSync(external); writeFileSync(join(external, 'fact.jsonl'), JSON.stringify(fact()));
  if (!makeLink(t, () => {
    symlinkSync(join(external, 'fact.jsonl'), join(f.memory, 'link.jsonl'));
    symlinkSync(external, join(f.memory, 'directory-link'), 'dir');
  })) return;
  assert.deepEqual(scanJsonlFiles(f.memory), []);
  assert.equal(f.tools.memory_record(recordArgs()).status, 'ok');
  assert.equal(readJsonl(join(external, 'fact.jsonl')).length, 1);
});

test('facts.jsonl symlink cannot redirect an append outside memory', t => {
  const f = fixture(t), external = join(f.root, 'external.jsonl');
  writeFileSync(external, JSON.stringify(fact('outside')));
  const before = readFileSync(external);
  if (!makeLink(t, () => symlinkSync(external, join(f.memory, 'facts.jsonl')))) return;
  assert.throws(() => f.tools.memory_record(recordArgs()), FileReadError);
  assert.deepEqual(readFileSync(external), before);
});

test('a symlink memory root is rejected', t => {
  const f = fixture(t), external = join(f.root, 'external');
  mkdirSync(external); rmSync(f.memory, { recursive: true });
  if (!makeLink(t, () => symlinkSync(external, f.memory, 'dir'))) return;
  assert.throws(() => f.tools.memory_record(recordArgs()), FileReadError);
  assert.deepEqual(readdirSync(external), []);
});

test('multiply linked files cannot receive appends', t => {
  const f = fixture(t), external = join(f.root, 'external.jsonl');
  writeFileSync(external, JSON.stringify(fact('outside')));
  if (!makeLink(t, () => linkSync(external, join(f.memory, 'facts.jsonl')))) return;
  const before = readFileSync(external);
  assert.throws(() => f.tools.memory_record(recordArgs()), { code: 'FILE_WRITE_ERROR' });
  assert.deepEqual(readFileSync(external), before);
});

test('Unicode and JSON escaped surrogate strings survive record/read', t => {
  const f = fixture(t), value = { text: '你好\uFFFD', escaped: '\ud800' };
  f.tools.memory_record({ ...recordArgs(), value });
  assert.deepEqual(f.tools.memory_get('target').fact.value, value);
});

test('standalone binary64 subnormal comparison reflects actual rounding', () => {
  assert.equal(binary64Compare(3e-324, 5e-324).status, 'EQUAL');
});

test('CLI uses the same boundary checks (staged copy, never real data)', t => {
  const f = fixture(t), mcp = join(f.root, 'mcp'), outside = join(f.root, 'outside');
  mkdirSync(mcp); mkdirSync(outside);
  const server = join(mcp, 'server.mjs');
  copyFileSync(fileURLToPath(new URL('./mcp/server.mjs', import.meta.url)), server);
  const invoke = args => spawnSync(process.execPath, [server, 'memory_record', JSON.stringify(args)], {
    cwd: f.root, encoding: 'utf8', timeout: 5000,
  });
  const valid = invoke(recordArgs());
  assert.equal(valid.status, 0, valid.stderr);
  assert.deepEqual(JSON.parse(valid.stdout), { status: 'ok', fact_id: 'target' });
  const textValue = { text: '你好\uFFFD', escaped: '\ud800' };
  const stringWrite = invoke({ ...recordArgs('unicode'), value: textValue });
  assert.equal(stringWrite.status, 0, stringWrite.stderr);
  const readback = spawnSync(process.execPath, [server, 'memory_get', JSON.stringify({ fact_id: 'unicode' })], {
    cwd: f.root, encoding: 'utf8', timeout: 5000,
  });
  assert.equal(readback.status, 0, readback.stderr);
  assert.deepEqual(JSON.parse(readback.stdout).fact.value, textValue);
  const before = tree(f.memory), rejected = invoke({ ...recordArgs('escape'), __extra_mem_dir: outside });
  assert.equal(rejected.status, 1, rejected.stderr);
  assert.deepEqual(JSON.parse(rejected.stdout), { error: 'INVALID_PARAMS' });
  assert.deepEqual(tree(f.memory), before);
  assert.deepEqual(readdirSync(outside), []);
});
