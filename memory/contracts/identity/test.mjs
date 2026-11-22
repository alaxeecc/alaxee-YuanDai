import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import {SignJWT,exportJWK,generateKeyPair} from 'jose';
import {startSyntheticCluster} from '../postgres/cluster.mjs';
import {contextA,withAdmin,expectSql,snapshot} from '../postgres/fixtures.mjs';
import {createBoundary} from './boundary.mjs';
import {F,S,issuer,otherIssuer,audience,install,reset,claims,request,requestContextA,requestContextA2,requestContextB,bindVerified,readOutcome,unbound} from './fixtures.mjs';

let cluster,pool,keys,rogueKeys,publicJWKS,boundary,leases=0;
const header={alg:'ES256',kid:'pi15-ephemeral-key',typ:'JWT'};
const error=code=>({status:'error',error:{code}});
const sign=(c=claims(),h=header,key=keys.privateKey)=>new SignJWT(c).setProtectedHeader(h).sign(key);
const makeBoundary=(connect=async()=>{leases++;return pool.connect();},jwks=publicJWKS)=>createBoundary({issuer,audience,publicJWKS:jwks,connect});
const dispatch=async(c=claims(),options={})=>boundary.dispatch(request(await sign(c),options));
const ok=(r,id=F.itemA)=>{assert.equal(r.status,'ok');assert.equal(r.rows.length,1);assert.equal(r.rows[0].record_id,id);};
async function noLease(authorization,expected='UNAUTHENTICATED'){
  const before=leases,r=request('unused');r.authorization=authorization;
  assert.deepEqual(await boundary.dispatch(r),error(expected));assert.equal(leases,before,'INVALID_TOKEN_REACHED_DATABASE');
}
async function noBindings(){
  for(const table of ['pi14_fixture.bindings','pi15_control.bound_sessions'])assert.equal((await cluster.admin.query(`SELECT count(*)::integer AS n FROM ${table} WHERE session_login='pi15_gateway'`)).rows[0].n,0,'REQUEST_LEFT_CONTEXT_ROWS');
}
async function raw(fn){const c=await pool.connect();try{return await fn(c);}finally{try{await c.query('ROLLBACK');}finally{c.release();}}}
async function logicalState(){
  const out={};
  for(const table of ['pi14_core.principals','pi14_core.actors','pi14_core.contexts','pi14_core.scopes','pi14_core.grants','pi14_core.items','pi14_core.revisions','pi15_control.identities','pi15_control.sessions'])out[table]=(await cluster.admin.query(`SELECT coalesce(jsonb_agg(v ORDER BY v::text),'[]'::jsonb) AS rows FROM (SELECT to_jsonb(t) AS v FROM ${table} t) q`)).rows[0].rows;
  return out;
}
before(async()=>{
  assert.equal(process.env.PI14_SQL_CONTROL,undefined);
  cluster=await startSyntheticCluster();pool=await install(cluster);
  keys=await generateKeyPair('ES256');rogueKeys=await generateKeyPair('ES256');
  publicJWKS={keys:[{...await exportJWK(keys.publicKey),kid:header.kid,alg:'ES256',use:'sig'}]};
  boundary=makeBoundary();
  console.log('PI15_META '+JSON.stringify({engine:cluster.engine,...cluster.settings,jose:'6.2.17',transport:'in-process + owned Unix socket; no TCP',identity_authority:'ephemeral ES256 + synthetic issuer/subject/session registry; gateway is trusted'}));
});
beforeEach(async()=>{await reset(cluster);leases=0;});
after(async()=>{try{if(pool)await pool.end();}finally{if(cluster)await cluster.stop();}});

