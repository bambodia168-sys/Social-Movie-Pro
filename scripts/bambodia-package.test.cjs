'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {deflateRawSync}=require('node:zlib');
const {filenameFor,inspectPackage,parseArchive,verifyPublisher,crcUpdate}=require('../electron/bambodia-package.cjs');
const metadata={version:'0.3.8',target:'windows-x64'};
function zip({name=filenameFor(metadata),data=Buffer.from('test executable bytes'),method=0,flags=0,mode=0x81a4,declared=null,crcOverride=null,entries=1}={}){
 const n=Buffer.from(name),body=method===8?deflateRawSync(data):data,crc=crcOverride??((crcUpdate(0xffffffff,data)^0xffffffff)>>>0),size=declared??data.length;
 const local=Buffer.alloc(30);local.writeUInt32LE(0x04034b50);local.writeUInt16LE(20,4);local.writeUInt16LE(flags,6);local.writeUInt16LE(method,8);local.writeUInt32LE(crc,14);local.writeUInt32LE(body.length,18);local.writeUInt32LE(size,22);local.writeUInt16LE(n.length,26);
 const central=Buffer.alloc(46);central.writeUInt32LE(0x02014b50);central.writeUInt16LE(0x314,4);central.writeUInt16LE(20,6);central.writeUInt16LE(flags,8);central.writeUInt16LE(method,10);central.writeUInt32LE(crc,16);central.writeUInt32LE(body.length,20);central.writeUInt32LE(size,24);central.writeUInt16LE(n.length,28);central.writeUInt32LE((mode<<16)>>>0,38);
 const end=Buffer.alloc(22);end.writeUInt32LE(0x06054b50);end.writeUInt16LE(entries,8);end.writeUInt16LE(entries,10);end.writeUInt32LE(central.length+n.length,12);end.writeUInt32LE(local.length+n.length+body.length,16);
 return Buffer.concat([local,n,body,central,n,end]);
}
async function withZip(bytes,callback){
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'smp-package-'));
 try{const file=path.join(dir,'test.zip');await fs.writeFile(file,bytes);await callback(file,dir)}finally{await fs.rm(dir,{recursive:true,force:true})}
}
test('strict ZIP validates stored and deflated installer, cleanup and no auto-install',async()=>{
 for(const method of [0,8])await withZip(zip({method}),async(file,dir)=>{
   const r=await inspectPackage(file,metadata,{stagingParent:dir,pins:{}});
   assert.deepEqual(r,{structureVerified:true,publisherVerified:false,automaticInstallEnabled:false});
   assert.deepEqual(await fs.readdir(dir),['test.zip']);
 })
});
test('publisher checker receives exact staged member and verification cannot enable execution',async()=>withZip(zip(),async(file,dir)=>{
 const r=await inspectPackage(file,metadata,{stagingParent:dir,pins:{},verify:async(installer,m)=>{assert.equal(path.basename(installer),filenameFor(m));assert.equal(await fs.readFile(installer,'utf8'),'test executable bytes');return true}});
 assert.equal(r.publisherVerified,true);assert.equal(r.automaticInstallEnabled,false);assert.deepEqual(await fs.readdir(dir),['test.zip']);
}));
for(const [title,opts] of Object.entries({
 traversal:{name:'../'+filenameFor(metadata)},wrongVersion:{name:'Social-Movie-Pro-Setup-0.3.9-x64.exe'},wrongPlatform:{name:'Social-Movie-Pro-0.3.8-arm64.dmg'},link:{mode:0xa1ff},encrypted:{flags:1},descriptor:{flags:8},multiple:{entries:2},crc:{crcOverride:42},bomb:{method:8,declared:3},oversize:{method:8,declared:1073741825}
}))test('rejects '+title,async()=>withZip(zip(opts),async(file,dir)=>{
 await assert.rejects(inspectPackage(file,metadata,{stagingParent:dir,pins:{}}));assert.deepEqual(await fs.readdir(dir),['test.zip']);
}));
test('rejects trailing payload',async()=>withZip(Buffer.concat([zip(),Buffer.from('payload')]),async(file)=>assert.rejects(parseArchive(file,metadata))));
test('failed publisher verification cleans private extraction',async()=>withZip(zip(),async(file,dir)=>{
 await assert.rejects(inspectPackage(file,metadata,{stagingParent:dir,pins:{},verify:async()=>{throw Error('bad signer')}}));assert.deepEqual(await fs.readdir(dir),['test.zip']);
}));
test('missing publisher pins never invokes OS command',async()=>{
 const fail=async()=>{throw Error('must not execute')};
 assert.equal(await verifyPublisher('untrusted.exe',metadata,{},fail),false);
 assert.equal(await verifyPublisher('untrusted.dmg',{version:'0.3.8',target:'macos-arm64'},{},fail),false);
});
test('canonical targets reject other platform and malformed versions',()=>{
 assert.equal(filenameFor({version:'0.3.8',target:'macos-arm64'}),'Social-Movie-Pro-0.3.8-arm64.dmg');
 assert.throws(()=>filenameFor({version:'../evil',target:'windows-x64'}));
 assert.throws(()=>filenameFor({version:'0.3.8',target:'linux-x64'}));
});
