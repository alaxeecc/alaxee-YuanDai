// PI 云端 v1 迁移的本地测试：全新临时 PostgreSQL 17（只用 Unix socket，跑完删除）+ 模拟 Supabase 的
// auth.uid()、anon / authenticated / service_role 角色和 public 的默认授权。不连云端、不用真实数据。
//
//   cd memory/supabase && npm ci --ignore-scripts && node test.mjs
import assert from 'node:assert/strict';
import crypto from 'node:crypto';

const {startDatabase} = await import('./pg.mjs');
const A = crypto.randomUUID(), B = crypto.randomUUID();
let passed = 0, failed = 0;
async function test(name, fn) {
  try { await fn(); passed++; console.log('✓', name); }
  catch (e) { failed++; console.log('✗', name, '—', e.message); }
}

const pgdb = await startDatabase();
const db = pgdb.db;
try {
  await db.query(`INSERT INTO auth.users VALUES ('${A}', 'a@example.com'), ('${B}', 'b@example.com')`);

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
  await test('账号密码本：存、改密码（最新的为准）、不用了；重发不重复；别人读不了；不能删改', async () => {
    const save = (op, site, user, secret, removed = false) => call(A, 'pi_login_save', op, site, user, secret, '', removed);
    assert.equal((await save('l1', 'node.example/admin', '', 'pw-old')).status, 'applied');
    assert.equal((await save('l1', 'node.example/admin', '', 'pw-old')).status, 'exists');
    await save('l2', 'Node.Example/admin', '', 'pw-new');
    await save('l3', 'apify.com', 'a@example.com', 'x1');
    await save('l4', 'apify.com', 'a@example.com', '', true);
    const list = (await call(A, 'pi_login_list')).logins;
    assert.deepEqual(list.map((l) => [l.site, l.secret]), [['Node.Example/admin', 'pw-new']]);
    assert.equal((await save('bad op', 'x', '', 'y')).error, 'bad_op');
    assert.equal((await save('l5', '  ', '', 'y')).error, 'bad_fields');
    await assert.rejects(call(B, 'pi_login_list'), /pi_not_owner/);
    await assert.rejects(as('authenticated', A, 'SELECT count(*) FROM pi.logins'), /permission denied/);
    await assert.rejects(as('anon', null, 'SELECT public.pi_login_list()'), /permission denied/);
    await assert.rejects(db.query(`DELETE FROM pi.logins`), /pi_keep/);
    await assert.rejects(db.query(`UPDATE pi.logins SET secret='x'`), /pi_keep/);
  });
  await test('设置跟着账号走：存、同样的不算新版、旧版本号写不进（conflict）、force 能盖、上一份找得回；别人读不了；不能删', async () => {
    const put = (name, body, rev, force = false) => call(A, 'pi_settings_put', name, body, rev, 'PC-1', force);
    const r1 = await put('settings', 'model: a\n', 0);
    assert.equal(r1.status, 'applied'); assert.equal(r1.rev, 1);
    assert.equal(r1.sha, crypto.createHash('sha256').update('model: a\n').digest('hex'));
    assert.equal((await put('settings', 'model: a\n', 0)).status, 'same');
    assert.equal((await put('settings', 'model: b\n', 1)).rev, 2);
    const c = await put('settings', 'model: c\n', 1);                // 另一台还停在第 1 版
    assert.equal(c.status, 'conflict'); assert.equal(c.rev, 2);
    assert.equal((await put('settings', 'model: c\n', 1, true)).rev, 3);
    await put('env', 'YUANDAI_API_KEY=sk-1\n', 0);
    const list = (await call(A, 'pi_settings_list')).settings;
    assert.deepEqual(list.map((x) => [x.name, x.rev]), [['env', 1], ['settings', 3]]);
    assert.equal(list[0].body, undefined);                              // 列表不带内容
    const got = (await call(A, 'pi_settings_get', '{settings}', false)).settings;
    assert.deepEqual(got.map((x) => [x.name, x.body, x.device]), [['settings', 'model: c\n', 'PC-1']]);
    const prev = (await call(A, 'pi_settings_get', '{settings,env}', true)).settings;
    assert.deepEqual(prev.map((x) => [x.name, x.body]), [['settings', 'model: b\n']]);   // env 没有上一份
    assert.equal((await put('Bad Name', 'x', 0)).error, 'bad_name');
    await assert.rejects(call(B, 'pi_settings_list'), /pi_not_owner/);
    await assert.rejects(as('authenticated', A, 'SELECT count(*) FROM pi.settings'), /permission denied/);
    await assert.rejects(as('anon', null, 'SELECT public.pi_settings_list()'), /permission denied/);
    await assert.rejects(db.query(`DELETE FROM pi.settings`), /pi_keep/);
  });
  await test('清掉垃圾记忆（12-05）：只认 junk 理由；原文和经过一起删，留不含原文的记录；重发不报错；别的删除照样拒绝', async () => {
    await call(A, 'pi_apply', [add('pj1', 'j1', '用户说而而而起来吧那个', {source: 'agent_inferred', via: 'auto'}),
      {op_id: 'pj2', type: 'memory.negate', key: 'j1', at: 1763340400}]);
    const bad = (await call(A, 'pi_apply', [{op_id: 'pj3', type: 'memory.purge', key: 'm1', reason: '不想要了', at: 1763340500}])).receipts[0];
    assert.equal(bad.error, 'bad_reason');                               // 真的记忆不能随便清
    const r = (await call(A, 'pi_apply', [{op_id: 'pj4', type: 'memory.purge', key: 'j1', reason: 'junk:asr', at: 1763340500},
      {op_id: 'pj5', type: 'memory.purge', key: 'j1', reason: 'junk:asr', at: 1763340501},
      {op_id: 'pj6', type: 'memory.purge', key: 'nope', reason: 'junk:typo', at: 1763340501}])).receipts;
    assert.deepEqual(r.map((x) => x.error || x.status), ['applied', 'unchanged', 'unknown_memory']);
    const keys = (await call(A, 'pi_memory_list')).memories.map((m) => m.key);
    assert.ok(!keys.includes('j1') && keys.includes('m1'));
    assert.equal(Number((await db.query(`SELECT count(*) FROM pi.memory_events WHERE key='j1'`)).rows[0].count), 0);
    const p = (await db.query(`SELECT key, reason FROM pi.memory_purges`)).rows;
    assert.deepEqual(p.map((x) => [x.key, x.reason]), [['j1', 'junk:asr']]);
    // 函数外面照样删不了（普通身份连表都碰不到）
    await assert.rejects(db.query(`DELETE FROM pi.memories WHERE key='m1'`), /pi_keep/);
    await assert.rejects(db.query(`DELETE FROM pi.memory_events`), /pi_keep/);
    await assert.rejects(db.query(`UPDATE pi.memory_events SET reason='x'`), /pi_keep/);
    await assert.rejects(db.query(`DELETE FROM pi.memory_purges`), /pi_keep/);
    await assert.rejects(as('authenticated', A, 'SELECT count(*) FROM pi.memory_purges'), /permission denied/);
  });
} finally {
  await pgdb.stop();
}
console.log(`\n${passed} 项通过，${failed} 项失败`);
process.exit(failed ? 1 : 0);
