from pathlib import Path
root=Path(__file__).resolve().parents[1];app=root/'outputs/sediment_bottom_app'
for name in ['test_v2_app_submission.py','install_v2_skill.py']:
    p=root/'work'/name;p.write_text(p.read_text(encoding='utf-8').replace('all-intersections-validated-nearest-v2.1','all-intersections-validated-nearest-v3').replace('同步为 v2.1，','同步为 v3，'),encoding='utf-8')
p=root/'work/test_validated_review.cjs';text=p.read_text(encoding='utf-8')
text=text.replace("const page=fs.readFileSync('outputs/agent_example_v2/bottom_review.html','utf8')", "const folder=process.argv[2]||'outputs/agent_example_v2';const page=fs.readFileSync(folder+'/bottom_review.html','utf8')")
text=text.replace("fs.readFileSync('outputs/agent_example_v2/graph.json','utf8')", "fs.readFileSync(folder+'/graph.json','utf8')")
text=text.replace("'downloadGraph','readout'", "'downloadGraph','readout','autoNotice'")
text=text.replace("assert.equal(JSON.parse(lastBlob.text).nodes.length,actual.nodes.length);", "assert.equal(JSON.parse(lastBlob.text).nodes.length,actual.nodes.length);if(actual.calibration.physical_calibrated===false){const data=JSON.parse(lastBlob.text);assert(data.nodes.every(n=>n.depth_km===null&&n.distance_km===null));assert(data.nodes.every(n=>Math.abs(n.source_pixel_x-n.pixel_x-(actual.image_provenance.crop_origin_px?.[0]||0))<1e-7))}")
p.write_text(text,encoding='utf-8')
p=root/'work/prepare_v2_release.py';text=p.read_text(encoding='utf-8').replace("'validated_review.html']", "'validated_review.html','auto_prepare.py','auto_paper.py','ocr_words.ps1']").replace('v2.1 本次核对记录','v3 本次核对记录')
p.write_text(text,encoding='utf-8')
path=app/'index.html';text=path.read_text(encoding='utf-8')
text=text.replace('if(job.sections){renderBatch(job);return}', 'if(job.sections){await renderBatch(job);return}')
text=text.replace('function renderBatch(job){', 'async function renderBatch(job){')
text=text.replace("if(first)renderJob({id:job.id", "if(first)await renderJob({id:job.id")
path.write_text(text,encoding='utf-8')
(root/'work/app_ui_check.js').write_text(text.split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print('Version, copied engine files and batch navigation tests updated.')
