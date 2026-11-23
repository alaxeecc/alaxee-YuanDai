// PI 云端 v1 迁移的本地测试：全新临时 PostgreSQL 17（只用 Unix socket，跑完删除）+ 模拟 Supabase 的
// auth.uid()、anon / authenticated / service_role 角色和 public 的默认授权。不连云端、不用真实数据。
//
//   cd memory/supabase && npm ci --ignore-scripts && node test.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import {spawn, spawnSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import pg from 'pg';

const here = path.dirname(fileURLToPath(import.meta.url));
const pkgRoot = path.resolve(path.dirname(createRequire(import.meta.url).resolve('@embedded-postgres/linux-x64')), '..');
const native = path.join(pkgRoot, 'native');
for (const {source, target} of JSON.parse(fs.readFileSync(path.join(native, 'pg-symlinks.json'), 'utf8'))) {
  const dest = path.join(pkgRoot, target);
  if (!fs.existsSync(dest)) fs.symlinkSync(path.relative(path.dirname(dest), path.join(pkgRoot, source)), dest);
}
const MIGRATIONS = fs.readdirSync(path.join(here, 'migrations')).filter((f) => f.endsWith('.sql')).sort()
  .map((f) => fs.readFileSync(path.join(here, 'migrations', f), 'utf8'));

const STUB = `
CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE ROLE service_role NOLOGIN BYPASSRLS;
CREATE SCHEMA auth;
CREATE TABLE auth.users (id uuid PRIMARY KEY, email text);
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
  SELECT COALESCE(NULLIF(current_setting('request.jwt.claim.sub', true), ''),
                  (NULLIF(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub'))::uuid $$;
GRANT USAGE ON SCHEMA auth TO anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION auth.uid() TO PUBLIC;
GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
-- 和 Supabase 一样：public 里新建的函数、表默认授权给三个 API 角色
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated, service_role;
`;

const A = crypto.randomUUID(), B = crypto.randomUUID();
let passed = 0, failed = 0;
async function test(name, fn) {
  try { await fn(); passed++; console.log('✓', name); }
  catch (e) { failed++; console.log('✗', name, '—', e.message); }
}

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pi-cloud-'));
const data = path.join(dir, 'data'), sock = path.join(dir, 'sock');
fs.mkdirSync(sock);
const env = {PATH: path.join(native, 'bin') + ':/usr/bin:/bin', LD_LIBRARY_PATH: path.join(native, 'lib'), LANG: 'C', LC_ALL: 'C', TZ: 'UTC'};
const init = spawnSync(path.join(native, 'bin', 'initdb'), ['-D', data, '-U', 'postgres', '--auth=trust', '--encoding=UTF8', '--locale=C', '--no-instructions'], {env, encoding: 'utf8'});
assert.equal(init.status, 0, init.stderr);
const server = spawn(path.join(native, 'bin', 'postgres'), ['-D', data, '-k', sock, '-c', 'listen_addresses=', '-c', 'fsync=off'], {env, stdio: ['ignore', 'pipe', 'pipe']});
await new Promise((resolve, reject) => {
  let log = '';
  const t = setTimeout(() => reject(new Error('postgres 没有启动：' + log)), 20000);
  const on = (b) => { log += b; if (log.includes('ready to accept connections')) { clearTimeout(t); resolve(); } };
  server.stdout.on('data', on); server.stderr.on('data', on);
});

