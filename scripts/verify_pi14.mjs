#!/usr/bin/env node
/** PI-1.4: real, fresh synthetic PostgreSQL only. No URL/path/data input or network download. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';

const root=fileURLToPath(new URL('../',import.meta.url)),base='contracts/postgres/';
const files=['package.json','package-lock.json','prepare.mjs','cluster.mjs','fixtures.mjs','test.mjs','sql/context_fixture.sql','sql/baseline.sql'].map(f=>base+f).concat('scripts/verify_pi14.mjs');
const expectedMethods=44;
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=()=>Object.fromEntries(files.map(f=>{assert(fs.lstatSync(path.join(root,f)).isFile(),'NONREGULAR_PUBLIC_INPUT');return[f,hash(path.join(root,f))];}));
const report={scope:'PI-1.4 isolated PostgreSQL design validation, synthetic data only',status:'running',started_utc:new Date().toISOString(),
  environment:{platform:process.platform,arch:process.arch,node:process.version},
  input_policy:'Nine named public source/SQL/package files; installed locked development dependencies. No runtime data or private checkpoint.',
  runner_controls:[],
  exclusions:['Supabase/cloud resources or provider version certification','Auth/JWT/session security or a production trusted-context injector',
    'full eleven-operation Memory API/HTTP/raw JSON parser','source/evidence/dependency workflow or content filtering',
    'idempotency/receipt/independent governance ledger','deletion/retention/purge/backup/restore implementation',
    'network send gate/streaming/cache/cursor correctness','real memory or private checkpoint','existing nine tools/MCP/Agent adapters',
    'deployment/merge/public database port','Windows/Cline/LocModel workstation']};
let staged,identity,token,reportPath,activeChild,interrupted=false;
// Do not leave a detached test/postgres group running if the foreground verifier is stopped.
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{
  interrupted=true;
  if(activeChild?.pid){try{process.kill(-activeChild.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}}
});
function abort(code){throw new Error(code);}
function owned(){const s=fs.lstatSync(staged);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(staged,'owned-by-this-run'),'utf8'),token,'RUNNER_MARKER_CHANGED');}
function summary(text){
  function count(name){const m=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm'))];assert.equal(m.length,1,'NODE_SUMMARY_MISSING');return Number(m[0][1]);}
  return {unit:'node_test_methods_with_actual_postgresql',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
}
function inventory(names){
  if(!names.length)abort('EMPTY_TEST_INVENTORY');
  if(new Set(names).size!==names.length||new Set(names.map(n=>n.slice(0,3))).size!==names.length)abort('DUPLICATE_TEST_INVENTORY');
  assert.deepEqual(names.map(n=>n.slice(0,3)),Array.from({length:expectedMethods},(_,i)=>'D'+String(i+1).padStart(2,'0')),'TEST_INVENTORY_DRIFT');
  return names;
}
function passed(text,names){
  const s=summary(text);
  if(!s.total||s.failed||s.cancelled||s.skipped||s.todo||s.passed!==s.total)abort('NODE_SUITE_FAILED');
  const observed=[...text.matchAll(/^ok \d+ - (D\d{2} .+)$/gm)].map(m=>m[1]);
  if(s.total!==names.length||JSON.stringify(observed)!==JSON.stringify(names))abort('METHOD_INVENTORY_MISMATCH');
  return {...s,methods:observed};
}
async function run(args,{expected=0,control}={}){
  owned();if(interrupted)abort('VERIFICATION_INTERRUPTED');
  // Allowlist, never {...process.env}: no PG*, .pgpass/HOME, NODE_OPTIONS/PATH,
  // proxy, cloud credential, native-selection or connection-string inheritance.
  const env={PATH:path.dirname(process.execPath)+':/usr/bin:/bin',HOME:path.join(staged,'home'),TMPDIR:staged,
    LANG:'C',LC_ALL:'C',TZ:'UTC',NODE_DISABLE_COMPILE_CACHE:'1'};
  if(control)env.PI14_SQL_CONTROL=control;
  const child=spawn(process.execPath,args,{cwd:staged,env,detached:true,stdio:['ignore','pipe','pipe']});activeChild=child;
  let out='',err='',fault;
  function kill(){if(child.pid){try{process.kill(-child.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')fault='PROCESS_GROUP_CLEANUP_FAILED';}}}
  const timeout=setTimeout(()=>{fault='CHILD_TIMEOUT';kill();},90000);
  const collect=(key,chunk)=>{
    if(key==='out')out+=chunk.toString('utf8');else err+=chunk.toString('utf8');
    if(out.length+err.length>4*1024*1024){fault='CHILD_OUTPUT_BUDGET';kill();}
  };
  child.stdout.on('data',b=>collect('out',b));child.stderr.on('data',b=>collect('err',b));
  const result=await new Promise(resolve=>{child.once('error',()=>{fault='CHILD_SPAWN_FAILED';resolve({status:null,signal:null});});child.once('close',(status,signal)=>resolve({status,signal}));});
  clearTimeout(timeout);activeChild=undefined;
  if(child.pid){try{process.kill(-child.pid,0);fault??='CHILD_LEFT_PROCESS_GROUP';kill();}catch(e){if(e.code!=='ESRCH')fault??='PROCESS_GROUP_INSPECTION_FAILED';}}
  if(interrupted)abort('VERIFICATION_INTERRUPTED');if(fault)abort(fault);
  if(result.signal||result.status!==expected)abort('UNEXPECTED_CHILD_EXIT');
  assert.equal(err,'','UNEXPECTED_CHILD_STDERR');
  return {...result,stdout:out};
}
function detected(name,fn,code,extra={}){
  assert.throws(fn,e=>e.message===code,'RUNNER_CONTROL_DID_NOT_DETECT_FAULT');
  report.runner_controls.push({name,detected:code,...extra});
}
try{
  for(let i=2;i<process.argv.length;i++){
    if(process.argv[i]==='--report'&&process.argv[i+1]&&!reportPath)reportPath=path.resolve(process.argv[++i]);else abort('USAGE_ERROR');
  }
  if(reportPath&&reportPath!==path.join(root,'docs/verification/pi14-validation.json')){reportPath=undefined;abort('REPORT_PATH_NOT_ALLOWED');}
  assert.equal(process.platform,'linux','LINUX_X64_REQUIRED');assert.equal(process.arch,'x64','LINUX_X64_REQUIRED');assert(Number(process.versions.node.split('.')[0])>=22,'NODE_22_REQUIRED');assert(process.getuid()!==0,'NONROOT_REQUIRED');
  fs.accessSync(process.execPath,fs.constants.X_OK);
  for(const dir of ['scripts','contracts','contracts/postgres','contracts/postgres/sql','contracts/postgres/node_modules'])assert(fs.lstatSync(path.join(root,dir)).isDirectory(),'NONREGULAR_INPUT_DIRECTORY');
  report.inputs_sha256=fingerprints();
  const pkg=JSON.parse(fs.readFileSync(path.join(root,base,'package.json'),'utf8')),lock=JSON.parse(fs.readFileSync(path.join(root,base,'package-lock.json'),'utf8'));
  assert.equal(pkg.private,true);assert.equal(pkg.dependencies,undefined,'DEVELOPMENT_ONLY');assert.deepEqual(pkg.devDependencies,{'@embedded-postgres/linux-x64':'17.11.0-beta.19',pg:'8.23.1'},'PIN_DRIFT');assert.deepEqual(lock.packages[''].devDependencies,pkg.devDependencies,'LOCK_DRIFT');
  report.environment.development_dependencies={};
  for(const [relative,p]of Object.entries(lock.packages)){
    if(!relative)continue;
    assert(/^node_modules\/(?:@[^/]+\/)?[^/]+$/.test(relative),'DEPENDENCY_PATH_NOT_ALLOWED');assert.equal(p.dev,true);
    assert(p.resolved.startsWith('https://registry.npmjs.org/')&&p.integrity.startsWith('sha512-'),'DEPENDENCY_NOT_PINNED');
    assert.equal(Boolean(p.hasInstallScript),relative==='node_modules/@embedded-postgres/linux-x64','UNREVIEWED_INSTALL_SCRIPT');
    const manifest=path.join(root,base,relative,'package.json');assert(fs.lstatSync(manifest).isFile());
    const installed=JSON.parse(fs.readFileSync(manifest,'utf8'));assert.equal(installed.version,p.version,'INSTALLED_DEPENDENCY_DRIFT');report.environment.development_dependencies[installed.name]=installed.version;
    if(installed.name==='@embedded-postgres/linux-x64')assert.deepEqual(installed.scripts,{start:'tsc -w',build:'tsc',lint:'eslint ./src',download:'node scripts/download.js',postinstall:'node scripts/hydrate-symlinks.js'},'VENDOR_HOOK_DRIFT');
  }
  const native=path.join(root,base,'node_modules/@embedded-postgres/linux-x64/native');
  report.environment.native_files_sha256={};
  for(const f of ['bin/initdb','bin/postgres','pg-symlinks.json']){assert(fs.lstatSync(path.join(native,f)).isFile());report.environment.native_files_sha256[f]=hash(path.join(native,f));}
  staged=fs.mkdtempSync('/tmp/pi14-verify-');fs.chmodSync(staged,0o700);identity=fs.lstatSync(staged);token=randomBytes(24).toString('hex');fs.writeFileSync(path.join(staged,'owned-by-this-run'),token,{mode:0o600,flag:'wx'});fs.mkdirSync(path.join(staged,'home'),{mode:0o700});
  for(const file of files){const dest=path.join(staged,file);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,file),dest);}
  fs.symlinkSync(path.join(root,base,'node_modules'),path.join(staged,base,'node_modules'),'dir');
  let syntax=0;for(const file of files.filter(f=>f.endsWith('.mjs'))){await run(['--check',file]);syntax++;}report.syntax={checked_modules:syntax};
  const names=inventory([...fs.readFileSync(path.join(staged,base,'test.mjs'),'utf8').matchAll(/^test\('([^']+)', /gm)].map(m=>m[1]));
  const args=['--test','--test-concurrency=1','--test-reporter=tap',base+'test.mjs'];
  const formal=await run(args);
  report.database_suite=passed(formal.stdout,names);
  const meta=[...formal.stdout.matchAll(/^# PI14_META (.+)$/gm)];assert.equal(meta.length,1,'ENGINE_METADATA_MISSING');report.database=JSON.parse(meta[0][1]);assert.equal(report.database.version,'170011');assert.equal(report.database.tcp,'');
  detected('empty_test_inventory',()=>inventory([]),'EMPTY_TEST_INVENTORY');
  detected('duplicate_method_inventory',()=>inventory([names[0],names[0]]),'DUPLICATE_TEST_INVENTORY');
  detected('wrong_expected_method_count',()=>passed(formal.stdout,[...names,'D45 nonexistent control']),'METHOD_INVENTORY_MISMATCH');
  const failure=path.join(staged,'failure-control.test.mjs');fs.writeFileSync(failure,"import test from 'node:test';import assert from 'node:assert/strict';test('synthetic intentional failure',()=>assert.fail('control'));\n");
  const failed=await run(['--test','--test-reporter=tap',failure],{expected:1});detected('intentional_node_assertion',()=>passed(failed.stdout,[]),'NODE_SUITE_FAILED',{expected_exit:1,observed_exit:failed.status});
  const skipped=path.join(staged,'skip-control.test.mjs');fs.writeFileSync(skipped,"import test from 'node:test';test.skip('synthetic skipped control',()=>{});\n");
  const skip=await run(['--test','--test-reporter=tap',skipped]);detected('node_skip_is_not_a_pass',()=>passed(skip.stdout,[]),'NODE_SUITE_FAILED',{expected_exit:0,observed_exit:skip.status});
  const disabled=await run(args,{expected:1,control:'disable-content-rls'}),negative=summary(disabled.stdout);
  assert.equal(negative.total,expectedMethods);assert.equal(negative.cancelled+negative.skipped+negative.todo,0);
  const negativeMeta=[...disabled.stdout.matchAll(/^# PI14_META (.+)$/gm)];assert.equal(negativeMeta.length,1,'RLS_CONTROL_ENGINE_NOT_STARTED');assert.deepEqual(JSON.parse(negativeMeta[0][1]),report.database,'RLS_CONTROL_ENGINE_DRIFT');
  const failedIds=[...disabled.stdout.matchAll(/^not ok \d+ - (D\d{2}) /gm)].map(m=>m[1]);
  for(const id of ['D02','D07']){
    assert(failedIds.includes(id),'RLS_CONTROL_MUST_DETECT_ACTUAL_CONTENT_EXPOSURE');
    const block=disabled.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0];
    assert(block?.includes("code: 'ERR_ASSERTION'"),'RLS_CONTROL_MUST_FAIL_CONTENT_ASSERTION_NOT_BOOTSTRAP');
  }
  detected('disabled_content_rls_real_database',()=>passed(disabled.stdout,names),'NODE_SUITE_FAILED',{expected_exit:1,observed_exit:disabled.status,failed_method_ids:failedIds,required_content_assertion_failures:['D02','D07']});
  assert.deepEqual(fingerprints(),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');
  for(const [file,digest]of Object.entries(report.environment.native_files_sha256))assert.equal(hash(path.join(native,file)),digest,'NATIVE_INPUT_CHANGED_DURING_VALIDATION');
  for(const file of files)assert.equal(hash(path.join(staged,file)),report.inputs_sha256[file],'STAGED_INPUT_CHANGED');
  report.input_fingerprints_unchanged=true;report.status='passed';
}catch(error){
  report.status='failed';report.failure=error instanceof assert.AssertionError?error.message.split('\n')[0]:error.message;process.exitCode=1;
}finally{
  try{if(staged){owned();fs.rmSync(staged,{recursive:true});report.temporary_cluster_and_runner_cleanup='completed';}else report.temporary_cluster_and_runner_cleanup='not_started';}
  catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}
  report.finished_utc=new Date().toISOString();
  if(reportPath){
    assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(),'REPORT_PARENT_NOT_REGULAR');
    if(fs.existsSync(reportPath))assert(fs.lstatSync(reportPath).isFile(),'REPORT_NOT_REGULAR');
    fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');
  }
  console.log(JSON.stringify(report,null,2));
}
