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
  try {
    const content = readFileSync(path, 'utf-8').trim();
    if (!content) return [];
    // 整体解析（对象或数组）
    const parsed = JSON.parse(content);
    return Array.isArray(parsed) ? parsed : [parsed];
  } catch {
    // 尝试按行解析（JSONL）
    try {
      const lines = content.split('\n').filter(l => l.trim());
      return lines.map(l => JSON.parse(l));
    } catch { return []; }
  }
};

const writeJsonl = (path, record) => {
  appendFileSync(path, JSON.stringify(record, null, 2) + '\n', 'utf-8');
};

// ============ 工具 ============

function memory_search(query) {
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
  const files = readdirSync(MEMORY_DIR).filter(f => f.endsWith('.jsonl'));
  for (const file of files) {
    const recs = readJsonl(join(MEMORY_DIR, file));
    const rec = recs.find(r => r.fact_id === fact_id);
    if (rec) return { status: 'ok', fact: rec };
  }
  return { status: 'not_found', fact_id };
}

function memory_record({ fact_id, entity_id, name, value, applies_to = '', source = 'inference', unit = '', current_status = 'pending' }) {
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
    data_dir: ROOT,
  };
}

const TOOLS = {
  memory_search, memory_get, memory_record, memory_update, memory_history,
  environment_check, model_profile, memory_sync, memory_status,
};

function handleRequest(req) {
  const { method, params = {} } = req;
  if (!TOOLS[method]) return { error: `unknown method: ${method}` };
  try {
    return { result: TOOLS[method](params) };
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

export { handleRequest, TOOLS };
