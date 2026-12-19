const { contextBridge, ipcRenderer } = require('electron');
const allowed = new Set(['select-video', 'select-folder', 'select-output', 'get-backend', 'api-request', 'select-logo', 'read-srt', 'save-srt']);
contextBridge.exposeInMainWorld('studio', {
  invoke: (action, payload) => { if (!allowed.has(action)) throw new Error('Forbidden IPC action'); return ipcRenderer.invoke(action, payload); },
});
