const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {createHash}=require('node:crypto');
const {createClient,targetFor,newer}=require('../electron/bambodia-client.cjs');
const key='BAM-'+'A'.repeat(48),productId='123456789',version='0.3.7',target='windows-x64';
const content=Buffer.from('test archive');
const latest={artifact_id:'42',version:'0.3.8',target,format:'zip',size_bytes:content.length,sha256:createHash('sha256').update(content).digest('hex'),release_notes:'New',download_url:'https://bambodia.com/api/v1/product-updates/42/download'};
function setup({product=productId,alter={},error=null,download=content,inspectArchive}={}){
 let saved=null,time=100000000,requests=[];
 const storage={read:async()=>saved,write:async v=>{saved={...v}}};
 const fetcher=async(url,opts)=>{
   requests.push({url,opts});
   if(error)throw error;
   const p=new URL(url).pathname;
   if(p.endsWith('/download'))return new Response(download);
   if(p.endsWith('/check'))return Response.json({valid:true,product_id:productId,installed_version:version,update_available:true,latest:{...latest,...alter}});
   if(p.endsWith('/deactivate'))return Response.json({valid:true,status:'deactivated'});
   return Response.json({valid:true,status:p.endsWith('/activate')?'activated':'active',product_id:productId});
 };
 const client=createClient({productId:product,version,target,storage,fetcher,now:()=>time,inspectArchive});
 return {client,requests,stored:()=>saved,advance:ms=>{time+=ms}};
}
test('unconfigured product never calls API or stores credentials',async()=>{
 const s=setup({product:null});assert.equal((await s.client.activate(key)).state,'not-configured');assert.equal(s.requests.length,0);assert.equal(s.stored(),null);
});
test('activation validates exact product, sends random installation secret only to fixed HTTPS origin',async()=>{
 const s=setup();const r=await s.client.activate(key);
 assert.equal(r.state,'active');assert.equal(r.latest.version,'0.3.8');assert.equal(s.requests.length,3);
 assert.match(s.stored().installation,/^[a-f0-9]{64}$/);
 for(const {url,opts} of s.requests){assert.equal(new URL(url).origin,'https://bambodia.com');assert.equal(opts.redirect,'error');assert.equal(opts.headers.Authorization,'Bearer '+key);assert.equal(opts.headers['X-Bambodia-Product'],productId);assert.equal(opts.headers['X-Bambodia-Installation-Key'],s.stored().installation)}
 assert.ok(!JSON.stringify(r).includes(key));assert.ok(!JSON.stringify(r).includes(s.stored().installation));
 assert.equal((await s.client.refresh()).state,'active');assert.equal(s.requests.length,3);
});
test('rejects malformed key before network',async()=>{const s=setup();assert.equal((await s.client.activate('bad')).state,'unverified');assert.equal(s.requests.length,0)});
test('deactivates without replacing installation secret',async()=>{const s=setup();await s.client.activate(key);const id=s.stored().installation;assert.equal((await s.client.deactivate()).state,'not-activated');assert.equal(s.stored().license,null);assert.equal(s.stored().installation,id)});
test('offline is not successful validation',async()=>{const s=setup({error:Error('network error')});assert.equal((await s.client.activate(key)).state,'unverified')});
for(const [name,alter] of Object.entries({
 downgrade:{version:'0.3.6'},equal:{version:'0.3.7'},crossOrigin:{download_url:'https://bad.example/download'},wrongTarget:{target:'macos-arm64'},badHash:{sha256:'bad'},badSize:{size_bytes:1073741825},badFormat:{format:'exe'},badArtifact:{artifact_id:'../other'}
})){test('rejects '+name,async()=>{const s=setup({alter});const r=await s.client.activate(key);assert.equal(r.state,'unverified');assert.equal(r.latest,null)})}
test('rejects license belonging to a different product',async()=>{const s=setup({product:'999999999'});assert.equal((await s.client.activate(key)).state,'unverified')});
test('native targets and numeric version comparison',()=>{assert.equal(targetFor('darwin','arm64'),'macos-arm64');assert.equal(targetFor('win32','x64'),'windows-x64');assert.equal(targetFor('win32','ia32'),null);assert.ok(newer('0.3.10','0.3.9'));assert.ok(!newer('0.3.9','0.3.10'));assert.ok(!newer('v1.0.0','0.3.7'))});
test('verified zip publishes without overwrite; no installer executes',async()=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'smp-license-'));try{
 const s=setup();await s.client.activate(key);const dest=path.join(dir,'release.zip');
 assert.equal((await s.client.download(dest,'42')).state,'active');assert.deepEqual(await fs.readFile(dest),content);
 const s2=setup({download:Buffer.from('changed data')});await s2.client.activate(key);const bad=path.join(dir,'bad.zip');
 assert.equal((await s2.client.download(bad,'42')).state,'unverified');await assert.rejects(fs.access(bad));
 assert.deepEqual(await fs.readdir(dir),['release.zip']);
 const s3=setup();await s3.client.activate(key);assert.equal((await s3.client.download(dest,'42')).state,'unverified');assert.deepEqual(await fs.readFile(dest),content);
 }finally{await fs.rm(dir,{recursive:true,force:true})}
});
test('rate limit is respected across operations',async()=>{
 let n=0,time=1000000,saved=null;
 const client=createClient({productId,version,target,now:()=>time,storage:{read:async()=>saved,write:async v=>{saved=v}},fetcher:async()=>{n++;return new Response('',{status:429,headers:{'Retry-After':'120'}})}});
 assert.equal((await client.activate(key)).state,'unverified');await client.deactivate();assert.equal(n,1);time+=121000;await client.refresh();assert.equal(n,2);
});

test('archive inspector rejection prevents publication and removes temporary files',async()=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'smp-package-fail-'));try{
 const s=setup({inspectArchive:async()=>{throw Error('wrong package')}});await s.client.activate(key);
 const dest=path.join(dir,'release.zip');assert.equal((await s.client.download(dest,'42')).state,'unverified');assert.deepEqual(await fs.readdir(dir),[]);
 }finally{await fs.rm(dir,{recursive:true,force:true})}
});
