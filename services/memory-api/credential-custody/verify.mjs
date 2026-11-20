/** Owned one-shot local runtime verification. No cloud/account/config/credential lookup or install. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
const parent=fs.mkdtempSync(path.join(os.tmpdir(),'custody-local-'));fs.chmodSync(parent,0o700);
const identity=fs.lstatSync(parent), marker=randomBytes(24).toString('hex');
fs.writeFileSync(path.join(parent,'owned-runner'),marker,{mode:0o600,flag:'wx'});
const root=fs.mkdtempSync(path.join(parent,'custody-state-'));fs.chmodSync(root,0o700);
fs.writeFileSync(path.join(root,'owned-state'),marker,{mode:0o600,flag:'wx'});
let child,timer,hardStop,timedOut=false,cleaned=false,exitCode=1;
function kill(signal){try{process.kill(-child.pid,signal);}catch(e){if(e.code!=='ESRCH')throw e;}}
try{
  child=spawn(process.execPath,['--test','--test-reporter=tap','--test-timeout=120000',fileURLToPath(new URL('./custody.test.mjs',import.meta.url))],{
    cwd:fileURLToPath(new URL('.',import.meta.url)),detached:true,stdio:['ignore','inherit','inherit'],
    env:{PATH:'/usr/local/bin:/usr/bin:/bin',HOME:parent,TMPDIR:parent,LANG:'C',LC_ALL:'C',TZ:'UTC',NODE_OPTIONS:'',NODE_DISABLE_COMPILE_CACHE:'1',
      PI1_CUSTODY_TEST:'fresh-local-only-v1',CUSTODY_TEST_ROOT:root}});
  timer=setTimeout(()=>{timedOut=true;kill('SIGTERM');hardStop=setTimeout(()=>kill('SIGKILL'),1000);},150000);
  const end=await new Promise((resolve,reject)=>{child.once('error',reject);child.once('exit',(code,signal)=>resolve({code,signal}));});
  clearTimeout(timer);clearTimeout(hardStop);
  assert(!timedOut&&end.signal===null&&Number.isInteger(end.code),'CUSTODY_TEST_EXIT_UNKNOWN');exitCode=end.code;
  let alive=true;try{process.kill(-child.pid,0);}catch(e){if(e.code==='ESRCH')alive=false;else throw e;}
  assert(!alive,'CUSTODY_RUNTIME_PROCESS_GROUP_REMAINS');
  const current=fs.lstatSync(parent);assert(current.isDirectory()&&current.dev===identity.dev&&current.ino===identity.ino);
  assert.equal(fs.readFileSync(path.join(parent,'owned-runner'),'utf8'),marker);
  assert.equal(fs.readFileSync(path.join(root,'owned-state'),'utf8'),marker);
  fs.rmSync(parent,{recursive:true});cleaned=true;
}catch{
  if(child?.pid)try{kill('SIGKILL');}catch{}
  exitCode=1; // Unknown process/cleanup state retains only this owned directory; never sweep other storage.
}finally{
  clearTimeout(timer);clearTimeout(hardStop);
  console.log(JSON.stringify({status:'CUSTODY_LOCAL_VERIFICATION_EXIT',exit_code:exitCode,cleanup_confirmed:cleaned,timed_out:timedOut}));
  process.exitCode=exitCode;
}
