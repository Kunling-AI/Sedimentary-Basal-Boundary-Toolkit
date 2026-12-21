"""Evidence-based panel axes, depth preference and PDF orchestration regressions."""
from pathlib import Path
import csv
import json
import sys
import tempfile
import types
import unittest
from unittest import mock
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from services import panel_policy,pdf_document,axis_types

TEST_ROOT=ROOT/'runtime/tests/panel_policy'
TEST_ROOT.mkdir(parents=True,exist_ok=True)
BOX=[100,50,500,250]


def text_line(text,left,right,top,bottom):
    return dict(text=text,x0=left,x1=right,top=top,bottom=bottom)


def source_figure(depth_unit='m',horizontal=True,time_axis=True):
    values=[0,1000,2000] if depth_unit=='m' else [0,1,2]
    lines=[text_line('Depth ('+depth_unit+')',40,98,170,190)]
    lines.extend(text_line(str(value),80,98,position-4,position+4)
                 for position,value in zip([50,150,250],values))
    if time_axis:
        lines.append(text_line('TWT (s)',505,560,170,190))
        lines.extend(text_line(str(value),510,530,position-4,position+4)
                     for position,value in zip([50,150,250],[0,1,2]))
    if horizontal:
        lines.append(text_line('Distance (km)',230,370,280,292))
        lines.extend(text_line(str(value),position-4,position+4,260,268)
                     for position,value in zip([100,300,500],[0,10,20]))
    return dict(figure_id='Fig3',page=2,figure_kind='interpreted_time_section',
                caption='Fig. 3. Seismic profile and interpreted geological section.',
                image='figure.png',page_image='figure.png',render_scale=[1,1],crop_bbox_px=[0,0,600,360],
                render_dpi=72,rendered_page_size=[600,360],figure_text_lines_pt=lines)


