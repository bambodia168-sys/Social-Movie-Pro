import React from 'react';
export default function VideoPreview({video, subtitles=[]}) {
  const [time,setTime]=React.useState(0);
  const active = subtitles.find(s => s.start <= time && s.end >= time);
  return <section className="panel"><h2 className="font-bold mb-3">Video Preview · មើលវីដេអូ</h2>
    <div className="relative flex justify-center bg-black rounded-xl overflow-hidden min-h-64 items-center">
      {video ? <video controls className="max-h-96 max-w-full" src={video} onTimeUpdate={e=>setTime(e.currentTarget.currentTime)}/> : <p className="text-slate-400 px-8 text-center">Import a video or folder to begin your dubbing project.</p>}
      {active && <div className="absolute bottom-14 left-4 right-4 text-center pointer-events-none"><span className="bg-black/70 rounded px-3 py-2 text-lg">{active.khmer}</span></div>}
    </div><p className="text-sm text-slate-400 mt-3">9:16 · 16:9 · Khmer subtitle overlay</p></section>;
}
