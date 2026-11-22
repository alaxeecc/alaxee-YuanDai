import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import {SignJWT,exportJWK,generateKeyPair} from 'jose';
import {startSyntheticCluster} from '../postgres/cluster.mjs';
import {contextA,contextB,withAdmin,expectSql} from '../postgres/fixtures.mjs';
import {validateRequest,validateResponse,validateExchange,manifest} from '../memory-api/validate.mjs';
import {audience,requestContextA2,requestContextB,bindVerified} from './fixtures.mjs';
import {createReadApi} from './read-api.mjs';
import {F,S,X,issuer,claims,requestContextA,install,reset,request,search,expectedA,visibleA,logicalState} from './read-api-fixtures.mjs';

let cluster,pool,keys,rogue,publicJWKS,api,leases=0;
const header={alg:'ES256',kid:'pi16-ephemeral-key',typ:'JWT'};
const events=c=>({on:c.on.bind(c),removeListener:c.removeListener.bind(c)});
const sign=(c=claims(),key=keys.privateKey,h=header)=>new SignJWT(c).setProtectedHeader(h).sign(key);
const makeApi=(options={})=>createReadApi({issuer,audience,publicJWKS,connect:async()=>{leases++;return pool.connect();},...options});
async function dispatch(r=request(),{boundary=api,c=claims(),authorization}={}){return boundary.dispatch(r,authorization??'Bearer '+await sign(c));}
function rejected(r,out,code){
  assert.deepEqual(out,{api_version:'0.1',request_id:r?.request_id??null,operation:r?.operation??null,status:'error',error:{code,retryable:code==='UNAVAILABLE'}});
  assert.equal(validateResponse(out).valid,true);if(r)assert.equal(validateExchange(r,out).valid,true);
}
function success(r,out){assert.equal(out.status,'ok');assert.equal(validateExchange(r,out).valid,true);return out.data;}
async function noBindings(){
  for(const table of ['pi14_fixture.bindings','pi15_control.bound_sessions'])assert.equal((await cluster.admin.query(`SELECT count(*)::integer AS n FROM ${table} WHERE session_login='pi15_gateway'`)).rows[0].n,0);
}
async function raw(fn){const c=await pool.connect();try{return await fn(c);}finally{try{await c.query('ROLLBACK');}finally{c.release();}}}
async function blocked(pid){
  for(let i=0;i<200;i++){
    const result=(await cluster.admin.query('SELECT cardinality(pg_blocking_pids($1)) AS n',[pid])).rows[0];
    if(result.n>0)return;await delay(10);
  }assert.fail('EXPECTED_REAL_DATABASE_LOCK_WAIT');
}
async function page(options={},extra={}){const r=search(options),out=await dispatch(r,extra);success(r,out);return out;}
async function allPages({boundary=api,limit=2}={}){
  const items=[],pages=[];let cursor=null;
  do{
    const r=search({limit,cursor,requestId:F.id(910+pages.length)}),out=await dispatch(r,{boundary});success(r,out);
    items.push(...out.data.items);pages.push(out);cursor=out.data.next_cursor;assert(pages.length<=20,'PAGINATION_DID_NOT_TERMINATE');
  }while(cursor!==null);
  return {items,pages};
}
async function updatePayload(rid,payload){await withAdmin(cluster,contextA,c=>c.query('UPDATE pi14_core.revisions SET payload=$1::jsonb WHERE record_id=$2',[JSON.stringify(payload),rid]));}
before(async()=>{
  assert.equal(process.env.PI14_SQL_CONTROL,undefined);
  cluster=await startSyntheticCluster();pool=await install(cluster);
  keys=await generateKeyPair('ES256');rogue=await generateKeyPair('ES256');
  publicJWKS={keys:[{...await exportJWK(keys.publicKey),kid:header.kid,alg:'ES256',use:'sig'}]};
  console.log('PI16_META '+JSON.stringify({engine:cluster.engine,...cluster.settings,jose:'6.2.17',contract:'0.1 get/search only',
    transport:'parsed in-process + owned Unix socket; no TCP',cursor:'32 random bytes; bounded per-instance in-memory handles; synthetic TTL',gateway_is_trusted:true}));
});
beforeEach(async()=>{await reset(cluster);leases=0;api=makeApi();});
after(async()=>{try{if(pool)await pool.end();}finally{if(cluster)await cluster.stop();}});

