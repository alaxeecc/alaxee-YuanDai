import { test as nodeTest, after } from 'node:test';
import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';
import { fixture, runtime, jsonResponse, rawResponse, counters, disposeAll, assertEncrypted } from './fixtures.mjs';
import { PROFILE, UNAVAILABLE } from './policy.mjs';
const test = (name, fn) => nodeTest(name,{timeout:20000},fn);
const rejected = async p => assert.rejects(p,e => e.message.includes(UNAVAILABLE) && !e.message.includes('synthetic-refresh-'));
const response = (token, refresh = 'synthetic-rotated-refresh') => ({ access_token:token, refresh_token:refresh, token_type:'bearer',
  expires_in:3600, expires_at:Math.floor(Date.now()/1000)+3600, user:{id:'synthetic-service-only'} });
const near = async f => f.token({exp:Math.floor(Date.now()/1000)+15});
const deferred = () => { let resolve; const promise=new Promise(r=>{resolve=r;});return{promise,resolve}; };
console.log('CUSTODY_LOCAL_META '+JSON.stringify({miniflare:'4.20260730.0',workerd:'1.20260730.1',storage:'actual local DO SQLite',
  auth_transport:'in-process synthetic outboundService, never a real Auth endpoint',cloud:false,production_enrolment:false}));
after(async () => { await disposeAll(); assert.equal(counters().network_denials,0); assert.equal(counters().unexpected_outbound,0);
  assert.equal(counters().open_runtimes,0); console.log('CUSTODY_LOCAL_CLEAN '+JSON.stringify(counters())); });

test('V01 absent configuration is closed; no public token, enrol or reset route exists; other object IDs cannot serve',async()=>{
  const before=counters().synthetic_refresh_calls;
  const r=await runtime(undefined); try {
    await rejected(r.stub.credentials()); assert.equal((await r.meta()).state,'isolated');
    assert.equal((await r.stub.fetch('https://internal.synthetic.invalid/credentials')).status,404);
    assert.equal((await r.mf.dispatchFetch('https://internal.synthetic.invalid/credentials')).status,404);
    assert.equal((await r.mf.dispatchFetch('https://unrouted-driver.synthetic.invalid/',{method:'POST',body:'{}'})).status,404);
    await assert.rejects(r.stub.enrol({})); await assert.rejects(r.stub.reset({}));
  }finally{await r.close();}
  const f=await fixture(), enabled=await runtime(f);try{
    await rejected(enabled.otherCredentials('not-the-singleton'));
    await rejected(enabled.stub.credentials()); assert.equal((await enabled.meta()).version,0);
  }finally{await enabled.close();}
  assert.equal(counters().synthetic_refresh_calls,before);
});

test('V02 active credentials survive a real runtime restart, while SQLite files contain neither plaintext token',async()=>{
  const f=await fixture(), token=await f.token(), before=counters().synthetic_refresh_calls;
  let r=await runtime(f); const directory=r.directory;
  try{
    await r.seed(token); assert.deepEqual(await r.stub.credentials(),{apiKey:f.config.apiKey,gatewayToken:token});
    await rejected(r.stub.credentials({enrol:true}));
    assert.deepEqual(await r.stub.credentials(),{apiKey:f.config.apiKey,gatewayToken:token});
    await r.close(); assertEncrypted(directory,[token,f.refreshToken]);
    r=await runtime(f,{directory}); assert.deepEqual(await r.stub.credentials(),{apiKey:f.config.apiKey,gatewayToken:token});
    assert.equal((await r.meta()).version,1); assert.equal(counters().synthetic_refresh_calls,before);
  }finally{await r.close();}
});

