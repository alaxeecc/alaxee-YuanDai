/**
 * Local memory tools and CLI, not a complete MCP transport.
 * Storage roots are trusted process configuration, never tool arguments.
 * PI-0.2 keeps a byte-preserving version log with atomic replacement and current views.
 */
import {
  readFileSync, readdirSync, lstatSync, openSync, closeSync,
  fstatSync, writeSync, fsyncSync, renameSync, unlinkSync, mkdirSync, rmdirSync, constants,
} from 'node:fs';
import { join, dirname, resolve, relative, isAbsolute, posix, sep } from 'node:path';
import { pathToFileURL } from 'node:url';
import { randomUUID } from 'node:crypto';

const NUMERIC_CONTRACT = 'NUMERIC_CONTRACT';
const RECORD_SCHEMA = 'RECORD_SCHEMA';
const INVALID_PARAMS = 'INVALID_PARAMS';
const FILE_READ_ERROR = 'FILE_READ_ERROR';
const FILE_DECODE_ERROR = 'FILE_DECODE_ERROR';
const FILE_WRITE_ERROR = 'FILE_WRITE_ERROR';
const MEMORY_CONFLICT = 'MEMORY_CONFLICT';
const WRITE_BUSY = 'WRITE_BUSY';

class NumericContractError extends Error {
  name = 'NumericContractError';
  code = NUMERIC_CONTRACT;
}
class FileReadError extends Error {
  name = 'FileReadError';
  code = FILE_READ_ERROR;
}
class FileDecodeError extends Error {
  name = 'FileDecodeError';
  code = FILE_DECODE_ERROR;
}
class FileWriteError extends Error {
  name = 'FileWriteError';
  code = FILE_WRITE_ERROR;
}
class MemoryConflictError extends Error { name = 'MemoryConflictError'; code = MEMORY_CONFLICT; }
class MemoryBusyError extends Error { name = 'MemoryBusyError'; code = WRITE_BUSY; }
class RecordSchemaError extends Error {
  name = 'RecordSchemaError';
  code = RECORD_SCHEMA;
}
class InvalidParamsError extends Error {
  name = 'InvalidParamsError';
  code = INVALID_PARAMS;
}

const trimString = (s) => s.trim();
const _isPlainObject = (obj) => obj !== null && typeof obj === 'object'
  && Object.getPrototypeOf(obj) === Object.prototype;
const _reader = { readFileSync, readdirSync };
const _writer = { writeSync, fsyncSync, renameSync, rmdirSync };
// Preserve BOM here so both runtimes apply the same explicit trim policy.
const decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });

function checkedNumber(value) {
  if (!Number.isFinite(value) || (Number.isInteger(value) && !Number.isSafeInteger(value))) {
    throw new NumericContractError('Expected a finite binary64 number; use strings for integers outside the safe range');
  }
  return value === 0 ? 0 : value;
}

/**
 * Walk JSON grammar in input order before native JSON.parse. A token regex alone
 * cannot tell an invalid object key from a value, or see an earlier syntax error.
 * Only syntax failures are recoverable; numeric contract failures are fatal.
 */
function strictDecode(text) {
  let i = 0;
  const syntax = () => { throw new SyntaxError(`Invalid JSON at offset ${i}`); };
  const space = () => { while (i < text.length && /[\x20\t\r\n]/.test(text[i])) i++; };
  const string = () => {
    const start = i++;
    let escaped = false;
    while (i < text.length) {
      const ch = text[i++];
      if (escaped) { escaped = false; continue; }
      if (ch === '\\') { escaped = true; continue; }
      if (ch === '"') { JSON.parse(text.slice(start, i)); return; }
    }
    syntax();
  };
  const value = () => {
    space();
    const ch = text[i];
    if (ch === '"') { string(); return; }
    if (ch === '{') {
      i++; space();
      if (text[i] === '}') { i++; return; }
      while (true) {
        if (text[i] !== '"') syntax();
        string(); space();
        if (text[i++] !== ':') syntax();
        value(); space();
        if (text[i] === '}') { i++; return; }
        if (text[i++] !== ',') syntax();
        space();
      }
    }
    if (ch === '[') {
      i++; space();
      if (text[i] === ']') { i++; return; }
      while (true) {
        value(); space();
        if (text[i] === ']') { i++; return; }
        if (text[i++] !== ',') syntax();
      }
    }
    for (const token of ['NaN', 'Infinity', '-Infinity']) {
      if (text.startsWith(token, i)) throw new NumericContractError(`Non-standard JSON constant: ${token}`);
    }
    for (const token of ['true', 'false', 'null']) {
      if (text.startsWith(token, i)) { i += token.length; return; }
    }
    const number = /^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/.exec(text.slice(i));
    if (!number) syntax();
    checkedNumber(Number(number[0]));
    i += number[0].length;
  };
  value(); space();
  if (i !== text.length) syntax();
  return JSON.parse(text, (_key, v) => typeof v === 'number' ? checkedNumber(v) : v);
}