test('R01 new metadata and epoch roles retain FORCE RLS and least privilege', async()=>{
  const t=(await cluster.admin.query("SELECT relrowsecurity,relforcerowsecurity,pg_get_userbyid(relowner) AS owner FROM pg_class WHERE oid='pi16_core.revision_metadata'::regclass")).rows[0];
  assert(t.relrowsecurity&&t.relforcerowsecurity);assert.equal(t.owner,'pi14_owner');
  const role=(await cluster.admin.query("SELECT rolsuper,rolbypassrls,rolcanlogin FROM pg_roles WHERE rolname='pi16_epoch_writer'")).rows[0];
  assert.deepEqual(role,{rolsuper:false,rolbypassrls:false,rolcanlogin:false});
  const funcs=(await cluster.admin.query("SELECT p.proconfig,pg_get_userbyid(p.proowner) AS owner FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='pi16_entry'")).rows;
  assert.equal(funcs.length,3);for(const f of funcs){assert.equal(f.owner,'pi14_reader');assert.deepEqual(f.proconfig,['search_path=pg_catalog']);}
  assert.equal((await cluster.admin.query("SELECT count(*)::integer AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE n.nspname IN ('pi16_entry','pi16_private') AND a.grantee=0 AND a.privilege_type='EXECUTE'")).rows[0].n,0);
  assert.equal((await cluster.admin.query("SELECT has_table_privilege('pi15_gateway','pi16_core.revision_metadata','SELECT') AS allowed")).rows[0].allowed,false);
});

test('R02 signed get returns the complete stored API Record without invented metadata', async()=>{
  const r=request(),out=await dispatch(r);assert.deepEqual(success(r,out).item,expectedA());
  const epoch=(await cluster.admin.query('SELECT policy_epoch::text FROM pi14_core.principals WHERE owner_id=$1',[F.ownerA])).rows[0].policy_epoch;
  assert.equal(out.policy_version,Number(epoch));await noBindings();
});

test('R03 foreign Owner and missing IDs have the same correlated NOT_FOUND DTO', async()=>{
  for(const record of [F.itemB,F.other]){const r=request({record});rejected(r,await dispatch(r),'NOT_FOUND');}
  const b=request({context:requestContextB,record:F.itemB});assert.equal(success(b,await dispatch(b,{c:claims({subject:S.subjectB,session:S.sessionB})})).item.owner_id,F.ownerB);
  const a=request({context:requestContextB});rejected(a,await dispatch(a,{c:claims({subject:S.subjectB,session:S.sessionB})}),'NOT_FOUND');
});

test('R04 separate Actors of one Owner keep their registered scope and Grants', async()=>{
  const c=claims({session:S.sessionA2}),r=request({context:requestContextA2,record:F.itemBeta});
  assert.equal(success(r,await dispatch(r,{c})).item.record_id,F.itemBeta);
  const hidden=request({context:requestContextA2});rejected(hidden,await dispatch(hidden,{c}),'NOT_FOUND');
  const forbidden=request({context:requestContextA2});rejected(forbidden,await dispatch(forbidden),'FORBIDDEN');
});

test('R05 request authority smuggling is refused by the real contract before checkout', async()=>{
  const auth='Bearer '+await sign();
  for(const mutate of [r=>{r.owner_id=F.ownerB;},r=>{r.context.actor_id=F.actorB;},r=>{r.body.policy_version=1;},r=>{r.context.scope.grant='*';},r=>{r.authorization=auth;}]){
    const r=request();mutate(r);const count=leases;rejected(null,await api.dispatch(r,auth),'INVALID_REQUEST');assert.equal(leases,count);
  }
});

test('R06 malformed parsed values schema and budgets never acquire a database connection', async()=>{
  const cyclic=request();cyclic.body.self=cyclic;
  const accessor=request();Object.defineProperty(accessor.body,'record_id',{get(){throw new Error('MUST_NOT_EXECUTE_GETTER');},enumerable:true});
  for(const r of [null,{},cyclic,accessor,search({query:''}),search({limit:0}),search({query:'x'.repeat(513)}),search({cursor:'!'}),{...request(),api_version:'9.9'}]){
    const n=leases;rejected(null,await api.dispatch(r,'Bearer unused'),'INVALID_REQUEST');assert.equal(leases,n);
  }
});

test('R07 tampered and rogue signatures fail before database checkout at the new entry', async()=>{
  const token=await sign(),parts=token.split('.');parts[1]=Buffer.from(JSON.stringify(claims({subject:S.subjectB,session:S.sessionB}))).toString('base64url');
  for(const bad of [parts.join('.'),await sign(claims(),rogue.privateKey)]){
    const r=request(),n=leases;rejected(r,await api.dispatch(r,'Bearer '+bad),'UNAUTHENTICATED');assert.equal(leases,n);
  }
});

