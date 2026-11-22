/** Development-only preparation. No vendor lifecycle script is executed. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';

// Resolve without importing/executing the vendor wrapper; also works in an allowlisted runner copy.
export const packageRoot=path.resolve(path.dirname(createRequire(import.meta.url).resolve('@embedded-postgres/linux-x64')),'..');
export const native=path.join(packageRoot,'native');
const expected=[
  ['libecpg.so.6.17','libecpg.so'],['libecpg.so.6.17','libecpg.so.6'],
  ['libecpg_compat.so.3.17','libecpg_compat.so'],['libecpg_compat.so.3.17','libecpg_compat.so.3'],
  ['libicudata.so.60.2','libicudata.so'],['libicudata.so.60.2','libicudata.so.60'],
  ['libicui18n.so.60.2','libicui18n.so'],['libicui18n.so.60.2','libicui18n.so.60'],
  ['libicuuc.so.60.2','libicuuc.so'],['libicuuc.so.60.2','libicuuc.so.60'],
  ['libpgtypes.so.3.17','libpgtypes.so'],['libpgtypes.so.3.17','libpgtypes.so.3'],
  ['libpq.so.5.17','libpq.so'],['libpq.so.5.17','libpq.so.5']
].map(([source,target])=>({source:'native/lib/'+source,target:'native/lib/'+target}));
export function prepareBinaries(){
  assert.equal(process.platform,'linux','PI14_LINUX_X64_ONLY');assert.equal(process.arch,'x64','PI14_LINUX_X64_ONLY');
  for(const p of [packageRoot,native,path.join(native,'bin'),path.join(native,'lib')])assert(fs.lstatSync(p).isDirectory(),'PI14_PACKAGE_DIRECTORY_REQUIRED');
  const pkg=JSON.parse(fs.readFileSync(path.join(packageRoot,'package.json'),'utf8'));
  assert.equal(pkg.version,'17.11.0-beta.19','PI14_BINARY_PACKAGE_DRIFT');
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(native,'pg-symlinks.json'),'utf8')),expected,'PI14_SYMLINK_MANIFEST_DRIFT');
  for(const {source,target}of expected){
    const src=path.join(packageRoot,source),dest=path.join(packageRoot,target),relative=path.relative(path.dirname(dest),src);
    assert(fs.lstatSync(src).isFile(),'PI14_NONREGULAR_LIBRARY');
    let stat;try{stat=fs.lstatSync(dest);}catch(e){if(e.code!=='ENOENT')throw e;}
    if(stat)assert(stat.isSymbolicLink()&&fs.readlinkSync(dest)===relative,'PI14_UNEXPECTED_EXISTING_LINK');
    else fs.symlinkSync(relative,dest); // Only the fourteen reviewed, package-local library links.
  }
  for(const name of ['initdb','postgres']){const file=path.join(native,'bin',name);assert(fs.lstatSync(file).isFile(),'PI14_NONREGULAR_EXECUTABLE');fs.accessSync(file,fs.constants.X_OK);}
  return {links:expected.length,native};
}
