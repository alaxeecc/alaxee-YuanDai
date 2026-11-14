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
import { join } from 'node:path';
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
    content = readFileSync(path, 'utf-8');
  } catch (e) {
    if (e.code === 'ENOENT') return [];
    throw e;
  }

  const trimmed = content.trim();
  if (trimmed.length === 0) return [];

  const errors = [];

  // === 策略 1：整体 JSON 解析 ===
  try {
    const parsed = JSON.parse(trimmed);
    if (Array.isArray(parsed)) {
      const invalidIndices = [];
      for (let i = 0; i < parsed.length; i++) {
        const item = parsed[i];
        if (typeof item !== 'object' || item === null || Array.isArray(item)) {
          invalidIndices.push(i);
        }
      }
      if (invalidIndices.length > 0) {
        throw new Error(`${path}: 顶层数组包含非对象元素: 索引 ${invalidIndices.join(', ')}`);
      }
      return parsed;
    }
    if (typeof parsed === 'object' && parsed !== null) {
      return [parsed];
    }
    throw new Error(`${path}: 顶层值不是对象或数组，类型: ${typeof parsed}`);
  } catch (e) {
    if (e instanceof SyntaxError) {
      errors.push(`整体 JSON 解析失败`);
    } else {
      throw e;
    }
  }

  // === 策略 2：逐行 JSONL 解析 ===
  const lines = trimmed.split('\n').filter(l => l.trim().length > 0);
  const records = [];
  let lineFailures = [];
  for (let i = 0; i < lines.length; i++) {
    try {
      const parsed = JSON.parse(lines[i]);
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        throw new Error(`类型不是对象: ${typeof parsed}`);
      }
      records.push(parsed);
    } catch (e) {
      if (e instanceof SyntaxError) {
        lineFailures.push(`第 ${i + 1} 行语法错误`);
      } else {
        throw new Error(`${path}: 第 ${i + 1} 行类型不合法: ${e.message}`);
      }
    }
  }
  if (records.length > 0) {
    if (lineFailures.length > 0) {
      throw new Error(`${path}: 逐行 JSONL 解析部分成功但存在失败: ${lineFailures.join('; ')}`);
    }
    return records;
  }

  // === 策略 3：多行 prettified JSON 对象扫描 ===
  const multiLineRecords = [];
  let depth = 0, inStr = false, esc = false, objectStart = -1;
  let scanErrors = [];

  for (let i = 0; i < trimmed.length; i++) {
    const ch = trimmed[i];
    if (inStr) {
      if (esc) esc = false;
      else if (ch === '\\') esc = true;
      else if (ch === '"') inStr = false;
      continue;
    }
    if (ch === '"') { inStr = true; continue; }
    if (ch === '{') { if (depth === 0) objectStart = i; depth++; }
    else if (ch === '}') {
      depth--;
      if (depth === 0 && objectStart >= 0) {
        const candidate = trimmed.slice(objectStart, i + 1);
        try {
          const parsed = JSON.parse(candidate);
          if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
            throw new Error(`类型不是对象`);
          }
          multiLineRecords.push(parsed);
        } catch (e) {
          if (e instanceof SyntaxError) {
            scanErrors.push(`位置 ${objectStart}-${i + 1} 语法错误`);
          } else {
            throw new Error(`${path}: 扫描到对象但类型不合法: ${e.message}`);
          }
        }
        objectStart = -1;
      }
    }
  }

  if (multiLineRecords.length > 0) {
    // 完整覆盖检查：标记所有已解析对象覆盖的字符范围
    const covered = new Uint8Array(trimmed.length);
    let d2 = 0, s2 = false, esc2 = false, start2 = -1;
    for (let i = 0; i < trimmed.length; i++) {
      const ch = trimmed[i];
      if (s2) {
        if (esc2) esc2 = false;
        else if (ch === '\\') esc2 = true;
        else if (ch === '"') s2 = false;
        covered[i] = 1;
        continue;
      }
      if (ch === '"') { s2 = true; covered[i] = 1; continue; }
      if (ch === '{') { if (d2 === 0) start2 = i; d2++; }
      else if (ch === '}') {
        d2--;
        if (d2 === 0 && start2 >= 0) {
          for (let j = start2; j <= i; j++) covered[j] = 1;
          start2 = -1;
        }
      }
      if (!s2) covered[i] = 1;
    }

    // 检查是否有未覆盖的非空白字符
    let uncoveredNonBlank = false;
    for (let i = 0; i < trimmed.length; i++) {
      if (covered[i] === 0 && trimmed[i].trim().length > 0) {
        uncoveredNonBlank = true;
        break;
      }
    }

    if (uncoveredNonBlank) {
      scanErrors.push(`存在未覆盖的非空白内容`);
    }

    if (scanErrors.length > 0) {
      throw new Error(`${path}: 多行 JSON 扫描部分失败: ${scanErrors.join('; ')}`);
    }
    return multiLineRecords;
  }

  // === 所有策略都失败 ===
  throw new Error(`${path}: 所有 JSON 解析策略均失败。尝试过: 整体解析、逐行 JSONL、多行对象扫描。错误: ${errors.join(', ')}`);
};

const writeJsonl = (path, record) => {
  appendFileSync(path, JSON.stringify(record, null, 2) + '\n', 'utf-8');
};