test('R08 issuer audience time headers and pinned public key configuration stay authoritative', async()=>{
  const original=globalThis.fetch;let fetched=0;globalThis.fetch=async()=>{fetched++;throw new Error('NO_REMOTE_JWKS');};
  try{
    const t=Math.floor(Date.now()/1000);
    for(const [c,h]of [[claims({iss:'https://rogue.synthetic.invalid'}),header],[claims({aud:[audience]}),header],[claims({exp:t-1}),header],
      [claims({nbf:t+60}),header],[claims(),{...header,jku:'https://rogue.synthetic.invalid/key'}]]){
      const r=request(),n=leases;rejected(r,await api.dispatch(r,'Bearer '+await sign(c,keys.privateKey,h)),'UNAUTHENTICATED');assert.equal(leases,n);
    }
    const r=request();for(const auth of [undefined,null,42,'Basic unused','Bearer a.b.c'])rejected(r,await api.dispatch(r,auth),'UNAUTHENTICATED');
    assert.equal(fetched,0);assert.equal(keys.privateKey.extractable,false);
    const source=structuredClone(publicJWKS),b=makeApi({publicJWKS:source});source.keys[0].kid='changed';success(r,await dispatch(r,{boundary:b}));
    assert.throws(()=>makeApi({publicJWKS:{keys:[{...publicJWKS.keys[0],d:'private-key-not-accepted'}]}}),e=>e.code==='ERR_ASSERTION');
  }finally{globalThis.fetch=original;}
});

test('R09 signed authority claims cannot replace the registered Owner Actor or destination', async()=>{
  const c=claims({owner_id:F.ownerB,actor_id:F.actorB,role:'admin',credential_epoch:99,grant:'*',destination_id:F.bLocal}),r=request();
  assert.equal(success(r,await dispatch(r,{c})).item.owner_id,F.ownerA);
  const hidden=request({record:F.itemB});rejected(hidden,await dispatch(hidden,{c}),'NOT_FOUND');
});

test('R10 default search returns only authorized active Records and honest empty results', async()=>{
  const out=await page({limit:100});assert.deepEqual(out.data.items.map(i=>i.record_id),visibleA);assert.equal(out.data.next_cursor,null);
  const r=search({query:'no matching synthetic title'}),empty=await dispatch(r);assert.deepEqual(success(r,empty),{items:[],next_cursor:null});
  assert(out.data.items.every(i=>i.owner_id===F.ownerA&&i.lifecycle_state==='active'));
});

test('R11 domain kind filters intersect and nonactive management requests are explicitly denied', async()=>{
  for(const [filter,ids]of [[{domains:['personal']},[X.personal]],[{kinds:['experience']},[X.experience]],[{domains:['personal'],kinds:['fact']},[]],
    [{domains:['engineering'],kinds:['fact'],states:['active']},[F.itemA,F.itemA2]]])assert.deepEqual((await page({filter,limit:100})).data.items.map(i=>i.record_id),ids);
  for(const states of [['candidate'],['active','deprecated']]){const r=search({filter:{states}});rejected(r,await dispatch(r),'FORBIDDEN');}
});

test('R12 query remains case sensitive codepoint literal data including SQL metacharacters', async()=>{
  for(const [query,ids]of [['Alpha',[F.itemA]],['alpha',[F.itemA2]],['%_',[F.itemA]],["' OR true; --",[]]])assert.deepEqual((await page({query,limit:100})).data.items.map(i=>i.record_id),ids);
});

test('R13 multiple pages have no gaps duplicates totals or exposed ID cursors', async()=>{
  const {items,pages}=await allPages();assert.deepEqual(items.map(i=>i.record_id),visibleA);assert.equal(pages.length,3);
  assert.equal(new Set(items.map(i=>i.revision_id)).size,items.length);
  for(const p of pages.slice(0,-1)){
    assert.deepEqual(Object.keys(p.data).sort(),['items','next_cursor']);const token=p.data.next_cursor;
    assert.match(token,/^[A-Za-z0-9_-]{43}$/);assert.equal(Buffer.from(token,'base64url').length,32);assert.equal(Buffer.from(token,'base64url').toString('base64url'),token);
  }assert.notEqual(pages[0].data.next_cursor,pages[1].data.next_cursor);
});

test('R14 unknown and tampered handles are STALE_CURSOR not offsets or empty successes', async()=>{
  const token=(await page()).data.next_cursor;
  for(const cursor of ['A'.repeat(43),token.slice(0,-1)+(token.at(-1)==='A'?'B':'A')]){const r=search({cursor});rejected(r,await dispatch(r),'STALE_CURSOR');}
});

test('R15 copying an A cursor to B fails even with identical Owner epoch numbers', async()=>{
  await cluster.admin.query('UPDATE pi14_core.principals b SET policy_epoch=a.policy_epoch,data_epoch=a.data_epoch FROM pi14_core.principals a WHERE a.owner_id=$1 AND b.owner_id=$2',[F.ownerA,F.ownerB]);
  const cursor=(await page()).data.next_cursor,r=search({cursor,context:requestContextB});
  rejected(r,await dispatch(r,{c:claims({subject:S.subjectB,session:S.sessionB})}),'STALE_CURSOR');
});

