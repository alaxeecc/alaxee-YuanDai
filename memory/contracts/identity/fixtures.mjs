/** Synthetic identity enrollment and local pool only. No URL, external key, real account or data input. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {randomBytes} from 'node:crypto';
import {createRequire} from 'node:module';
import {F,contextA,contextB,install as install14,reset as reset14} from '../postgres/fixtures.mjs';
export {F};
export const issuer='https://issuer.synthetic.invalid';
export const otherIssuer='https://other-issuer.synthetic.invalid';
export const audience='pi15-synthetic-memory-probe';
export const S={subjectA:'synthetic-owner-a',subjectB:'synthetic-owner-b',sessionA:F.id(801),sessionA2:F.id(802),sessionB:F.id(803),unknown:F.id(899)};
const ctx=c=>({purpose:c.purpose,destination_id:c.destination_id,scope:{kind:c.scope_kind,project_id:c.project_id,device_id:c.device_id}});
export const requestContextA=ctx(contextA),requestContextB=ctx(contextB),requestContextA2={...ctx(contextA),scope:{kind:'restricted',project_id:F.beta,device_id:F.deviceX}};
const requirePg=createRequire(new URL('../postgres/package.json',import.meta.url));
export async function install(cluster){
  await install14(cluster);
  await cluster.admin.query(fs.readFileSync(new URL('./sql/identity_fixture.sql',import.meta.url),'utf8'));
  const password=randomBytes(24).toString('hex');assert.match(password,/^[a-f0-9]{48}$/);
  await cluster.admin.query("ALTER ROLE pi15_gateway LOGIN PASSWORD '"+password+"'");
  const socket=cluster.admin.connectionParameters.host;
  assert(typeof socket==='string'&&socket.startsWith('/')&&socket.endsWith('/socket'),'OWNED_SYNTHETIC_SOCKET_REQUIRED');
  const stat=fs.lstatSync(socket);assert(stat.isDirectory()&&stat.uid===process.getuid()&&(stat.mode&0o777)===0o700);
  const {Pool}=requirePg('pg');
  const pool=new Pool({host:socket,port:5432,database:'postgres',user:'pi15_gateway',password,ssl:false,sslnegotiation:'postgres',replication:false,
    options:'-c search_path=pg_catalog',client_encoding:'UTF8',application_name:'pi15-synthetic',max:1,
    connectionTimeoutMillis:4000,statement_timeout:8000,query_timeout:10000,allowExitOnIdle:true});
  pool.on('error',()=>{});return pool;
}
export async function reset(cluster){
  await reset14(cluster);
  await cluster.admin.query('INSERT INTO pi15_control.identities VALUES ($1,$2,$3),($1,$4,$5),($6,$2,$5)',[issuer,S.subjectA,F.ownerA,S.subjectB,F.ownerB,otherIssuer]);
  for(const [iss,sub,sid,owner,actor,destination]of [
    [issuer,S.subjectA,S.sessionA,F.ownerA,F.actorA,F.local],
    [issuer,S.subjectA,S.sessionA2,F.ownerA,F.actorA2,F.local],
    [issuer,S.subjectB,S.sessionB,F.ownerB,F.actorB,F.bLocal],
    // Deliberate same subject/session under a different issuer; the issuer is part of the key.
    [otherIssuer,S.subjectA,S.sessionA,F.ownerB,F.actorB,F.bLocal]
  ])await cluster.admin.query("INSERT INTO pi15_control.sessions VALUES ($1,$2,$3,$4,$5,1,$6,'active',clock_timestamp()+interval '1 hour')",[iss,sub,sid,owner,actor,destination]);
}
export function claims({subject=S.subjectA,session=S.sessionA,...overrides}={}){
  const now=Math.floor(Date.now()/1000);
  return {iss:issuer,sub:subject,aud:audience,iat:now-10,nbf:now-10,exp:now+120,session_id:session,...overrides};
}
export function request(token,{context=requestContextA,action='read_current',record=F.itemA,query=''}={}){
  return {authorization:'Bearer '+token,action,context:structuredClone(context),body:action==='read_current'?{record_id:record}:{query}};
}
export async function bindVerified(client,c=claims(),context=requestContextA){
  const s=context.scope;
  await client.query('SELECT pi15_entry.bind_verified($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)',
    [c.iss,c.sub,c.session_id,String(c.exp),context.purpose,context.destination_id,s.kind,...['project_id','device_id','task_id','agent_id','model_id','tool_id'].map(k=>s[k]??null)]);
}
export async function readOutcome(client,record=F.itemA){
  try{return {rows:(await client.query('SELECT * FROM pi15_entry.read_current($1)',[record])).rows};}
  catch(e){return {error:e.message,code:e.code};}
}
export const unbound={error:'PI15_UNAUTHENTICATED',code:'P0001'};
