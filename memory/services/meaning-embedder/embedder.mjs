/**
 * Local, offline "meaning" embedder: text -> 512 numbers whose closeness reflects meaning (bge-small-zh-v1.5, int8, CPU).
 * Runs entirely on this device: no network, no API, no account, no fee. The model files are verified byte-for-byte against
 * model-manifest.json BEFORE use, and the verified bytes themselves are what get loaded (no check-then-reopen gap).
 * This module only turns text into numbers; it never decides what is relevant. That stays with the caller / model.
 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import './no-telemetry.mjs'; // FIRST: keeps the runtime's own telemetry off (see that file).
import ort from 'onnxruntime-node';
import { createBertTokenizer } from './tokenizer.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
export const MANIFEST = Object.freeze(JSON.parse(fs.readFileSync(path.join(here, 'model-manifest.json'), 'utf8')));
export const MODEL_ID = MANIFEST.model_id;
export const DIMS = MANIFEST.dims;
export const DEFAULT_MODEL_DIR = path.join(here, 'model');
export const TEXT_MAX_CHARS = 2000;

class EmbedderError extends Error { constructor(code) { super(code); this.code = code; } }

function readVerified(dir, rel) {
  const spec = MANIFEST.files[rel], p = path.join(dir, rel);
  const st = fs.lstatSync(p, { throwIfNoEntry: false });
  if (!st) throw new EmbedderError('MODEL_MISSING');
  if (!st.isFile()) throw new EmbedderError('MODEL_INTEGRITY');
  const b = fs.readFileSync(p);
  if (b.length !== spec.bytes || createHash('sha256').update(b).digest('hex') !== spec.sha256) throw new EmbedderError('MODEL_INTEGRITY');
  return b;
}

/** The words of a memory that carry its meaning: title, then every string inside the payload. */
export function textOfMemory(record) {
  const parts = [];
  const walk = v => { if (typeof v === 'string') parts.push(v); else if (Array.isArray(v)) v.forEach(walk); else if (v && typeof v === 'object') Object.values(v).forEach(walk); };
  if (typeof record?.title === 'string') parts.push(record.title);
  walk(record?.payload);
  return parts.join('；').slice(0, TEXT_MAX_CHARS);
}

export async function createEmbedder({ modelDir = DEFAULT_MODEL_DIR, threads = 1 } = {}) {
  const model = readVerified(modelDir, 'onnx/model_quantized.onnx');
  const tokenizer = createBertTokenizer(readVerified(modelDir, 'vocab.txt').toString('utf8'), { maxTokens: MANIFEST.max_tokens });
  const session = await ort.InferenceSession.create(model, { executionProviders: ['cpu'], intraOpNumThreads: threads,
    interOpNumThreads: 1, graphOptimizationLevel: 'all', enableCpuMemArena: false });
  if (!session.outputNames.includes('last_hidden_state')) throw new EmbedderError('MODEL_INTEGRITY');
  let queue = Promise.resolve(), closed = false;
  async function run(text) {
    const ids = tokenizer.encode(text), n = ids.length;
    const tensor = values => new ort.Tensor('int64', BigInt64Array.from(values, BigInt), [1, n]);
    const feeds = { input_ids: tensor(ids), attention_mask: tensor(ids.map(() => 1)) };
    if (session.inputNames.includes('token_type_ids')) feeds.token_type_ids = tensor(ids.map(() => 0));
    const out = (await session.run(feeds)).last_hidden_state;
    if (out.dims.length !== 3 || out.dims[2] !== DIMS) throw new EmbedderError('MODEL_INTEGRITY');
    const cls = out.data.subarray(0, DIMS); // bge: [CLS] pooling, then L2 normalisation.
    const norm = Math.hypot(...cls);
    if (!Number.isFinite(norm) || norm === 0) throw new EmbedderError('EMBEDDING_FAILED');
    return Object.freeze(Array.from(cls, x => Math.round((x / norm) * 1e6) / 1e6));
  }
  /** One text -> frozen array of DIMS numbers (unit length, 6 decimals). Calls are serialised. */
  function embed(text) {
    if (closed) return Promise.reject(new EmbedderError('EMBEDDER_CLOSED'));
    if (typeof text !== 'string' || !/\S/u.test(text) || text.length > TEXT_MAX_CHARS) return Promise.reject(new EmbedderError('TEXT_INVALID'));
    const job = queue.then(() => run(text));
    queue = job.catch(() => {});
    return job;
  }
  async function close() { if (closed) return; closed = true; await queue; await session.release(); }
  return Object.freeze({ model_id: MODEL_ID, dims: DIMS, embed, close, tokenizer });
}

/** Cosine similarity of two unit vectors (a plain dot product). For callers/tests; the database computes its own. */
export const similarity = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0);
