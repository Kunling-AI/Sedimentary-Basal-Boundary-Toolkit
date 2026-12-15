from pathlib import Path
import importlib.util,types,json
root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('route_app',root/'src/app.py')
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
state=app.State(root/'runtime/tests/route_data')
assert 'auto-example' in state.jobs
job=state.public(state.jobs['auto-example']);assert job['section_count']==6
def get(path):
    handler=object.__new__(app.Handler);handler.server=types.SimpleNamespace(state=state)
    handler.headers={'Host':'127.0.0.1'};handler.path=path;seen={}
    handler.file=lambda p,download=False:seen.update(path=str(p),download=download,exists=Path(p).is_file())
    handler.reply=lambda value,status=200:seen.update(status=status,value=value)
    handler.do_GET();return seen
for name in ['graph.json','bottom_review.html','source_preview.png','bottom_points.csv']:
    result=get('/results/auto-example/section_02/'+name);assert result.get('exists'),result
assert get('/results/auto-example/../graph.json')['status']==404
assert get('/results/auto-example/section_02/input.png')['status']==404
name=job['sections'][1]['summary']['point_table']['filename']
assert Path(get('/results/auto-example/section_02/bottom_points.csv')['path']).name==name
assert Path(get('/results/auto-example/section_02/bottom_continuous.csv')['path']).name==name
points=get('/results/auto-example/section_02/points.json')['value']['points']
assert len(points)==job['sections'][1]['summary']['valid_point_count'] and isinstance(points[0]['pixel_x'],(float,int))
assert get('/results/auto-example/section_02/'+name+'?download=1')['download']
assert get('/results/auto-example/section_02/random.csv')['status']==404
assert get('/results/auto-example/point_tables.zip?download=1')['download']
assert get('/api/bootstrap')['value']['engine_version']==app.ENGINE_VERSION
assert get('/api/bootstrap')['value']['data_root']==str(state.data)
assert get('/results/auto-example/batch_review.html')['exists']
assert get('/results/auto-example/result.zip?download=1')['download']
print('PASS v3 result routing: registered auto example, nested section files, batch review, downloads and traversal rejection.')
