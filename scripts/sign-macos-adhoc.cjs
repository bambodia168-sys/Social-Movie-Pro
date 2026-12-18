// electron-builder 25 does not recognize "-" as an identity in the Keychain.
// For local candidates, sign every Mach-O and nested bundle before creating DMG.
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const magics = new Set(['feedface','cefaedfe','feedfacf','cffaedfe','cafebabe','bebafeca','cafebabf','bfbafeca']);
function run(command, args) {
  const r = spawnSync(command,args,{stdio:'inherit'});
  if(r.error || r.status!==0) throw new Error(command+' failed: '+args.at(-1));
}
function isMachO(file) {
  const fd=fs.openSync(file,'r');
  try {
    const bytes=Buffer.alloc(4);
    if(fs.readSync(fd,bytes,0,4,0)!==4 || !magics.has(bytes.toString('hex')))return false;
  } finally {fs.closeSync(fd);}
  const r=spawnSync('/usr/bin/file',['-b',file],{encoding:'utf8'});
  if(r.error || r.status!==0) throw new Error('Cannot identify '+file);
  return r.stdout.includes('Mach-O');
}
module.exports = async function(context) {
  if(context.electronPlatformName!=='darwin' || process.env.SMP_MAC_SIGNING==='developer-id')return;
  const app=path.join(context.appOutDir,context.packager.appInfo.productFilename+'.app');
  const sign=entry=>run('/usr/bin/codesign',['--force','--sign','-','--timestamp=none',entry]);
  let count=0;
  function visit(dir) {
    // A framework executable can itself represent the complete framework to
    // codesign. Sign its subdirectories (Helpers/Libraries) before that file.
    // Intel Electron binaries do not necessarily have an existing signature.
    const entries=fs.readdirSync(dir,{withFileTypes:true});
    entries.sort((a,b)=>Number(b.isDirectory())-Number(a.isDirectory()));
    for (const entry of entries) {
      const file=path.join(dir,entry.name);
      if(entry.isSymbolicLink())continue;
      if(entry.isDirectory()){
        visit(file);
        if(/\.(app|framework|xpc|appex)$/.test(entry.name))sign(file);
      } else if(entry.isFile()&&isMachO(file)){sign(file);count++;}
    }
  }
  visit(app);
  sign(app);
  console.log('Signed '+count+' Mach-O files and app bundles for local testing.');
  run('/usr/bin/codesign',['--verify','--deep','--strict','--verbose=2',app]);
};
