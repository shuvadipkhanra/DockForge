'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const file = process.argv[2] || path.resolve(process.cwd(), 'frontend/index.html');
const html = fs.readFileSync(file, 'utf8');
const source = html.match(/\/\* GS25A general settings start \*\/([\s\S]*?)\/\* GS25A general settings end \*\//);
assert.ok(source, 'General settings code must exist');
function fakeNode(tag, text = '') {
  return {tag, textContent:text, children:[], disabled:false, append(...nodes){this.children.push(...nodes);},
    setAttribute(k,v){this[k]=v;}, focus(){}, close(){this.open=false;},
    dispatchEvent(){this.changed=true;}, click(){return this.onclick?.();}};
}
function fixture(info) {
  const nodes = Object.fromEntries(['studioSettingsBtn','modal','modalBody','saveState','saveBtn','backupProject','vizBackground'].map(id=>[id,fakeNode(id)]));
  nodes.saveState.textContent='Saved to workspace'; nodes.vizBackground.value='white';
  let calls={status:0,save:0,projects:0,backup:0};
  nodes.backupProject.onclick=()=>{calls.backup++;};
  const ctx={ $:id=>nodes[id], el:fakeNode, button:(t,fn)=>Object.assign(fakeNode('button',t),{onclick:fn}),
    modal:(title,box)=>{nodes.modal.open=true;nodes.modalBody.firstElementChild=box;},
    refreshWorkspace:async()=>{calls.status++;return info;}, save:async()=>{calls.save++;},
    showProjects:()=>{calls.projects++;}, Event:class{}, p:{id:'fixture'} };
  vm.createContext(ctx);vm.runInContext(source[1],ctx);
  const find=(n,t)=>n.textContent===t?n:n.children.map(x=>find(x,t)).find(Boolean);
  const texts=n=>[n.textContent,...n.children.flatMap(texts)].join(' ');
  return {nodes,calls,ctx,find,texts};
}
test('gear button is present and uses an accessible label',()=>{
  assert.match(html,/id="studioSettingsBtn"[^>]*aria-label="Settings"/);
});
test('settings reads existing backend workspace status and identifies temporary storage',async()=>{
  const f=fixture({location:'/tmp/fixture',storage_class:'temporary-location',state:'accessible'});
  await f.nodes.studioSettingsBtn.click();
  assert.equal(f.calls.status,1);
  assert.match(f.texts(f.nodes.modalBody.firstElementChild),/\/tmp\/fixture/);
  assert.match(f.texts(f.nodes.modalBody.firstElementChild),/Temporary/);
});
test('unavailable workspace is not reported as saved or persistent',async()=>{
  const f=fixture(null);await f.nodes.studioSettingsBtn.click();
  const t=f.texts(f.nodes.modalBody.firstElementChild);assert.match(t,/Workspace status unavailable/);assert.doesNotMatch(t,/Persistent-designated/);
});
test('save and open delegate to existing general project operations',async()=>{
  const f=fixture({location:'/home/example/projects',storage_class:'persistent-designated',state:'accessible'});
  await f.nodes.studioSettingsBtn.click();const box=f.nodes.modalBody.firstElementChild;
  await f.find(box,'Save current project').click();assert.equal(f.calls.save,1);
  f.find(box,'Open saved projects').click();assert.equal(f.calls.projects,1);
});
test('backup delegates to existing backup control',async()=>{
  const f=fixture(null);await f.nodes.studioSettingsBtn.click();f.find(f.nodes.modalBody.firstElementChild,'Download saved backup').click();assert.equal(f.calls.backup,1);
});
test('appearance selection delegates to existing preference control',async()=>{
  const f=fixture(null);await f.nodes.studioSettingsBtn.click();
  const findId=(n,id)=>n.id===id?n:n.children.map(x=>findId(x,id)).find(Boolean);
  const select=findId(f.nodes.modalBody.firstElementChild,'studioSettingsTheme');
  select.value='graphite';select.onchange();assert.equal(f.nodes.vizBackground.value,'graphite');assert.equal(f.nodes.vizBackground.changed,true);
});
