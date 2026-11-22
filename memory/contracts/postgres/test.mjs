import test,{before,beforeEach,after} from 'node:test';
import assert from 'node:assert/strict';
import {setTimeout as delay} from 'node:timers/promises';
import {startSyntheticCluster} from './cluster.mjs';
import {F,contextA,contextB,install,reset,bind,withContext,withAdmin,expectSql,expectSqlAction,propose,revise,read,snapshot} from './fixtures.mjs';

let cluster;
const api=(context,fn)=>withContext(cluster,context,fn);
const admin=(context,fn)=>withAdmin(cluster,context,fn);
const get=async(context,rid=F.itemA)=>api(context,c=>read(c,rid));
before(async()=>{
  cluster=await startSyntheticCluster();await install(cluster);
  if(process.env.PI14_SQL_CONTROL==='disable-content-rls')await cluster.admin.query('ALTER TABLE pi14_core.items DISABLE ROW LEVEL SECURITY; ALTER TABLE pi14_core.revisions DISABLE ROW LEVEL SECURITY');
  else assert.equal(process.env.PI14_SQL_CONTROL,undefined,'UNKNOWN_SQL_CONTROL');
  console.log('PI14_META '+JSON.stringify({engine:cluster.engine,...cluster.settings,context_authority:'synthetic fixture only; not Auth'}));
});
beforeEach(async()=>reset(cluster));
after(async()=>{if(cluster)await cluster.stop();});
async function blocked(pid){
  const deadline=Date.now()+2500;
  while(Date.now()<deadline){if((await cluster.admin.query('SELECT cardinality(pg_blocking_pids($1)) AS n',[pid])).rows[0].n>0)return;await delay(10);}
  assert.fail('EXPECTED_DATABASE_LOCK_WAS_NOT_OBSERVED');
}
async function closePair(a,b,pending){
  await a.query('ROLLBACK');if(pending)await pending;await b.query('ROLLBACK');await a.end();await b.end();
}

test('D01 engine roles and FORCE RLS catalog', async()=>{
  const roles=(await cluster.admin.query("SELECT rolname,rolsuper,rolbypassrls,rolcanlogin,rolcreatedb,rolcreaterole FROM pg_roles WHERE rolname LIKE 'pi14_%' AND rolname<>'pi14_admin' ORDER BY rolname")).rows;
  assert.equal(roles.length,7);for(const r of roles){assert.equal(r.rolsuper,false);assert.equal(r.rolbypassrls,false);assert.equal(r.rolcreatedb,false);assert.equal(r.rolcreaterole,false);assert.equal(r.rolcanlogin,r.rolname==='pi14_api');}
  const tables=(await cluster.admin.query("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relnamespace IN ('pi14_core'::regnamespace,'pi14_fixture'::regnamespace) AND relkind='r'")).rows;
  assert.equal(tables.length,8);for(const t of tables){assert.equal(t.relrowsecurity,true);assert.equal(t.relforcerowsecurity,true);}
  assert.equal((await cluster.admin.query("SELECT count(*)::integer AS n FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member WHERE r.rolname='pi14_api'")).rows[0].n,0);
});

test('D02 RLS independently confines a nonowner executor', async()=>{
  await admin(contextA,async c=>{
    await c.query('SET LOCAL ROLE pi14_reader');
    assert.equal((await c.query('SELECT current_user AS role')).rows[0].role,'pi14_reader');
    assert.deepEqual((await c.query('SELECT record_id FROM pi14_core.items ORDER BY record_id')).rows.map(r=>r.record_id),[F.itemA,F.itemA2]);
    assert.deepEqual((await c.query('SELECT record_id FROM pi14_core.revisions ORDER BY record_id')).rows.map(r=>r.record_id),[F.itemA,F.itemA2]);
  });
});

test('D03 actual API login has EXECUTE but no direct table or role access', async()=>{
  await api(contextA,async c=>{
    assert.equal((await c.query('SELECT session_user AS login')).rows[0].login,'pi14_api');
    for(const sql of ['SELECT * FROM pi14_core.items','INSERT INTO pi14_core.items DEFAULT VALUES','UPDATE pi14_core.items SET current_version=2','DELETE FROM pi14_core.items','SELECT * FROM pi14_fixture.bindings','SELECT pi14_fixture.current_context()','SET ROLE pi14_reader','CREATE TABLE public.forbidden_fixture (n integer)'])await expectSql(c,sql,[], '42501');
    assert.equal((await read(c,F.itemA)).length,1);
  });
});

