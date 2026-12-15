from pathlib import Path
import sys,json,csv,copy
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'src/engine'))
(root/'runtime/tests').mkdir(parents=True,exist_ok=True)
import point_table as pt
g=json.loads((root/'results/native_reference/graph.json').read_text(encoding='utf-8'))
m=json.loads((root/'results/native_reference/run_metadata.json').read_text(encoding='utf-8'))
cfg={'mode':'yu-fig9e'}
s=pt.build_spec(cfg,g,m);rows=pt.rows_for(g,s)
assert s['fields']==pt.FIELDS and len(s['fields'])==17
assert s['fields'][8:13]==['chainage_km','x_type','depth_method','twt_ms','depth_km']
assert s['filename']=='Yu2026_Fig9_Fig9_end_Liulang_Fm_restored_basement_chainage_km.csv'
assert s['identity']['profile_id']=='Fig9'
assert s['identity']['horizon_name']=='T80' and s['identity']['horizon_type']=='restored_basement'
assert s['metadata_evidence']['profile_id']['excluded_label']['value']=='F2'
assert s['metadata_evidence']['profile_id']['independent_line_code'] is None
assert len(rows)==len(g['nodes'])==1389
assert [r['point_id'] for r in rows]==[f'p{i:04d}' for i in range(1,len(rows)+1)]
ordered=sorted(g['nodes'],key=lambda n:(n['pixel_x'],n['pixel_y'],n['node_id']))
assert all(a['pixel_x']<=b['pixel_x'] for a,b in zip(ordered,ordered[1:]))
for r,n in zip(rows,ordered):
    assert n['node_id'] in r['notes'] and r['horizon_name']=='T80'
    assert r['longitude_deg_e'] is None and r['latitude_deg_n'] is None
    assert r['navigation_method']=='not_georeferenced'
    assert r['depth_method']=='direct_depth'
# A ruler supplies scale and the plot frame supplies the origin.
pixel=copy.deepcopy(g);pixel['calibration']['physical_calibrated']=False
mc=copy.deepcopy(m);mc['automatic_calibration']={'accepted_scale':{'scale_bar_px':[10,110],'scale_bar_km':10}}
mc['preparation']['frame_px']=[100,0,1400,800]
cs={'mode':'auto-raster','frame_px':[100,0,1400,800]}
sp=pt.build_spec(cs,pixel,mc);rr=pt.rows_for(pixel,sp)
assert sp['x_type']=='chainage_km' and sp['x_left_px']==100
assert all(r['chainage_km'] is not None and r['depth_km'] is None for r in rr)
offset_meta=copy.deepcopy(mc)
offset_meta['automatic_calibration']['accepted_scale']['x_origin_px']=-200
offset_meta['automatic_calibration']['accepted_scale']['source']='source_pdf_panel_distance_ticks'
offset_config=dict(cs,image_provenance={'panel_crop_in_figure_px':[97,47,1400,800]})
offset_spec=pt.build_spec(offset_config,pixel,offset_meta)
assert offset_spec['x_left_px']==100
assert pt.rows_for(pixel,offset_spec)[0]['chainage_km']==round((min(n['pixel_x'] for n in pixel['nodes'])-offset_spec['x_left_px'])*.1,8)
# A reliable km depth axis is valid without a horizontal scale; chainage stays blank.
depth_meta=copy.deepcopy(m);depth_meta['automatic_calibration']={'depth_unit_km_confirmed':True,'accepted_depth_ticks':[[30,0],[130,5]]}
depth_cfg={'mode':'auto-raster','frame_px':[100,0,1400,800],'image_provenance':{'panel_crop_in_figure_px':[0,10,1500,810]}}
sd=pt.build_spec(depth_cfg,pixel,depth_meta);dr=pt.rows_for(pixel,sd)
assert sd['x_type']=='unscaled_pending_review' and abs(sd['depth_km_per_px']-.05)<1e-12 and abs(sd['depth_zero_px'])<1e-12
assert all(r['chainage_km'] is None for r in dr)
assert all(r['depth_km'] is not None and r['depth_method']=='direct_depth' for r in dr)
legacy=copy.deepcopy(m)
legacy['automatic_calibration']={'accepted_scale':{'scale_bar_px':[10,110],'scale_bar_km':10},
    'accepted_depth_ticks':[[100,0],[200,2]],'depth_unit_km_confirmed':True,
    'depth_calibration_method':'shared_figure_depth_axis_from_verified_ticks'}
