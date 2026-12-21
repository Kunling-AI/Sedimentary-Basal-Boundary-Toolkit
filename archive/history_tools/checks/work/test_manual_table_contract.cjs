const fs=require('fs'),vm=require('vm'),assert=require('assert');
const manual=fs.readFileSync('C:/Users/example/Desktop/Lang2026_Fig9_F2_T80_restored_basement_1.csv','utf8').replace(/^\uFEFF/,'').split(/\r?\n/)[0].split(',');
for(const section of ['section_01','section_02']){
 const page=fs.readFileSync('outputs/sediment_bottom_app/auto_example/'+section+'/bottom_review.html','utf8');
 const source=page.split('<script>')[1].split('</script>')[0],elements={},downloads=[];let lastBlob=null;
 for(const match of page.matchAll(/id="([^"]+)"/g))elements[match[1]]={checked:false,value:'1',style:{},addEventListener(){}};
 elements.canvas.getContext=()=>new Proxy({},{get:(o,k)=>o[k]||(()=>{})});
 class Image{set src(x){}}
 class Blob{constructor(parts){this.text=parts.join('');lastBlob=this}}
 const env={Image,Blob,document:{getElementById:id=>elements[id],createElement:()=>({click(){downloads.push(this.download)}})},URL:{createObjectURL:()=>'',revokeObjectURL(){}},setTimeout:f=>f(),assert};
 vm.createContext(env);vm.runInContext(source,env);
 vm.runInContext("graph.point_table_spec.fields=['legacy_wrong_column'];document.getElementById('download').onclick()",env);
 const header=lastBlob.text.replace(/^\uFEFF/,'').split(/\r?\n/)[0].split(',');
 const expected=[...manual];if(section==='section_01')expected[8]='x_normalized';assert.deepEqual(header,expected);assert.equal(header.length,16);
 assert(!header.includes('node_id'));assert(downloads[0].endsWith('.csv'));
 lastBlob=null;vm.runInContext("graph.point_table_spec=null;document.getElementById('download').onclick()",env);
 assert.equal(lastBlob,null,'missing metadata silently exported internal columns');
 assert(elements.readout.textContent.includes('缺少标准表信息'));
}
console.log('PASS manual reference: fixed 16 columns, prescribed order, normalized-coordinate exception, no legacy-field fallback.');
