export function activeCaption(rows,time,language='khmer'){
 const active=rows.filter(s=>s.start<=time&&time<s.end).sort((a,b)=>b.start-a.start)[0];
 const text=String(active?.[language]||'').replace(/\s+/gu,' ').trim();
 const compact=text.replace(/\s+/gu,'');
 // Avoid filling the preview with broken model output; retain the editable source.
 if(compact.length>=24 && /(.{1,24})\1{7,}/u.test(compact)) return '';
 return text;
}