function readBytes(path) {
  try { return _reader.readFileSync(path); }
  catch (error) {
    if (error instanceof FileReadError || error instanceof FileDecodeError) throw error;
    throw new FileReadError(`Cannot read ${path}: ${error.message}`, { cause: error });
  }
}
function decodeBytes(bytes, path) {
  try { return decoder.decode(bytes); }
  catch (error) { throw new FileDecodeError(`UTF-8 decode failed (${path}): ${error.message}`, { cause: error }); }
}
const readText = path => decodeBytes(readBytes(path), path);
const readJsonl = path => parseJsonl(readText(path));

function parseJsonl(text) {
  const content = trimString(text);
  if (!content) return [];
  try {
    const parsed = strictDecode(content);
    return Array.isArray(parsed) ? parsed : [parsed];
  } catch (e) { if (!(e instanceof SyntaxError)) throw e; }
  try {
    return content.split('\n').map(trimString).filter(Boolean).map(strictDecode);
  } catch (e) { if (!(e instanceof SyntaxError)) throw e; }

  // Legacy recovery: complete brace-delimited objects only. An unclosed outer
  // object still consumes its suffix; this is not a repair/migration operation.
  const records = [];
  let depth = 0, inString = false, escaped = false, start = -1;
  for (let i = 0; i < content.length; i++) {
    const ch = content[i];
    if (inString) {
      if (escaped) escaped = false;
      else if (ch === '\\') escaped = true;
      else if (ch === '"') inString = false;
      continue;
    }
    if (ch === '"') { inString = true; continue; }
    if (ch === '{') { if (depth === 0) start = i; depth++; }
    else if (ch === '}') {
      depth--;
      if (depth === 0 && start >= 0) {
        try {
          const obj = strictDecode(content.slice(start, i + 1));
          if (_isPlainObject(obj)) records.push(obj);
        } catch (e) { if (!(e instanceof SyntaxError)) throw e; }
        start = -1;
      }
    }
  }
  return records;
}

function assertDirectory(path) {
  let stat;
  try { stat = lstatSync(path); }
  catch (e) { throw new FileReadError(`Cannot inspect directory ${path}: ${e.message}`, { cause: e }); }
  if (stat.isSymbolicLink() || !stat.isDirectory()) {
    throw new FileReadError(`Expected a non-symlink directory: ${path}`);
  }
}

function codepointCompare(a, b) {
  const ac = Array.from(a, ch => ch.codePointAt(0)), bc = Array.from(b, ch => ch.codePointAt(0));
  for (let i = 0; i < Math.min(ac.length, bc.length); i++) {
    if (ac[i] !== bc[i]) return ac[i] < bc[i] ? -1 : 1;
  }
  return ac.length - bc.length;
}

function scanJsonlFiles(dir, writerRoot = null) {
  assertDirectory(dir);
  let entries;
  try { entries = _reader.readdirSync(dir, { withFileTypes: true }); }
  catch (e) { throw new FileReadError(`Cannot scan ${dir}: ${e.message}`, { cause: e }); }
  const files = [];
  for (const entry of entries.sort((a, b) => codepointCompare(a.name, b.name))) {
    // Reserved writer artifacts can disappear during a read. Do not traverse
    // the root lock or inspect temporary files; other hidden data still counts.
    if (writerRoot && ((dir === writerRoot && entry.name === '.pi-write.lock')
        || (entry.name.startsWith('.pi-write-') && entry.name.endsWith('.tmp')))) continue;
    if (entry.isSymbolicLink()) continue;
    if (entry.isDirectory()) {
      files.push(...scanJsonlFiles(join(dir, entry.name), writerRoot).map(file => posix.join(entry.name, file)));
    } else if (entry.isFile() && entry.name.endsWith('.jsonl')) files.push(entry.name);
  }
  return files.sort(codepointCompare);
}

