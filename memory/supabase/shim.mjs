// 给远黛测试用的“假 Supabase”：真实的迁移 SQL 跑在临时 PostgreSQL 里，前面套一层模仿
// Supabase Auth（GoTrue）和 Data API（PostgREST）的 HTTP 接口。只监听 127.0.0.1，进程结束数据就没了。
//
//   node shim.mjs            → 第一行输出 {"port": 12345, "key": "sb_publishable_test"}
//
// 模仿的部分（远黛用到的）：
//   POST /auth/v1/signup                      注册（要邮件确认：不返回登录凭证）
//   POST /_test/confirm {email}               测试用：模拟“点了邮件里的确认链接”
//   POST /auth/v1/token?grant_type=password   登录
//   POST /auth/v1/token?grant_type=refresh_token  续期（refresh token 用一次就换新的，和 Supabase 默认一样）
//   POST /auth/v1/logout
//   POST /rest/v1/rpc/<函数名>                 以 anon / authenticated 身份调用 public 里的函数
//   POST /_test/expire                        测试用：让现有的 access token 全部过期
// 环境变量 SHIM_TOKEN_TTL：access token 有效秒数（默认 3600）；SHIM_DATA_API_OFF=1：模拟 Data API 没打开（PGRST002）。
import http from 'node:http';
import crypto from 'node:crypto';
import {startDatabase} from './pg.mjs';

const KEY = 'sb_publishable_test';
const TTL = Number(process.env.SHIM_TOKEN_TTL || 3600);
const {db, stop} = await startDatabase();
const users = new Map();     // email → {id, password, confirmed}
const access = new Map();    // token → {sub, exp}
const refresh = new Map();   // token → sub
let queue = Promise.resolve();   // 一个连接：请求排队执行

function send(res, status, body) {
  res.writeHead(status, {'content-type': 'application/json'});
  res.end(body === undefined ? '' : JSON.stringify(body));
}
function issue(user) {
  const at = 'at_' + crypto.randomBytes(16).toString('hex'), rt = 'rt_' + crypto.randomBytes(16).toString('hex');
  access.set(at, {sub: user.id, exp: Date.now() / 1000 + TTL});
  refresh.set(rt, user.id);
  return {access_token: at, token_type: 'bearer', expires_in: TTL, expires_at: Math.floor(Date.now() / 1000 + TTL),
    refresh_token: rt, user: {id: user.id, email: user.email, aud: 'authenticated', role: 'authenticated'}};
}
async function args(fn) {
  const r = await db.query(`SELECT p.proargnames AS names, array(SELECT format_type(t, NULL) FROM unnest(p.proargtypes) t) AS types
                              FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'public' AND p.proname = $1`, [fn]);
  return r.rows[0];
}
async function rpc(fn, body, sub) {
  const sig = /^[a-z_][a-z0-9_]*$/.test(fn) ? await args(fn) : null;
  if (!sig) return [404, {code: 'PGRST202', message: `Could not find the function public.${fn}`}];
  const names = sig.names || [], params = [];
  const call = names.map((n, i) => {
    const v = body[n];
    params.push(v === undefined || v === null ? null : (sig.types[i] === 'jsonb' ? JSON.stringify(v) : v));
    return `${n} => $${i + 1}::${sig.types[i]}`;
  });
  await db.query('BEGIN');
  try {
    await db.query(`SET LOCAL ROLE ${sub ? 'authenticated' : 'anon'}`);
    await db.query(`SELECT set_config('request.jwt.claims', $1, true)`, [JSON.stringify(sub ? {sub, role: 'authenticated'} : {role: 'anon'})]);
    const r = await db.query(`SELECT public.${fn}(${call.join(', ')}) AS v`, params);
    await db.query('COMMIT');
    return [200, r.rows[0].v];
  } catch (e) {
    await db.query('ROLLBACK');
    if (e.code === '42501') return [sub ? 403 : 401, {code: e.code, message: e.message, details: null, hint: null}];
    return [400, {code: e.code, message: e.message, details: null, hint: null}];
  }
}