test('D04 missing context and forged GUCs cannot create fixture authority', async()=>{
  const c=await cluster.connect();
  try{await c.query('BEGIN');await c.query("SELECT set_config('alaxee.owner_id',$1,true),set_config('alaxee.actor_id',$2,true)",[F.ownerA,F.actorA]);
    await expectSql(c,'SELECT * FROM pi14_entry.read_current($1)',[F.itemA],'P0001','PI14_UNAVAILABLE');
  }finally{await c.query('ROLLBACK');await c.end();}
});

test('D05 authorized current read and JSON null survive', async()=>{
  const rows=await get(contextA);assert.equal(rows.length,1);assert.equal(rows[0].title,'Alpha literal %_');assert.equal(rows[0].version,'1');
  const nullable=await get(contextA,F.itemA2);assert.equal(nullable.length,1);assert.equal(nullable[0].payload,null);
  assert.equal((await get(contextB,F.itemB)).length,1);
});

test('D06 cross Owner reads have the same empty internal view as missing IDs', async()=>{
  assert.deepEqual(await get(contextA,F.itemB),[]);assert.deepEqual(await get(contextB,F.itemA),[]);assert.deepEqual(await get(contextA,F.other),[]);
});

test('D07 same Owner does not share another Actors project Grant', async()=>{
  assert.deepEqual(await get(contextA,F.itemBeta),[]);
  const beta={...contextA,actor_id:F.actorA2,project_id:F.beta};
  assert.equal((await get(beta,F.itemBeta)).length,1);assert.deepEqual(await get(beta,F.itemA),[]);
});

test('D08 project and device restrictions are AND not OR', async()=>{
  assert.deepEqual(await get({...contextA,device_id:F.deviceY}),[]);
  assert.deepEqual(await get({...contextA,project_id:F.beta}),[]);
  assert.deepEqual(await get({...contextA,scope_kind:'user',project_id:null,device_id:null}),[]);
});

test('D09 task agent model and tool selectors are also AND', async()=>{
  await admin(contextA,async c=>{
    await c.query('UPDATE pi14_core.grants SET scope_id=$1 WHERE grant_id=$2',[F.scopeAll,F.grantA]);
    await c.query('UPDATE pi14_core.items SET scope_id=$1 WHERE record_id=$2',[F.scopeAll,F.itemA]);
    await c.query('UPDATE pi14_core.revisions SET scope_id=$1 WHERE record_id=$2',[F.scopeAll,F.itemA]);
  });
  const all={...contextA,task_id:F.task,agent_id:F.agent,model_id:F.model,tool_id:F.tool};
  assert.equal((await get(all)).length,1);
  for(const field of ['task_id','agent_id','model_id','tool_id'])assert.deepEqual(await get({...all,[field]:null}),[]);
});

test('D10 purpose cannot be borrowed from another context', async()=>{
  assert.deepEqual(await get({...contextA,purpose:'research'}),[]);
});

test('D11 destination has to match the actual registered recipient', async()=>{
  assert.deepEqual(await get({...contextA,destination_id:F.cloud}),[]);
  assert.deepEqual(await get({...contextA,destination_id:F.alpha}),[]);
});

test('D12 domain kind and sensitivity restrictions are enforced', async()=>{
  for(const [column,value]of [['domains',['personal']],['kinds',['experience']],['sensitivities',['sensitive']]]){
    await cluster.admin.query(`UPDATE pi14_core.grants SET ${column}=$1 WHERE grant_id=$2`,[value,F.grantA]);
    assert.deepEqual(await get(contextA),[]);
    await cluster.admin.query(`UPDATE pi14_core.grants SET ${column}=$1 WHERE grant_id=$2`,[column==='domains'?['engineering']:column==='kinds'?['fact']:['standard'],F.grantA]);
  }
});

test('D13 revoked future and expired Grants are denied', async()=>{
  await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);assert.deepEqual(await get(contextA),[]);
  await cluster.admin.query("UPDATE pi14_core.grants SET state='active',valid_from='2999-01-01Z' WHERE grant_id=$1",[F.grantA]);assert.deepEqual(await get(contextA),[]);
  await cluster.admin.query("UPDATE pi14_core.grants SET valid_from='2000-01-01Z',valid_until='2001-01-01Z' WHERE grant_id=$1",[F.grantA]);assert.deepEqual(await get(contextA),[]);
});

