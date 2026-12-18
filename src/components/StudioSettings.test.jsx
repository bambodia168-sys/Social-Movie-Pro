// @vitest-environment jsdom
import React from 'react';
import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import App from '../App.jsx';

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
afterEach(cleanup);

describe('studio settings',()=>{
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
