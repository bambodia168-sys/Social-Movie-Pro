// @vitest-environment jsdom
import React from 'react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import App from '../App.jsx';
import {request} from '../services/api.js';

vi.mock('../services/api.js',()=>({request:vi.fn(async path=>({
 '/batch/jobs':[], '/batch/status':{running:false,paused:false}, '/voices':{}, '/models':[],
 '/projects':[], '/system':null
}[path]))}));

beforeEach(()=>{
 localStorage.clear();
 HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','')};
 HTMLDialogElement.prototype.close=function(){this.removeAttribute('open')};
 window.studio={invoke:vi.fn(async action=>action==='get-backend'?{defaultOutputFolder:'/output'}:null)};
});
afterEach(()=>{cleanup();vi.restoreAllMocks()});

describe('studio settings',()=>{
 it('disables queue controls during a standalone active job',async()=>{
  const original=request.getMockImplementation();
  request.mockImplementation(async path=>path==='/batch/status'?{running:false,busy:true,active_jobs:['j']}:path==='/batch/jobs'?[{id:'j',source_path:'episode.mp4',status:'failed',progress:.59}]:original(path));
  try {
   render(<App/>);
   await screen.findByText('Backend connected');
   expect(screen.getByRole('button',{name:'Start queue'}).disabled).toBe(true);
   expect(screen.getByRole('button',{name:'Retry',exact:true}).disabled).toBe(true);
   expect(screen.getByRole('button',{name:'Resume',exact:true}).disabled).toBe(true);
  } finally {request.mockImplementation(original)}
 });
 it('keeps settings closed, opens from import without consent, then closes and permits the file picker',async()=>{
  render(<App/>);
  await screen.findByText('Backend connected');
  const dialog=document.querySelector('dialog');
  expect(dialog.open).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Import video'}));
  expect(dialog.open).toBe(true);
  expect(window.studio.invoke).not.toHaveBeenCalledWith('select-video');
  fireEvent.change(screen.getByLabelText('Processing mode'),{target:{value:'auto'}});
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(screen.getByRole('button',{name:'Done'}));
  expect(dialog.open).toBe(false);
  expect(localStorage.getItem('smp-mode')).toBe('auto');
  fireEvent.click(screen.getByRole('button',{name:'Import video'}));
  await waitFor(()=>expect(window.studio.invoke).toHaveBeenCalledWith('select-video'));
 });
 it('opens from settings and model permissions, then dismisses without changing consent',async()=>{
  render(<App/>);
  await screen.findByText('Backend connected');
  const dialog=document.querySelector('dialog');
  fireEvent.click(screen.getByRole('button',{name:'Studio settings'}));
  expect(dialog.open).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Close settings'}));
  expect(dialog.open).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Model Manager'}));
  fireEvent.click(screen.getByRole('button',{name:'Settings',exact:true}));
  expect(dialog.open).toBe(true);
  expect(screen.getByRole('checkbox').checked).toBe(false);
 });
});
