const { contextBridge, ipcRenderer } = require('electron');
const allowed = new Set(['select-video', 'select-folder', 'select-output', 'get-backend']);
contextBridge.exposeInMainWorld('studio', {
  invoke: (action) => { if (!allowed.has(action)) throw new Error('Forbidden IPC action'); return ipcRenderer.invoke(action); },
});
