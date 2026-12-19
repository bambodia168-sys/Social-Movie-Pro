'use strict';
const {app,ipcMain,safeStorage,dialog}=require('electron');
const fs=require('node:fs/promises');
const path=require('node:path');
const {randomBytes}=require('node:crypto');
const {createClient,targetFor}=require('./bambodia-client.cjs');
const {productId,publisherPins}=require('./bambodia-config.json');
const {inspectPackage}=require('./bambodia-package.cjs');
function registerBambodia(getWindow){
  const file=path.join(app.getPath('userData'),'bambodia-credentials.enc');
  function requireSecureStorage(){
    if(!safeStorage.isEncryptionAvailable()||(process.platform==='linux'&&safeStorage.getSelectedStorageBackend?.()==='basic_text'))throw Error('OS-protected credential storage is unavailable.');
  }
  const storage={
    async read(){
      requireSecureStorage();
      let raw;
      try{raw=await fs.readFile(file)}catch(e){if(e.code==='ENOENT')return null;throw Error('Could not read protected credentials.')}
      try{return JSON.parse(safeStorage.decryptString(raw))}catch{throw Error('Could not unlock protected credentials.')}
    },
    async write(value){
      requireSecureStorage();
      const temp=file+'.'+randomBytes(8).toString('hex');
      try{await fs.mkdir(path.dirname(file),{recursive:true});await fs.writeFile(temp,safeStorage.encryptString(JSON.stringify(value)),{flag:'wx',mode:0o600});await fs.rename(temp,file)}
      catch{throw Error('Could not save protected credentials.')}
      finally{await fs.rm(temp,{force:true})}
    }
  };
  const client=createClient({productId,version:app.getVersion(),target:targetFor(process.platform,process.arch),storage,inspectArchive:(archive,metadata)=>inspectPackage(archive,metadata,{stagingParent:app.getPath('userData'),pins:publisherPins})});
  function handle(name,fn){
    ipcMain.handle('bambodia-'+name,(event,payload)=>{
      const window=getWindow();
      if(!window||event.sender!==window.webContents||event.senderFrame!==window.webContents.mainFrame)throw Error('Invalid license operation sender.');
      return fn(payload);
    });
  }
  handle('status',()=>client.status());
  handle('refresh',()=>client.refresh());
  handle('activate',key=>client.activate(key));
  handle('deactivate',()=>client.deactivate());
  handle('download',async()=>{
    const status=client.status(),m=status.latest;
    if(status.state!=='active'||!m)throw Error('Check for an eligible update first.');
    const result=await dialog.showSaveDialog(getWindow(),{title:'Save verified update archive',defaultPath:path.join(app.getPath('downloads'),'Social-Movie-Pro-'+m.version+'-'+m.target+'.zip'),filters:[{name:'ZIP archive',extensions:['zip']}]});
    if(result.canceled||!result.filePath)return client.status();
    if(path.extname(result.filePath).toLowerCase()!=='.zip')throw Error('Choose a ZIP filename.');
    return client.download(result.filePath,m.artifact_id);
  });
}
module.exports={registerBambodia};