test('R16 same Owner does not let another Actor reuse an existing cursor', async()=>{
  const cursor=(await page()).data.next_cursor,r=search({cursor,context:requestContextA2});
  rejected(r,await dispatch(r,{c:claims({session:S.sessionA2})}),'STALE_CURSOR');
});

test('R17 a separately registered session of the same Actor cannot inherit a cursor', async()=>{
  const cursor=(await page()).data.next_cursor,r=search({cursor});
  rejected(r,await dispatch(r,{c:claims({session:X.sameActorSession})}),'STALE_CURSOR');
});

test('R18 query filter limit and complete context changes invalidate a cursor', async()=>{
  const cursor=(await page()).data.next_cursor;
  for(const options of [{query:'Read'},{filter:{domains:['engineering']}},{limit:3},{context:{...requestContextA,scope:{...requestContextA.scope,task_id:F.task}}}]){
    const r=search({cursor,...options});rejected(r,await dispatch(r),'STALE_CURSOR');
  }
});

test('R19 a related policy row update automatically invalidates the old page sequence', async()=>{
  const cursor=(await page()).data.next_cursor;
  await cluster.admin.query('UPDATE pi14_core.grants SET valid_from=valid_from WHERE grant_id=$1',[F.grantA]);
  const r=search({cursor});rejected(r,await dispatch(r),'STALE_CURSOR');success(search(),await dispatch(search()));
});

test('R20 related metadata and content updates automatically invalidate data epoch cursors', async()=>{
  const cursor=(await page()).data.next_cursor;
  await cluster.admin.query("UPDATE pi16_core.revision_metadata SET extensions='{}'::jsonb WHERE record_id=$1",[F.itemA]);
  await withAdmin(cluster,contextA,c=>c.query("UPDATE pi14_core.revisions SET title=title||' changed' WHERE record_id=$1",[F.itemA]));
  const r=search({cursor});rejected(r,await dispatch(r),'STALE_CURSOR');
});

test('R21 another Owner data and policy updates do not invalidate this Owner sequence', async()=>{
  const cursor=(await page()).data.next_cursor;
  await withAdmin(cluster,contextB,async c=>{
    await c.query('UPDATE pi14_core.grants SET valid_from=valid_from WHERE grant_id=$1',[F.grantB]);
    await c.query("UPDATE pi14_core.revisions SET title=title||' changed' WHERE record_id=$1",[F.itemB]);
  });
  const r=search({cursor});assert.deepEqual(success(r,await dispatch(r)).items.map(i=>i.record_id),visibleA.slice(2,4));
});

test('R22 expiry and process instance restart require restarting from the first page', async()=>{
  let time=1000;const boundary=makeApi({now:()=>time,cursorTtlMs:1000}),cursor=(await page({}, {boundary})).data.next_cursor,r=search({cursor});
  rejected(r,await dispatch(r,{boundary:makeApi()}),'STALE_CURSOR');time=2000;rejected(r,await dispatch(r,{boundary}),'STALE_CURSOR');
  success(search(),await dispatch(search(),{boundary}));
});

test('R23 bounded cursor capacity fails closed without evicting an active handle', async()=>{
  let time=1000;const boundary=makeApi({maxCursors:1,now:()=>time,cursorTtlMs:1000});
  const first=await page({limit:3},{boundary});const again=search({limit:3});rejected(again,await dispatch(again,{boundary}),'UNAVAILABLE');
  const next=search({limit:3,cursor:first.data.next_cursor});assert.deepEqual(success(next,await dispatch(next,{boundary})).items.map(i=>i.record_id),visibleA.slice(3));
  time=2000;success(again,await dispatch(again,{boundary}));await noBindings();
});

test('R24 revoked sessions deny still unexpired JWT get search and continuation', async()=>{
  const cursor=(await page()).data.next_cursor,c=claims();
  await cluster.admin.query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND subject=$2 AND session_id=$3",[issuer,S.subjectA,S.sessionA]);
  for(const r of [request(),search(),search({cursor})])rejected(r,await dispatch(r,{c}),'UNAUTHENTICATED');await noBindings();
});

