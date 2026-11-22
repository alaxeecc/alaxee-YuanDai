/** PI-1.6 isolated, parsed-value get/search experiment. No HTTP, enrollment, external URL or data root. */
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import {createLocalJWKSet,decodeProtectedHeader,jwtVerify} from 'jose';
import {validateRequest,validateExchange,manifest} from '../memory-api/validate.mjs';

const dimensions=['project_id','device_id','task_id','agent_id','model_id','tool_id'];
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const own=(o,k)=>Object.hasOwn(o,k);
function fields(o,names,required=names){
  return o!==null&&typeof o==='object'&&!Array.isArray(o)&&[Object.prototype,null].includes(Object.getPrototypeOf(o))
    &&Reflect.ownKeys(o).every(k=>typeof k==='string'&&names.includes(k)&&own(Object.getOwnPropertyDescriptor(o,k),'value'))&&required.every(k=>own(o,k));
}
class Fault extends Error {constructor(code){super(code);this.publicCode=code;}}
const stable=v=>v===null||typeof v!=='object'?JSON.stringify(v):Array.isArray(v)?'['+v.map(stable).join(',')+']'
  :'{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+':'+stable(v[k])).join(',')+'}';
function requireExchange(request,response){
  const checked=validateExchange(request,response);
  if(!checked.valid)throw new Fault('INTEGRITY_ERROR');
}
function failure(r,code){
  return {api_version:'0.1',request_id:r?.request_id??null,operation:r?.operation??null,status:'error',
    error:{code,retryable:code==='UNAVAILABLE'}};
}
function publicFailure(e){
  if(e instanceof Fault)return e.publicCode;
  if(e?.code==='P0001'&&e.message==='PI15_UNAUTHENTICATED')return 'UNAUTHENTICATED';
  if(e?.code==='42501'&&['PI15_FORBIDDEN','PI16_FORBIDDEN'].includes(e.message))return 'FORBIDDEN';
  if(e?.code==='P0001'&&e.message==='PI16_INTEGRITY_ERROR')return 'INTEGRITY_ERROR';
  return 'UNAVAILABLE'; // No driver errors, token bodies, SQL or exception messages in the DTO.
}
const positive=v=>typeof v==='string'&&/^[1-9][0-9]{0,15}$/.test(v)&&Number.isSafeInteger(Number(v))&&Number(v)>0;
function stateOf(result){
  if(!result||!Array.isArray(result.rows)||result.rows.length!==1)throw new Fault('UNAVAILABLE');
  const s=result.rows[0];
  if(!fields(s,['owner_id','actor_id','credential_epoch','policy_epoch','data_epoch','next_transition'])||!uuid.test(s.owner_id)||!uuid.test(s.actor_id)
    ||!['credential_epoch','policy_epoch','data_epoch'].every(k=>positive(s[k]))
    ||!(s.next_transition===null||typeof s.next_transition==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$/.test(s.next_transition)))throw new Fault('UNAVAILABLE');
  return {owner:s.owner_id,actor:s.actor_id,credential:s.credential_epoch,policy:s.policy_epoch,data:s.data_epoch,transition:s.next_transition};
}