const _NOT_FOUND = Symbol('NOT_FOUND');
const _INVALID_PARAMS = Symbol('INVALID_PARAMS');
function candidate(obj, key) {
  if (!_isPlainObject(obj) || !Object.hasOwn(obj, key)) return _NOT_FOUND;
  return _isPlainObject(obj[key]) ? obj[key] : _INVALID_PARAMS;
}
function _resolveRequestParams(req) {
  if (!_isPlainObject(req)) return ['', {}];
  const method = req.method ?? '';
  const params = Object.hasOwn(req, 'params') ? req.params : _NOT_FOUND;
  for (const args of [
    candidate(params, 'arguments'),
    candidate(_isPlainObject(params) ? params.tool_call : undefined, 'arguments'),
    candidate(req.tool_call, 'arguments'),
    candidate(req, 'arguments'),
  ]) {
    if (args !== _NOT_FOUND) return [method, args];
  }
  return [method, params === _NOT_FOUND ? {} : (_isPlainObject(params) ? params : _INVALID_PARAMS)];
}

function jsonValue(value, seen = new Set()) {
  if (value === null || typeof value === 'string' || typeof value === 'boolean') return;
  if (typeof value === 'number') { checkedNumber(value); return; }
  if ((!Array.isArray(value) && !_isPlainObject(value)) || seen.has(value)) {
    throw new InvalidParamsError('Expected an acyclic JSON value');
  }
  seen.add(value);
  for (const key of Reflect.ownKeys(value)) {
    if (Array.isArray(value) && key === 'length') continue;
    if (typeof key !== 'string') throw new InvalidParamsError('JSON object keys must be strings');
    jsonValue(value[key], seen);
  }
  seen.delete(value);
}

function argumentsFor(args, required, optional = []) {
  if (!_isPlainObject(args) || Object.keys(args).some(key => ![...required, ...optional].includes(key))
      || required.some(key => !Object.hasOwn(args, key))) throw new InvalidParamsError('Invalid tool arguments');
  return args;
}
function textField(value, name, nonempty = false) {
  if (typeof value !== 'string' || (nonempty && !trimString(value))) throw new InvalidParamsError(`Invalid ${name}`);
  return value;
}
const nowUtc = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
const DATA_DIR = resolve(import.meta.dirname, '..', 'data');

function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (_isPlainObject(value)) return '{' + Object.keys(value).sort(codepointCompare)
    .map(key => JSON.stringify(key) + ':' + canonical(value[key])).join(',') + '}';
  return JSON.stringify(value);
}

// Ordered multiset union: cumulative copies do not duplicate history, but two
// identical entries in a single history array remain two entries. Do not invent
// timestamps or rewrite inaccurate old_value fields left by historical writers.
function mergeHistory(entries) {
  const merged = [], maximum = new Map();
  for (const { record } of entries) {
    const history = Object.hasOwn(record, 'history') ? record.history : [];
    if (!Array.isArray(history)) throw new RecordSchemaError('Matched record history must be an array');
    const counts = new Map();
    for (const event of history) {
      const key = canonical(event), occurrence = (counts.get(key) ?? 0) + 1;
      counts.set(key, occurrence);
      if (occurrence > (maximum.get(key) ?? 0)) {
        merged.push(event); maximum.set(key, occurrence);
      }
    }
  }
  return merged;
}

