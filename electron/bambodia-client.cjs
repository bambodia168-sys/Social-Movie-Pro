'use strict';
const {randomBytes,createHash}=require('node:crypto');
const fs=require('node:fs/promises');
const path=require('node:path');
const {Readable,Transform}=require('node:stream');
const {pipeline}=require('node:stream/promises');
const BASE='https://bambodia.com/api/v1';
const VERSION=/^(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})$/;
const LICENSE=/^BAM-[A-F0-9]{48}$/;
const INSTALLATION=/^[a-f0-9]{64}$/;
function targetFor(platform,arch){
  return ({win32:'windows',darwin:'macos',linux:'linux'})[platform] && ['x64','arm64'].includes(arch)
    ? ({win32:'windows',darwin:'macos',linux:'linux'})[platform]+'-'+arch:null;
}
function newer(candidate,current){
  if(!VERSION.test(candidate)||!VERSION.test(current))return false;
  const a=candidate.split('.').map(Number),b=current.split('.').map(Number);
  for(let i=0;i<3;i++)if(a[i]!==b[i])return a[i]>b[i];
  return false;
}
function failure(status){
  const message=({403:'License or update entitlement is not valid for this installation.',409:'License slot or release integrity conflict.',422:'Bambodia rejected the request.',429:'Too many requests. Please wait before retrying.'})[status]||'Bambodia is temporarily unavailable.';
  return Object.assign(Error(message),{status});
}
function createClient({productId,version,target,storage,fetcher=globalThis.fetch,now=Date.now,inspectArchive}){
  const configured=typeof productId==='string'&&/^\d{9}$/.test(productId)&&VERSION.test(version)&&Boolean(target);
  let current={state:configured?'not-activated':'not-configured',version,target,latest:null,message:configured?'Activate a Bambodia license to access protected updates.':'Bambodia product configuration is pending.'};
  let next=0, blockedUntil=0, busy=false;
  function status(){return {...current,latest:current.latest?{...current.latest}:null,retryAfter:Math.max(0,Math.ceil((next-now())/1000))}}
  function set(state,message,latest=null){current={state,message,version,target,latest};return status()}
  async function creds(){
    const stored=await storage.read();
    if(!stored)return {installation:randomBytes(32).toString('hex'),license:null};
    if(!INSTALLATION.test(stored.installation)|| (stored.license!==null&&!LICENSE.test(stored.license)))throw Error('Stored license credentials are invalid.');
    return stored;
  }
  async function request(path,credentials,body,download=false){
    if(!configured)throw Error('Bambodia product configuration is pending.');
    if(now()<blockedUntil)throw failure(429);
    if(!LICENSE.test(credentials.license)||!INSTALLATION.test(credentials.installation))throw Error('Invalid license credentials.');
    let response;
    try{response=await fetcher(BASE+path,{method:download?'GET':'POST',redirect:'error',cache:'no-store',
      headers:{Authorization:'Bearer '+credentials.license,'X-Bambodia-Product':productId,'X-Bambodia-Installation-Key':credentials.installation,Accept:download?'application/octet-stream':'application/json',...(body?{'Content-Type':'application/json'}:{})},
      ...(body?{body:JSON.stringify(body)}:{}),signal:AbortSignal.timeout(download?30*60*1000:20000)})}
    catch{throw Error('Unable to reach Bambodia securely. No license or update was verified.')}
    if(!response.ok){
      if(response.status===429){
        const value=response.headers.get('retry-after');
        let delay=Number(value);
        if(!value||!Number.isFinite(delay))delay=(Date.parse(value)-now())/1000;
        blockedUntil=now()+1000*Math.max(60,Number.isFinite(delay)?delay:60);next=Math.max(next,blockedUntil);
      }
      await response.body?.cancel().catch(()=>{});
      throw failure(response.status);
    }
    if(download)return response;
    // Only bounded JSON responses; never expose raw remote text or credentials.
    const chunks=[];let size=0;
    for await(const chunk of response.body||[]){
      size+=chunk.length;if(size>128*1024)throw Error('Unexpected Bambodia response.');
      chunks.push(Buffer.from(chunk));
    }
    try{return JSON.parse(Buffer.concat(chunks).toString('utf8'))}catch{throw Error('Unexpected Bambodia response.')}
  }
  function valid(data,expected){
    if(data?.valid!==true||String(data.product_id)!==productId||data.status!==expected)throw Error('Bambodia returned an invalid product or license response.');
  }
  function metadata(data){
    if(data?.valid!==true||String(data.product_id)!==productId||data.installed_version!==version||typeof data.update_available!=='boolean')throw Error('Unexpected product update response.');
    const m=data.latest;
    if(!data.update_available){
      if(m&&newer(m.version,version))throw Error('Inconsistent product update response.');
      return null;
    }
    if(!m||!newer(m.version,version)||m.target!==target||m.format!=='zip'||typeof m.artifact_id!=='string'||!/^[1-9]\d{0,19}$/.test(m.artifact_id)||!Number.isSafeInteger(m.size_bytes)||m.size_bytes<1||m.size_bytes>1073741824||typeof m.sha256!=='string'||!/^[a-f0-9]{64}$/.test(m.sha256)||m.download_url!==BASE+'/product-updates/'+m.artifact_id+'/download')throw Error('Unsafe or incompatible update metadata.');
    return {artifact_id:m.artifact_id,version:m.version,target:m.target,size_bytes:m.size_bytes,sha256:m.sha256,release_notes:typeof m.release_notes==='string'?m.release_notes.slice(0,16000):''};
  }
  async function check(c){
    valid(await request('/licenses/device/validate',c),'active');
    const result=await request('/product-updates/check',c,{target,installed_version:version});
    const latest=metadata(result);
    next=now()+Math.max(3600,Number.isFinite(result.check_again_after_seconds)?result.check_again_after_seconds:3600)*1000;
    return set('active',latest?'An eligible update is available.':'License validated. No newer eligible release.',latest);
  }
  async function exclusive(fn){
    if(busy)throw Error('A Bambodia operation is already in progress.');
    busy=true;
    try{return await fn()}catch(e){
      if(e.status!==429)next=now()+60000;
      set(e.status===403?'not-valid':'unverified',e.message);
      return status();
    }finally{busy=false}
  }
  return {
    status,
    refresh:()=>exclusive(async()=>{
      if(!configured||now()<next)return status();
      const c=await creds();if(!c.license)return set('not-activated','Activate a Bambodia license to access protected updates.');
      return check(c);
    }),
    activate:key=>exclusive(async()=>{
      if(!configured) return status();
      if(now()<next&&current.state==='unverified')return status();
      if(typeof key!=='string'||!LICENSE.test(key))throw Error('Enter a valid BAM license key.');
      const c=await creds();
      if(c.license&&c.license!==key)throw Error('Deactivate the existing license before activating another.');
      // Persist the credential before activation to allow safe idempotent retries.
      c.license=key;await storage.write(c);
      try{valid(await request('/licenses/device/activate',c),'activated')}
      catch(e){if(e.status===403){await storage.write({...c,license:null})}throw e}
      next=0;
      return check(c);
    }),
    deactivate:()=>exclusive(async()=>{
      if(!configured)return status();
      const c=await creds();if(!c.license)return set('not-activated','No saved license.');
      const response=await request('/licenses/device/deactivate',c);
      if(response?.valid!==true||response.status!=='deactivated')throw Error('Unexpected deactivation response.');
      await storage.write({...c,license:null});next=0;
      return set('not-activated','License deactivated on this installation.');
    }),
    download:(destination,expectedArtifact)=>exclusive(async()=>{
      if(!configured)throw Error('Bambodia product configuration is pending.');
      if(now()<next&&current.state==='unverified')return status();
      const c=await creds();if(!c.license)throw Error('Activate a license before downloading.');
      await check(c);
      const m=current.latest;
      if(!m||m.artifact_id!==expectedArtifact)throw Error('The eligible update changed. Please check again.');
      const response=await request('/product-updates/'+m.artifact_id+'/download',c,null,true);
      const hash=createHash('sha256');let bytes=0,created=false,output;
      const temp=path.join(path.dirname(destination),'.smp-update-'+randomBytes(16).toString('hex')+'.part');
      try{
        const fd=await fs.open(temp,'wx',0o600);created=true;
        output=fd.createWriteStream();
        await pipeline(Readable.fromWeb(response.body),new Transform({transform(chunk,encoding,cb){bytes+=chunk.length;if(bytes>m.size_bytes)return cb(Error('Download exceeds expected size.'));hash.update(chunk);cb(null,chunk)}}),output);
        if(bytes!==m.size_bytes||hash.digest('hex')!==m.sha256)throw Error('Download failed size or checksum verification.');
        const verification=inspectArchive?await inspectArchive(temp,m):null;
        await fs.link(temp,destination); // Atomic no-overwrite publication after verification.
        const message=verification?.publisherVerified?'ZIP and outer installer publisher verified. Automatic installation remains disabled.':verification?.structureVerified?'ZIP checksum and installer structure verified. Publisher signing is not configured; automatic installation remains disabled.':'ZIP downloaded and SHA-256 verified. Publisher signature has not been verified; automatic installation is disabled.';
        return set('active',message,m);
      }catch(e){throw Error('Download failed or could not be saved safely. No installer was launched.')}
      finally{if(created)await fs.rm(temp,{force:true});if(!output)await response.body?.cancel().catch(()=>{})}
    })
  };
}
module.exports={createClient,targetFor,newer};
