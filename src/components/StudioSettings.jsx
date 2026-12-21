import React from 'react';
import {runtimeSetup} from '../services/runtime-setup.mjs';
import {ArrowLeft, ShieldCheck, FolderOpen, SlidersHorizontal, Cpu, Monitor, Eye} from 'lucide-react';

const profiles={
 standard:{whisper_size:'medium',device:'auto',tts_engine:'edge'},
 lite:{whisper_size:'small',device:'cpu',tts_engine:'edge'},
 balanced:{whisper_size:'small',device:'auto',tts_engine:'gguf'},
 professional:{whisper_size:'medium',device:'auto',tts_engine:'voxcpm'}
};
export default function StudioSettings({requestedEngine,onClose,mode,setMode,consent,setConsent,outputFolder,defaultOutput,chooseOutput,resetOutput,importing,system,project,aiBusy,onSaveAI,preferences={},setPreferences=()=>{},t=x=>x}){
 const ref=React.useRef(null);
 const [ai,setAI]=React.useState({profile:'standard',...profiles.standard});
 const [saving,setSaving]=React.useState(false),[feedback,setFeedback]=React.useState('');
 const [active,setActive]=React.useState(requestedEngine?'ai':'general');
 const ready=Boolean(system?.ai_settings);
 React.useEffect(()=>{setAI({...system?.ai_settings||{profile:'standard',...profiles.standard},...(requestedEngine?{tts_engine:requestedEngine}:{})});setFeedback('');if(requestedEngine&&ready){setActive('ai');ref.current?.querySelector('#settings-ai')?.scrollIntoView?.({block:'start'})}},[ready,requestedEngine]);
 async function saveAI(apply){
   setSaving(true);setFeedback('');
   try{const result=await onSaveAI(ai,apply?project:null);setFeedback(apply?t('Updated episodes')+': '+result.updated:t('AI defaults saved'))}
   catch(e){setFeedback(e.message)}finally{setSaving(false)}
 }
 return <section ref={ref} className="settings-page" aria-label={t('Studio settings')}>
   <div className="settings-page-toolbar"><button type="button" className="secondary settings-back" onClick={onClose}><ArrowLeft size={16}/>{t('Return to workspace')}</button></div>
   <div className="settings-layout"><nav aria-label="Settings sections" className="settings-nav">{[["general","Processing",SlidersHorizontal],["permissions","Permissions",ShieldCheck],["output","Output folder",FolderOpen],...(ready?[["ai","AI and performance",Cpu]]:[]),...(system?[["system","System",Monitor]]:[]),["preview","Preview and workspace",Eye]].map(([key,label,Icon])=><button type="button" key={key} className={active===key?'is-active':''} aria-current={active===key?'location':undefined} onClick={()=>{setActive(key);ref.current?.querySelector("#settings-"+key)?.scrollIntoView?.({block:"start",behavior:"smooth"})}}><Icon size={17}/><span>{t(label)}</span></button>)}</nav><div className="settings-body"><section className="settings-section" id="settings-general">
    <h3 className="settings-section-title"><SlidersHorizontal size={18}/><label htmlFor="processing-mode">{t('Processing mode')}</label></h3>
    <select id="processing-mode" className="field mt-2" value={mode} disabled={importing} onChange={e=>setMode(e.target.value)}>
     <option value="review">{t('Translate then review')}</option><option value="auto">{t('Automatic (default voice)')}</option>
    </select>
   </section>
   <section className="settings-section" id="settings-permissions">
    <h3 className="flex items-center gap-2 text-sm font-medium"><ShieldCheck size={16}/>{t('AI model and media permissions')}</h3>
    <label className="flex items-start gap-3 text-sm text-slate-300 mt-3 leading-relaxed"><input type="checkbox" aria-label="AI model and media permissions" className="mt-1 accent-indigo-500 shrink-0" checked={consent} disabled={importing} onChange={e=>setConsent(e.target.checked)}/>{t('I understand that NLLB is for noncommercial use, model weights may download, and Edge TTS sends Khmer dialogue to an online provider. I have permission to process this media.')}</label><p className="permission-state" role="status">{consent?"Accepted · remembered on this device. Uncheck to withdraw for future actions.":"Not accepted · confirm once to enable AI processing."}</p>
   </section>
   <section className="settings-section" id="settings-output">
    <h3 className="flex items-center gap-2 text-sm font-medium"><FolderOpen size={16}/>{t('Output folder')}</h3>
    <p className="text-xs text-slate-400 break-all my-3">{outputFolder||defaultOutput||t('Default project folder')}</p>
    <div className="flex flex-wrap gap-2"><button className="secondary text-sm" disabled={importing} onClick={chooseOutput}>{t('Change output folder')}</button>{outputFolder&&<button className="secondary text-sm" disabled={importing} onClick={resetOutput}>{t('Use default')}</button>}</div>
   </section>
   {system?.ai_settings&&<section className="settings-section" id="settings-ai">
    <h3 className="settings-section-title"><Cpu size={18}/>{t('AI engine and performance')}</h3>{system.recommended_profile&&<p className="text-xs text-slate-400 mt-2">{t('Suggested starting profile')}: {system.recommended_profile==='lite'?t('Lite — low memory'):t('Standard')}</p>}
    <label className="block text-xs mt-3">{t('Performance profile')}<select className="field mt-1" value={ai.profile} disabled={aiBusy||saving} onChange={e=>setAI({...ai,profile:e.target.value,...profiles[e.target.value]})}>
     <option value="standard">{t('Standard')}</option><option value="lite">{t('Lite — low memory')}</option><option value="balanced">{t('Balanced — experimental GGUF')}</option><option value="professional">{t('Professional — local neural')}</option>
    </select></label>
    <label className="block text-xs mt-3">{t('Khmer voice engine')}<select className="field mt-1" value={ai.tts_engine} disabled={aiBusy||saving} onChange={e=>setAI({...ai,tts_engine:e.target.value})}>
     <option value="edge">Edge TTS (online)</option><option value="gguf">VoxCPM2 Lite (experimental GGUF)</option><option value="voxcpm">VoxCPM2 Full (experimental)</option>
    </select></label>
    {ai.tts_engine==="edge"&&<p className="engine-tip mt-2">For more natural Khmer voices, select VoxCPM2 Full once its local runtime and weights are installed.</p>}
    <label className="block text-xs mt-3">{t('Speech recognition')}<select className="field mt-1" value={ai.whisper_size} disabled={aiBusy||saving} onChange={e=>setAI({...ai,whisper_size:e.target.value})}><option value="small">Whisper Small</option><option value="medium">Whisper Medium</option></select></label>
    <label className="block text-xs mt-3">{t('Hardware acceleration')}<select className="field mt-1" value={ai.device} disabled={aiBusy||saving} onChange={e=>setAI({...ai,device:e.target.value})}><option value="auto">{t('Automatic')}</option><option value="cpu">CPU</option></select></label>
    {ai.tts_engine!=='edge'&&<div className="mt-3 rounded-lg bg-slate-800 p-3 text-xs space-y-2"><p>{t('Optional runtime')}: {system.voice_runtimes?.[ai.tts_engine]?.runtime_present?t('Detected — not yet tested'):t('Not installed')}</p><p>{t('Model weights')}: {system.voice_runtimes?.[ai.tts_engine]?.weights_present?t('Installed'):t('Download in Model Manager')}</p><p className="break-all text-slate-400">{system.voice_runtimes?.[ai.tts_engine]?.runtime_path}</p><p>{t('Model downloads contain weights only. Install the separate runtime before processing; no automatic executable downloads.')}</p>
     {ai.tts_engine==='voxcpm'&&<details><summary className="cursor-pointer text-indigo-300">{t('Full runtime setup')}</summary><p>Install Python 3.11 first from <a className="text-indigo-300 underline" href="https://www.python.org/downloads/" target="_blank" rel="noopener noreferrer">python.org</a>, then open a new {system.platform==='Windows'?'PowerShell':'Terminal'}. Copy the entire block below; it stops if an installation step fails.</p><pre className="whitespace-pre-wrap break-all select-all bg-slate-900 p-2 mt-2">{runtimeSetup(system.platform)}</pre><p>Refresh, then preview a short Khmer line. Native runtime compatibility is experimental, particularly Intel Mac. Model weights alone do not install Python or the voice engine.</p></details>}
     {ai.tts_engine==='gguf'&&<div><p>Lite Q8 is optional and independent of Full. It requires the native voxcpm2-cli program and its shared libraries. Follow the upstream build instructions below, then copy the executable and libraries into the folder shown above. Do not reinstall Full or download your weights again.</p><a className="text-indigo-300 underline" href="https://github.com/tc-mb/llama.cpp-omni/blob/412df2ad74bc973965b3c19539b6cef97a314b53/tools/omni/voxcpm2/README.md#build" target="_blank" rel="noopener noreferrer">Lite Q8 upstream build guide</a><pre className="whitespace-pre-wrap break-all select-all bg-slate-900 p-2 mt-2">{'git clone https://github.com/tc-mb/llama.cpp-omni.git\ncd llama.cpp-omni\ngit checkout 412df2ad74bc973965b3c19539b6cef97a314b53\ncmake -B build -DCMAKE_BUILD_TYPE=Release\ncmake --build build --config Release --target voxcpm2-cli'}</pre><p>Requires Git, CMake and a native compiler. Build output is usually build/bin; copy its runtime dependencies too. Refresh and preview Lite explicitly. Compatibility of existing GGUF weights with this build is not yet verified.</p></div>}
     <button className="secondary text-xs" disabled={aiBusy||saving} onClick={()=>setAI({...ai,tts_engine:'edge'})}>{t('Choose Edge TTS (online)')}</button><p>To recover existing episodes, apply the chosen settings to the selected unfinished project. Your model downloads are preserved.</p></div>}
    <label className="flex gap-2 items-center mt-3 text-sm"><input type="checkbox" checked={ai.auto_timing!==false} disabled={aiBusy||saving} onChange={e=>setAI({...ai,auto_timing:e.target.checked})}/>{t('Automatic timing recovery')}</label><p className="text-xs text-slate-400 mt-1">Trim quiet edge padding, retry Edge voices, and redistribute dialogue. Dense speech may use up to 1.75x pitch-preserving audio tempo and, only as a last resort, shift speech up to 2.5 seconds to use nearby silence. Video length stays unchanged; unresolvable lines require review. Disable automatic recovery for the 1.30x limit. Save or apply to a project.</p>
    <p className="mt-3 text-xs text-slate-400">{t('One episode at a time. Engine choices are saved per episode; no silent voice fallback.')}</p>
    <div className="flex flex-wrap gap-2 mt-3"><button className="secondary text-sm" disabled={aiBusy||saving||importing} onClick={()=>saveAI(false)}>{t('Save defaults for new imports')}</button>{project&&<button className="secondary text-sm" disabled={aiBusy||saving||importing} onClick={()=>saveAI(true)}>{t('Apply to unfinished episodes in selected project')}</button>}</div>
    {feedback&&<p className="text-xs mt-2" role="status">{feedback}</p>}
   </section>}
   {system&&<section className="settings-section" id="settings-system"><h3 className="settings-section-title"><Monitor size={18}/>{t('System performance')}</h3><p className="text-xs text-slate-400 mt-2 leading-relaxed">{system.platform} · {system.architecture} · {system.cpu_threads} CPU · {(system.free_disk_bytes/1e9).toFixed(1)} GB free {system.ram_bytes>0&&<> · {(system.ram_available_bytes/2**30).toFixed(1)}/{(system.ram_bytes/2**30).toFixed(1)} GiB RAM free · {system.cpu_percent}% CPU</>} {Object.entries(system.stage_devices||{}).map(([stage,d])=>' · '+stage+': '+d.toUpperCase())}</p></section>}
   <section className="settings-section" id="settings-preview"><h3 className="settings-section-title"><Eye size={18}/>{t('Preview and workspace')}</h3>
    {[['subtitles','Show subtitles'],['watermark','Show watermark preview'],['timeline','Show editing timeline']].map(([key,label])=><label key={key} className="flex justify-between gap-3 py-2 text-sm"><span>{t(label)}</span><input type="checkbox" checked={preferences[key]!==false} onChange={e=>setPreferences({...preferences,[key]:e.target.checked})}/></label>)}
    <label className="block text-sm mt-2">{t('Subtitle language')}<select className="field mt-1" value={preferences.subtitleLanguage||'khmer'} onChange={e=>setPreferences({...preferences,subtitleLanguage:e.target.value})}><option value="khmer">ខ្មែរ</option><option value="chinese">中文</option></select></label>
    <label className="block text-sm mt-2">{t('Subtitle size')}: {preferences.subtitleSize||16}px<input className="w-full" type="range" min="12" max="24" value={preferences.subtitleSize||16} onChange={e=>setPreferences({...preferences,subtitleSize:+e.target.value})}/></label>
   </section>
   </div></div>
 </section>
}
