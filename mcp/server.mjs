/**
 * Alaxee Personal Intelligence — 本地 MCP 服务 (Node.js)
 * 实现 9 个工具：
 *   memory_search, memory_get, memory_record, memory_update, memory_history,
 *   environment_check, model_profile, memory_sync, memory_status
 *
 * 安全边界：写操作只能触及个人知识库允许路径。
 */
import { readFileSync, appendFileSync } from 'node:fs';
import { readdirSync } from 'node:fs';
import { join, posix } from 'node:path';

// ============ TRIM STRING (A11) ============
const TRIM_CHARS = '\u0009\u000A\u000B\u000C\u000D\u0020\u00A0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200A\u2028\u2029\u202F\u205F\u3000\uFEFF';
const trimString = (s) => s.trim();

// ============ ERROR CODES (A7) ============
const NUMERIC_CONTRACT = 'NUMERIC_CONTRACT';
const RECORD_SCHEMA = 'RECORD_SCHEMA';
const INVALID_PARAMS = 'INVALID_PARAMS';
const FILE_READ_ERROR = 'FILE_READ_ERROR';
const FILE_DECODE_ERROR = 'FILE_DECODE_ERROR';

// ============ ERROR CLASSES (A7) ============

class NumericContractError extends Error {
  constructor(message) {
    super(message);
    this.name = 'NumericContractError';
  }
}

class FileDecodeError extends Error {
  constructor(message) {
    super(message);
    this.name = 'FileDecodeError';
  }
  static code = 'FILE_DECODE_ERROR';
}

class FileReadError extends Error {
  constructor(message) {
    super(message);
    this.name = 'FileReadError';
  }
  static code = 'FILE_READ_ERROR';
}

// ============ READER ABSTRACTION (for test mocking) ============

const _reader = {
  readFileSync,
  readdirSync,
};



// File read wrapper: read raw bytes, decode UTF-8 strictly (fatal mode).
// This matches Python's bytes.decode("utf-8") which is strict by default.
// readFileSync(path, 'utf-8') is NOT used because Node.js silently replaces
// invalid bytes with U+FFFD instead of throwing.
const _textDecoder = new TextDecoder('utf-8', { fatal: true });
const _readFileBuffer = (path) => {
  let raw;
  try {
    raw = _reader.readFileSync(path);
  } catch (e) {
    // Let FileDecodeError pass through (for test mocking compatibility)
    if (e instanceof FileDecodeError) {
      throw e;
    }
    // File-level errors: ENOENT, EACCES, EPERM, etc.
    throw new FileReadError(e.message);
  }
  // Strict UTF-8 decode — throws TypeError on invalid bytes (fatal mode set in constructor)
  try {
    return _textDecoder.decode(raw);
  } catch (e) {
    throw new FileDecodeError(`UTF-8 decode failed (${path}): ${e.message}`);
  }
};
// ============ PARAMETER ADAPTER (A33) ============
// 严格优先级：第一个存在的候选键优先。
// 候选键存在但值为 null、数组、非普通对象时立即无效。
const _NOT_FOUND = Symbol('NOT_FOUND');
const _INVALID_PARAMS = Symbol('INVALID_PARAMS');

const _extractArgsFromObj = (obj, key) => {
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return _NOT_FOUND;
  if (!Object.hasOwn(obj, key)) return _NOT_FOUND;
  const val = obj[key];
  if (val === null || val === undefined) return _INVALID_PARAMS;
  if (typeof val !== 'object' || Array.isArray(val)) return _INVALID_PARAMS;
  return val;
};

const _resolveRequestParams = (req) => {
  if (!req || typeof req !== 'object' || Array.isArray(req)) {
    return ['', {}];
  }
  const method = req?.method || '';
  // A33: 先验证 params 本身是否为普通对象，确保任何以 params 为根的候选路径都遵守此约束
  const params = Object.hasOwn(req, 'params') ? req.params : undefined;
  if (Object.hasOwn(req, 'params') && params !== undefined && !_isPlainObject(params)) {
    return [method, _INVALID_PARAMS];
  }
  let args = _extractArgsFromObj(params, 'arguments');
  if (args === _NOT_FOUND) {
    const tc = params && typeof params === 'object' && !Array.isArray(params) ? params?.tool_call : undefined;
    args = tc && typeof tc === 'object' && !Array.isArray(tc) ? _extractArgsFromObj(tc, 'arguments') : _NOT_FOUND;
  }
  if (args === _NOT_FOUND) {
    const tc = req?.tool_call;
    args = tc && typeof tc === 'object' && !Array.isArray(tc) ? _extractArgsFromObj(tc, 'arguments') : _NOT_FOUND;
  }
  if (args === _NOT_FOUND) {
    args = Object.hasOwn(req, 'arguments') ? req.arguments : _NOT_FOUND;
    // req.arguments 为 null/非对象时也视为无效
    if (args !== _NOT_FOUND && (args === null || typeof args !== 'object' || Array.isArray(args))) {
      args = _INVALID_PARAMS;
    }
  }
  // 扁平格式 fallback: 仅当所有候选都不存在时使用
  // 候选 params 本身：必须存在且为普通对象（null/数组/Date/Map 等已在前文拒绝）
  if (args === _NOT_FOUND) {
    if (!Object.hasOwn(req, 'params')) {
      args = {};
    } else {
      args = params;
    }
  }
  return [method, args];
};

