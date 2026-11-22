/** PI-1.6 explicit synthetic storage, never a live account or existing database input. */
import fs from 'node:fs';
import {install as install15,reset as reset15,F,S,issuer,claims,requestContextA} from './fixtures.mjs';
import {withAdmin,contextA,contextB} from '../postgres/fixtures.mjs';
export {F,S,issuer,claims,requestContextA};
export const X={personal:F.id(405),experience:F.id(406),tool:F.id(407),sensitive:F.id(408),sameActorSession:F.id(804)};
export const visibleA=[F.itemA,F.itemA2,X.personal,X.experience,X.tool];
export const dates={created:'2025-01-02T03:04:05.000Z',updated:'2025-02-03T04:05:06.123Z',observed:'2024-12-31T00:00:00.000Z',from:'2000-01-01T00:00:00.000Z',until:'2099-01-01T00:00:00.000Z'};
export const titleA='Read sample Alpha literal %_';
export async function install(cluster){
  const pool=await install15(cluster);
  try{await cluster.admin.query(fs.readFileSync(new URL('./sql/read_api_fixture.sql',import.meta.url),'utf8'));return pool;}
  catch(e){await pool.end();throw e;}
}
export async function reset(cluster){
  await reset15(cluster);
  await withAdmin(cluster,contextA,async c=>{
    await c.query("UPDATE pi14_core.grants SET domains=ARRAY['engineering','personal','tool'],kinds=ARRAY['fact','preference','experience'] WHERE grant_id=$1",[F.grantA]);
    for(const [rid,title]of [[F.itemA,titleA],[F.itemA2,'Read sample alpha lowercase'],[F.itemBeta,'Read sample Beta private'],[F.candidate,'Read sample candidate']])await c.query('UPDATE pi14_core.revisions SET title=$1 WHERE record_id=$2',[title,rid]);
    for(const [rid,domain,kind,sensitivity]of [[X.personal,'personal','preference','standard'],[X.experience,'engineering','experience','standard'],[X.tool,'tool','fact','standard'],[X.sensitive,'engineering','fact','sensitive']]){
      const revision=F.id(parseInt(rid.slice(-6),16)+1000);
      await c.query("INSERT INTO pi14_core.items VALUES ($1,$2,1,$3,$4,$5,$6,$7,'active')",[F.ownerA,rid,revision,F.scopeA,domain,kind,sensitivity]);
      await c.query("INSERT INTO pi14_core.revisions VALUES ($1,$2,1,$3,NULL,$4,$5,$6,$7,$8,'active','observed',$9,$10::jsonb,NULL)",
        [F.ownerA,rid,revision,F.actorA,F.scopeA,domain,kind,sensitivity,'Read sample '+domain+' '+kind,JSON.stringify({sample:'explicit synthetic '+kind})]);
    }
  });
  await withAdmin(cluster,contextB,c=>c.query('UPDATE pi14_core.revisions SET title=$1 WHERE record_id=$2',['Read sample other Owner',F.itemB]));
  await cluster.admin.query("INSERT INTO pi15_control.sessions VALUES ($1,$2,$3,$4,$5,1,$6,'active',clock_timestamp()+interval '1 hour')",[issuer,S.subjectA,X.sameActorSession,F.ownerA,F.actorA,F.local]);
  // Every DTO field absent in PI-1.4 is explicitly supplied at enrollment, not invented by projection.
  await cluster.admin.query(`INSERT INTO pi16_core.revision_metadata
    SELECT owner_id,record_id,version,revision_id,'[]'::jsonb,'[]'::jsonb,$1,$2,
      CASE WHEN record_id=$6 THEN NULL::timestamptz ELSE $3::timestamptz END,$4,$5,NULL,'{"synthetic:fixture":true}'::jsonb FROM pi14_core.revisions`,
    [dates.created,dates.updated,dates.observed,dates.from,dates.until,F.itemA2]);
}
export function request({operation='knowledge.get',context=requestContextA,record=F.itemA,query='sample',filter={},limit=2,cursor=null,requestId=F.id(900)}={}){
  return {api_version:'0.1',request_id:requestId,operation,context:structuredClone(context),
    body:operation==='knowledge.get'?{record_id:record}:{query,filter:structuredClone(filter),page:{limit,cursor}}};
}
export function search(options={}){return request({...options,operation:'knowledge.search'});}
export function expectedA(){
  return {owner_id:F.ownerA,record_id:F.itemA,revision_id:F.id(1401),version:1,domain:'engineering',kind:'fact',title:titleA,
    payload:{sample:'fixture'},scope:structuredClone(requestContextA.scope),sensitivity:'standard',assertion_basis:'observed',lifecycle_state:'active',
    source_refs:[],evidence_refs:[],created_at:dates.created,updated_at:dates.updated,observed_at:dates.observed,valid_from:dates.from,valid_until:dates.until,
    verification_at:null,extensions:{'synthetic:fixture':true}};
}
export async function logicalState(cluster){
  const result={};
  for(const table of ['pi14_core.principals','pi14_core.actors','pi14_core.contexts','pi14_core.scopes','pi14_core.grants','pi14_core.items','pi14_core.revisions','pi15_control.identities','pi15_control.sessions','pi16_core.revision_metadata']){
    result[table]=(await cluster.admin.query(`SELECT coalesce(jsonb_agg(v ORDER BY v::text),'[]'::jsonb) AS rows FROM (SELECT to_jsonb(t) AS v FROM ${table} t) q`)).rows[0].rows;
  }
  return result;
}