test('R25 Actor epoch retirement Owner isolation and registered destination are current gates', async()=>{
  const r=request();
  await cluster.admin.query("UPDATE pi14_core.actors SET state='retired' WHERE actor_id=$1",[F.actorA]);rejected(r,await dispatch(r),'UNAUTHENTICATED');
  await cluster.admin.query("UPDATE pi14_core.actors SET state='active',credential_epoch=2 WHERE actor_id=$1",[F.actorA]);rejected(r,await dispatch(r),'UNAUTHENTICATED');
  await cluster.admin.query('UPDATE pi14_core.actors SET credential_epoch=1 WHERE actor_id=$1',[F.actorA]);
  const cursor=(await page()).data.next_cursor;
  await cluster.admin.query("UPDATE pi14_core.principals SET state='isolated' WHERE owner_id=$1",[F.ownerA]);rejected(r,await dispatch(r),'UNAUTHENTICATED');
  await cluster.admin.query("UPDATE pi14_core.principals SET state='active' WHERE owner_id=$1",[F.ownerA]);
  const stale=search({cursor});rejected(stale,await dispatch(stale),'STALE_CURSOR');
  const wrong=request({context:{...requestContextA,destination_id:F.cloud}});rejected(wrong,await dispatch(wrong),'FORBIDDEN');
  await cluster.admin.query("UPDATE pi14_core.contexts SET state='retired' WHERE context_id=$1",[F.deviceX]);rejected(r,await dispatch(r),'FORBIDDEN');
});

test('R26 Grant revocation expiration search permission and deny never become empty success', async()=>{
  const r=search();
  await cluster.admin.query("UPDATE pi14_core.grants SET actions=ARRAY['read'] WHERE grant_id=$1",[F.grantA]);rejected(r,await dispatch(r),'FORBIDDEN');success(request(),await dispatch());
  await cluster.admin.query("UPDATE pi14_core.grants SET actions=ARRAY['read','search'],valid_until='2001-01-01Z' WHERE grant_id=$1",[F.grantA]);rejected(r,await dispatch(r),'FORBIDDEN');
  await cluster.admin.query("UPDATE pi14_core.grants SET valid_until=NULL,state='revoked' WHERE grant_id=$1",[F.grantA]);rejected(r,await dispatch(r),'FORBIDDEN');
  await cluster.admin.query("UPDATE pi14_core.grants SET state='active' WHERE grant_id=$1",[F.grantA]);
  await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2",[F.extra,F.grantA]);
  rejected(r,await dispatch(r),'FORBIDDEN');
});

test('R27 missing stored metadata is INTEGRITY_ERROR rather than fabricated defaults or empty search', async()=>{
  await cluster.admin.query('DELETE FROM pi16_core.revision_metadata WHERE record_id=$1',[F.itemA]);
  for(const r of [request(),search()])rejected(r,await dispatch(r),'INTEGRITY_ERROR');
});

test('R28 unsupported Source and Evidence references fail closed without dropping or exposing IDs', async()=>{
  for(const column of ['source_refs','evidence_refs']){
    await cluster.admin.query(`UPDATE pi16_core.revision_metadata SET ${column}=$1::jsonb WHERE record_id=$2`,[JSON.stringify([{id:F.other,version:1}]),F.itemA]);
    for(const r of [request(),search()])rejected(r,await dispatch(r),'UNAVAILABLE');
    await cluster.admin.query(`UPDATE pi16_core.revision_metadata SET ${column}='[]'::jsonb WHERE record_id=$1`,[F.itemA]);
  }
});

test('R29 invalid stored JSON payload is rejected by the executable Record contract', async()=>{
  await updatePayload(F.itemA,{invalid:'x'.repeat(16385)});
  const r=request();rejected(r,await dispatch(r),'INTEGRITY_ERROR');
});

test('R30 database JSON numeric roundtrip rejects silent fractional precision loss', async()=>{
  await withAdmin(cluster,contextA,c=>c.query("UPDATE pi14_core.revisions SET payload='{\"fraction\":1.0000000000000001}'::jsonb WHERE record_id=$1",[F.itemA]));
  const r=request();rejected(r,await dispatch(r),'INTEGRITY_ERROR');
  await updatePayload(F.itemA,{fraction:1.25});assert.deepEqual(success(r,await dispatch(r)).item.payload,{fraction:1.25});
});

