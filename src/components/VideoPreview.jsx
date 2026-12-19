import React from 'react';
import Plyr from 'plyr';
import 'plyr/dist/plyr.css';
import sprite from '../../node_modules/plyr/dist/plyr.svg?raw';
import {activeCaption} from '../services/subtitle-display.js';

export default function VideoPreview({video,kind='source',completed=false,outputPath,onKind,subtitles=[],time,onTime,seek,watermark,preferences={},t=x=>x}) {
 const host=React.useRef(null),media=React.useRef(null),onTimeRef=React.useRef(onTime);
 onTimeRef.current=onTime;
 const [failure,setFailure]=React.useState(false);
 React.useEffect(()=>{
  setFailure(false);
  if(!video||!host.current)return;
  const container=host.current;
  const element=document.createElement('video');
  element.controls=true; element.playsInline=true; element.preload='metadata';element.src=video;
  container.appendChild(element);media.current=element;
  const update=()=>onTimeRef.current?.(element.currentTime);
  const fail=()=>setFailure(true);
  const hideTracks=()=>{for(const track of Array.from(element.textTracks||[]))track.mode='disabled'};
  element.addEventListener('timeupdate',update);element.addEventListener('error',fail);element.addEventListener('loadedmetadata',hideTracks);
  let player;
  try {
    player=new Plyr(element,{iconUrl:'',loadSprite:false,captions:{active:false},keyboard:{focused:true,global:false},tooltips:{controls:true,seek:true},fullscreen:{enabled:true,fallback:true,iosNative:false,container:'.preview-stage'},controls:['play-large','play','rewind','fast-forward','progress','current-time','duration','mute','volume','settings','fullscreen'],settings:['speed'],seekTime:5,storage:{enabled:false}});
  }catch{element.controls=true}
  return()=>{element.removeEventListener('timeupdate',update);element.removeEventListener('error',fail);element.removeEventListener('loadedmetadata',hideTracks);try{player?.destroy()}finally{container.replaceChildren();media.current=null}};
 },[video]);
 React.useEffect(()=>{if(media.current&&seek&&Number.isFinite(seek.time))media.current.currentTime=seek.time},[seek,video]);
 const caption=preferences.subtitles===false?'':activeCaption(subtitles,time,kind==='rendered'?'khmer':preferences.subtitleLanguage||'khmer');
 return <section className="panel studio-preview">
 <div className="flex justify-between items-center gap-2 mb-3"><h2 className="font-bold">{t('Video Preview')}</h2>{video&&<span className={'preview-status '+(kind==='rendered'?'dubbed':'')}>{t(kind==='rendered'?'Dubbed output':'Original source')}</span>}</div>
 {completed&&<div className="preview-switch" role="group" aria-label={t('Preview audio source')}><button aria-pressed={kind==='source'} onClick={()=>onKind('source')}>{t('Original')}</button><button aria-pressed={kind==='rendered'} onClick={()=>onKind('rendered')}>{t('Khmer dubbed')}</button></div>}
 <div className="preview-stage">
 {video?<><div hidden aria-hidden="true" dangerouslySetInnerHTML={{__html:sprite}}/><div ref={host} className="preview-media"/>
 {kind==='source'&&preferences.watermark!==false&&watermark?.preview&&<img alt="" className="absolute pointer-events-none" src={watermark.preview} style={{left:(watermark.wm_x??.95)*100+'%',top:(watermark.wm_y??.05)*100+'%',width:(watermark.wm_scale??.15)*100+'%',opacity:watermark.wm_opacity??1,transform:'translate('+(-(watermark.wm_x??.95)*100)+'%,'+(-(watermark.wm_y??.05)*100)+'%)'}}/>}
 {caption&&<div className="preview-caption" title={caption}><span style={{fontSize:preferences.subtitleSize||16}}>{caption}</span></div>}
 {failure&&<div role="alert" className="preview-failure">{t(kind==='rendered'?'Cannot play dubbed output. Check the exported file below.':'Cannot play original video.')}</div>}</>:<p className="text-slate-400 px-8 text-center">{t('Import a video or folder to begin your dubbing project.')}</p>}
 </div>
 {video&&<p className="text-xs text-slate-400 mt-3">{t(kind==='rendered'?'Playing exported audio. Original burned-in subtitles may remain visible.':'Playing original audio with editable subtitles.')}</p>}
 {completed&&outputPath&&<div className="preview-output mt-3"><div className="flex items-center justify-between gap-2"><span>{t('Exported file')}</span><button className="secondary text-xs" onClick={()=>navigator.clipboard.writeText(outputPath).catch(()=>{})}>{t('Copy path')}</button></div><p className="break-all text-xs mt-2 text-slate-400" title={outputPath}>{outputPath}</p></div>}
 </section>
}
