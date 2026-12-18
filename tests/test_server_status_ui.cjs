const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const code=html.slice(html.indexOf('async function checkHealth()'),html.indexOf('function confirmInApp('));
function fixture(){
 const requests=[],timers=new Map(),nodes={};let sequence=0;
 const $=id=>nodes[id]??={textContent:'',title:'',disabled:false,hidden:false};
 const context={$,engineConfigured:false,AbortController,setTimeout:fn=>{timers.set(++sequence,fn);return sequence},clearTimeout:id=>timers.delete(id),
  fetch:(url,options)=>new Promise((resolve,reject)=>requests.push({url,options,resolve,reject}))};
 vm.createContext(context);vm.runInContext(code,context);return {context,requests,timers,$};
}
const valid={status:'healthy',application:'GNINA Studio',version:'1.2.1.dev0',mode:'review',engine_execution:false};
const response=value=>({ok:true,json:async()=>value});
test('manual health refresh is accessible and wired',()=>{
 assert.match(html,/<button[^>]*id="refreshHealth"/);assert.match(html,/id="backendState"[^>]*role="status"/);
 assert.match(html,/\$\('refreshHealth'\)\.onclick=checkHealth/);
 assert.match(html,/<button[^>]*id="dockBtn"[^>]*hidden[^>]*disabled/);
});
test('health refresh can recover after failure without exposing raw error',async()=>{
 const f=fixture();const a=f.context.checkHealth();
 assert.equal(f.$('backendState').textContent,'Checking local server…');assert.equal(f.$('refreshHealth').disabled,true);
 assert.equal(f.$('dockBtn').hidden,true);assert.equal(f.$('dockBtn').disabled,true);
 f.requests[0].reject(Error('/private/workspace/internal'));await a;
 assert.equal(f.$('backendState').textContent,'API unavailable');assert.doesNotMatch(f.$('backendState').title,/private/);
 assert.equal(f.$('refreshHealth').disabled,false);
 assert.equal(f.$('dockBtn').hidden,true);assert.equal(f.$('dockBtn').disabled,true);
 const b=f.context.checkHealth();f.requests[1].resolve(response(valid));await b;
 assert.equal(f.$('backendState').textContent,'API connected · Review only');assert.equal(f.timers.size,0);
 assert.equal(f.$('dockBtn').hidden,true);assert.equal(f.$('dockBtn').disabled,true);
});
test('health enables dock control only when configured engine is explicitly reported',async()=>{
 const f=fixture();const p=f.context.checkHealth();
 f.requests[0].resolve(response({...valid,engine_execution:true}));await p;
 assert.equal(f.$('backendState').textContent,'API connected · Engine configured');
 assert.equal(f.$('dockBtn').hidden,false);assert.equal(f.$('dockBtn').disabled,false);
 assert.equal(f.context.engineConfigured,true);
});
test('health does not assert review connection for malformed, wrong-version or unexpected replies',async()=>{
 for(const value of [{...valid,engine_execution:undefined},{...valid,engine_execution:'true'},{...valid,mode:'other'},{...valid,version:'0.6.1'},{...valid,version:'1.0.0'},{...valid,application:'Other'}]){
  const f=fixture(),p=f.context.checkHealth();f.requests[0].resolve(response(value));await p;
  assert.equal(f.$('backendState').textContent,'Unexpected API state');
  assert.equal(f.$('dockBtn').hidden,true);assert.equal(f.$('dockBtn').disabled,true);
 }
});
test('bounded health check covers slow response bodies and permits retry; late reply ignored',async()=>{
 const f=fixture(),a=f.context.checkHealth();let finish;
 f.requests[0].resolve({ok:true,json:()=>new Promise(r=>{finish=r})});await new Promise(setImmediate);
 assert.equal(typeof finish,'function');assert.equal(f.timers.size,1);
 [...f.timers.values()][0]();await a;
 assert.equal(f.$('backendState').textContent,'API unavailable');assert.equal(f.requests[0].options.signal.aborted,true);
 const b=f.context.checkHealth();f.requests[1].resolve(response(valid));await b;
 finish({...valid,mode:'other'});await new Promise(setImmediate);
 assert.equal(f.$('backendState').textContent,'API connected · Review only');assert.equal(f.timers.size,0);
});
test('overlapping status refreshes do not create competing requests',async()=>{
 const f=fixture(),a=f.context.checkHealth(),b=f.context.checkHealth();
 assert.equal(f.requests.length,1);f.requests[0].resolve(response(valid));await Promise.all([a,b]);
 assert.equal(f.$('refreshHealth').disabled,false);
});
