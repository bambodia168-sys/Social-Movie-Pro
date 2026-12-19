import test from 'node:test';
import assert from 'node:assert/strict';
import {importMediaRequest} from '../src/services/import-media.mjs';
const options={mode:'review',consent:true,outputFolder:'C:\\Users\\tester\\Videos\\Social Movie Pro'};
test('single video uses only a file dialog and opens studio',async()=>{
 const calls=[];
 const result=await importMediaRequest({...options,folderMode:false,invoke:async action=>{calls.push(action);return ['C:\\剧集\\001.mp4']},post:async(url,body)=>{assert.equal(url,'/batch/import');assert.deepEqual(body.files,['C:\\剧集\\001.mp4']);assert.equal(body.output_folder,options.outputFolder);return {count:1,job_ids:['one']}}});
 assert.deepEqual(calls,['select-video']);assert.equal(result.openInStudio,'one');
});
test('folder uses only folder selector; no output choice required',async()=>{
 const calls=[];
 const result=await importMediaRequest({...options,outputFolder:null,folderMode:true,invoke:async action=>{calls.push(action);return 'C:\\剧集'},post:async(url,body)=>{assert.equal(body.folder,'C:\\剧集');assert.equal(body.output_folder,undefined);return {count:200,job_ids:[]}}});
 assert.deepEqual(calls,['select-folder']);assert.equal(result.openInStudio,null);
});
test('multiple files are sent together; cancelled dialog submits nothing',async()=>{
 const result=await importMediaRequest({...options,folderMode:false,invoke:async()=>['a.mp4','b.mp4'],post:async(_,body)=>{assert.equal(body.files.length,2);return {count:2,job_ids:[]}}});
 assert.equal(result.openInStudio,null);
 assert.equal(await importMediaRequest({...options,folderMode:false,invoke:async()=>null,post:()=>assert.fail('cancel must not import')}),null);
});

test('permission acknowledgement is not necessary for local selection and import',async()=>{
 for(const folderMode of [false,true]){
  const result=await importMediaRequest({...options,consent:false,folderMode,invoke:async action=>{assert.equal(action,folderMode?'select-folder':'select-video');return folderMode?'/clips':['/clips/1.mp4']},post:async(_,body)=>{assert.equal(body.consent,false);return {count:1,job_ids:['one']}}});
  assert.equal(result.count,1);
 }
});