test('D14 an independent complete matching Grant is needed and explicit deny wins', async()=>{
  await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,scope_id,'deny',state,actions,domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$2",[F.extra,F.grantA]);
  assert.deepEqual(await get(contextA),[]);
  await cluster.admin.query("UPDATE pi14_core.grants SET purpose='research' WHERE grant_id=$1",[F.extra]);assert.equal((await get(contextA)).length,1);
});

test('D15 retired Actor or stale credential epoch is unavailable', async()=>{
  await cluster.admin.query("UPDATE pi14_core.actors SET state='retired' WHERE actor_id=$1",[F.actorA]);
  await api(contextA,c=>expectSql(c,'SELECT * FROM pi14_entry.read_current($1)',[F.itemA],'P0001','PI14_UNAVAILABLE'));
  await cluster.admin.query("UPDATE pi14_core.actors SET state='active',credential_epoch=2 WHERE actor_id=$1",[F.actorA]);
  await api(contextA,c=>expectSql(c,'SELECT * FROM pi14_entry.read_current($1)',[F.itemA],'P0001','PI14_UNAVAILABLE'));
  assert.equal((await get({...contextA,credential_epoch:2})).length,1);
});

test('D16 isolated Owner and mismatched Actor binding cannot serve', async()=>{
  await api({...contextA,actor_id:F.actorB},c=>expectSql(c,'SELECT * FROM pi14_entry.read_current($1)',[F.itemA],'P0001','PI14_UNAVAILABLE'));
  await cluster.admin.query("UPDATE pi14_core.principals SET state='isolated' WHERE owner_id=$1",[F.ownerA]);
  await api(contextA,c=>expectSql(c,'SELECT * FROM pi14_entry.read_current($1)',[F.itemA],'P0001','PI14_UNAVAILABLE'));
});

test('D17 retired or cross Owner context registration is denied', async()=>{
  assert.deepEqual(await get({...contextA,project_id:F.bProject}),[]);
  await cluster.admin.query("UPDATE pi14_core.contexts SET state='retired' WHERE context_id=$1",[F.deviceX]);assert.deepEqual(await get(contextA),[]);
});

test('D18 search is authorized first and uses literal case sensitive substring', async()=>{
  await api(contextA,async c=>{
    assert.deepEqual((await c.query("SELECT * FROM pi14_entry.search_current('')")).rows.map(r=>r.record_id),[F.itemA,F.itemA2]);
    assert.deepEqual((await c.query("SELECT * FROM pi14_entry.search_current('%_')")).rows.map(r=>r.record_id),[F.itemA]);
    assert.deepEqual((await c.query("SELECT * FROM pi14_entry.search_current('Alpha')")).rows.map(r=>r.record_id),[F.itemA]);
    assert.deepEqual((await c.query("SELECT * FROM pi14_entry.search_current('Beta')")).rows,[]);
  });
});

test('D19 current scope gates even an older historical Revision', async()=>{
  await admin(contextA,async c=>{
    const r=F.id(1800);
    await c.query("INSERT INTO pi14_core.revisions SELECT owner_id,record_id,2,$1,1,actor_id,$2,domain,kind,sensitivity,'active',assertion_basis,title,payload,NULL FROM pi14_core.revisions WHERE record_id=$3 AND version=1",[r,F.scopeBeta,F.itemA]);
    await c.query('UPDATE pi14_core.items SET current_version=2,current_revision_id=$1,scope_id=$2 WHERE record_id=$3',[r,F.scopeBeta,F.itemA]);
  });
  assert.deepEqual(await get(contextA),[]);
  await admin(contextA,async c=>{await c.query('SET LOCAL ROLE pi14_reader');assert.deepEqual((await c.query('SELECT * FROM pi14_core.revisions WHERE record_id=$1',[F.itemA])).rows,[]);});
});

test('D20 composite FK rejects another Owners Actor', async()=>{
  await admin(contextA,c=>expectSql(c,'UPDATE pi14_core.revisions SET actor_id=$1 WHERE record_id=$2',[F.actorB,F.itemA],'23503'));
});