// ============ OBJECT TYPE CHECK (A17) ============
const _isPlainObject = (obj) => obj !== null && typeof obj === 'object' && !Array.isArray(obj) && Object.getPrototypeOf(obj) === Object.prototype;

// ============ NUMERIC CONTRACT DETECTION ============
// 检测 NaN/Infinity/-Infinity 出现在合法 JSON 值位置（非字符串内部）
const NUMERIC_CONTRACT_RE = /(-)?\b(Infinity|NaN)\b/g;

/**
 * 检查文本中的 NaN/Infinity 是否出现在合法 JSON 值位置。
 * 与 Python json.JSONDecoder(parse_constant=...) 行为一致：
 *   - {"a": NaN} → 检测到 NaN 在值位置 → 返回 { found: true, value: 'NaN' }
 *   - [1 Infinity] → 语法错误，Infinity 前是值 token → 返回 { found: false }
 *   - {"msg": "NaN"} → NaN 在字符串内部 → 返回 { found: false }
 *   - broken NaN text → NaN 前是单词 token → 返回 { found: false }
 */
const _checkNumericContract = (text) => {
  const valueAfter = /[\s,}\]\)]/;

  NUMERIC_CONTRACT_RE.lastIndex = 0;
  let match;
  while ((match = NUMERIC_CONTRACT_RE.exec(text)) !== null) {
    const idx = match.index;

    // Check: match must NOT be inside a JSON string (preceded by unescaped quote)
    let quoteCount = 0;
    for (let i = 0; i < idx; i++) {
      if (text[i] === '\\' ) i++; // skip escaped char
      else if (text[i] === '"') quoteCount++;
    }
    if (quoteCount % 2 === 1) continue; // inside a string

    // Check leading context: valid JSON value positions
    // NaN/Infinity must follow: colon, comma, opening bracket, or string start
    // (with optional whitespace and optional minus sign in between)
    const wsEnd = idx; // position right before the match (possibly minus sign)
    let ctxStart = wsEnd;
    while (ctxStart > 0 && /\s/.test(text[ctxStart - 1])) {
      ctxStart--;
    }
    const ctxChar = ctxStart > 0 ? text[ctxStart - 1] : '';
    if (ctxChar !== ':' && ctxChar !== ',' && ctxChar !== '{' && ctxChar !== '[' && ctxChar !== '') continue;

    // Check trailing context: must be followed by valid JSON value terminator
    // OR be at end of string (standalone value)
    const afterPos = idx + match[0].length;
    if (afterPos < text.length && !valueAfter.test(text[afterPos])) continue;

    const sign = match[1] || '';
    return { found: true, value: sign + match[2] };
  }
  return { found: false };
};

const ROOT = import.meta.dirname;
const DATA_DIR = join(ROOT, '..', 'data');
const MEMORY_DIR = join(DATA_DIR, 'memory');
const MODELS_DIR = join(DATA_DIR, 'models');
const MACHINE_DIR = join(DATA_DIR, 'machine');
const nowUtc = () => new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
const readMachineId = () => {
  try {
    return readFileSync(join(MACHINE_DIR, 'machine_id.txt'), 'utf-8').trim();
  } catch { return 'unknown'; }
};