test('V03 pending is durable/visible before outbound; concurrent requests get no old credentials; verified JWT exp wins',async()=>{
  const f=await fixture(), old=await near(f), exp=Math.floor(Date.now()/1000)+240, next=await f.token({exp});
  const entered=deferred(), release=deferred(); let attempts=0;
  let r=await runtime(f,{handler:async input=>{attempts++;assert.equal(input.refresh_token,f.refreshToken);entered.resolve();await release.promise;return jsonResponse(response(next));}});
  const directory=r.directory;
  try{
    await r.seed(old); const running=r.stub.credentials(); const result=running.then(value=>({value}),error=>({error}));
    await Promise.race([entered.promise,result.then(finished=>{throw finished.error??new Error('CUSTODY_EXPECTED_PENDING_DISPATCH');})]);
    const pending=await r.meta(); assert.equal(pending.state,'refresh_pending');assert.equal(pending.version,1);assert.match(pending.op_id,/^[0-9a-f-]{36}$/);
    await Promise.all(Array.from({length:12},()=>rejected(r.stub.credentials()))); assert.equal(attempts,1);
    release.resolve(); const finished=await result;assert(!finished.error);assert.equal(finished.value.gatewayToken,next);
    const done=await r.meta();assert.equal(done.state,'active');assert.equal(done.version,2);assert.equal(done.expires_at,exp);assert.equal(done.op_id,null);
    assert.equal((await r.stub.credentials()).gatewayToken,next);assert.equal(attempts,1);
    await r.close();assertEncrypted(directory,[old,next,f.refreshToken,'synthetic-rotated-refresh']);
    r=await runtime(f,{directory});
    await r.assertCredentialSet(next,'synthetic-rotated-refresh',2);
    assert.equal((await r.stub.credentials()).gatewayToken,next);assert.equal(attempts,1);
  }finally{release.resolve();await r.close();}
});

test('V04 malformed, duplicate, wrong-identity/proof, nonrotating and oversized refresh responses remain pending without retry',async()=>{
  const f=await fixture(), foreign=await fixture();
  const cases=[
    async()=>jsonResponse('{"token_type":"bearer","token_type":"bearer"}'),
    async()=>jsonResponse('{"access_token":'),
    async()=>jsonResponse(response(await foreign.token())),
    async()=>jsonResponse(response(await f.token({iss:'https://foreign.synthetic.invalid/auth/v1'}))),
    async()=>jsonResponse(response(await f.token({sub:'00000000-0000-4000-8000-000000006099'}))),
    async()=>jsonResponse(response(await f.token({role:'authenticated'}))),
    async()=>jsonResponse(response(await f.token({exp:Math.floor(Date.now()/1000)-1}))),
    async()=>jsonResponse(response(await f.token({pi1_gateway:{profile:PROFILE,generation:'00000000-0000-4000-8000-000000006099',credential_epoch:1}}))),
    async()=>jsonResponse(response(await f.token({session_id:'00000000-0000-4000-8000-000000006099'}))),
    async()=>jsonResponse(response(await f.token({pi1_gateway:{profile:PROFILE,generation:f.config.generation,credential_epoch:2}}))),
    async()=>jsonResponse(response(await f.token(),f.refreshToken)),
    async()=>rawResponse('x'.repeat(65537),{status:200,headers:{'content-type':'application/json'}}),
    async()=>rawResponse('synthetic-private-error',{status:503,headers:{'content-type':'application/json'}}),
    async()=>rawResponse(null,{status:302,headers:{location:'https://never-follow.synthetic.invalid/'}}),
  ];
  for(const make of cases){
    let attempts=0;const r=await runtime(f,{handler:async()=>{attempts++;return make();}});
    try{await r.seed(await near(f));await rejected(r.stub.credentials());assert.equal((await r.meta()).state,'refresh_pending');
      await rejected(r.stub.credentials());assert.equal(attempts,1);
    }finally{await r.close();}
  }
});