test('D21 composite scope FK rejects a context from another Owner', async()=>{
  await admin(contextA,c=>expectSql(c,"INSERT INTO pi14_core.scopes (owner_id,scope_id,kind,project_id) VALUES ($1,$2,'restricted',$3)",[F.ownerA,F.extra,F.bProject],'23503'));
});

test('D22 registered context kind is checked at transaction completion', async()=>{
  await admin(contextA,c=>expectSqlAction(c,async()=>{await c.query("INSERT INTO pi14_core.scopes (owner_id,scope_id,kind,project_id) VALUES ($1,$2,'restricted',$3)",[F.ownerA,F.extra,F.deviceY]);await c.query('SET CONSTRAINTS ALL IMMEDIATE');},'23514','PI14_CONTEXT_KIND_MISMATCH'));
});

test('D23 scope normalization treats NULL selectors as equal', async()=>{
  await admin(contextA,c=>expectSql(c,"INSERT INTO pi14_core.scopes (owner_id,scope_id,kind) VALUES ($1,$2,'user')",[F.ownerA,F.extra],'23505'));
});

test('D24 current pointer cannot select another record or version', async()=>{
  await admin(contextA,async c=>{
    await expectSqlAction(c,async()=>{
      await c.query('UPDATE pi14_core.items SET current_revision_id=(SELECT revision_id FROM pi14_core.revisions WHERE record_id=$1 AND version=1) WHERE record_id=$2',[F.itemA2,F.itemA]);await c.query('SET CONSTRAINTS pi14_core.current_revision_same_identity IMMEDIATE');
    },'23503');
    await expectSqlAction(c,async()=>{await c.query('UPDATE pi14_core.items SET current_version=2 WHERE record_id=$1',[F.itemA]);await c.query('SET CONSTRAINTS pi14_core.current_revision_same_identity IMMEDIATE');},'23503');
  });
});

test('D25 current metadata mirror cannot diverge from its Revision', async()=>{
  await admin(contextA,c=>expectSqlAction(c,async()=>{await c.query('UPDATE pi14_core.items SET scope_id=$1 WHERE record_id=$2',[F.scopeBeta,F.itemA]);await c.query('SET CONSTRAINTS ALL IMMEDIATE');},'23514','PI14_CURRENT_MIRROR_MISMATCH'));
});

test('D26 parent version is contiguous and cannot point at missing history', async()=>{
  await admin(contextA,async c=>{
    await expectSql(c,'UPDATE pi14_core.revisions SET parent_version=1 WHERE record_id=$1 AND version=1',[F.itemA],'23514');
    await expectSql(c,'INSERT INTO pi14_core.revisions SELECT owner_id,record_id,2,$1,NULL,actor_id,scope_id,domain,kind,sensitivity,lifecycle_state,assertion_basis,title,payload,NULL FROM pi14_core.revisions WHERE record_id=$2 AND version=1',[F.extra,F.itemA],'23514');
    await expectSqlAction(c,async()=>{await c.query('INSERT INTO pi14_core.revisions SELECT owner_id,record_id,3,$1,2,actor_id,scope_id,domain,kind,sensitivity,lifecycle_state,assertion_basis,title,payload,NULL FROM pi14_core.revisions WHERE record_id=$2 AND version=1',[F.extra,F.itemA]);await c.query('SET CONSTRAINTS ALL IMMEDIATE');},'23503');
  });
});

test('D27 JSON null is content and SQL NULL erasure requires all body fields cleared', async()=>{
  await admin(contextA,async c=>{
    assert.equal((await c.query("SELECT payload IS NULL AS sql_null,payload='null'::jsonb AS json_null FROM pi14_core.revisions WHERE record_id=$1",[F.itemA2])).rows[0].json_null,true);
    await expectSql(c,'UPDATE pi14_core.revisions SET payload=NULL WHERE record_id=$1',[F.itemA2],'23514');
    await expectSql(c,'UPDATE pi14_core.revisions SET body_erased_at=now() WHERE record_id=$1',[F.itemA2],'23514');
    await c.query('UPDATE pi14_core.revisions SET payload=NULL,title=NULL,body_erased_at=now() WHERE record_id=$1',[F.itemA2]);
    assert.equal((await c.query('SELECT payload IS NULL AS erased FROM pi14_core.revisions WHERE record_id=$1',[F.itemA2])).rows[0].erased,true);
  });
  assert.deepEqual(await get(contextA,F.itemA2),[]);
});