const readJsonl = (path) => {
  let content;
  try {
    content = _readFileBuffer(path).trim();
  } catch (e) {
    // Re-throw FileReadError and FileDecodeError immediately
    if (e instanceof FileReadError || e instanceof FileDecodeError) {
      throw e;
    }
    // File-level errors: ENOENT, EACCES, EPERM, etc. — 统一映射为 FileReadError
    if (e.code === 'ENOENT' || e.code === 'EACCES' || e.code === 'EPERM') {
      throw new FileReadError(`File not found or not accessible (${path}): ${e.message}`);
    }
    throw new FileReadError(e.message);
  }
  // 空文件：返回空数组，不抛错
  if (!content) {
    return [];
  }
  try {
    // 整体解析（对象或数组）
    const parsed = JSON.parse(content);
    return Array.isArray(parsed) ? parsed : [parsed];
  } catch (e) {
    if (e instanceof FileDecodeError) {
      throw e;
    }
    // 策略 1 失败后：先检查数值契约（避免普通语法错误被误报）
    const nc = _checkNumericContract(content);
    if (nc.found) {
      throw new NumericContractError(`Non-standard JSON constant: ${nc.value}`);
    }
    // 按行解析（单行 JSONL）
    try {
      const lines = content.split('\n').filter(l => l.trim());
      return lines.map(l => JSON.parse(l));
    } catch {
      // 策略 2 失败后：逐行检查数值契约
      const lines = content.split('\n').filter(l => l.trim());
      for (const l of lines) {
        const lnc = _checkNumericContract(l);
        if (lnc.found) {
          throw new NumericContractError(`Non-standard JSON constant: ${lnc.value}`);
        }
      }
      // 多行格式化 JSON 追加式文件：逐对象扫描解析（A15 恢复）
      const records = [];
      let depth = 0, inStr = false, esc = false, start = -1;
      for (let i = 0; i < content.length; i++) {
        const ch = content[i];
        if (inStr) {
          if (esc) esc = false;
          else if (ch === '\\') esc = true;
          else if (ch === '"') inStr = false;
          continue;
        }
        if (ch === '"') { inStr = true; continue; }
        if (ch === '{') { if (depth === 0) start = i; depth++; }
        else if (ch === '}') {
          depth--;
          if (depth === 0 && start >= 0) {
            try {
              const slice = content.slice(start, i + 1);
              const obj = JSON.parse(slice);
              if (typeof obj === 'object' && obj !== null && !Array.isArray(obj)) {
                records.push(obj);
              }
            } catch (parseErr) {
              // 检查切片中的数值契约（不匹配字符串内部或纯语法错误）
              const slice = content.slice(start, i + 1);
              const snc = _checkNumericContract(slice);
              if (snc.found) {
                throw new NumericContractError(`Non-standard JSON constant: ${snc.value}`);
              }
              // 否则跳过此对象（A15 恢复）
            }
            start = -1;
          }
        }
      }
      return records;
    }
  }
};

const writeJsonl = (path, record) => {
  appendFileSync(path, JSON.stringify(record, null, 2) + '\n', 'utf-8');
};

// ============ RECURSIVE JSONL SCANNER (A19) ============
// 真正递归遍历所有层级目录，不跳过以 . 开头的目录，不跟随符号链接
const scanJsonlFiles = (dir) => {
  const results = [];
  const entries = _reader.readdirSync(dir, { withFileTypes: true });
  entries.sort((a, b) => a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
  for (const entry of entries) {
    const fullPath = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (!entry.isSymbolicLink()) {
        const subPaths = scanJsonlFiles(fullPath);
        for (const subPath of subPaths) {
          results.push(posix.join(entry.name, subPath));
        }
      }
    } else if (entry.isFile() && entry.name.endsWith('.jsonl')) {
      results.push(entry.name);
    }
  }
  return results.sort((a, b) => {
    const aCodepoints = Array.from(a, ch => ch.codePointAt(0));
    const bCodepoints = Array.from(b, ch => ch.codePointAt(0));
    const len = Math.min(aCodepoints.length, bCodepoints.length);
    for (let i = 0; i < len; i++) {
      if (aCodepoints[i] < bCodepoints[i]) return -1;
      if (aCodepoints[i] > bCodepoints[i]) return 1;
    }
    return aCodepoints.length - bCodepoints.length;
  });
};

// 归一化 memory_search 查询词：接受字符串或 { query } / { q } 对象
// 精确字段存在检查：使用 Object.hasOwn 检查键是否存在，而非值真值性（A33）
const extractQuery = (arg) => {
  if (typeof arg === 'string') return arg;
  if (arg && typeof arg === 'object' && !Array.isArray(arg)) {
    if (Object.hasOwn(arg, 'query') && typeof arg.query === 'string') return arg.query;
    if (Object.hasOwn(arg, 'q') && typeof arg.q === 'string') return arg.q;
    return { status: 'error', message: 'invalid query: expected string or { query }' };
  }
  return { status: 'error', message: 'invalid query: expected string or { query }' };
};

