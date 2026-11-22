// Isolated, bounded functional verification. NOT a production Memory API.
// Accepts only built-in example IDs, never user text, tool names or storage paths.
import { createServer } from 'node:http';
import { randomUUID } from 'node:crypto';
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { pathToFileURL } from 'node:url';
import { createTools, readJsonl } from '../mcp/server.mjs';
import { inspectMemory } from '../mcp/inspect.mjs';
import { INSPECTION_EXAMPLES, runInspectionExample } from './inspection_examples.mjs';

export const DEMO_CHOICES = Object.freeze([
  { id: 'chinese', label: '优先使用中文', value: '请优先用中文回答。' },
  { id: 'concise', label: '中文，回答简洁一些', value: '请优先用中文，回答简洁一些。' },
  { id: 'conclusion', label: '中文，先给结论再解释', value: '请优先用中文，先给结论再解释。' },
]);
const FACT_ID = 'demo-preference';
const headers = {
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'",
};

export function createDemoServer({ maxSessions = 32, maxUpdates = 40 } = {}) {
  const root = mkdtempSync(join(tmpdir(), 'alaxee-example-only-'));
  const sessions = new Map();
  let disposed = false;
  function remove(id) {
    const session = sessions.get(id);
    if (session) { sessions.delete(id); rmSync(session.dir, { recursive: true, force: true }); }
  }
  function createSession() {
    if (sessions.size >= maxSessions) remove(sessions.keys().next().value);
    const id = randomUUID(), dir = join(root, id);
    for (const name of ['memory', 'models', 'machine']) mkdirSync(join(dir, name), { recursive: true });
    writeFileSync(join(dir, 'models/assets.jsonl'), '[]');
    writeFileSync(join(dir, 'machine/machine_id.txt'), 'synthetic-demo-machine');
    const tools = createTools({ dataDir: dir });
    tools.memory_record({ fact_id: FACT_ID, entity_id: 'synthetic-demo-user', name: '回答方式（内置示例）', value: DEMO_CHOICES[0].value, source: 'demo' });
    const session = { id, dir, tools, updates: 0, touched: Date.now() };
    sessions.set(id, session);
    return session;
  }
  function state(session) {
    return {
      demo: true, current: session.tools.memory_get(FACT_ID).fact.value,
      history: session.tools.memory_history({ fact_id: FACT_ID }).history,
      facts_count: session.tools.memory_status().facts_count,
      snapshots_count: readJsonl(join(session.dir, 'memory/facts.jsonl')).length,
      choices: DEMO_CHOICES, updates_remaining: maxUpdates - session.updates,
    };
  }
  function send(res, status, data) {
    res.writeHead(status, { ...headers, 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(data));
  }
  function sameOrigin(req) {
    if (!req.headers.origin) return true;
    try {
      const origin = new URL(req.headers.origin);
      // The preview proxy preserves Host or supplies X-Forwarded-Host. Accept
      // only that exact host, not every other user's e2b.app sandbox.
      const expected = String(req.headers['x-forwarded-host'] || req.headers.host).split(',')[0].trim();
      return ['http:', 'https:'].includes(origin.protocol) && origin.host === expected;
    } catch { return false; }
  }
  async function jsonBody(req) {
    if ((req.headers['content-type'] || '').split(';')[0] !== 'application/json') {
      const error = new Error('JSON required'); error.httpStatus = 415; throw error;
    }
    let size = 0;
    const chunks = [];
    for await (const chunk of req) {
      size += chunk.length;
      if (size > 2048) { const error = new Error('Request too large'); error.httpStatus = 413; throw error; }
      chunks.push(chunk);
    }
    const body = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
    if (!body || typeof body !== 'object' || Array.isArray(body)) {
      const error = new Error('Object required'); error.httpStatus = 400; throw error;
    }
    return body;
  }
  const server = createServer(async (req, res) => {
    try {
      const url = new URL(req.url, 'http://demo.invalid'), path = url.pathname;
      if (req.method === 'GET' && path === '/') {
        res.writeHead(200, { ...headers, 'Content-Type': 'text/html; charset=utf-8' });
        res.end(readFileSync(new URL('./index.html', import.meta.url))); return;
      }
      if (!sameOrigin(req)) { send(res, 403, { error: 'ORIGIN_NOT_ALLOWED' }); return; }
      if (req.method === 'POST' && path === '/api/session') {
        const body = await jsonBody(req);
        if (Object.keys(body).length) { send(res, 400, { error: 'BUILT_IN_EXAMPLES_ONLY' }); return; }
        const session = createSession();
        send(res, 201, { session: session.id, state: state(session) }); return;
      }
      if (!['/api/state', '/api/update', '/api/reset', '/api/check'].includes(path)) {
        send(res, 404, { error: 'NOT_FOUND' }); return;
      }
      if (req.method !== (['/api/state', '/api/check'].includes(path) ? 'GET' : 'POST')) {
        send(res, 405, { error: 'METHOD_NOT_ALLOWED' }); return;
      }
      const session = sessions.get(req.headers['x-demo-session']);
      if (path === '/api/reset') {
        const body = await jsonBody(req);
        if (Object.keys(body).length) { send(res, 400, { error: 'BUILT_IN_EXAMPLES_ONLY' }); return; }
        // Restart also works when an old example session has expired.
        if (session) remove(session.id);
        const next = createSession();
        send(res, 200, { session: next.id, state: state(next) }); return;
      }
      if (!session) { send(res, 404, { error: 'DEMO_SESSION_EXPIRED' }); return; }
      session.touched = Date.now();
      if (path === '/api/state') { send(res, 200, state(session)); return; }
      if (path === '/api/check') {
        const query = [...url.searchParams], example = url.searchParams.get('example') ?? 'current';
        if (query.length > 1 || (query.length && query[0][0] !== 'example') || !['current', ...INSPECTION_EXAMPLES].includes(example)) {
          send(res, 400, { error: 'BUILT_IN_EXAMPLES_ONLY' }); return;
        }
        const report = example === 'current' ? inspectMemory({ dataDir: session.dir }) : runInspectionExample(example);
        send(res, 200, { demo: true, example, report }); return;
      }
      const body = await jsonBody(req);
      const choice = DEMO_CHOICES.find(item => item.id === body.choice);
      if (Object.keys(body).length !== 1 || !choice) { send(res, 400, { error: 'BUILT_IN_EXAMPLES_ONLY' }); return; }
      if (session.updates >= maxUpdates) { send(res, 429, { error: 'RESET_DEMO_REQUIRED' }); return; }
      const result = session.tools.memory_update({ fact_id: FACT_ID, new_value: choice.value });
      if (result.status === 'ok') session.updates++;
      send(res, 200, { result, state: state(session) });
    } catch (error) {
      // No filesystem paths, stack traces or arbitrary submitted values in HTTP output.
      send(res, error.httpStatus ?? (error instanceof SyntaxError ? 400 : 500), { error: error.code || 'DEMO_REQUEST_FAILED' });
    }
  });
  server.requestTimeout = 10000;
  const cleanup = setInterval(() => {
    for (const [id, session] of sessions) if (Date.now() - session.touched > 30 * 60 * 1000) remove(id);
  }, 60000);
  cleanup.unref();
  const dispose = () => {
    if (disposed) return;
    disposed = true; clearInterval(cleanup); sessions.clear(); rmSync(root, { recursive: true, force: true });
  };
  server.once('close', dispose);
  return { server, dispose };
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const { server, dispose } = createDemoServer();
  const port = Number(process.env.PORT || 3000);
  server.listen(port, '0.0.0.0', () => console.log(`Example-only memory demo listening on 0.0.0.0:${port}; no real data or cloud connection.`));
  const stop = () => { server.close(() => { dispose(); process.exit(0); }); server.closeIdleConnections(); };
  process.once('SIGINT', stop); process.once('SIGTERM', stop);
}
