import React from 'react';
import {request} from '../services/api.js';
const stamp=n=>Math.floor(n/60)+':'+String(Math.floor(n%60)).padStart(2,'0');
export default function Timeline({job,rows,time,onSeek,t=x=>x}){
 const [data,setData]=React.useState(null),[error,setError]=React.useState('');
 React.useEffect(()=>{let ignore=false;setData(null);setError('');if(job)request('/jobs/'+job.id+'/waveform').then(d=>{if(!ignore)setData(d)}).catch(e=>{if(!ignore)setError(e.message)});return()=>{ignore=true}},[job?.id]);
 if(!job)return null;
 const duration=data?.duration||0;
 return <section className="panel"><div className="flex justify-between"><h2 className="font-bold">{t('Editing timeline')}</h2><span className="text-xs text-slate-400">{stamp(time)} / {stamp(duration)}</span></div>
 {error?<p className="text-red-300 text-sm">{error}</p>:!data?<p className="text-slate-400 text-sm mt-3">{t('Decoding source waveform…')}</p>:<><input aria-label={t('Timeline position')} type="range" className="w-full accent-indigo-400 mt-3" min="0" max={duration} step=".01" value={Math.min(time,duration)} onChange={e=>onSeek(+e.target.value)}/>
 <div className="flex justify-between text-xs text-slate-400">{[0,.25,.5,.75,1].map(x=><span key={x}>{stamp(x*duration)}</span>)}</div>
 <div className="timeline-track" onClick={e=>{const box=e.currentTarget.getBoundingClientRect();onSeek((e.clientX-box.left)/box.width*duration)}}><div className="wave-bars">{data.peaks.map((v,i)=><i key={i} style={{height:Math.max(2,v*100)+'%'}}/>)}</div><div className="timeline-playhead" style={{left:Math.min(100,time/duration*100)+'%'}}/></div>
 <div className="dialogue-track">{rows.map((row,i)=><button key={row.id} className="clip" title={row.khmer||row.chinese} onClick={()=>onSeek(row.start)} style={{left:Math.min(100,row.start/duration*100)+'%',width:Math.min((row.end-row.start)/duration*100,100-row.start/duration*100)+'%',background:i%2?'#455d96':'#5147aa'}}>{i+1}</button>)}</div>
 <p className="text-xs text-slate-400 mt-2">{t('Source audio · Click dialogue to seek · Edit timings in the dialogue table')}</p></>}
 </section>
}