test('D28 safe integer boundaries and unsupported verified basis are not bypassed by JSONB', async()=>{
  await admin(contextA,async c=>{
    await expectSql(c,'UPDATE pi14_core.principals SET policy_epoch=9007199254740992 WHERE owner_id=$1',[F.ownerA],'23514');
    await expectSql(c,'UPDATE pi14_core.revisions SET version=9007199254740992 WHERE record_id=$1',[F.itemA],'23514');
    await expectSql(c,"UPDATE pi14_core.revisions SET assertion_basis='tool_verified' WHERE record_id=$1",[F.itemA],'23514');
  });
});

test('D29 propose atomically creates a candidate and pointer without confirming it', async()=>{
  const before=await snapshot(cluster);const result=await api(contextA,c=>propose(c));assert.equal(result.version,'1');assert.equal(result.changed,true);
  const after=await snapshot(cluster);assert.equal(after[0].items,before[0].items+1);assert.equal(after[0].revisions,before[0].revisions+1);assert.equal(BigInt(after[0].data_epoch),BigInt(before[0].data_epoch)+1n);assert.equal(after[0].policy_epoch,before[0].policy_epoch);
  const row=(await cluster.admin.query('SELECT lifecycle_state,assertion_basis FROM pi14_core.revisions WHERE record_id=$1',[result.record_id])).rows[0];assert.deepEqual(row,{lifecycle_state:'candidate',assertion_basis:'unknown'});assert.deepEqual(await get(contextA,result.record_id),[]);
});

test('D30 unauthorized write and invalid body leave no row or epoch change', async()=>{
  const before=await snapshot(cluster);
  await api(contextA,async c=>{
    await expectSql(c,"SELECT * FROM pi14_entry.propose('engineering','fact','Blocked','{}'::jsonb,$1)",[F.scopeBeta],'42501','PI14_FORBIDDEN');
    await expectSql(c,"SELECT * FROM pi14_entry.propose('engineering','fact','',NULL,$1)",[F.scopeA],'23514');
  });
  assert.deepEqual(await snapshot(cluster),before);
});

test('D31 Grant fields cannot be spliced into a new write permission', async()=>{
  await cluster.admin.query("UPDATE pi14_core.grants SET actions=ARRAY['read','search'] WHERE grant_id=$1",[F.grantA]);
  await cluster.admin.query("INSERT INTO pi14_core.grants SELECT owner_id,$1,actor_id,$2,effect,state,ARRAY['propose'],domains,kinds,sensitivities,purpose,destination_id,valid_from,valid_until FROM pi14_core.grants WHERE grant_id=$3",[F.extra,F.scopeBeta,F.grantA]);
  await api(contextA,c=>expectSql(c,"SELECT * FROM pi14_entry.propose('engineering','fact','No splice','{}'::jsonb,$1)",[F.scopeA],'42501','PI14_FORBIDDEN'));
});

test('D32 stale expected version is rejected without any extra history', async()=>{
  const before=await snapshot(cluster);
  await api(contextA,c=>expectSql(c,"SELECT * FROM pi14_entry.revise($1,2,'engineering','fact','Stale','{}'::jsonb,$2)",[F.candidate,F.scopeA],'P0001','PI14_VERSION_CONFLICT'));
  assert.deepEqual(await snapshot(cluster),before);
});

test('D33 substantive revision appends and invalidates ordinary reuse', async()=>{
  const result=await api(contextA,c=>revise(c,F.itemA,1));assert.equal(result.version,'2');assert.equal(result.changed,true);
  const rows=(await cluster.admin.query('SELECT version::text,parent_version::text,lifecycle_state,assertion_basis,title FROM pi14_core.revisions WHERE record_id=$1 ORDER BY version',[F.itemA])).rows;
  assert.equal(rows.length,2);assert.equal(rows[0].title,'Alpha literal %_');assert.equal(rows[1].parent_version,'1');assert.equal(rows[1].lifecycle_state,'candidate');assert.equal(rows[1].assertion_basis,'unknown');assert.deepEqual(await get(contextA),[]);
});

