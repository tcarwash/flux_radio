'use strict';
const assert = require('node:assert/strict');
const C = require('../tools/k6_store_templates/static/memory-categories.js');
assert.equal(C.clean('  Repeaters  '),'Repeaters');
assert.equal(C.clean(' '),'');
assert.equal(C.clean('X'.repeat(90)).length,32);
assert.deepEqual(C.names([
  {Category:'Repeaters'}, {Category:'repeaters'}, {Category:'Local'}, {Category:'  '}
]),['Local','Repeaters']);
const r1={Location:'0',Name:'W7TEST',Frequency:'146.940000',Category:'Repeaters'};
const r2={Location:'1',Name:'APRS',Frequency:'144.390000',Category:'Packet'};
const incoming=[{Location:'0',Name:'W7TEST',Frequency:'146.94'},
                {Location:'1',Name:'APRS',Frequency:'144.390000'},
                {Location:'2',Name:'WX',Frequency:'162.550000'}];
const annotated=C.preserve([r1,r2],incoming);
assert.equal(annotated[0].Category,'Repeaters');
assert.equal(annotated[1].Category,'Packet');
assert.equal(annotated[2].Category,undefined);
assert.notEqual(annotated[0],incoming[0]);
assert.equal(incoming[0].Category,undefined,'read must not mutate server data');
assert.equal(C.preserve([r1],[{...incoming[0],Frequency:'146.52'}])[0].Category,undefined,
  'edited frequency must not inherit a stale label');
const duplicate=[r1,{...r1,Category:'Other'}];
assert.equal(C.preserve(duplicate,[incoming[0]])[0].Category,undefined,
  'ambiguous slot data must not silently attach a label');
assert.equal(C.matches(r1,'category:repeaters'),true);
assert.equal(C.matches(r1,'category:Packet'),false);
assert.equal(C.matches({},'uncategorized'),true);
assert.equal(C.matches(r2,'all'),true);
const stripped=C.forRadio([r1,r2]);
assert.equal(stripped[0].Category,undefined);
assert.equal(stripped[1].Category,undefined);
assert.equal(stripped[0].Location,'0');
assert.equal(r1.Category,'Repeaters','radio serialization must not mutate working list');
console.log('MEMORY CATEGORIES PASS');
