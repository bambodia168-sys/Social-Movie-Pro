// Import uses one source dialog. Destination is a separate optional preference.
export async function importMediaRequest({invoke,post,folderMode,mode,consent,outputFolder}) {
  if (!consent) throw Error('Acknowledge the model and TTS disclosure first.');
  const selection=await invoke(folderMode?'select-folder':'select-video');
  if (!selection || (Array.isArray(selection)&&!selection.length)) return null;
  const files=folderMode?null:(Array.isArray(selection)?selection:[selection]);
  const source=folderMode?selection:files[0];
  const name=source.split(/[\\/]/).filter(Boolean).at(-1)?.slice(0,150)||'Dubbing project';
  const result=await post('/batch/import',{
    name:files?.length>1?('Video selection — '+name).slice(0,150):name,
    ...(folderMode?{folder:source}:{files}),
    ...(outputFolder?{output_folder:outputFolder}:{}),mode,consent
  });
  return {...result,openInStudio:!folderMode&&result.count===1?result.job_ids?.[0]||null:null};
}
