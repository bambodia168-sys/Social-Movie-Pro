let backend = null;
export async function request(endpoint, options = {}) {
  if (!backend) {
    if (!window.studio) throw new Error('Electron bridge unavailable; launch with npm run dev');
    backend = await window.studio.invoke('get-backend');
  }
  const response = await fetch(backend.baseUrl + endpoint, {
    ...options,
    headers: { Authorization: 'Bearer ' + backend.token, 'Content-Type': 'application/json', ...options.headers },
  });
  if (!response.ok) {
    const body=await response.text();
    let message=body;
    try { const payload=JSON.parse(body); if(typeof payload.detail==='string')message=payload.detail; } catch {}
    throw new Error(message.slice(0, 500));
  }
  return response.json();
}