test('I01 gateway and definer catalog retain least privilege and FORCE RLS', async()=>{
  const roles=(await cluster.admin.query("SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname IN ('pi15_gateway','pi15_binder','pi15_session_reader') ORDER BY rolname")).rows;
  assert.equal(roles.length,3);
  for(const r of roles){assert.equal(r.rolsuper,false);assert.equal(r.rolbypassrls,false);assert.equal(r.rolcreatedb,false);assert.equal(r.rolcreaterole,false);assert.equal(r.rolcanlogin,r.rolname==='pi15_gateway');}
  const tables=(await cluster.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relnamespace='pi15_control'::regnamespace AND relkind='r'")).rows;
  assert.equal(tables.length,3);for(const t of tables){assert(t.relrowsecurity);assert(t.relforcerowsecurity);}
  assert.equal((await cluster.admin.query("SELECT count(*)::integer AS n FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname='pi15_gateway'")).rows[0].n,0);
  assert.equal((await cluster.admin.query("SELECT has_table_privilege('pi15_binder','pi15_control.identities','SELECT') AS allowed")).rows[0].allowed,false);
  const funcs=(await cluster.admin.query("SELECT p.prosecdef,p.proconfig,r.rolname,pg_get_userbyid(n.nspowner) AS schema_owner FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace JOIN pg_roles r ON r.oid=p.proowner WHERE n.nspname='pi15_entry'")).rows;
  assert.equal(funcs.length,4);for(const f of funcs){assert.equal(f.prosecdef,true);assert.deepEqual(f.proconfig,['search_path=pg_catalog']);assert.notEqual(f.rolname,f.schema_owner);}
});

test('I02 signed A and B identities resolve to their own restricted reads', async()=>{
  await raw(async c=>assert.equal((await c.query('SELECT session_user AS login')).rows[0].login,'pi15_gateway'));
  ok(await dispatch());ok(await dispatch(claims({subject:S.subjectB,session:S.sessionB}),{context:requestContextB,record:F.itemB}),F.itemB);
  await noBindings();
});

test('I03 separate sessions of one Owner do not inherit another Actors Grant', async()=>{
  ok(await dispatch(claims({session:S.sessionA2}),{context:requestContextA2,record:F.itemBeta}),F.itemBeta);
  assert.deepEqual(await dispatch(claims({session:S.sessionA2}),{context:requestContextA2}),error('NOT_FOUND'));
  assert.deepEqual(await dispatch(claims(),{record:F.itemBeta}),error('NOT_FOUND'));
  assert.deepEqual(await dispatch(claims(),{context:requestContextA2,record:F.itemBeta}),error('FORBIDDEN'));
});

test('I04 request envelope cannot self assert Owner Actor session or credential authority', async()=>{
  const token=await sign();
  for(const [field,value]of [['owner_id',F.ownerB],['actor_id',F.actorB],['session_id',S.sessionB],['credential_epoch',2],['issuer',otherIssuer],['role','admin']]){
    const r=request(token);r[field]=value;const count=leases;assert.deepEqual(await boundary.dispatch(r),error('INVALID_REQUEST'));assert.equal(leases,count);
  }
});

test('I05 context and body cannot smuggle identity or arbitrary probe operations', async()=>{
  const token=await sign();
  for(const r of [
    {...request(token),context:{...requestContextA,owner_id:F.ownerB}},
    {...request(token),body:{record_id:F.itemA,actor_id:F.actorB}},
    {...request(token),context:{...requestContextA,scope:{...requestContextA.scope,session_id:S.sessionB}}},
    {...request(token),action:'propose'},
    {...request(token),action:'sql',body:{query:'SELECT 1'}}
  ]){const count=leases;assert.deepEqual(await boundary.dispatch(r),error('INVALID_REQUEST'));assert.equal(leases,count);}
});

test('I06 token authority claims never override registered Owner Actor or Grant', async()=>{
  const c=claims({owner_id:F.ownerB,actor_id:F.actorB,credential_epoch:2,role:'admin',scope:'*',destination_id:F.cloud,grant:['all']});
  ok(await dispatch(c));assert.deepEqual(await dispatch(c,{record:F.itemB}),error('NOT_FOUND'));
  assert.deepEqual(await dispatch(c,{context:requestContextB,record:F.itemB}),error('FORBIDDEN'));
});

test('I07 payload tampering is rejected before database checkout', async()=>{
  const token=await sign(),parts=token.split('.');
  parts[1]=Buffer.from(JSON.stringify({...claims(),sub:S.subjectB,session_id:S.sessionB})).toString('base64url');
  await noLease('Bearer '+parts.join('.'));
});

test('I08 a different signing key with the trusted kid is not trusted', async()=>{
  await noLease('Bearer '+await sign(claims(),header,rogueKeys.privateKey));
});

test('I09 unsigned and symmetric algorithm confusion tokens are rejected', async()=>{
  const encoded=o=>Buffer.from(JSON.stringify(o)).toString('base64url');
  await noLease('Bearer '+encoded({alg:'none',typ:'JWT',kid:header.kid})+'.'+encoded(claims())+'.');
  await noLease('Bearer '+await sign(claims(),{...header,alg:'HS256'},randomBytes(32)));
});

test('I10 token supplied key URLs keys headers and typ cannot change trust configuration', async()=>{
  const original=globalThis.fetch;let fetched=0;
  globalThis.fetch=async()=>{fetched++;throw new Error('NO_REMOTE_KEY_LOOKUP_ALLOWED');};
  try{
    for(const extra of [{jku:'https://attacker.synthetic.invalid/jwks'},{jwk:publicJWKS.keys[0]},{x5u:'https://attacker.synthetic.invalid/cert'},{typ:'not-a-jwt'},{kid:'unknown-key'},{custom:'untrusted'}])await noLease('Bearer '+await sign(claims(),{...header,...extra}));
    assert.equal(fetched,0);
  }finally{globalThis.fetch=original;}
});

test('I11 wrong issuer audience and broadened audience arrays are rejected', async()=>{
  for(const c of [claims({iss:otherIssuer}),claims({aud:'other-audience'}),claims({aud:[audience,'other-audience']})])await noLease('Bearer '+await sign(c));
});

test('I12 expiration not before and issued at times fail closed', async()=>{
  const now=Math.floor(Date.now()/1000);
  for(const c of [claims({exp:now-1}),claims({exp:now}),claims({nbf:now+60}),claims({iat:now+60,nbf:now+60,exp:now+120}),claims({iat:now-1000,nbf:now-1000})])await noLease('Bearer '+await sign(c));
});

test('I13 required identity and time claims are present typed and bounded', async()=>{
  for(const field of ['iss','sub','aud','iat','nbf','exp','session_id']){const c=claims();delete c[field];await noLease('Bearer '+await sign(c));}
  for(const [field,value]of [['sub',42],['sub',''],['sub','a'.repeat(129)],['session_id',F.ownerA+'x'],['session_id',null],['exp','2999999999'],['iat',null]])await noLease('Bearer '+await sign(claims({[field]:value})));
});

test('I14 lifetime ordering fractional and unsafe numeric dates are rejected', async()=>{
  const now=Math.floor(Date.now()/1000);
  for(const c of [claims({exp:now+600}),claims({iat:now-1,nbf:now-2}),claims({iat:now-1.5}),claims({exp:now+50.5}),claims({exp:9007199254740992}),claims({nbf:0})])await noLease('Bearer '+await sign(c));
});

test('I15 missing malformed noncanonical or oversized bearer inputs never reach the database', async()=>{
  const token=await sign();
  for(const value of [undefined,null,42,()=>{},'','Basic '+token,'bearer '+token,'Bearer  '+token,'Bearer '+token+'\n','Bearer a.b.c','Bearer '+token+'=','Bearer '+('a'.repeat(8201))])await noLease(value);
});

test('I16 unknown and spliced subject session registrations are unavailable as identity', async()=>{
  for(const c of [claims({subject:'not-enrolled'}),claims({session:S.unknown}),claims({subject:S.subjectA,session:S.sessionB}),claims({subject:S.subjectB,session:S.sessionA})])assert.deepEqual(await dispatch(c),error('UNAUTHENTICATED'));
  await noBindings();
});

test('I17 issuer is part of registration not merely the same subject or session UUID', async()=>{
  assert.equal((await cluster.admin.query('SELECT count(*)::integer AS n FROM pi15_control.sessions WHERE subject=$1 AND session_id=$2',[S.subjectA,S.sessionA])).rows[0].n,2);
  ok(await dispatch());await noLease('Bearer '+await sign(claims({iss:otherIssuer})));
});

test('I18 revoked server session denies a still correctly signed unexpired token', async()=>{
  const c=claims();ok(await dispatch(c));
  await cluster.admin.query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND subject=$2 AND session_id=$3",[issuer,S.subjectA,S.sessionA]);
  assert.deepEqual(await dispatch(c),error('UNAUTHENTICATED'));
  assert.deepEqual(await dispatch(c,{action:'search_current'}),error('UNAUTHENTICATED'));
});

test('I19 database session expiry is independent of token expiry', async()=>{
  await cluster.admin.query("UPDATE pi15_control.sessions SET expires_at=clock_timestamp()-interval '1 second' WHERE issuer=$1 AND subject=$2 AND session_id=$3",[issuer,S.subjectA,S.sessionA]);
  assert.deepEqual(await dispatch(),error('UNAUTHENTICATED'));
  ok(await dispatch(claims({subject:S.subjectB,session:S.sessionB}),{context:requestContextB,record:F.itemB}),F.itemB);
});

test('I20 retired Actor and changed credential epoch invalidate the registered session', async()=>{
  await cluster.admin.query("UPDATE pi14_core.actors SET state='retired' WHERE actor_id=$1",[F.actorA]);
  assert.deepEqual(await dispatch(),error('UNAUTHENTICATED'));
  await cluster.admin.query("UPDATE pi14_core.actors SET state='active',credential_epoch=2 WHERE actor_id=$1",[F.actorA]);
  assert.deepEqual(await dispatch(claims({credential_epoch:2})),error('UNAUTHENTICATED'));
});

test('I21 isolated Owner cannot serve while another Owner remains independently usable', async()=>{
  await cluster.admin.query("UPDATE pi14_core.principals SET state='isolated' WHERE owner_id=$1",[F.ownerA]);
  assert.deepEqual(await dispatch(),error('UNAUTHENTICATED'));
  ok(await dispatch(claims({subject:S.subjectB,session:S.sessionB}),{context:requestContextB,record:F.itemB}),F.itemB);
});

test('I22 requested scope purpose and destination only narrow registered permission', async()=>{
  for(const c of [
    {...requestContextA,scope:{kind:'user'}},
    {...requestContextA,scope:{...requestContextA.scope,project_id:F.beta}},
    {...requestContextA,scope:{...requestContextA.scope,device_id:F.deviceY}},
    {...requestContextA,scope:{...requestContextA.scope,project_id:F.bProject}},
    {...requestContextA,purpose:'research'},
    {...requestContextA,destination_id:F.cloud},
    {...requestContextA,destination_id:F.bLocal}
  ])assert.deepEqual(await dispatch(claims(),{context:c}),error('FORBIDDEN'));
});

test('I23 six dimensional restrictions remain AND after signed identity resolution', async()=>{
  await withAdmin(cluster,contextA,async c=>{
    await c.query('UPDATE pi14_core.grants SET scope_id=$1 WHERE grant_id=$2',[F.scopeAll,F.grantA]);
    await c.query('UPDATE pi14_core.items SET scope_id=$1 WHERE record_id=$2',[F.scopeAll,F.itemA]);
    await c.query('UPDATE pi14_core.revisions SET scope_id=$1 WHERE record_id=$2',[F.scopeAll,F.itemA]);
  });
  const context={...requestContextA,scope:{...requestContextA.scope,task_id:F.task,agent_id:F.agent,model_id:F.model,tool_id:F.tool}};
  ok(await dispatch(claims(),{context}));
  for(const field of ['project_id','device_id','task_id','agent_id','model_id','tool_id']){
    const c=structuredClone(context);delete c.scope[field];assert.deepEqual(await dispatch(claims(),{context:c}),error('FORBIDDEN'));
  }
});

test('I24 current Grant revocation and explicit deny override a valid token', async()=>{
  await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);
  assert.deepEqual(await dispatch(),error('FORBIDDEN'));
  await cluster.admin.query("UPDATE pi14_core.grants SET state='active' WHERE grant_id=$1",[F.grantA]);
  await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2",[F.extra,F.grantA]);
  assert.deepEqual(await dispatch(),error('FORBIDDEN'));
});

