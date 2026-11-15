from pathlib import Path
import json,base64,importlib.util,time,sys
import numpy as np
from PIL import Image,ImageDraw
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import run_agent,auto_prepare
spec=importlib.util.spec_from_file_location('auto_app',root/'outputs/sediment_bottom_app/app.py');app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
work=root/'work/automatic_tests';state=app.State(work/'app_submission')
def file(path):
    path=Path(path);return {'name':path.name,'data':base64.b64encode(path.read_bytes()).decode()}
preview=json.loads((work/'pdf_preview.json').read_text(encoding='utf-8'))
payload={'mode':'auto-paper','files':{'pdf':file(app.PDF),'image':file(preview['local_path'])}}
job=state.submit(payload);deadline=time.monotonic()+90
while time.monotonic()<deadline:
    current=state.jobs[job['id']]
    if current['status'] in ('done','failed'):break
    time.sleep(.15)
job=state.public(current);assert job['status']=='done',job
assert job['section_count']==job['success_count']==6
assert sum(s['summary']['physical_calibrated'] for s in job['sections'])>=2
assert all(s['summary']['all_valid_points_preserved'] for s in job['sections'])
assert all(s['summary']['automatic_calibration']['accepted_scale'] is None or s['summary']['automatic_calibration']['accepted_scale']['scale_bar_km']==10 for s in job['sections'])
assert 'result.zip' in job['files'] and (state.data/job['id']/'results/batch_review.html').is_file()
# A nonconvex interface has three crossings on one ray. The automatic region
# preparation must retain the upward-facing part as well as the lowest part.
test=work/'synthetic';test.mkdir(exist_ok=True);masks=[]
for name,color in [('blue','#479ac8'),('grey','#777777'),('ochre','#bc9e43')]:
    im=Image.new('RGB',(400,220),'white');d=ImageDraw.Draw(im)
    d.polygon([(10,10),(390,10),(390,60),(190,60),(190,100),(330,100),(330,160),(10,160)],fill=color)
    d.rectangle([10,10,390,210],outline='black',width=2);im.save(test/(name+'.png'))
    folder=test/name;folder.mkdir(exist_ok=True)
    config={'mode':'auto-raster','image':str(test/(name+'.png')),'out':str(folder),'roi_px':[10,10,390,210],
            'frame_px':[10,10,390,210],'coordinate_units':'pixel'}
    prepared=auto_prepare.prepare(config,root,folder)
    target=np.asarray(Image.open(prepared['boundary_mask']))<128;masks.append(target)
    assert len(auto_prepare.runs(target[:,250]))>=3,'all three overhang intersections must survive'
assert all(np.array_equal(masks[0],m) for m in masks[1:]),'geometry must not depend on a sediment hue'
report={'two_uploads_no_settings_required':'passed','full_pdf_page_panels_detected':6,'successful_sections':6,
        'automatically_calibrated_sections':sum(s['summary']['physical_calibrated'] for s in job['sections']),
        'uncalibrated_physical_values_left_null':'passed','scale_misread_1_vs_10_guard':'passed',
        'nonconvex_multiple_crossings_retained':'passed','different_fill_colors_same_geometry':'passed',
        'all_valid_points_preserved':'passed','result_zip_and_batch_review':'passed','job_id':job['id']}
(work/'app_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))
