// Linux x64 非 root 使用临时 PostgreSQL 17（Unix socket），其他环境用内存 PGlite + 模拟 Supabase 的 auth.uid()、
// anon / authenticated / service_role 角色和 public 的默认授权，再按顺序应用 migrations/ 里的迁移。
// test.mjs（SQL 规则测试）和 shim.mjs（给远黛测试用的假 Supabase）共用。
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {spawn, spawnSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import pg from 'pg';

const here = path.dirname(fileURLToPath(import.meta.url));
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


export async function startDatabase() {
  // 原生环境不因缺包或启动失败静默降级；两条路径运行完全相同的迁移。
  if (process.platform !== 'linux' || process.arch !== 'x64' || process.getuid() === 0) {
    const {PGlite} = await import('@electric-sql/pglite');
    const db = new PGlite();
    await db.exec(STUB);
    for (const sql of MIGRATIONS) await db.exec(sql);
    return {db, stop: () => db.close()};
  }
  const pkgRoot = path.resolve(path.dirname(createRequire(import.meta.url).resolve('@embedded-postgres/linux-x64')), '..');
  const native = path.join(pkgRoot, 'native');
  for (const {source, target} of JSON.parse(fs.readFileSync(path.join(native, 'pg-symlinks.json'), 'utf8'))) {
    const dest = path.join(pkgRoot, target);
    if (!fs.existsSync(dest)) fs.symlinkSync(path.relative(path.dirname(dest), path.join(pkgRoot, source)), dest);
  }
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pi-cloud-'));
  const data = path.join(dir, 'data'), sock = path.join(dir, 'sock');
  fs.mkdirSync(sock);
  const env = {PATH: path.join(native, 'bin') + ':/usr/bin:/bin', LD_LIBRARY_PATH: path.join(native, 'lib'), LANG: 'C', LC_ALL: 'C', TZ: 'UTC'};
  const init = spawnSync(path.join(native, 'bin', 'initdb'), ['-D', data, '-U', 'postgres', '--auth=trust', '--encoding=UTF8', '--locale=C', '--no-instructions'], {env, encoding: 'utf8'});
  if (init.status !== 0) throw new Error('initdb 失败：' + init.stderr);
  const server = spawn(path.join(native, 'bin', 'postgres'), ['-D', data, '-k', sock, '-c', 'listen_addresses=', '-c', 'fsync=off'], {env, stdio: ['ignore', 'pipe', 'pipe']});
  await new Promise((resolve, reject) => {
    let log = '';
    const t = setTimeout(() => reject(new Error('postgres 没有启动：' + log)), 20000);
    const on = (b) => { log += b; if (log.includes('ready to accept connections')) { clearTimeout(t); resolve(); } };
    server.stdout.on('data', on); server.stderr.on('data', on);
  });
  const db = new pg.Client({host: sock, user: 'postgres', database: 'postgres'});
  await db.connect();
  await db.query(STUB);
  for (const sql of MIGRATIONS) await db.query(sql);
  async function stop() {
    await db.end().catch(() => {});
    server.kill('SIGTERM');
    await new Promise((r) => server.once('exit', r));
    fs.rmSync(dir, {recursive: true, force: true});
  }
  return {db, stop};
}
