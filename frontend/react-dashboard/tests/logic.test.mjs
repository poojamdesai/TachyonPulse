import test from 'node:test';
import assert from 'node:assert/strict';
import { api, flameRows, makeBenchmark } from '../src/logic.mjs';

test('benchmark sends validated inputs and enables profiling',()=>{
  assert.deepEqual(makeBenchmark('20','5','30'),{requests:20,concurrency:5,blocking_ms:30,profile:true,label:'Member 4 benchmark'});
});
test('rejects invalid benchmark bounds',()=>{
  for(const input of [[0,1,1],[501,1,1],[4,5,1],[5,0,1],[5,1,501],[5,1,-1],[5,1,'abc']]) assert.throws(()=>makeBenchmark(...input));
});
test('flamegraph widths represent inclusive samples and preserve self time',()=>{
  const root={name:'root',value:10,children:[{name:'a',value:6,children:[{name:'x',value:4}]},{name:'b',value:2}]};
  const rows=flameRows(root);
  assert.equal(rows[0][0].width,100);
  assert.equal(rows[1][0].width,60);
  assert.equal(rows[1][1].x,60);
  assert.equal(rows[2][0].width,40);
});
test('empty flamegraph returns no rows',()=>assert.deepEqual(flameRows({value:0}),[]));
test('API helper uses proxy and returns JSON',async()=>{
  const result=await api('/snapshots',{},async(path)=>{assert.equal(path,'/api/snapshots');return {ok:true,json:async()=>[]};});
  assert.deepEqual(result,[]);
});
test('API helper exposes HTTP failures',async()=>{
  await assert.rejects(()=>api('/health',{},async()=>({ok:false,status:503})),/503/);
});
