import React from 'react';
import {FolderOpen,RefreshCw,FileVideo,Settings,X,PanelsTopLeft,ListVideo,Boxes,CheckCircle2,ChevronRight} from 'lucide-react';
import {request} from './services/api.js';
import VideoPreview from './components/VideoPreview.jsx';
import SubtitleTable from './components/SubtitleTable.jsx';
import CastRenderPanel from './components/CastRenderPanel.jsx';
import ModelManager from './components/ModelManager.jsx';
import Timeline from './components/Timeline.jsx';
import StudioSettings from './components/StudioSettings.jsx';
import {kh} from './i18n.js';
import icon from './icon.png';
import {importMediaRequest} from './services/import-media.mjs';
const filename=p=>p?.split(/[\\/]/).at(-1)||'';
const post=(url,body)=>request(url,{method:'POST',...(body?{body:JSON.stringify(body)}:{})});
export default function App(){
 const [view,setView]=React.useState(()=>localStorage.getItem('smp-view')||'batch'),[jobs,setJobs]=React.useState([]),[selectedId,setSelectedId]=React.useState(()=>localStorage.getItem('smp-episode')||''),[segments,setSegments]=React.useState([]),[draft,setDraft]=React.useState({}),[previewUrl,setPreviewUrl]=React.useState(''),[error,setError]=React.useState(''),[notice,setNotice]=React.useState(''),[status,setStatus]=React.useState('Connecting…'),[voices,setVoices]=React.useState({}),[mode,setMode]=React.useState(()=>localStorage.getItem('smp-mode')==='auto'?'auto':'review'),[consent,setConsentState]=React.useState(()=>localStorage.getItem("smp-ai-media-permissions-v1")==="true"),[queue,setQueue]=React.useState({running:false,paused:false});
 const permissionChanged=React.useRef(false);
 const permissionSync=React.useRef(Promise.resolve());
 function backupPermission(accepted){
   // Serialize writes so a fast accept/revoke cannot leave stale backend consent.
   const save=permissionSync.current.catch(()=>{}).then(()=>request('/preferences/permissions',{method:'PUT',body:JSON.stringify({accepted})}));
   permissionSync.current=save;
   return save;
 }
 React.useEffect(()=>{
   if(status!=='Backend connected')return;
   let ignore=false;
   request('/preferences/permissions').then(result=>{
     if(ignore||permissionChanged.current)return;
     const local=localStorage.getItem('smp-ai-media-permissions-v1');
     if(local===null&&typeof result?.accepted==='boolean'){
       localStorage.setItem('smp-ai-media-permissions-v1',String(result.accepted));setConsentState(result.accepted);
     }else if((local==='true'||local==='false')&&result?.accepted!==(local==='true')){
       // Repair v0.3.14 decisions saved locally when the bridge blocked backup.
       return backupPermission(local==='true');
     }
   }).catch(()=>{});
   return()=>{ignore=true};
 },[status]);
 async function setConsent(accepted){
   permissionChanged.current=true;
   setConsentState(accepted);localStorage.setItem('smp-ai-media-permissions-v1',String(accepted));
   try{await backupPermission(accepted)}
   catch(e){setError('Permission is saved on this device. Backend backup could not be synchronized; it will retry on relaunch. '+e.message)}
 }
 const [outputFolder,setOutputFolder]=React.useState(()=>localStorage.getItem('smp-output-folder')||''),[defaultOutput,setDefaultOutput]=React.useState(''),[importing,setImporting]=React.useState(false);
 const [previewOverride,setPreviewOverride]=React.useState(null),[renderedRows,setRenderedRows]=React.useState([]);
 const [settingsEngine,setSettingsEngine]=React.useState(null);
 const previousView=React.useRef("studio"), mainRef=React.useRef(null);
 React.useLayoutEffect(()=>{mainRef.current?.scrollIntoView?.({block:"start"})},[view]);
 const [preferences,setPreferences]=React.useState(()=>{try{return JSON.parse(localStorage.getItem("smp-preview")||"{}")}catch{return {}}});
 React.useEffect(()=>localStorage.setItem("smp-preview",JSON.stringify(preferences)),[preferences]);
 const [connectionError,setConnectionError]=React.useState("");
 const pollLock=React.useRef(false);
 const importLock=React.useRef(false);
 const actionLock=React.useRef(false);
 const [actionPending,setActionPending]=React.useState(false);
 const aiBusy=actionPending||queue.running||queue.busy||Boolean(queue.active_jobs?.length);
 React.useEffect(()=>{localStorage.setItem("smp-mode",mode)},[mode]);
 React.useEffect(()=>{window.studio.invoke('get-backend').then(b=>setDefaultOutput(b.defaultOutputFolder||'')).catch(e=>setError(e.message))},[]);
 const [models,setModels]=React.useState([]),[projects,setProjects]=React.useState([]),[project,setProject]=React.useState(()=>localStorage.getItem('smp-project')||''),[system,setSystem]=React.useState(null);
 const [language,setLanguage]=React.useState(()=>localStorage.getItem('smp-language')||'en'),[time,setTime]=React.useState(0),[seek,setSeek]=React.useState(null),[watermark,setWatermark]=React.useState({});
 const t=x=>language==='km'?(kh[x]||x):x;
 const draftKey=id=>'smp-draft-'+id;
 const selectProject=value=>{setProject(value);localStorage.setItem('smp-project',value);setSelectedId('');localStorage.removeItem('smp-episode')};
 React.useEffect(()=>{localStorage.setItem('smp-language',language)},[language]);
 React.useEffect(()=>{if(view!=='settings')localStorage.setItem('smp-view',view)},[view]);
 const visibleJobs=jobs.filter(j=>!project||j.project_id===project).sort((a,b)=>(a.episode??Infinity)-(b.episode??Infinity)||String(a.output_path).localeCompare(String(b.output_path)));
 const readyJobs=visibleJobs.filter(j=>['pending','interrupted','ready'].includes(j.status));
 const reviewJobs=visibleJobs.filter(j=>j.status==='awaiting_review');
 const canStart=!aiBusy&&!importing&&status==='Backend connected'&&readyJobs.length>0;
 const job=jobs.find(j=>j.id===selectedId);
 const previewKind=job?.status==="completed"?(previewOverride?.id===selectedId?previewOverride.kind:"rendered"):"source";
 const refresh=React.useCallback(async()=>{if(pollLock.current)return;pollLock.current=true;try{const [all,q,v,m,p,sys]=await Promise.all([request('/batch/jobs'),request('/batch/status'),request('/voices'),request('/models'),request('/projects'),request('/system')]);setModels(m);setProjects(p);setSystem(sys);setJobs(all);setQueue(q);setVoices(v);setStatus('Backend connected');setConnectionError('')}catch(e){setStatus('Backend unavailable');setConnectionError(e.message)}finally{pollLock.current=false}},[]);
 React.useEffect(()=>{refresh();const timer=setInterval(refresh,2500);return()=>clearInterval(timer)},[refresh]);
 const loadRows=React.useCallback(async(id)=>{const rows=await request('/subtitles/'+id);setSegments(rows)},[]);
 React.useEffect(()=>{setSegments([]);setDraft({});setPreviewUrl('');setRenderedRows([]);setPreviewOverride(null);setTime(0);setSeek(null);setWatermark({})},[selectedId]);
 React.useEffect(()=>{let ignore=false;if(!selectedId||status!=='Backend connected')return;request('/subtitles/'+selectedId).then(rows=>{if(!ignore){let saved={};try{saved=JSON.parse(localStorage.getItem(draftKey(selectedId))||"{}")}catch{};setDraft(saved);setSegments(rows.map(r=>({...r,...saved[r.id]})))}}).catch(e=>setError(e.message));window.studio.invoke('get-backend').then(b=>{if(!ignore)setPreviewUrl(b.baseUrl+'/media/preview/'+encodeURIComponent(selectedId)+'?token='+encodeURIComponent(b.token))}).catch(e=>{if(!ignore)setError(e.message)});return()=>{ignore=true}},[selectedId,status]);
 React.useEffect(()=>{let ignore=false;setRenderedRows([]);if(job?.status==='completed'&&selectedId)request('/subtitles/'+selectedId+'/rendered').then(rows=>{if(!ignore)setRenderedRows(rows||[])}).catch(e=>{if(!ignore)setError(e.message)});return()=>{ignore=true}},[selectedId,job?.status]);
 React.useEffect(()=>{if(selectedId&&['awaiting_review','completed','failed'].includes(job?.status)&&!Object.keys(draft).length&&!localStorage.getItem(draftKey(selectedId)))loadRows(selectedId).catch(e=>setError(e.message))},[job?.status,job?.error,selectedId]);
 async function perform(fn){try{setError('');await fn();await refresh()}catch(e){setError(e.message)}}
 async function importMedia(folderMode){
   if(importLock.current)return;
   importLock.current=true;setImporting(true);setError('');setNotice('');
   try{
     const config=await window.studio.invoke('get-backend');
     const result=await importMediaRequest({invoke:(action)=>window.studio.invoke(action),post,folderMode,mode,consent,outputFolder:outputFolder||config.defaultOutputFolder});
     if(!result)return;
     selectProject(result.project_id||"");
     setNotice(t('Imported')+' '+result.count+' '+t('Episodes')+'. '+t('Output folder')+': '+result.output_dir+(result.warnings?.length?' · '+result.warnings.join('; '):''));
     if(result.openInStudio)select(result.openInStudio);else setView('batch');
     await refresh();
   }catch(e){setError(e.message)}finally{importLock.current=false;setImporting(false)}
 }
 async function chooseOutput(){try{const folder=await window.studio.invoke('select-output');if(folder){setOutputFolder(folder);localStorage.setItem('smp-output-folder',folder)}}catch(e){setError(e.message)}}
 function select(id){setError('');setSelectedId(id);localStorage.setItem('smp-episode',id);setView('studio')}
 function edit(id,change){setSegments(rows=>rows.map(s=>s.id===id?{...s,...change}:s));setDraft(old=>{const next={...old,[id]:{id,...old[id],...change}};localStorage.setItem(draftKey(selectedId),JSON.stringify(next));return next})}
 async function save(){if(!Object.keys(draft).length)return;await request('/subtitles/'+selectedId,{method:'PATCH',body:JSON.stringify(Object.values(draft))});localStorage.removeItem(draftKey(selectedId));setDraft({});await loadRows(selectedId)}
 async function runAction(fn){if(actionLock.current)return;actionLock.current=true;setActionPending(true);try{await perform(fn)}finally{actionLock.current=false;setActionPending(false)}}
 function processingUrl(name,id){
   const params=new URLSearchParams();
   if(!id&&project&&['start','resume'].includes(name))params.set('project_id',project);
   if(consent&&['start','resume','retry'].includes(name))params.set('consent','true');
   return '/batch/'+name+(id?'/'+id:'')+(params.size?'?'+params:'');
 }
 async function action(name,id){await runAction(async()=>{
   if(name==='retry'&&id&&localStorage.getItem(draftKey(id))){select(id);throw Error('Save your dialogue edits in Dubbing Studio before retrying.')}
   const result=await post(processingUrl(name,id));
   if(result?.status==='review_required'&&result.job_id){select(result.job_id);setNotice(t('Review the highlighted dialogue and save before retrying.'))}
   else if(result?.status==='idle')setNotice(t('No queued episodes to process.'));
 })}
 async function retryReview(){
   await runAction(async()=>{await save();if(job?.mode==='review')await post('/batch/approve/'+selectedId);await post(processingUrl('start',selectedId))})
 }
 function openSettings(engine=null){if(view!=="settings")previousView.current=view;setSettingsEngine(engine);setView("settings")}
 function closeSettings(){setSettingsEngine(null);setView(previousView.current)}
 function setupRuntime(engine){openSettings(engine)}
 function setupEpisode(j){selectProject(j.project_id);setupRuntime(j.tts_engine)}
 async function importSrt(language){await perform(async()=>{const text=await window.studio.invoke('read-srt');if(text){await post('/subtitles/'+selectedId+'/import',{text,language});await loadRows(selectedId)}})}
 async function exportSrt(){await perform(async()=>{await save();const r=await request('/subtitles/'+selectedId+'/export');await window.studio.invoke('save-srt',r.text)})}
 const count=s=>visibleJobs.filter(j=>j.status===s).length;
 const overall=visibleJobs.length?Math.round(visibleJobs.reduce((a,j)=>a+j.progress,0)/visibleJobs.length*100):0;
 return <div className="app-shell min-h-screen">{status==="Connecting…"&&<div className="fixed inset-0 z-50 bg-[#0b1120] flex flex-col items-center justify-center"><img src={icon} alt="Social Movie Pro logo" data-brand="splash" className="w-32 h-32 object-contain"/><h1 className="text-3xl font-bold mt-5">Social Movie Pro</h1><p className="text-sm text-slate-400 mt-3">{t(status)}</p><progress className="model-progress w-48 mt-4"/></div>}<header className="studio-header flex gap-3 items-center bg-[#111827] border-b border-slate-700 p-4"><img src={icon} alt="Social Movie Pro logo" data-brand="studio" className="w-11 h-11 object-contain shrink-0"/><div className="app-brand mr-auto">Social Movie Pro <span className="text-xs font-normal text-slate-400 ml-2">Samith Ton</span></div><button className="secondary flex gap-2" disabled={importing||status!=="Backend connected"} onClick={()=>importMedia(false)}><FileVideo size={17}/> {t('Import video')}</button><button className="secondary flex gap-2" disabled={importing||status!=="Backend connected"} onClick={()=>importMedia(true)}><FolderOpen size={17}/> {t('Import folder')}</button><button className="secondary" aria-label="Refresh" onClick={refresh}><RefreshCw size={16}/></button><select aria-label="Interface language" className="field max-w-28" value={language} onChange={e=>setLanguage(e.target.value)}><option value="en">English</option><option value="km">ខ្មែរ</option></select><span className="connection-state" data-connected={status==="Backend connected"}>{t(status)}</span></header>
 <div className="flex"><nav className="studio-sidebar w-44 shrink-0 bg-[#111827] p-4 gap-2">{[['studio','Dubbing Studio',PanelsTopLeft],['batch','Batch Queue',ListVideo],['models','Model Manager',Boxes]].map(([key,label,Icon])=><button key={key} onClick={()=>setView(key)} className={'nav-item '+(view===key?'is-active':'')} aria-label={t(label)} aria-current={view===key?'page':undefined}><Icon size={18}/><span>{t(label)}</span></button>)}<div className="sidebar-footer"><button className={'nav-item settings-link '+(view==='settings'?'is-active':'')} aria-current={view==='settings'?'page':undefined} aria-label={t("Studio settings")} onClick={()=>openSettings()}><Settings size={19}/><span>{t("Settings")}</span></button><p className="text-xs text-slate-500 mt-3">© 2026 Samith Ton<br/>All rights reserved.</p></div></nav>
 <main ref={mainRef} className="min-w-0 flex-1 p-5 space-y-4">
 <div className="workspace-heading"><h1>{t(view==="studio"?"Dubbing Studio":view==="batch"?"Batch Queue":view==="settings"?"Studio settings":"Model Manager")}</h1><div className="flex items-center gap-3 flex-wrap"><select aria-label="Project" className="field max-w-xs" value={project} onChange={e=>selectProject(e.target.value)}><option value="">{t('All projects')}</option>{projects.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select>{importing&&<span role="status" className="text-sm text-indigo-300">{t('Importing videos…')}</span>}</div></div>
 {connectionError&&<div className="studio-alert" role="status">{connectionError}<button className="secondary" onClick={refresh}>Retry connection</button></div>}{error&&<div role="alert" className="studio-alert text-red-200"><span className="break-all">{error}</span>{/permissions in Settings|runtime is missing/.test(error)&&<button className="secondary shrink-0" onClick={()=>openSettings()}>{t('Settings')}</button>}<button className="icon-button" onClick={()=>setError('')} aria-label={t('Dismiss')}><X size={16}/></button></div>}{notice&&<div className="studio-notice"><span className="break-all">{notice}</span><button className="icon-button" onClick={()=>setNotice('')} aria-label={t('Dismiss')}><X size={16}/></button></div>}
 {view==='settings'?<StudioSettings requestedEngine={settingsEngine} onClose={closeSettings} mode={mode} setMode={setMode} consent={consent} setConsent={setConsent} outputFolder={outputFolder} defaultOutput={defaultOutput} chooseOutput={chooseOutput} resetOutput={()=>{setOutputFolder('');localStorage.removeItem('smp-output-folder')}} importing={importing} system={system} project={project} aiBusy={aiBusy} preferences={preferences} setPreferences={setPreferences} onSaveAI={async(ai,pid)=>{const result=await request("/ai/settings"+(pid?"?project_id="+encodeURIComponent(pid):""),{method:"PATCH",body:JSON.stringify(ai)});await refresh();return result}} t={t}/>:view==='models'?<ModelManager onSetupRuntime={setupRuntime} runtimes={system?.voice_runtimes} ai={system?.ai_settings} models={models} onSettings={()=>openSettings()} consent={consent} queue={{...queue,busy:aiBusy}} t={t} onDownload={id=>runAction(()=>post(id==='all'?'/models/download-all?consent=true':'/models/'+id+'/download?consent=true'))}/>:view==='batch'?<section className="panel"><div className="flex items-center justify-between flex-wrap gap-3"><h1 className="text-xl font-bold">{t("Batch Studio")}</h1><div className="flex gap-2"><button className="action" disabled={!canStart||queue.paused} onClick={()=>action('start')}>{t("Start queue")}</button><button className="secondary" disabled={aiBusy||!visibleJobs.some(j=>["failed","interrupted"].includes(j.status))} onClick={()=>runAction(()=>post("/batch/requeue-failed"+(project?"?project_id="+encodeURIComponent(project):"")))}>{t("Retry failed episodes")}</button><button className="secondary" disabled={!queue.running||queue.paused} onClick={()=>action('pause')}>{t('Pause after episode')}</button><button className="secondary" disabled={!canStart||!queue.paused} onClick={()=>action('resume')}>{t('Resume')}</button></div></div>
 <div className="grid grid-cols-4 gap-3 my-4">{[[visibleJobs.length,'Episodes'],[count('completed'),'Completed'],[count('awaiting_review'),'Review'],[count('failed'),'Failed']].map(([n,label])=><div className="queue-stat" key={label}><div className="text-2xl font-bold">{n}</div><div className="text-slate-400 text-xs">{t(label)}</div></div>)}</div><progress className="model-progress w-full" max="100" value={overall}/><p className="text-xs text-slate-400 mb-3">{overall}% aggregate stage progress</p>
 {reviewJobs.length>0&&!readyJobs.length&&!aiBusy&&<div role="status" className="flex items-center justify-between gap-3 flex-wrap rounded-lg border border-amber-700/60 bg-amber-950/30 p-3 mb-3 text-sm text-amber-200"><span>{t("Queue is waiting for dialogue review. Open the episode, correct the flagged lines, then save and retry.")}</span><button className="secondary" onClick={()=>select(reviewJobs[0].id)}>{t("Review next episode")}</button></div>}
 <div className="overflow-auto"><table className="w-full text-sm"><thead><tr className="text-left border-b border-slate-600"><th className="p-3">{t('Episode')}</th><th>{t('Filename')}</th><th>{t('Status')}</th><th>{t('Progress')}</th><th>{t('Actions')}</th></tr></thead><tbody>{visibleJobs.map(j=><tr className="border-b border-slate-700" key={j.id}><td className="p-3">{j.episode??'—'}</td><td>{filename(j.source_path)}<div className="text-xs text-slate-400">{j.tts_engine==="voxcpm"?"VoxCPM2 Full":j.tts_engine==="gguf"?"VoxCPM2 Lite":"Edge TTS"}</div></td><td>{j.status==='awaiting_review'?t('Awaiting review'):t(j.status)}{j.error&&<details className="job-error"><summary>{t(j.status==='awaiting_review'?'Review details':'Error details')}</summary><p>{j.error}</p></details>}{['voxcpm','gguf'].includes(j.tts_engine)&&system?.voice_runtimes?.[j.tts_engine]?.runtime_present===false&&<button className="secondary text-xs mt-1" onClick={()=>setupEpisode(j)}>{t('Voice runtime setup')}</button>}</td><td>{Math.round(j.progress*100)}%</td><td className="space-x-2 py-2"><button className="secondary text-xs" onClick={()=>select(j.id)}>{t(j.stage==='timing_review'?(j.error?.includes('translation review')?'Review translation':j.error?.includes('voice regeneration')?'Review voice':j.error?'Review timing':'Review & retry'):'Open')}</button>{(['failed','cancelled','interrupted'].includes(j.status)||j.stage==='timing_review')&&<button className="secondary text-xs" disabled={aiBusy} onClick={()=>action('retry',j.id)}>{t('Retry')}</button>}{j.status!=='completed'&&j.status!=='cancelled'&&<button className="secondary text-xs" onClick={()=>action('cancel',j.id)}>{t('Cancel')}</button>}</td></tr>)}</tbody></table>{!visibleJobs.length&&<p className="p-6 text-slate-400 text-center">{t("Import a video or folder to begin your dubbing project.")}</p>}</div></section>:
 <><div className="flex gap-2 items-center flex-wrap"><select aria-label="Episode" className="field max-w-sm" value={selectedId} onChange={e=>select(e.target.value)}><option value="">{t('Select an episode')}</option>{visibleJobs.map(j=><option key={j.id} value={j.id}>{j.episode??'—'} — {filename(j.source_path)} · {j.tts_engine==="voxcpm"?"VoxCPM2 Full":j.tts_engine==="gguf"?"VoxCPM2 Lite":"Edge TTS"}</option>)}</select><button className="secondary" disabled={!job||job.status==='running'||!Object.keys(draft).length} onClick={()=>perform(save)}>{t('Save edits')}</button><button className="secondary" disabled={!job||segments.length>0} onClick={()=>importSrt('khmer')}>{t('Import Khmer SRT')}</button><button className="secondary" disabled={!job||segments.length>0} onClick={()=>importSrt('chinese')}>{t('Import Chinese SRT')}</button><button className="secondary" disabled={!segments.length} onClick={exportSrt}>{t('Export SRT')}</button></div>
 <div className="studio-workspace"><VideoPreview key={selectedId} video={previewUrl?previewUrl+'&kind='+previewKind:''} kind={previewKind} completed={job?.status==='completed'} outputPath={job?.output_path} onKind={kind=>{setPreviewOverride({id:selectedId,kind});setTime(0);setSeek(null)}} subtitles={previewKind==='rendered'?renderedRows:segments} time={time} onTime={setTime} seek={seek} watermark={watermark} preferences={preferences} t={t}/><SubtitleTable t={t} rows={segments} voices={voices} disabled={!job||job.status==='running'||job.status==='completed'} onEdit={edit} onDetect={()=>runAction(async()=>{await save();const result=await post("/subtitles/"+selectedId+"/detect-voices");await loadRows(selectedId);setNotice(result.assigned+" "+t("automatic lines")+" · "+result.review+" "+t("need voice review"))})} busy={aiBusy} onSeek={value=>{setSeek({time:value});setTime(value)}} reviewReady={job?.status==='awaiting_review'&&job?.stage==='timing_review'} reviewMode={job?.mode==='review'} onRetry={retryReview}/><CastRenderPanel onConsent={setConsent} rows={segments} onLockCharacter={async entry=>{await save();await post("/subtitles/"+selectedId+"/lock-character",entry);await loadRows(selectedId);setNotice("Character voice locked: "+entry.name)}} t={t} onWatermark={setWatermark} job={job} voices={voices} consent={consent} onSettings={()=>openSettings()} onError={setError} onRefresh={async()=>{await refresh();if(!Object.keys(draft).length)await loadRows(selectedId)}} processingBusy={aiBusy} onRedub={voiceStyle=>runAction(async()=>{const result=await post('/jobs/'+selectedId+'/neural-redub',{consent,voice_style:voiceStyle});select(result.job_id);setNotice('VoxCPM2 take created. Preview a cast voice, then process the new episode. Original export preserved.')})} onRender={()=>runAction(async()=>{await save();await post(processingUrl('start',selectedId))})} onApprove={()=>runAction(async()=>{await save();await post('/batch/approve/'+selectedId)})}/></div>{preferences.timeline!==false&&<Timeline job={job} rows={segments} time={time} onSeek={value=>{setSeek({time:value});setTime(value)}} t={t}/> }{Object.keys(draft).length>0&&<p className="text-xs text-slate-400">{t("Draft saved locally")}</p>}</>}
 </main></div></div>
}
