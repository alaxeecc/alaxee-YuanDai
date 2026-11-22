/** All IDs/content below are synthetic. This is the only context authority in this experiment. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
const id=n=>`00000000-0000-4000-8000-${n.toString(16).padStart(12,'0')}`;
export const F={
  ownerA:id(1),ownerB:id(2),actorA:id(11),actorA2:id(12),actorB:id(21),
  alpha:id(101),beta:id(102),deviceX:id(103),deviceY:id(104),local:id(105),cloud:id(106),task:id(107),agent:id(108),model:id(109),tool:id(110),
  bProject:id(201),bDevice:id(203),bLocal:id(205),
  scopeA:id(301),scopeBeta:id(302),scopeUser:id(303),scopeAll:id(304),scopeB:id(311),
  itemA:id(401),itemBeta:id(402),itemA2:id(403),candidate:id(404),itemB:id(501),
  grantA:id(601),grantA2:id(602),grantB:id(611),extra:id(701),other:id(702),id
};
export const contextA={owner_id:F.ownerA,actor_id:F.actorA,credential_epoch:1,purpose:'development',destination_id:F.local,scope_kind:'restricted',project_id:F.alpha,device_id:F.deviceX};
export const contextB={owner_id:F.ownerB,actor_id:F.actorB,credential_epoch:1,purpose:'development',destination_id:F.bLocal,scope_kind:'restricted',project_id:F.bProject,device_id:F.bDevice};
const fields=['owner_id','actor_id','credential_epoch','purpose','destination_id','scope_kind','project_id','device_id','task_id','agent_id','model_id','tool_id'];
export async function install(cluster){
  for(const file of ['context_fixture.sql','baseline.sql'])await cluster.admin.query(fs.readFileSync(new URL('sql/'+file,import.meta.url),'utf8'));
  assert.match(cluster.apiPassword,/^[0-9a-f]{48}$/);
  await cluster.admin.query("ALTER ROLE pi14_api LOGIN PASSWORD '"+cluster.apiPassword+"'");
}
export async function bind(admin,client,context,{begin=true}={}){
  if(begin)await client.query('BEGIN ISOLATION LEVEL READ COMMITTED');
  const q=(await client.query('SELECT pg_backend_pid() AS pid, pg_current_xact_id()::text AS xid, session_user AS login')).rows[0];
  const values=[q.pid,q.xid,q.login,...fields.map(k=>context[k]??null)];
  await admin.query(`INSERT INTO pi14_fixture.bindings (backend_pid,transaction_id,session_login,${fields.join(',')}) VALUES (${values.map((_,i)=>'$'+(i+1)).join(',')})`,values);
  return q.pid;
}
export async function withContext(cluster,context,fn){
  const c=await cluster.connect();
  try{await bind(cluster.admin,c,context);const result=await fn(c);const end=await c.query('COMMIT');assert.equal(end.command,'COMMIT','UNEXPECTED_ABORTED_TRANSACTION');return result;}
  catch(e){await c.query('ROLLBACK');throw e;}finally{await c.end();}
}
export async function withAdmin(cluster,context,fn){
  const c=cluster.admin;
  try{await c.query('BEGIN');await bind(c,c,context,{begin:false});const result=await fn(c);const end=await c.query('COMMIT');assert.equal(end.command,'COMMIT');return result;}
  catch(e){await c.query('ROLLBACK');throw e;}
}
export async function expectSqlAction(client,action,code,message){
  await client.query('SAVEPOINT pi14_expected_failure');
  let error;try{await action();}catch(e){error=e;}
  await client.query('ROLLBACK TO SAVEPOINT pi14_expected_failure');await client.query('RELEASE SAVEPOINT pi14_expected_failure');
  assert(error,'EXPECTED_SQL_REJECTION');assert.equal(error.code,code);if(message)assert.equal(error.message,message);
}
export async function expectSql(client,sql,params,code,message){
  return expectSqlAction(client,()=>client.query(sql,params),code,message);
}
export async function propose(c,{title='Synthetic candidate',payload={sample:'candidate'},scope=F.scopeA,domain='engineering',kind='fact'}={}){
  return (await c.query('SELECT * FROM pi14_entry.propose($1,$2,$3,$4::jsonb,$5)',[domain,kind,title,JSON.stringify(payload),scope])).rows[0];
}
export async function revise(c,rid,version,{title='Synthetic revision',payload={sample:'changed'},scope=F.scopeA,domain='engineering',kind='fact'}={}){
  return (await c.query('SELECT * FROM pi14_entry.revise($1,$2,$3,$4,$5,$6::jsonb,$7)',[rid,String(version),domain,kind,title,JSON.stringify(payload),scope])).rows[0];
}
export async function read(c,rid){return (await c.query('SELECT * FROM pi14_entry.read_current($1)',[rid])).rows;}
export async function snapshot(cluster){
  return (await cluster.admin.query(`SELECT p.owner_id,p.policy_epoch::text,p.data_epoch::text,
    (SELECT count(*)::integer FROM pi14_core.items i WHERE i.owner_id=p.owner_id) AS items,
    (SELECT count(*)::integer FROM pi14_core.revisions r WHERE r.owner_id=p.owner_id) AS revisions
    FROM pi14_core.principals p ORDER BY p.owner_id`)).rows;
}
async function item(c,owner,actor,rid,scope,title,state='active',payload={sample:'fixture'},sensitivity='standard'){
  const revision=F.id(parseInt(rid.slice(-6),16)+1000);
  await c.query('INSERT INTO pi14_core.items VALUES ($1,$2,1,$3,$4,$5,$6,$7,$8)',[owner,rid,revision,scope,'engineering','fact',sensitivity,state]);
  await c.query('INSERT INTO pi14_core.revisions VALUES ($1,$2,1,$3,NULL,$4,$5,$6,$7,$8,$9,$10,$11,$12::jsonb,NULL)',[owner,rid,revision,actor,scope,'engineering','fact',sensitivity,state,state==='candidate'?'unknown':'observed',title,JSON.stringify(payload)]);
}
export async function reset(cluster){
  const a=cluster.admin;
  await a.query('TRUNCATE pi14_fixture.bindings,pi14_core.principals CASCADE');
  await withAdmin(cluster,contextA,async c=>{
    await c.query('INSERT INTO pi14_core.principals VALUES ($1,$2,1,1)',[F.ownerA,'active']);
    await c.query("INSERT INTO pi14_core.actors VALUES ($1,$2,'active',1),($1,$3,'active',1)",[F.ownerA,F.actorA,F.actorA2]);
    for(const [context,kind]of [[F.alpha,'project'],[F.beta,'project'],[F.deviceX,'device'],[F.deviceY,'device'],[F.local,'destination'],[F.cloud,'destination'],[F.task,'task'],[F.agent,'agent'],[F.model,'model'],[F.tool,'tool']])await c.query("INSERT INTO pi14_core.contexts VALUES ($1,$2,$3,'active')",[F.ownerA,context,kind]);
    await c.query("INSERT INTO pi14_core.scopes (owner_id,scope_id,kind,project_id,device_id) VALUES ($1,$2,'restricted',$3,$4),($1,$5,'restricted',$6,$4)",[F.ownerA,F.scopeA,F.alpha,F.deviceX,F.scopeBeta,F.beta]);
    await c.query("INSERT INTO pi14_core.scopes (owner_id,scope_id,kind) VALUES ($1,$2,'user')",[F.ownerA,F.scopeUser]);
    await c.query("INSERT INTO pi14_core.scopes VALUES ($1,$2,'restricted',$3,$4,$5,$6,$7,$8)",[F.ownerA,F.scopeAll,F.alpha,F.deviceX,F.task,F.agent,F.model,F.tool]);
    for(const [gid,actor,scope,actions]of [[F.grantA,F.actorA,F.scopeA,['read','search','propose','revise']],[F.grantA2,F.actorA2,F.scopeBeta,['read','search']]])await c.query("INSERT INTO pi14_core.grants VALUES ($1,$2,$3,$4,'allow','active',$5,ARRAY['engineering'],ARRAY['fact'],ARRAY['standard'],'development',$6,'2000-01-01Z',NULL)",[F.ownerA,gid,actor,scope,actions,F.local]);
    await item(c,F.ownerA,F.actorA,F.itemA,F.scopeA,'Alpha literal %_');
    await item(c,F.ownerA,F.actorA2,F.itemBeta,F.scopeBeta,'Beta confidential fixture');
    await item(c,F.ownerA,F.actorA,F.itemA2,F.scopeA,'alpha lowercase fixture','active',null);
    await item(c,F.ownerA,F.actorA,F.candidate,F.scopeA,'Pending synthetic candidate','candidate',{sample:'candidate'});
  });
  await withAdmin(cluster,contextB,async c=>{
    await c.query("INSERT INTO pi14_core.principals VALUES ($1,'active',1,1)",[F.ownerB]);
    await c.query("INSERT INTO pi14_core.actors VALUES ($1,$2,'active',1)",[F.ownerB,F.actorB]);
    for(const [context,kind]of [[F.bProject,'project'],[F.bDevice,'device'],[F.bLocal,'destination']])await c.query("INSERT INTO pi14_core.contexts VALUES ($1,$2,$3,'active')",[F.ownerB,context,kind]);
    await c.query("INSERT INTO pi14_core.scopes (owner_id,scope_id,kind,project_id,device_id) VALUES ($1,$2,'restricted',$3,$4)",[F.ownerB,F.scopeB,F.bProject,F.bDevice]);
    await c.query("INSERT INTO pi14_core.grants VALUES ($1,$2,$3,$4,'allow','active',ARRAY['read','search','propose','revise'],ARRAY['engineering'],ARRAY['fact'],ARRAY['standard'],'development',$5,'2000-01-01Z',NULL)",[F.ownerB,F.grantB,F.actorB,F.scopeB,F.bLocal]);
    await item(c,F.ownerB,F.actorB,F.itemB,F.scopeB,'Other owner synthetic fixture');
  });
}