def measured_section(root,ident,domain,positions,metadata=None,horizontal=True,pending=0,links=None,method='direct_depth',horizontal_source='source_pdf_panel_axis_text'):
    folder=root/ident;folder.mkdir(parents=True)
    identity=dict(paper_id='Source2026',profile_id='AB',source_stage='Present',
                  horizon_type='modern_basement',horizon_name='Tg',
                  metadata_evidence=dict(status='verified_source_panel_identity'))
    identity.update(metadata or {})
    identity.setdefault('source_stage_evidence',dict(value=identity['source_stage'],method='verified_source_stage_label'))
    calibration=dict(measurement_domain=domain)
    if horizontal:
        calibration['horizontal_axis_reading']=dict(unit='km',source=horizontal_source,
                                                     ticks=[[100,0],[300,5],[500,10]])
    if domain=='depth':
        calibration.update(depth_unit_km_confirmed=True,accepted_depth_ticks=[[50,0],[150,1],[250,2]],
                           depth_calibration_method='source_pdf_panel_depth_ticks')
    image_path=folder/'input.png';Image.new('RGB',(2,2),'white').save(image_path)
    config=dict(image=str(image_path.resolve()),export_metadata=identity,automatic_calibration=calibration)
    (folder/'job.json').write_text(json.dumps(config),encoding='utf-8')
    with (folder/'points.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=['chainage_km','depth_km','twt_ms','depth_method','notes'])
        writer.writeheader()
        for index,position in enumerate(positions):
            writer.writerow(dict(chainage_km=position,depth_km=position/5 if domain=='depth' else '',
                                 twt_ms=position*100 if domain=='time' else '',
                                 depth_method=method if domain=='depth' else '',notes=f'node_id=N{index}'))
    if links is None:
        links=[(index,index+1,True,'validated') for index in range(len(positions)-1)]
    graph=dict(nodes=[dict(node_id=f'N{index}',pixel_x=position*40,pixel_y=3+position*20)
                      for index,position in enumerate(positions)],
               edges=[dict(from_node=f'N{start}',to_node=f'N{end}',accepted=accepted,status=status)
                      for start,end,accepted,status in links])
    (folder/'graph.json').write_text(json.dumps(graph),encoding='utf-8')
    (folder/'point_table_export.json').write_text(json.dumps(dict(spec=dict(filename='points.csv'))),encoding='utf-8')
    return dict(id=ident,status='done',source_figure_id='Fig3',source_pdf_page=2,
                summary=dict(valid_point_count=len(positions),pending_connection_count=pending,
                             point_table=dict(filename='points.csv')))


class PanelPolicyTests(unittest.TestCase):
    def test_vertical_pdf_units_and_short_restoration_frames(self):
        from reportlab.pdfgen import canvas
        from paper_import.discovery import discover
        with self.temporary() as tmp:
            path=Path(tmp)
            pdf=path/'axes.pdf'
            doc=canvas.Canvas(str(pdf),pagesize=(600,800))
            doc.setFont('Helvetica',6)
            for y,h,label,angle in [(600,80,'Depth (km)',90),(555,20,'TWT (s)',90),
                                      (510,20,'TWT (ms)',-90)]:
                doc.rect(90,y,200,h)
                doc.saveState()
                doc.translate(71,y+h/2)
                doc.rotate(angle)
                doc.drawCentredString(0,0,label)
                doc.restoreState()
                for i in range(3):
                    doc.drawRightString(87,y+h-i*h/2-2,str(i))
            # A matching legend rectangle has no axis and must be ignored.
            doc.rect(90,470,200,20)
            doc.setFont('Helvetica',9)
            doc.drawString(45,450,'Fig. 8. Balanced cross-section of the basin.')
            doc.save()
            figure=discover(pdf,path/'results')['selected_figures'][0]
            with Image.open(path/'results'/figure['image']) as image:
                boxes=pdf_document.plan_figure(figure,image,pdf_document.figure_tools())
            self.assertEqual(len(boxes),3)
            for box,unit in zip(boxes,('km','s','ms')):
                depth,_,report=panel_policy.enrich_calibration(figure,box,(None,None,{}))
                if unit=='km':
                    self.assertEqual(report['measurement_domain'],'depth')
                    self.assertEqual([v for _,v in depth],[0,1,2])
                else:
                    self.assertIsNone(depth)
                    self.assertEqual(report['printed_time_axis']['unit'],unit)
                    ticks=report['printed_time_axis']['ticks_figure_px']
                    self.assertEqual([v for _,v in ticks],[0,1,2])
                    self.assertAlmostEqual(ticks[0][0],box[1],delta=.1)

    def test_frame_does_not_imply_zero_or_units(self):
        nums=[text_line(str(i),80,96,y-3,y+3) for i,y in enumerate([52,151,250],1)]
        self.assertIsNone(panel_policy.axis_reading(nums,BOX,'time',framed=True))
        result=panel_policy.axis_reading(nums+[text_line('TWT (s)',45,67,70,200)],BOX,'time',framed=True)
        self.assertEqual(result['ticks'][0],[52,1])
        self.assertNotIn('zero_reference',result)

    def temporary(self):
        return tempfile.TemporaryDirectory(dir=TEST_ROOT)

    def test_isolated_depth_endpoints_do_not_replace_a_continuous_time_path(self):
        with self.temporary() as temp:
            root=Path(temp)
            sections=[measured_section(root,'section_01','depth',[0,10],links=[]),
                      measured_section(root,'section_02','time',[0,10])]
            panel_policy.select_depth_sources(root,sections)
            self.assertTrue(sections[1]['measurement_selection']['preferred'])

    def test_native_depth_axis_wins_over_time_and_meters_become_kilometers(self):
        figure=source_figure()
        depth,scale,evidence=panel_policy.enrich_calibration(figure,BOX,(None,None,{}))
        self.assertEqual(depth,[[50,0],[150,1],[250,2]])
        self.assertEqual(evidence['measurement_domain'],'depth')
        self.assertEqual(evidence['depth_axis_source_unit'],'m')
        self.assertTrue(evidence['depth_unit_km_confirmed'])
        self.assertEqual(evidence['printed_time_axis']['unit'],'s')
        self.assertEqual(scale['scale_bar_km'],20)
        self.assertAlmostEqual(scale['x_origin_px'],100)

    def test_pdf_scale_and_figure_crop_preserve_axis_pixel_positions(self):
        figure=source_figure(depth_unit='km')
        figure.update(render_scale=[2,3],crop_bbox_px=[40,60,1240,1140])
        figure['figure_text_lines_pt']=[
            text_line(line['text'],(line['x0']+40)/2,(line['x1']+40)/2,
                      (line['top']+60)/3,(line['bottom']+60)/3)
            for line in figure['figure_text_lines_pt']]
        depth,scale,evidence=panel_policy.enrich_calibration(figure,BOX,(None,None,{}))
        self.assertEqual(depth,[[50,0],[150,1],[250,2]])
        self.assertEqual(scale['scale_bar_px'],[100,500])
        config=dict(automatic_calibration=evidence,
                    image_provenance=dict(panel_crop_in_figure_px=[97,47,504,254]))
        calibration=panel_policy.direct_depth_calibration(config)
        self.assertEqual(calibration['ticks_px'],[[3,0],[103,1],[203,2]])
        slope,intercept=calibration['linear_fit_km']
        self.assertAlmostEqual(slope*103+intercept,1)

    def test_depth_remains_available_without_a_horizontal_scale(self):
        figure=source_figure(horizontal=False)
        depth,scale,evidence=panel_policy.enrich_calibration(figure,BOX,(None,None,{}))
        self.assertIsNone(scale)
        self.assertEqual(evidence['measurement_domain'],'depth')
        calibration=panel_policy.direct_depth_calibration(dict(automatic_calibration=evidence))
        self.assertEqual(calibration['ticks_px'],depth)
        self.assertEqual(calibration['output_unit'],'km')

    def test_horizontal_origin_follows_nonzero_labels_and_conflicts_are_rejected(self):
        figure=source_figure(horizontal=False)
        bottom=[text_line('Distance (km)',230,370,280,292)]
        bottom.extend(text_line(str(value),position-4,position+4,260,268)
                      for position,value in zip([100,300,500],[20,30,40]))
        figure['figure_text_lines_pt']+=bottom
        _,scale,_=panel_policy.enrich_calibration(figure,BOX,(None,None,{}))
        self.assertAlmostEqual(scale['x_origin_px'],-300)
        self.assertAlmostEqual(scale['km_per_px'],.05)
        figure['figure_text_lines_pt']+= [text_line('Distance (km)',230,370,9,19)]
        figure['figure_text_lines_pt']+= [text_line(str(value),position-4,position+4,32,40)
                      for position,value in zip([100,300,500],[0,10,20])]
        self.assertIsNone(panel_policy.enrich_calibration(figure,BOX,(None,None,{}))[1])

    def test_uploaded_figure_split_uses_its_own_crop_origin_for_depth(self):
        _,_,evidence=panel_policy.enrich_calibration(source_figure(horizontal=False),BOX,(None,None,{}))
        config=dict(automatic_calibration=evidence,
                    image_provenance=dict(source_kind='automatic_figure_split',crop_origin_px=[97,47]))
        calibration=panel_policy.direct_depth_calibration(config)
        slope,intercept=calibration['linear_fit_km']
        self.assertAlmostEqual(slope*103+intercept,1)

    def test_unknown_panels_do_not_fabricate_units_or_geological_identity(self):
        figure=dict(figure_kind='other_section',figure_text_lines_pt=[],render_scale=[1,1],crop_bbox_px=[0,0])
        depth,scale,evidence=panel_policy.enrich_calibration(figure,BOX,(None,None,{}))
        self.assertIsNone(depth)
        self.assertIsNone(scale)
        self.assertEqual(evidence['measurement_domain'],'unknown')
        policy=panel_policy.describe(figure,BOX,evidence)
        self.assertEqual(policy['target_status'],'requires_geological_identity_review')
        self.assertTrue(policy['conversion_requires_confirmation'])
        self.assertIsNone(panel_policy.direct_depth_calibration(dict(automatic_calibration=evidence)))

    def test_physical_property_and_auxiliary_panels_require_review(self):
        for label,expected in [('Velocity perturbation (%)','physical_property_or_model_panel'),
                               ('Plastic strain','physical_property_or_model_panel'),
                               ('Gravity anomaly (mGal)','auxiliary_curve_panel'),
                               ('Reduced time record section','record_or_travel_time_panel')]:
            with self.subTest(label=label):
                figure=dict(figure_kind='seismic_section',render_scale=[1,1],crop_bbox_px=[0,0],
                            figure_text_lines_pt=[text_line(label,150,350,100,115)])
                policy=panel_policy.describe(figure,BOX,dict(measurement_domain='unknown'))
                self.assertEqual(policy['panel_kind'],expected)
                self.assertEqual(policy['extraction_route'],'review_required')
                self.assertTrue(policy['blocked_reason'])

    def test_inconsistent_depth_axes_and_ticks_from_another_panel_are_not_accepted(self):
        figure=source_figure(depth_unit='km',horizontal=False,time_axis=False)
        figure['figure_text_lines_pt'].append(text_line('Depth (km)',505,560,170,190))
        figure['figure_text_lines_pt'].extend(text_line(str(value),510,530,position-4,position+4)
                                            for position,value in zip([50,150,250],[0,2,4]))
        depth,_,evidence=panel_policy.enrich_calibration(figure,BOX,(None,None,{}))
        self.assertIsNone(depth)
        self.assertEqual(evidence['measurement_domain'],'unknown')
        depth,_,evidence=panel_policy.enrich_calibration(source_figure(),[100,350,500,550],(None,None,{}))
        self.assertIsNone(depth)
        self.assertEqual(evidence['measurement_domain'],'unknown')

    def test_mixed_panels_require_labels_and_keep_raw_or_simulated_data_out_of_material_routing(self):
        caption='Fig. 3. (a) Original seismic profile. (b) Interpreted geological section. (c) Numerical model.'
        for label,blocked in [('(a)',True),('(b)',False),('(c)',True),('',True)]:
            with self.subTest(label=label):
                figure=dict(caption=caption,figure_kind='seismic_section',selection_evidence=dict(mixed_section=True),
                            render_scale=[1,1],crop_bbox_px=[0,0],
                            figure_text_lines_pt=[text_line(label,110,130,60,75)] if label else [])
                policy=panel_policy.describe(figure,BOX,dict(measurement_domain='unknown'))
                self.assertEqual(bool(policy['blocked_reason']),blocked)
        figure=dict(figure_kind='seismic_section',render_scale=[1,1],crop_bbox_px=[0,0],
                    figure_text_lines_pt=[text_line('Velocity perturbation (%)',40,98,100,115)])
        policy=panel_policy.describe(figure,BOX,dict(measurement_domain='unknown'))
        self.assertEqual(policy['panel_kind'],'physical_property_or_model_panel')

    def test_reduced_or_one_way_times_and_stage_ages_are_not_twt_axes(self):
        for label in ['Reduced TWT (s)','Reduction time (s)','OWT (ms)','单程时间 (s)',
                      '折合走时 (s)','约化时间 (s)','Present 0 Ma','Age 12 Ma']:
            with self.subTest(label=label):
                self.assertIsNone(axis_types.time_unit(label))
        self.assertEqual(axis_types.time_unit('TWT (ms)'),'ms')

    def test_preferred_specs_only_omit_explicitly_superseded_sections(self):
        with self.temporary() as tmp:
            root=Path(tmp)
            specs=[root/name/'point_table_export.json' for name in ['section_01','section_02','section_03']]
            self.assertEqual(panel_policy.preferred_specs(root,specs),specs)
            (root/'batch.json').write_text(json.dumps(dict(sections=[
                dict(id='section_01',measurement_selection=dict(preferred=True,domain='depth')),
                dict(id='section_02',measurement_selection=dict(preferred=False,domain='time'))])),encoding='utf-8')
            self.assertEqual(panel_policy.preferred_specs(root,specs),[specs[0],specs[2]])

    def test_same_verified_profile_stage_horizon_prefers_complete_direct_depth(self):
        with self.temporary() as tmp:
            root=Path(tmp)
            depth=measured_section(root,'depth','depth',[0,5,10])
            time=measured_section(root,'time','time',[1,5,9])
            decisions=panel_policy.select_depth_sources(root,[depth,time])
            self.assertTrue(depth['measurement_selection']['preferred'])
            self.assertFalse(time['measurement_selection']['preferred'])
            self.assertEqual(time['measurement_selection']['preferred_section_id'],'depth')
            self.assertEqual(len(decisions),2)
            self.assertTrue((root/'time/points.csv').is_file())

    def test_different_identity_or_unverified_horizontal_origin_keeps_time(self):
        cases=[
            ('different_stage',dict(metadata=dict(source_stage='33 Ma'))),
            ('different_profile',dict(metadata=dict(profile_id='CD'))),
            ('different_horizon',dict(metadata=dict(horizon_name='Moho'))),
            ('uncertain_identity',dict(metadata=dict(metadata_evidence=dict(status='caption_requires_review')))),
            ('missing_horizon',dict(metadata=dict(horizon_name=''))),
            ('unverified_stage',dict(metadata=dict(source_stage_evidence=dict(value='Present',method='ocr_only')))),
            ('missing_horizontal_axis',dict(horizontal=False)),
            ('ocr_horizontal_axis',dict(horizontal_source='local_ocr_panel_axis_text_requires_review')),
        ]
        for name,options in cases:
            with self.subTest(case=name),self.temporary() as tmp:
                root=Path(tmp)
                depth=measured_section(root,'depth','depth',[0,5,10])
                time=measured_section(root,'time','time',[1,5,9],**options)
                panel_policy.select_depth_sources(root,[depth,time])
                self.assertTrue(time['measurement_selection']['preferred'])

    def test_source_changes_or_manual_edits_restore_the_time_alternative(self):
        cases=[('section_01','job.json'),('section_02','points.csv'),('section_01','graph.json'),('section_01','input.png')]
        for section_id,filename in cases:
            with self.subTest(source=section_id,file=filename),self.temporary() as tmp:
                root=Path(tmp)
                depth=measured_section(root,'section_01','depth',[0,5,10])
                time=measured_section(root,'section_02','time',[1,5,9])
                sections=[depth,time]
                panel_policy.select_depth_sources(root,sections)
                (root/'batch.json').write_text(json.dumps(dict(sections=sections)),encoding='utf-8')
                specs=[root/section['id']/'point_table_export.json' for section in sections]
                self.assertEqual(panel_policy.preferred_specs(root,specs),[specs[0]])
                for changed in [('section_01',),('section_02',)]:
                    self.assertEqual(panel_policy.preferred_specs(root,specs,changed_sections=changed),specs)
                with (root/section_id/filename).open('ab') as stream:
                    stream.write(b'\n')
                self.assertEqual(panel_policy.preferred_specs(root,specs),specs)

    def test_partial_depth_extent_internal_gaps_or_unconfirmed_connections_keep_time(self):
        cases=[
            ('shorter_depth',[2,5,8],{}),
            ('unconnected_depth',[0,4,6,10],dict(links=[(0,1,True,'validated'),(2,3,True,'validated')])),
            ('rejected_gap_bridge',[0,4,6,10],dict(links=[(0,1,True,'validated'),(1,2,False,'validated'),(2,3,True,'validated')])),
            ('pending_connections',[0,5,10],dict(pending=1)),
            ('converted_depth',[0,5,10],dict(method='velocity_conversion')),
        ]
        for name,positions,options in cases:
            with self.subTest(case=name),self.temporary() as tmp:
                root=Path(tmp)
                depth=measured_section(root,'depth','depth',positions,**options)
                time=measured_section(root,'time','time',[1,5,9])
                panel_policy.select_depth_sources(root,[depth,time])
                self.assertTrue(time['measurement_selection']['preferred'])

    def test_separate_figures_and_pages_are_not_assumed_to_share_distance_origins(self):
        for key,value in [('source_figure_id','Fig4'),('source_pdf_page',3)]:
            with self.subTest(field=key),self.temporary() as tmp:
                root=Path(tmp)
                depth=measured_section(root,'depth','depth',[0,5,10])
                time=measured_section(root,'time','time',[1,5,9]);time[key]=value
                panel_policy.select_depth_sources(root,[depth,time])
                self.assertTrue(time['measurement_selection']['preferred'])

    def test_native_twt_export_keeps_milliseconds_and_leaves_depth_empty(self):
        for unit,values in [('s',[0,1,2]),('ms',[0,1000,2000])]:
            with self.subTest(unit=unit),self.temporary() as tmp:
                root=Path(tmp);measured_section(root,'time','time',[0,5,10])
                folder=root/'time';config=json.loads((folder/'job.json').read_text(encoding='utf-8'))
                config['image_provenance']=dict(panel_crop_in_figure_px=[97,47,504,254])
                config['automatic_calibration']['printed_time_axis']=dict(
                    unit=unit,ticks_figure_px=list(map(list,zip([50,150,250],values))),
                    source='source_pdf_panel_axis_text')
                panel_policy.write_time_observations(folder,config)
                with (folder/'points.csv').open(encoding='utf-8-sig',newline='') as stream:
                    rows=list(csv.DictReader(stream))
                self.assertEqual([float(row['twt_ms']) for row in rows],[0,1000,2000])
                self.assertTrue(all(row['depth_km']=='' and row['depth_method']=='' for row in rows))
                self.assertTrue(all('awaiting_explicit_confirmation' in row['notes'] for row in rows))

    def test_time_axis_does_not_overwrite_an_independent_direct_depth_measurement(self):
        with self.temporary() as tmp:
            root=Path(tmp);measured_section(root,'depth','depth',[0,5,10])
            folder=root/'depth';config=json.loads((folder/'job.json').read_text(encoding='utf-8'))
            config['automatic_calibration']['printed_time_axis']=dict(
                unit='s',ticks_figure_px=[[50,0],[150,1],[250,2]],source='source_pdf_panel_axis_text')
            before=(folder/'points.csv').read_bytes()
            panel_policy.write_time_observations(folder,config)
            self.assertEqual((folder/'points.csv').read_bytes(),before)

    def test_pdf_import_uses_native_depth_despite_time_section_figure_classification(self):
        with self.temporary() as tmp:
            root=Path(tmp);pdf=root/'paper.pdf';pdf.write_bytes(b'%PDF-1.4\nmock source')
            captured=[];events=[]
            def discovery(source,out,*args,**kwargs):
                figure=source_figure()
                Image.new('RGB',(600,360),'white').save(out/'figure.png')
                return dict(pdf_name='paper.pdf',pdf_sha256='f'*64,page_count=2,pages=[],
                            candidates=[dict(figure,selected=True,selection_reason='Observed source panel')],
                            selected_figures=[figure],selected_count=1,blocked_count=0,
                            search_incomplete=False,metadata={})
            def execute(path,job,folder,**kwargs):
                captured.append(job)
                kwargs['progress'](dict(kind='heartbeat',heartbeat=True,operation_elapsed_seconds=5))
                with (folder/'points.csv').open('w',newline='',encoding='utf-8') as stream:
                    writer=csv.writer(stream);writer.writerow(['chainage_km','depth_km','depth_method'])
                    writer.writerow([0,0,'direct_depth']);writer.writerow([20,2,'direct_depth'])
                metadata=dict(valid_point_count=2,pending_connection_count=0,
                              point_table=dict(filename='points.csv'))
                (folder/'run_metadata.json').write_text(json.dumps(metadata),encoding='utf-8')
            tools=types.SimpleNamespace(
                detect_panels=lambda image:([BOX],'detected_source_frames'),
                known_depth_axis_spec=lambda *args:None,
                infer_calibration=lambda *args:(None,None,{}),
                apply_shared_figure_depth_axis=lambda calibrations,boxes:(calibrations,None))
            tables=types.SimpleNamespace(KNOWN_PDF_COPIES=set(),distance_scale=panel_policy.table_tools().distance_scale,
                verified_figure_metadata=lambda *args:None,stage=lambda value:value or 'uncertain')
            with mock.patch.object(pdf_document,'discover',side_effect=discovery), \
                 mock.patch.object(pdf_document,'figure_tools',return_value=tools), \
                 mock.patch.object(pdf_document,'table_tools',return_value=tables), \
                 mock.patch.object(pdf_document,'execute',side_effect=execute), \
                 mock.patch.object(pdf_document,'package_result'):
                result=pdf_document.run(pdf,root/'job','Native source depth',progress=events.append)
            self.assertEqual(result['success_count'],1)
            job,=captured
            self.assertEqual(job['export_metadata']['source_type'],'depth_section')
            self.assertEqual(job['automatic_calibration']['measurement_domain'],'depth')
            self.assertEqual(job['coordinate_units'],'km')
            self.assertEqual(job['calibration']['depth_ticks'],[[3,0],[103,1],[203,2]])
            self.assertTrue(job['panel_policy']['conversion_requires_confirmation'])
            extraction=[event for event in events if event['stage']=='extraction']
            self.assertEqual(extraction[0]['current'],0)
            self.assertEqual(extraction[-1]['current'],1)
            self.assertTrue(all(event['total']==1 for event in extraction))
            self.assertEqual(next(event for event in extraction if event.get('heartbeat'))['current'],0)
            self.assertEqual(events[-1]['stage'],'packaging')
            self.assertEqual(events[-1]['current'],events[-1]['total'])

    def test_time_figure_calibration_failure_records_each_panel_and_matches_progress(self):
        for boxes in ([[100,50,500,150],[100,200,500,300]],[]):
            with self.subTest(panel_count=len(boxes)),self.temporary() as tmp:
                root=Path(tmp);pdf=root/'paper.pdf';pdf.write_bytes(b'%PDF-1.4\nmock source');events=[]
                def discovery(source,out,*args,**kwargs):
                    figure=source_figure();figure['time_figure']='verified_time_fixture'
                    Image.new('RGB',(600,360),'white').save(out/'figure.png')
                    return dict(pdf_name='paper.pdf',pdf_sha256='f'*64,page_count=2,pages=[],metadata={},
                                candidates=[dict(figure,selected=True,selection_reason='Verified time figure')],
                                selected_figures=[figure],selected_count=1,blocked_count=0,search_incomplete=False)
                tools=types.SimpleNamespace(detect_panels=lambda image:(boxes,'detected_source_frames'))
                tables=types.SimpleNamespace(KNOWN_PDF_COPIES=set())
                with mock.patch.object(pdf_document,'discover',side_effect=discovery), \
                     mock.patch.object(pdf_document,'figure_tools',return_value=tools), \
                     mock.patch.object(pdf_document,'table_tools',return_value=tables), \
                     mock.patch.object(pdf_document,'panel_calibrations',side_effect=ValueError('Printed ticks do not match these panels')), \
                     mock.patch.object(pdf_document,'execute') as execute, \
                     mock.patch.object(pdf_document,'package_result'):
                    result=pdf_document.run(pdf,root/'job','Failed calibrated panels',progress=events.append)
                expected=max(1,len(boxes));self.assertEqual(result['section_count'],expected);self.assertEqual(result['success_count'],0)
                self.assertEqual([section['id'] for section in result['sections']],[f'section_{index:02d}' for index in range(1,expected+1)])
                self.assertEqual([section['box_px'] for section in result['sections']],boxes or [None])
                self.assertTrue(all(section['status']=='failed' and section['source_pdf_page']==2 and section['source_figure_id']=='Fig3' for section in result['sections']))
                self.assertTrue(all(section['reason']=='Printed ticks do not match these panels' for section in result['sections']))
                progress=next(event for event in events if event['stage']=='extraction')
                self.assertEqual(progress['failed_count'],result['section_count'])
                if boxes:
                    self.assertEqual(progress['current'],expected);self.assertEqual(progress['total'],expected)
                else:
                    self.assertIsNone(progress['current']);self.assertIsNone(progress['total']);self.assertTrue(progress['indeterminate'])
                saved=json.loads((root/'job/results/batch.json').read_text(encoding='utf-8'))
                self.assertEqual(saved['section_count']-saved['success_count'],progress['failed_count'])
                execute.assert_not_called()


if __name__=='__main__':
    unittest.main()