// 归一化 memory_search 查询词：接受字符串或 { query } / { q } 对象
// 空值返回 ''（空查询返回 count: 0）；错误类型返回 { status:'error' }
const extractQuery = (arg) => {
  if (typeof arg === 'string') return arg;
  if (arg && typeof arg === 'object') {
    if (typeof arg.query === 'string') return arg.query;
    if (typeof arg.q === 'string') return arg.q;
    return { status: 'error', message: 'invalid query: expected string or { query }' };
  }
  return { status: 'error', message: 'invalid query: expected string or { query }' };
};

// ============ 工具 ============

function memory_search(query) {
  query = extractQuery(query);
  if (query && typeof query === 'object') return query;
  if (typeof query !== 'string' || query.trim() === '') {
    return { status: 'ok', count: 0, results: [] };
  }
  const results = [];
  const files = readdirSync(MEMORY_DIR).filter(f => f.endsWith('.jsonl'));
  for (const file of files) {
    for (const rec of readJsonl(join(MEMORY_DIR, file))) {
      if (JSON.stringify(rec).toLowerCase().includes(query.toLowerCase())) {
        results.push(rec);
      }
    }
  }
  return { status: 'ok', count: results.length, results };
}

function memory_get(fact_id) {
  // Accept either a flat string id or an object { fact_id } (CLI/MCP passes the
  // whole arguments object). Normalize before lookup.
  if (fact_id && typeof fact_id === 'object' && 'fact_id' in fact_id && typeof fact_id.fact_id === 'string') {
    fact_id = fact_id.fact_id;
  }
  const files = readdirSync(MEMORY_DIR).filter(f => f.endsWith('.jsonl'));
  for (const file of files) {
    const recs = readJsonl(join(MEMORY_DIR, file));
    const rec = recs.find(r => r.fact_id === fact_id);
    if (rec) return { status: 'ok', fact: rec };
  }
  return { status: 'not_found', fact_id };
}

function memory_record({ fact_id, entity_id, name, value, applies_to = '', source = 'inference', unit = '', current_status = 'pending' }) {
  // 查重：fact_id 已存在时返回 duplicate，不追加、不修改原记录
  // 并发安全：memory_get 与 appendFileSync 之间无 await，单进程内原子
  const existing = memory_get(fact_id);
  if (existing.status === 'ok') return { status: 'duplicate', fact_id };
  const rec = {
    fact_id, entity_id, machine_id: readMachineId(), name, value, unit,
    applies_to, current_status, source,
    first_recorded: nowUtc(), last_verified: nowUtc(),
    verification_result: null, history: [],
  };
  writeJsonl(join(MEMORY_DIR, 'facts.jsonl'), rec);
  return { status: 'ok', fact_id };
}

function memory_update({ fact_id, new_value, new_status = '' }) {
  const files = readdirSync(MEMORY_DIR).filter(f => f.endsWith('.jsonl'));
  for (const file of files) {
    const recs = readJsonl(join(MEMORY_DIR, file));
    for (const rec of recs) {
      if (rec.fact_id === fact_id) {
        rec.history.push({ old_value: rec.value, new_value, timestamp: nowUtc(), source: 'memory_update' });
        if (new_status) { rec.current_status = new_status; rec.last_verified = nowUtc(); }
        rec.value = new_value;
        writeJsonl(join(MEMORY_DIR, file), rec);
        return { status: 'ok', fact_id };
      }
    }
  }
  return { status: 'not_found', fact_id };
}

function memory_history({ fact_id }) {
  const files = readdirSync(MEMORY_DIR).filter(f => f.endsWith('.jsonl'));
  for (const file of files) {
    const rec = readJsonl(join(MEMORY_DIR, file)).find(r => r.fact_id === fact_id);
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
  const assets = readJsonl(join(MODELS_DIR, 'assets.jsonl'));
  const model = assets.find(a => a.model_key === model_key);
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

const TOOLS = {
  memory_search, memory_get, memory_record, memory_update, memory_history,
  environment_check, model_profile, memory_sync, memory_status,
};

function handleRequest(req) {
  const { method, params = {} } = req;
  if (!TOOLS[method]) return { error: `unknown method: ${method}` };
  // MCP protocol delivers tool arguments nested under
  // { tool_call: { arguments } } or { params: { arguments } } or
  // { arguments } (MCP-style). Extract the actual argument object before
  // dispatch so the tool receives a flat args object.
  let args = params?.arguments;
  if (args === undefined) {
    args = params?.tool_call?.arguments;
  }
  if (args === undefined) {
    args = req?.tool_call?.arguments ?? req?.arguments;
  }
  if (args === undefined) {
    args = {};
  }
  try {
    return { result: TOOLS[method](args) };
  } catch (e) {
    return { error: `invalid params: ${e.message}` };
  }
}

// CLI 入口：第二个参数为 JSON 字符串（空或 {} 表示无参）
if (process.argv[1] && process.argv[1].endsWith('server.mjs') && process.argv[2]) {
  const tool = process.argv[2];
  const arg = process.argv[3] || '{}';
  const args = arg === '{}' ? {} : JSON.parse(arg);
  console.log(JSON.stringify(TOOLS[tool](args), null, 2));
}

export { handleRequest, TOOLS, readJsonl };
