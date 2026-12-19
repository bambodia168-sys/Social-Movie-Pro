const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const { spawn } = require('node:child_process');
const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');
const { execFile } = require('node:child_process');
const {registerBambodia}=require('./bambodia-ipc.cjs');
let window;
let backend;
const token = crypto.randomBytes(32).toString('hex');
const PORT = 8765;
function enginePath() {
  const exe = process.platform === 'win32' ? 'backend-engine.exe' : 'backend-engine';
  return path.join(process.resourcesPath, 'backend', exe);
}
function startBackend() {
  const env = { ...process.env, SMP_LOCAL_TOKEN: token };
  if (app.isPackaged) {
    const bin = enginePath();
    if (!fs.existsSync(bin)) throw new Error('Python backend binary missing: ' + bin);
    const platform = process.platform === 'win32' ? 'win' : 'mac';
    const arch = process.arch;
    const ffdir = path.join(process.resourcesPath,'bin',platform,arch);
    const ff = name => path.join(ffdir, name+(platform==='win'?'.exe':''));
    env.SMP_FFMPEG=ff('ffmpeg'); env.SMP_FFPROBE=ff('ffprobe');
    env.PATH=ffdir+path.delimiter+(env.PATH||'');
    backend = spawn(bin, [], { env, stdio: 'pipe', windowsHide: true, detached: process.platform !== 'win32' });
  } else {
    const python = process.env.SMP_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
    backend = spawn(python, ['-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', String(PORT)], {
      env: { ...env, PYTHONPATH: path.join(__dirname, '..', 'backend') },
      cwd: path.join(__dirname, '..', 'backend'), stdio: 'pipe', windowsHide: true, detached: process.platform !== 'win32',
    });
  }
  backend.stdout.on('data', () => {});
  backend.stderr.on('data', data => console.error('[backend]', data.toString()));
  backend.on('error', error => console.error('Backend failed:', error));
}
function windowCreate() {
  window = new BrowserWindow({ width: 1480, height: 940, minWidth: 1000, minHeight: 650,
    backgroundColor: '#0b1120', icon: path.join(app.isPackaged ? process.resourcesPath : path.join(__dirname, '..', 'assets'), 'icon.png'), webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true } });
  if(app.isPackaged) window.webContents.session.webRequest.onHeadersReceived((details,callback)=>{
    if(details.resourceType==='mainFrame')callback({responseHeaders:{...details.responseHeaders,'Content-Security-Policy':["default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' http://127.0.0.1:8765 data:; connect-src 'self' http://127.0.0.1:8765 ws://127.0.0.1:5173; font-src 'self'; object-src 'none'; base-uri 'none'"]}}); else callback({responseHeaders:details.responseHeaders});
  });
  window.webContents.setWindowOpenHandler(({ url }) => { if (/^https:\/\//.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  window.webContents.on('will-navigate', event => event.preventDefault());
  if (app.isPackaged) window.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  else window.loadURL('http://127.0.0.1:5173');
}
app.whenReady().then(() => {
  startBackend();
  registerBambodia(()=>window);
  ipcMain.handle('get-backend', () => ({ baseUrl: 'http://127.0.0.1:' + PORT, token, defaultOutputFolder: path.join(app.getPath('videos'),'Social Movie Pro') }));
  // Fixed loopback transport avoids renderer CORS/preflight failures without relaxing web security.
  ipcMain.handle('api-request', async (event, payload) => {
    if (event.sender !== window?.webContents) throw Error('Invalid API sender');
    const endpoint = payload?.endpoint;
    const method = payload?.method || 'GET';
    if (typeof endpoint !== 'string' || !/^\/(?:batch|voices|models|projects|system|subtitles|jobs|ai)(?:[/?]|$)/.test(endpoint) ||
        !['GET','POST','PATCH','PUT','DELETE'].includes(method)) throw Error('Invalid local API request');
    const url = new URL(endpoint, 'http://127.0.0.1:' + PORT);
    if (url.origin !== 'http://127.0.0.1:' + PORT) throw Error('Invalid API origin');
    if (payload.body != null && (typeof payload.body !== 'string' || payload.body.length > 4_000_000)) throw Error('Invalid API body');
    const response = await fetch(url, {method, body:payload.body, redirect:'error',
      headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'}, signal:AbortSignal.timeout(90000)});
    return {status:response.status,body:await response.text()};
  });
  ipcMain.handle('select-video', async () => {
    const result = await dialog.showOpenDialog(window, { title: 'Import video files', buttonLabel: 'Import video', properties: ['openFile','multiSelections'], filters: [{ name: 'Videos', extensions: ['mp4','mov','mkv','avi','webm','m4v'] }] });
    return result.canceled ? null : result.filePaths;
  });
  ipcMain.handle('select-folder', async () => {
    const result = await dialog.showOpenDialog(window, { title: 'Import source folder (select the folder containing episodes)', buttonLabel: 'Import folder', properties: ['openDirectory'] });
    return result.canceled ? null : result.filePaths[0];
  });
  ipcMain.handle('select-output', async () => {
    const result = await dialog.showOpenDialog(window, { title: 'Choose export destination (optional)', buttonLabel: 'Use output folder', defaultPath: app.getPath('videos'), properties: ['openDirectory','createDirectory'] });
    return result.canceled ? null : result.filePaths[0];
  });
  ipcMain.handle('select-logo', async () => {
    const result=await dialog.showOpenDialog(window,{properties:['openFile'],filters:[{name:'Logo',extensions:['png','jpg','jpeg','webp']}]});
    return result.canceled?null:result.filePaths[0];
  });
  ipcMain.handle('read-srt', async () => {
    const result=await dialog.showOpenDialog(window,{properties:['openFile'],filters:[{name:'Subtitles',extensions:['srt']}]});
    if(result.canceled)return null;
    const stat=fs.statSync(result.filePaths[0]); if(stat.size>2000000)throw Error('SRT exceeds 2 MB');
    return fs.readFileSync(result.filePaths[0],'utf8');
  });
  ipcMain.handle('save-srt', async (_,text) => {
    if(typeof text!=='string'||text.length>2000000)throw Error('Invalid subtitle data');
    const result=await dialog.showSaveDialog(window,{defaultPath:'dialogue_kh.srt',filters:[{name:'Subtitles',extensions:['srt']}]});
    if(!result.canceled)fs.writeFileSync(result.filePath,text,'utf8');
    return !result.canceled;
  });
  windowCreate();
  if (app.isPackaged && process.env.SMP_PACKAGED_SMOKE === '1') {
    // Only CI opts in. Walk through the real preload, renderer and API startup.
    (async () => {
      for (let attempt = 0; attempt < 90; attempt++) {
        await new Promise(resolve => setTimeout(resolve, 1000));
        if (window.isDestroyed()) throw Error('Studio window closed during smoke test');
        const ready = await window.webContents.executeJavaScript(
          "document.body.innerText.includes('Social Movie Pro') && document.body.innerText.includes('Backend connected') && !!document.querySelector('[data-brand=studio]')?.naturalWidth"
        ).catch(() => false);
        if (ready) {
          console.log('Packaged Electron UI and authenticated API smoke passed.');
          const screenshots=process.env.CI==='true'&&process.env.SMP_SMOKE_SCREENSHOTS;
          if(screenshots){
            fs.mkdirSync(screenshots,{recursive:true});
            for(const [label,name] of [['Batch Queue','batch-queue'],['Dubbing Studio','dubbing-studio'],['License & updates','license-updates']]){
              const clicked=await window.webContents.executeJavaScript('(()=>{const b=Array.from(document.querySelectorAll("nav button")).find(x=>x.textContent.trim()==='+JSON.stringify(label)+');if(!b)return false;b.click();return true})()');
              if(!clicked)throw Error('Preview navigation failed: '+label);
              await new Promise(resolve=>setTimeout(resolve,700));
              const preview=await window.webContents.capturePage();
              if(preview.isEmpty())throw Error('Empty packaged preview: '+label);
              fs.writeFileSync(path.join(screenshots,name+'.png'),preview.toPNG());
            }
          }
          stopBackend();
          app.exit(0);
          return;
        }
      }
      throw Error('Packaged studio did not connect to its backend');
    })().catch(error => {
      console.error(error);
      stopBackend();
      app.exit(1);
    });
  }
});
function stopBackend() {
  if (backend && !backend.killed) {
    if (process.platform==='win32'&&backend.pid) execFile('taskkill',['/pid',String(backend.pid),'/T','/F'],()=>{});
    else if(backend.pid){ try{process.kill(-backend.pid,'SIGTERM')}catch{backend.kill()} }
  }
}
app.on('before-quit', stopBackend);
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) windowCreate(); });