test('I25 authorized empty search is distinct from request denial or revocation', async()=>{
  assert.deepEqual(await dispatch(claims(),{action:'search_current',query:'no synthetic title matches this'}),{status:'ok',rows:[]});
  const all=await dispatch(claims(),{action:'search_current'});assert.equal(all.status,'ok');assert.deepEqual(all.rows.map(r=>r.record_id),[F.itemA,F.itemA2]);
  assert.deepEqual(await dispatch(claims(),{action:'search_current',context:{...requestContextA,purpose:'research'}}),error('FORBIDDEN'));
});

test('I26 foreign Owner records are indistinguishable from missing record IDs', async()=>{
  const missing=await dispatch(claims(),{record:F.other});
  assert.deepEqual(missing,error('NOT_FOUND'));assert.deepEqual(await dispatch(claims(),{record:F.itemB}),missing);
  assert.deepEqual(await dispatch(claims({subject:S.subjectB,session:S.sessionB}),{context:requestContextB,record:F.itemA}),missing);
  assert.deepEqual(await dispatch(claims(),{action:'search_current',query:'Other owner'}),{status:'ok',rows:[]});
});

test('I27 actual gateway login cannot read mutate enroll or become a privileged role', async()=>{
  await raw(async c=>{
    await c.query('BEGIN');
    for(const sql of ['SELECT * FROM pi14_core.items','SELECT * FROM pi14_fixture.bindings','SELECT * FROM pi15_control.sessions',
      'INSERT INTO pi15_control.sessions DEFAULT VALUES',"UPDATE pi15_control.sessions SET state='active'",'DELETE FROM pi15_control.identities',
      'SELECT pi15_control.current_session_valid()','SELECT pi14_fixture.current_context()',"SELECT * FROM pi14_entry.read_current(NULL)",
      'SET ROLE pi14_owner','SET ROLE pi14_reader','SET ROLE pi15_binder','SET ROLE pi15_session_reader',
      'CREATE TABLE public.pi15_forbidden (n integer)','CREATE TEMP TABLE pi15_forbidden (n integer)'])await expectSql(c,sql,[],'42501');
  });
});