test('V05 actual SQLite aborts before pending prevent outbound; failure after Auth success preserves pending across restart',async()=>{
  for(const phase of ['pending','completion']){
    const f=await fixture();let attempts=0;
    let r=await runtime(f,{handler:async()=>{attempts++;return jsonResponse(response(await f.token()));}});const directory=r.directory;
    try{
      await r.seed(await near(f));
      const original=(await r.storage.exec('SELECT version,binding,expires_at,nonce,envelope FROM gateway_credentials_v1 WHERE slot=1'))[0];
      const condition=phase==='pending'?"NEW.state='refresh_pending'":"OLD.state='refresh_pending' AND NEW.state='active'";
      await r.storage.exec(`CREATE TRIGGER fixture_write_abort BEFORE UPDATE ON gateway_credentials_v1 WHEN ${condition}
        BEGIN SELECT RAISE(ABORT,'SYNTHETIC_SQLITE_WRITE_FAILURE'); END;`);
      await rejected(r.stub.credentials());assert.equal(attempts,phase==='pending'?0:1);
      const expected=phase==='pending'?'isolated':'refresh_pending';assert.equal((await r.meta()).state,expected);
      assert.deepEqual((await r.storage.exec('SELECT version,binding,expires_at,nonce,envelope FROM gateway_credentials_v1 WHERE slot=1'))[0],original);
      await r.close();r=await runtime(f,{directory});await rejected(r.stub.credentials());assert.equal((await r.meta()).state,expected);
      assert.equal(attempts,phase==='pending'?0:1);
    }finally{await r.close();}
  }
});

test('V06 a late successful refresh cannot overwrite trusted isolation, including after runtime restart',async()=>{
  const f=await fixture(), entered=deferred(), release=deferred();let attempts=0;
  let r=await runtime(f,{handler:async()=>{attempts++;entered.resolve();await release.promise;return jsonResponse(response(await f.token()));}});
  const directory=r.directory;
  try{
    await r.seed(await near(f));const running=r.stub.credentials();const outcome=running.then(value=>({value}),error=>({error}));
    await Promise.race([entered.promise,outcome.then(finished=>{throw finished.error??new Error('CUSTODY_EXPECTED_PENDING_DISPATCH');})]);
    // LOCAL host-only SQL fault/control injection; no equivalent management method exists on the DO.
    await r.storage.exec("UPDATE gateway_credentials_v1 SET state='isolated',op_id=NULL,reason='fixture_control_isolation' WHERE slot=1");
    release.resolve();const finished=await outcome;assert(finished.error);assert.equal(finished.value,undefined);
    assert.equal((await r.meta()).version,1);assert.equal((await r.meta()).state,'isolated');
    await r.close();r=await runtime(f,{directory});await rejected(r.stub.credentials());assert.equal(attempts,1);
  }finally{release.resolve();await r.close();}
});

test('V07 a timed-out refresh is not retried or replaced with the old JWT, even after process/runtime recreation',async()=>{
  const f=await fixture();f.config.timeoutMs=250;let attempts=0;
  let r=await runtime(f,{handler:async()=>{attempts++;await delay(600);return jsonResponse(response(await f.token()));}});const directory=r.directory;
  try{
    await r.seed(await near(f));await rejected(r.stub.credentials());assert.equal((await r.meta()).state,'refresh_pending');
    await delay(650);assert.equal((await r.meta()).state,'refresh_pending');assert.equal(attempts,1);
    await r.close();r=await runtime(f,{directory});await rejected(r.stub.credentials());assert.equal((await r.meta()).state,'refresh_pending');
    assert.equal(attempts,1);
  }finally{await r.close();}
});

test('V08 AEAD tampering or configuration replacement latches isolation; reverting configuration cannot revive old credentials',async()=>{
  for(const cause of ['ciphertext','generation','wrapping-key','disabled']){
    const f=await fixture(), token=await f.token(), original=structuredClone(f.config);
    let r=await runtime(f);const directory=r.directory;
    try{
      await r.seed(token);
      if(cause==='ciphertext')await r.storage.exec("UPDATE gateway_credentials_v1 SET envelope='AAAA'||substr(envelope,5) WHERE slot=1");
      await r.close();
      const configuration=cause==='generation'?{...original,generation:'00000000-0000-4000-8000-000000006098'}
        :cause==='disabled'?{enabled:false}:original;
      const wrappingKey=cause==='wrapping-key'?'AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBA':f.wrappingKey;
      r=await runtime(f,{directory,configuration,wrappingKey});await rejected(r.stub.credentials());assert.equal((await r.meta()).state,'isolated');
      await r.close();r=await runtime(f,{directory,configuration:original});await rejected(r.stub.credentials());assert.equal((await r.meta()).state,'isolated');
    }finally{await r.close();}
  }
});