const db = new pg.Client({host: sock, user: 'postgres', database: 'postgres'});
await db.connect();
try {
  await db.query(STUB);
  await db.query(`INSERT INTO auth.users VALUES ('${A}', 'a@example.com'), ('${B}', 'b@example.com')`);
  for (const sql of MIGRATIONS) await db.query(sql);

  // 以某个身份调用（和 PostgREST 一样：SET ROLE + request.jwt.claims，一次一个事务）
  async function as(role, sub, sql, params = []) {
    await db.query('BEGIN');
    try {
      await db.query(`SET LOCAL ROLE ${role}`);
      await db.query(`SELECT set_config('request.jwt.claims', $1, true)`, [JSON.stringify(sub ? {sub, role} : {role})]);
      const r = await db.query(sql, params);
      await db.query('COMMIT');
      return r.rows[0] ? Object.values(r.rows[0])[0] : undefined;
    } catch (e) { await db.query('ROLLBACK'); throw e; }
  }
  const call = (sub, fn, ...args) => as('authenticated', sub, `SELECT public.${fn}(${args.map((_, i) => '$' + (i + 1)).join(',')})`,
    args.map((a) => (a === null || typeof a !== 'object' ? a : JSON.stringify(a))));
  const add = (op_id, key, content, extra = {}) => ({op_id, type: 'memory.add', key, content, norm: content.replace(/[\s\p{P}]/gu, '').toLowerCase(),
    source: 'user_stated', kind: 'fact', via: 'manual', said_at: 1763340000, evidence: content, tags: [], ...extra});

  await test('匿名（anon）调用不了任何 pi_ 函数', async () => {
    await assert.rejects(as('anon', null, 'SELECT public.pi_whoami()'), /permission denied/);
    await assert.rejects(as('anon', null, `SELECT public.pi_apply('[]')`), /permission denied/);
  });
  await test('登录用户、service_role 都不能直接读写 pi 里的表', async () => {
    await assert.rejects(as('authenticated', A, 'SELECT count(*) FROM pi.memories'), /permission denied/);
    await assert.rejects(as('authenticated', A, 'SELECT count(*) FROM pi.owners'), /permission denied/);
    await assert.rejects(as('service_role', null, 'SELECT count(*) FROM pi.memories'), /permission denied/);
  });
  await test('没登录：whoami 说没登录，写操作被拒', async () => {
    const w = await call(null, 'pi_whoami');
    assert.equal(w.signed_in, false);
    await assert.rejects(call(null, 'pi_apply', []), /pi_not_signed_in/);
  });
  await test('第一个账号成为主人，第二个账号读写不了', async () => {
    assert.deepEqual(await call(A, 'pi_whoami'), {signed_in: true, claimed: false, owner: false, version: 'pi-cloud/1'});
    await assert.rejects(call(A, 'pi_memory_list'), /pi_not_owner/);
    assert.equal((await call(A, 'pi_claim')).claimed_now, true);
    assert.equal((await call(A, 'pi_claim')).claimed_now, false);
    await assert.rejects(call(B, 'pi_claim'), /pi_not_owner/);
    await assert.rejects(call(B, 'pi_memory_list'), /pi_not_owner/);
    await assert.rejects(call(B, 'pi_apply', [add('b1', 'mb', '偷偷写')]), /pi_not_owner/);
    assert.equal((await call(B, 'pi_whoami')).owner, false);
  });
  await test('记一条；重发同一个操作不会多出记录；同一 op_id 换了内容是冲突', async () => {
    const r1 = (await call(A, 'pi_apply', [add('op1', 'm1', '用户家的狗叫旺财')])).receipts[0];
    assert.equal(r1.status, 'applied');
    const r2 = (await call(A, 'pi_apply', [add('op1', 'm1', '用户家的狗叫旺财')])).receipts[0];
    assert.equal(r2.status, 'applied'); assert.equal(r2.replayed, true);
    const r3 = (await call(A, 'pi_apply', [add('op1', 'm1', '用户家的猫叫旺财')])).receipts[0];
    assert.equal(r3.status, 'conflict');
    const list = (await call(A, 'pi_memory_list')).memories;
    assert.equal(list.length, 1); assert.equal(list[0].content, '用户家的狗叫旺财'); assert.equal(list[0].said_at, 1763340000);
  });
  await test('一字不差的有效记忆不重复记；同一 key 不同内容被拒', async () => {
    const [a, b] = (await call(A, 'pi_apply', [add('op2', 'm2', '用户家的狗叫旺财！'), add('op3', 'm1', '别的内容')])).receipts;
    assert.equal(a.status, 'exists'); assert.equal(a.key, 'm1');
    assert.equal(b.status, 'rejected'); assert.equal(b.error, 'key_conflict');
  });
  await test('否定、再否定（不变）、撤回，经过都留着', async () => {
    const r = (await call(A, 'pi_apply', [
      {op_id: 'op4', type: 'memory.negate', key: 'm1', reason: '记错了', at: 1763340100},
      {op_id: 'op5', type: 'memory.negate', key: 'm1', at: 1763340101},
      {op_id: 'op6', type: 'memory.restore', key: 'm1', at: 1763340200},
      {op_id: 'op7', type: 'memory.negate', key: 'nope', at: 1763340200}])).receipts;
    assert.deepEqual(r.map((x) => x.status), ['applied', 'unchanged', 'applied', 'rejected']);
    assert.equal(r[3].error, 'unknown_memory');
    const m = (await call(A, 'pi_memory_list')).memories[0];
    assert.equal(m.status, 'active'); assert.equal(m.version, 3);
    assert.deepEqual(m.events.map((e) => [e.action, e.reason]), [['negated', '记错了'], ['restored', '']]);
  });
  await test('你否定过的猜测，她不能原样再猜；你自己说出来的可以记', async () => {
    await call(A, 'pi_apply', [add('op8', 'g1', '用户不爱早起', {source: 'agent_inferred', via: 'auto'}),
      {op_id: 'op9', type: 'memory.negate', key: 'g1', at: 1763340300}]);
    const [again, mine] = (await call(A, 'pi_apply', [add('op10', 'g2', '用户不爱早起。', {source: 'agent_inferred'}),
      add('op11', 'g3', '用户不爱早起', {source: 'user_stated'})])).receipts;
    assert.equal(again.status, 'rejected'); assert.equal(again.error, 'denied_guess');
    assert.equal(mine.status, 'applied');
  });
  await test('格式不对的操作单独被拒，不影响同一批的其他操作', async () => {
    const r = (await call(A, 'pi_apply', [{op_id: 'op12', type: 'memory.add', key: 'm9'}, {op_id: 'bad id!', type: 'memory.add'},
      add('op13', 'bad key!', 'x'), add('op14', 'm10', '用户喜欢咖啡不加糖', {source: 'robot'}),
      add('op15', 'm11', '用户喜欢咖啡不加糖'), {op_id: 'op16', type: 'memory.zap', key: 'm1'}])).receipts;
    assert.deepEqual(r.map((x) => x.error || x.status), ['bad_content', 'bad_op', 'bad_key', 'bad_fields', 'applied', 'unknown_type']);
    await assert.rejects(call(A, 'pi_apply', {not: 'array'}), /pi_bad_request/);
    await assert.rejects(call(A, 'pi_apply', Array.from({length: 201}, (_, i) => add('x' + i, 'x' + i, 'x' + i))), /pi_bad_request/);
  });
  await test('什么都不删：删除、清空、改写原文都被拒（数据库管理员也一样）', async () => {
    await assert.rejects(db.query(`DELETE FROM pi.memories WHERE key='m1'`), /pi_keep/);
    await assert.rejects(db.query(`TRUNCATE pi.memories CASCADE`), /pi_keep/);
    await assert.rejects(db.query(`UPDATE pi.memories SET content='改了' WHERE key='m1'`), /pi_keep/);
    await assert.rejects(db.query(`DELETE FROM pi.memory_events`), /pi_keep/);
    await assert.rejects(db.query(`DELETE FROM pi.owners`), /pi_keep/);
    await assert.rejects(db.query(`UPDATE pi.ops SET receipt='{}'`), /pi_keep/);
  });

  const ev = (seq, type, data = {}, task = 't20261117-1') => ({schema: 'yuandai.task_event/0.1', event_id: `${task}:${seq}`, task_id: task,
    session_id: 's1', seq, ts: 1763340000 + seq, type, actor: 'yuandai', data});
  const meta = {task_id: 't20261117-1', goal: '帮我读 a.txt', status: 'running', created: 1763340000};
  await test('任务：第一次没带概况被拒；带上后存入；重发不重复；同一事件内容变了是冲突', async () => {
    await assert.rejects(call(A, 'pi_task_append', 't20261117-1', null, [ev(1, 'task.started')]), /pi_unknown_task/);
    const r1 = await call(A, 'pi_task_append', 't20261117-1', meta, [ev(1, 'task.started', {goal: '帮我读 a.txt'}), ev(2, 'tool.called', {name: 'read_file'}), ev(3, 'tool.finished', {ok: false, result_preview: '错误：没有这个文件'})]);
    assert.deepEqual([r1.stored, r1.duplicate, r1.last_seq, r1.count], [3, 0, 3, 3]);
    const r2 = await call(A, 'pi_task_append', 't20261117-1', null, [ev(2, 'tool.called', {name: 'read_file'}), ev(3, 'tool.finished', {ok: false, result_preview: '错误：没有这个文件'})]);
    assert.deepEqual([r2.stored, r2.duplicate, r2.problems.length], [0, 2, 0]);
    const r3 = await call(A, 'pi_task_append', 't20261117-1', null, [ev(3, 'tool.finished', {ok: true})]);
    assert.equal(r3.problems[0].error, 'conflict');
    await assert.rejects(call(B, 'pi_task_append', 't20261117-1', meta, []), /pi_not_owner/);
  });
  await test('任务：时间线按顺序、如实列出缺的序号；失败的步骤也在', async () => {
    await call(A, 'pi_task_append', 't20261117-1', {...meta, status: 'completed', answer: 'a.txt 里写着你好'}, [ev(5, 'task.completed', {answer: 'a.txt 里写着你好'}), {...ev(6, 'x'), task_id: 'other'}]);
    const t = await call(A, 'pi_task_timeline', 't20261117-1');
    assert.deepEqual(t.events.map((e) => e.seq), [1, 2, 3, 5]);
    assert.deepEqual(t.missing, [4]);
    assert.equal(t.events[2].data.result_preview, '错误：没有这个文件');
    assert.equal(t.task.status, 'completed');
    await assert.rejects(call(A, 'pi_task_timeline', 'nope'), /pi_unknown_task/);
  });
  await test('任务：列表和按目标/回答查找', async () => {
    await call(A, 'pi_task_append', 't20261117-2', {task_id: 't20261117-2', goal: '订明天的会议室', status: 'failed', created: 1763349999}, []);
    const all = (await call(A, 'pi_task_list', 10, '')).tasks;
    assert.deepEqual(all.map((t) => t.task_id), ['t20261117-2', 't20261117-1']);
    assert.equal(all[1].events, 4);
    assert.deepEqual((await call(A, 'pi_task_list', 10, '你好')).tasks.map((t) => t.task_id), ['t20261117-1']);
    await assert.rejects(db.query(`DELETE FROM pi.task_events`), /pi_keep/);
    await assert.rejects(db.query(`UPDATE pi.task_events SET data='{}'`), /pi_keep/);
    await assert.rejects(db.query(`DELETE FROM pi.tasks`), /pi_keep/);
  });
  await test('数量统计', async () => {
    assert.deepEqual(await call(A, 'pi_stats'), {memories: 4, active: 3, tasks: 2, events: 4});
  });
} finally {
  await db.end();
  server.kill('SIGTERM');
  await new Promise((r) => server.once('exit', r));
  fs.rmSync(dir, {recursive: true, force: true});
}
console.log(`\n${passed} 项通过，${failed} 项失败`);
process.exit(failed ? 1 : 0);
