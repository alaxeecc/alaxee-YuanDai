#!/usr/bin/env node
/** PI-1.21: TWO new owned synthetic PG terminal pairing; NOT independent recovery, Auth or cancel API. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url)),pg='contracts/postgres/',api='contracts/memory-api/';
const sqlFile=pg+'terminal-confirmation/control.sql',localFile=pg+'terminal-confirmation/local.sql',fixtureFile=pg+'terminal-confirmation/fixtures.mjs',reconcilerFile=pg+'terminal-confirmation/reconciler.mjs',tests=pg+'terminal-confirmation/test.mjs';
const inputs=[...['package.json','package-lock.json','prepare.mjs','cluster.mjs','fixtures.mjs','sql/context_fixture.sql','sql/baseline.sql',
 'idempotency/ledger.sql','idempotency/fixtures.mjs','outcome-journal/journal.sql','outcome-journal/fixtures.mjs',
 'terminal-confirmation/control.sql','terminal-confirmation/local.sql','terminal-confirmation/reconciler.mjs','terminal-confirmation/fixtures.mjs','terminal-confirmation/test.mjs'].map(f=>pg+f),
 ...['package.json','package-lock.json','validate.mjs','v0.1/schema.json','v0.1/operations.json','raw-json/decode.mjs','raw-json/request.mjs','raw-json/fixtures.mjs','idempotency/fingerprint.mjs'].map(f=>api+f),
 'docs/architecture/PI_1_3_DATA_PROTECTION.md','contracts/governance/outcome-history/model.mjs','scripts/verify_pi121.mjs'];
const groups=[[pg,{'@embedded-postgres/linux-x64':'17.11.0-beta.19',pg:'8.23.1'}],[api,{ajv:'8.20.0','ajv-formats':'3.0.1'}]];
const ids=Array.from({length:42},(_,i)=>'Q'+String(i+1).padStart(2,'0'));
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=where=>Object.fromEntries(inputs.map(f=>{const p=path.join(where,f);assert(fs.lstatSync(p).isFile(),'NONREGULAR_INPUT');return[f,hash(p)];}));
const report={
  "scope": "PI-1.21 new control original terminal history and private existing-terminal pairing with immutable original reservation, committed PI120 proof/current head, independent Node digest and local Owner through actual control settlement; TWO new owned synthetic PGs only",
  "status": "running",
  "input_policy": "Twenty-eight public inputs/design copies, two unchanged development package/lock pairs, existing locked manifests/JS/JSON/native and Node executable pre/post hashes; no install/lifecycle, existing DB, real data, TCP or cloud. PI119 model and P03 are hashed design references, not executed old suites.",
  "evidence_policy": "Q01-Q42 actual two-PG component methods, not production Auth or independent currentness. Privileged bridge/context/admission/role simulation and fixture corruption/reset remain explicit synthetic TCB. ACK discard, driver projections and unobservable rollback are controlled probes, not natural network/crash recovery. Nontransactional counters observe rolled-back effect/journal/control DML attempts. Unknown control settlement retains both connections and disables that in-process instance; harness-only cleanup first really rolls back control.",
  "runner_controls": [],
  "exclusions": [
    "old code/SQL/history/generation/reports/pins modifications or online cutover; installation into existing targets",
    "normal business write coordinator, client cancellation, missing-intent backfill, effect execution or new reservation inside private reconciliation",
    "complete cancellation/generation/failover/restore, independently authoritative current original targets or different failure/recovery/permission domains",
    "malicious host/connector/administrator resistance, production identity/session/admission/bridge/maintenance issuer or peer-COMMIT signature verification",
    "production supervision/recovery of retained connections, lock survival across session/process loss/forced timeout, global hard resource limits or availability guarantees",
    "business expected-version/full no-op, Source/Evidence/user controls/deletion, secret custody/rotation/continuity, production retention/compaction/retirement",
    "receipt issuance/extension, client effect-reference disclosure, Memory API/HTTP/MCP/companion/device/model wiring",
    "real memory/private checkpoint/conversations, cloud/resources/costs/Actions/Ready/merge/deploy/sync",
    "backup/crash/WAL recovery, performance, OS/hermetic isolation, security/supply-chain audit, M01-M10 or whole PI-1/G03/G07/P-03/R acceptance"
  ]
};
report.started_utc=new Date().toISOString();report.environment={platform:process.platform,arch:process.arch,node:process.version,nonroot:process.getuid?.()!==0};
let staged,identity,marker,reportPath,activeChild,interrupted=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{interrupted=true;if(activeChild?.pid)try{process.kill(-activeChild.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}});
function owned(){const s=fs.lstatSync(staged);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(staged,'owned-by-this-run'),'utf8'),marker,'RUNNER_MARKER_CHANGED');}
function inventory(source){const found=[...source.matchAll(/^test\('(Q\d{2}) [^']+',async\(\)=>\{/gm)].map(m=>m[1]);assert(found.length,'EMPTY_INVENTORY');assert.equal(new Set(found).size,found.length,'DUPLICATE_INVENTORY');assert.deepEqual(found,ids,'INVENTORY_DRIFT');return found;}
function summary(text,expected=ids,allowFailures=false){
  const count=name=>{const found=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm') )];assert.equal(found.length,1,'MISSING_TAP_SUMMARY');return Number(found[0][1]);};
  const s={unit:'node_actual_two_pg_terminal_confirmation_methods',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
  assert.equal(s.total,expected.length,'TEST_COUNT_MISMATCH');assert.equal(s.cancelled+s.skipped+s.todo,0,'NONPASS_TESTS');assert.deepEqual([...text.matchAll(/^# Subtest: (Q\d{2}) /gm)].map(m=>m[1]),expected,'DISCOVERY_MISMATCH');
  assert.equal(s.passed+s.failed,s.total,'INCOMPLETE_TESTS');if(!allowFailures)assert.equal(s.failed,0,'TEST_SUITE_FAILED');return s;
}
function metadata(text){const found=[...text.matchAll(/^# PI121_META (.+)$/gm)];assert.equal(found.length,1,'ENGINE_METADATA_MISSING');return JSON.parse(found[0][1]);}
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
async function mutated(file,change,fn){owned();assert([sqlFile,localFile,fixtureFile,reconcilerFile].includes(file));const p=path.join(staged,file),original=fs.readFileSync(p,'utf8'),next=change(original);assert.notEqual(original,next);try{fs.writeFileSync(p,next);return await fn();}finally{owned();fs.writeFileSync(p,original);}}
const installedPaths=[];
function runtimeHashes(){const result={};function walk(dir){for(const name of fs.readdirSync(dir).sort()){const p=path.join(dir,name),s=fs.lstatSync(p);assert(!s.isSymbolicLink(),'DEPENDENCY_RUNTIME_LINK');if(s.isDirectory())walk(p);else if(s.isFile()&&/\.(?:js|mjs|cjs|json)$/.test(name)){result[path.relative(root,p)]=hash(p);assert(Object.keys(result).length<=4096,'DEPENDENCY_FILE_BUDGET');}}}for(const f of installedPaths)if(!f.includes('/@embedded-postgres/linux-x64/'))walk(path.dirname(path.join(root,f)));assert(Object.keys(result).length,'DEPENDENCY_RUNTIME_EMPTY');return result;}
try{
  if(process.argv.length===4&&process.argv[2]==='--report'){assert.equal(path.resolve(process.argv[3]),path.join(root,'docs/verification/pi121-validation.json'),'REPORT_PATH_NOT_ALLOWED');reportPath=path.resolve(process.argv[3]);}else assert.equal(process.argv.length,2,'USAGE_ERROR');
  assert.equal(process.platform,'linux');assert.equal(process.arch,'x64');assert(Number(process.versions.node.split('.')[0])>=22);assert(process.getuid()!==0,'NONROOT_REQUIRED');fs.accessSync(process.execPath,fs.constants.X_OK);report.environment.node_executable_sha256=hash(process.execPath);
  for(const dir of ['scripts','contracts',...groups.flatMap(([base])=>[base,base+'node_modules']),pg+'sql',pg+'idempotency',pg+'outcome-journal',pg+'terminal-confirmation',api+'v0.1',api+'raw-json',api+'idempotency','contracts/governance/outcome-history','docs/architecture'])assert(fs.lstatSync(path.join(root,dir)).isDirectory(),'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length,28);report.inputs_sha256=fingerprints(root);report.environment.existing_development_dependencies={};report.environment.installed_manifests_sha256={};
  for(const[base,pins]of groups){const pkg=JSON.parse(fs.readFileSync(path.join(root,base,'package.json'),'utf8')),lock=JSON.parse(fs.readFileSync(path.join(root,base,'package-lock.json'),'utf8'));assert.equal(pkg.private,true);assert.equal(pkg.dependencies,undefined);assert.deepEqual(pkg.devDependencies,pins);assert.deepEqual(lock.packages[''].devDependencies,pins);
    for(const[relative,spec]of Object.entries(lock.packages))if(relative){assert.match(relative,/^node_modules\/(?:@[^/]+\/)?[^/]+$/);assert.equal(spec.dev,true);assert(spec.resolved.startsWith('https://registry.npmjs.org/')&&spec.integrity.startsWith('sha512-'));assert.equal(Boolean(spec.hasInstallScript),relative==='node_modules/@embedded-postgres/linux-x64','UNREVIEWED_INSTALL_SCRIPT');
      const f=base+relative+'/package.json';assert(fs.lstatSync(path.join(root,f)).isFile());const installed=JSON.parse(fs.readFileSync(path.join(root,f),'utf8'));assert.equal(installed.name,relative.slice('node_modules/'.length));assert.equal(installed.version,spec.version);installedPaths.push(f);report.environment.existing_development_dependencies[installed.name]=installed.version;report.environment.installed_manifests_sha256[f]=hash(path.join(root,f));
      if(installed.name==='@embedded-postgres/linux-x64')assert.deepEqual(installed.scripts,{start:'tsc -w',build:'tsc',lint:'eslint ./src',download:'node scripts/download.js',postinstall:'node scripts/hydrate-symlinks.js'});
    }
  }
  assert.equal(installedPaths.length,21);report.environment.dependency_runtime_sha256=runtimeHashes();const native=path.join(root,pg,'node_modules/@embedded-postgres/linux-x64/native');report.environment.native_files_sha256={};for(const f of ['bin/initdb','bin/postgres','pg-symlinks.json']){assert(fs.lstatSync(path.join(native,f)).isFile());report.environment.native_files_sha256[f]=hash(path.join(native,f));}
  staged=fs.mkdtempSync('/tmp/pi121-verify-');fs.chmodSync(staged,0o700);identity=fs.lstatSync(staged);marker=randomBytes(24).toString('hex');fs.writeFileSync(path.join(staged,'owned-by-this-run'),marker,{mode:0o600,flag:'wx'});fs.mkdirSync(path.join(staged,'home'),{mode:0o700});
  for(const f of inputs){const dest=path.join(staged,f);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,f),dest);}for(const[base]of groups)fs.symlinkSync(path.join(root,base,'node_modules'),path.join(staged,base,'node_modules'),'dir');
  const syntax=inputs.filter(f=>f.endsWith('.mjs'));for(const f of syntax)await run(['--check',f]);report.syntax={checked_modules:syntax.length};const source=fs.readFileSync(path.join(staged,tests),'utf8');inventory(source);
  const args=['--test','--test-concurrency=1','--test-reporter=tap',tests],formal=await run(args);report.suite=summary(formal.stdout);report.database=metadata(formal.stdout);
  assert.equal(report.database.separate_system_identifiers,true);for(const side of ['local','control'])for(const [key,value]of Object.entries({version:'170011',tcp:'',fsync:'on',sync:'on'}))assert.equal(report.database[side][key],value);
  async function tiny(name,contents,expectedExit,expectedError,expectedIds=ids){const f=name+'.test.mjs';fs.writeFileSync(path.join(staged,f),contents);const child=await run(['--test','--test-reporter=tap',f],expectedExit);assert.throws(()=>summary(child.stdout,expectedIds),e=>e instanceof assert.AssertionError&&e.message.includes(expectedError));report.runner_controls.push({name,kind:'actual_node_process',observed_exit:child.status,detected:expectedError});}
  await tiny('empty_test_discovery','',0,'TEST_COUNT_MISMATCH');assert.throws(()=>inventory(source+"\ntest('Q01 duplicate method',async()=>{});\n"),e=>e.message.includes('DUPLICATE_INVENTORY'));report.runner_controls.push({name:'duplicate_literal_inventory',kind:'inventory_check_only',detected:'DUPLICATE_INVENTORY'});
  await tiny('unexpected_test_count',"import test from 'node:test';test('synthetic one',()=>{});\n",0,'TEST_COUNT_MISMATCH');await tiny('failed_assertion_is_not_pass',"import test from 'node:test';import assert from 'node:assert/strict';test('Q01 synthetic fail',()=>assert.fail());\n",1,'TEST_SUITE_FAILED',['Q01']);await tiny('skip_is_not_pass',"import test from 'node:test';test.skip('Q01 synthetic skip',()=>{});\n",0,'NONPASS_TESTS',['Q01']);
  async function negative(name,file,change,required){
    report.in_progress_control={name};const child=await mutated(file,change,()=>run(args,1)),s=summary(child.stdout,ids,true);assert(s.failed>0,'MUTATION_SURVIVED');assert.deepEqual(metadata(child.stdout),report.database,'MUTATION_ENGINE_DRIFT');
    const failedIds=[...child.stdout.matchAll(/^not ok \d+ - (Q\d{2}) /gm)].map(m=>m[1]);report.in_progress_control.failed_method_ids=failedIds;report.in_progress_control.required_observations=[];
    for(const id of required){const block=child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0];const code=block?.match(/^  code: '([A-Z0-9_]+)'$/m)?.[1]??'MISSING';
      report.in_progress_control.required_observations.push({id,code});assert.equal(code,'ERR_ASSERTION','EXPECTED_CONTENT_ASSERTION_MISSING');
    }
    report.runner_controls.push({name,kind:file.endsWith('.sql')?'temporary_sql_mutation_actual_two_pg':'temporary_js_mutation_actual_two_pg',observed_exit:child.status,failed_methods:s.failed,failed_method_ids:failedIds,required_assertion_failures:required});delete report.in_progress_control;
  }
  const epoch='admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch';
  await negative('allow_missing_control_admission',sqlFile,s=>replaceOnce(s,epoch,'current_epoch IS NULL OR admitted<>current_epoch'),['Q28','Q42']);
  await negative('ignore_live_control_epoch',sqlFile,s=>replaceOnce(s,epoch,'admitted IS NULL OR current_epoch IS NULL'),['Q25']);
  await negative('omit_backend_binding_in_query_and_rls',sqlFile,s=>replaceOnce(replaceOnce(s,'USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id()','USING (transaction_id=pg_current_xact_id()'),'WHERE x.backend_pid=pg_backend_pid() AND x.transaction_id=pg_current_xact_id()','WHERE x.transaction_id=pg_current_xact_id()'),['Q28']);
  await negative('omit_xid_binding_in_query_and_rls',sqlFile,s=>replaceOnce(replaceOnce(s,'AND transaction_id=pg_current_xact_id() ',' '),'AND x.transaction_id=pg_current_xact_id() ',' '),['Q28','Q29']);
  await negative('omit_login_binding_in_query_and_rls',sqlFile,s=>replaceOnce(replaceOnce(s,' AND session_login=session_user\n','\n'),' AND x.session_login=session_user AND x.owner_id=o',' AND x.owner_id=o'),['Q28']);
  await negative('omit_owner_actor_binding_in_query_and_rls',sqlFile,s=>replaceOnce(replaceOnce(s,'\n  AND (owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));',');'),' AND x.owner_id=o AND x.actor_id=a;',';'),['Q28']);
  const owner="  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;\n  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI121_UNAVAILABLE'; END IF;\n";
  const fence='  SELECT f.admission_epoch INTO current_epoch FROM pi121_core.fences f WHERE f.owner_id=o FOR SHARE;\n';
  await negative('omit_owner_first_gate_lock',sqlFile,s=>replaceOnce(s,owner,''),['Q27']);
  await negative('cache_control_fence_before_owner_wait',sqlFile,s=>replaceOnce(replaceOnce(s,fence,''),owner,fence.replace(' FOR SHARE','')+owner),['Q26']);
  await negative('expose_private_confirm_schema_and_execute_to_api',sqlFile,s=>replaceOnce(s,'TO pi121_reconciler;','TO pi121_reconciler,pi14_api;\nGRANT USAGE ON SCHEMA pi121_admin TO pi14_api;'),['Q03']);
  await negative('disable_new_control_rls',sqlFile,s=>replaceOnce(s,"EXECUTE format('ALTER TABLE pi121_core.%I ENABLE ROW LEVEL SECURITY',n);","EXECUTE format('ALTER TABLE pi121_core.%I DISABLE ROW LEVEL SECURITY',n);"),['Q03']);
  await negative('omit_current_control_scope_grant_gate',sqlFile,s=>replaceOnce(s,"IF NOT pi114_private.probe_allowed(o,sid,CASE op WHEN 'knowledge.propose' THEN 'propose' ELSE 'revise' END) THEN",'IF false THEN'),['Q24']);
  await negative('ignore_expected_maintenance_epoch',sqlFile,s=>replaceOnce(s,'IF current_epoch<>expected_epoch THEN','IF false THEN'),['Q38']);
  await negative('omit_monotonic_fence_guard',sqlFile,s=>replaceOnce(s,"IF TG_OP='DELETE' OR NEW.owner_id IS DISTINCT FROM OLD.owner_id OR OLD.admission_epoch>=9007199254740991\n    OR NEW.admission_epoch<>OLD.admission_epoch+1 THEN","IF TG_OP='DELETE' THEN"),['Q38']);
  const originalComparison=`IF NOT FOUND OR (p.owner_id,p.actor_id,p.operation,p.fingerprint_contract,p.api_version,p.key_version,p.key_digest,p.request_digest,p.scope_id,
      p.history_id,p.local_target_id,p.control_target_id,p.generation,p.execution_epoch,p.attempt_seq,p.reservation_id,p.previous_digest)
    IS DISTINCT FROM (r.owner_id,r.actor_id,r.operation,r.fingerprint_contract,r.api_version,r.key_version,r.key_digest,r.request_digest,r.scope_id,
      r.history_id,r.local_target_id,r.control_target_id,r.generation,r.execution_epoch,r.attempt_seq,r.reservation_id,r.previous_digest) THEN`;
  await negative('omit_full_original_reservation_comparison',sqlFile,s=>replaceOnce(s,originalComparison,'IF NOT FOUND THEN'),['Q20']);
  await negative('omit_pre_dml_sql_proof_digest_gate',sqlFile,s=>replaceOnce(s,'p.terminal_digest IS DISTINCT FROM pi121_private.terminal_digest(p) OR p.terminal_digest IS NULL','p.terminal_digest IS NULL'),['Q42']);
  await negative('allow_equal_close_epoch_in_gate_and_check',sqlFile,s=>replaceOnce(replaceOnce(s,'closed_epoch>execution_epoch','closed_epoch>=execution_epoch'),'p.closed_epoch>p.execution_epoch','p.closed_epoch>=p.execution_epoch'),['Q42']);
  const deferred="CREATE CONSTRAINT TRIGGER history_head AFTER INSERT OR UPDATE OR DELETE ON pi121_core.heads\nDEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi121_private.deferred_history();\nCREATE CONSTRAINT TRIGGER history_attempt AFTER INSERT OR UPDATE OR DELETE ON pi121_core.attempts\nDEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi121_private.deferred_history();\n";
  await negative('omit_deferred_history_head_and_attempt_checks',sqlFile,s=>replaceOnce(s,deferred,''),['Q41']);
  await negative('omit_request_digest_from_sql_terminal_framing',sqlFile,s=>replaceOnce(s,'j.operation,j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,j.request_digest,j.scope_id::text,',"j.operation,j.fingerprint_contract,j.api_version,j.key_version,j.key_digest,'omitted',j.scope_id::text,"),['Q38']);
  await negative('omit_local_current_head_pending_check',localFile,s=>replaceOnce(s,'IF h.owner_id IS NULL OR h.registered_seq<>j.attempt_seq OR h.terminal_seq<>j.attempt_seq\n    OR h.tail_digest IS DISTINCT FROM j.terminal_digest THEN','IF h.owner_id IS NULL THEN'),['Q23']);
  await negative('omit_node_full_original_binding_check',reconcilerFile,s=>replaceOnce(s,"if(base.some(k=>proof[k]!==expected[k]))stop('INTEGRITY_ERROR');",''),['Q19']);
  await negative('omit_independent_node_terminal_digest',reconcilerFile,s=>replaceOnce(s,"  if(r.terminal_digest!==digest(r))stop('INTEGRITY_ERROR');\n",''),['Q32']);
  await negative('omit_control_projection_equality',reconcilerFile,s=>replaceOnce(s,"      if(fields.some(k=>row[k]!==proof[k])||!integer(row.reserved_xid)||!integer(row.terminal_xid))stop('INTEGRITY_ERROR');\n",''),['Q33']);
  await negative('do_not_actually_confirm_control',reconcilerFile,s=>replaceOnce(s,"await control.query('SELECT * FROM pi121_admin.confirm_terminal($1::jsonb)',[JSON.stringify(proof)])","{rows:[{...proof,reserved_xid:'1',terminal_xid:'2'}]}"),['Q02']);
  await negative('claim_control_commit_without_sending_it',reconcilerFile,s=>replaceOnce(s,"const end=await control.query('COMMIT');","const end=await control.query('SELECT 1').then(()=>({command:'COMMIT'}));"),['Q02']);
  await negative('accept_aborted_commit_rollback_command',reconcilerFile,s=>replaceOnce(s,"if(end?.command==='COMMIT')controlSettled=true;","if(end?.command==='COMMIT'||end?.command==='ROLLBACK')controlSettled=true;"),['Q17']);
  await negative('release_local_owner_before_control_transaction',reconcilerFile,s=>replaceOnce(s,'      control=connection(await connect_control(binding));',"      await local.query('COMMIT');\n      control=connection(await connect_control(binding));"),['Q12','Q13']);
  await negative('release_connections_when_control_settlement_unobservable',reconcilerFile,s=>replaceOnce(s,'      if(control&&!controlSettled){\n        // Do not run', '      if(false){\n        // Do not run'),['Q18']);
  await negative('auto_upgrade_captured_private_connector_epochs',fixtureFile,s=>replaceOnce(s,'epoch:epochs[side],private_role:true',"epoch:(await pair[side].admin.query('SELECT admission_epoch FROM '+(side==='local'?'pi120':'pi121')+'_core.fences WHERE owner_id=$1',[context.owner_id])).rows[0].admission_epoch,private_role:true"),['Q25']);
  await negative('forget_terminal_key_in_lookup_and_unique_constraint',sqlFile,s=>replaceOnce(replaceOnce(s,'WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,a,op,kd);',"WHERE (x.owner_id,x.actor_id,x.operation,x.key_digest)=(o,a,op,kd) AND x.state='PENDING';"),'  UNIQUE(owner_id,actor_id,operation,key_digest), UNIQUE(owner_id,effect_id),','  UNIQUE(owner_id,effect_id),'),['Q04','Q21']);
  await negative('expose_private_outcome_metadata_from_reserve',sqlFile,s=>{s=replaceOnce(s,'RETURNS SETOF pi121_core.reservation LANGUAGE','RETURNS SETOF pi121_core.attempts LANGUAGE');assert.equal(s.split('RETURN NEXT jsonb_populate_record(NULL::pi121_core.reservation,to_jsonb(r));').length,3);return s.replaceAll('RETURN NEXT jsonb_populate_record(NULL::pi121_core.reservation,to_jsonb(r));','RETURN NEXT r;');},['Q01']);
  await negative('omit_private_confirmation_admission_gate',sqlFile,s=>replaceOnce(s,'  c:=pi14_fixture.current_context(); PERFORM pi121_private.lock_current(c.owner_id,c.actor_id);','  c:=pi14_fixture.current_context();'),['Q28','Q42']);
  await negative('omit_reservation_admission_gate',sqlFile,s=>replaceOnce(s,'  PERFORM pi121_private.lock_current(o,a); PERFORM pi121_private.require_scope(o,sid,op,kv);','  PERFORM pi121_private.require_scope(o,sid,op,kv);'),['Q28']);
  assert.equal(report.runner_controls.length,37,'CONTROL_INVENTORY_DRIFT');assert.deepEqual(fingerprints(root),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');assert.deepEqual(fingerprints(staged),report.inputs_sha256,'STAGED_INPUT_CHANGED');assert.deepEqual(runtimeHashes(),report.environment.dependency_runtime_sha256,'DEPENDENCY_RUNTIME_CHANGED');
  for(const[f,d]of Object.entries(report.environment.native_files_sha256))assert.equal(hash(path.join(native,f)),d,'NATIVE_INPUT_CHANGED');for(const[f,d]of Object.entries(report.environment.installed_manifests_sha256))assert.equal(hash(path.join(root,f)),d,'INSTALLED_MANIFEST_CHANGED');assert.equal(hash(process.execPath),report.environment.node_executable_sha256,'NODE_EXECUTABLE_CHANGED');report.input_fingerprints_unchanged=true;report.status='passed';
}catch(e){report.status='failed';report.failure=e instanceof assert.AssertionError?e.message.split('\n')[0]:'VALIDATION_RUNNER_ERROR';process.exitCode=1;}
finally{try{if(staged){owned();fs.rmSync(staged,{recursive:true});report.temporary_cluster_and_runner_cleanup='completed';}else report.temporary_cluster_and_runner_cleanup='not_started';}catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}report.finished_utc=new Date().toISOString();if(reportPath){assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(),'REPORT_PARENT_LINK_NOT_ALLOWED');if(fs.existsSync(reportPath))assert(fs.lstatSync(reportPath).isFile(),'REPORT_LINK_NOT_ALLOWED');fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');}console.log(JSON.stringify({status:report.status,suite:report.suite,controls:report.runner_controls.length,failure:report.failure,in_progress_control:report.in_progress_control,cleanup:report.temporary_cluster_and_runner_cleanup,started_utc:report.started_utc,finished_utc:report.finished_utc},null,2));}