test('V09 terminating workerd during an outstanding refresh loses the response but preserves the same pending operation across recreation',async()=>{
  const f=await fixture(),entered=deferred(),release=deferred();let attempts=0;
  let r=await runtime(f,{handler:async()=>{attempts++;entered.resolve();await release.promise;return jsonResponse(response(await f.token()));}});
  const directory=r.directory;
  try{
    await r.seed(await near(f));
    const outcome=r.stub.credentials().then(value=>({value}),error=>({error}));
    await Promise.race([entered.promise,outcome.then(finished=>{throw finished.error??new Error('CUSTODY_EXPECTED_PENDING_DISPATCH');})]);
    const pending=await r.meta();assert.equal(pending.state,'refresh_pending');
    // Official Miniflare dispose terminates its owned workerd with SIGKILL; eviction merely waits for active work.
    const start=performance.now();await r.close();assert(performance.now()-start<3000,'TERMINATION_DID_NOT_INTERRUPT_INFLIGHT_WORK');
    const finished=await outcome;assert(finished.error);assert.equal(finished.value,undefined);
    assert.equal(attempts,1);release.resolve();r=await runtime(f,{directory});
    await rejected(r.stub.credentials());assert.deepEqual(await r.meta(),pending);assert.equal(attempts,1);
  }finally{release.resolve();await r.close();}
});

test('V10 full EOF is required: trailing bytes, streamed overflow and a stalled valid JSON prefix never publish or retry',async()=>{
  for(const mode of ['trailing','overflow','stalled-eof']){
    const f=await fixture();f.config.timeoutMs=250;let attempts=0;
    const r=await runtime(f,{handler:async()=>{
      attempts++;let timer;
      const prefix=mode==='overflow'?'x'.repeat(65000):JSON.stringify(response(await f.token()));
      return rawResponse(new ReadableStream({
        start(controller){
          controller.enqueue(new TextEncoder().encode(prefix));
          timer=setTimeout(()=>{try{
            if(mode!=='stalled-eof')controller.enqueue(new TextEncoder().encode(mode==='overflow'?'x'.repeat(1000):'x'));
            controller.close();
          }catch{}},mode==='stalled-eof'?600:20);
        },
        cancel(){clearTimeout(timer);},
      }),{status:200,headers:{'content-type':'application/json'}});
    }});
    try{
      await r.seed(await near(f));const start=performance.now();await rejected(r.stub.credentials());
      if(mode==='stalled-eof')assert(performance.now()-start>=150,'PUBLISHED_BEFORE_FULL_EOF');
      await delay(650);assert.equal((await r.meta()).state,'refresh_pending');assert.equal((await r.meta()).version,1);
      await rejected(r.stub.credentials());assert.equal(attempts,1);
    }finally{await r.close();}
  }
});