test('D34 exact candidate no op preserves versions epochs and all rows', async()=>{
  const before=await snapshot(cluster);
  const result=await api(contextA,c=>revise(c,F.candidate,1,{title:'Pending synthetic candidate',payload:{sample:'candidate'}}));
  assert.equal(result.version,'1');assert.equal(result.changed,false);assert.deepEqual(await snapshot(cluster),before);
});

test('D35 scope expansion or changed metadata is not a payload only no op', async()=>{
  const before=await snapshot(cluster);
  await api(contextA,async c=>{
    for(const scope of [F.scopeBeta,F.scopeUser])await expectSql(c,"SELECT * FROM pi14_entry.revise($1,1,'engineering','fact','Pending synthetic candidate',$2::jsonb,$3)",[F.candidate,JSON.stringify({sample:'candidate'}),scope],'42501','PI14_FORBIDDEN');
    await expectSql(c,"SELECT * FROM pi14_entry.propose('engineering','fact','No global escalation','{}'::jsonb,$1)",[F.scopeUser],'42501','PI14_FORBIDDEN');
  });
  assert.deepEqual(await snapshot(cluster),before);
});

test('D36 transaction rollback and epoch overflow do not leave half a write', async()=>{
  const c=await cluster.connect();const before=await snapshot(cluster);
  try{await bind(cluster.admin,c,contextA);await propose(c);await c.query('ROLLBACK');assert.deepEqual(await snapshot(cluster),before);}finally{await c.end();}
  await cluster.admin.query('UPDATE pi14_core.principals SET data_epoch=9007199254740991 WHERE owner_id=$1',[F.ownerA]);
  const full=await snapshot(cluster);await api(contextA,c2=>expectSql(c2,"SELECT * FROM pi14_entry.propose('engineering','fact','Overflow','{}'::jsonb,$1)",[F.scopeA],'23514'));assert.deepEqual(await snapshot(cluster),full);
});

test('D37 backend reuse after commit or rollback has no inherited identity', async()=>{
  const c=await cluster.connect();
  try{
    await bind(cluster.admin,c,contextA);assert.equal((await read(c,F.itemA)).length,1);await c.query('COMMIT');
    await c.query('BEGIN');await expectSql(c,'SELECT * FROM pi14_entry.read_current($1)',[F.itemA],'P0001','PI14_UNAVAILABLE');await c.query('ROLLBACK');
    await bind(cluster.admin,c,contextA);await c.query('ROLLBACK');
    await c.query('BEGIN');await expectSql(c,'SELECT * FROM pi14_entry.read_current($1)',[F.itemA],'P0001','PI14_UNAVAILABLE');await c.query('ROLLBACK');
  }finally{await c.end();}
});

test('D38 independent concurrent writers serialize and reject the stale loser', async()=>{
  const a=await cluster.connect(),b=await cluster.connect();let pending;
  try{
    await bind(cluster.admin,a,contextA);const pid=await bind(cluster.admin,b,contextA);
    await revise(a,F.candidate,1,{title:'First writer'});
    pending=revise(b,F.candidate,1,{title:'Second writer'}).then(result=>({result}),error=>({error}));
    await blocked(pid);await a.query('COMMIT');const loser=await pending;assert.equal(loser.error?.code,'P0001');assert.equal(loser.error?.message,'PI14_VERSION_CONFLICT');await b.query('ROLLBACK');
    const rows=(await cluster.admin.query('SELECT version::text,title FROM pi14_core.revisions WHERE record_id=$1 ORDER BY version',[F.candidate])).rows;assert.equal(rows.length,2);assert.equal(rows[1].title,'First writer');
  }finally{await closePair(a,b,pending);}
});

test('D39 completed database read gate holds a SHARE lock ahead of a writer', async()=>{
  const a=await cluster.connect(),b=await cluster.connect();let pending;
  try{
    await bind(cluster.admin,a,contextA);const pid=await bind(cluster.admin,b,contextA);assert.equal((await read(a,F.itemA)).length,1);
    pending=revise(b,F.itemA,1).then(result=>({result}),error=>({error}));await blocked(pid);await a.query('COMMIT');const next=await pending;assert.equal(next.error,undefined);assert.equal(next.result.version,'2');await b.query('COMMIT');
  }finally{await closePair(a,b,pending);}
});

