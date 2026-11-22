/** Fresh synthetic cluster only. No supplied path/URL, existing cluster, TCP or cloud. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import {spawn,spawnSync} from 'node:child_process';
import {once} from 'node:events';
import {setTimeout as delay} from 'node:timers/promises';
import {prepareBinaries,native} from './prepare.mjs';

export async function startSyntheticCluster(){
  assert(process.getuid&&process.getuid()!==0,'PI14_NONROOT_REQUIRED');
  // Fail closed instead of letting pg/libpq consult a user's connection/passfile settings.
  assert(!Object.keys(process.env).some(k=>k.startsWith('PG')||k==='NODE_PG_FORCE_NATIVE'),'PI14_USE_SANITIZED_RUNNER');
  prepareBinaries();
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'pi14-'));
  fs.chmodSync(dir,0o700);
  const identity=fs.lstatSync(dir),token=crypto.randomBytes(24).toString('hex');
  const marker=path.join(dir,'owned-by-this-run');fs.writeFileSync(marker,token,{mode:0o600,flag:'wx'});
  const data=path.join(dir,'cluster'),socket=path.join(dir,'socket');fs.mkdirSync(socket,{mode:0o700});
  const adminPassword=crypto.randomBytes(24).toString('hex'),apiPassword=crypto.randomBytes(24).toString('hex');
  const passwordFile=path.join(dir,'bootstrap-password');fs.writeFileSync(passwordFile,adminPassword+'\n',{mode:0o600,flag:'wx'});
  const env={PATH:path.join(native,'bin')+':/usr/bin:/bin',LD_LIBRARY_PATH:path.join(native,'lib'),HOME:dir,LANG:'C',LC_ALL:'C',TZ:'UTC'};
  const bin=name=>path.join(native,'bin',name);
  const version=spawnSync(bin('postgres'),['--version'],{env,encoding:'utf8',timeout:10000});
  let server,admin,stopped=false;
  const clients=new Set();
  function owned(){const now=fs.lstatSync(dir);assert(now.isDirectory()&&now.dev===identity.dev&&now.ino===identity.ino,'PI14_TEMP_DIRECTORY_CHANGED');assert(fs.lstatSync(marker).isFile()&&fs.readFileSync(marker,'utf8')===token,'PI14_OWNERSHIP_MARKER_CHANGED');}
  async function stop(){
    if(stopped)return;
    const failures=[];
    for(const c of clients){try{await c.end();}catch{failures.push('CLIENT_CLOSE_FAILED');}}
    if(server?.pid&&server.exitCode===null&&server.signalCode===null){
      server.kill('SIGTERM');
      const exited=await Promise.race([once(server,'exit').then(()=>true),delay(8000,undefined,{ref:false}).then(()=>false)]);
      if(!exited){server.kill('SIGKILL');await once(server,'exit');failures.push('SERVER_REQUIRED_SIGKILL');}
    }
    owned();fs.rmSync(dir,{recursive:true});stopped=true;
    assert.equal(failures.length,0,failures.join(','));
  }
  try{
    assert.equal(version.status,0,'PI14_ENGINE_VERSION_FAILED');assert.match(version.stdout,/^postgres \(PostgreSQL\) 17\.11\s*$/,'PI14_ENGINE_VERSION_DRIFT');
    const init=spawnSync(bin('initdb'),['-D',data,'-U','pi14_admin','--pwfile='+passwordFile,'--auth-local=scram-sha-256','--auth-host=reject','--encoding=UTF8','--locale=C','--no-instructions'],{env,encoding:'utf8',timeout:30000,maxBuffer:1024*1024});
    assert.equal(init.status,0,'PI14_INITDB_FAILED');fs.unlinkSync(passwordFile);
    server=spawn(bin('postgres'),['-D',data,'-k',socket,'-p','5432','-c','listen_addresses=','-c','unix_socket_permissions=0700','-c','max_connections=12','-c','shared_buffers=16MB','-c','log_statement=none','-c','log_min_error_statement=panic','-c','log_error_verbosity=terse','-c','statement_timeout=8000','-c','idle_in_transaction_session_timeout=10000'],{env,stdio:['ignore','pipe','pipe']});
    await new Promise((resolve,reject)=>{
      let tail='';const timer=setTimeout(()=>finish(new Error('PI14_SERVER_START_TIMEOUT')),15000);
      const exited=()=>finish(new Error('PI14_SERVER_START_FAILED')),errored=()=>finish(new Error('PI14_SERVER_SPAWN_FAILED'));
      function finish(error){clearTimeout(timer);server.off('exit',exited);server.off('error',errored);server.stdout.off('data',chunk);server.stderr.off('data',chunk);error?reject(error):resolve();}
      function chunk(b){tail=(tail+b.toString('utf8')).slice(-4096);if(tail.includes('database system is ready to accept connections'))finish();}
      server.once('exit',exited);server.once('error',errored);server.stdout.on('data',chunk);server.stderr.on('data',chunk);
    });
    // Drain logs without persisting request/credential bodies or diagnostic paths.
    server.stdout.resume();server.stderr.resume();
    const {default:pg}=await import('pg');
    async function connect(user='pi14_api'){
      owned();assert(['pi14_admin','pi14_api'].includes(user),'PI14_UNSUPPORTED_FIXTURE_LOGIN');
      const c=new pg.Client({host:socket,port:5432,database:'postgres',user,password:user==='pi14_admin'?adminPassword:apiPassword,ssl:false,sslnegotiation:'postgres',replication:false,options:'-c search_path=pg_catalog',client_encoding:'UTF8',application_name:'pi14-synthetic',connectionTimeoutMillis:4000,statement_timeout:8000,query_timeout:10000});
      c.on('error',()=>{});await c.connect();clients.add(c);c.once('end',()=>clients.delete(c));return c;
    }
    admin=await connect('pi14_admin');
    const settings=(await admin.query("SELECT current_setting('server_version_num') AS version, current_setting('listen_addresses') AS tcp, current_setting('fsync') AS fsync, current_setting('synchronous_commit') AS sync")).rows[0];
    assert.equal(settings.version,'170011');assert.equal(settings.tcp,'');assert.equal(settings.fsync,'on');assert.equal(settings.sync,'on');
    return {admin,connect,stop,apiPassword,engine:version.stdout.trim(),settings};
  }catch(error){await stop();throw error;}
}