async function handle(req, res, raw) {
  const url = new URL(req.url, 'http://x');
  let body = {};
  try { body = raw ? JSON.parse(raw) : {}; } catch { return send(res, 400, {message: 'bad json'}); }
  if (url.pathname.startsWith('/_test/')) {
    if (url.pathname === '/_test/confirm') { const u = users.get(body.email); if (u) u.confirmed = true; return send(res, 200, {ok: !!u}); }
    if (url.pathname === '/_test/expire') { for (const v of access.values()) v.exp = 0; return send(res, 200, {ok: true}); }
    return send(res, 404, {});
  }
  if (req.headers.apikey !== KEY) return send(res, 401, {message: 'Invalid API key'});
  if (url.pathname === '/auth/v1/signup') {
    if (users.has(body.email)) return send(res, 422, {code: 422, error_code: 'user_already_exists', msg: 'User already registered'});
    if (String(body.password || '').length < 6) return send(res, 422, {code: 422, error_code: 'weak_password', msg: 'Password should be at least 6 characters.'});
    const u = {id: crypto.randomUUID(), email: body.email, password: body.password, confirmed: false};
    users.set(u.email, u);
    await db.query('INSERT INTO auth.users (id, email) VALUES ($1, $2)', [u.id, u.email]);
    return send(res, 200, {id: u.id, email: u.email, confirmation_sent_at: new Date().toISOString(), redirect_to: url.searchParams.get('redirect_to')});
  }
  if (url.pathname === '/auth/v1/token') {
    const grant = url.searchParams.get('grant_type');
    if (grant === 'password') {
      const u = users.get(body.email);
      if (!u || u.password !== body.password) return send(res, 400, {code: 400, error_code: 'invalid_credentials', msg: 'Invalid login credentials'});
      if (!u.confirmed) return send(res, 400, {code: 400, error_code: 'email_not_confirmed', msg: 'Email not confirmed'});
      return send(res, 200, issue(u));
    }
    if (grant === 'refresh_token') {
      const sub = refresh.get(body.refresh_token);
      if (!sub) return send(res, 400, {code: 400, error_code: 'refresh_token_not_found', msg: 'Invalid Refresh Token: Refresh Token Not Found'});
      refresh.delete(body.refresh_token);
      return send(res, 200, issue([...users.values()].find((u) => u.id === sub)));
    }
    return send(res, 400, {msg: 'unsupported grant'});
  }
  const auth = String(req.headers.authorization || '').replace(/^Bearer\s+/i, '');
  const tok = auth && auth !== KEY ? access.get(auth) : null;
  if (auth && auth !== KEY && (!tok || tok.exp < Date.now() / 1000)) return send(res, 401, {code: 'PGRST301', message: 'JWT expired'});
  if (process.env.SHIM_DATA_API_OFF && url.pathname.startsWith('/rest/')) {   // 模拟 Data API 没打开
    return send(res, 503, {code: 'PGRST002', details: null, hint: null, message: 'Could not query the database for the schema cache. Retrying.'});
  }
  if (url.pathname === '/auth/v1/logout') { access.delete(auth); return send(res, 204); }
  const m = url.pathname.match(/^\/rest\/v1\/rpc\/([^/]+)$/);
  if (m && req.method === 'POST') { const [status, out] = await rpc(m[1], body, tok?.sub); return send(res, status, out); }
  return send(res, 404, {message: 'not found'});
}

const server = http.createServer((req, res) => {
  let raw = '';
  req.on('data', (c) => { raw += c; });
  req.on('end', () => { queue = queue.then(() => handle(req, res, raw)).catch((e) => send(res, 500, {message: String(e)})); });
});
server.listen(0, '127.0.0.1', () => console.log(JSON.stringify({port: server.address().port, key: KEY})));
const quit = async () => { server.close(); await stop(); process.exit(0); };
process.on('SIGTERM', quit); process.on('SIGINT', quit);
process.stdin.on('end', quit); process.stdin.resume();   // 父进程退出（stdin 关闭）时也跟着退出
