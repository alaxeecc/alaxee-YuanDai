/**
 * Local memory tools and CLI, not a complete MCP transport.
 * Storage roots are trusted process configuration, never tool arguments.
 * PI-0.1 keeps the legacy append format; see docs/verification/PI_0_1_STABILIZATION.md.
 */
import {
  readFileSync, readdirSync, lstatSync, openSync, closeSync,
  fstatSync, appendFileSync, constants,
} from 'node:fs';
import { join, resolve, relative, isAbsolute, posix, sep } from 'node:path';
import { pathToFileURL } from 'node:url';

const NUMERIC_CONTRACT = 'NUMERIC_CONTRACT';
const RECORD_SCHEMA = 'RECORD_SCHEMA';
const INVALID_PARAMS = 'INVALID_PARAMS';
const FILE_READ_ERROR = 'FILE_READ_ERROR';
const FILE_DECODE_ERROR = 'FILE_DECODE_ERROR';
const FILE_WRITE_ERROR = 'FILE_WRITE_ERROR';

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

function readText(path) {
  let bytes;
  try { bytes = _reader.readFileSync(path); }
  catch (e) {
    if (e instanceof FileReadError || e instanceof FileDecodeError) throw e;
    throw new FileReadError(`Cannot read ${path}: ${e.message}`, { cause: e });
  }
  try { return decoder.decode(bytes); }
  catch (e) { throw new FileDecodeError(`UTF-8 decode failed (${path}): ${e.message}`, { cause: e }); }
}