test('I28 legacy API login cannot call the trusted binding function or new probes', async()=>{
  const c=await cluster.connect();
  try{
    await c.query('BEGIN');
    await expectSql(c,'SELECT pi15_entry.bind_verified(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)',[],'42501');
    await expectSql(c,'SELECT * FROM pi15_entry.read_current($1)',[F.itemA],'42501');
    await expectSql(c,'SET ROLE pi15_gateway',[],'42501');
  }finally{await c.query('ROLLBACK');await c.end();}
});

test('I29 forged transaction GUCs never manufacture server identity', async()=>{
  await raw(async c=>{
    await c.query('BEGIN');
    await c.query("SELECT set_config('alaxee.owner_id',$1,true),set_config('alaxee.actor_id',$2,true),set_config('pi15.session_id',$3,true),set_config('request.jwt.claims',$4,true)",[F.ownerA,F.actorA,S.sessionA,JSON.stringify(claims({owner_id:F.ownerA}))]);
    assert.deepEqual(await readOutcome(c),unbound);
  });
});

test('I30 stale committed binding cannot survive the same backend in a new transaction', async()=>{
  await raw(async c=>{
    const pid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
    await c.query('BEGIN');await bindVerified(c);assert.equal((await readOutcome(c)).rows.length,1);
    await c.query('COMMIT'); // Fault simulation: a trusted gateway forgot clear_context.
    await c.query('BEGIN');assert.equal((await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,pid);
    assert.deepEqual(await readOutcome(c),unbound,'STALE_COMMITTED_CONTEXT_NOT_REJECTED');
  });
});

test('I31 rolled back binding cannot survive connection reuse', async()=>{
  await raw(async c=>{
    await c.query('BEGIN');await bindVerified(c);assert.equal((await readOutcome(c)).rows.length,1);
    await c.query('ROLLBACK');await c.query('BEGIN');assert.deepEqual(await readOutcome(c),unbound);
  });await noBindings();
});

test('I32 success invalid token and another Owner reuse one backend without residue', async()=>{
  const pid=(await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
  ok(await dispatch());await noBindings();
  await noLease('Bearer malformed');
  ok(await dispatch(claims({subject:S.subjectB,session:S.sessionB}),{context:requestContextB,record:F.itemB}),F.itemB);await noBindings();
  ok(await dispatch());assert.equal((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,pid);await noBindings();
});

test('I33 denied SQL request rolls back context before the next Owner uses the backend', async()=>{
  const pid=(await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
  assert.deepEqual(await dispatch(claims(),{context:{...requestContextA,purpose:'research'}}),error('FORBIDDEN'));await noBindings();
  ok(await dispatch(claims({subject:S.subjectB,session:S.sessionB}),{context:requestContextB,record:F.itemB}),F.itemB);
  assert.equal((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,pid);await noBindings();
});

test('I34 revocation committed after bind is rechecked by the restricted probe', async()=>{
  await raw(async c=>{
    await c.query('BEGIN ISOLATION LEVEL READ COMMITTED');await bindVerified(c);
    await cluster.admin.query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND subject=$2 AND session_id=$3",[issuer,S.subjectA,S.sessionA]);
    assert.deepEqual(await readOutcome(c),unbound,'REVOKED_BOUND_SESSION_EXPOSED_CONTENT');
  });
});

test('I35 inaccessible authority metadata fails closed with no raw database diagnostic', async()=>{
  await cluster.admin.query('REVOKE SELECT ON pi15_control.sessions FROM pi15_binder');
  try{assert.deepEqual(await dispatch(),error('UNAVAILABLE'));await noBindings();}
  finally{await cluster.admin.query('GRANT SELECT ON pi15_control.sessions TO pi15_binder');}
  ok(await dispatch());
});

test('I36 actual second binding write failure rolls back the first context write', async()=>{
  await cluster.admin.query('ALTER TABLE pi15_control.bound_sessions ADD CONSTRAINT pi15_synthetic_fault CHECK (false) NOT VALID');
  try{assert.deepEqual(await dispatch(),error('UNAVAILABLE'));await noBindings();}
  finally{await cluster.admin.query('ALTER TABLE pi15_control.bound_sessions DROP CONSTRAINT pi15_synthetic_fault');}
  ok(await dispatch());
});

test('I37 search input remains literal data not executable SQL', async()=>{
  const before=await snapshot(cluster);
  assert.deepEqual(await dispatch(claims(),{action:'search_current',query:"' OR true; --"}),{status:'ok',rows:[]});
  const literal=await dispatch(claims(),{action:'search_current',query:'%_'});ok(literal);
  assert.deepEqual(await snapshot(cluster),before);
});

test('I38 connection acquisition failure does not disclose raw diagnostics or fall back', async()=>{
  let attempted=0;const b=makeBoundary(async()=>{attempted++;throw new Error('synthetic secret diagnostic must remain internal');});
  assert.deepEqual(await b.dispatch(request(await sign())),error('UNAVAILABLE'));assert.equal(attempted,1);
});

test('I39 failed BEGIN or ROLLBACK discards the actual pool connection', async()=>{
  for(const fault of ['BEGIN','ROLLBACK']){
    let oldPid,discarded=false;
    const b=makeBoundary(async()=>{
      const c=await pool.connect();oldPid=(await c.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
      return {query:async(...args)=>{
        if(args[0].startsWith(fault))throw new Error('synthetic transport fault');
        return c.query(...args);
      },release:reason=>{discarded=reason instanceof Error;c.release(reason);}};
    });
    const r=request(await sign(),fault==='ROLLBACK'?{context:{...requestContextA,purpose:'research'}}:{});
    assert.deepEqual(await b.dispatch(r),error(fault==='BEGIN'?'UNAVAILABLE':'FORBIDDEN'));assert.equal(discarded,true);
    ok(await dispatch());assert.notEqual((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,oldPid);await noBindings();
  }
});

test('I40 parsed request is snapshotted before asynchronous verification and checkout', async()=>{
  const tokenA=await sign(),tokenB=await sign(claims({subject:S.subjectB,session:S.sessionB}));
  const r=request(tokenA),pending=boundary.dispatch(r);
  Object.assign(r,request(tokenB,{context:requestContextB,record:F.itemB}));ok(await pending);
});

test('I41 concurrent A B requests on a one connection pool never share identity state', async()=>{
  const a=await sign(),b=await sign(claims({subject:S.subjectB,session:S.sessionB}));
  const requests=Array.from({length:8},(_,i)=>i%2?request(b,{context:requestContextB,record:F.itemB}):request(a));
  const pid=(await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
  const responses=await Promise.all(requests.map(r=>boundary.dispatch(r)));
  for(let i=0;i<responses.length;i++)ok(responses[i],i%2?F.itemB:F.itemA);
  assert.equal((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid,pid);await noBindings();
});

test('I42 key configuration is snapshotted public only and has unique pinned IDs', async()=>{
  assert.equal(keys.privateKey.extractable,false);assert.equal(rogueKeys.privateKey.extractable,false);
  const source=structuredClone(publicJWKS),b=makeBoundary(undefined,source);source.keys[0].kid='changed-after-registration';
  ok(await b.dispatch(request(await sign())));
  for(const jwks of [{keys:[{...publicJWKS.keys[0],d:'not-a-private-key'}]},{keys:[publicJWKS.keys[0],publicJWKS.keys[0]]},{keys:[]}])assert.throws(()=>makeBoundary(undefined,jwks),e=>e.code==='ERR_ASSERTION');
});

test('I43 current context registration is checked rather than cached after prior success', async()=>{
  ok(await dispatch());await cluster.admin.query("UPDATE pi14_core.contexts SET state='retired' WHERE context_id=$1",[F.deviceX]);
  assert.deepEqual(await dispatch(),error('FORBIDDEN'));
  ok(await dispatch(claims({subject:S.subjectB,session:S.sessionB}),{context:requestContextB,record:F.itemB}),F.itemB);
});

test('I44 read search missing and rejected requests do not mutate knowledge or authority state', async()=>{
  const before=await logicalState();
  ok(await dispatch());await dispatch(claims(),{action:'search_current'});await dispatch(claims(),{record:F.itemB});
  await dispatch(claims(),{context:{...requestContextA,purpose:'research'}});
  assert.deepEqual(await logicalState(),before);await noBindings();
});