test('V11 a correctly signed client-bound active set is isolated before publication or refresh, and cannot revive after restart',async()=>{
  const {completeProfile,parseConfiguration,seal,SINGLETON}=await import('./policy.mjs');
  const client='00000000-0000-4000-8000-000000006097',before=counters().synthetic_refresh_calls;
  for(const [clientId,remaining] of [[client,240],[client,15],['',240],[null,240],[{id:client},240]]){
    const f=await fixture(),exp=Math.floor(Date.now()/1000)+remaining,good=await f.token({exp});
    const token=await f.token({exp,client_id:clientId});
    let r=await runtime(f);const directory=r.directory;
    try{
      await r.seed(good);const active=await r.meta();
      const p=await completeProfile(parseConfiguration(JSON.stringify(f.config)),f.wrappingKey,r.namespace.idFromName(SINGLETON).toString());
      const encrypted=await seal(p,{accessToken:token,refreshToken:f.refreshToken},1,exp);
      // LOCAL host-only corruption of an already seeded set, not a production handoff or a new RPC.
      await r.storage.exec("UPDATE gateway_credentials_v1 SET nonce=?,envelope=? WHERE slot=1 AND state='active' AND version=1",
        encrypted.nonce,encrypted.envelope);
      await r.assertCredentialSet(token,f.refreshToken,1);
      await rejected(r.stub.credentials());
      const isolated=await r.meta();assert.deepEqual(isolated,{...active,state:'isolated',reason:'credential_rejected'});
      await r.assertCredentialSet(token,f.refreshToken,1);assert.equal(counters().synthetic_refresh_calls,before);
      await r.close();r=await runtime(f,{directory});
      await rejected(r.stub.credentials());assert.deepEqual(await r.meta(),isolated);
      await r.assertCredentialSet(token,f.refreshToken,1);assert.equal(counters().synthetic_refresh_calls,before);
    }finally{await r.close();}
  }
});

test('V12 client-bound refresh results never publish or replace the encrypted set; the same pending operation survives restart without retry',async()=>{
  const client='00000000-0000-4000-8000-000000006097';
  for(const clientId of [client,'',null,{id:client}]){
    const f=await fixture(),old=await near(f),next=await f.token({client_id:clientId});let attempts=0;
    let r=await runtime(f,{handler:async()=>{attempts++;return jsonResponse(response(next));}});const directory=r.directory;
    try{
      await r.seed(old);const active=await r.meta();
      await rejected(r.stub.credentials());const pending=await r.meta();
      assert.deepEqual({...pending,op_id:null},{...active,state:'refresh_pending',reason:'refresh_pending'});
      assert.match(pending.op_id,/^[0-9a-f-]{36}$/);assert.equal(attempts,1);
      await r.assertCredentialSet(old,f.refreshToken,1);
      await rejected(r.stub.credentials());assert.deepEqual(await r.meta(),pending);assert.equal(attempts,1);
      await r.close();r=await runtime(f,{directory});
      await rejected(r.stub.credentials());assert.deepEqual(await r.meta(),pending);assert.equal(attempts,1);
      await r.assertCredentialSet(old,f.refreshToken,1);
    }finally{await r.close();}
  }
});

test('V13 an actual SQLite AFTER UPDATE FAIL cannot activate or publish a failed completion, including after restart',async()=>{
  const f=await fixture(),old=await near(f),next=await f.token();let attempts=0,pending;
  let r=await runtime(f,{handler:async()=>{
    attempts++;pending=await r.meta();assert.equal(pending.state,'refresh_pending');assert.equal(pending.version,1);
    assert.match(pending.op_id,/^[0-9a-f-]{36}$/);return jsonResponse(response(next));
  }});const directory=r.directory;
  try{
    await r.seed(old);
    const original=(await r.storage.exec('SELECT version,binding,expires_at,nonce,envelope FROM gateway_credentials_v1 WHERE slot=1'))[0];
    // LOCAL host-only SQL fault: unlike ABORT, FAIL need not undo changes already made by the statement.
    await r.storage.exec(`CREATE TRIGGER fixture_completion_after_fail AFTER UPDATE ON gateway_credentials_v1
      WHEN OLD.state='refresh_pending' AND NEW.state='active'
      BEGIN SELECT RAISE(FAIL,'SYNTHETIC_SQLITE_COMPLETION_AFTER_WRITE_FAILURE'); END;`);
    await rejected(r.stub.credentials());assert.equal(attempts,1);
    if((await r.meta()).state==='active'){
      // Red-path diagnostic only: demonstrate actual publication and persistence, then explicitly fail.
      assert.equal((await r.stub.credentials()).gatewayToken,next);
      await r.close();r=await runtime(f,{directory});
      assert.equal((await r.stub.credentials()).gatewayToken,next);
      assert.fail('CUSTODY_COMPLETION_WRITE_FAILED_BUT_NEW_SET_PUBLISHED_AND_SURVIVED_RESTART');
    }
    assert.deepEqual(await r.meta(),pending);
    assert.deepEqual((await r.storage.exec('SELECT version,binding,expires_at,nonce,envelope FROM gateway_credentials_v1 WHERE slot=1'))[0],original);
    await r.assertCredentialSet(old,f.refreshToken,1);
    await rejected(r.stub.credentials());assert.deepEqual(await r.meta(),pending);assert.equal(attempts,1);
    await r.close();r=await runtime(f,{directory});
    await rejected(r.stub.credentials());assert.deepEqual(await r.meta(),pending);assert.equal(attempts,1);
    await r.assertCredentialSet(old,f.refreshToken,1);
  }finally{await r.close();}
});

