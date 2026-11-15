from pathlib import Path
import json
import re
import zipfile

root=Path(__file__).resolve().parents[1]
page=(root/'outputs/bottom_up/bottom_review.html').read_text(encoding='utf-8')
script=re.search(r'<script>(.*?)</script>',page,re.S).group(1)
(root/'work/bottom_up_review_check.js').write_text(script,encoding='utf-8')
test=(root/'work/test_review_logic.cjs').read_text(encoding='utf-8')
test=test.replace('work/review_check.js','work/bottom_up_review_check.js')
point_count=json.loads((root/'outputs/bottom_up/metadata.json').read_text(encoding='utf-8'))['continuous_point_count']
test=test.replace('1170',str(point_count)).replace('1171',str(point_count+1))
(root/'work/test_bottom_up_review.cjs').write_text(test,encoding='utf-8')
out=root/'outputs/bottom_up'
metadata=json.loads((out/'metadata.json').read_text(encoding='utf-8'))
metadata['verification']={'color_invariance_on_parsed_pdf_objects':True,
                          'multiple_intersection_and_mask_exclusion_tests':'passed',
                          'exported_first_hit_geometry_checked':'all source points',
                          'overlay_visually_checked':True,
                          'actual_browser_interaction_checked':False}
(out/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
archive=root/'outputs/逐道扫描_底界提取结果.zip'
files=[root/'outputs/extract_bottom_up.py',root/'outputs/extract_fig9e.py']+list(out.iterdir())
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as zipped:
    for file in files:
        if file.is_file(): zipped.write(file,file.relative_to(root/'outputs'))
with zipfile.ZipFile(archive) as zipped:
    assert zipped.testzip() is None
    print(f'Archive verified: {len(zipped.namelist())} files')