// ============ 工具 ============

function memory_search(query) {
  query = extractQuery(query);
  if (query && typeof query === 'object') return query;
  if (typeof query !== 'string' || !trimString(query)) {
    return { status: 'ok', count: 0, results: [] };
  }
  const results = [];
  const files = scanJsonlFiles(MEMORY_DIR);
  for (const file of files) {
    for (const rec of readJsonl(join(MEMORY_DIR, file))) {
      if (JSON.stringify(rec).toLowerCase().includes(query.toLowerCase())) {
        results.push(rec);
      }
    }
  }
  return { status: 'ok', count: results.length, results };
}

function memory_get(fact_id, __extra_mem_dir) {
  // Accept either a flat string id or an object { fact_id } (CLI/MCP passes the
  // whole arguments object). Normalize before lookup. (A17 对象类型检查)
  if (fact_id && typeof fact_id === 'object' && 'fact_id' in fact_id && typeof fact_id.fact_id === 'string') {
    fact_id = fact_id.fact_id;
  }
  if (typeof fact_id !== 'string') return { status: 'not_found', fact_id };
  const targetDir = __extra_mem_dir || MEMORY_DIR;
  const files = scanJsonlFiles(targetDir);
  for (const file of files) {
    const recs = readJsonl(join(targetDir, file));
    const rec = recs.find(r => _isPlainObject(r) && r.fact_id === fact_id);
    if (rec) return { status: 'ok', fact: rec };
  }
  return { status: 'not_found', fact_id };
}

function memory_record({ fact_id, entity_id, name, value, applies_to = '', source = 'inference', unit = '', current_status = 'pending', __extra_mem_dir }) {
  // A19 完整递归查重：扫描全部 .jsonl 文件，不提前返回
  // 使用 scanJsonlFiles 真正递归遍历所有层级目录
  const targetDir = __extra_mem_dir || MEMORY_DIR;
  const allFiles = scanJsonlFiles(targetDir);

  let foundDuplicate = false;
  let scanError = null;
  for (const filePath of allFiles) {
    const absPath = join(targetDir, filePath);
    let recs;
    try {
      recs = readJsonl(absPath);
    } catch (e) {
      // A19: 传播读取错误，不提前返回 duplicate（readJsonl 已统一包装为 FileReadError）
      if (e instanceof NumericContractError) {
        if (!scanError) scanError = `NUMERIC_CONTRACT: ${e.message}`;
        continue;
      }
      if (e instanceof FileDecodeError) {
        if (!scanError) scanError = `FILE_DECODE_ERROR: ${e.message}`;
        continue;
      }
      if (e instanceof FileReadError) {
        if (!scanError) scanError = `FILE_READ_ERROR: ${e.message}`;
        continue;
      }
      if (!scanError) scanError = `FILE_READ_ERROR: ${e.message}`;
      continue;
    }
    for (const rec of recs) {
      if (_isPlainObject(rec) && rec.fact_id === fact_id) {
        foundDuplicate = true;
        // 继续扫描其他文件，不提前返回
      }
    }
  }
  if (scanError) {
    throw new Error(scanError);
  }
  if (foundDuplicate) return { status: 'duplicate', fact_id };
  const rec = {
    fact_id, entity_id, machine_id: readMachineId(), name, value, unit,
    applies_to, current_status, source,
    first_recorded: nowUtc(), last_verified: nowUtc(),
    verification_result: null, history: [],
  };
  writeJsonl(join(targetDir, 'facts.jsonl'), rec);
  return { status: 'ok', fact_id };
}

function memory_update({ fact_id, new_value, new_status = '', __extra_mem_dir }) {
  // A17 对象类型检查，A19 全量扫描
  const targetDir = __extra_mem_dir || MEMORY_DIR;
  let found = false;
  let scanError = null;
  const files = scanJsonlFiles(targetDir);
  for (const file of files) {
    const absPath = join(targetDir, file);
    let recs;
    try {
      recs = readJsonl(absPath);
    } catch (e) {
      // A19: 传播读取错误，不提前中断（readJsonl 已统一包装为 FileReadError）
      if (e instanceof NumericContractError) {
        if (!scanError) scanError = `NUMERIC_CONTRACT: ${e.message}`;
        continue;
      }
      if (e instanceof FileDecodeError) {
        if (!scanError) scanError = `FILE_DECODE_ERROR: ${e.message}`;
        continue;
      }
      if (e instanceof FileReadError) {
        if (!scanError) scanError = `FILE_READ_ERROR: ${e.message}`;
        continue;
      }
      if (!scanError) scanError = `FILE_READ_ERROR: ${e.message}`;
      continue;
    }
    for (const rec of recs) {
      if (_isPlainObject(rec) && rec.fact_id === fact_id) {
        found = true;
        rec.history.push({ old_value: rec.value, new_value, timestamp: nowUtc(), source: 'memory_update' });
        if (new_status) { rec.current_status = new_status; rec.last_verified = nowUtc(); }
        rec.value = new_value;
        writeJsonl(absPath, rec);
      }
    }
    // A19: 全量扫描后返回，不提前中断
  }
  if (scanError) {
    throw new Error(scanError);
  }
  if (!found) return { status: 'not_found', fact_id };
  return { status: 'ok', fact_id };
}

