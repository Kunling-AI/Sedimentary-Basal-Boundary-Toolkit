from pathlib import Path
import json,base64,importlib.util,sys
root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('local_app',root/'outputs/sediment_bottom_app/app.py')
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
state=app.State(root/'work/pdf_preview_test')
payload={'page':9,'pdf':{'name':app.PDF.name,'data':base64.b64encode(app.PDF.read_bytes()).decode()}}
preview=state.preview_pdf(payload)
path=state.data/'previews'/preview['preview_id']/'page.png'
assert path.is_file() and preview['page']==9 and preview['page_count']==12
preview['local_path']=str(path)
(root/'work/automatic_tests/pdf_preview.json').write_text(json.dumps(preview,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(preview,ensure_ascii=False))
