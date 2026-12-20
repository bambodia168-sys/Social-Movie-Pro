import React from 'react';
const amount=n=>!Number.isFinite(n)?'—':n>=1e9?`${(n/1e9).toFixed(2)} GB`:n>=1e6?`${(n/1e6).toFixed(1)} MB`:`${(n/1e3).toFixed(0)} KB`;
const eta=n=>!Number.isFinite(n)?'—':n>=3600?`${Math.floor(n/3600)}h ${Math.floor(n%3600/60)}m`:n>=60?`${Math.floor(n/60)}m ${n%60}s`:`${n}s`;
export default function ModelManager({models,ai,runtimes,consent,queue,onDownload,onSettings,onSetupRuntime,t=x=>x}) {
 const busy=models.some(m=>['downloading','queued'].includes(m.status));
 const completed=models.filter(m=>m.installed).length;
 const required=new Set([ai?.whisper_size==='small'?'whisper_small':'whisper','translation','separation',...(ai?.tts_engine&&ai.tts_engine!=='edge'?[ai.tts_engine]:[])]);
 const missing=models.some(m=>required.has(m.id)&&!m.installed);
 return <section className="panel">
 <div className="flex items-center justify-between gap-4 flex-wrap"><div><h1 className="text-xl font-bold">{t('AI Model Manager')}</h1><p className="text-sm text-slate-400 mt-1">{completed}/{models.length} {t('models installed')}</p></div><button className="action" disabled={!consent||(queue.running||queue.busy)||busy||!models.length||!missing} onClick={()=>onDownload('all')}>{t('Download selected profile models')}</button></div>
 <p className="text-sm text-slate-400 my-4">{t('Models download one at a time. Existing cached files are reused. Keep the app open.')}</p>
 {!consent&&<div className="flex items-center justify-between gap-3 text-sm text-slate-300 mb-4"><span>{t("Confirm AI model permissions in Settings to download models.")}</span><button className="secondary shrink-0" onClick={onSettings}>{t("Settings")}</button></div>}
 <div className="space-y-3">{models.map(m=>{
 const active=m.status==='downloading', queued=m.status==='queued';
 const status=m.status||(m.installed?'installed':'not_installed');
 const determinate=Number.isFinite(m.percent)&&Number.isFinite(m.total_bytes)&&m.total_bytes>0;
 return <article key={m.id} className="rounded-xl border border-slate-700 bg-[#111a2b] p-4">
 <div className="flex items-start justify-between gap-3"><div><div className="font-semibold">{m.label}</div><p className="text-xs text-slate-400">{m.license}{m.optional?" · "+t("Optional"):""}</p><span className={'text-xs mt-2 inline-block '+(m.installed?'text-emerald-400':status==='failed'?'text-red-400':'text-indigo-300')}>{t(status)}</span></div>
 <button className="secondary shrink-0" disabled={!consent||busy||(queue.running||queue.busy)} onClick={()=>onDownload(m.id)}>{t(status==='failed'?'Retry':m.installed?'Verify / reinstall':'Download')}</button></div>
 {runtimes?.[m.id]&&<div className="mt-3 text-sm space-y-2"><div className="flex flex-wrap items-center gap-3"><span className={runtimes[m.id].runtime_present?'text-emerald-300':'text-slate-300'}>{m.id==='gguf'?'Lite Q8 runtime':'Full runtime'}: {runtimes[m.id].runtime_present?'Detected — verify with voice preview':'Not installed'}</span>{!runtimes[m.id].runtime_present&&<button className="secondary text-xs" onClick={()=>onSetupRuntime(m.id)}>{m.id==='gguf'?'Set up Lite Q8 runtime':'Set up Full runtime'}</button>}</div>{!runtimes[m.id].runtime_present&&<p className="text-xs text-slate-400">{m.id==='gguf'?'Lite Q8 requires a separate C++ engine. Optional when using VoxCPM2 Full; this does not affect Full.':'Full requires its own Python runtime. Downloaded weights are retained.'}</p>}</div>}
 {(active||queued||status==='failed'||m.installed)&&<div className="mt-3">
 <div className="flex justify-between text-sm mb-1"><span>{t(m.phase||status)}</span><span>{m.installed&&!active&&status!=='failed'?'100%':determinate?`${Math.min(100,m.percent)}%`:'—'}</span></div>
 <progress aria-label={m.label+' '+t('download progress')} className="model-progress w-full" max={100} {...(determinate?{value:Math.min(100,m.percent)}:m.installed&&!active?{value:100}:queued?{value:0}:{})}/>
 <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-400 mt-2"><span>{amount(m.downloaded_bytes)} / {amount(m.total_bytes)}</span>{active&&<><span>{amount(m.bytes_per_second)}/s</span><span>{t('Remaining')}: {eta(m.eta_seconds)}</span></>}</div>
 </div>}
 {m.error&&<p role="alert" className="text-red-300 text-sm mt-3 break-words">{m.error}</p>}
 </article>})}</div>
 </section>
}