legacy_spec=pt.build_spec({'image_provenance':{'source_kind':'automatic_figure_split'}},g,legacy)
assert all(r['depth_km'] is None and r['chainage_km'] is not None for r in pt.rows_for(g,legacy_spec))
# Shared figure ticks can have slight row jitter after PDF rasterization.  This
# real-world spacing pattern (35.5 px then 32.5 px for 2.5 km steps) must still
# populate depth when the horizontal scale is absent.
jitter_meta=copy.deepcopy(m);jitter_meta['automatic_calibration']={'depth_unit_km_confirmed':True,'accepted_depth_ticks':[[417,0],[452.5,2.5],[485,5]]}
jitter_cfg={'mode':'auto-raster','frame_px':[100,0,1400,800],'image_provenance':{'panel_crop_in_figure_px':[167,414,1398,560]}}
sj=pt.build_spec(jitter_cfg,pixel,jitter_meta);jr=pt.rows_for(pixel,sj)
assert sj['x_type']=='unscaled_pending_review' and sj['depth_km_per_px'] is not None
assert abs(sj['depth_km_per_px']-.0734817376269721)<1e-12
assert all(r['depth_km'] is not None and r['depth_method']=='direct_depth' for r in jr)
mc.pop('automatic_calibration');sn=pt.build_spec(cs,pixel,mc)
assert sn['x_type']=='unscaled_pending_review' and sn['fields'][8]=='chainage_km'
assert pt.rows_for(pixel,sn)[0]['chainage_km'] is None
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
    assert result['profile_id']=='Fig9' and result['figure_id']=='Fig9'
    assert result['horizon_name']=='T80' and result['horizon_type']=='restored_basement'
    assert result['source_stage']==pt.STAGES[panel]
    assert 'old' not in result['horizon_note']
unknown=pt.section_context({},2,{})
assert unknown['profile_id']=='profile_uncertain' and 'horizon_name' not in unknown
generic=pt.build_spec({'export_metadata':unknown},g,m)
assert generic['identity']['profile_id']=='profile_uncertain'
assert generic['identity']['horizon_name']=='' and generic['identity']['horizon_type']=='uncertain_boundary'
assert not generic['metadata_evidence']
for sha,figure,profile,horizon in [
    ('82e7d789e3bce63ace82ef9bf76e71f3ce58fc47b0490632b0e1828775d86cee','Fig10','96w181','TG'),
    ('129c7b95e70fa6d8b711630bea13f768df4a8d7cb3a422c428307df2f62e0ef4','Fig8','X4','Tg'),
    ('c760621338f15a97fd126063eb697c6be2c5c41028f8ecd921b43db0740d61fc','Fig21','Line 3','MB1')]:
    verified=pt.verified_figure_metadata(sha,figure)
    assert verified['profile_id']==profile and verified['horizon_name']==horizon
    assert verified['horizon_type']=='restored_basement'
assert not pt.verified_figure_metadata('0'*64,'Fig10').get('horizon_name')
assert pt.caption_profile_id('Fig. 10. Balanced cross section of line 96w181.')=='96w181'
assert pt.caption_profile_id('Fig. 19. Sequential restoration of Line 1.')=='Line 1'
for typ in ['basement','guessed']:
    try:pt.build_spec({'export_metadata':{'horizon_type':typ}},g,m);raise AssertionError(typ)
    except ValueError:pass
try:pt.build_spec({'export_metadata':{'depth_method':'relative_depth'}},g,m);raise AssertionError('relative_depth')
except ValueError:pass
# Coordinates are paired; moving a point invalidates its previous navigation.
gn=copy.deepcopy(g);gn['nodes']=gn['nodes'][:3]
for n in gn['nodes']:n.update(longitude_deg_e=122.,latitude_deg_n=30.)
gn['nodes'][1]['latitude_deg_n']=None;gn['nodes'][2]['manual_modified']=True
ns=pt.build_spec({'export_metadata':{'navigation_evidence':'survey.csv','navigation_method':'raw_navigation'}},gn,m)
nr=pt.rows_for(gn,ns)
assert nr[0]['longitude_deg_e']==122 and nr[0]['navigation_method']=='raw_navigation'
assert all(r['longitude_deg_e'] is None and r['latitude_deg_n'] is None for r in nr[1:])
report={'schema_fields':17,'native_rows':len(rows),'no_node_discarded':True,'independent_x_and_depth_calibration':True,
        'unscaled_chainage_blank':True,'unknown_horizon_not_assumed_basement':True,'geographic_pairs_and_movement':True,'before_after_preserved':True,
        'verified_cross_figure_T80':True,'fault_F2_not_used_as_profile':True,'stale_metadata_corrected':True,'unknown_paper_not_given_known_labels':True}
(root/'runtime/tests/point_table_tests.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
