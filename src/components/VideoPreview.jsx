import React from 'react';
import {activeCaption} from '../services/subtitle-display.js';
export default function VideoPreview({video,subtitles=[],time,onTime,seek,watermark,preferences={},t=x=>x}) {
 const ref=React.useRef(null);
 React.useEffect(()=>{if(ref.current&&seek&&Number.isFinite(seek.time))ref.current.currentTime=seek.time},[seek]);
 const caption=preferences.subtitles===false?'':activeCaption(subtitles,time,preferences.subtitleLanguage||'khmer');
 return <section className="panel"><h2 className="font-bold mb-3">{t('Video Preview')}</h2>
 <div className="relative flex justify-center bg-black rounded-xl overflow-hidden min-h-64 items-center">
 {video?<div className="relative inline-block max-w-full"><video ref={ref} controls className="block max-h-96 max-w-full" src={video} onTimeUpdate={e=>onTime(e.currentTarget.currentTime)}/>
 {preferences.watermark!==false&&watermark?.preview&&<img alt="" className="absolute pointer-events-none" src={watermark.preview} style={{left:(watermark.wm_x??.95)*100+'%',top:(watermark.wm_y??.05)*100+'%',width:(watermark.wm_scale??.15)*100+'%',opacity:watermark.wm_opacity??1,transform:'translate('+(-(watermark.wm_x??.95)*100)+'%,'+(-(watermark.wm_y??.05)*100)+'%)'}}/>}
 {caption&&<div className="preview-caption" title={caption}><span style={{fontSize:preferences.subtitleSize||16}}>{caption}</span></div>}</div>:<p className="text-slate-400 px-8 text-center">{t('Import a video or folder to begin your dubbing project.')}</p>}
 </div><p className="text-sm text-slate-400 mt-3">9:16 · 16:9</p></section>
}
