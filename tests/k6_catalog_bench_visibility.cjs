'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
function card(search,status,audience,ready='true') {
  return {dataset:{search,status,audience,ready,native:'false'},hidden:false};
}
const cards = [card('surf waterfall','targeted','general'),
  card('rflimits rf survey','experimental','bench'),
  card('rxmap rf survey','experimental','bench'),
  card('ft8 receiver','wip','general','false')];
function elem() { return {textContent:'',hidden:false,checked:false,value:'',listeners:{},
  addEventListener(type,fn){this.listeners[type]=fn;},call(type){this.listeners[type]();}}; }
const search=elem(), toggle=elem(), empty=elem(), total=elem(), all=elem(), ready=elem();
const pills=['all','ready','experimental','wip'].map(filter=>({dataset:{filter},
  listeners:{},classList:{toggle(){}},setAttribute(){},addEventListener(type,fn){this.listeners[type]=fn;},
  call(){this.listeners.click();}}));
const elements={'#catalog-search':search,'#catalog-show-bench':toggle,'#no-results':empty,
  '#catalog-visible-count':total,'#catalog-all-count':all,'#catalog-installable-count':ready};
const document={querySelectorAll:s=>s==='[data-card]'?cards:s==='[data-filter]'?pills:[],
  querySelector:s=>elements[s]};
const ctx={document};
const file=path.join(__dirname,'..','tools','k6_store_templates','static','store.js');
vm.runInNewContext(fs.readFileSync(file,'utf8'),ctx);
assert.deepEqual(cards.map(x=>x.hidden),[false,true,true,false]);
assert.equal(total.textContent,'2');assert.equal(ready.textContent,'1');
search.value='survey';search.call('input');
assert.deepEqual(cards.map(x=>x.hidden),[true,true,true,true]);assert.equal(empty.hidden,false);
toggle.checked=true;toggle.call('change');
assert.deepEqual(cards.map(x=>x.hidden),[true,false,false,true]);
assert.equal(total.textContent,'4');assert.equal(ready.textContent,'3');assert.equal(all.textContent,'4');
pills[2].call();
assert.deepEqual(cards.map(x=>x.hidden),[true,false,false,true]);
toggle.checked=false;toggle.call('change');
assert.deepEqual(cards.map(x=>x.hidden),[true,true,true,true]);
search.value='';search.call('input');
pills[3].call();
assert.deepEqual(cards.map(x=>x.hidden),[true,true,true,false]);
pills[0].call();
assert.deepEqual(cards.map(x=>x.hidden),[false,true,true,false]);
console.log('BENCH VISIBILITY PASS');