/** Trusted initialization only; requests cannot configure storage or IO. */
function createTools({ dataDir = DATA_DIR } = {}) {
  dataDir = resolve(dataDir);
  const memoryDir = join(dataDir, 'memory');
  const files = () => { assertDirectory(dataDir); return scanJsonlFiles(memoryDir, memoryDir); };
  function checkedFile(path, root, allowMissing = false) {
    const rel = relative(root, path);
    if (isAbsolute(rel) || rel === '..' || rel.startsWith(`..${sep}`)) throw new FileReadError('Path outside configured storage');
    assertDirectory(dataDir); assertDirectory(root);
    const parts = rel.split(sep);
    for (let i = 1; i < parts.length; i++) assertDirectory(join(root, ...parts.slice(0, i)));
    let stat;
    try { stat = lstatSync(path); }
    catch (error) {
      if (allowMissing && error.code === 'ENOENT') return;
      throw new FileReadError(`Cannot inspect ${path}: ${error.message}`, { cause: error });
    }
    if (stat.isSymbolicLink() || !stat.isFile()) throw new FileReadError(`Expected a regular non-symlink file: ${path}`);
    return stat;
  }
  const readMemory = path => { checkedFile(path, memoryDir); return readJsonl(path); };

  function catalog(historyId = _NOT_FOUND) {
    const byId = new Map(), recordsByPath = new Map(), entries = [];
    let firstError;
    for (const file of files()) {
      const path = join(memoryDir, file);
      try {
        const records = readMemory(path);
        recordsByPath.set(path, records);
        for (const record of records) {
          const entry = { path, record };
          entries.push(entry);
          if (_isPlainObject(record) && typeof record.fact_id === 'string' && trimString(record.fact_id)) {
            if ((historyId === true || record.fact_id === historyId) && Object.hasOwn(record, 'history') && !Array.isArray(record.history)) {
              throw new RecordSchemaError('Matched record history must be an array');
            }
            if (!byId.has(record.fact_id)) byId.set(record.fact_id, []);
            byId.get(record.fact_id).push(entry);
          }
        }
      } catch (error) { firstError ??= { path, error }; }
    }
    if (firstError) {
      const { path, error } = firstError;
      const wrapped = new Error(`${error.code ?? FILE_READ_ERROR}: ${path}: ${error.message}`, { cause: error });
      wrapped.code = error.code ?? FILE_READ_ERROR;
      throw wrapped;
    }
    return { byId, recordsByPath, entries };
  }
  function current(store, factId, forWrite = false) {
    const entries = store.byId.get(factId);
    if (!entries) return null;
    const perFile = new Map();
    for (const entry of entries) perFile.set(entry.path, entry);
    const candidates = [...perFile.values()];
    // File append order is authoritative INSIDE one file; path names and wall
    // clocks cannot establish which of several conflicting files is newer.
    if (candidates.length > 1 && (forWrite || candidates.some(entry => canonical(entry.record) !== canonical(candidates[0].record)))) {
      throw new MemoryConflictError(`MEMORY_CONFLICT: ${factId} has copies in multiple files; automatic overwrite refused`);
    }
    const selected = candidates[0];
    return { path: selected.path, record: { ...selected.record, history: mergeHistory(entries) } };
  }
  function currentRecords(store) {
    const seen = new Set(), records = [];
    for (const { record } of store.entries) {
      if (_isPlainObject(record) && store.byId.has(record.fact_id)) {
        if (seen.has(record.fact_id)) continue;
        seen.add(record.fact_id);
        records.push(current(store, record.fact_id).record);
      } else records.push(record);
    }
    return records;
  }

  // Both runtimes use the same exclusive directory lock. No timeout-based
  // stealing: after a crashed writer, recovery requires inspection, not guessing.
  function withWriteLock(task) {
    assertDirectory(dataDir); assertDirectory(memoryDir);
    const lock = join(memoryDir, '.pi-write.lock');
    try { mkdirSync(lock, { mode: 0o700 }); }
    catch (error) {
      if (error.code === 'EEXIST') throw new MemoryBusyError('WRITE_BUSY: another writer or an unrecovered lock exists');
      throw new FileWriteError(`Cannot acquire write lock: ${error.message}`, { cause: error });
    }
    const owner = lstatSync(lock);
    let result, failure;
    try { result = task(); } catch (error) { failure = error; }
    try {
      const info = lstatSync(lock);
      if (info.isSymbolicLink() || info.dev !== owner.dev || info.ino !== owner.ino) throw new Error('Write lock identity changed');
      _writer.rmdirSync(lock);
    } catch (error) {
      if (failure) failure.lockCleanupError = error;
      else result = { ...result, warning: 'WRITE_LOCK_CLEANUP_REQUIRED' };
    }
    if (failure) throw failure;
    return result;
  }

  function atomicAppend(path, record, expectedRecords) {
    jsonValue(record);
    const payload = JSON.stringify(record) + '\n';
    strictDecode(payload);
    const info = checkedFile(path, memoryDir, true);
    if (info && info.nlink !== 1) throw new FileWriteError('Refusing a multiply linked file');
    const original = info ? readBytes(path) : Buffer.alloc(0);
    const previous = parseJsonl(decodeBytes(original, path));
    if (canonical(previous) !== canonical(expectedRecords)) throw new MemoryConflictError('MEMORY_CONFLICT: target changed since preflight');
    const separator = original.length && original.at(-1) !== 10 ? Buffer.from('\n') : Buffer.alloc(0);
    const image = Buffer.concat([original, separator, Buffer.from(payload)]);
    // Some readable legacy formats cannot be extended without changing meaning
    // (e.g. a top-level array). Refuse instead of dropping/reformatting records.
    if (canonical(parseJsonl(decodeBytes(image, path))) !== canonical([...expectedRecords, record])) {
      throw new RecordSchemaError('RECORD_SCHEMA: legacy format cannot be safely extended; controlled conversion required');
    }
    const temp = join(dirname(path), `.pi-write-${randomUUID()}.tmp`);
    let descriptor, created = false;
    try {
      descriptor = openSync(temp, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | (constants.O_NOFOLLOW ?? 0), info ? info.mode & 0o777 : 0o600);
      created = true;
      const stat = fstatSync(descriptor);
      if (!stat.isFile() || stat.nlink !== 1) throw new Error('Invalid temporary file');
      let offset = 0;
      while (offset < image.length) {
        const written = _writer.writeSync(descriptor, image, offset, image.length - offset);
        if (!Number.isInteger(written) || written <= 0) throw new Error('Incomplete temporary write');
        offset += written;
      }
      _writer.fsyncSync(descriptor);
      closeSync(descriptor); descriptor = undefined;
      const latest = checkedFile(path, memoryDir, true);
      if (Boolean(latest) !== Boolean(info) || (latest && (latest.nlink !== 1 || !readBytes(path).equals(original)))) {
        throw new MemoryConflictError('MEMORY_CONFLICT: target changed before replacement');
      }
      _writer.renameSync(temp, path);
    } catch (error) {
      if ([FILE_READ_ERROR, FILE_DECODE_ERROR, 'MEMORY_CONFLICT'].includes(error.code)) throw error;
      throw new FileWriteError(`Cannot replace ${path}: ${error.message}`, { cause: error });
    } finally {
      try { if (descriptor !== undefined) closeSync(descriptor); }
      finally { if (created) { try { unlinkSync(temp); } catch (error) { if (error.code !== 'ENOENT') throw error; } } }
    }
  }
  function machineId() {
    const root = join(dataDir, 'machine'), path = join(root, 'machine_id.txt');
    try { lstatSync(path); }
    catch (error) { if (error.code === 'ENOENT') return 'unknown'; throw new FileReadError(error.message, { cause: error }); }
    checkedFile(path, root);
    return trimString(readText(path));
  }
  function readModelFile(name) {
    const root = join(dataDir, 'models'), path = join(root, name);
    checkedFile(path, root);
    return readJsonl(path);
  }
  function memory_search(arg) {
    let query = arg;
    if (_isPlainObject(arg)) {
      argumentsFor(arg, [], ['query', 'q']);
      query = Object.hasOwn(arg, 'query') ? arg.query : arg.q;
    }
    if (typeof query !== 'string') return { status: 'error', message: 'invalid query: expected string or { query }' };
    if (!trimString(query)) return { status: 'ok', count: 0, results: [] };
    const results = currentRecords(catalog(true)).filter(record => {
      const searchable = _isPlainObject(record) ? Object.fromEntries(Object.entries(record).filter(([key]) => key !== 'history')) : record;
      return JSON.stringify(searchable).toLowerCase().includes(query.toLowerCase());
    });
    return { status: 'ok', count: results.length, results };
  }
  function memory_get(arg) {
    const fact_id = typeof arg === 'string' ? arg : argumentsFor(arg, ['fact_id']).fact_id;
    textField(fact_id, 'fact_id', true);
    const selected = current(catalog(fact_id), fact_id);
    return selected ? { status: 'ok', fact: selected.record } : { status: 'not_found', fact_id };
  }
  function memory_record(args) {
    argumentsFor(args, ['fact_id', 'entity_id', 'name', 'value'], ['applies_to', 'source', 'unit', 'current_status']);
    const { fact_id, entity_id, name, value, applies_to = '', source = 'inference', unit = '', current_status = 'pending' } = args;
    for (const [key, val] of Object.entries({ fact_id, entity_id, name })) textField(val, key, true);
    for (const [key, val] of Object.entries({ applies_to, source, unit, current_status })) textField(val, key);
    jsonValue(value);
    return withWriteLock(() => {
      const store = catalog();
      if (store.byId.has(fact_id)) return { status: 'duplicate', fact_id };
      const path = join(memoryDir, 'facts.jsonl');
      atomicAppend(path, {
        fact_id, entity_id, machine_id: machineId(), name, value, unit, applies_to, current_status, source,
        first_recorded: nowUtc(), last_verified: nowUtc(), verification_result: null, history: [],
      }, store.recordsByPath.get(path) ?? []);
      return { status: 'ok', fact_id };
    });
  }
  function memory_update(args) {
    argumentsFor(args, ['fact_id', 'new_value'], ['new_status']);
    const { fact_id, new_value, new_status = '' } = args;
    textField(fact_id, 'fact_id', true); textField(new_status, 'new_status'); jsonValue(new_value);
    return withWriteLock(() => {
      const store = catalog(fact_id), selected = current(store, fact_id, true);
      if (!selected) return { status: 'not_found', fact_id };
      const { path, record } = selected;
      if (canonical(record.value) === canonical(new_value) && (!new_status || new_status === record.current_status)) {
        return { status: 'unchanged', fact_id };
      }
      const updated = { ...record, value: new_value, history: [...record.history, {
        old_value: record.value ?? null, new_value, timestamp: nowUtc(), source: 'memory_update',
      }] };
      if (new_status) { updated.current_status = new_status; updated.last_verified = nowUtc(); }
      atomicAppend(path, updated, store.recordsByPath.get(path));
      return { status: 'ok', fact_id };
    });
  }
  function memory_history(args) {
    argumentsFor(args, ['fact_id']); textField(args.fact_id, 'fact_id', true);
    const found = memory_get(args);
    return found.status === 'ok' ? { status: 'ok', fact_id: args.fact_id, history: found.fact.history } : { status: 'not_found' };
  }
  function environment_check(args = {}) {
    argumentsFor(args, []);
    return { status: 'ok', machine_id: machineId(), hostname: process.env.COMPUTERNAME || 'unknown', os: process.platform, arch: process.arch };
  }
  function model_profile(args) {
    argumentsFor(args, ['model_key']); textField(args.model_key, 'model_key', true);
    const model = readModelFile('assets.jsonl').find(record => _isPlainObject(record) && record.model_key === args.model_key);
    return model ? { status: 'ok', model } : { status: 'not_found', model_key: args.model_key };
  }
  function memory_sync(args = {}) {
    argumentsFor(args, []);
    return { status: 'ok', command: 'scripts\\sync.ps1' }; // Inert: never execute.
  }
  function memory_status(args = {}) {
    argumentsFor(args, []);
    const store = catalog(true);
    for (const id of store.byId.keys()) current(store, id); // Report conflicts, not a misleading count.
    return { status: 'ok', machine_id: machineId(), facts_count: store.byId.size,
      models_count: readModelFile('assets.jsonl').length, data_dir: dataDir };
  }
  return Object.freeze({ memory_search, memory_get, memory_record, memory_update, memory_history,
    environment_check, model_profile, memory_sync, memory_status });
}