function readJsonl(path) {
  const content = trimString(readText(path));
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

function scanJsonlFiles(dir) {
  assertDirectory(dir);
  let entries;
  try { entries = _reader.readdirSync(dir, { withFileTypes: true }); }
  catch (e) { throw new FileReadError(`Cannot scan ${dir}: ${e.message}`, { cause: e }); }
  const files = [];
  for (const entry of entries.sort((a, b) => codepointCompare(a.name, b.name))) {
    if (entry.isSymbolicLink()) continue;
    if (entry.isDirectory()) {
      files.push(...scanJsonlFiles(join(dir, entry.name)).map(file => posix.join(entry.name, file)));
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

/** Trusted initialization seam. No runtime tool accepts dataDir or a path override. */
function createTools({ dataDir = DATA_DIR } = {}) {
  dataDir = resolve(dataDir);
  const memoryDir = join(dataDir, 'memory');
  const files = () => { assertDirectory(dataDir); return scanJsonlFiles(memoryDir); };
  function checkedFile(path, root, allowMissing = false) {
    const rel = relative(root, path);
    if (isAbsolute(rel) || rel === '..' || rel.startsWith(`..${sep}`)) {
      throw new FileReadError('Path outside configured storage');
    }
    assertDirectory(dataDir); assertDirectory(root);
    const parts = rel.split(sep);
    for (let i = 1; i < parts.length; i++) assertDirectory(join(root, ...parts.slice(0, i)));
    let stat;
    try { stat = lstatSync(path); }
    catch (e) {
      if (allowMissing && e.code === 'ENOENT') return;
      throw new FileReadError(`Cannot inspect ${path}: ${e.message}`, { cause: e });
    }
    if (stat.isSymbolicLink() || !stat.isFile()) throw new FileReadError(`Expected a regular non-symlink file: ${path}`);
  }
  const readMemory = (path) => { checkedFile(path, memoryDir); return readJsonl(path); };
  function appendRecord(path, record) {
    // Serialize and validate before opening a file (including the create case).
    jsonValue(record);
    const payload = JSON.stringify(record, null, 2) + '\n';
    strictDecode(payload);
    checkedFile(path, memoryDir, true);
    let fd;
    try {
      fd = openSync(path, constants.O_WRONLY | constants.O_APPEND | constants.O_CREAT | (constants.O_NOFOLLOW ?? 0), 0o600);
      const stat = fstatSync(fd);
      if (!stat.isFile() || stat.nlink !== 1) throw new Error('Refusing a special file or multiply linked file');
      appendFileSync(fd, payload, 'utf8');
    } catch (e) { throw new FileWriteError(`Cannot append ${path}: ${e.message}`, { cause: e }); }
    finally { if (fd !== undefined) closeSync(fd); }
  }
  function machineId() {
    const root = join(dataDir, 'machine'), path = join(root, 'machine_id.txt');
    try { lstatSync(path); }
    catch (e) { if (e.code === 'ENOENT') return 'unknown'; throw new FileReadError(e.message, { cause: e }); }
    checkedFile(path, root);
    return trimString(readText(path));
  }
  function readModelFile(name) {
    const root = join(dataDir, 'models'), path = join(root, name);
    checkedFile(path, root);
    return readJsonl(path);
  }
  function scan(factId, stage = false) {
    let duplicate = false, selected = null, firstError = null;
    for (const file of files()) {
      const path = join(memoryDir, file);
      try {
        for (const rec of readMemory(path)) {
          if (_isPlainObject(rec) && rec.fact_id === factId) {
            duplicate = true;
            // Preserve the legacy first-match policy for PI-0.2; never append
            // once per historical version. Finish every read before any write.
            if (stage && selected === null) {
              if (!Array.isArray(rec.history)) throw new RecordSchemaError('Matched record history must be an array');
              selected = { path, record: rec };
            }
          }
        }
      } catch (e) { firstError ??= { path, error: e }; }
    }
    if (firstError) {
      const { path, error } = firstError;
      const wrapped = new Error(`${error.code ?? FILE_READ_ERROR}: ${path}: ${error.message}`, { cause: error });
      wrapped.code = error.code ?? FILE_READ_ERROR;
      throw wrapped;
    }
    return { duplicate, selected };
  }

  function memory_search(arg) {
    let query = arg;
    if (_isPlainObject(arg)) {
      argumentsFor(arg, [], ['query', 'q']);
      query = Object.hasOwn(arg, 'query') ? arg.query : arg.q;
    }
    if (typeof query !== 'string') return { status: 'error', message: 'invalid query: expected string or { query }' };
    if (!trimString(query)) return { status: 'ok', count: 0, results: [] };
    const results = [];
    for (const file of files()) {
      for (const rec of readMemory(join(memoryDir, file))) {
        if (JSON.stringify(rec).toLowerCase().includes(query.toLowerCase())) results.push(rec);
      }
    }
    return { status: 'ok', count: results.length, results };
  }
  function memory_get(arg) {
    const fact_id = typeof arg === 'string' ? arg : argumentsFor(arg, ['fact_id']).fact_id;
    textField(fact_id, 'fact_id', true);
    for (const file of files()) {
      const rec = readMemory(join(memoryDir, file)).find(r => _isPlainObject(r) && r.fact_id === fact_id);
      if (rec) return { status: 'ok', fact: rec };
    }
    return { status: 'not_found', fact_id };
  }
  function memory_record(args) {
    argumentsFor(args, ['fact_id', 'entity_id', 'name', 'value'], ['applies_to', 'source', 'unit', 'current_status']);
    const { fact_id, entity_id, name, value, applies_to = '', source = 'inference', unit = '', current_status = 'pending' } = args;
    for (const [key, val] of Object.entries({ fact_id, entity_id, name })) textField(val, key, true);
    for (const [key, val] of Object.entries({ applies_to, source, unit, current_status })) textField(val, key);
    jsonValue(value);
    if (scan(fact_id).duplicate) return { status: 'duplicate', fact_id };
    appendRecord(join(memoryDir, 'facts.jsonl'), {
      fact_id, entity_id, machine_id: machineId(), name, value, unit, applies_to, current_status, source,
      first_recorded: nowUtc(), last_verified: nowUtc(), verification_result: null, history: [],
    });
    return { status: 'ok', fact_id };
  }
  function memory_update(args) {
    argumentsFor(args, ['fact_id', 'new_value'], ['new_status']);
    const { fact_id, new_value, new_status = '' } = args;
    textField(fact_id, 'fact_id', true); textField(new_status, 'new_status'); jsonValue(new_value);
    const { selected } = scan(fact_id, true);
    if (!selected) return { status: 'not_found', fact_id };
    const { path, record } = selected;
    const updated = { ...record, value: new_value, history: [...record.history, {
      old_value: record.value ?? null, new_value, timestamp: nowUtc(), source: 'memory_update',
    }] };
    if (new_status) { updated.current_status = new_status; updated.last_verified = nowUtc(); }
    appendRecord(path, updated);
    return { status: 'ok', fact_id };
  }
  function memory_history(args) {
    argumentsFor(args, ['fact_id']); textField(args.fact_id, 'fact_id', true);
    const found = memory_get(args);
    return found.status === 'ok'
      ? { status: 'ok', fact_id: args.fact_id, history: found.fact.history ?? [] }
      : { status: 'not_found' };
  }
  function environment_check(args = {}) {
    argumentsFor(args, []);
    return { status: 'ok', machine_id: machineId(), hostname: process.env.COMPUTERNAME || 'unknown', os: process.platform, arch: process.arch };
  }
  function model_profile(args) {
    argumentsFor(args, ['model_key']); textField(args.model_key, 'model_key', true);
    const model = readModelFile('assets.jsonl').find(r => _isPlainObject(r) && r.model_key === args.model_key);
    return model ? { status: 'ok', model } : { status: 'not_found', model_key: args.model_key };
  }
  function memory_sync(args = {}) {
    argumentsFor(args, []);
    // Inert compatibility response only. Never execute the historical script.
    return { status: 'ok', command: 'scripts\\sync.ps1' };
  }
  function memory_status(args = {}) {
    argumentsFor(args, []);
    return { status: 'ok', machine_id: machineId(), facts_count: readMemory(join(memoryDir, 'facts.jsonl')).length,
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
  _isPlainObject, _resolveRequestParams, _INVALID_PARAMS, _reader, posix,
  NUMERIC_CONTRACT, RECORD_SCHEMA, INVALID_PARAMS, FILE_READ_ERROR, FILE_DECODE_ERROR, FILE_WRITE_ERROR,
  memory_record, memory_get, memory_update, NumericContractError, FileReadError, FileDecodeError, FileWriteError,
};
