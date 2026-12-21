import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
// The sandbox disallows creating a junction to the bundled dependency folder;
// resolve the package's public entry with Node instead. Dependencies stay intact.
const require=createRequire('C:/Users/example/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/package.json');
const {Workbook}=await import(pathToFileURL(require.resolve('@oai/artifact-tool')).href);
const root=process.cwd(),out=path.join(root,'outputs/按要求导出点坐标');await fs.mkdir(out,{recursive:true});
const data=JSON.parse(await fs.readFile('work/point_tables_data.json','utf8'));
const escape=v=>{const s=String(v??'');return /[",\r\n]/.test(s)?'"'+s.replaceAll('"','""')+'"':s};
const manifest=[];
for(const [i,t] of data.entries()){
  const wb=Workbook.create(),sheet=wb.worksheets.add('Points');
  const matrix=[t.fields,...t.rows.map(r=>t.fields.map(k=>r[k]??null))];
  const range=sheet.getRange(`A1:P${matrix.length}`);range.values=matrix;
  range.format.columnWidth=18;range.format.rowHeight=22;
  sheet.getRange('A1:P1').format.fill='#18363F';sheet.getRange('A1:P1').format.font={bold:true,color:'#FFFFFF'};
  sheet.getRange('A1:P1').format.wrapText=true;sheet.getRange('A1:P1').format.rowHeight=44;
  sheet.getRange('F:F').format.columnWidth=27;sheet.getRange('H:H').format.columnWidth=24;
  sheet.getRange('O:O').format.columnWidth=24;sheet.getRange('P:P').format.columnWidth=50;
  sheet.getRange(`I2:N${matrix.length}`).setNumberFormat('0.00000000');
  wb.recalculate();
  const authored=range.values;
  if(authored.length!==matrix.length||JSON.stringify(authored)!==JSON.stringify(matrix))throw Error('Typed values changed: '+t.filename);
  // CSV has no formatting. Serialize the documented authored range values.
  await fs.writeFile(path.join(out,t.filename),'\ufeff'+authored.map(row=>row.map(escape).join(',')).join('\r\n')+'\r\n','utf8');
  const preview=await wb.render({sheetName:'Points',range:'A1:P5',scale:1,format:'png'});
  await fs.writeFile(`work/point_table_preview_${i+1}.png`,new Uint8Array(await preview.arrayBuffer()));
  manifest.push({filename:t.filename,section_id:t.section_id,row_count:t.rows.length,field_count:t.fields.length});
}
await fs.writeFile(path.join(out,'export_manifest.json'),JSON.stringify(manifest,null,2));
console.log(JSON.stringify({created:manifest.length,rows:manifest.reduce((s,t)=>s+t.row_count,0),output:out}));
