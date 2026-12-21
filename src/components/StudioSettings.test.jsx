// @vitest-environment jsdom
import React from 'react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import App from '../App.jsx';
import {activeCaption} from '../services/subtitle-display.js';
import SubtitleTable from './SubtitleTable.jsx';
import CastRenderPanel from './CastRenderPanel.jsx';
import {request} from '../services/api.js';

vi.mock('plyr',()=>({default:class {destroy(){}}}));
vi.mock('../services/api.js',()=>({request:vi.fn(async path=>({
 '/batch/jobs':[], '/batch/status':{running:false,paused:false}, '/voices':{}, '/models':[],
 '/projects':[], '/system':null
}[path]))}));

beforeEach(()=>{
 request.mockImplementation(async path=>({
 '/batch/jobs':[], '/batch/status':{running:false,paused:false}, '/voices':{}, '/models':[],
 '/projects':[], '/system':null
 }[path]));
 localStorage.clear();
 HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','')};
 HTMLDialogElement.prototype.close=function(){this.removeAttribute('open')};
 window.studio={invoke:vi.fn(async action=>action==='get-backend'?{defaultOutputFolder:'/output'}:null)};
});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

describe('studio settings',()=>{
 it('saves explicit neural profile settings without changing existing projects',async()=>{
  const original=request.getMockImplementation();
  request.mockImplementation(async(path,options)=>{
    if(path==='/system')return {platform:'Darwin',architecture:'arm64',cpu_threads:8,free_disk_bytes:1e10,ai_settings:{profile:'standard',tts_engine:'edge',whisper_size:'medium',device:'auto'},voice_runtimes:{gguf:{runtime_present:false,weights_present:false,runtime_path:'/engines/gguf'}}};
    if(path==='/ai/settings')return {updated:0,settings:JSON.parse(options.body)};
    return original(path);
  });
  try{
    render(<App/>);
    await screen.findByText('Backend connected');
    fireEvent.click(screen.getByRole('button',{name:'Studio settings'}));
    fireEvent.change(screen.getByLabelText('Performance profile'),{target:{value:'balanced'}});
    expect(screen.getByLabelText('Khmer voice engine').value).toBe('gguf');
    expect(screen.getByLabelText('Speech recognition').value).toBe('small');
    fireEvent.click(screen.getByRole('button',{name:'Save defaults for new imports'}));
    await screen.findByText('AI defaults saved');
    expect(request).toHaveBeenCalledWith('/ai/settings',{method:'PATCH',body:JSON.stringify({profile:'balanced',tts_engine:'gguf',whisper_size:'small',device:'auto'})});
  }finally{request.mockImplementation(original)}
 });
 it('disables queue controls during a standalone active job',async()=>{
  const original=request.getMockImplementation();
  request.mockImplementation(async path=>path==='/batch/status'?{running:false,busy:true,active_jobs:['j']}:path==='/batch/jobs'?[{id:'j',source_path:'episode.mp4',status:'failed',progress:.59}]:original(path));
  try {
   render(<App/>);
   await screen.findByText('Backend connected');
   expect(screen.getByRole('button',{name:'Start queue'}).disabled).toBe(true);
   expect(screen.getByRole('button',{name:'Retry',exact:true}).disabled).toBe(true);
   expect(screen.getByRole('button',{name:'Resume',exact:true}).disabled).toBe(true);
  } finally {request.mockImplementation(original)}
 });
 it('routes a review-only queue to the episode without offering Resume',async()=>{
  const original=request.getMockImplementation();
  request.mockImplementation(async path=>path==='/batch/jobs'?[{id:'j',source_path:'S01E001.mp4',status:'awaiting_review',stage:'timing_review',progress:.8,error:'1 line needs timing review'}]:path==='/subtitles/j'?[{id:'s',start:1,end:2,khmer:'សួស្តី',chinese:'你好',speaker:'A',voice:'male',timing_warning:'Line 1: Khmer speech 3s'}]:original(path));
  render(<App/>);
  await screen.findByText('Backend connected');
  expect(screen.getByRole('button',{name:'Resume',exact:true}).disabled).toBe(true);
  expect(screen.getByRole('button',{name:'Start queue'}).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Review next episode'}));
  await screen.findByText('1 dialogue lines need timing review');
  expect(screen.getByRole('button',{name:'Save & retry timing'}).disabled).toBe(false);
  expect(request).not.toHaveBeenCalledWith('/batch/resume',expect.anything());
 });
 it('distinguishes a runaway voice from ordinary timing review',()=>{
  const retry=vi.fn();
  render(<SubtitleTable rows={[{id:'s',start:147.54,end:148.54,khmer:'សល់',chinese:'剩下的',speaker:'A',voice:'neutral',timing_warning:'Line 36: Neural voice produced unexpectedly long speech (13.76s)'}]} voices={{}} onEdit={vi.fn()} onRetry={retry} reviewReady/>);
  expect(screen.getByText('1 dialogue lines need voice regeneration')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Save & retry voice'}));
  expect(retry).toHaveBeenCalledOnce();
 });
 it('enables Resume only for a paused queue with ready episodes',async()=>{
  const original=request.getMockImplementation();
  request.mockImplementation(async path=>path==='/batch/jobs'?[{id:'j',source_path:'video.mp4',status:'pending',progress:0}]:path==='/batch/status'?{running:false,paused:true}:original(path));
  render(<App/>);
  await screen.findByText('Backend connected');
  expect(screen.getByRole('button',{name:'Resume',exact:true}).disabled).toBe(false);
  expect(screen.getByRole('button',{name:'Start queue'}).disabled).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Resume',exact:true}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/batch/resume',{method:'POST'}));
 });
 it('opens both native import pickers without consent and never redirects to Settings',async()=>{
  render(<App/>);
  await screen.findByText('Backend connected');
  expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Import video'}));
  await waitFor(()=>expect(window.studio.invoke).toHaveBeenCalledWith('select-video'));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Import folder'}).disabled).toBe(false));
  expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Import folder'}));
  await waitFor(()=>expect(window.studio.invoke).toHaveBeenCalledWith('select-folder'));
  expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
  expect(request).not.toHaveBeenCalledWith('/batch/import',expect.anything());
 });
 it('imports a selected video with consent false',async()=>{
  const original=request.getMockImplementation();
  request.mockImplementation(async(path,options)=>path==='/batch/import'?{project_id:'p',count:1,job_ids:['j'],output_dir:'/out'}:path==='/subtitles/j'?[]:original(path));
  window.studio.invoke.mockImplementation(async action=>action==='get-backend'?{baseUrl:'http://127.0.0.1:8765',token:'test',defaultOutputFolder:'/out'}:action==='select-video'?['/video.mp4']:null);
  render(<App/>);
  await screen.findByText('Backend connected');
  fireEvent.click(screen.getByRole('button',{name:'Import video'}));
  await waitFor(()=>expect(request).toHaveBeenCalledWith('/batch/import',{method:'POST',body:JSON.stringify({name:'video.mp4',files:['/video.mp4'],output_folder:'/out',mode:'review',consent:false})}));
  expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
 });
 it('opens from settings and model permissions, then dismisses without changing consent',async()=>{
  render(<App/>);
  await screen.findByText('Backend connected');
  fireEvent.click(screen.getByRole('button',{name:'Studio settings'}));
  expect(screen.getByRole('region',{name:'Studio settings'})).toBeTruthy();
  expect(document.querySelector('dialog')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Return to workspace'}));
  expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Model Manager'}));
  fireEvent.click(screen.getByRole('button',{name:'Settings',exact:true}));
  expect(screen.getByRole('region',{name:'Studio settings'})).toBeTruthy();
  expect(document.querySelector('dialog')).toBeNull();
  expect(screen.getByRole('checkbox',{name:'AI model and media permissions'}).checked).toBe(false);
  expect(screen.getByRole('button',{name:'Studio settings'}).getAttribute('aria-current')).toBe('page');
  fireEvent.click(screen.getByRole('button',{name:'Return to workspace'}));
  expect(screen.getByRole('button',{name:'Model Manager'}).getAttribute('aria-current')).toBe('page');
  expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
 });
});

it('shows one current subtitle and suppresses pathological repetition',()=>{
 expect(activeCaption([{start:0,end:2,khmer:'សួស្តី\nអ្នក'}],1)).toBe('សួស្តី អ្នក');
 expect(activeCaption([{start:0,end:2,khmer:'ច '.repeat(100)}],1)).toBe('');
 expect(activeCaption([{start:0,end:1,khmer:'first'},{start:1,end:2,khmer:'second'}],1)).toBe('second');
});
it('filters and highlights timing issues and retries',()=>{
 const retry=vi.fn();
 render(<SubtitleTable rows={[{id:'a',start:0,end:1,khmer:'a'},{id:'b',start:1,end:2,khmer:'b',timing_warning:'Too long'}]} voices={{}} onRetry={retry}/>);
 expect(document.getElementById('dialogue-b')).not.toBeNull();
 fireEvent.click(screen.getByText('Show flagged lines only'));
 expect(document.getElementById('dialogue-a')).toBeNull();
 fireEvent.click(screen.getByText('Save & retry timing'));
 expect(retry).toHaveBeenCalledOnce();
});
it('persists preview controls', async()=>{
 render(<App/>);
 await screen.findByText('Backend connected');
 fireEvent.click(screen.getByRole('button',{name:'Studio settings'}));
 fireEvent.click(screen.getByLabelText('Show subtitles'));
 expect(JSON.parse(localStorage.getItem('smp-preview')).subtitles).toBe(false);
});

it('defaults completed episodes to the rendered output and allows original playback',async()=>{
 const original=request.getMockImplementation();
 request.mockImplementation(async path=>{
  if(path==='/batch/jobs')return [{id:'j',source_path:'source.mp4',output_path:'dubbed.mp4',status:'completed',progress:1}];
  if(path==='/subtitles/j'||path==='/subtitles/j/rendered')return [];
  return original(path);
 });
 window.studio.invoke.mockImplementation(async action=>action==='get-backend'?{baseUrl:'http://127.0.0.1:8765',token:'test'}:null);
 render(<App/>);
 await screen.findByText('Backend connected');
 fireEvent.click(screen.getByRole('button',{name:'Open'}));
 await waitFor(()=>expect(document.querySelector('video')?.src).toContain('kind=rendered'));
 expect(screen.getByRole('button',{name:'Khmer dubbed'}).getAttribute('aria-pressed')).toBe('true');
 fireEvent.click(screen.getByRole('button',{name:'Original',exact:true}));
 await waitFor(()=>expect(document.querySelector('video')?.src).toContain('kind=source'));
});

it('offers automatic casting and preserves visible manual voice labels',()=>{
 const detect=vi.fn(), edit=vi.fn();
 const rows=[{id:'a',start:0,end:1,khmer:'a',speaker:'Auto speaker 01',voice:'boy',cast_origin:'auto',cast_confidence:'low'},
 {id:'b',start:1,end:2,khmer:'b',speaker:'Mother',voice:'mother',cast_origin:'manual'}];
 const voices={boy:{id:'09',khmer:'ក្មេងប្រុស',label:'Young boy'},mother:{id:'06',khmer:'ម្តាយ',label:'Mother'}};
 const {rerender}=render(<SubtitleTable rows={rows} voices={voices} onDetect={detect} onEdit={edit}/>);
 expect(screen.getByText('1 automatic lines · 1 need voice review')).toBeTruthy();
 expect(screen.getByText('Review voice')).toBeTruthy();
 expect(screen.getByText('Group 01')).toBeTruthy();
 expect(screen.getByText('Manual voice')).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Detect & assign voices'}));
 expect(detect).toHaveBeenCalledOnce();
 fireEvent.change(screen.getByLabelText('Voice line 1'),{target:{value:'mother'}});
 expect(edit).toHaveBeenCalledWith('a',{voice:'mother'});
 rerender(<SubtitleTable rows={rows} voices={voices} onDetect={detect} busy/>);
 expect(screen.getByRole('button',{name:'Detect & assign voices'}).disabled).toBe(true);
});

it('uses the same brand image in the startup splash and studio header',async()=>{
 const initial=request.getMockImplementation();
 let release;
 const gate=new Promise(resolve=>{release=resolve});
 request.mockImplementation(async path=>{await gate;return initial(path)});
 render(<App/>);
 const splash=document.querySelector('[data-brand="splash"]');
 const studio=document.querySelector('[data-brand="studio"]');
 expect(splash).not.toBeNull();
 expect(studio).not.toBeNull();
 expect(splash.getAttribute('src')).toBe(studio.getAttribute('src'));
 release();
 await screen.findByText('Backend connected');
 expect(document.querySelector('[data-brand="splash"]')).toBeNull();
 expect(document.querySelector('[data-brand="studio"]')).not.toBeNull();
});

it('shows translation-specific retry and retains retry after saved warnings clear',()=>{
 const retry=vi.fn(),row={id:'a',start:0,end:2,khmer:'នាង',chinese:'小姐'};
 const {rerender}=render(<SubtitleTable rows={[{...row,timing_warning:'Chinese dialogue has no Khmer letters'}]} voices={{}} onRetry={retry} reviewReady/>);
 fireEvent.click(screen.getByText('Save & retry translation'));
 expect(retry).toHaveBeenCalledOnce();
 fireEvent.click(screen.getByText('Show flagged lines only'));
 rerender(<SubtitleTable rows={[row]} voices={{}} onRetry={retry} reviewReady/>);
 expect(screen.getByText('Translation warnings cleared — ready to retry')).toBeTruthy();
 expect(document.getElementById('dialogue-a')).not.toBeNull();
 fireEvent.click(screen.getByText('Retry processing'));
 expect(retry).toHaveBeenCalledTimes(2);
 rerender(<SubtitleTable rows={[row]} voices={{}} onRetry={retry} reviewReady reviewMode/>);
 expect(screen.getByText('Save, approve & retry')).toBeTruthy();
});

it('provides guarded runtime setup on both platforms',async()=>{
 const {runtimeSetup}=await import('../services/runtime-setup.mjs');
 const mac=runtimeSetup('Darwin');
 expect(mac).toContain('command -v python3.11');
 expect(mac).toContain('command -v python3.12');
 expect(mac).toContain('&&');
 expect(mac).toContain('Install Python 3.11 from python.org');
 const windows=runtimeSetup('Windows');
 expect(windows).toContain('Get-Command py');
 expect(windows).toContain('$LASTEXITCODE -ne 0');
});

it('shows cast labels instead of internal automatic speaker identifiers',()=>{
 const voices={mother:{id:'06',label:'Mother',khmer:'ម្តាយ'},female:{id:'02',label:'Lead female',khmer:'តួឯកស្រី'}};
 const rows=[{id:'a',start:0,end:1,khmer:'សួស្តី',chinese:'你好',speaker:'Auto d0afaa6e · Speaker 01',voice:'mother',cast_origin:'auto'},
 {id:'b',start:1,end:2,khmer:'សួស្តី',chinese:'你好',speaker:'Mei',voice:'female',cast_origin:'manual'}];
 const edit=vi.fn();
 render(<SubtitleTable rows={rows} voices={voices} onEdit={edit}/>);
 const names=screen.getAllByRole('textbox',{name:'Character name'});
 expect(names[0].value).toBe('Mother');
 expect(names[1].value).toBe('Mei');
 fireEvent.change(names[0],{target:{value:'Madam Chen'}});
 expect(edit).toHaveBeenCalledWith('a',{speaker:'Madam Chen'});
});


it('locks the matching displayed character group with the selected preset',async()=>{
 request.mockImplementation(async ()=>[]);
 const lock=vi.fn(async()=>{});
 const voices={male:{id:'03',label:'Lead male',khmer:'ប្រុស'},female:{id:'02',label:'Lead female',khmer:'ស្រី'}};
 const rows=[{speaker:'Auto abcd · Speaker 07',voice:'male'},{speaker:'Auto abcd · Speaker 07',voice:'female'}];
 render(<CastRenderPanel job={{id:'j',project_id:'p',status:'pending'}} rows={rows} voices={voices} onLockCharacter={lock} onError={vi.fn()} onWatermark={vi.fn()}/>);
 expect(screen.getByRole('option',{name:'Group 07 · Lead male · 2 lines'})).toBeTruthy();
 fireEvent.change(screen.getByLabelText('Lock character voice'),{target:{value:rows[0].speaker}});
 fireEvent.change(screen.getAllByPlaceholderText('Character name')[0],{target:{value:'Mr A'}});
 fireEvent.click(screen.getByRole('button',{name:'Lock voice for all group lines'}));
 await waitFor(()=>expect(lock).toHaveBeenCalledWith({speaker:rows[0].speaker,name:'Mr A',voice:'male'}));
});

it('restores explicitly saved permissions after relaunch or renderer storage reset',async()=>{
 let saved=null;
 const original=request.getMockImplementation();
 request.mockImplementation(async(path,options)=>{
  if(path==='/preferences/permissions'){
   if(options?.method==='PUT')saved=JSON.parse(options.body).accepted;
   return {accepted:saved};
  }
  return original(path,options);
 });
 const first=render(<App/>);
 await screen.findByText('Backend connected');
 fireEvent.click(screen.getByRole('button',{name:'Studio settings'}));
 fireEvent.click(screen.getByRole('checkbox',{name:'AI model and media permissions'}));
 await waitFor(()=>expect(saved).toBe(true));
 expect(localStorage.getItem('smp-ai-media-permissions-v1')).toBe('true');
 first.unmount();
 localStorage.clear();
 render(<App/>);
 await screen.findByText('Backend connected');
 expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
 fireEvent.click(screen.getByRole('button',{name:'Studio settings'}));
 await waitFor(()=>expect(screen.getByRole('checkbox',{name:'AI model and media permissions'}).checked).toBe(true));
 fireEvent.click(screen.getByRole('checkbox',{name:'AI model and media permissions'}));
 await waitFor(()=>expect(saved).toBe(false));
 expect(localStorage.getItem('smp-ai-media-permissions-v1')).toBe('false');
});

it('previews selected delivery style without opening settings and applies it to the episode',async()=>{
 request.mockImplementation(async(path)=>path==='/projects/p/cast'?[]:path==='/voices/preview/start'?{id:'test'}:path==='/voices/preview/status/test'?{status:'completed',audio:'data:audio/wav;base64,ABCD',engine:'voxcpm'}:{});
 const onSettings=vi.fn(),onRefresh=vi.fn(async()=>{});
 render(<CastRenderPanel job={{id:'j',project_id:'p',status:'pending',tts_engine:'voxcpm'}} voices={{female:{id:'02',label:'Lead female',khmer:'ស្រី'}}} consent onSettings={onSettings} onRefresh={onRefresh} onError={vi.fn()} onWatermark={vi.fn()}/>);
 fireEvent.change(screen.getByLabelText('Voice delivery style'),{target:{value:'movie'}});
 fireEvent.click(screen.getByRole('button',{name:'Apply delivery style to episode'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/jobs/j/voice-style',{method:'PATCH',body:JSON.stringify({voice_style:'movie'})}));
 fireEvent.click(screen.getByRole('button',{name:'Preview voice'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/voices/preview/start',expect.objectContaining({body:expect.stringContaining('"voice_style":"movie"')})));
 expect(onSettings).not.toHaveBeenCalled();
});

it('repairs consent stored locally by the older broken desktop bridge',async()=>{
 localStorage.setItem('smp-ai-media-permissions-v1','true');
 let saved=null;
 const original=request.getMockImplementation();
 request.mockImplementation(async(path,options)=>{
  if(path==='/preferences/permissions'){
   if(options?.method==='PUT')saved=JSON.parse(options.body).accepted;
   return {accepted:saved};
  }
  return original(path,options);
 });
 render(<App/>);
 await screen.findByText('Backend connected');
 await waitFor(()=>expect(saved).toBe(true));
 expect(screen.queryByRole('region',{name:'Studio settings'})).toBeNull();
});

it('clearly distinguishes detected Full from optional missing Lite runtime',async()=>{
 const {default:ModelManager}=await import('./ModelManager.jsx');
 const onSetupRuntime=vi.fn();
 render(<ModelManager models={[{id:'voxcpm',label:'VoxCPM2 Full',installed:true},{id:'gguf',label:'VoxCPM2 Lite Q8',installed:true}]} runtimes={{voxcpm:{runtime_present:true},gguf:{runtime_present:false}}} ai={{tts_engine:'voxcpm'}} consent queue={{}} onDownload={vi.fn()} onSetupRuntime={onSetupRuntime}/>);
 expect(screen.getByText('Full runtime: Detected — verify with voice preview')).toBeTruthy();
 expect(screen.getByText('Lite Q8 runtime: Not installed')).toBeTruthy();
 expect(screen.getByText(/this does not affect Full/)).toBeTruthy();
 fireEvent.click(screen.getByRole('button',{name:'Set up Lite Q8 runtime'}));
 expect(onSetupRuntime).toHaveBeenCalledWith('gguf');
});


it('saves the smaller mobile export preset with 128 kbps audio',async()=>{
 const onRefresh=vi.fn(async()=>{});
 request.mockImplementation(async path=>path==='/projects/p/cast'?[]:{});
 render(<CastRenderPanel job={{id:'j',project_id:'p',status:'pending'}} voices={{}} onRefresh={onRefresh} onError={vi.fn()} onWatermark={vi.fn()}/>);
 fireEvent.change(screen.getByLabelText('Video quality'),{target:{value:'mobile'}});
 expect(screen.getByLabelText('Audio bitrate').value).toBe('128');
 fireEvent.click(screen.getByRole('button',{name:'Save render settings'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/jobs/j/settings',expect.objectContaining({body:expect.stringContaining('"export_quality":"mobile"')})));
 expect(JSON.parse(request.mock.calls.find(([path])=>path==='/jobs/j/settings')[1].body).audio_bitrate).toBe(128);
});
