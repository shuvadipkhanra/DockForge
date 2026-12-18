const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const code = html.slice(html.indexOf('function showNewProject(){'),html.indexOf('function modal(title,content)'));
function fixture(fail=false){
 let form, saved, loaded, notice, closed=0, calls=0;
 const el=(tag,text='')=>({tag,textContent:text,value:'',style:{},children:[],append(...x){this.children.push(...x)},focus(){},setAttribute(){}});
 const dialog={open:false,close(){closed++;this.open=false},addEventListener(){},removeEventListener(){}};
 const nodes={modal:dialog,modalBody:{get firstElementChild(){return form}},closeModal:el('button'),jobName:el('input')};
 const context={p:{id:'active'},el,button:(text,fn)=>Object.assign(el('button',text),{onclick:fn}),$:id=>nodes[id],modal:(title,x)=>{form=x;dialog.open=true},makeProject:()=>({id:'new-id',files:[],rows:[]}),projectAPI:async(p,o)=>{calls++;if(fail)throw Error('server unavailable');saved=JSON.parse(o.body);return {id:saved.id,updated:42}},loadProject:p=>{loaded=p},switchRight(){},document:{querySelector(){return null}},toast:x=>{notice=x},encodeURIComponent};
 vm.runInNewContext(code+'\nshowNewProject();',context);
 const input=form.children[2], error=form.children[3], cancel=form.children[4].children[0];
 return {input,error,cancel,submit:()=>form.onsubmit({preventDefault(){}}),get saved(){return saved},get loaded(){return loaded},get notice(){return notice},get closed(){return closed},get calls(){return calls}};
}
test('named project is saved before switching workspace',async()=>{const f=fixture();f.input.value='  GS06-Test  ';await f.submit();assert.equal(f.saved.name,'GS06-Test');assert.equal(f.loaded.updated,42);assert.equal(f.closed,1);assert.match(f.notice,/saved to workspace/)});
test('blank name does not write to server',async()=>{const f=fixture();f.input.value='   ';await f.submit();assert.equal(f.calls,0);assert.equal(f.closed,0);assert.match(f.error.textContent,/Enter a project name/)});
test('server failure retains current workspace and shows error',async()=>{const f=fixture(true);f.input.value='Test';await f.submit();assert.equal(f.loaded,undefined);assert.equal(f.closed,0);assert.match(f.error.textContent,/server unavailable/);assert.equal(f.input.disabled,false)});
test('cancel makes no server request',()=>{const f=fixture();f.cancel.onclick();assert.equal(f.calls,0);assert.equal(f.closed,1)});
test('new project button uses named creation dialog',()=>{assert.ok(html.includes("$('newBtn').onclick=showNewProject;"))});
