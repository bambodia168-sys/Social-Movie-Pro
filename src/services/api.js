let backend = null;
const sleep = ms => new Promise(resolve => setTimeout(resolve,ms));
export async function request(endpoint, options = {}) {
  const safe = !options.method || options.method === 'GET';
  for(let attempt=0;attempt<(safe?2:1);attempt++){
    let response;
    try {
      if (!backend) {
        if (!window.studio) throw new Error('Electron bridge unavailable; launch with npm run dev');
        backend = await window.studio.invoke('get-backend');
      }
      const result=await window.studio.invoke('api-request',{endpoint,method:options.method||'GET',body:options.body});
      response={status:result.status,ok:result.status>=200&&result.status<300,text:async()=>result.body,json:async()=>JSON.parse(result.body)};
    } catch(error) {
      backend=null;
      if(safe && !attempt && !options.signal?.aborted){await sleep(350);continue}
      throw new Error(`Cannot reach the local engine (${endpoint}). ${safe?'Refresh and retry.':'Check the episode status before retrying; the request may have reached the engine.'}`);
    }
    if(response.status===401 && safe && !attempt){backend=null;continue}
    if (!response.ok) {
      const body=await response.text();
      let message=body;
      try { const payload=JSON.parse(body); if(typeof payload.detail==='string')message=payload.detail; } catch {}
      throw new Error(message.slice(0,500)||`Request failed (${response.status})`);
    }
    return response.json();
  }
}
