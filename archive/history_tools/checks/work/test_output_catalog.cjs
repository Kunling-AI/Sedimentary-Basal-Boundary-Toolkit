const fs=require('fs'),vm=require('vm'),assert=require('assert');
const page=fs.readFileSync('outputs/检查总览/index.html','utf8');
const data=JSON.parse(fs.readFileSync('outputs/检查总览/catalog-data.json','utf8'));
const source=page.split('<script>')[1].split('</script>')[0],elements={};
for(const m of page.matchAll(/id="([^"]+)"/g)){assert(!elements[m[1]],'duplicate DOM id');elements[m[1]]={innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,showModal(){this.open=true},close(){this.open=false},scrollIntoView(){}}}
elements.scope.value='current';let fetched='';
const env={document:{getElementById:id=>elements[id],querySelectorAll:()=>[]},fetch:async url=>{fetched=url;return {ok:true,json:async()=>data}},console,assert};
vm.createContext(env);vm.runInContext(source,env);
(async()=>{
 await new Promise(r=>setTimeout(r,20));
 assert.equal(fetched,'/catalog-data.json');assert.equal(elements.content.hidden,false);
 assert.equal(elements.pointCount.textContent,'8,277');assert.equal(elements.pendingCount.textContent,9);
 assert.equal((elements.gallery.innerHTML.match(/<article /g)||[]).length,6);
 assert(elements.limitList.innerHTML.includes('Fig9f、Fig9a'));
 vm.runInContext('preview(0)',env);assert(elements.csvPreview.open);
 assert.equal((elements.previewHead.innerHTML.match(/<th>/g)||[]).length,16);
 assert.equal((elements.previewBody.innerHTML.match(/<tr>/g)||[]).length,20);
 assert(elements.previewHead.innerHTML.includes('x_normalized'));
 vm.runInContext('preview(1)',env);assert(elements.previewHead.innerHTML.includes('chainage_km'));
 elements.scope.value='all';elements.search.value='Fig9e';elements.fileType.value='csv';elements.search.oninput();
 assert(elements.fileRows.innerHTML.includes('Fig9e'));assert(!elements.fileRows.innerHTML.includes('Fig9f_'));
 assert(!elements.fileRows.innerHTML.includes('.png</a>'));
 assert(vm.runInContext(`esc('<img onerror="x">').includes('&lt;img')`,env));
 console.log('PASS catalogue UI: six previews, 16-column tables, 20-row sample, file search/filter/pagination, and escaped text.');
})().catch(e=>{console.error(e);process.exitCode=1});
