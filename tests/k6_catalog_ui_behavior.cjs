'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const root = path.join(__dirname, '..', 'tools', 'k6_store_templates', 'static');
const tick = async () => { for (let i=0; i<60; i++) await Promise.resolve(); };
function cls(){ const names = new Set(); return {add(n){names.add(n)},remove(n){names.delete(n)},toggle(n,b){if(b)names.add(n);else names.delete(n)},contains(n){return names.has(n)}}; }
function el(id, data={}) { return {id, dataset:data, textContent:'',hidden:false, disabled:false,
    classList:cls(), value:'', src:'', onclick:null, onchange:null, onsubmit:null}; }
async function testActivity() {
  const elements = new Map(['radio-activity','radio-activity-title','radio-activity-detail','radio-activity-wait'].map(id => [id, el(id)]));
  const handlers = {}, frames=[], timers=[];let submits=0;
  const document={getElementById:id=>elements.get(id),documentElement:el('root'),
    addEventListener:(name,fn)=>handlers[name]=fn,
    createElement: tag => el(tag)};
  const window={addEventListener:(name,fn)=>handlers[name]=fn};
  const ctx={document,window,HTMLFormElement:function(){},
    requestAnimationFrame:fn=>frames.push(fn), setTimeout:(fn,ms)=>{timers.push([fn,ms]);return timers.length;},
    clearTimeout:()=>{}};
  ctx.HTMLFormElement.prototype.submit=function(){submits++;};
  vm.runInNewContext(fs.readFileSync(path.join(root,'radio-activity.js'),'utf8'),ctx);
  const form={matches:s=>s==='form[data-radio-task]', dataset:{radioTask:'Reading radio library…'},
    appended:[], appendChild(c){this.appended.push(c)}};
  const event=(prevented=false)=>({defaultPrevented:prevented,target:form,
    submitter:{name:'action',value:'selected'}, preventDefault(){this.defaultPrevented=true;}});
  handlers['submit'](event(true));
  assert.equal(elements.get('radio-activity').hidden,false); // default from element; no activity yet
  assert.equal(submits,0);
  const yes=event();handlers['submit'](yes);
  assert.equal(yes.defaultPrevented,true);
  assert.equal(elements.get('radio-activity-title').textContent,'Reading radio library…');
  assert.equal(form.appended[0].name,'action');assert.equal(form.appended[0].value,'selected');
  assert.equal(submits,0);
  frames.shift()();frames.shift()();
  assert.equal(submits,1);
  const duplicate=event();handlers['submit'](duplicate);assert.equal(duplicate.defaultPrevented,true);
  timers.find((t)=>t[1]===180)[0](); assert.equal(submits,1);
  handlers['pageshow']();assert.equal(elements.get('radio-activity').hidden,true);
}
async function testControl() {
  const names = ['control-app','control-message','rigctld-start','rigctld-stop','rigctld-port','rigctld-state',
   'rigctld-command','control-activity','control-spinner','control-activity-text','lcd-auto-interval','radio-lcd','lcd-placeholder',
   'lcd-last-updated','connection-state','radio-state','signal-state','battery-state','vfo-a','vfo-b','vfo-a-mode',
   'vfo-b-mode','vfo-feedback','radio-mode','radio-wide','tune-hz','capture-screen','refresh-status',
   'tune-form','mode-form','rigctld-form','long-press'];
  const els=new Map(names.map(id=>[id,el(id)]));
  els.get('control-app').dataset={token:'test-session-token',port:'/dev/test',allowed:'yes'};
  els.get('lcd-auto-interval').value='5000';els.get('rigctld-port').value='4533';
  const buttons=['MENU','DOWN','UP'].map(key=>el(key,{key}));
  const vfos=['0','1'].map(index=>el(index,{vfo:index}));
  const queries={
   '[data-key]':buttons,'[data-vfo]':vfos,
   '[data-key], [data-vfo], #capture-screen, #refresh-status, #tune-form button, #mode-form button':
       [...buttons,...vfos,els.get('capture-screen'),els.get('refresh-status')]
  };
  let visible=true;
  const handlers={},timers=new Map(),requests=[];
  let nextId=1, imgCount=0;
  const live={master:0,transmitting:false,sleeping:false,rssi_dbm:-105,battery_volts:7.54,
    vfos:[{hz:146520000,mode:'FM',wide:false,memory:false},{hz:433500000,mode:'FM',wide:false,memory:false}]};
  const document={getElementById:id=>els.get(id),
   querySelectorAll:sel=>queries[sel]||[],
   get activeElement(){return null},
   get hidden(){return !visible},
   addEventListener:(name,fn)=>handlers[name]=fn};
  const window={addEventListener:(name,fn)=>handlers[name]=fn};
  const URL={createObjectURL:()=>`blob:${++imgCount}`,revokeObjectURL:()=>{}};
  const fetch=async(route,opts)=>{
   requests.push(route);
   const args=JSON.parse(opts.body);
   assert.equal(args.token,'test-session-token');
   let data;
   if(route==='/control/rigctld/status')data={state:'stopped',listen_port:4533,listen_host:'127.0.0.1'};
   else if(route.endsWith('/screenshot'))data={size:1024};
   else if(route.endsWith('/status')||route.endsWith('/vfo')||route.endsWith('/tune')||route.endsWith('/mode'))data=live;
   else if(route.endsWith('/key'))data={queued:true,key:args.key,gesture:'short'};
   else throw Error('Unexpected '+route);
   return {ok:true,async json(){return data;},async blob(){return data;}};
  };
  const setTimeout=(fn,ms)=>{const id=nextId++;timers.set(id,{fn,ms});return id};
  const clearTimeout=id=>{timers.delete(id)};
  const ctx={document,window,URL,fetch,Date,Promise,setTimeout,clearTimeout};
  vm.runInNewContext(fs.readFileSync(path.join(root,'radio-control.js'),'utf8'),ctx);
  await tick();
  assert.deepEqual(requests.slice(0,3),['/control/rigctld/status','/control/api/status','/control/api/screenshot']);
  assert.equal(imgCount,1);
  assert.equal(els.get('radio-lcd').hidden,false);
  assert.equal([...timers.values()].filter(t=>t.ms===5000).length,1);
  // One scheduled tick produces exactly one LCD read and reschedules itself.
  const before=requests.length;
  const auto=[...timers.entries()].find(([,t])=>t.ms===5000);
  timers.delete(auto[0]);auto[1].fn();await tick();
  assert.equal(requests.length,before+1);
  assert.equal(requests.at(-1),'/control/api/screenshot');
  assert.equal([...timers.values()].filter(t=>t.ms===5000).length,1);
  // Button causes key, delayed screen refresh, then status. Nothing overlaps.
  buttons[0].onclick();await tick();
  assert.equal(requests.at(-1),'/control/api/key');
  assert.equal(buttons[0].disabled,true);
  assert.equal(els.get('control-activity').hidden,false);
  assert.equal(els.get('control-spinner').hidden,false);
  const delay=[...timers.entries()].find(([,t])=>t.ms===450);
  assert.ok(delay,'expected keyboard settle delay');
  timers.delete(delay[0]);delay[1].fn();await tick();
  assert.deepEqual(requests.slice(-2),['/control/api/screenshot','/control/api/status']);
  assert.equal(buttons[0].disabled,false);
  assert.equal(els.get('control-activity').hidden,false);
  assert.equal(els.get('control-spinner').hidden,true);
  // An exclusive IQ capture suspends timer polling and local UI gestures.
  const iqBefore=requests.length;
  handlers['flux-iq-session']({detail:{active:true}});
  assert.equal([...timers.values()].filter(t=>t.ms===5000).length,0);
  assert.equal(buttons[0].disabled,true);
  buttons[0].onclick();await tick();
  assert.equal(requests.length,iqBefore,'No radio gesture while IQ session owns the cable');
  handlers['flux-iq-session']({detail:{active:false}});
  assert.equal(buttons[0].disabled,false);
  assert.equal([...timers.values()].filter(t=>t.ms===5000).length,1);
  visible=false;handlers['visibilitychange']();
  assert.equal([...timers.values()].filter(t=>t.ms===5000).length,0);
  visible=true;handlers['visibilitychange']();await tick();
  assert.equal(requests.at(-1),'/control/api/screenshot');
  els.get('lcd-auto-interval').value='0';els.get('lcd-auto-interval').onchange();
  assert.equal([...timers.values()].filter(t=>t.ms===5000).length,0);
  const manualCount=requests.length;
  visible=false;handlers['visibilitychange']();visible=true;handlers['visibilitychange']();await tick();
  assert.equal(requests.length,manualCount,'Manual-only mode must not refresh on visibility');
  handlers['pagehide']();assert.equal([...timers.values()].filter(t=>t.ms===5000).length,0);
  handlers['pageshow']({persisted:true});await tick();
  assert.equal(requests.length,manualCount,'Manual-only mode must survive history restoration');
}
(async()=>{await testActivity();await testControl();console.log('UI CHECKS PASS');})().catch(e=>{console.error(e.stack||e);process.exitCode=1;});
