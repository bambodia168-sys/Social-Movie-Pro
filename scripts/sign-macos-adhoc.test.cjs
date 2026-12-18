// Exercise traversal order without requiring a macOS signing identity.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const vm=require('node:vm');

test('sign framework helpers before framework executable, and outer app last',async()=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'smp-sign-order-'));
  try {
    const app=path.join(root,'Social Movie Pro.app');
    const framework=path.join(app,'Contents/Frameworks/Electron Framework.framework/Versions/A');
    const binary=path.join(framework,'Electron Framework');
    const helper=path.join(framework,'Helpers/chrome_crashpad_handler');
    fs.mkdirSync(path.dirname(helper),{recursive:true});
    for(const file of [binary,helper])fs.writeFileSync(file,Buffer.from('cffaedfe','hex'));
    const signed=[];
    const context={module:{exports:{}},Buffer,console,process:{env:{}},
      require:name=>name==='node:child_process'?{spawnSync:(command,args)=>{
        if(command.endsWith('/file'))return{status:0,stdout:'Mach-O'};
        if(args.includes('--sign'))signed.push(args.at(-1));
        return{status:0};
      }}:require(name)};
    vm.runInNewContext(fs.readFileSync(path.join(__dirname,'sign-macos-adhoc.cjs'),'utf8'),context);
    await context.module.exports({electronPlatformName:'darwin',appOutDir:root,
      packager:{appInfo:{productFilename:'Social Movie Pro'}}});
    assert.ok(signed.includes(helper)&&signed.includes(binary));
    assert.ok(signed.indexOf(helper)<signed.indexOf(binary));
    assert.equal(signed.at(-1),app);
  }finally{fs.rmSync(root,{recursive:true,force:true});}
});
