from pathlib import Path
import sys,json,csv,copy
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import point_table as pt
g=json.loads((root/'outputs/agent_example_v2/graph.json').read_text(encoding='utf-8'))
m=json.loads((root/'outputs/agent_example_v2/run_metadata.json').read_text(encoding='utf-8'))
cfg={'mode':'yu-fig9e'}
s=pt.build_spec(cfg,g,m);rows=pt.rows_for(g,s)
assert s['fields']==pt.FIELDS and len(s['fields'])==16
assert s['filename']=='Yu2026_Fig9e_Fig9_end_Liulang_Fm_restored_basement_chainage_km.csv'
assert s['identity']['profile_id']=='Fig9'
assert s['identity']['horizon_name']=='T80' and s['identity']['horizon_type']=='restored_basement'
assert s['metadata_evidence']['profile_id']['excluded_label']['value']=='F2'
assert s['metadata_evidence']['profile_id']['independent_line_code'] is None
assert len(rows)==len(g['nodes'])==1389
assert [r['point_id'] for r in rows]==[f'p{i:04d}' for i in range(1,len(rows)+1)]
for r,n in zip(rows,g['nodes']):
    assert n['node_id'] in r['notes'] and r['horizon_name']=='T80'
    assert r['longitude_deg_e'] is None and r['latitude_deg_n'] is None
    assert r['navigation_method']=='not_georeferenced'
    assert r['depth_method']=='direct_depth'
# The horizontal ruler can be reliable even when OCR failed for depth.
pixel=copy.deepcopy(g);pixel['calibration']['physical_calibrated']=False
mc=copy.deepcopy(m);mc['automatic_calibration']={'accepted_scale':{'scale_bar_px':[10,110],'scale_bar_km':10}}
mc['preparation']['frame_px']=[100,0,1400,800]
cs={'mode':'auto-raster','frame_px':[100,0,1400,800]}
sp=pt.build_spec(cs,pixel,mc);rr=pt.rows_for(pixel,sp)
assert sp['x_type']=='chainage_km' and all(r['depth_km'] is None and not r['depth_method'] for r in rr)
assert rr[0]['chainage_km']==round((pixel['nodes'][0]['pixel_x']-100)*.1,8)
mc.pop('automatic_calibration');sn=pt.build_spec(cs,pixel,mc)
assert sn['x_type']=='x_normalized' and sn['fields'][8]=='x_normalized' and 'chainage_km' not in sn['fields']
assert pt.rows_for(pixel,sn)[0]['x_normalized']==round((pixel['nodes'][0]['pixel_x']-100)/1300,8)
# No TWT values are silently converted into depth.
st=pt.build_spec({'export_metadata':{'source_type':'time_section'}},g,m)
assert st['depth_km_per_px'] is None
assert pt.stage('Before Longjing Fm.')=='before_Longjing_Fm'
assert pt.stage('After Longjing Fm.')=='after_Longjing_Fm'
assert pt.stage('Now')=='present'
# Known-paper cross-figure evidence replaces stale machine placeholders only
# after exact paper/image verification. It must not leak to unknown papers.
context={'_verified_yu_fig9':'figure9','paper_id':'Yu2026','profile_id':'profile01',
         'horizon_name':'','horizon_type':'uncertain_boundary','profile_note':'old','horizon_note':'old'}
for i,panel in enumerate('fedcba',1):
    result=pt.section_context(context,i,{})
    assert result['profile_id']=='Fig9' and result['figure_id']=='Fig9'+panel
    assert result['horizon_name']=='T80' and result['horizon_type']=='restored_basement'
    assert result['source_stage']==pt.STAGES[panel]
    assert 'old' not in result['horizon_note']
unknown=pt.section_context({},2,{})
assert unknown['profile_id']=='profile_uncertain' and 'horizon_name' not in unknown
generic=pt.build_spec({'export_metadata':unknown},g,m)
assert generic['identity']['profile_id']=='profile_uncertain'
assert generic['identity']['horizon_name']=='' and generic['identity']['horizon_type']=='uncertain_boundary'
assert not generic['metadata_evidence']
for typ in ['basement','guessed']:
    try:pt.build_spec({'export_metadata':{'horizon_type':typ}},g,m);raise AssertionError(typ)
    except ValueError:pass
# Coordinates are paired; moving a point invalidates its previous navigation.
gn=copy.deepcopy(g);gn['nodes']=gn['nodes'][:3]
for n in gn['nodes']:n.update(longitude_deg_e=122.,latitude_deg_n=30.)
gn['nodes'][1]['latitude_deg_n']=None;gn['nodes'][2]['manual_modified']=True
ns=pt.build_spec({'export_metadata':{'navigation_evidence':'survey.csv','navigation_method':'raw_navigation'}},gn,m)
nr=pt.rows_for(gn,ns)
assert nr[0]['longitude_deg_e']==122 and nr[0]['navigation_method']=='raw_navigation'
assert all(r['longitude_deg_e'] is None and r['latitude_deg_n'] is None for r in nr[1:])
report={'schema_fields':16,'native_rows':len(rows),'no_node_discarded':True,'independent_x_and_depth_calibration':True,
        'normalized_column_renamed':True,'unknown_horizon_not_assumed_basement':True,'geographic_pairs_and_movement':True,'before_after_preserved':True,
        'verified_cross_figure_T80':True,'fault_F2_not_used_as_profile':True,'stale_metadata_corrected':True,'unknown_paper_not_given_known_labels':True}
(root/'work/point_table_tests.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
