import React from 'react';
const call=(action,payload)=>window.studio.invoke('bambodia-'+action,payload);
export default function BambodiaLicense({t,onStatus}){
  const [status,setStatus]=React.useState(null),[key,setKey]=React.useState(''),[busy,setBusy]=React.useState(false),[error,setError]=React.useState('');
  const lock=React.useRef(false);
  const run=async(action,payload)=>{
    if(lock.current)return;
    lock.current=true;setBusy(true);setError('');
    try{const value=await call(action,payload);setStatus(value);onStatus?.(value)}
    catch(e){setError(e.message)}
    finally{lock.current=false;setBusy(false)}
  };
  React.useEffect(()=>{run('refresh')},[]);
  const activate=e=>{e.preventDefault();const value=key.trim();setKey('');run('activate',value)};
  const configured=status&&status.state!=='not-configured';
  return <section className="panel space-y-4">
    <h1 className="text-xl font-bold">{t('License & updates')}</h1>
    <p className="text-slate-400">{t('Current studio features remain available. A Bambodia license is needed for protected updates.')}</p>
    <div role="status" className="bg-slate-900 rounded-xl p-4">
      <p className="font-semibold">{status?.version?'Social Movie Pro '+status.version:'Social Movie Pro'}</p>
      <p className="text-sm mt-2">{t(status?.message||'Checking license status…')}</p>
    </div>
    {error&&<p role="alert" className="text-red-300">{error}</p>}
    {configured&&<><form onSubmit={activate} className="flex flex-wrap gap-2 items-end">
      <label className="flex-1 min-w-48">{t('Bambodia license key')}<input className="field w-full mt-1" value={key} onChange={e=>setKey(e.target.value)} type="password" autoComplete="off" placeholder="BAM-…" maxLength={52} required/></label>
      <button disabled={busy||!key} className="action" type="submit">{t('Activate license')}</button>
    </form>
    <div className="flex gap-2"><button className="secondary" disabled={busy} onClick={()=>run('refresh')}>{t('Check license and updates')}</button><button className="secondary" disabled={busy} onClick={()=>run('deactivate')}>{t('Deactivate license')}</button></div></>}
    {status?.latest&&<div className="bg-slate-900 rounded-xl p-4 space-y-3">
      <h2 className="font-semibold">{t('Update available')}: {status.latest.version}</h2>
      <p>{status.latest.target} · {(status.latest.size_bytes/1048576).toFixed(1)} MiB</p>
      <p className="whitespace-pre-wrap break-words">{status.latest.release_notes}</p>
      <button className="action" disabled={busy||status.state!=='active'} onClick={()=>run('download')}>{t('Download verified ZIP')}</button>
      <p className="text-sm text-slate-400">{t('Automatic installation is disabled. Only install a publisher-signed, approved release; checksum verification is not a publisher signature.')}</p>
    </div>}
  </section>
}
