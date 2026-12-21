"""Run the included checks; test artifacts go only into runtime/tests/."""
from pathlib import Path
import argparse,json,shutil,subprocess,sys,time
ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--node',type=Path);args=parser.parse_args()
    report_dir=ROOT/'runtime/tests';report_dir.mkdir(parents=True,exist_ok=True)
    checks=[('delivery_integrity',[sys.executable,'-X','utf8','-B',str(ROOT/'tools/verify_delivery.py')])]
    for name in ['test_boundaries.py','test_frame.py','test_fault_junctions.py','test_micro_bends.py','test_curvature.py','test_point_tables.py','test_routes.py','test_model_api.py','test_tool_catalog.py','test_bulk_import.py','test_structure.py','test_navigation.py','test_pdf_import.py','test_joint_export.py','test_profile_results.py','test_automatic_navigation.py','test_adaptive_preparation.py','test_time_depth.py','test_point_deletion.py','test_directional_sampling.py','test_export_layout.py','test_route_workflow.py','test_shared_boundary.py','test_review_confidence.py','test_boundary_connections.py','test_restoration_stage.py','test_chart_measurement.py']:
        checks.append((name,[sys.executable,'-X','utf8','-B',str(ROOT/'tests'/name)]))
    checks.append(('test_reference_curve.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_reference_curve.py')]))
    checks.append(('test_automatic_endpoints.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_automatic_endpoints.py')]))
    checks.append(('test_survey_location.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_survey_location.py')]))
    checks.append(('test_packaging.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_packaging.py')]))
    checks.append(('test_exposed_basement.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_exposed_basement.py')]))
    checks.append(('test_panel_policy.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_panel_policy.py')]))
    checks.append(('test_extraction_process.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_extraction_process.py')]))
    checks.append(('test_job_progress.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_job_progress.py')]))
    checks.append(('test_batch_loading.py',[sys.executable,'-X','utf8','-B',str(ROOT/'tests/test_batch_loading.py')]))
    for name in ['test_indexed_intersections.py','test_stroke_thickness.py','test_geometry_acceleration.py','test_annotation_ink.py']:
        checks.append((name,[sys.executable,'-X','utf8','-B',str(ROOT/'tests'/name)]))
    # These modules also run under discovery without a __main__ entry point.
    for name in ('test_framed_map.py', 'test_numbered_restorations.py', 'test_route_scale.py',
                 'test_zero_depth_ends.py', 'test_panel_contacts.py'):
        checks.append((name,[sys.executable,'-X','utf8','-B','-m','unittest','discover','-s','tests','-p',name]))
    node=args.node or shutil.which('node')
    if not node:
        candidate=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
        if candidate.is_file():node=candidate
    skipped=[]
    if node:
        for name in ['test_frontend.cjs','test_review.cjs','test_review_csv.cjs','test_model_ui.cjs','test_bulk_ui.cjs','test_navigation_ui.cjs','test_pdf_ui.cjs','test_profiles_ui.cjs','test_postprocess_ui.cjs','test_point_editor_ui.cjs','test_route_binding_ui.cjs','test_route_measurement_ui.cjs','test_endpoint_locator_ui.cjs']:
            checks.append((name,[str(node),str(ROOT/'tests'/name)]))
    else:skipped=['Node.js unavailable: frontend, review editing and review-CSV parity checks']
    if node:checks.append(('test_chart_graticule.cjs',[str(node),str(ROOT/'tests/test_chart_graticule.cjs')]))
    results=[]
    for name,command in checks:
        start=time.monotonic()
        try:
            completed=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace',
                                     timeout=300 if name=='test_packaging.py' else 180)
        except subprocess.TimeoutExpired:
            results.append(dict(name=name,passed=False,seconds=round(time.monotonic()-start,2),output='Timed out'))
            print('FAIL '+name+' (timeout)',flush=True)
            continue
        item={'name':name,'passed':completed.returncode==0,'seconds':round(time.monotonic()-start,2),
              'output':(completed.stdout+completed.stderr).strip()[-6000:]}
        results.append(item);print(('PASS ' if item['passed'] else 'FAIL ')+name,flush=True)
        if not item['passed']:print(item['output'],flush=True)
    report={'passed':all(r['passed'] for r in results),'checks':results,'skipped':skipped}
    (report_dir/'test_results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':report['passed'],'checks':len(results),'skipped':skipped,'report':'runtime/tests/test_results.json'},ensure_ascii=False))
    return 0 if report['passed'] else 1
if __name__=='__main__':raise SystemExit(main())