function completedSetMustMatch(name,column){
  test(name,async()=>{
    assert(['nonce','envelope'].includes(column));
    const f=await fixture(),old=await near(f),next=await f.token();let attempts=0,active,pending;
    let r=await runtime(f,{handler:async()=>{
      attempts++;pending=await r.meta();
      assert.deepEqual({...pending,op_id:null},{...active,state:'refresh_pending',reason:'refresh_pending'});
      assert.match(pending.op_id,/^[0-9a-f-]{36}$/);return jsonResponse(response(next));
    }});const directory=r.directory;
    try{
      await r.seed(old);active=await r.meta();
      const original=(await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0];
      // LOCAL host-only post-write fault: keep valid row shape/metadata and a successful statement,
      // but deterministically change one base64url character of the completed encrypted set.
      await r.storage.exec(`CREATE TRIGGER fixture_completion_rewrite_${column} AFTER UPDATE ON gateway_credentials_v1
        WHEN OLD.state='refresh_pending' AND NEW.state='active'
        BEGIN UPDATE gateway_credentials_v1 SET ${column}=
          (CASE substr(NEW.${column},1,1) WHEN 'A' THEN 'B' ELSE 'A' END)||substr(NEW.${column},2)
          WHERE slot=NEW.slot; END;`);
      const finished=await r.stub.credentials().then(value=>({value}),error=>({error}));
      assert.equal(attempts,1);
      if(!finished.error){
        // Red-path diagnostic only: actual release despite a different persisted set, then explicit failure.
        assert.deepEqual(finished.value,{apiKey:f.config.apiKey,gatewayToken:next});
        const stored=await r.meta();assert.equal(stored.state,'active');assert.equal(stored.version,2);
        await assert.rejects(r.assertCredentialSet(next,'synthetic-rotated-refresh',2));
        await r.close();r=await runtime(f,{directory});
        await rejected(r.stub.credentials());assert.equal((await r.meta()).state,'isolated');assert.equal(attempts,1);
        assert.fail(`CUSTODY_COMPLETION_PUBLISHED_WITH_MISMATCHED_PERSISTED_${column.toUpperCase()}`);
      }
      assert.equal(finished.value,undefined);
      assert(finished.error.message.includes(UNAVAILABLE));assert(!finished.error.message.includes('synthetic-refresh-'));
      const expected={...original,state:'refresh_pending',op_id:pending.op_id,reason:'refresh_pending'};
      assert.deepEqual(await r.meta(),pending);
      assert.deepEqual((await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0],expected);
      await r.assertCredentialSet(old,f.refreshToken,1);
      await rejected(r.stub.credentials());assert.deepEqual(await r.meta(),pending);assert.equal(attempts,1);
      await r.close();assertEncrypted(directory,[old,next,f.refreshToken,'synthetic-rotated-refresh']);
      r=await runtime(f,{directory});await rejected(r.stub.credentials());
      assert.deepEqual(await r.meta(),pending);
      assert.deepEqual((await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0],expected);
      await r.assertCredentialSet(old,f.refreshToken,1);assert.equal(attempts,1);
    }finally{await r.close();}
  });
}
completedSetMustMatch('V14 a successful completion cannot release credentials if an AFTER UPDATE changes the persisted nonce','nonce');
completedSetMustMatch('V15 a successful completion cannot release credentials if an AFTER UPDATE changes the persisted envelope','envelope');