test('D40 waiting read rechecks a committed revocation rather than an old snapshot', async()=>{
  const reader=await cluster.connect();let pending;
  try{
    const pid=await bind(cluster.admin,reader,contextA);
    await cluster.admin.query('BEGIN');await cluster.admin.query('SELECT 1 FROM pi14_core.principals WHERE owner_id=$1 FOR UPDATE',[F.ownerA]);
    await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1",[F.grantA]);await cluster.admin.query('UPDATE pi14_core.principals SET policy_epoch=policy_epoch+1 WHERE owner_id=$1',[F.ownerA]);
    pending=read(reader,F.itemA).then(result=>({result}),error=>({error}));await blocked(pid);await cluster.admin.query('COMMIT');
    const result=await pending;assert.equal(result.error,undefined);assert.deepEqual(result.result,[]);await reader.query('COMMIT');
  }finally{await cluster.admin.query('ROLLBACK');if(pending)await pending;await reader.query('ROLLBACK');await reader.end();}
});

test('D41 definer ownership search path ACLs and immutable Revision permissions', async()=>{
  const functions=(await cluster.admin.query("SELECT p.proname,p.proconfig,r.rolname,r.rolsuper,r.rolbypassrls FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace JOIN pg_roles r ON r.oid=p.proowner WHERE n.nspname IN ('pi14_entry','pi14_private','pi14_fixture') AND p.prosecdef ORDER BY p.proname")).rows;
  assert.equal(functions.length,8);for(const f of functions){assert.notEqual(f.rolname,'pi14_owner');assert.notEqual(f.rolname,'pi14_admin');assert.equal(f.rolsuper,false);assert.equal(f.rolbypassrls,false);assert.deepEqual(f.proconfig,['search_path=pg_catalog']);}
  assert.equal((await cluster.admin.query("SELECT count(*)::integer AS n FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE n.nspname IN ('pi14_entry','pi14_private','pi14_fixture') AND a.grantee=0 AND a.privilege_type='EXECUTE'")).rows[0].n,0);
  assert.equal((await cluster.admin.query("SELECT has_table_privilege('pi14_writer','pi14_core.revisions','UPDATE') AS allowed")).rows[0].allowed,false);
});

test('D42 cross Owner writes cannot choose a foreign record or scope', async()=>{
  const before=await snapshot(cluster);
  await api(contextA,async c=>{
    await expectSql(c,"SELECT * FROM pi14_entry.revise($1,1,'engineering','fact','Foreign','{}'::jsonb,$2)",[F.itemB,F.scopeA],'P0001','PI14_NOT_FOUND');
    await expectSql(c,"SELECT * FROM pi14_entry.propose('engineering','fact','Foreign','{}'::jsonb,$1)",[F.scopeB],'42501','PI14_FORBIDDEN');
  });
  assert.deepEqual(await snapshot(cluster),before);
});

test('D43 writer RLS independently rejects a new scope or forged Actor', async()=>{
  await admin(contextA,async c=>{
    await c.query('SET LOCAL ROLE pi14_writer');
    assert.equal((await c.query('SELECT count(*)::integer AS n FROM pi14_core.items WHERE owner_id=$1',[F.ownerB])).rows[0].n,0);
    await expectSql(c,'UPDATE pi14_core.items SET scope_id=$1 WHERE record_id=$2',[F.scopeBeta,F.candidate],'42501');
    await expectSql(c,'INSERT INTO pi14_core.revisions SELECT owner_id,record_id,2,$1,1,$2,scope_id,domain,kind,sensitivity,lifecycle_state,assertion_basis,title,payload,NULL FROM pi14_core.revisions WHERE record_id=$3 AND version=1',[F.extra,F.actorA2,F.candidate],'42501');
  });
});

test('D44 a global record needs an explicit covering Grant not a contextual coincidence', async()=>{
  await admin(contextA,async c=>{
    await c.query('UPDATE pi14_core.items SET scope_id=$1 WHERE record_id=$2',[F.scopeUser,F.itemA]);
    await c.query('UPDATE pi14_core.revisions SET scope_id=$1 WHERE record_id=$2',[F.scopeUser,F.itemA]);
  });
  assert.deepEqual(await get(contextA),[]);
  await cluster.admin.query('UPDATE pi14_core.grants SET scope_id=$1 WHERE grant_id=$2',[F.scopeUser,F.grantA]);
  assert.equal((await get(contextA)).length,1);assert.deepEqual(await get(contextA,F.itemBeta),[]);
});
