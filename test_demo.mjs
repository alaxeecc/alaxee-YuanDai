// HTTP verification of the visible, example-only sandbox; no real data paths.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createDemoServer } from './demo/server.mjs';

async function running(t, options) {
  const { server, dispose } = createDemoServer(options);
  await new Promise(resolve => server.listen(0, '0.0.0.0', resolve));
  t.after(async () => { await new Promise(resolve => server.close(resolve)); dispose(); });
  const url = 'http://127.0.0.1:' + server.address().port;
  const request = async (path, { token, body, method, origin, headers = {} } = {}) => {
    const response = await fetch(url + path, {
      method: method ?? (body === undefined ? 'GET' : 'POST'),
      headers: { ...(token ? { 'X-Demo-Session': token } : {}), ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(origin ? { Origin: origin } : {}), ...headers },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    return { response, data: response.headers.get('content-type')?.includes('application/json') ? await response.json() : await response.text() };
  };
  const session = async () => {
    const result = await request('/api/session', { body: {} });
    assert.equal(result.response.status, 201);
    return result.data;
  };
  return { url, request, session };
}

test('visible page identifies fake data, uses relative APIs and remains iframe-embeddable', async t => {
  const f = await running(t), { response, data } = await f.request('/');
  assert.equal(response.status, 200);
  assert.match(data, /改过的记忆，真的记住了/);
  assert.match(data, /不接收你的个人信息/);
  assert.match(data, /request\('\/api\/update'/);
  assert.doesNotMatch(data, /https?:\/\/(?:localhost|127\.0\.0\.1)/);
  assert.equal(response.headers.has('x-frame-options'), false);
  assert.doesNotMatch(response.headers.get('content-security-policy'), /frame-ancestors 'none'/);
});

test('real tools power update, readback, history and no-op behavior', async t => {
  const f = await running(t), initial = await f.session(), token = initial.session;
  assert.equal(initial.state.current, '请优先用中文回答。');
  const saved = await f.request('/api/update', { token, body: { choice: 'concise' } });
  assert.equal(saved.response.status, 200);
  assert.equal(saved.data.state.current, '请优先用中文，回答简洁一些。');
  assert.equal(saved.data.state.history.length, 1);
  assert.equal(saved.data.state.history[0].old_value, initial.state.current);
  assert.equal(saved.data.state.facts_count, 1);
  assert.equal(saved.data.state.snapshots_count, 2);
  const reread = await f.request('/api/state', { token });
  assert.deepEqual(reread.data, saved.data.state);
  const again = await f.request('/api/update', { token, body: { choice: 'concise' } });
  assert.equal(again.data.result.status, 'unchanged');
  assert.equal(again.data.state.snapshots_count, 2);
  assert.equal(again.data.state.history.length, 1);
});

test('sessions and reset cannot change another viewers example', async t => {
  const f = await running(t), a = await f.session(), b = await f.session();
  await f.request('/api/update', { token: a.session, body: { choice: 'conclusion' } });
  assert.equal((await f.request('/api/state', { token: b.session })).data.history.length, 0);
  const reset = await f.request('/api/reset', { token: a.session, body: {} });
  assert.notEqual(reset.data.session, a.session);
  assert.equal(reset.data.state.history.length, 0);
  assert.equal((await f.request('/api/state', { token: a.session })).response.status, 404);
  assert.equal((await f.request('/api/state', { token: b.session })).response.status, 200);
});

test('arbitrary text, paths and tool names are rejected, not saved', async t => {
  const f = await running(t), a = await f.session();
  for (const body of [{ value: 'not accepted' }, { choice: 'concise', dataDir: '/arbitrary' }, { choice: 'not-a-built-in-id' }, { method: 'memory_sync' }]) {
    assert.equal((await f.request('/api/update', { token: a.session, body })).response.status, 400);
  }
  assert.equal((await f.request('/api/session', { body: { dataDir: '/arbitrary' } })).response.status, 400);
  assert.equal((await f.request('/mcp/server.mjs')).response.status, 404);
  assert.equal((await f.request('/api/tool/memory_sync', { body: {} })).response.status, 404);
  const state = (await f.request('/api/state', { token: a.session })).data;
  assert.equal(state.history.length, 0);
  assert.equal(JSON.stringify(state).includes('data_dir'), false);
  assert.equal(JSON.stringify(state).includes('/tmp/'), false);
});

test('cross-origin and non-JSON writes are refused without changing state', async t => {
  const f = await running(t), a = await f.session();
  assert.equal((await f.request('/api/update', { token: a.session, body: { choice: 'concise' }, origin: 'https://unrelated.invalid' })).response.status, 403);
  assert.equal((await f.request('/api/update', { token: a.session, body: { choice: 'concise' }, headers: { 'Content-Type': 'text/plain' } })).response.status, 415);
  assert.equal((await f.request('/api/state', { token: a.session })).data.history.length, 0);
});

test('exact forwarded preview host/origin works, unrelated sandboxes do not', async t => {
  const f = await running(t);
  const result = await f.request('/api/session', {
    body: {}, origin: 'https://3000-example.e2b.app', headers: { 'X-Forwarded-Host': '3000-example.e2b.app' },
  });
  assert.equal(result.response.status, 201);
  assert.equal((await f.request('/api/session', {
    body: {}, origin: 'https://3000-other.e2b.app', headers: { 'X-Forwarded-Host': '3000-example.e2b.app' },
  })).response.status, 403);
});

test('wrong methods and invalid JSON shapes cannot mutate state', async t => {
  const f = await running(t), a = await f.session();
  assert.equal((await f.request('/api/state', { token: a.session, body: { choice: 'concise' } })).response.status, 405);
  assert.equal((await f.request('/api/update', { token: a.session })).response.status, 405);
  for (const body of [null, [], 'text', 1]) {
    assert.equal((await f.request('/api/update', { token: a.session, body })).response.status, 400);
  }
  assert.equal((await f.request('/api/state', { token: a.session })).data.history.length, 0);
});

test('restart still works after the previous synthetic session expired', async t => {
  const f = await running(t, { maxSessions: 1 }), old = await f.session(); await f.session();
  assert.equal((await f.request('/api/state', { token: old.session })).response.status, 404);
  const restarted = await f.request('/api/reset', { token: old.session, body: {} });
  assert.equal(restarted.response.status, 200);
  assert.equal(restarted.data.state.history.length, 0);
});

test('bounded sessions and updates do not create unbounded retained data', async t => {
  const f = await running(t, { maxSessions: 2, maxUpdates: 1 });
  const a = await f.session(); await f.session(); const c = await f.session();
  assert.equal((await f.request('/api/state', { token: a.session })).response.status, 404);
  assert.equal((await f.request('/api/update', { token: c.session, body: { choice: 'concise' } })).response.status, 200);
  assert.equal((await f.request('/api/update', { token: c.session, body: { choice: 'conclusion' } })).response.status, 429);
  assert.equal((await f.request('/api/state', { token: c.session })).data.history.length, 1);
});