function pendingSetMustMatch(name,column){
  test(name,async()=>{
    assert(['nonce','envelope'].includes(column));
    const f=await fixture(),old=await near(f);let attempts=0,original,dispatched;
    const handler=async input=>{
      attempts++;assert.equal(input.refresh_token,f.refreshToken);
      dispatched=(await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0];
      return rawResponse(null,{status:503});
    };
    let r=await runtime(f,{handler});const directory=r.directory;
    try{
      await r.seed(old);original=(await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0];
      // LOCAL host-only pending-write fault: the statement succeeds with valid metadata,
      // but the retained old encrypted set must still match BEFORE any external refresh dispatch.
      await r.storage.exec(`CREATE TRIGGER fixture_pending_rewrite_${column} AFTER UPDATE ON gateway_credentials_v1
        WHEN OLD.state='active' AND NEW.state='refresh_pending'
        BEGIN UPDATE gateway_credentials_v1 SET ${column}=
          (CASE substr(NEW.${column},1,1) WHEN 'A' THEN 'B' ELSE 'A' END)||substr(NEW.${column},2)
          WHERE slot=NEW.slot; END;`);
      const finished=await r.stub.credentials().then(value=>({value}),error=>({error}));
      assert.equal(finished.value,undefined);assert(finished.error?.message.includes(UNAVAILABLE));
      assert(!finished.error.message.includes('synthetic-refresh-'));
      if(attempts>0){
        // Red-path diagnostic only: dispatch crossed a mismatched persisted-set barrier. Never count this as passing.
        assert.equal(attempts,1);assert.match(dispatched.op_id,/^[0-9a-f-]{36}$/);
        const damaged={...original,state:'refresh_pending',op_id:dispatched.op_id,reason:'refresh_pending',
          [column]:(original[column][0]==='A'?'B':'A')+original[column].slice(1)};
        assert.deepEqual(dispatched,damaged);
        assert.deepEqual((await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0],damaged);
        await assert.rejects(r.assertCredentialSet(old,f.refreshToken,1));
        await rejected(r.stub.credentials());assert.equal(attempts,1);
        await r.close();assertEncrypted(directory,[old,f.refreshToken]);r=await runtime(f,{directory,handler});
        await rejected(r.stub.credentials());assert.equal(attempts,1);
        assert.deepEqual((await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0],damaged);
        assert.fail(`CUSTODY_REFRESH_DISPATCHED_WITH_MISMATCHED_PERSISTED_${column.toUpperCase()}`);
      }
      assert.equal(attempts,0);assert.equal(dispatched,undefined);
      const isolated={...original,state:'isolated',reason:'credential_rejected'};
      assert.deepEqual((await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0],isolated);
      await r.assertCredentialSet(old,f.refreshToken,1);
      await rejected(r.stub.credentials());assert.equal(attempts,0);
      assert.deepEqual((await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0],isolated);
      await r.close();assertEncrypted(directory,[old,f.refreshToken]);r=await runtime(f,{directory,handler});
      await rejected(r.stub.credentials());assert.equal(attempts,0);
      assert.deepEqual((await r.storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0],isolated);
      await r.assertCredentialSet(old,f.refreshToken,1);
    }finally{await r.close();}
  });
}
pendingSetMustMatch('V16 no refresh is dispatched if an AFTER UPDATE changes the retained pending nonce','nonce');
pendingSetMustMatch('V17 no refresh is dispatched if an AFTER UPDATE changes the retained pending envelope','envelope');