test('R31 validity and scheduled Grant transitions invalidate pages even without epoch writes', async()=>{
  const known=request({record:F.itemA2});const item=success(known,await dispatch(known)).item;assert.equal(item.payload,null);assert.equal(item.observed_at,null);
  for(const [from,until]of [['2000-01-01Z','2001-01-01Z'],['2098-01-01Z','2099-01-01Z']]){
    await cluster.admin.query('UPDATE pi16_core.revision_metadata SET valid_from=$1,valid_until=$2 WHERE record_id=$3',[from,until,F.itemA]);
    const r=request();rejected(r,await dispatch(r),'NOT_FOUND');assert.deepEqual((await page({limit:100})).data.items.map(i=>i.record_id),visibleA.slice(1));
  }
  await cluster.admin.query("UPDATE pi16_core.revision_metadata SET valid_from=clock_timestamp()+interval '1 second' WHERE record_id=$1",[X.personal]);
  let cursor=(await page()).data.next_cursor;
  let before=(await cluster.admin.query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1',[F.ownerA])).rows[0];
  await cluster.admin.query('SELECT pg_sleep(1.1)');
  assert.deepEqual((await cluster.admin.query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1',[F.ownerA])).rows[0],before);
  let r=search({cursor});rejected(r,await dispatch(r),'STALE_CURSOR');
  assert.deepEqual((await page({limit:100})).data.items.map(i=>i.record_id),visibleA.slice(1));
  await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny','active',ARRAY['read','search'],ARRAY['personal'],kinds,sensitivities,purpose,destination_id,clock_timestamp()+interval '1 second',NULL FROM pi14_core.grants WHERE grant_id=$2",[F.extra,F.grantA]);
  cursor=(await page()).data.next_cursor;
  before=(await cluster.admin.query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1',[F.ownerA])).rows[0];
  await cluster.admin.query('SELECT pg_sleep(1.1)');
  assert.deepEqual((await cluster.admin.query('SELECT policy_epoch::text,data_epoch::text FROM pi14_core.principals WHERE owner_id=$1',[F.ownerA])).rows[0],before);
  r=search({cursor});rejected(r,await dispatch(r),'STALE_CURSOR');
});

test('R32 physical metadata requires explicit values valid times and the exact Owner revision FK', async()=>{
  await withAdmin(cluster,contextA,async c=>{
    await expectSql(c,'INSERT INTO pi16_core.revision_metadata DEFAULT VALUES',[],'23502');
    await expectSql(c,'UPDATE pi16_core.revision_metadata SET owner_id=$1 WHERE record_id=$2',[F.ownerB,F.itemA],'23503');
    await expectSql(c,"UPDATE pi16_core.revision_metadata SET updated_at='2000-01-01Z' WHERE record_id=$1",[F.itemA],'23514');
  });
  const defaults=(await cluster.admin.query("SELECT count(*)::integer AS n FROM information_schema.columns WHERE table_schema='pi16_core' AND table_name='revision_metadata' AND column_default IS NOT NULL")).rows[0].n;assert.equal(defaults,0);
  assert.deepEqual(success(request(),await dispatch()).item,expectedA());
});

test('R33 byte bounded pages shorten only between whole Records and resume at the included key', async()=>{
  const payload={parts:Array.from({length:40},()=> '文'.repeat(5000))};
  await updatePayload(F.itemA,payload);await updatePayload(F.itemA2,payload);
  const {items,pages}=await allPages({limit:100});assert.deepEqual(items.map(i=>i.record_id),visibleA);
  assert.equal(pages[0].data.items.length,1);assert.notEqual(pages[0].data.next_cursor,null);
  assert.deepEqual(items[0].payload,payload);assert.deepEqual(items[1].payload,payload);
  for(const p of pages)assert(Buffer.byteLength(JSON.stringify(p))<=manifest.transport.response_bytes_max);
});

test('R34 an individually oversized Record is an explicit failure never a truncated or empty page', async()=>{
  await updatePayload(F.itemA,{parts:Array.from({length:100},()=> 'x'.repeat(16384))});
  for(const r of [request(),search()])rejected(r,await dispatch(r),'INTEGRITY_ERROR');
});

test('R35 actual second binding write failure rolls back and leaves the pooled backend reusable', async()=>{
  await cluster.admin.query('ALTER TABLE pi15_control.bound_sessions ADD CONSTRAINT pi16_test_fault CHECK (false) NOT VALID');
  try{const r=request();rejected(r,await dispatch(r),'UNAVAILABLE');await noBindings();}
  finally{await cluster.admin.query('ALTER TABLE pi15_control.bound_sessions DROP CONSTRAINT pi16_test_fault');}
  success(request(),await dispatch());
});

test('R36 connection acquisition errors have no fallback data or raw diagnostics', async()=>{
  let attempts=0;const boundary=makeApi({connect:async()=>{attempts++;throw new Error('SYNTHETIC_PRIVATE_CONNECTION_DIAGNOSTIC');}}),r=search();
  rejected(r,await dispatch(r,{boundary}),'UNAVAILABLE');assert.equal(attempts,1);
});

test('R37 uncertain BEGIN and failed ROLLBACK discard the actual pool connection', async()=>{
  for(const fault of ['BEGIN','ROLLBACK']){
    let oldPid,discarded=false;
    const boundary=makeApi({connect:async()=>{
      const c=await pool.connect();oldPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
      return {...events(c),query:async(...args)=>{if(args[0].startsWith(fault))throw new Error('SYNTHETIC_TRANSPORT_FAULT');return c.query(...args);},release:e=>{discarded=e instanceof Error;c.release(e);}};
    }});
    const r=fault==='BEGIN'?request():request({context:{...requestContextA,purpose:'research'}});
    rejected(r,await dispatch(r,{boundary}),fault==='BEGIN'?'UNAVAILABLE':'FORBIDDEN');assert.equal(discarded,true);
    success(request(),await dispatch());assert.notEqual((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,oldPid);await noBindings();
  }
});

test('R38 an abnormal COMMIT result never releases selected content as a success', async()=>{
  const boundary=makeApi({connect:async()=>{
    const c=await pool.connect();return {...events(c),query:async(...args)=>{const result=await c.query(...args);return args[0]==='COMMIT'?{...result,command:'ROLLBACK'}:result;},release:e=>c.release(e)};
  }}),r=search();
  rejected(r,await dispatch(r,{boundary}),'UNAVAILABLE');await noBindings();success(request(),await dispatch());
});

test('R39 actual SHARE gate orders a metadata writer after the complete read transaction', async()=>{
  let ready,resume;const paused=new Promise(resolve=>{ready=resolve;}),continueRead=new Promise(resolve=>{resume=resolve;});
  const writer=await cluster.connect('pi14_admin');let pending,reading;
  const boundary=makeApi({connect:async()=>{const c=await pool.connect();return {...events(c),query:async(...args)=>{
    const result=await c.query(...args);if(args[0]==='SELECT * FROM pi16_entry.get_current($1)'){ready();await continueRead;}return result;
  },release:e=>c.release(e)};}});
  try{
    const cursor=(await page()).data.next_cursor;reading=dispatch(request(),{boundary});await paused;
    const pid=(await writer.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    pending=writer.query("UPDATE pi16_core.revision_metadata SET extensions='{}'::jsonb WHERE record_id=$1",[F.itemA]);
    await blocked(pid);resume();assert.deepEqual(success(request(),await reading).item,expectedA());await pending;
    const r=search({cursor});rejected(r,await dispatch(r),'STALE_CURSOR');
  }finally{resume();if(reading)await reading;if(pending)await pending;await writer.end();}
});

test('R40 a waiting read sees committed Grant revocation instead of an old empty snapshot', async()=>{
  let ready,readerPid;const started=new Promise(resolve=>{ready=resolve;});let pending;
  const boundary=makeApi({connect:async()=>{const c=await pool.connect();readerPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;ready();return c;}});
  await cluster.admin.query('BEGIN');
  try{
    await cluster.admin.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);
    await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
    const r=search();pending=dispatch(r,{boundary});await started;await blocked(readerPid);await cluster.admin.query('COMMIT');
    rejected(r,await pending,'FORBIDDEN');await noBindings();
  }finally{await cluster.admin.query('ROLLBACK');if(pending)await pending;}
});

test('R41 concurrent A B get and paged searches on one backend never share identity state', async()=>{
  const errorListeners=await raw(async c=>c.listenerCount('error'));
  const pid=(await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
  const requests=Array.from({length:8},(_,i)=>i%2?request({context:requestContextB,record:F.itemB}):search());
  const responses=await Promise.all(requests.map((r,i)=>dispatch(r,i%2?{c:claims({subject:S.subjectB,session:S.sessionB})}:{})));
  for(let i=0;i<responses.length;i++){const d=success(requests[i],responses[i]);if(i%2)assert.equal(d.item.owner_id,F.ownerB);else assert(d.items.every(v=>v.owner_id===F.ownerA));}
  assert.equal((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,pid);
  assert.equal(await raw(async c=>c.listenerCount('error')),errorListeners,'LEASE_ERROR_LISTENER_LEAK');await noBindings();
});

test('R42 request values are snapshotted before asynchronous authentication and checkout', async()=>{
  const r=request(),authorization='Bearer '+await sign(),pending=api.dispatch(r,authorization);
  Object.assign(r,request({context:requestContextB,record:F.itemB}));const out=await pending;assert.deepEqual(success(request(),out).item,expectedA());
});

test('R43 get search stale rejected and missing requests never mutate knowledge or authority', async()=>{
  const before=await logicalState(cluster);
  await dispatch();await page();await dispatch(request({record:F.other}));await dispatch(search({cursor:'A'.repeat(43)}));
  await dispatch(request({context:{...requestContextA,purpose:'research'}}));
  assert.deepEqual(await logicalState(cluster),before);await noBindings();
});

test('R44 all nine other contract operations remain disabled before checkout', async()=>{
  const draft={domain:'engineering',kind:'fact',title:'Synthetic draft',payload:null,scope:requestContextA.scope,source_refs:[],claimed_basis:'unknown',observed_at:null,valid_from:null,valid_until:null};
  const bodies={
    'knowledge.history':{record_id:F.itemA,page:{limit:2,cursor:null}},'knowledge.propose':{record:draft},
    'knowledge.revise':{record_id:F.itemA,expected_version:1,record:draft,reason_code:'correction'},
    'knowledge.review':{record_id:F.itemA,expected_version:1,decision:'confirm'},
    'knowledge.deprecate':{record_id:F.itemA,expected_version:1,reason_code:'obsolete'},'knowledge.delete':{record_id:F.itemA,expected_version:1},
    'consent.revoke':{grant_id:F.grantA,expected_version:1},'source.pause':{connection_id:F.extra,expected_version:1},'operation.get':{operation_id:F.other}
  };
  for(const [operation,body]of Object.entries(bodies)){
    const r={...request(),operation,body,...(manifest.operations[operation].mutation?{idempotency_key:'SyntheticNeverExecutedKey'}:{})};
    assert.equal(validateRequest(r).valid,true);const n=leases;rejected(r,await dispatch(r),'INVALID_REQUEST');assert.equal(leases,n);
  }
});

test('R45 direct new SQL entries require binding and cannot grant tables epoch writes or roles', async()=>{
  await raw(async c=>{
    await c.query('BEGIN');
    await expectSql(c,'SELECT * FROM pi16_entry.get_current($1)',[F.itemA],'P0001','PI15_UNAUTHENTICATED');
    for(const sql of ['SELECT * FROM pi16_core.revision_metadata',"UPDATE pi14_core.principals SET data_epoch=data_epoch+1",'SET ROLE pi16_epoch_writer','SET ROLE pi14_reader',
      'SELECT pi16_private.bump_epoch()',"CREATE TABLE pi16_core.forbidden (n integer)"])await expectSql(c,sql,[],'42501');
    await bindVerified(c);assert.equal((await c.query('SELECT * FROM pi16_entry.get_current($1)',[F.itemA])).rows.length,1);
  });await noBindings();
});

test('R46 rollback and epoch overflow cannot leave partially committed metadata or cursor authority', async()=>{
  const cursor=(await page()).data.next_cursor,before=await logicalState(cluster);
  await cluster.admin.query('BEGIN');await cluster.admin.query("UPDATE pi16_core.revision_metadata SET extensions='{}'::jsonb WHERE record_id=$1",[F.itemA]);await cluster.admin.query('ROLLBACK');
  assert.deepEqual(await logicalState(cluster),before);const next=search({cursor});success(next,await dispatch(next));
  await cluster.admin.query('UPDATE pi14_core.principals SET data_epoch=9007199254740991 WHERE owner_id=$1',[F.ownerA]);
  const full=await logicalState(cluster);
  await withAdmin(cluster,contextA,c=>expectSql(c,"UPDATE pi16_core.revision_metadata SET extensions='{}'::jsonb WHERE record_id=$1",[F.itemA],'23514'));
  assert.deepEqual(await logicalState(cluster),full);success(request(),await dispatch());
});

test('R47 malformed or request-mismatched driver projections never escape Record exchange validation', async()=>{
  for(const mutate of [i=>{i.record_id=F.other;},i=>{i.title='';},i=>{i.debug='not a contract field';}]){
    const boundary=makeApi({connect:async()=>{const c=await pool.connect();return {...events(c),query:async(...args)=>{
      const result=await c.query(...args);if(args[0]==='SELECT * FROM pi16_entry.get_current($1)'){
        const item=JSON.parse(result.rows[0].item_text);mutate(item);return {...result,rows:[{item_text:JSON.stringify(item)}]};
      }return result;
    },release:e=>c.release(e)};}}),r=request();
    rejected(r,await dispatch(r,{boundary}),'INTEGRITY_ERROR');await noBindings();
  }
});

test('R48 unavailable final authority after selection returns no data and leaves no context residue', async()=>{
  let calls=0,oldPid,terminated=false;
  const boundary=makeApi({connect:async()=>{
    const c=await pool.connect();oldPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    return {...events(c),query:async(...args)=>{
      if(args[0]==='SELECT * FROM pi16_entry.snapshot_state($1)'&&++calls===2){
        // End ONLY this experiment's gateway backend, after selection and before the final state query.
        terminated=(await cluster.admin.query('SELECT pg_terminate_backend($1,2000) AS terminated',[oldPid])).rows[0].terminated;
      }
      return c.query(...args);
    },release:e=>c.release(e)};
  }}),r=search();
  rejected(r,await dispatch(r,{boundary}),'UNAVAILABLE');assert.equal(calls,2);assert.equal(terminated,true);await noBindings();
  success(request(),await dispatch());assert.notEqual((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,oldPid);
});