function binary64Compare(a, b) {
  if (Number.isNaN(a) || Number.isNaN(b)) return { status: 'ERROR_NAN', message: 'NaN comparison not supported' };
  if (!Number.isFinite(a) || !Number.isFinite(b)) return { status: 'ERROR_OVERFLOW', message: 'Value exceeds binary64 range' };
  return { status: a < b ? 'LESS' : a > b ? 'GREATER' : 'EQUAL' };
}

const TOOLS = createTools();
const { memory_record, memory_get, memory_update } = TOOLS;
function handleRequest(req, tools = TOOLS) {
  const [method, args] = _resolveRequestParams(req);
  if (args === _INVALID_PARAMS || typeof method !== 'string') return { error: INVALID_PARAMS };
  if (!Object.hasOwn(tools, method)) return { error: `unknown method: ${method}` };
  try { return { result: tools[method](args) }; }
  catch (e) { if (e instanceof InvalidParamsError) return { error: INVALID_PARAMS }; throw e; }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href && process.argv[2]) {
  const response = handleRequest({ method: process.argv[2], arguments: strictDecode(process.argv[3] || '{}') });
  console.log(JSON.stringify(response.result ?? response, null, 2));
  if (response.error) process.exitCode = 1;
}

export {
  handleRequest, TOOLS, createTools, readJsonl, scanJsonlFiles, trimString, binary64Compare,
  _isPlainObject, _resolveRequestParams, _INVALID_PARAMS, _reader, _writer, posix,
  NUMERIC_CONTRACT, RECORD_SCHEMA, INVALID_PARAMS, FILE_READ_ERROR, FILE_DECODE_ERROR, FILE_WRITE_ERROR, MEMORY_CONFLICT, WRITE_BUSY,
  memory_record, memory_get, memory_update, NumericContractError, FileReadError, FileDecodeError, FileWriteError, MemoryConflictError, MemoryBusyError,
};