export function createReadApi({issuer,audience,publicJWKS,connect,maxTokenLifetimeSeconds=300,cursorTtlMs=60000,maxCursors=256,now=Date.now}){
  // Same narrow ES256 profile as PI-1.5, independently exercised at this new entry.
  // Existing PI-1.5 executable bytes/reports are deliberately not rewritten.
  assert(typeof issuer==='string'&&issuer.startsWith('https://')&&issuer.length<=200,'TRUSTED_ISSUER_REQUIRED');
  assert(typeof audience==='string'&&audience.length>0&&audience.length<=128,'TRUSTED_AUDIENCE_REQUIRED');
  assert(typeof connect==='function'&&typeof now==='function','TRUSTED_FACTORIES_REQUIRED');
  assert(Number.isSafeInteger(maxTokenLifetimeSeconds)&&maxTokenLifetimeSeconds>0&&maxTokenLifetimeSeconds<=3600,'INVALID_SYNTHETIC_LIFETIME');
  assert(Number.isSafeInteger(cursorTtlMs)&&cursorTtlMs>0&&cursorTtlMs<=300000,'INVALID_SYNTHETIC_CURSOR_TTL');
  assert(Number.isSafeInteger(maxCursors)&&maxCursors>0&&maxCursors<=4096,'INVALID_CURSOR_CAPACITY');
  const source=structuredClone(publicJWKS),keyIds=new Set();
  assert(fields(source,['keys'])&&Array.isArray(source.keys)&&source.keys.length>0&&source.keys.length<=4,'PUBLIC_JWKS_REQUIRED');
  for(const k of source.keys){
    assert(fields(k,['kty','crv','x','y','kid','alg','use'],['kty','crv','x','y','kid']),'PUBLIC_KEY_FIELDS_ONLY');
    assert(k.kty==='EC'&&k.crv==='P-256'&&(!own(k,'alg')||k.alg==='ES256')&&(!own(k,'use')||k.use==='sig'),'ES256_PUBLIC_KEYS_ONLY');
    assert(typeof k.kid==='string'&&/^[A-Za-z0-9_-]{1,64}$/.test(k.kid)&&!keyIds.has(k.kid),'UNIQUE_PINNED_KEY_ID_REQUIRED');keyIds.add(k.kid);
    for(const p of ['x','y'])assert(typeof k[p]==='string'&&/^[A-Za-z0-9_-]{43}$/.test(k[p])&&Buffer.from(k[p],'base64url').length===32,'INVALID_EC_COORDINATE');
  }
  const jwks=createLocalJWKSet(source),cursors=new Map();
  function clock(){const t=now();if(!Number.isSafeInteger(t)||t<0)throw new Fault('UNAVAILABLE');return t;}
  function prune(t){for(const [key,value]of cursors)if(value.expires<=t)cursors.delete(key);}
  async function authenticate(authorization){
    if(typeof authorization!=='string'||authorization.length>8200||!authorization.startsWith('Bearer '))return null;
    const token=authorization.slice(7);
    if(token.length>8192||!/^[-_A-Za-z0-9]+\.[-_A-Za-z0-9]+\.[-_A-Za-z0-9]+$/.test(token))return null;
    try{
      for(const part of token.split('.'))if(Buffer.from(part,'base64url').toString('base64url')!==part)return null;
      const h=decodeProtectedHeader(token);
      if(!fields(h,['alg','kid','typ'])||h.alg!=='ES256'||h.typ!=='JWT'||!keyIds.has(h.kid))return null;
      const verificationOptions={algorithms:['ES256'],issuer,audience,typ:'JWT',requiredClaims:['iss','sub','aud','iat','nbf','exp','session_id'],clockTolerance:0,maxTokenAge:maxTokenLifetimeSeconds};
      const verified=await jwtVerify(token,jwks,verificationOptions);
      const c=verified.payload,t=Math.floor(Date.now()/1000);
      if(c.iss!==issuer||c.aud!==audience||typeof c.sub!=='string'||c.sub.length<1||c.sub.length>128||c.sub.includes('\0')||typeof c.session_id!=='string'||!uuid.test(c.session_id))return null;
      if(!['iat','nbf','exp'].every(k=>Number.isSafeInteger(c[k])&&c[k]>0)||c.iat>t||c.nbf>t||c.exp<=t||c.iat>c.nbf||c.nbf>=c.exp||c.exp-c.iat>maxTokenLifetimeSeconds)return null;
      return {issuer:c.iss,subject:c.sub,session:c.session_id,expires:c.exp};
    }catch{return null;}
  }
  return Object.freeze({
    async dispatch(request,authorization){
      let r;
      try{
        if(!validateRequest(request).valid)return failure(null,'INVALID_REQUEST');
        r=structuredClone(request); // Ordinary parsed values, before any await; NOT a hostile Proxy sandbox.
        if(!['knowledge.get','knowledge.search'].includes(r.operation))return failure(r,'INVALID_REQUEST');
      }catch{return failure(null,'INVALID_REQUEST');}
      const identity=await authenticate(authorization);if(!identity)return failure(r,'UNAUTHENTICATED');
      let client,began=false,discard=false,publishedHandle,connectionBroken=false,connectionEnded=false,onError,onEnd;
      const removeHandlers=()=>{if(onError)client.removeListener('error',onError);if(onEnd)client.removeListener('end',onEnd);};
      try{
        client=await connect();
        if(typeof client.on!=='function'||typeof client.removeListener!=='function')throw new Fault('UNAVAILABLE');
        onError=()=>{connectionBroken=true;};
        onEnd=()=>{connectionEnded=true;removeHandlers();};
        client.on('error',onError);client.on('end',onEnd);
        await client.query('BEGIN ISOLATION LEVEL READ COMMITTED');began=true;
        const c=r.context,s=c.scope,search=r.operation==='knowledge.search',action=search?'search':'read';
        await client.query('SELECT pi15_entry.bind_verified($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)',
          [identity.issuer,identity.subject,identity.session,String(identity.expires),c.purpose,c.destination_id,s.kind,...dimensions.map(k=>s[k]??null)]);
        const state=stateOf(await client.query('SELECT * FROM pi16_entry.snapshot_state($1)',[action]));
        const states=search?(r.body.filter.states??['active']):null;
        if(search&&(states.length!==1||states[0]!=='active'))throw new Fault('FORBIDDEN'); // No management capability in this profile.
        const binding=search?stable({api_version:r.api_version,operation:r.operation,context:r.context,query:r.body.query,filter:r.body.filter,limit:r.body.page.limit,
          owner:state.owner,actor:state.actor,credential:state.credential,issuer:identity.issuer,subject:identity.subject,session:identity.session}):null;
        let afterId=null;
        if(search&&r.body.page.cursor!==null){
          const t=clock();prune(t);const entry=cursors.get(r.body.page.cursor);
          if(!entry||entry.expires<=t||entry.binding!==binding)throw new Fault('STALE_CURSOR');
          if(entry.policy!==state.policy||entry.data!==state.data||entry.transition!==state.transition)throw new Fault('STALE_CURSOR');
          afterId=entry.last;
        }
        const limit=search?r.body.page.limit:1;
        const result=search
          ?await client.query('SELECT * FROM pi16_entry.search_current($1,$2,$3,$4,$5,$6)',[r.body.query,r.body.filter.domains??null,r.body.filter.kinds??null,states,afterId,limit+1])
          :await client.query('SELECT * FROM pi16_entry.get_current($1)',[r.body.record_id]);
        if(!Array.isArray(result?.rows)||result.rows.length>(search?limit+1:1))throw new Fault('INTEGRITY_ERROR');
        const original=[],items=[];
        for(const row of result.rows){
          if(!fields(row,['item_text'])||typeof row.item_text!=='string'||Buffer.byteLength(row.item_text)>manifest.transport.response_bytes_max)throw new Fault('INTEGRITY_ERROR');
          let item;try{item=JSON.parse(row.item_text);}catch{throw new Fault('INTEGRITY_ERROR');}
          if(item?.owner_id!==state.owner)throw new Fault('INTEGRITY_ERROR');
          original.push(row.item_text);items.push(item);
          const single={api_version:'0.1',request_id:r.request_id,operation:r.operation,status:'ok',policy_version:Number(state.policy),
            data:search?{items:[item],next_cursor:null}:{item}};
          requireExchange(r,single);
        }
        // PostgreSQL JSONB numeric equality catches lossy driver JSON.parse (including rounded fractions).
        // This is NOT a raw request JSON parser and does not accept raw JSON at the API entry.
        if(items.length){
          const equal=await client.query('SELECT $1::jsonb = $2::jsonb AS same',['['+original.join(',')+']',JSON.stringify(items)]);
          if(equal.rows?.length!==1||equal.rows[0].same!==true)throw new Fault('INTEGRITY_ERROR');
        }
        if(search&&items.some((i,n)=>afterId!==null&&i.record_id<=afterId||n>0&&items[n-1].record_id>=i.record_id))throw new Fault('INTEGRITY_ERROR');
        if(!search&&items.length===0)throw new Fault('NOT_FOUND');
        const out={api_version:'0.1',request_id:r.request_id,operation:r.operation,status:'ok',policy_version:Number(state.policy),data:null};
        let next=false;
        if(search){
          let count=Math.min(limit,items.length);
          for(;;){
            next=count<items.length;
            out.data={items:items.slice(0,count),next_cursor:next?'A'.repeat(43):null};
            const check=validateExchange(r,out);
            if(check.valid)break;
            if(check.code!=='LIMIT_EXCEEDED'||count<=1)throw new Fault('INTEGRITY_ERROR');
            count--; // Whole records only; the cursor resumes after the last INCLUDED sorting key.
          }
        }else out.data={item:items[0]};
        requireExchange(r,out);
        const finalState=stateOf(await client.query('SELECT * FROM pi16_entry.snapshot_state($1)',[action]));
        if(stable(finalState)!==stable(state))throw new Fault('UNAVAILABLE');
        await client.query('SELECT pi15_entry.clear_context()');
        const end=await client.query('COMMIT');if(end.command!=='COMMIT'||connectionBroken)throw new Fault('UNAVAILABLE');began=false;
        if(next){
          const t=clock();prune(t);if(cursors.size>=maxCursors)throw new Fault('UNAVAILABLE');
          let token;do{token=randomBytes(32).toString('base64url');}while(cursors.has(token));
          if(!Number.isSafeInteger(t+cursorTtlMs))throw new Fault('UNAVAILABLE');
          cursors.set(token,{binding,policy:state.policy,data:state.data,transition:state.transition,last:out.data.items.at(-1).record_id,expires:t+cursorTtlMs});
          publishedHandle=token;out.data.next_cursor=token;requireExchange(r,out);
        }
        return out;
      }catch(e){
        if(publishedHandle)cursors.delete(publishedHandle);
        discard=Boolean(client);
        if(client&&began)try{const rollback=await client.query('ROLLBACK');discard=rollback.command!=='ROLLBACK';}catch{}
        return failure(r,publicFailure(e));
      }finally{
        if(client){
          const destroying=discard||connectionBroken;
          try{await client.release(destroying?new Error('PI16_DISCARD_CONNECTION'):undefined);}catch{}
          // Healthy release reinstates pg.Pool's idle handler. A destroyed connection keeps our
          // error listener until 'end', covering late socket errors without accumulating per-lease listeners.
          if(!destroying||connectionEnded)removeHandlers();
        }
      }
    }
  });
}
