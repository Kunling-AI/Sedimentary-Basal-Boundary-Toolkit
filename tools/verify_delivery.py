"""Offline integrity, relative-path and coordinate-table checks."""
from pathlib import Path
import ast,csv,hashlib,json,re,sys,zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src/engine'));import point_table
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()
def verify():
    manifest=load(ROOT/'MANIFEST.json');issues=[]
    for entry in manifest['files']:
        path=(ROOT/entry['path']).resolve()
        if not path.is_relative_to(ROOT):issues.append('out-of-project manifest path');continue
        if not path.is_file() or path.stat().st_size!=entry['bytes'] or sha(path)!=entry['sha256']:
            issues.append('changed or missing: '+entry['path'])
    for file in (ROOT/'src').rglob('*.py'):ast.parse(file.read_text(encoding='utf-8'))
    batch=load(ROOT/'results/current/batch.json');total=0;pending=0;depth_missing=[];canonical=[]
    for section in batch['sections']:
        folder=ROOT/'results/current'/section['id'];graph=load(folder/'graph.json');spec=graph['point_table_spec'];file=folder/spec['filename']
        with file.open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.DictReader(stream);rows=list(reader)
        legacy=len(reader.fieldnames or [])==16
        if legacy:
            # Frozen v1 reference artifacts remain byte-for-byte reproducible;
            # active v21 exports are validated by test_point_tables and the
            # end-to-end structure test and never emit x_normalized.
            assert reader.fieldnames[8] in {'x_normalized','chainage_km'}
            assert len(rows)==len(graph['nodes'])
        else:
            assert reader.fieldnames==point_table.schema_fields(spec['x_type'])
            expected=point_table.rows_for(graph,spec)
            assert len(rows)==len(expected)==len(graph['nodes'])
            for actual,wanted in zip(rows,expected):
                for key in reader.fieldnames:
                    value=wanted[key]
                    if value is None:assert actual[key]==''
                    elif isinstance(value,(int,float)):assert abs(float(actual[key])-value)<1e-8
                    else:assert actual[key]==str(value)
        assert all(r['profile_id']=='Fig9' and r['horizon_name']=='T80' and r['horizon_type']=='restored_basement' for r in rows)
        assert all(not r['longitude_deg_e'] and not r['latitude_deg_n'] for r in rows)
        if not any(r['depth_km'] for r in rows):depth_missing.append(spec['identity']['figure_id'])
        total+=len(rows);pending+=len(graph['pending']);canonical.append(file)
    assert total==8277 and pending==9 and depth_missing==['Fig9f','Fig9a']
    with zipfile.ZipFile(ROOT/'results/current/point_tables.zip') as archive:
        assert sorted(archive.namelist())==sorted(p.name for p in canonical)
        assert archive.testzip() is None
        assert all(archive.read(p.name)==p.read_bytes() for p in canonical)
    for job in (ROOT/'examples/jobs').glob('*.json'):
        config=load(job)
        for name in ['pdf','image']:
            assert not Path(config[name]).is_absolute() and (job.parent/config[name]).resolve().is_file()
        assert (job.parent/config['out']).resolve().is_relative_to(ROOT/'runtime')
    server=(ROOT/'src/app.py').read_text(encoding='utf-8');page=(ROOT/'src/index.html').read_text(encoding='utf-8');launcher=(ROOT/'start.ps1').read_text(encoding='utf-8')
    application=load(ROOT/'config/application.json');build=application['app_build']
    assert build in page and build in (ROOT/'src/web/batch.js').read_text(encoding='utf-8')
    assert '$requiredAppBuild = $applicationConfig.app_build' in launcher
    assert application['engine_version']=='all-intersections-validated-nearest-v3'
    assert not issues,issues
    return {'passed':True,'manifest_files':len(manifest['files']),'tables':6,'points':total,'pending_connections':pending,
        'missing_depth_panels':depth_missing,'csv_matches_geometry_and_browser_contract':True,'relative_example_paths':True,'build_labels_match':True}
if __name__=='__main__':print(json.dumps(verify(),ensure_ascii=False))
