'use strict';
// Deliberately narrow ZIP profile: one installer at archive root, no links,
// extra records, comments, encryption, descriptors or ZIP64. No execution.
const fs=require('node:fs/promises');
const {createReadStream,createWriteStream}=require('node:fs');
const {execFile}=require('node:child_process');
const {promisify}=require('node:util');
const {createInflateRaw}=require('node:zlib');
const {Transform}=require('node:stream');
const {pipeline}=require('node:stream/promises');
const path=require('node:path');
const run=promisify(execFile);
const LIMIT=1073741824;
const table=Uint32Array.from({length:256},(_,n)=>{for(let i=0;i<8;i++)n=(n&1)?(0xedb88320^(n>>>1)):n>>>1;return n>>>0});
function crcUpdate(crc,bytes){for(const byte of bytes)crc=table[(crc^byte)&255]^(crc>>>8);return crc>>>0}
function filenameFor({version,target}){
  if(typeof version!=='string'||!/^(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})$/.test(version))throw Error('Invalid installer version.');
  if(target==='windows-x64')return 'Social-Movie-Pro-Setup-'+version+'-x64.exe';
  if(target==='macos-arm64'||target==='macos-x64')return 'Social-Movie-Pro-'+version+'-'+target.slice(6)+'.dmg';
  throw Error('Unsupported installer target.');
}
async function exact(fd,length,offset){
  const b=Buffer.alloc(length);let done=0;
  while(done<length){const r=await fd.read(b,done,length-done,offset+done);if(!r.bytesRead)throw Error('Truncated ZIP.');done+=r.bytesRead}
  return b;
}
async function parseArchive(archive,metadata){
  const expected=Buffer.from(filenameFor(metadata),'ascii'),fd=await fs.open(archive,'r');
  try{
    const {size}=await fd.stat();
    if(size<100||size>LIMIT)throw Error('Invalid ZIP size.');
    const end=await exact(fd,22,size-22);
    if(end.readUInt32LE(0)!==0x06054b50||end.readUInt16LE(4)!==0||end.readUInt16LE(6)!==0||end.readUInt16LE(8)!==1||end.readUInt16LE(10)!==1||end.readUInt16LE(20)!==0)throw Error('Expected one standalone installer ZIP.');
    const centralSize=end.readUInt32LE(12),centralOffset=end.readUInt32LE(16);
    if(centralSize!==46+expected.length||centralOffset<30||centralOffset+centralSize!==size-22)throw Error('Unexpected ZIP directory layout.');
    const c=await exact(fd,centralSize,centralOffset);
    const flags=c.readUInt16LE(8),method=c.readUInt16LE(10),crc=c.readUInt32LE(16),compressed=c.readUInt32LE(20),expanded=c.readUInt32LE(24);
    const mode=c.readUInt32LE(38)>>>16;
    if(c.readUInt32LE(0)!==0x02014b50||flags&~0x800||![0,8].includes(method)||!compressed||!expanded||expanded>LIMIT||compressed>LIMIT||(method===0&&compressed!==expanded)||c.readUInt16LE(28)!==expected.length||c.readUInt16LE(30)!==0||c.readUInt16LE(32)!==0||c.readUInt16LE(34)!==0||c.readUInt32LE(42)!==0||((mode&0xf000)!==0&&(mode&0xf000)!==0x8000)||(c.readUInt32LE(38)&0x10)||!c.subarray(46).equals(expected))throw Error('Unexpected or unsafe installer archive entry.');
    const local=await exact(fd,30+expected.length,0);
    if(local.readUInt32LE(0)!==0x04034b50||local.readUInt16LE(6)!==flags||local.readUInt16LE(8)!==method||local.readUInt32LE(14)!==crc||local.readUInt32LE(18)!==compressed||local.readUInt32LE(22)!==expanded||local.readUInt16LE(26)!==expected.length||local.readUInt16LE(28)!==0||!local.subarray(30).equals(expected))throw Error('ZIP local and central headers differ.');
    const start=30+expected.length;
    if(start+compressed!==centralOffset)throw Error('Unexpected ZIP data layout.');
    return {name:expected.toString('ascii'),start,compressed,expanded,crc,method};
  }finally{await fd.close()}
}
async function verifyPublisher(installer,metadata,pins,exec=run){
  // Trust roots are static packaged configuration, never downloaded metadata.
  const target=metadata.target;
  if(target==='windows-x64'){
    if(!pins?.windowsCertificateSha256)return false;
    if(!/^[A-Fa-f0-9]{64}$/.test(pins.windowsCertificateSha256)||process.platform!=='win32')throw Error('Windows publisher verification is not available on this host.');
    const systemRoot=process.env.SystemRoot;
    if(!systemRoot||!path.isAbsolute(systemRoot))throw Error('Windows system path unavailable.');
    const ps=path.join(systemRoot,'System32','WindowsPowerShell','v1.0','powershell.exe');
    const command="$ErrorActionPreference='Stop'; $s=Get-AuthenticodeSignature -LiteralPath $env:SMP_VERIFY_INSTALLER; if($s.Status -ne 'Valid' -or !$s.SignerCertificate){throw 'Invalid signature'}; $h=[Security.Cryptography.SHA256]::Create(); try{[Convert]::ToHexString($h.ComputeHash($s.SignerCertificate.RawData))}catch{([BitConverter]::ToString($h.ComputeHash($s.SignerCertificate.RawData))).Replace('-','')}finally{$h.Dispose()}; (Get-Item -LiteralPath $env:SMP_VERIFY_INSTALLER).VersionInfo.ProductVersion";
    const {stdout}=await exec(ps,['-NoLogo','-NoProfile','-NonInteractive','-Command',command],{env:{...process.env,SMP_VERIFY_INSTALLER:installer},timeout:60000,maxBuffer:4096,windowsHide:true});
    const [digest,v]=stdout.trim().split(/\r?\n/);
    if(digest?.toLowerCase()!==pins.windowsCertificateSha256.toLowerCase()||![metadata.version,metadata.version+'.0'].includes(v))throw Error('Installer publisher or version does not match.');
    return true;
  }
  if(target==='macos-arm64'||target==='macos-x64'){
    if(!pins?.macTeamId)return false;
    if(!/^[A-Z0-9]{10}$/.test(pins.macTeamId)||process.platform!=='darwin')throw Error('macOS publisher verification is not available on this host.');
    const opts={timeout:60000,maxBuffer:16384};
    await exec('/usr/bin/codesign',['--verify','--strict',installer],opts);
    const info=await exec('/usr/bin/codesign',['--display','--verbose=4',installer],opts);
    const lines=(info.stdout+'\n'+info.stderr).split(/\r?\n/);
    if(!lines.includes('TeamIdentifier='+pins.macTeamId)||!lines.some(l=>l.startsWith('Authority=Developer ID Application:')))throw Error('DMG publisher does not match.');
    await exec('/usr/sbin/spctl',['--assess','--type','open','--context','context:primary-signature',installer],opts);
    await exec('/usr/bin/xcrun',['stapler','validate',installer],opts);
    // This confirms the DMG only; future native installer helper must check
    // the mounted bundle ID, version, architecture, team and notarization too.
    return true;
  }
  throw Error('Unsupported installer publisher target.');
}
async function inspectPackage(archive,metadata,{stagingParent,pins,verify=verifyPublisher}={}){
  const entry=await parseArchive(archive,metadata);
  // Staging is private, uniquely named and never retained or executed.
  const staging=await fs.mkdtemp(path.join(stagingParent,'smp-verify-'));
  try{
    const installer=path.join(staging,entry.name);
    let length=0,crc=0xffffffff;
    const limiter=new Transform({transform(chunk,enc,cb){
      length+=chunk.length;
      if(length>entry.expanded)return cb(Error('Installer exceeds declared size.'));
      crc=crcUpdate(crc,chunk);cb(null,chunk)
    }});
    const input=createReadStream(archive,{start:entry.start,end:entry.start+entry.compressed-1});
    const output=createWriteStream(installer,{flags:'wx',mode:0o600});
    const stages=entry.method===8?[input,createInflateRaw(),limiter,output]:[input,limiter,output];
    await pipeline(...stages);
    if(length!==entry.expanded||((crc^0xffffffff)>>>0)!==entry.crc)throw Error('Installer CRC or expanded size does not match.');
    const publisherVerified=await verify(installer,metadata,pins);
    return {structureVerified:true,publisherVerified:publisherVerified===true,automaticInstallEnabled:false};
  }finally{await fs.rm(staging,{recursive:true,force:true})}
}
module.exports={filenameFor,parseArchive,inspectPackage,verifyPublisher,crcUpdate};