function memory_history({ fact_id }) {
  // A17 对象类型检查
  const files = scanJsonlFiles(MEMORY_DIR);
  for (const file of files) {
    const rec = readJsonl(join(MEMORY_DIR, file)).find(r => _isPlainObject(r) && r.fact_id === fact_id);
    if (rec) return { status: 'ok', fact_id, history: rec.history || [] };
  }
  return { status: 'not_found' };
}

function environment_check() {
  return {
    status: 'ok',
    machine_id: readMachineId(),
    hostname: process.env.COMPUTERNAME || 'unknown',
    os: process.platform,
    arch: process.arch,
  };
}

function model_profile({ model_key }) {
  // A17 对象类型检查
  const assets = readJsonl(join(MODELS_DIR, 'assets.jsonl'));
  const model = assets.find(a => _isPlainObject(a) && a.model_key === model_key);
  return model ? { status: 'ok', model } : { status: 'not_found', model_key };
}

function memory_sync() {
  return { status: 'ok', command: 'scripts\\sync.ps1' };
}

function memory_status() {
  return {
    status: 'ok',
    machine_id: readMachineId(),
    facts_count: readJsonl(join(MEMORY_DIR, 'facts.jsonl')).length,
    models_count: readJsonl(join(MODELS_DIR, 'assets.jsonl')).length,
    data_dir: DATA_DIR,
  };
}

// ============ BINARY64 COMPARE (A8/A9/A44) ============
function binary64Compare(a, b) {
  // NaN check
  if (Number.isNaN(a) || Number.isNaN(b)) {
    return { status: 'ERROR_NAN', message: 'NaN comparison not supported' };
  }
  // 负零归一化 (A9)
  const normalize = (v) => v === 0 ? 0 : v;
  a = normalize(a);
  b = normalize(b);
  // 溢出检查 (A8)
  const MAX_BINARY64 = 1.7976931348623157e308;
  if (Math.abs(a) > MAX_BINARY64 || Math.abs(b) > MAX_BINARY64) {
    return { status: 'ERROR_OVERFLOW', message: 'Value exceeds binary64 range' };
  }
  if (a < b) return { status: 'LESS' };
  if (a > b) return { status: 'GREATER' };
  return { status: 'EQUAL' };
}

const TOOLS = {
  memory_search, memory_get, memory_record, memory_update, memory_history,
  environment_check, model_profile, memory_sync, memory_status,
};

function handleRequest(req) {
  // 使用参数适配器 (A33)
  const [method, args] = _resolveRequestParams(req);
  // A33 严格优先级：候选值为 null/非对象时返回错误
  if (args === _INVALID_PARAMS) return { error: INVALID_PARAMS };
  if (!TOOLS[method]) return { error: `unknown method: ${method}` };
  try {
    return { result: TOOLS[method](args) };
  } catch (e) {
    if (e instanceof TypeError) return { error: `invalid params: ${e.message}` };
    throw e;
  }
}

// CLI 入口：第二个参数为 JSON 字符串（空或 {} 表示无参）
if (process.argv[1] && process.argv[1].endsWith('server.mjs') && process.argv[2]) {
  const tool = process.argv[2];
  const arg = process.argv[3] || '{}';
  const args = arg === '{}' ? {} : JSON.parse(arg);
  console.log(JSON.stringify(TOOLS[tool](args), null, 2));
}

export { handleRequest, TOOLS, readJsonl, scanJsonlFiles, trimString, binary64Compare, _isPlainObject, _resolveRequestParams, NUMERIC_CONTRACT, RECORD_SCHEMA, INVALID_PARAMS, _INVALID_PARAMS, memory_record, memory_get, memory_update, NumericContractError, FileDecodeError, FileReadError, _reader, posix };




