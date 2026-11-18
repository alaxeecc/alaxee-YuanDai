/** PI-1.5 in-process read-only probe. NOT HTTP, a login provider, or a deployable API. */
import assert from 'node:assert/strict';
import {createLocalJWKSet,decodeProtectedHeader,jwtVerify} from 'jose';
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const dimensions=['project_id','device_id','task_id','agent_id','model_id','tool_id'];
const own=(o,k)=>Object.hasOwn(o,k),plain=o=>o!==null&&typeof o==='object'&&!Array.isArray(o)&&[Object.prototype,null].includes(Object.getPrototypeOf(o));
function keys(o,allowed,required=allowed){
  return plain(o)&&Reflect.ownKeys(o).every(k=>typeof k==='string'&&allowed.includes(k)&&Object.hasOwn(Object.getOwnPropertyDescriptor(o,k),'value'))&&required.every(k=>own(o,k));
}
function validContext(c){
  if(!keys(c,['purpose','destination_id','scope'])||!['development','research','personal','maintenance'].includes(c.purpose)||typeof c.destination_id!=='string'||!uuid.test(c.destination_id))return false;
  const s=c.scope;if(!keys(s,['kind',...dimensions],['kind']))return false;
  if(s.kind==='user')return Object.keys(s).length===1;
  return s.kind==='restricted'&&dimensions.some(k=>own(s,k))&&dimensions.every(k=>!own(s,k)||(typeof s[k]==='string'&&uuid.test(s[k])));
}
function validRequest(r){
  if(!keys(r,['authorization','action','context','body'])||!validContext(r.context))return false;
  if(r.action==='read_current')return keys(r.body,['record_id'])&&typeof r.body.record_id==='string'&&uuid.test(r.body.record_id);
  return r.action==='search_current'&&keys(r.body,['query'])&&typeof r.body.query==='string'&&r.body.query.length<=512&&!/[\u0000\ud800-\udfff]/u.test(r.body.query);
}
const fail=code=>({status:'error',error:{code}});
function databaseFailure(e){
  if(e?.code==='P0001'&&e.message==='PI15_UNAUTHENTICATED')return 'UNAUTHENTICATED';
  if(e?.code==='42501'&&e.message==='PI15_FORBIDDEN')return 'FORBIDDEN';
  return 'UNAVAILABLE'; // Never expose SQL text, request/token, driver errors or raw diagnostic messages.
}
export function createBoundary({issuer,audience,publicJWKS,connect,maxTokenLifetimeSeconds=300}){
  // This test profile is deliberately not implicitly configurable from process.env or a request.
  assert(typeof issuer==='string'&&issuer.startsWith('https://')&&issuer.length<=200,'TRUSTED_ISSUER_REQUIRED');
  assert(typeof audience==='string'&&audience.length>0&&audience.length<=128,'TRUSTED_AUDIENCE_REQUIRED');
  assert(typeof connect==='function','TRUSTED_CONNECTION_FACTORY_REQUIRED');
  assert(Number.isSafeInteger(maxTokenLifetimeSeconds)&&maxTokenLifetimeSeconds>0&&maxTokenLifetimeSeconds<=3600,'INVALID_SYNTHETIC_LIFETIME');
  const source=structuredClone(publicJWKS);
  assert(keys(source,['keys'])&&Array.isArray(source.keys)&&source.keys.length>0&&source.keys.length<=4,'PUBLIC_JWKS_REQUIRED');
  const keyIds=new Set();
  for(const k of source.keys){
    assert(keys(k,['kty','crv','x','y','kid','alg','use'],['kty','crv','x','y','kid']),'PUBLIC_KEY_FIELDS_ONLY');
    assert(k.kty==='EC'&&k.crv==='P-256'&&(!own(k,'alg')||k.alg==='ES256')&&(!own(k,'use')||k.use==='sig'),'ES256_PUBLIC_KEYS_ONLY');
    assert(typeof k.kid==='string'&&/^[A-Za-z0-9_-]{1,64}$/.test(k.kid)&&!keyIds.has(k.kid),'UNIQUE_PINNED_KEY_ID_REQUIRED');keyIds.add(k.kid);
    for(const p of ['x','y'])assert(typeof k[p]==='string'&&/^[A-Za-z0-9_-]{43}$/.test(k[p])&&Buffer.from(k[p],'base64url').length===32,'INVALID_EC_COORDINATE');
  }
  const jwks=createLocalJWKSet(source);
  async function authenticate(authorization){
    if(typeof authorization!=='string'||authorization.length>8200||!authorization.startsWith('Bearer '))return null;
    const token=authorization.slice(7);
    if(token.length>8192||!/^[-_A-Za-z0-9]+\.[-_A-Za-z0-9]+\.[-_A-Za-z0-9]+$/.test(token))return null;
    try{
      for(const part of token.split('.'))if(Buffer.from(part,'base64url').toString('base64url')!==part)return null;
      const header=decodeProtectedHeader(token);
      if(!keys(header,['alg','kid','typ'])||header.alg!=='ES256'||header.typ!=='JWT'||!keyIds.has(header.kid))return null;
      const verificationOptions={algorithms:['ES256'],issuer,audience,typ:'JWT',requiredClaims:['iss','sub','aud','iat','nbf','exp','session_id'],clockTolerance:0,maxTokenAge:maxTokenLifetimeSeconds};
      const verified=await jwtVerify(token,jwks,verificationOptions);
      const c=verified.payload,now=Math.floor(Date.now()/1000);
      // Keep application claims typed and bounded even if the JOSE library accepts broader JWTs.
      if(c.iss!==issuer||c.aud!==audience||typeof c.sub!=='string'||c.sub.length<1||c.sub.length>128||c.sub.includes('\0')||typeof c.session_id!=='string'||!uuid.test(c.session_id))return null;
      if(!['iat','nbf','exp'].every(k=>Number.isSafeInteger(c[k])&&c[k]>0)||c.iat>now||c.nbf>now||c.exp<=now||c.iat>c.nbf||c.nbf>=c.exp||c.exp-c.iat>maxTokenLifetimeSeconds)return null;
      return {issuer:c.iss,subject:c.sub,session:c.session_id,expires:c.exp}; // Never derive Owner/Actor from claims.
    }catch{return null;}
  }
  return Object.freeze({
    async dispatch(request){
      // Snapshot ordinary parsed inputs before awaits; this is not a hostile same-process Proxy sandbox.
      let r;
      try{
        if(!validRequest(request))return fail('INVALID_REQUEST');
        if(typeof request.authorization!=='string'||request.authorization.length>8200)return fail('UNAUTHENTICATED');
        r=structuredClone(request);
      }catch{return fail('INVALID_REQUEST');}
      const identity=await authenticate(r.authorization);if(!identity)return fail('UNAUTHENTICATED');
      let client,began=false,discard=false;
      try{
        client=await connect();await client.query('BEGIN ISOLATION LEVEL READ COMMITTED');began=true;
        const c=r.context,s=c.scope;
        await client.query('SELECT pi15_entry.bind_verified($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)',
          [identity.issuer,identity.subject,identity.session,String(identity.expires),c.purpose,c.destination_id,s.kind,...dimensions.map(k=>s[k]??null)]);
        const result=r.action==='read_current'
          ?await client.query('SELECT * FROM pi15_entry.read_current($1)',[r.body.record_id])
          :await client.query('SELECT * FROM pi15_entry.search_current($1)',[r.body.query]);
        await client.query('SELECT pi15_entry.clear_context()');
        const end=await client.query('COMMIT');if(end.command!=='COMMIT')throw new Error('ABORTED_TRANSACTION');began=false;
        if(r.action==='read_current'&&result.rows.length===0)return fail('NOT_FOUND');
        return {status:'ok',rows:result.rows}; // Experimental projection, NOT an API 0.1 response DTO.
      }catch(e){
        discard=Boolean(client);
        if(client&&began)try{const rollback=await client.query('ROLLBACK');discard=rollback.command!=='ROLLBACK';}catch{}
        return fail(databaseFailure(e));
      }finally{if(client)try{await client.release(discard?new Error('PI15_DISCARD_CONNECTION'):undefined);}catch{}}
    }
  });
}
