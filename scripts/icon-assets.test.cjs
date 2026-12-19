const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root=path.join(__dirname,'..');
const read=f=>fs.readFileSync(path.join(root,f));
function png(buf,w,h) {
 assert.equal(buf.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
 assert.equal(buf.readUInt32BE(16),w);
 assert.equal(buf.readUInt32BE(20),h);
 assert.equal(buf[25],6,'RGBA PNG');
}
test('master and studio PNG have appropriate dimensions and transparency channel',()=>{
 png(read('assets/icon.png'),1024,1024);
 png(read('src/icon.png'),256,256);
});
test('Windows ICO contains all seven native sizes',()=>{
 const b=read('assets/icon.ico'); assert.equal(b.readUInt16LE(2),1);
 const n=b.readUInt16LE(4),sizes=[];
 for(let i=0;i<n;i++){const off=6+i*16,w=b[off]||256,h=b[off+1]||256;
 const length=b.readUInt32LE(off+8),start=b.readUInt32LE(off+12);
 assert.ok(start+length<=b.length);png(b.subarray(start,start+length),w,h);sizes.push(w);}
 assert.deepEqual(sizes.sort((a,b)=>a-b),[16,24,32,48,64,128,256]);
});
test('macOS ICNS container includes 1024-pixel retina icon',()=>{
 const b=read('assets/icon.icns'); assert.equal(b.toString('ascii',0,4),'icns');assert.equal(b.readUInt32BE(4),b.length);
 let position=8,retina=false;
 while(position<b.length){const type=b.toString('ascii',position,position+4),size=b.readUInt32BE(position+4);assert.ok(size>=8&&position+size<=b.length);
 if(type==='ic10'){png(b.subarray(position+8,position+size),1024,1024);retina=true;}position+=size;}
 assert.equal(position,b.length);assert.ok(retina);
});
test('packager uses new assets for NSIS, macOS and native window',()=>{
 const p=JSON.parse(read('package.json')).build;
 assert.equal(p.win.icon,'assets/icon.ico');assert.equal(p.mac.icon,'assets/icon.icns');
 for(const k of ['installerIcon','uninstallerIcon','installerHeaderIcon'])assert.equal(p.nsis[k],'assets/icon.ico');
 assert.ok(p.extraResources.some(e=>e.from==='assets/icon.png'&&e.to==='icon.png'));
});
