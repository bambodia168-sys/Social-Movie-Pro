import React from 'react';
import {X, Settings2, ShieldCheck, FolderOpen} from 'lucide-react';

export default function StudioSettings({open,onClose,mode,setMode,consent,setConsent,outputFolder,defaultOutput,chooseOutput,resetOutput,importing,system,t=x=>x}){
 const ref=React.useRef(null);
 React.useEffect(()=>{
   const dialog=ref.current;
   if(open&&!dialog.open)dialog.showModal();
   else if(!open&&dialog.open)dialog.close();
 },[open]);
 return <dialog ref={ref} className="studio-settings" onCancel={e=>{e.preventDefault();onClose()}} onClick={e=>{if(e.target===ref.current)onClose()}} aria-labelledby="studio-settings-title">
  <div className="settings-content">
   <header className="settings-heading"><div className="flex items-center gap-3"><Settings2 size={21} className="text-indigo-300"/><h2 id="studio-settings-title" className="text-lg font-semibold">{t('Studio settings')}</h2></div><button type="button" className="icon-button" onClick={onClose} aria-label={t('Close settings')}><X size={20}/></button></header>
   <section className="settings-section">
    <label htmlFor="processing-mode" className="text-sm font-medium">{t('Processing mode')}</label>
    <select id="processing-mode" className="field mt-2" value={mode} disabled={importing} onChange={e=>setMode(e.target.value)}>
     <option value="review">{t('Translate then review')}</option><option value="auto">{t('Automatic (default voice)')}</option>
    </select>
   </section>
   <section className="settings-section">
    <h3 className="flex items-center gap-2 text-sm font-medium"><ShieldCheck size={16}/>{t('AI model and media permissions')}</h3>
    <label className="flex items-start gap-3 text-sm text-slate-300 mt-3 leading-relaxed"><input type="checkbox" className="mt-1 accent-indigo-500 shrink-0" checked={consent} disabled={importing} onChange={e=>setConsent(e.target.checked)}/>{t('I understand that NLLB is for noncommercial use, model weights may download, and Edge TTS sends Khmer dialogue to an online provider. I have permission to process this media.')}</label>
   </section>
   <section className="settings-section">
    <h3 className="flex items-center gap-2 text-sm font-medium"><FolderOpen size={16}/>{t('Output folder')}</h3>
    <p className="text-xs text-slate-400 break-all my-3">{outputFolder||defaultOutput||t('Default project folder')}</p>
    <div className="flex flex-wrap gap-2"><button className="secondary text-sm" disabled={importing} onClick={chooseOutput}>{t('Change output folder')}</button>{outputFolder&&<button className="secondary text-sm" disabled={importing} onClick={resetOutput}>{t('Use default')}</button>}</div>
   </section>
   {system&&<section className="settings-section"><h3 className="text-sm font-medium">{t('System performance')}</h3><p className="text-xs text-slate-400 mt-2 leading-relaxed">{system.platform} · {system.architecture} · {system.cpu_threads} CPU · {(system.free_disk_bytes/1e9).toFixed(1)} GB free {Object.entries(system.stage_devices||{}).map(([stage,d])=>' · '+stage+': '+d.toUpperCase())}</p></section>}
   <footer className="settings-footer"><button className="action" onClick={onClose}>{t('Done')}</button></footer>
  </div>
 </dialog>
}
