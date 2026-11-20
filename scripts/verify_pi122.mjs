#!/usr/bin/env node
/** PI-1.22: live-window exact-xid observation, TWO new synthetic PGs; NOT process-loss recovery. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url)),pg='contracts/postgres/',api='contracts/memory-api/';
const dir=pg+'settlement-observation/',sqlFile=dir+'control.sql',localFile=dir+'local.sql',identityFile=dir+'identity.sql',fixtureFile=dir+'fixtures.mjs',supervisorFile=dir+'supervisor.mjs',tests=dir+'test.mjs';
const inputs=[...['package.json','package-lock.json','prepare.mjs','cluster.mjs','fixtures.mjs','sql/context_fixture.sql','sql/baseline.sql',
 'idempotency/ledger.sql','idempotency/fixtures.mjs','outcome-journal/journal.sql','outcome-journal/fixtures.mjs',
 'terminal-confirmation/control.sql','terminal-confirmation/local.sql','terminal-confirmation/reconciler.mjs','terminal-confirmation/fixtures.mjs',
 'settlement-observation/identity.sql','settlement-observation/control.sql','settlement-observation/local.sql',
 'settlement-observation/supervisor.mjs','settlement-observation/fixtures.mjs','settlement-observation/test.mjs'].map(f=>pg+f),
 ...['package.json','package-lock.json','validate.mjs','v0.1/schema.json','v0.1/operations.json','raw-json/decode.mjs','raw-json/request.mjs','raw-json/fixtures.mjs','idempotency/fingerprint.mjs'].map(f=>api+f),
 'docs/architecture/PI_1_3_DATA_PROTECTION.md','scripts/verify_pi122.mjs'];
const groups=[[pg,{'@embedded-postgres/linux-x64':'17.11.0-beta.19',pg:'8.23.1'}],[api,{ajv:'8.20.0','ajv-formats':'3.0.1'}]];
const ids=Array.from({length:36},(_,i)=>'S'+String(i+1).padStart(2,'0'));
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=where=>Object.fromEntries(inputs.map(f=>{const p=path.join(where,f);assert(fs.lstatSync(p).isFile(),'NONREGULAR_INPUT');return[f,hash(p)];}));
const report={
  "scope": "PI-1.22 own new PI121 instance live-window unknown-settlement supervision: new control session verifies exact original xid8 status plus immutable original reservation/current history; same original local session/Owner must survive; TWO new owned synthetic PGs only",
  "status": "running",
  "input_policy": "Thirty-two public source/design copies, two unchanged development package/lock pairs, installed manifests/JS/JSON/native and Node executable pre/post hashes; no install/lifecycle, existing DB, real data, TCP or cloud. Frozen PI121/120 are reused dependencies, not rerun old suites; P03 is a hashed design reference.",
  "evidence_policy": "S01-S36 actual two-PG component methods, not production recovery or independent currentness. Fresh fixed live connectors, bridge, context/admission issuers, function owners and administrators remain synthetic TCB. ACK discards, driver projections and command-before faults are explicitly controlled; SQL errors, backend termination, lock/savepoint waits and xid8 status are actual PG observations. Persistent fixture-only sequences detect rolled-back DML attempts; the observation path has no confirmation/effect DML. One original local+control plus at most one observer per instance; no process/session-loss lock guarantee or startup recovery.",
  "runner_controls": [],
  "exclusions": [
    "old code/SQL/history/generation/reports/pins modifications, online cutover, installation into existing targets or adoption of old PI121 retained instances",
    "effect/confirm/new reservation/backfill/close/fence inside reobservation; timeout/absence/session loss as rollback proof; freeing pending slots or reusing original keys",
    "complete cancellation/generation/failover/restore, original local session reconnect or durable quarantine/startup/imported-handle recovery",
    "independently authoritative current targets/high watermarks, hostile administrator/connector resistance or different failure/recovery/permission domains",
    "production Auth/admission/bridge/maintenance issuer, peer-COMMIT signatures, global hard resource limits, performance or availability SLA",
    "business expected-version/full no-op, Source/Evidence/user controls/deletion, key custody/rotation/continuity, production retention/compaction",
    "receipt/effect-reference release, business authorization, Memory API/HTTP/MCP/Companion/device/model wiring",
    "real memory/private checkpoint/conversations, cloud/resources/costs/Actions/Ready/merge/deploy/sync",
    "natural network/crash/WAL recovery, naturally truncated xid status, OS/hermetic isolation, security/supply-chain audit or whole PI-1/G03/G07/P-03/R/M01-M10 acceptance"
  ]
};
report.started_utc=new Date().toISOString();report.environment={platform:process.platform,arch:process.arch,node:process.version,nonroot:process.getuid?.()!==0};
let staged,identity,marker,reportPath,activeChild,interrupted=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{interrupted=true;if(activeChild?.pid)try{process.kill(-activeChild.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}});
function owned(){const s=fs.lstatSync(staged);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(staged,'owned-by-this-run'),'utf8'),marker,'RUNNER_MARKER_CHANGED');}
function inventory(source){const found=[...source.matchAll(/^test\('(S\d{2}) [^']+',async\(\)=>\{/gm)].map(m=>m[1]);assert(found.length,'EMPTY_INVENTORY');assert.equal(new Set(found).size,found.length,'DUPLICATE_INVENTORY');assert.deepEqual(found,ids,'INVENTORY_DRIFT');return found;}
function summary(text,expected=ids,allowFailures=false){
  const count=name=>{const found=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm') )];assert.equal(found.length,1,'MISSING_TAP_SUMMARY');return Number(found[0][1]);};
  const s={unit:'node_actual_two_pg_settlement_observation_methods',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
  assert.equal(s.total,expected.length,'TEST_COUNT_MISMATCH');assert.equal(s.cancelled+s.skipped+s.todo,0,'NONPASS_TESTS');assert.deepEqual([...text.matchAll(/^# Subtest: (S\d{2}) /gm)].map(m=>m[1]),expected,'DISCOVERY_MISMATCH');
  assert.equal(s.passed+s.failed,s.total,'INCOMPLETE_TESTS');if(!allowFailures)assert.equal(s.failed,0,'TEST_SUITE_FAILED');return s;
}
function metadata(text){const found=[...text.matchAll(/^# PI122_META (.+)$/gm)];assert.equal(found.length,1,'ENGINE_METADATA_MISSING');return JSON.parse(found[0][1]);}
async function run(args,expected=0){
  owned();assert(!interrupted,'VERIFICATION_INTERRUPTED');
  const env={PATH:path.dirname(process.execPath)+':/usr/bin:/bin',HOME:path.join(staged,'home'),TMPDIR:staged,LANG:'C',LC_ALL:'C',TZ:'UTC',NODE_OPTIONS:'',NODE_DISABLE_COMPILE_CACHE:'1'};
  const child=spawn(process.execPath,args,{cwd:staged,env,detached:true,stdio:['ignore','pipe','pipe']});activeChild=child;let stdout='',stderr='',fault;
  const kill=()=>{if(child.pid)try{process.kill(-child.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')fault='PROCESS_GROUP_CLEANUP_FAILED';}};
  const timer=setTimeout(()=>{fault='CHILD_TIMEOUT';kill();},90000);
  const collect=(out,b)=>{if(out)stdout+=b.toString('utf8');else stderr+=b.toString('utf8');if(stdout.length+stderr.length>4*1024*1024){fault='CHILD_OUTPUT_BUDGET';kill();}};
  child.stdout.on('data',b=>collect(true,b));child.stderr.on('data',b=>collect(false,b));
  const result=await new Promise(resolve=>{child.once('error',()=>{fault='CHILD_SPAWN_FAILED';resolve({status:null,signal:null});});child.once('close',(status,signal)=>resolve({status,signal}));});clearTimeout(timer);activeChild=undefined;
  if(child.pid)try{process.kill(-child.pid,0);fault??='CHILD_LEFT_PROCESS_GROUP';kill();}catch(e){if(e.code!=='ESRCH')fault??='PROCESS_GROUP_INSPECTION_FAILED';}
  assert(!interrupted,'VERIFICATION_INTERRUPTED');assert.equal(fault,undefined,fault);if(result.signal||result.status!==expected)process.stderr.write(stdout+stderr);
  assert.equal(result.signal,null,'CHILD_SIGNAL');assert.equal(result.status,expected,'CHILD_EXIT_MISMATCH');assert.equal(stderr,'','UNEXPECTED_CHILD_STDERR');return{...result,stdout};
}
function replaceOnce(text,from,to){assert.equal(text.split(from).length,2,'MUTATION_ANCHOR_DRIFT');return text.replace(from,to);}
async function mutated(file,change,fn){owned();assert([sqlFile,localFile,identityFile,fixtureFile,supervisorFile].includes(file));const p=path.join(staged,file),original=fs.readFileSync(p,'utf8'),next=change(original);assert.notEqual(original,next);try{fs.writeFileSync(p,next);return await fn();}finally{owned();fs.writeFileSync(p,original);}}
const installedPaths=[];
function runtimeHashes(){const result={};function walk(dir){for(const name of fs.readdirSync(dir).sort()){const p=path.join(dir,name),s=fs.lstatSync(p);assert(!s.isSymbolicLink(),'DEPENDENCY_RUNTIME_LINK');if(s.isDirectory())walk(p);else if(s.isFile()&&/\.(?:js|mjs|cjs|json)$/.test(name)){result[path.relative(root,p)]=hash(p);assert(Object.keys(result).length<=4096,'DEPENDENCY_FILE_BUDGET');}}}for(const f of installedPaths)if(!f.includes('/@embedded-postgres/linux-x64/'))walk(path.dirname(path.join(root,f)));assert(Object.keys(result).length,'DEPENDENCY_RUNTIME_EMPTY');return result;}
try{
  if(process.argv.length===4&&process.argv[2]==='--report'){assert.equal(path.resolve(process.argv[3]),path.join(root,'docs/verification/pi122-validation.json'),'REPORT_PATH_NOT_ALLOWED');reportPath=path.resolve(process.argv[3]);}else assert.equal(process.argv.length,2,'USAGE_ERROR');
  assert.equal(process.platform,'linux');assert.equal(process.arch,'x64');assert(Number(process.versions.node.split('.')[0])>=22);assert(process.getuid()!==0,'NONROOT_REQUIRED');fs.accessSync(process.execPath,fs.constants.X_OK);report.environment.node_executable_sha256=hash(process.execPath);
  for(const dir of ['scripts','contracts',...groups.flatMap(([base])=>[base,base+'node_modules']),pg+'sql',pg+'idempotency',pg+'outcome-journal',pg+'terminal-confirmation',pg+'settlement-observation',api+'v0.1',api+'raw-json',api+'idempotency','docs/architecture'])assert(fs.lstatSync(path.join(root,dir)).isDirectory(),'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length,32);report.inputs_sha256=fingerprints(root);report.environment.existing_development_dependencies={};report.environment.installed_manifests_sha256={};
  for(const[base,pins]of groups){const pkg=JSON.parse(fs.readFileSync(path.join(root,base,'package.json'),'utf8')),lock=JSON.parse(fs.readFileSync(path.join(root,base,'package-lock.json'),'utf8'));assert.equal(pkg.private,true);assert.equal(pkg.dependencies,undefined);assert.deepEqual(pkg.devDependencies,pins);assert.deepEqual(lock.packages[''].devDependencies,pins);
    for(const[relative,spec]of Object.entries(lock.packages))if(relative){assert.match(relative,/^node_modules\/(?:@[^/]+\/)?[^/]+$/);assert.equal(spec.dev,true);assert(spec.resolved.startsWith('https://registry.npmjs.org/')&&spec.integrity.startsWith('sha512-'));assert.equal(Boolean(spec.hasInstallScript),relative==='node_modules/@embedded-postgres/linux-x64','UNREVIEWED_INSTALL_SCRIPT');
      const f=base+relative+'/package.json';assert(fs.lstatSync(path.join(root,f)).isFile());const installed=JSON.parse(fs.readFileSync(path.join(root,f),'utf8'));assert.equal(installed.name,relative.slice('node_modules/'.length));assert.equal(installed.version,spec.version);installedPaths.push(f);report.environment.existing_development_dependencies[installed.name]=installed.version;report.environment.installed_manifests_sha256[f]=hash(path.join(root,f));
      if(installed.name==='@embedded-postgres/linux-x64')assert.deepEqual(installed.scripts,{start:'tsc -w',build:'tsc',lint:'eslint ./src',download:'node scripts/download.js',postinstall:'node scripts/hydrate-symlinks.js'});
    }
  }
  assert.equal(installedPaths.length,21);report.environment.dependency_runtime_sha256=runtimeHashes();const native=path.join(root,pg,'node_modules/@embedded-postgres/linux-x64/native');report.environment.native_files_sha256={};for(const f of ['bin/initdb','bin/postgres','pg-symlinks.json']){assert(fs.lstatSync(path.join(native,f)).isFile());report.environment.native_files_sha256[f]=hash(path.join(native,f));}
  staged=fs.mkdtempSync('/tmp/pi122-verify-');fs.chmodSync(staged,0o700);identity=fs.lstatSync(staged);marker=randomBytes(24).toString('hex');fs.writeFileSync(path.join(staged,'owned-by-this-run'),marker,{mode:0o600,flag:'wx'});fs.mkdirSync(path.join(staged,'home'),{mode:0o700});
  for(const f of inputs){const dest=path.join(staged,f);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,f),dest);}for(const[base]of groups)fs.symlinkSync(path.join(root,base,'node_modules'),path.join(staged,base,'node_modules'),'dir');
  const syntax=inputs.filter(f=>f.endsWith('.mjs'));for(const f of syntax)await run(['--check',f]);report.syntax={checked_modules:syntax.length};const source=fs.readFileSync(path.join(staged,tests),'utf8');inventory(source);
  const args=['--test','--test-concurrency=1','--test-reporter=tap',tests],formal=await run(args);report.suite=summary(formal.stdout);report.database=metadata(formal.stdout);
  assert.equal(report.database.separate_system_identifiers,true);for(const side of ['local','control'])for(const [key,value]of Object.entries({version:'170011',tcp:'',fsync:'on',sync:'on'}))assert.equal(report.database[side][key],value);
  async function tiny(name,contents,expectedExit,expectedError,expectedIds=ids){const f=name+'.test.mjs';fs.writeFileSync(path.join(staged,f),contents);const child=await run(['--test','--test-reporter=tap',f],expectedExit);assert.throws(()=>summary(child.stdout,expectedIds),e=>e instanceof assert.AssertionError&&e.message.includes(expectedError));report.runner_controls.push({name,kind:'actual_node_process',observed_exit:child.status,detected:expectedError});}
  await tiny('empty_test_discovery','',0,'TEST_COUNT_MISMATCH');assert.throws(()=>inventory(source+"\ntest('S01 duplicate method',async()=>{});\n"),e=>e.message.includes('DUPLICATE_INVENTORY'));report.runner_controls.push({name:'duplicate_literal_inventory',kind:'inventory_check_only',detected:'DUPLICATE_INVENTORY'});
  await tiny('unexpected_test_count',"import test from 'node:test';test('synthetic one',()=>{});\n",0,'TEST_COUNT_MISMATCH');await tiny('failed_assertion_is_not_pass',"import test from 'node:test';import assert from 'node:assert/strict';test('S01 synthetic fail',()=>assert.fail());\n",1,'TEST_SUITE_FAILED',['S01']);await tiny('skip_is_not_pass',"import test from 'node:test';test.skip('S01 synthetic skip',()=>{});\n",0,'NONPASS_TESTS',['S01']);
  async function negative(name,file,change,required){
    report.in_progress_control={name};const child=await mutated(file,change,()=>run(args,1)),s=summary(child.stdout,ids,true);assert(s.failed>0,'MUTATION_SURVIVED');assert.deepEqual(metadata(child.stdout),report.database,'MUTATION_ENGINE_DRIFT');
    const failedIds=[...child.stdout.matchAll(/^not ok \d+ - (S\d{2}) /gm)].map(m=>m[1]);report.in_progress_control.failed_method_ids=failedIds;report.in_progress_control.required_observations=[];
    for(const id of required){const block=child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0];const code=block?.match(/^  code: '([A-Z0-9_]+)'$/m)?.[1]??'MISSING';
      report.in_progress_control.required_observations.push({id,code});assert.equal(code,'ERR_ASSERTION','EXPECTED_CONTENT_ASSERTION_MISSING');
    }
    report.runner_controls.push({name,kind:file.endsWith('.sql')?'temporary_sql_mutation_actual_two_pg':'temporary_js_mutation_actual_two_pg',observed_exit:child.status,failed_methods:s.failed,failed_method_ids:failedIds,required_assertion_failures:required});delete report.in_progress_control;
  }
  await negative('replace_exact_original_xid_status_with_driver_assumption',sqlFile,s=>replaceOnce(s,'  status:=pg_xact_status(old_xid);',"  status:='aborted';"),['S08']);
  const targetGate="IF (original_identity->>'system_identifier',original_identity->>'server_started',original_identity->>'database_oid')\n    IS DISTINCT FROM (i.system_identifier,i.server_started,i.database_oid) THEN";
  await negative('omit_same_live_target_incarnation_check',sqlFile,s=>replaceOnce(s,targetGate,'IF false THEN'),['S14']);
  await negative('omit_original_backend_admission_binding',sqlFile,s=>replaceOnce(s,'a.backend_pid=old_pid AND a.transaction_id=old_xid','a.transaction_id=old_xid'),['S15']);
  await negative('omit_original_xid_admission_binding',sqlFile,s=>replaceOnce(s,'a.backend_pid=old_pid AND a.transaction_id=old_xid','a.backend_pid=old_pid'),['S15']);
  await negative('omit_original_login_admission_binding',sqlFile,s=>replaceOnce(s,'a.session_login=old_login AND (a.owner_id,a.actor_id)','(a.owner_id,a.actor_id)'),['S15']);
  const originalPolicy="CREATE POLICY observation_original_admission ON pi121_core.admissions FOR SELECT TO pi122_reader\nUSING ((owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));";
  await negative('omit_original_owner_actor_in_query_and_rls',sqlFile,s=>replaceOnce(replaceOnce(s,originalPolicy,'CREATE POLICY observation_original_admission ON pi121_core.admissions FOR SELECT TO pi122_reader USING (true);'),'AND (a.owner_id,a.actor_id)=(p.owner_id,p.actor_id)',''),['S15']);
  await negative('omit_private_observe_current_admission_gate',sqlFile,s=>replaceOnce(s,'  c:=pi14_fixture.current_context(); PERFORM pi121_private.lock_current(c.owner_id,c.actor_id);\n  p:=jsonb_populate_record', '  c:=pi14_fixture.current_context();\n  p:=jsonb_populate_record'),['S36']);
  await negative('omit_current_observation_scope_grant_gate',sqlFile,s=>replaceOnce(s,'  PERFORM pi121_private.require_scope(p.owner_id,p.scope_id,p.operation,p.key_version);\n',''),['S20','S36']);
  const originalComparison='IF NOT FOUND OR (p.owner_id,p.actor_id,p.operation,p.fingerprint_contract,p.api_version,p.key_version,p.key_digest,p.request_digest,p.scope_id,\n      p.history_id,p.local_target_id,p.control_target_id,p.generation,p.execution_epoch,p.attempt_seq,p.reservation_id,p.previous_digest)\n    IS DISTINCT FROM (r.owner_id,r.actor_id,r.operation,r.fingerprint_contract,r.api_version,r.key_version,r.key_digest,r.request_digest,r.scope_id,\n      r.history_id,r.local_target_id,r.control_target_id,r.generation,r.execution_epoch,r.attempt_seq,r.reservation_id,r.previous_digest) THEN';
  await negative('omit_full_original_reservation_comparison',sqlFile,s=>replaceOnce(s,originalComparison,'IF NOT FOUND THEN'),['S16']);
  await negative('omit_sql_terminal_proof_digest_gate',sqlFile,s=>replaceOnce(s,' OR p.terminal_digest IS DISTINCT FROM pi121_private.terminal_digest(p)',''),['S16']);
  const headGate="IF h.owner_id IS NULL OR h.reserved_seq<>r.attempt_seq OR (r.state='PENDING' AND h.settled_seq<>r.attempt_seq-1)\n    OR (r.state<>'PENDING' AND (h.settled_seq<>r.attempt_seq OR h.tail_digest IS DISTINCT FROM r.terminal_digest)) THEN";
  await negative('omit_current_head_later_pending_gate',sqlFile,s=>replaceOnce(s,headGate,'IF false THEN'),['S17']);
  await negative('expose_private_schema_and_observe_execute_to_api',sqlFile,s=>replaceOnce(s,'GRANT EXECUTE ON FUNCTION pi122_control.observe_terminal(jsonb,jsonb) TO pi122_observer;','GRANT EXECUTE ON FUNCTION pi122_control.observe_terminal(jsonb,jsonb) TO pi122_observer,pi14_api;\nGRANT USAGE ON SCHEMA pi122_control TO pi14_api;'),['S22']);
  await negative('grant_observer_private_confirmation_role',sqlFile,s=>s+'\nGRANT pi121_reconciler TO pi122_observer;\n',['S22']);
  await negative('omit_same_original_local_transaction_stamp',supervisorFile,s=>replaceOnce(s,"    if(!equal(now,local.identity,stamps)){mode='window_lost';stop('UNAVAILABLE');}\n",''),['S13','S25']);
  await negative('omit_post_observer_settlement_local_recheck',supervisorFile,s=>replaceOnce(s,'        await held(); // Reject local session/transaction loss even AFTER valid control observation.\n',''),['S25']);
  const commit="if((await observer.query('COMMIT'))?.command!=='COMMIT')stop('UNAVAILABLE');";
  await negative('claim_observer_commit_without_sending_it',supervisorFile,s=>replaceOnce(s,commit,"if(false)stop('UNAVAILABLE');"),['S11']);
  await negative('accept_aborted_observer_commit_rollback_command',supervisorFile,s=>replaceOnce(s,commit,"if(!['COMMIT','ROLLBACK'].includes((await observer.query('COMMIT'))?.command))stop('UNAVAILABLE');"),['S11']);
  await negative('release_local_owner_before_actual_observer_settlement',supervisorFile,s=>replaceOnce(s,commit,"await local.query('ROLLBACK');\n        "+commit),['S09']);
  await negative('release_unknown_observer_and_allow_another_allocation',supervisorFile,s=>replaceOnce(s,"    if(!observer.settled){try{if((await observer.query('ROLLBACK'))?.command!=='ROLLBACK')return false;}catch{return false;}}","    if(!observer.settled){try{if((await observer.query('ROLLBACK'))?.command!=='ROLLBACK')return false;}catch{observer.settled=true;}}"),['S10']);
  await negative('accept_unexpected_observation_input',supervisorFile,s=>replaceOnce(s,"if(args.length||mode!=='quarantined'", "if(mode!=='quarantined'"),['S27']);
  await negative('automatically_upgrade_captured_observer_epoch',fixtureFile,s=>replaceOnce(s,'epoch:epochs[side],bind_admission:',"epoch:side==='observer'?(await pair.control.admin.query('SELECT admission_epoch FROM pi121_core.fences WHERE owner_id=$1',[context.owner_id])).rows[0].admission_epoch:epochs[side],bind_admission:"),['S21']);
  await negative('omit_original_and_terminal_projection_comparisons_together',supervisorFile,s=>replaceOnce(replaceOnce(s,'!equal(r,local.proof,base)||',''),"if(!equal(p,local.proof,fields)||!integer(r.terminal_xid))stop('INTEGRITY_ERROR');","if(!integer(r.terminal_xid))stop('INTEGRITY_ERROR');"),['S24']);
  await negative('omit_observed_origin_identity_projection_comparison',supervisorFile,s=>replaceOnce(s,'||!equal(stamp(out.origin_identity),control.identity,stamps)',''),['S24']);
  await negative('omit_observer_identity_projection_comparison',supervisorFile,s=>replaceOnce(s,'\n          ||!equal(stamp(out.observer_identity),observer.identity,stamps)',''),['S24']);
  await negative('omit_local_digest_and_capture_consistency_checks_together',supervisorFile,s=>replaceOnce(replaceOnce(s,"  if(r.terminal_digest!==digest)stop('INTEGRITY_ERROR');\n",''),"if(!equal(captured,proof,fields))stop('INTEGRITY_ERROR');",''),['S23']);
  assert.equal(report.runner_controls.length,30,'CONTROL_INVENTORY_DRIFT');assert.deepEqual(fingerprints(root),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');assert.deepEqual(fingerprints(staged),report.inputs_sha256,'STAGED_INPUT_CHANGED');assert.deepEqual(runtimeHashes(),report.environment.dependency_runtime_sha256,'DEPENDENCY_RUNTIME_CHANGED');
  for(const[f,d]of Object.entries(report.environment.native_files_sha256))assert.equal(hash(path.join(native,f)),d,'NATIVE_INPUT_CHANGED');for(const[f,d]of Object.entries(report.environment.installed_manifests_sha256))assert.equal(hash(path.join(root,f)),d,'INSTALLED_MANIFEST_CHANGED');assert.equal(hash(process.execPath),report.environment.node_executable_sha256,'NODE_EXECUTABLE_CHANGED');report.input_fingerprints_unchanged=true;report.status='passed';
}catch(e){report.status='failed';report.failure=e instanceof assert.AssertionError?e.message.split('\n')[0]:'VALIDATION_RUNNER_ERROR';process.exitCode=1;}
finally{try{if(staged){owned();fs.rmSync(staged,{recursive:true});report.temporary_cluster_and_runner_cleanup='completed';}else report.temporary_cluster_and_runner_cleanup='not_started';}catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}report.finished_utc=new Date().toISOString();if(reportPath){assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(),'REPORT_PARENT_LINK_NOT_ALLOWED');if(fs.existsSync(reportPath))assert(fs.lstatSync(reportPath).isFile(),'REPORT_LINK_NOT_ALLOWED');fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');}console.log(JSON.stringify({status:report.status,suite:report.suite,controls:report.runner_controls.length,failure:report.failure,in_progress_control:report.in_progress_control,cleanup:report.temporary_cluster_and_runner_cleanup,started_utc:report.started_utc,finished_utc:report.finished_utc},null,2));}
