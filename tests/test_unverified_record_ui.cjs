const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const code=html.slice(html.indexOf('async function applyEngineOutput('),html.indexOf('async function runDocking('));
const A='11111111-1111-4111-8111-111111111111',B='22222222-2222-4222-8222-222222222222';
function fixture(label,claim=false){
 const p={id:A,files:[{id:'kept',name:'original.txt',role:'artifact',data:'original',size:8}],original_files:[{file_id:'kept',sha256:'recorded',data_base64:'b3JpZ2luYWw='}],rows:[{record:'kept'}],demo:false};
 const other={id:B,files:[{id:'other',data:'other'}],rows:[{record:'other'}]};
 const before=JSON.stringify([p,other]),requests=[],notices=[],buttons=[],nodes=[];let writes=0;
 const response={job_id:'inert',project_id:label,association_verified:claim,output_name:'preview.txt',sdf_text:'synthetic text',rows:[{record:'foreign'}]};
 const element=(tag,text)=>{const node={tag,text,style:{},children:[],append(...children){this.children.push(...children)}};nodes.push(node);return node};
 const context={p,TextEncoder,visibleCols:null,sort:{},dirty(){writes++},renderFilesLists(){writes++},renderSelections(){writes++},renderResults(){writes++},renderFiles(){writes++},switchRight(){writes++},
  engineAPI:async(url)=>{requests.push(url);return response},toast:msg=>notices.push(msg),el:element,button:(label,fn)=>{buttons.push({label,fn});return element('button',label)},modal(){},$:()=>({open:false}),stopEnginePoll(){},activeEngineJobId:null,setInterval(){throw Error('unexpected timer')}};
 vm.createContext(context);vm.runInContext(code,context);
 return {context,p,other,requests,notices,buttons,nodes,before,unchanged(){assert.equal(JSON.stringify([p,other]),before);assert.equal(writes,0)}};
}
for(const [name,label,claim] of [['missing label',undefined,false],['foreign label',B,false],['matching label',A,false],['matching label with unsupported verification claim',A,true],['malformed label','not-a-project',true]]){
 test('reject '+name+' before fetching or changing records',async()=>{
  const f=fixture(label,claim);await assert.rejects(f.context.applyEngineOutput('inert'),/integrity.*association.*unverified.*no records changed/i);assert.equal(f.requests.length,0);f.unchanged();
 });
}
test('terminal status shows integrity notice, not an output import action',()=>{
 const f=fixture(A);f.context.renderEngineJobModal({id:'inert',status:'succeeded',project_id:A},'inert log');
 assert.ok(f.nodes.some(n=>/association.*unverified.*no records changed/i.test(n.text||'')));assert.ok(!f.buttons.some(b=>/load poses|import output/i.test(b.label)));f.unchanged();
});
test('terminal polling does not fetch output or change project records',async()=>{
 const f=fixture(A);f.context.engineAPI=async(url)=>{f.requests.push(url);if(url.includes('/logs/'))return {text:'inert log'};if(url.endsWith('/output'))return {job_id:'inert',project_id:A,sdf_text:'inert text',rows:[]};return {id:'inert',status:'succeeded',project_id:A}};
 await f.context.pollEngineJob('inert');assert.ok(!f.requests.some(url=>url.endsWith('/output')));assert.ok(f.notices.some(x=>/association.*unverified.*no records changed/i.test(x)));f.unchanged();
});
