#!/usr/bin/env node
/** PI-1.19: bounded OFFLINE outcome-history model verification. Starts NO database or service. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url)),base='contracts/governance/outcome-history/';
const model=base+'model.mjs',fixtures=base+'fixtures.mjs',tests=base+'test.mjs',runner='scripts/verify_pi119.mjs';
const context=['docs/architecture/PI_1_3_DATA_PROTECTION.md','contracts/postgres/governance/control.sql','contracts/postgres/coordination/local.sql',
  'contracts/postgres/fencing/fence.sql','contracts/postgres/reconciliation/control.sql','contracts/postgres/reconciliation/local.sql'];
const modules=[model,fixtures,tests,runner],inputs=[...modules,...context],ids=Array.from({length:30},(_,i)=>'O'+String(i+1).padStart(2,'0'));
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=where=>Object.fromEntries(inputs.map(f=>{const p=path.join(where,f);assert(fs.lstatSync(p).isFile(),'NONREGULAR_PUBLIC_INPUT');return[f,hash(p)];}));
const report={scope:'PI-1.19 versioned terminal outcome history contract and bounded synchronous in-memory model ONLY; NOT PostgreSQL cancellation, distributed attestation, Auth or currentness',
  status:'running',started_utc:new Date().toISOString(),environment:{platform:process.platform,arch:process.arch,node:process.version,external_dependencies:[],install_or_lifecycle:false},
  input_policy:'Four new Node modules and six unchanged public context specifications/SQL files only. Context SQL is hashed/copied, NEVER executed. Built-in Node modules only. No install, DB, network, user data or resources.',
  evidence_policy:'O01-O30 are OFFLINE MODEL methods. Schedules are exactly the declared finite Cartesian set; not all protocol states/interleavings, a formal proof, actual SQL concurrency/COMMIT/durability or a coverage/security audit. Atomic actions, cooperative Owner exclusion, authoritative current original target/history and an external authorization/issuer remain premises. Object handles are in-process model identities only.',
  runner_controls:[],exclusions:['actual PG methods/cancel API, migrations, existing/fresh database operations, generation switch or live cutover',
    'cross-process rollback certificates/admission issuer, actual authentication/current authorization or hostile privileged host/SQL isolation',
    'distributed durability, natural network faults, independent failure/recovery/permission domains, external current-head or anti-rollback proof',
    'wire API/HTTP/MCP/business/expected-version/full no-op/Source/Evidence integration, receipt issuance or real pending clearance',
    'real memory/private checkpoint/conversation/user devices/models/companion experience/retention or marker retirement',
    'unbounded model checking/formal verification, OS sandbox, hard CPU/memory governance or supply-chain/security audit',
    'cloud/cost/resources/Actions/Ready/merge/deploy/sync, M01-M10/whole PI-1/G03/P-03/R acceptance']};
let directory,identity,marker,reportPath,activeChild,interrupted=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{interrupted=true;if(activeChild?.pid)try{process.kill(-activeChild.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}});
function owned(){const s=fs.lstatSync(directory);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(directory,'owned-by-this-run'),'utf8'),marker,'RUNNER_MARKER_CHANGED');}
function inventory(source){const found=[...source.matchAll(/^test\('(O\d{2}) [^']+',\(\)=>\{/gm)].map(m=>m[1]);assert(found.length,'EMPTY_INVENTORY');assert.equal(new Set(found).size,found.length,'DUPLICATE_INVENTORY');assert.deepEqual(found,ids,'INVENTORY_DRIFT');return found;}
function summary(text,expected=ids,allowFailures=false){
  const count=name=>{const found=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm'))];assert.equal(found.length,1,'MISSING_TAP_SUMMARY');return Number(found[0][1]);};
  const s={unit:'node_offline_terminal_outcome_model_methods',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
  assert.equal(s.total,expected.length,'TEST_COUNT_MISMATCH');assert.equal(s.cancelled+s.skipped+s.todo,0,'NONPASS_TESTS');assert.deepEqual([...text.matchAll(/^# Subtest: (O\d{2}) /gm)].map(m=>m[1]),expected,'DISCOVERY_MISMATCH');
  assert.equal(s.passed+s.failed,s.total,'INCOMPLETE_TESTS');if(!allowFailures)assert.equal(s.failed,0,'TEST_SUITE_FAILED');return s;
}
function metadata(text){const found=[...text.matchAll(/^# PI119_MODEL (.+)$/gm)];assert.equal(found.length,1,'MODEL_METADATA_MISSING');const m=JSON.parse(found[0][1]);
  assert.equal(m.kind,'offline_synchronous_in_memory_model_only');assert.equal(m.max_attempts,8);assert.equal(m.actual_postgres_methods,0);
  assert.equal(m.actual_cancellation_or_recovery,false);assert.equal(m.currentness_proven,false);assert.equal(m.authorization_granted,false);return m;
}
async function run(args,expected=0){
  owned();assert(!interrupted,'VERIFICATION_INTERRUPTED');
  const child=spawn(process.execPath,args,{cwd:directory,env:{PATH:path.dirname(process.execPath)+':/usr/bin:/bin',HOME:path.join(directory,'home'),TMPDIR:directory,
    LANG:'C',LC_ALL:'C',TZ:'UTC',NODE_OPTIONS:'',NODE_DISABLE_COMPILE_CACHE:'1'},detached:true,stdio:['ignore','pipe','pipe']});
  activeChild=child;let stdout='',stderr='',fault;
  const kill=()=>{if(child.pid)try{process.kill(-child.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')fault='PROCESS_GROUP_CLEANUP_FAILED';}};
  const timer=setTimeout(()=>{fault='CHILD_TIMEOUT';kill();},90000);
  const collect=(out,b)=>{if(out)stdout+=b.toString('utf8');else stderr+=b.toString('utf8');if(stdout.length+stderr.length>4*1024*1024){fault='CHILD_OUTPUT_BUDGET';kill();}};
  child.stdout.on('data',b=>collect(true,b));child.stderr.on('data',b=>collect(false,b));
  const result=await new Promise(resolve=>{child.once('error',()=>{fault='CHILD_SPAWN_FAILED';resolve({status:null,signal:null});});child.once('close',(status,signal)=>resolve({status,signal}));});
  clearTimeout(timer);activeChild=undefined;
  if(child.pid)try{process.kill(-child.pid,0);fault??='CHILD_LEFT_PROCESS_GROUP';kill();}catch(e){if(e.code!=='ESRCH')fault??='PROCESS_GROUP_INSPECTION_FAILED';}
  assert(!interrupted,'VERIFICATION_INTERRUPTED');assert.equal(fault,undefined,fault);if(result.signal||result.status!==expected)process.stderr.write(stdout+stderr);
  assert.equal(result.signal,null,'CHILD_SIGNAL');assert.equal(result.status,expected,'CHILD_EXIT_MISMATCH');assert.equal(stderr,'','UNEXPECTED_CHILD_STDERR');return{...result,stdout};
}
const replaceOnce=(text,from,to)=>{assert.equal(text.split(from).length,2,'MUTATION_ANCHOR_DRIFT');return text.replace(from,to);};
async function mutation(change,fn){owned();const p=path.join(directory,model),original=fs.readFileSync(p,'utf8'),next=change(original);assert.notEqual(next,original);
  try{fs.writeFileSync(p,next);return await fn();}finally{owned();fs.writeFileSync(p,original);}}
try{
  if(process.argv.length===4&&process.argv[2]==='--report'){assert.equal(path.resolve(process.argv[3]),path.join(root,'docs/verification/pi119-validation.json'),'REPORT_PATH_NOT_ALLOWED');reportPath=path.resolve(process.argv[3]);}else assert.equal(process.argv.length,2,'USAGE_ERROR');
  assert.equal(process.platform,'linux');assert.equal(process.arch,'x64');assert(Number(process.versions.node.split('.')[0])>=22);assert(process.getuid()!==0,'NONROOT_REQUIRED');fs.accessSync(process.execPath,fs.constants.X_OK);
  for(const dir of new Set(inputs.flatMap(f=>{const parts=path.dirname(f).split('/');return parts.map((_,i)=>parts.slice(0,i+1).join('/'));})))assert(fs.lstatSync(path.join(root,dir)).isDirectory(),'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length,10);report.inputs_sha256=fingerprints(root);report.input_groups={executed_or_syntax_modules:modules,hashed_context_never_executed:context};
  report.environment.node_executable_sha256=hash(process.execPath);
  directory=fs.mkdtempSync('/tmp/pi119-verify-');fs.chmodSync(directory,0o700);identity=fs.lstatSync(directory);marker=randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(directory,'owned-by-this-run'),marker,{mode:0o600,flag:'wx'});fs.mkdirSync(path.join(directory,'home'),{mode:0o700});
  for(const f of inputs){const target=path.join(directory,f);fs.mkdirSync(path.dirname(target),{recursive:true});fs.copyFileSync(path.join(root,f),target);}
  for(const f of modules)await run(['--check',f]);report.syntax={checked_modules:modules.length};const source=fs.readFileSync(path.join(directory,tests),'utf8');inventory(source);
  const args=['--test','--test-concurrency=1','--test-reporter=tap',tests],formal=await run(args);report.suite=summary(formal.stdout);report.model=metadata(formal.stdout);
  assert.deepEqual(report.model.enumeration,{attempts_at_most:2,per_attempt_action_permutations:24,execution_decisions:2,control_decisions:2,local_epoch_range:[1,3],
    schedules:9216,attempts_registered:11616,accepted_steps:25410,rejected_steps:21054,waits:3872,second_attempt_blocked:6816,aligned_final:625,pending_final:8591},'MODEL_ENUMERATION_DRIFT');
  async function tiny(name,content,exit,error,expectedIds=ids){const f=name+'.test.mjs';fs.writeFileSync(path.join(directory,f),content);const child=await run(['--test','--test-reporter=tap',f],exit);
    assert.throws(()=>summary(child.stdout,expectedIds),e=>e instanceof assert.AssertionError&&e.message.includes(error));report.runner_controls.push({name,kind:'actual_node_process',observed_exit:child.status,detected:error});}
  await tiny('empty_test_discovery','',0,'TEST_COUNT_MISMATCH');
  assert.throws(()=>inventory(source+"\ntest('O01 duplicate method',()=>{});\n"),e=>e.message.includes('DUPLICATE_INVENTORY'));
  report.runner_controls.push({name:'duplicate_literal_inventory',kind:'inventory_check_only',detected:'DUPLICATE_INVENTORY'});
  await tiny('unexpected_test_count',"import test from 'node:test';test('synthetic one',()=>{});\n",0,'TEST_COUNT_MISMATCH');
  await tiny('failed_assertion_is_not_pass',"import test from 'node:test';import assert from 'node:assert/strict';test('O01 synthetic fail',()=>assert.fail());\n",1,'TEST_SUITE_FAILED',['O01']);
  await tiny('skip_is_not_pass',"import test from 'node:test';test.skip('O01 synthetic skip',()=>{});\n",0,'NONPASS_TESTS',['O01']);
  async function negative(name,change,required){
    report.in_progress_control={name};const child=await mutation(change,()=>run(args,1)),s=summary(child.stdout,ids,true);assert(s.failed>0,'MUTATION_SURVIVED');metadata(child.stdout);
    const failed=[...child.stdout.matchAll(/^not ok \d+ - (O\d{2}) /gm)].map(m=>m[1]);report.in_progress_control.failed_method_ids=failed;report.in_progress_control.required_observations=[];
    for(const id of required){const block=child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0],code=block?.match(/^  code: '([A-Z0-9_]+)'$/m)?.[1]??'MISSING';
      report.in_progress_control.required_observations.push({id,code});assert.equal(code,'ERR_ASSERTION','EXPECTED_CONTENT_ASSERTION_MISSING');}
    report.runner_controls.push({name,kind:'temporary_js_mutation_offline_model_only',observed_exit:child.status,failed_methods:s.failed,failed_method_ids:failed,required_assertion_failures:required});delete report.in_progress_control;
  }
  await negative('couple_terminal_sequence_to_effect_count',s=>replaceOnce(s,'local.terminal_seq=row.attempt_seq;','local.terminal_seq=local.intents.filter(x=>x.state===\'COMMITTED\').length;'),['O03']);
  await negative('let_observations_settle_control',s=>replaceOnce(s,"    return immutable({model_only:true,disposition:'NO_SETTLEMENT_EVIDENCE',authorization_granted:false});","    control.settled_seq=control.reserved_seq;\n    return immutable({model_only:true,disposition:'NO_SETTLEMENT_EVIDENCE',authorization_granted:false});"),['O05','O17']);
  await negative('close_without_a_later_fence',s=>replaceOnce(s,"requireModel(a.local_epoch>r.execution_epoch,'MODEL_NO_CLOSURE_EVIDENCE');nextLocal(r);",'nextLocal(r);'),['O06']);
  await negative('invent_missing_registered_intent',s=>replaceOnce(s,'requireModel(x&&equal(x,r,baseFields));return x;','requireModel(!x||equal(x,r,baseFields));return x??pending(pick(r,baseFields));'),['O05','O30']);
  await negative('omit_live_side_epoch_check',s=>replaceOnce(s,"    requireModel(a[side+'_epoch']===epochs[side],'MODEL_ADMISSION_REJECTED');return a;",'    return a;'),['O09']);
  await negative('upgrade_original_execution_epoch',s=>replaceOnce(s,"requireModel(a.local_epoch===r.execution_epoch,'MODEL_ADMISSION_REJECTED');nextLocal(r);",'nextLocal(r);'),['O09']);
  await negative('forget_terminal_key_lookup',s=>replaceOnce(s,'const old=control.attempts.find(r=>lookup(r)===lookup(f));',"const old=control.attempts.find(r=>r.state==='PENDING'&&lookup(r)===lookup(f));"),['O16']);
  await negative('omit_original_reservation_binding',s=>replaceOnce(s,'requireModel(found&&equal(found,r,baseFields));return found;','requireModel(found);return found;'),['O10']);
  await negative('allow_another_control_pending',s=>replaceOnce(s,"    requireModel(control.reserved_seq===control.settled_seq,'MODEL_BUSY');\n",''),['O05','O17']);
  await negative('omit_local_owner_exclusion',s=>replaceOnce(s,"const freeLocal=()=>requireModel(localOwner===null,'MODEL_BUSY');",'const freeLocal=()=>{};'),['O07']);
  await negative('advance_fence_while_old_owner_held',s=>replaceOnce(s,"    if((side==='local'?localOwner:controlOwner)!==null)return immutable({model_only:true,disposition:'WAIT',epoch:epochs[side]});\n",''),['O07','O14']);
  await negative('release_local_owner_before_control_commit',s=>replaceOnce(s,"    proof(h);requireModel(controlOwner===null,'MODEL_BUSY');proofs.delete(h);localOwner=null;",'    proof(h);proofs.delete(h);localOwner=null;'),['O14']);
  const confirmation="    if(d==='COMMIT'){\n      const old=control.attempts[c.row.attempt_seq-1];";
  await negative('pretend_control_commit_without_persistence',s=>replaceOnce(s,confirmation,"    if(false){\n      const old=control.attempts[c.row.attempt_seq-1];"),['O02','O03']);
  await negative('treat_control_rollback_as_commit',s=>replaceOnce(s,confirmation,"    if(true){\n      const old=control.attempts[c.row.attempt_seq-1];"),['O14','O17']);
  await negative('confirm_behind_a_later_pending_head',s=>replaceOnce(s,'    requireModel(control.reserved_seq===r.attempt_seq);\n',''),['O23']);
  await negative('omit_contiguous_sequence_check',s=>replaceOnce(s,'requireModel(r.attempt_seq===i+1&&r.previous_digest===previous);','requireModel(r.previous_digest===previous);'),['O20']);
  await negative('omit_used_key_uniqueness_check',s=>replaceOnce(s,'requireModel(!keys.has(lookup(r))&&!reservations.has(r.reservation_id));','requireModel(!reservations.has(r.reservation_id));'),['O20']);
  await negative('omit_paired_original_result_binding',s=>replaceOnce(replaceOnce(s,'requireModel(equal(a,b,baseFields)&&b.execution_epoch<=e.local);','requireModel(b.execution_epoch<=e.local);'),"      if(a.state!=='PENDING')requireModel(equal(a,b,resultFields));\n",''),['O24']);
  await negative('omit_request_digest_from_terminal_chain',s=>replaceOnce(s,'...baseFields.map(k=>String(row[k]))',"...baseFields.filter(k=>k!=='request_digest').map(k=>String(row[k]))"),['O21']);
  await negative('promote_alignment_to_currentness_and_authorization',s=>replaceOnce(s,'      currentness_proven:false,authorization_granted:false});\n  }catch(e){','      currentness_proven:aligned,authorization_granted:aligned});\n  }catch(e){'),['O22']);
  assert.equal(report.runner_controls.length,25,'CONTROL_INVENTORY_DRIFT');assert.deepEqual(fingerprints(root),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');
  assert.deepEqual(fingerprints(directory),report.inputs_sha256,'STAGED_INPUT_CHANGED');assert.equal(hash(process.execPath),report.environment.node_executable_sha256,'NODE_EXECUTABLE_CHANGED');report.input_fingerprints_unchanged=true;report.status='passed';
}catch(e){report.status='failed';report.failure=e instanceof assert.AssertionError?e.message.split('\n')[0]:'VALIDATION_RUNNER_ERROR';process.exitCode=1;}
finally{
  try{if(directory){owned();fs.rmSync(directory,{recursive:true});report.temporary_runner_cleanup='completed';}else report.temporary_runner_cleanup='not_started';}
  catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}
  report.finished_utc=new Date().toISOString();
  if(reportPath){assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(),'REPORT_PARENT_LINK_NOT_ALLOWED');if(fs.existsSync(reportPath))assert(fs.lstatSync(reportPath).isFile(),'REPORT_LINK_NOT_ALLOWED');fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');}
  console.log(JSON.stringify(report,null,2));
}
