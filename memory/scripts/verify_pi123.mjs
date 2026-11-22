#!/usr/bin/env node
/** PI-1.23 OFFLINE reference-model verification ONLY. No database, network, install or service. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url)),base='contracts/governance/recovery-admission/';
const model=base+'model.mjs',fixtures=base+'fixtures.mjs',tests=base+'test.mjs',runner='scripts/verify_pi123.mjs';
const frozenModules=['contracts/governance/outcome-history/model.mjs','contracts/governance/outcome-history/fixtures.mjs'];
const context=['docs/architecture/PI_1_3_DATA_PROTECTION.md','docs/architecture/PI_1_3_RELEASE_GATES.md',
  'contracts/postgres/terminal-confirmation/control.sql','contracts/postgres/terminal-confirmation/reconciler.mjs',
  'contracts/postgres/settlement-observation/supervisor.mjs','contracts/postgres/settlement-observation/control.sql',
  'contracts/postgres/settlement-observation/identity.sql','contracts/postgres/settlement-observation/local.sql'];
const modules=[model,fixtures,tests,runner,...frozenModules],inputs=[...modules,...context],ids=Array.from({length:28},(_,i)=>'A'+String(i+1).padStart(2,'0'));
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=dir=>Object.fromEntries(inputs.map(f=>{const p=path.join(dir,f),s=fs.lstatSync(p);assert(s.isFile()&&!s.isSymbolicLink(),'NONREGULAR_PUBLIC_INPUT');return[f,hash(p)];}));
const report={scope:'PI-1.23 recovery-admission contract and bounded OFFLINE reference model only',status:'running',started_utc:new Date().toISOString(),
  environment:{platform:process.platform,arch:process.arch,node:process.version,external_dependencies:[],install_or_lifecycle:false},
  input_policy:'Four new Node modules plus two frozen PI119 model/fixture modules are copied and syntax checked; tests reuse those two modules. Eight public specifications/SQL/source context files are hashed/copied ONLY, never executed. No previous suite is rerun. README/integration docs are outside these 14 input hashes.',
  evidence_policy:'All A methods and the 120 explicit schedules are OFFLINE IN-MEMORY model evidence. Reconstructed objects share a retained synthetic authority; not real process restart, durable storage, cross-instance enforcement, independent-currentness attestation, old-executor fencing, actual recovery or API permission. A28 deliberately demonstrates that a lying privileged synthetic premise can model-check an obsolete root. All actual currentness/authorization/service flags remain false.',
  runner_controls:[],exclusions:['SQL/PG/database operations, network/services/cloud/resources/costs/install/lifecycle/Actions',
    'real memory/private checkpoints/chat/devices/models/voice/perception or any new data/retention permission',
    'actual cross-process persistence/restarts/locks/leases/CAS/fencing, independent failure/recovery/permission domains or authority authentication',
    'real recovery/cancellation/pending settlement/reexecution/receipt issuance/production API or HTTP/MCP integration',
    'unbounded/model formal proof, performance, hermetic sandbox, hard CPU/memory or supply-chain/security audit',
    'M01-M10/W01-W08, whole PI-1/G03/G07/P-03/R acceptance, Ready/merge/main push/deploy/sync']};
let directory,identity,marker,reportPath,active,interrupted=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{interrupted=true;if(active?.pid)try{process.kill(-active.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}});
function owned(){const s=fs.lstatSync(directory);assert(s.isDirectory()&&!s.isSymbolicLink()&&s.dev===identity.dev&&s.ino===identity.ino&&s.uid===identity.uid,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(directory,'owned-by-this-run'),'utf8'),marker,'RUNNER_MARKER_CHANGED');}
function inventory(source){const found=[...source.matchAll(/^test\('(A\d{2}) [^']+',\(\)=>\{/gm)].map(m=>m[1]);assert(found.length,'EMPTY_INVENTORY');assert.equal(new Set(found).size,found.length,'DUPLICATE_INVENTORY');assert.deepEqual(found,ids,'INVENTORY_DRIFT');return found;}
function summary(text,expected=ids,allowFailures=false){
  const count=n=>{const m=[...text.matchAll(new RegExp(`^# ${n} (\\d+)$`,'gm'))];assert.equal(m.length,1,'MISSING_TAP_SUMMARY');return Number(m[0][1]);};
  const s={unit:'node_offline_recovery_admission_model_methods',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
  assert.equal(s.total,expected.length,'TEST_COUNT_MISMATCH');assert.equal(s.cancelled+s.skipped+s.todo,0,'NONPASS_TESTS');assert.equal(s.passed+s.failed,s.total,'INCOMPLETE_TESTS');
  assert.deepEqual([...text.matchAll(/^# Subtest: (A\d{2}) /gm)].map(m=>m[1]),expected,'DISCOVERY_MISMATCH');if(!allowFailures)assert.equal(s.failed,0,'TEST_SUITE_FAILED');return s;
}
function metadata(text){const m=[...text.matchAll(/^# PI123_MODEL (.+)$/gm)];assert.equal(m.length,1,'MODEL_METADATA_MISSING');const v=JSON.parse(m[0][1]);
  assert.equal(v.kind,'offline_recovery_admission_reference_model_only');assert.equal(v.max_revisions,16);assert.equal(v.actual_postgres_methods,0);
  for(const k of ['actual_process_restart','actual_durable_quarantine','actual_recovery','currentness_proven','authorization_granted','service_allowed'])assert.equal(v[k],false,k);return v;
}
async function run(args,exit=0){
  owned();assert(!interrupted,'VERIFICATION_INTERRUPTED');
  const child=spawn(process.execPath,args,{cwd:directory,detached:true,stdio:['ignore','pipe','pipe'],env:{PATH:path.dirname(process.execPath)+':/usr/bin:/bin',HOME:path.join(directory,'home'),TMPDIR:directory,LANG:'C',LC_ALL:'C',TZ:'UTC',NODE_OPTIONS:'',NODE_DISABLE_COMPILE_CACHE:'1'}});active=child;
  let stdout='',stderr='',failure;
  const kill=()=>{if(child.pid)try{process.kill(-child.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')failure='PROCESS_GROUP_CLEANUP_FAILED';}};
  const timer=setTimeout(()=>{failure='CHILD_TIMEOUT';kill();},15000);
  const collect=(out,b)=>{if(out)stdout+=b.toString('utf8');else stderr+=b.toString('utf8');if(stdout.length+stderr.length>2*1024*1024){failure='CHILD_OUTPUT_BUDGET';kill();}};
  child.stdout.on('data',b=>collect(true,b));child.stderr.on('data',b=>collect(false,b));
  const result=await new Promise(resolve=>{child.once('error',()=>{failure='CHILD_SPAWN_FAILED';resolve({status:null,signal:null});});child.once('close',(status,signal)=>resolve({status,signal}));});
  clearTimeout(timer);active=undefined;
  if(child.pid)try{process.kill(-child.pid,0);failure??='CHILD_LEFT_PROCESS_GROUP';kill();}catch(e){if(e.code!=='ESRCH')failure??='PROCESS_GROUP_INSPECTION_FAILED';}
  assert(!interrupted,'VERIFICATION_INTERRUPTED');assert.equal(failure,undefined,failure);if(result.signal||result.status!==exit)process.stderr.write(stdout+stderr);
  assert.equal(result.signal,null,'CHILD_SIGNAL');assert.equal(result.status,exit,'CHILD_EXIT_MISMATCH');assert.equal(stderr,'','UNEXPECTED_CHILD_STDERR');return{...result,stdout};
}
const once=(text,from,to)=>{assert.equal(text.split(from).length,2,'MUTATION_ANCHOR_DRIFT');return text.replace(from,to);};
async function mutate(change,fn){owned();const p=path.join(directory,model),original=fs.readFileSync(p,'utf8'),next=change(original);assert.notEqual(next,original);try{fs.writeFileSync(p,next);return await fn();}finally{owned();fs.writeFileSync(p,original);}}
try{
  if(process.argv.length===4&&process.argv[2]==='--report'){
    const candidate=path.resolve(process.argv[3]);assert.equal(candidate,path.join(root,'docs/verification/pi123-validation.json'),'REPORT_PATH_NOT_ALLOWED');
    reportPath=candidate; // Assign only AFTER validation: finally must never write to a rejected path.
  }else assert.equal(process.argv.length,2,'USAGE_ERROR');
  assert.equal(process.platform,'linux');assert.equal(process.arch,'x64');assert(Number(process.versions.node.split('.')[0])>=22);assert(process.getuid()!==0,'NONROOT_REQUIRED');fs.accessSync(process.execPath,fs.constants.X_OK);
  for(const d of new Set(inputs.flatMap(f=>{const a=path.dirname(f).split('/');return a.map((_,i)=>a.slice(0,i+1).join('/'));}))){const s=fs.lstatSync(path.join(root,d));assert(s.isDirectory()&&!s.isSymbolicLink(),'NONREGULAR_INPUT_DIRECTORY');}
  assert.equal(inputs.length,14);report.inputs_sha256=fingerprints(root);report.input_groups={new_modules:modules.slice(0,4),frozen_modules_reused:frozenModules,hashed_context_never_executed:context};report.environment.node_executable_sha256=hash(process.execPath);
  directory=fs.mkdtempSync('/tmp/pi123-verify-');fs.chmodSync(directory,0o700);identity=fs.lstatSync(directory);marker=randomBytes(24).toString('hex');fs.writeFileSync(path.join(directory,'owned-by-this-run'),marker,{flag:'wx',mode:0o600});fs.mkdirSync(path.join(directory,'home'),{mode:0o700});
  for(const f of inputs){const dest=path.join(directory,f);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,f),dest);}
  for(const f of modules)await run(['--check',f]);report.syntax={checked_modules:modules.length};const source=fs.readFileSync(path.join(directory,tests),'utf8');inventory(source);
  const args=['--test','--test-concurrency=1','--test-reporter=tap',tests],formal=await run(args);report.suite=summary(formal.stdout);report.model=metadata(formal.stdout);
  assert.deepEqual(report.model.enumeration,{schedules:120,prepared:60,blocked_prepare:60,met:15,blocked_finish:105,restarts:120},'MODEL_ENUMERATION_DRIFT');
  async function tiny(name,source,exit,detected,expected=ids){const file=name+'.test.mjs';fs.writeFileSync(path.join(directory,file),source);const r=await run(['--test','--test-reporter=tap',file],exit);
    assert.throws(()=>summary(r.stdout,expected),e=>e instanceof assert.AssertionError&&e.message.includes(detected));report.runner_controls.push({name,kind:'actual_node_process',observed_exit:r.status,detected});}
  await tiny('empty_discovery','',0,'TEST_COUNT_MISMATCH');
  assert.throws(()=>inventory(source+"\ntest('A01 duplicate',()=>{});\n"),e=>e.message.includes('DUPLICATE_INVENTORY'));report.runner_controls.push({name:'duplicate_literal_inventory',kind:'inventory_check_only',detected:'DUPLICATE_INVENTORY'});
  await tiny('wrong_count',"import test from 'node:test';test('synthetic',()=>{});\n",0,'TEST_COUNT_MISMATCH');
  await tiny('failed_assertion',"import test from 'node:test';import assert from 'node:assert/strict';test('A01 synthetic fail',()=>assert.fail());\n",1,'TEST_SUITE_FAILED',['A01']);
  await tiny('skipped_test',"import test from 'node:test';test.skip('A01 synthetic skip',()=>{});\n",0,'NONPASS_TESTS',['A01']);
  const forbidden=path.join(directory,'forbidden-report.json'),sentinel='offline-sentinel-must-not-be-overwritten\n';
  fs.writeFileSync(forbidden,sentinel,{flag:'wx',mode:0o600});const rejected=await run([runner,'--report',forbidden],1),failure=JSON.parse(rejected.stdout);
  assert.equal(failure.status,'failed');assert.equal(failure.failure,'REPORT_PATH_NOT_ALLOWED');assert.equal(failure.temporary_runner_cleanup,'not_started');assert.equal(fs.readFileSync(forbidden,'utf8'),sentinel,'REJECTED_REPORT_PATH_WAS_WRITTEN');
  report.runner_controls.push({name:'rejected_report_path_never_written_even_in_finally',kind:'actual_node_process',observed_exit:rejected.status,detected:'REPORT_PATH_NOT_ALLOWED',synthetic_sentinel_unchanged:true});
  async function negative(name,change,required){
    report.in_progress_control={name};const r=await mutate(change,()=>run(args,1)),s=summary(r.stdout,ids,true);metadata(r.stdout);assert(s.failed>0,'MUTATION_SURVIVED');
    const failed=[...r.stdout.matchAll(/^not ok \d+ - (A\d{2}) /gm)].map(m=>m[1]);report.in_progress_control.failed_method_ids=failed;
    for(const id of required){const block=r.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0];assert.match(block??'',/^  code: 'ERR_ASSERTION'$/m,'EXPECTED_CONTENT_ASSERTION_MISSING');}
    report.runner_controls.push({name,kind:'temporary_new_model_js_mutation_only',observed_exit:r.status,failed_methods:s.failed,failed_method_ids:failed,required_assertion_failures:required});delete report.in_progress_control;
  }
  await negative('new_authority_defaults_to_clean',s=>once(s,"phase:'UNVERIFIED',available:true,revision:0","phase:'CLEAN',available:true,revision:0"),['A01']);
  await negative('promote_model_to_real_service_permission',s=>once(s,'service_allowed:false','service_allowed:true'),['A01']);
  await negative('omit_authority_availability',s=>once(s,"  requireModel(state.available,'MODEL_AUTHORITY_UNAVAILABLE');\n",''),['A09']);
  await negative('omit_phase_gate',s=>once(s,"  requireModel(state.phase==='CLEAN','MODEL_'+state.phase);\n",''),['A11','A12']);
  await negative('accept_matching_old_candidate_without_checkpoint_binding',s=>once(s,"    requireModel(equal(s,state.checkpoint),'MODEL_CHECKPOINT_MISMATCH');return s;",'    return s;'),['A04','A05']);
  await negative('bypass_structure_and_pending_gates_together',s=>once(once(s,"  requireModel(audit.valid===true,'MODEL_INVALID_HISTORY');\n",''),"return frozen({snapshot,aligned:audit.model_alignment==='ALIGNED'});","return frozen({snapshot,aligned:true});"),['A03','A08']);
  await negative('allow_authority_binding_relabel',s=>once(s,"  requireModel(equal(previous.config,next.config),'MODEL_BINDING_CHANGED');\n",''),['A06']);
  await negative('allow_checkpoint_rollback_and_rehashed_fork',s=>once(s,"  requireModel(next.control.attempts.length>=previous.control.attempts.length\n    &&previous.control.attempts.every((r,i)=>equal(r,next.control.attempts[i]))\n    &&previous.local.intents.every((r,i)=>equal(r,next.local.intents[i])),'MODEL_ROLLBACK_OR_FORK');\n",''),['A19','A20']);
  await negative('allow_checkpoint_epoch_rollback',s=>once(s,"  requireModel(next.epochs.local>=previous.epochs.local&&next.epochs.control>=previous.epochs.control,'MODEL_EPOCH_ROLLBACK');\n",''),['A21']);
  await negative('reuse_stale_prepared_revision',s=>once(s,"        requireModel(original.revision===state.revision,'MODEL_STALE_CHECK');\n",''),['A14']);
  await negative('omit_final_candidate_recheck_together',s=>once(s,"        const snapshot=candidate(value);\n        requireModel(equal(snapshot,original.snapshot),'MODEL_CANDIDATE_CHANGED');\n",''),['A16']);
  await negative('reuse_consumed_ticket',s=>once(s,'        tickets.delete(ticket); // Consume even when the final check fails; no replay after a failed use.\n',''),['A02','A18']);
  await negative('availability_roundtrip_keeps_old_revision',s=>once(s,'      bump(state);state.available=args[0];return inspect();','      state.available=args[0];return inspect();'),['A14']);
  await negative('new_gate_clears_quarantine',s=>once(s,"  requireModel(state!==undefined,'MODEL_AUTHORITY_HANDLE_REQUIRED');","  requireModel(state!==undefined,'MODEL_AUTHORITY_HANDLE_REQUIRED');\n  if(state.phase==='QUARANTINED')state.phase='CLEAN';"),['A11']);
  await negative('observation_clears_quarantine',s=>once(s,"      return output('BLOCKED',{code:'MODEL_NO_CONTINUITY_EVIDENCE'});","      state.phase='CLEAN';return output('BLOCKED',{code:'MODEL_NO_CONTINUITY_EVIDENCE'});"),['A11']);
  await negative('revision_exceeds_declared_bound',s=>once(s,"requireModel(state.revision<MAX_REVISIONS,'MODEL_BOUND_EXCEEDED');",''),['A22']);
  assert.equal(report.runner_controls.length,22,'CONTROL_INVENTORY_DRIFT');assert.deepEqual(fingerprints(root),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');assert.deepEqual(fingerprints(directory),report.inputs_sha256,'COPIED_INPUT_CHANGED');assert.equal(hash(process.execPath),report.environment.node_executable_sha256,'NODE_EXECUTABLE_CHANGED');report.input_fingerprints_unchanged=true;report.status='passed';
}catch(e){report.status='failed';report.failure=e instanceof assert.AssertionError?e.message.split('\n')[0]:'VALIDATION_RUNNER_ERROR';process.exitCode=1;}
finally{
  try{if(directory){owned();fs.rmSync(directory,{recursive:true});report.temporary_runner_cleanup='completed';}else report.temporary_runner_cleanup='not_started';}catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}
  report.finished_utc=new Date().toISOString();
  if(reportPath){const p=fs.lstatSync(path.dirname(reportPath));assert(p.isDirectory()&&!p.isSymbolicLink(),'REPORT_PARENT_LINK_NOT_ALLOWED');if(fs.existsSync(reportPath)){const s=fs.lstatSync(reportPath);assert(s.isFile()&&!s.isSymbolicLink(),'REPORT_LINK_NOT_ALLOWED');}fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');}
  console.log(JSON.stringify(report,null,2));
}
