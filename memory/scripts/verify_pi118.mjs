#!/usr/bin/env node
/** PI-1.18: control transaction admission + existing-commit-only reconciliation, not cancel/recovery. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url)),pg='contracts/postgres/',api='contracts/memory-api/';
const controlFile=pg+'reconciliation/control.sql',localFile=pg+'reconciliation/local.sql',moduleFile=pg+'reconciliation/reconciler.mjs',adapterFile=pg+'reconciliation/fixtures.mjs',tests=pg+'reconciliation/test.mjs';
const inputs=[...['package.json','package-lock.json','prepare.mjs','cluster.mjs','fixtures.mjs','sql/context_fixture.sql','sql/baseline.sql',
  'idempotency/ledger.sql','idempotency/fixtures.mjs','governance/control.sql','governance/fixtures.mjs',
  'coordination/local.sql','coordination/coordinator.mjs','coordination/fixtures.mjs','fencing/fence.sql','fencing/fixtures.mjs',
  'reconciliation/control.sql','reconciliation/local.sql','reconciliation/reconciler.mjs','reconciliation/fixtures.mjs','reconciliation/test.mjs'].map(f=>pg+f),
  ...['package.json','package-lock.json','validate.mjs','v0.1/schema.json','v0.1/operations.json','raw-json/decode.mjs','raw-json/request.mjs','raw-json/fixtures.mjs','idempotency/fingerprint.mjs'].map(f=>api+f),'scripts/verify_pi118.mjs'];
const groups=[[pg,{'@embedded-postgres/linux-x64':'17.11.0-beta.19',pg:'8.23.1'}],[api,{ajv:'8.20.0','ajv-formats':'3.0.1'}]];
const ids=Array.from({length:39},(_,i)=>'R'+String(i+1).padStart(2,'0'));
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=where=>Object.fromEntries(inputs.map(f=>{const p=path.join(where,f);assert(fs.lstatSync(p).isFile(),'NONREGULAR_PUBLIC_INPUT');return[f,hash(p)];}));
const report={scope:'PI-1.18 new control-side protected transaction admissions and Owner-lock barrier; private local existing-commit proof -> exact original control inspection/confirmation, local Owner held through control COMMIT; fixed-target two-PG synthetic fixture only',
  status:'running',started_utc:new Date().toISOString(),environment:{platform:process.platform,arch:process.arch,node:process.version},
  input_policy:'Thirty-one public inputs, two unchanged development package/lock pairs, existing locked manifests/JS/JSON and three native fingerprints. No install, existing DB, real data, TCP or cloud. Not a hermetic/OS sandbox or security/supply-chain audit.',
  evidence_policy:'R01-R39 are actual PG methods. Privileged malformed bindings/logical metadata loss/trigger-bypassed corruption, latches, aborts and driver faults/projections are explicitly controlled synthetic probes, not natural wire faults, Auth, remote attestation, backup/restore or a deployed service. Nontransactional sequence counters detect even rolled-back effect/control DML attempts.',
  runner_controls:[],exclusions:['real memory/private checkpoint/conversations/user devices/models or companion experience',
    'real Auth/session, production private reconciler/maintenance/admission issuer, trusted request-to-scope resolver, business writes/expected-version/full no-op or HTTP/MCP integration',
    'online installation/cutover of an existing database or retroactive protection against arbitrary unfenced historical binaries',
    'rollback/absent/unknown pending clearance or cancellation, new execution/reservation during reconciliation, receipt reissuance, body repair or deletion/retirement',
    'deployment generation switch, atomic two-side epoch transition, failover, backup/restore/crash/WAL recovery or whole P-03 acceptance',
    'independent failure/recovery/permission domains or external anti-rollback/current-head anchor; privileged admin/host/connectors/maintenance remain trusted; control SQL cannot independently verify another PG',
    'secret custody/material/cross-version continuity, production retention/marker retirement/compaction',
    'atomic network delivery/revocation, acknowledgment, global/multiworker resource protection, performance/provider certification',
    'M01-M10/whole PI-1, cloud/resources/costs/Actions/Ready/merge/deploy/sync']};
let staged,identity,marker,reportPath,activeChild,interrupted=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{interrupted=true;if(activeChild?.pid)try{process.kill(-activeChild.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}});
function owned(){const s=fs.lstatSync(staged);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(staged,'owned-by-this-run'),'utf8'),marker,'RUNNER_MARKER_CHANGED');}
function inventory(source){const found=[...source.matchAll(/^test\('(R\d{2}) [^']+',async\(\)=>\{/gm)].map(m=>m[1]);assert(found.length,'EMPTY_INVENTORY');assert.equal(new Set(found).size,found.length,'DUPLICATE_INVENTORY');assert.deepEqual(found,ids,'INVENTORY_DRIFT');return found;}
function summary(text,expected=ids,allowFailures=false){
  const count=name=>{const found=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm'))];assert.equal(found.length,1,'MISSING_TAP_SUMMARY');return Number(found[0][1]);};
  const s={unit:'node_actual_pg_control_fence_committed_reconciliation_methods',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
  assert.equal(s.total,expected.length,'TEST_COUNT_MISMATCH');assert.equal(s.cancelled+s.skipped+s.todo,0,'NONPASS_TESTS');assert.deepEqual([...text.matchAll(/^# Subtest: (R\d{2}) /gm)].map(m=>m[1]),expected,'DISCOVERY_MISMATCH');
  assert.equal(s.passed+s.failed,s.total,'INCOMPLETE_TESTS');if(!allowFailures)assert.equal(s.failed,0,'TEST_SUITE_FAILED');return s;
}
function metadata(text){const found=[...text.matchAll(/^# PI118_META (.+)$/gm)];assert.equal(found.length,1,'ENGINE_METADATA_MISSING');return JSON.parse(found[0][1]);}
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
async function mutated(file,change,fn){owned();assert([moduleFile,adapterFile,controlFile,localFile].includes(file));const p=path.join(staged,file),original=fs.readFileSync(p,'utf8'),next=change(original);assert.notEqual(original,next);try{fs.writeFileSync(p,next);return await fn();}finally{owned();fs.writeFileSync(p,original);}}
const installedPaths=[];
function runtimeHashes(){const result={};function walk(dir){for(const name of fs.readdirSync(dir).sort()){const p=path.join(dir,name),s=fs.lstatSync(p);assert(!s.isSymbolicLink(),'DEPENDENCY_RUNTIME_LINK');if(s.isDirectory())walk(p);else if(s.isFile()&&/\.(?:js|mjs|cjs|json)$/.test(name)){result[path.relative(root,p)]=hash(p);assert(Object.keys(result).length<=4096,'DEPENDENCY_FILE_BUDGET');}}}for(const f of installedPaths)if(!f.includes('/@embedded-postgres/linux-x64/'))walk(path.dirname(path.join(root,f)));assert(Object.keys(result).length,'DEPENDENCY_RUNTIME_EMPTY');return result;}
try{
  if(process.argv.length===4&&process.argv[2]==='--report'){assert.equal(path.resolve(process.argv[3]),path.join(root,'docs/verification/pi118-validation.json'),'REPORT_PATH_NOT_ALLOWED');reportPath=path.resolve(process.argv[3]);}else assert.equal(process.argv.length,2,'USAGE_ERROR');
  assert.equal(process.platform,'linux');assert.equal(process.arch,'x64');assert(Number(process.versions.node.split('.')[0])>=22);assert(process.getuid()!==0,'NONROOT_REQUIRED');fs.accessSync(process.execPath,fs.constants.X_OK);
  for(const dir of ['scripts','contracts',...groups.flatMap(([base])=>[base,base+'node_modules']),pg+'sql',pg+'idempotency',pg+'governance',pg+'coordination',pg+'fencing',pg+'reconciliation',api+'v0.1',api+'raw-json',api+'idempotency'])assert(fs.lstatSync(path.join(root,dir)).isDirectory(),'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length,31);report.inputs_sha256=fingerprints(root);report.environment.existing_development_dependencies={};report.environment.installed_manifests_sha256={};
  for(const[base,pins]of groups){const pkg=JSON.parse(fs.readFileSync(path.join(root,base,'package.json'),'utf8')),lock=JSON.parse(fs.readFileSync(path.join(root,base,'package-lock.json'),'utf8'));assert.equal(pkg.private,true);assert.equal(pkg.dependencies,undefined);assert.deepEqual(pkg.devDependencies,pins);assert.deepEqual(lock.packages[''].devDependencies,pins);
    for(const[relative,spec]of Object.entries(lock.packages))if(relative){assert.match(relative,/^node_modules\/(?:@[^/]+\/)?[^/]+$/);assert.equal(spec.dev,true);assert(spec.resolved.startsWith('https://registry.npmjs.org/')&&spec.integrity.startsWith('sha512-'));assert.equal(Boolean(spec.hasInstallScript),relative==='node_modules/@embedded-postgres/linux-x64','UNREVIEWED_INSTALL_SCRIPT');
      const f=base+relative+'/package.json';assert(fs.lstatSync(path.join(root,f)).isFile());const installed=JSON.parse(fs.readFileSync(path.join(root,f),'utf8'));assert.equal(installed.name,relative.slice('node_modules/'.length));assert.equal(installed.version,spec.version);installedPaths.push(f);report.environment.existing_development_dependencies[installed.name]=installed.version;report.environment.installed_manifests_sha256[f]=hash(path.join(root,f));
      if(installed.name==='@embedded-postgres/linux-x64')assert.deepEqual(installed.scripts,{start:'tsc -w',build:'tsc',lint:'eslint ./src',download:'node scripts/download.js',postinstall:'node scripts/hydrate-symlinks.js'});
    }
  }
  assert.equal(installedPaths.length,21);report.environment.dependency_runtime_sha256=runtimeHashes();const native=path.join(root,pg,'node_modules/@embedded-postgres/linux-x64/native');report.environment.native_files_sha256={};for(const f of ['bin/initdb','bin/postgres','pg-symlinks.json']){assert(fs.lstatSync(path.join(native,f)).isFile());report.environment.native_files_sha256[f]=hash(path.join(native,f));}
  staged=fs.mkdtempSync('/tmp/pi118-verify-');fs.chmodSync(staged,0o700);identity=fs.lstatSync(staged);marker=randomBytes(24).toString('hex');fs.writeFileSync(path.join(staged,'owned-by-this-run'),marker,{mode:0o600,flag:'wx'});fs.mkdirSync(path.join(staged,'home'),{mode:0o700});
  for(const f of inputs){const dest=path.join(staged,f);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,f),dest);}for(const[base]of groups)fs.symlinkSync(path.join(root,base,'node_modules'),path.join(staged,base,'node_modules'),'dir');
  const syntax=inputs.filter(f=>f.endsWith('.mjs'));for(const f of syntax)await run(['--check',f]);report.syntax={checked_modules:syntax.length};const source=fs.readFileSync(path.join(staged,tests),'utf8');inventory(source);
  const args=['--test','--test-concurrency=1','--test-reporter=tap',tests],formal=await run(args);report.suite=summary(formal.stdout);report.database=metadata(formal.stdout);
  for(const side of ['local','control']){assert.equal(report.database[side].version,'170011');assert.equal(report.database[side].tcp,'');assert.equal(report.database[side].fsync,'on');assert.equal(report.database[side].sync,'on');}
  async function tiny(name,contents,expectedExit,expectedError,expectedIds=ids){const f=name+'.test.mjs';fs.writeFileSync(path.join(staged,f),contents);const child=await run(['--test','--test-reporter=tap',f],expectedExit);assert.throws(()=>summary(child.stdout,expectedIds),e=>e instanceof assert.AssertionError&&e.message.includes(expectedError));report.runner_controls.push({name,kind:'actual_node_process',observed_exit:child.status,detected:expectedError});}
  await tiny('empty_test_discovery','',0,'TEST_COUNT_MISMATCH');assert.throws(()=>inventory(source+"\ntest('R01 duplicate method',async()=>{});\n"),e=>e.message.includes('DUPLICATE_INVENTORY'));report.runner_controls.push({name:'duplicate_literal_inventory',kind:'inventory_check_only',detected:'DUPLICATE_INVENTORY'});
  await tiny('unexpected_test_count',"import test from 'node:test';test('synthetic one',()=>{});\n",0,'TEST_COUNT_MISMATCH');await tiny('failed_assertion_is_not_pass',"import test from 'node:test';import assert from 'node:assert/strict';test('R01 synthetic fail',()=>assert.fail());\n",1,'TEST_SUITE_FAILED',['R01']);await tiny('skip_is_not_pass',"import test from 'node:test';test.skip('R01 synthetic skip',()=>{});\n",0,'NONPASS_TESTS',['R01']);
  async function negative(name,file,change,required){
    report.in_progress_control={name};const child=await mutated(file,change,()=>run(args,1)),s=summary(child.stdout,ids,true);assert(s.failed>0,'MUTATION_SURVIVED');assert.deepEqual(metadata(child.stdout),report.database,'MUTATION_ENGINE_DRIFT');
    const failedIds=[...child.stdout.matchAll(/^not ok \d+ - (R\d{2}) /gm)].map(m=>m[1]);report.in_progress_control.failed_method_ids=failedIds;report.in_progress_control.required_observations=[];
    for(const id of required){const block=child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0];const code=block?.match(/^  code: '([A-Z0-9_]+)'$/m)?.[1]??'MISSING';
      report.in_progress_control.required_observations.push({id,code});assert.equal(code,'ERR_ASSERTION','EXPECTED_CONTENT_ASSERTION_MISSING');
    }
    report.runner_controls.push({name,kind:file.endsWith('.sql')?'temporary_sql_mutation_actual_two_pg':'temporary_js_mutation_actual_two_pg',observed_exit:child.status,failed_methods:s.failed,failed_method_ids:failedIds,required_assertion_failures:required});delete report.in_progress_control;
  }
  const ownerLock="  PERFORM 1 FROM pi14_core.principals p WHERE p.owner_id=o FOR UPDATE;\n  IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='PI118_UNAVAILABLE'; END IF;\n";
  const fenceRead='  SELECT f.admission_epoch INTO current_epoch FROM pi118_core.fences f WHERE f.owner_id=o FOR SHARE;\n';
  const maintenanceRead='  SELECT f.admission_epoch INTO current_epoch FROM pi118_core.fences f WHERE f.owner_id=o FOR UPDATE;';
  const gateCall='  PERFORM pi118_private.require_admission(o,a);\n';
  await negative('ignore_control_epoch_mismatch',controlFile,s=>replaceOnce(s,'admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch','admitted IS NULL OR current_epoch IS NULL'),['R05','R37']);
  await negative('allow_missing_control_admission',controlFile,s=>replaceOnce(s,'admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch','current_epoch IS NULL OR admitted<>current_epoch'),['R11','R12']);
  await negative('omit_control_backend_binding',controlFile,s=>replaceOnce(replaceOnce(s,'USING (backend_pid=pg_backend_pid() AND transaction_id=pg_current_xact_id()','USING (transaction_id=pg_current_xact_id()'),'WHERE x.backend_pid=pg_backend_pid() AND x.transaction_id=pg_current_xact_id()','WHERE x.transaction_id=pg_current_xact_id()'),['R11']);
  await negative('omit_control_xid_binding',controlFile,s=>replaceOnce(replaceOnce(s,'AND transaction_id=pg_current_xact_id() ',' '),'AND x.transaction_id=pg_current_xact_id() ',' '),['R11']);
  await negative('omit_control_login_binding',controlFile,s=>replaceOnce(replaceOnce(s,' AND session_login=session_user\n','\n'),' AND x.session_login=session_user AND x.owner_id=o',' AND x.owner_id=o'),['R11']);
  await negative('omit_control_owner_actor_binding',controlFile,s=>replaceOnce(replaceOnce(s,'\n  AND (owner_id,actor_id)=((pi14_fixture.current_context()).owner_id,(pi14_fixture.current_context()).actor_id));',');'),' AND x.owner_id=o AND x.actor_id=a;',';'),['R11']);
  const revokeOld='REVOKE EXECUTE ON FUNCTION pi115_entry.reserve_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint),\n  pi115_entry.confirm_probe(uuid,uuid,text,text,text,text,text,text,uuid,bigint,bigint,uuid,text),\n  pi115_entry.matches_head(uuid,uuid,text,uuid,bigint,bigint,text) FROM pi14_api;';
  await negative('leave_old_control_entries_executable',controlFile,s=>replaceOnce(s,revokeOld,''),['R01']);
  await negative('omit_control_gate_owner_lock',controlFile,s=>replaceOnce(s,ownerLock+'  SELECT x.admission_epoch','  SELECT x.admission_epoch'),['R10']);
  await negative('cache_control_fence_before_owner_lock',controlFile,s=>replaceOnce(replaceOnce(s,fenceRead,''),ownerLock+'  SELECT x.admission_epoch',fenceRead.replace(' FOR SHARE','')+ownerLock+'  SELECT x.admission_epoch'),['R05','R10']);
  await negative('omit_control_maintenance_owner_lock',controlFile,s=>replaceOnce(s,ownerLock+maintenanceRead,maintenanceRead),['R39']);
  await negative('ignore_control_expected_epoch',controlFile,s=>replaceOnce(s,'IF current_epoch IS NULL OR current_epoch<>expected_epoch THEN','IF current_epoch IS NULL THEN'),['R13','R14']);
  await negative('disable_control_admission_rls',controlFile,s=>replaceOnce(s,"EXECUTE format('ALTER TABLE pi118_core.%I ENABLE ROW LEVEL SECURITY',n);","EXECUTE format('ALTER TABLE pi118_core.%I DISABLE ROW LEVEL SECURITY',n);"),['R01','R34']);
  await negative('omit_control_monotonic_guard',controlFile,s=>replaceOnce(s,"  IF NEW.owner_id IS DISTINCT FROM OLD.owner_id OR OLD.admission_epoch>=9007199254740991 OR NEW.admission_epoch<>OLD.admission_epoch+1 THEN\n    RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='PI118_FENCE_NOT_MONOTONIC'; END IF;\n",''),['R13']);
  await negative('ignore_private_local_epoch',localFile,s=>replaceOnce(s,'admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch','admitted IS NULL OR current_epoch IS NULL'),['R36']);
  await negative('allow_missing_private_local_admission',localFile,s=>replaceOnce(s,'admitted IS NULL OR current_epoch IS NULL OR admitted<>current_epoch','current_epoch IS NULL OR admitted<>current_epoch'),['R36']);
  await negative('omit_private_local_owner_lock',localFile,s=>replaceOnce(s,ownerLock,''),['R20','R23']);
  await negative('omit_private_used_key_mirror',localFile,s=>replaceOnce(s,'IF NOT FOUND OR (k.fingerprint_contract,k.api_version,k.key_version,k.request_digest,k.scope_id,k.effect_id,k.effect_version)\n    IS DISTINCT FROM (fc,av,kv,rd,sid,b.effect_id,b.effect_version)','IF NOT FOUND'),['R26']);
  await negative('omit_private_effect_existence',localFile,s=>replaceOnce(s,'    OR NOT EXISTS (SELECT 1 FROM pi114_core.effects x WHERE (x.owner_id,x.actor_id,x.operation,x.scope_id,x.effect_id,x.effect_version)\n      =(o,a,op,sid,b.effect_id,b.effect_version))\n',''),['R26']);
  await negative('omit_private_sql_result_digest',localFile,s=>replaceOnce(s,'    OR b.commit_digest IS DISTINCT FROM pi116_private.result_digest(o,a,op,fc,av,kv,kd,rd,sid,g,seq,rid,b.effect_id,b.effect_version)\n',''),['R26']);
  await negative('omit_original_control_inspection_binding',controlFile,s=>replaceOnce(s,'IF NOT FOUND OR (r.fingerprint_contract,r.api_version,r.key_version,r.request_digest,r.scope_id,r.generation,r.control_seq,r.reservation_id)\n    IS DISTINCT FROM (fc,av,kv,rd,sid,g,seq,rid) OR h.owner_id IS NULL','IF NOT FOUND OR h.owner_id IS NULL'),['R38']);
  await negative('omit_actual_confirmation',moduleFile,s=>replaceOnce(s,'const confirmed=one(await control.query(confirmSql,[...tuple,proof.commit_digest]),controlNames);',"const confirmed={disposition:'CONFIRMED_LOCAL',generation:tuple[9],control_seq:tuple[10],reservation_id:tuple[11],commit_digest:proof.commit_digest};"),['R03']);
  await negative('omit_actual_control_commit',moduleFile,s=>replaceOnce(s,"const value=await fn(c),end=await c.query('COMMIT');","const value=await fn(c),end=connect===connect_control?{command:'COMMIT'}:await c.query('COMMIT');"),['R03','R31']);
  await negative('ignore_aborted_commit_command',moduleFile,s=>replaceOnce(s,"if(end?.command!=='COMMIT')stop('UNAVAILABLE');",''),['R32']);
  await negative('omit_independent_node_digest',moduleFile,s=>replaceOnce(s,'||proof.commit_digest!==resultDigest(tuple,proof)',''),['R30']);
  await negative('release_local_owner_before_control_commit',moduleFile,s=>replaceOnce(s,'          await transaction(connect_control,binding,async control=>{',"          await local.query('COMMIT');\n          await transaction(connect_control,binding,async control=>{"),['R22','R23']);
  await negative('auto_upgrade_old_control_host',adapterFile,s=>replaceOnce(s,'if(bind_control)await admitControl(pair.control,c,binding.identity,captured);',"if(bind_control)await admitControl(pair.control,c,binding.identity,(await pair.control.admin.query('SELECT admission_epoch FROM pi118_core.fences WHERE owner_id=$1',[binding.identity.owner_id])).rows[0]?.admission_epoch);"),['R15','R35']);
  await negative('auto_upgrade_private_reconciler_epochs',adapterFile,s=>replaceOnce(s,'epoch:selected[side],bind_admission:admission',"epoch:(await pair[side].admin.query('SELECT admission_epoch FROM '+(side==='local'?'pi117_core.fences':'pi118_core.fences')+' WHERE owner_id=$1',[context.owner_id])).rows[0]?.admission_epoch,bind_admission:admission"),['R35','R36']);
  await negative('omit_confirmation_admission_gate',controlFile,s=>replaceOnce(s,gateCall+'  RETURN QUERY SELECT * FROM pi115_entry.confirm_probe','  RETURN QUERY SELECT * FROM pi115_entry.confirm_probe'),['R37']);
  await negative('omit_live_head_admission_gate',controlFile,s=>replaceOnce(s,gateCall+'  RETURN pi115_entry.matches_head','  RETURN pi115_entry.matches_head'),['R37']);
  await negative('omit_private_inspection_admission_gate',controlFile,s=>replaceOnce(s,gateCall+'  PERFORM pi115_private.require_probe','  PERFORM pi115_private.require_probe'),['R36']);
  assert.equal(report.runner_controls.length,35,'CONTROL_INVENTORY_DRIFT');assert.deepEqual(fingerprints(root),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');assert.deepEqual(fingerprints(staged),report.inputs_sha256,'STAGED_INPUT_CHANGED');assert.deepEqual(runtimeHashes(),report.environment.dependency_runtime_sha256,'DEPENDENCY_RUNTIME_CHANGED');for(const[f,d]of Object.entries(report.environment.native_files_sha256))assert.equal(hash(path.join(native,f)),d,'NATIVE_INPUT_CHANGED');for(const[f,d]of Object.entries(report.environment.installed_manifests_sha256))assert.equal(hash(path.join(root,f)),d,'INSTALLED_MANIFEST_CHANGED');report.input_fingerprints_unchanged=true;report.status='passed';
}catch(e){report.status='failed';report.failure=e instanceof assert.AssertionError?e.message.split('\n')[0]:'VALIDATION_RUNNER_ERROR';process.exitCode=1;}
finally{try{if(staged){owned();fs.rmSync(staged,{recursive:true});report.temporary_clusters_and_runner_cleanup='completed';}else report.temporary_clusters_and_runner_cleanup='not_started';}catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}report.finished_utc=new Date().toISOString();if(reportPath){assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(),'REPORT_PARENT_LINK_NOT_ALLOWED');if(fs.existsSync(reportPath))assert(fs.lstatSync(reportPath).isFile(),'REPORT_LINK_NOT_ALLOWED');fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');}console.log(JSON.stringify(report,null,2));}
