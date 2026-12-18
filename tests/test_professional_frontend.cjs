'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
function code(){const m=html.match(/\/\* GS25A-04-FIX01 presentation start \*\/([\s\S]*?)\/\* GS25A-04-FIX01 presentation end \*\//);assert.ok(m,'presentation helpers missing');return m[1];}
test('shared dialog has a labelled header and one guarded close button',()=>{assert.match(html,/<dialog id="modal"[^>]*aria-labelledby="modalTitle"/);assert.match(html,/<header class="studio-dialog-head">[\s\S]*?id="closeModal"[^>]*aria-label="Close dialog"/);assert.equal((html.match(/id="closeModal"/g)||[]).length,1);assert.match(html,/decorateStudioDialog\(title,content\)/);});
test('compact figure toolbar reuses unique controls with accessible labels',()=>{assert.match(html,/<div class="figure-controls"[^>]*aria-label="Figure controls"/);assert.match(html,/id="figureZoom"[^>]*aria-label="Figure zoom"/);assert.match(html,/id="figureResetView"[^>]*aria-label="Reset figure view"/);assert.match(html,/id="figureZoomLabel"[^>]*class="sr-only"/);assert.match(html,/id="figureAdvanced"[^>]*><summary>More figure controls<\/summary>/);assert.match(code(),/setAttribute\('title','More figure controls'\)/);for(const id of ['figureSource','figureZoom','figureResetView','figurePanLeft','figureLabel','vizSettingsToggle'])assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1,id);});
test('settings categories reuse existing storage and viewer controls',()=>{assert.match(code(),/function categorizeStudioSettings/);for(const section of ['Workspace','Appearance','Visualization','Export','Application','About'])assert.ok(code().includes("'"+section+"'"));assert.match(code(),/closeModal/);assert.equal((html.match(/pathInput.id='studioWorkspacePath'/g)||[]).length,1);assert.equal((html.match(/theme.id='studioSettingsTheme'/g)||[]).length,1);});
test('download dialog retains original eligibility and real dimensions',()=>{const block=html.slice(html.indexOf('async function showPoseDownloads()'),html.indexOf('// GS15D contextual downloads end'));assert.match(block,/modal\('Export & Download',box\)/);assert.match(block,/Project files/);assert.match(block,/Figure exports/);assert.match(block,/vizPrefs.width\*2/);assert.match(block,/downloadPoseOriginal\(owner,item.file,active\)/);assert.match(block,/downloadPoseArchive\(owner,item,active\)/);assert.match(block,/figureToken===figureGeneration/);});
test('review Interactions view is an empty state, not an analysis request',()=>{const src=code();const fragment=src.slice(src.indexOf('function openReviewInteractions('),src.indexOf('function installProfessionalPresentation('));assert.ok(fragment.includes('No recorded interaction data'));assert.doesNotMatch(fragment,/runProlifAnalysis|fetch\(|\/analyze|prolifCache|lastProlifData/);const nodes={},$=id=>nodes[id]??={hidden:true,dataset:{},setAttribute(k,v){this[k]=v},replaceChildren(...items){this.items=items}};const c={$,workspaceSubsection:'pose',el:(tag,text)=>({tag,text})};vm.createContext(c);vm.runInContext(fragment,c);assert.equal(c.openReviewInteractions(),true);assert.equal($('visualPanels').dataset.mode,'interactions');assert.equal($('vizInteractions')['aria-pressed'],'true');assert.equal($('interactionsPanel').hidden,false);c.workspaceSubsection='docking';assert.equal(c.openReviewInteractions(),false);});
test('project dialog adds search and contextual actions without replacing handlers',()=>{assert.match(code(),/function organizeProjectRows/);assert.match(code(),/Search saved projects/);assert.match(code(),/View archives/);assert.match(code(),/Delete/);assert.match(html,/confirmInApp\('Delete saved project'/);assert.match(html,/organizeProjectRows\(box\)/);});

test('both About entry points render the same current development identity and qualification warning',()=>{
 const src=code();const fragment=src.slice(src.indexOf('function studioAboutContent(){'),src.indexOf('function decorateStudioDialog('));
 const make=(tag,text)=>({tag,text,children:[],append(...items){this.children.push(...items)}});
 const calls=[];const c={el:make,modal:(title,content)=>calls.push({title,content})};
 vm.createContext(c);vm.runInContext(fragment,c);c.showStudioAbout();
 assert.equal(calls.length,1);assert.equal(calls[0].title,'About GNINA Studio');
 const identity='GNINA Studio · v1.2.1.dev0 · GS25A-07 (development candidate)';
 for(const box of [calls[0].content,c.studioAboutContent()]){
  const text=box.children.map(n=>n.text).join(' ');assert.ok(text.includes(identity));
  assert.match(text,/Scientific execution, association and scientific validation are not established/);
  assert.doesNotMatch(text,/Retained backend source identity|GS25A-04-FIX01/);
 }
 assert.match(src,/category\('About',\[el\('h3','About GNINA Studio'\),studioAboutContent\(\)\]/);
});
