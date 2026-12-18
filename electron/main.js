const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const { spawn } = require('node:child_process');
const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');
const http = require('node:http');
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
    backend = spawn(bin, [], { env, stdio: 'pipe', windowsHide: true });
  } else {
    const python = process.env.SMP_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
    backend = spawn(python, ['-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', String(PORT)], {
      env: { ...env, PYTHONPATH: path.join(__dirname, '..', 'backend') },
      cwd: path.join(__dirname, '..', 'backend'), stdio: 'pipe', windowsHide: true,
    });
  }
  backend.stderr.on('data', data => console.error('[backend]', data.toString()));
  backend.on('error', error => console.error('Backend failed:', error));
}
function windowCreate() {
  window = new BrowserWindow({ width: 1480, height: 940, minWidth: 1000, minHeight: 650,
    backgroundColor: '#0b1120', webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true } });
  window.webContents.setWindowOpenHandler(({ url }) => { if (/^https:\/\//.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  window.webContents.on('will-navigate', event => event.preventDefault());
  if (app.isPackaged) window.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  else window.loadURL('http://127.0.0.1:5173');
}
app.whenReady().then(() => {
  startBackend();
  ipcMain.handle('get-backend', () => ({ baseUrl: 'http://127.0.0.1:' + PORT, token }));
  ipcMain.handle('select-video', async () => {
    const result = await dialog.showOpenDialog(window, { properties: ['openFile'], filters: [{ name: 'Videos', extensions: ['mp4','mov','mkv','avi','webm','m4v'] }] });
    return result.canceled ? null : result.filePaths[0];
  });
  ipcMain.handle('select-folder', async () => {
    const result = await dialog.showOpenDialog(window, { properties: ['openDirectory'] });
    return result.canceled ? null : result.filePaths[0];
  });
  ipcMain.handle('select-output', async () => {
    const result = await dialog.showOpenDialog(window, { properties: ['openDirectory','createDirectory'] });
    return result.canceled ? null : result.filePaths[0];
  });
  windowCreate();
});
app.on('before-quit', () => { if (backend && !backend.killed) backend.kill(); });
app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) windowCreate(); });
