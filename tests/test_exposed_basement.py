"""A frame-coincident exposed basement belongs to the left-to-right profile."""
from pathlib import Path
import copy,json,subprocess,sys,tempfile,unittest
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.exposed_basement import PDF_SHA,applicable,routes,apply_routes,complete
from services.results import table_tools,read_json
from services.postprocessing import PostprocessingService


def image(full=False,hatched=True):
    im=Image.new('RGB',(320,180),'white');d=ImageDraw.Draw(im);d.rectangle((5,5,314,174),outline=(60,60,60))
    if hatched:
        for x in range(16,310,18):
            for y in range(20,155,18):d.line((x-4,y,x+4,y),fill=(120,120,120));d.line((x,y-4,x,y+4),fill=(120,120,120))
    if not full:
        polygon=[(180,5),(314,5),(314,75),(220,45)]
        d.polygon(polygon,fill=(204,204,204));d.line(polygon+[polygon[0]],fill=(40,40,40))
    return im


def interior_image():
    im=Image.new('RGB',(420,240),'white');d=ImageDraw.Draw(im);d.rectangle((5,5,414,234),outline=(60,60,60))
    for x in range(16,410,18):
        for y in range(20,225,18):d.line((x-4,y,x+4,y),fill=(120,120,120));d.line((x,y-4,x,y+4),fill=(120,120,120))
    for polygon in [[(5,5),(160,5),(150,135),(110,110),(5,90)],[(250,5),(414,5),(414,80),(300,65),(260,25)]]:
        d.polygon(polygon,fill=(204,204,204));d.line(polygon+[polygon[0]],fill=(40,40,40))
    return im


def interior_graph():
    nodes=[dict(node_id=key,pixel_x=float(x),pixel_y=float(y)) for key,x,y in [('L',5,90),('A',150,135),('B',260,25),('R',414,80)]]
    return dict(nodes=nodes,edges=[dict(from_node=a,to_node=b,status='validated',accepted=True) for a,b in [('L','A'),('B','R')]],
                pending=[dict(from_node='A',to_node='B',status='pending_review'),dict(from_node='L',to_node='A',status='pending_review')])


def point_source(source,graph):
    import csv
    (source/'point_table_export.json').write_text(json.dumps(dict(spec=dict(filename='points.csv'))))
    with (source/'points.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=table_tools().FIELDS);writer.writeheader()
        for index,node in enumerate(graph['nodes'],1):writer.writerow(dict(point_id=f'p{index:04d}',notes='node_id='+node['node_id']))


class ExposedBoundaryTests(unittest.TestCase):
    def test_middle_exposed_interval_connects_both_original_ends_including_deep_vertical_contact(self):
        graph=interior_graph();observed=routes(np.asarray(interior_image()),[5,5,414,234],graph['nodes'])
        middle=[r for r in observed if r.get('start_node_id')=='A' and r.get('end_node_id')=='B']
        self.assertEqual(len(middle),1)
        result=apply_routes(graph,middle);nodes={n['node_id']:n for n in result['nodes']}
        adjacency={key:set() for key in nodes}
        for edge in result['edges']:adjacency[edge['from_node']].add(edge['to_node']);adjacency[edge['to_node']].add(edge['from_node'])
        reachable={'L'};queue=['L']
        while queue:
            for key in adjacency[queue.pop()]-reachable:reachable.add(key);queue.append(key)
        self.assertIn('R',reachable,'both curves must belong to the same validated component')
        self.assertTrue({'L','A','B','R'}<=nodes.keys())
        self.assertFalse(any(p['from_node']=='A' and p['to_node']=='B' for p in result['pending']))
        self.assertTrue(any(p['from_node']=='L' and p['to_node']=='A' for p in result['pending']),'unrelated review records remain')
        self.assertGreater(sum(175<n['pixel_x']<235 and n['pixel_y']==5 for n in nodes.values()),15)
        for change in middle[0]['anchor_adjustments']:self.assertLessEqual(float(np.linalg.norm(np.array(change['after_px'])-change['before_px'])),3)
        self.assertEqual(result['exposed_basement_audit']['interior_connection_count'],1)
        self.assertEqual(graph['nodes'][1]['pixel_y'],135,'input geometry remains unchanged')

    def test_existing_v51_horizontal_nodes_do_not_block_an_incremental_middle_connection(self):
        graph=interior_graph();old=dict(id='left',points_px=[[6,5],[30,5]],baseline_y=5,method='observed_exposed_basement')
        previous=apply_routes(graph,[old]);previous['exposed_basement_audit']['version']='exposed-basement-left-to-right-v1'
        old_nodes={n['node_id']:(n['pixel_x'],n['pixel_y']) for n in previous['nodes'] if n['node_id'].startswith('XB_')}
        observed=routes(np.asarray(interior_image()),[5,5,414,234],graph['nodes']);result=apply_routes(previous,observed)
        self.assertGreater(len(result['nodes']),len(previous['nodes']))
        self.assertEqual(old_nodes,{n['node_id']:(n['pixel_x'],n['pixel_y']) for n in result['nodes'] if n['node_id'] in old_nodes})
        self.assertEqual(apply_routes(result,observed),result)

    def test_middle_sediment_or_erased_horizontal_or_vertical_stroke_is_not_connected(self):
        graph=interior_graph()
        for kind in ['sediment','horizontal','vertical']:
            im=interior_image();d=ImageDraw.Draw(im)
            if kind=='sediment':d.rectangle((178,6,232,75),fill=(204,204,204))
            elif kind=='horizontal':d.rectangle((195,3,205,7),fill='white')
            else:d.rectangle((152,42,162,55),fill='white')
            self.assertFalse(any(r.get('start_node_id')=='A' for r in routes(np.asarray(im),[5,5,414,234],graph['nodes'])),kind)

    def test_added_middle_points_survive_review_reload_and_explicit_deletion_stays_deleted(self):
        folder=ROOT/'runtime/tests/exposed_basement';folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            source=Path(temporary);interior_image().save(source/'input.png')
            config=dict(frame_px=[5,5,414,234],image_provenance=dict(source_pdf_sha256=PDF_SHA,source_figure_id='Fig19'))
            (source/'job.json').write_text(json.dumps(config));raw=interior_graph();service=object.__new__(PostprocessingService)
            point_source(source,raw)
            with patch('services.postprocessing.source_hash',return_value=PDF_SHA):
                derived=service.effective_graph({},source,raw,settings={})
                labels={p['node_id']:p['point_id'] for p in service.choices(source,derived)}
                added=[n for n in derived['nodes'] if n['node_id'].startswith('XB_middle_')]
                self.assertGreater(len(added),50)
                moved=copy.deepcopy(derived['nodes']);selected=next(n for n in moved if n['node_id']==added[len(added)//2]['node_id']);selected.update(pixel_y=selected['pixel_y']+2,manual_modified=True)
                review=dict(nodes=moved,edges=derived['edges'],pending=derived['pending'],deleted_node_ids=[],evidence='Manual revision')
                restored=service.effective_graph({},source,raw,settings=dict(review=review))
                self.assertEqual(len(restored['nodes']),len(derived['nodes']))
                self.assertEqual(next(n for n in restored['nodes'] if n['node_id']==selected['node_id'])['pixel_y'],selected['pixel_y'])
                self.assertEqual(labels,{p['node_id']:p['point_id'] for p in service.choices(source,restored)})
                removed=added[1]['node_id'];review['deleted_node_ids']=[removed]
                restored=service.effective_graph({},source,raw,settings=dict(review=review))
                self.assertNotIn(removed,{n['node_id'] for n in restored['nodes']})
                self.assertTrue(all(labels[p['node_id']]==p['point_id'] for p in service.choices(source,restored)))
                self.assertEqual(len(raw['nodes']),4)

    def test_existing_resampled_point_labels_are_reserved_before_inserting_middle_samples(self):
        folder=ROOT/'runtime/tests/exposed_basement';folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            source=Path(temporary);interior_image().save(source/'input.png')
            (source/'job.json').write_text(json.dumps(dict(frame_px=[5,5,414,234],image_provenance=dict(source_pdf_sha256=PDF_SHA,source_figure_id='Fig19'))))
            raw=interior_graph();point_source(source,raw);base=copy.deepcopy(raw)
            base['nodes'].append(dict(node_id='RS_existing',pixel_x=300.,pixel_y=65.))
            base['exposed_basement_audit']=dict(version='exposed-basement-left-to-right-v1',routes=[],added_point_count=0)
            service=object.__new__(PostprocessingService);before={p['node_id']:p['point_id'] for p in service.choices(source,base)}
            with patch('services.postprocessing.source_hash',return_value=PDF_SHA):
                result=service.effective_graph({},source,raw,settings=dict(sampling=dict(graph=base)))
            after={p['node_id']:p['point_id'] for p in service.choices(source,result)}
            self.assertGreater(len(after),len(before));self.assertEqual(after['RS_existing'],before['RS_existing'])
            self.assertTrue(all(after[key]==value for key,value in before.items()))
            self.assertEqual(len(set(after.values())),len(after))

    def test_horizontal_part_is_observed_connected_and_sorted_without_renaming_old_nodes(self):
        # Polygon's basal contact begins at (180,5) and slopes towards (220,45).
        nodes=[dict(node_id='R',pixel_x=314.,pixel_y=75.),dict(node_id='L',pixel_x=188.,pixel_y=13.)]
        graph=dict(nodes=nodes,edges=[dict(from_node='L',to_node='R',status='validated',accepted=True)],pending=[])
        observed=routes(np.asarray(image()),[5,5,314,174],nodes)
        self.assertEqual([r['id'] for r in observed],['left'])
        result=apply_routes(graph,observed)
        self.assertEqual(result['nodes'][0]['pixel_x'],5)
        self.assertEqual([n['pixel_x'] for n in result['nodes']],sorted(n['pixel_x'] for n in result['nodes']))
        self.assertEqual({n['node_id'] for n in result['nodes'] if not n['node_id'].startswith('XB_')},{'L','R'})
        self.assertEqual(graph['nodes'],nodes);self.assertEqual(len(graph['nodes']),2)
        self.assertEqual(apply_routes(result,observed),result,'refreshing cannot add duplicate samples')
        shared=[n for n in result['nodes'] if n.get('boundary_relation')=='top_bottom_coincident']
        self.assertGreater(len(shared),50);self.assertTrue(all(n['pixel_y']==5 for n in shared))
        self.assertFalse(any('depth_km' in n for n in shared),'depth is assigned by calibration, not coincidence')

    def test_regular_frame_hatched_gaps_and_thick_beds_are_not_blindly_extended(self):
        nodes=[dict(node_id='L',pixel_x=188.,pixel_y=13.),dict(node_id='R',pixel_x=314.,pixel_y=75.)]
        self.assertFalse(routes(np.asarray(image(hatched=False)),[5,5,314,174],nodes))
        erased=image();ImageDraw.Draw(erased).rectangle((80,3,90,7),fill='white')
        self.assertFalse(routes(np.asarray(erased),[5,5,314,174],nodes))
        thick=image();ImageDraw.Draw(thick).rectangle((6,6,170,40),fill=(204,204,204))
        self.assertFalse(routes(np.asarray(thick),[5,5,314,174],nodes))

    def test_horizontal_only_and_label_occlusion_retain_observations_without_filling_the_gap(self):
        im=image(full=True);ImageDraw.Draw(im).rectangle((145,2,158,9),fill='white')
        observed=routes(np.asarray(im),[5,5,314,174],[],allow_full=True)
        self.assertEqual(len(observed),2)
        graph=apply_routes(dict(nodes=[],edges=[],pending=[]),observed)
        self.assertEqual(graph['nodes'][0]['pixel_x'],5);self.assertEqual(graph['nodes'][-1]['pixel_x'],314)
        self.assertFalse(any(145<=n['pixel_x']<=158 for n in graph['nodes']))
        by_id={n['node_id']:n for n in graph['nodes']}
        self.assertFalse(any(by_id[e['from_node']]['pixel_x']<145 and by_id[e['to_node']]['pixel_x']>158 for e in graph['edges']))
        self.assertFalse(routes(np.asarray(image(full=True,hatched=False)),[5,5,314,174],[],allow_full=True))

    def test_paper_scope_and_reviewed_geometry_are_preserved(self):
        config=dict(image_provenance=dict(source_pdf_sha256=PDF_SHA,source_figure_id='Fig19'))
        self.assertTrue(applicable(config,PDF_SHA));self.assertFalse(applicable(config,'other'))
        self.assertFalse(applicable(dict(image_provenance=dict(config['image_provenance'],source_figure_id='Fig4')),PDF_SHA))
        folder=ROOT/'runtime/tests/exposed_basement';folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            source=Path(tmp);image().save(source/'input.png');config.update(frame_px=[5,5,314,174]);(source/'job.json').write_text(json.dumps(config))
            graph=dict(nodes=[dict(node_id='L',pixel_x=188.,pixel_y=13.,manual_modified=True)],edges=[],pending=[])
            self.assertEqual(complete(source,graph,PDF_SHA),graph)
            self.assertEqual(complete(source,graph,'other'),graph)

    def test_point_table_numbers_new_samples_from_left_to_right_including_horizontal(self):
        graph=dict(nodes=[dict(node_id='R',pixel_x=100,pixel_y=50),dict(node_id='L',pixel_x=0,pixel_y=50),dict(node_id='V2',pixel_x=40,pixel_y=60),dict(node_id='V1',pixel_x=40,pixel_y=50)])
        spec=dict(identity=dict(paper_id='Synthetic'),x_left_px=0,x_km_per_px=1,depth_zero_px=0,depth_km_per_px=.01,
                  navigation_evidence=None,base_notes='',x_type='chainage_km',depth_method='direct_depth')
        rows=table_tools().rows_for(graph,spec)
        self.assertEqual([r['chainage_km'] for r in rows],[0,40,40,100])
        self.assertEqual([r['point_id'] for r in rows],['p0001','p0002','p0003','p0004'])
        self.assertEqual([r['depth_km'] for r in rows],[.5,.5,.6,.5])

    def test_horizontal_boundary_at_plot_top_has_zero_depth_with_offset_printed_ticks(self):
        folder=ROOT/'runtime/tests/exposed_basement';folder.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            base=Path(temporary);source=base/'source.png';image(full=True).save(source);out=base/'output';out.mkdir()
            config=dict(mode='auto-raster',image=str(source),out=str(out),frame_px=[5,5,314,174],roi_px=[5,5,314,174],
                image_provenance=dict(source_pdf_sha256=PDF_SHA,source_figure_id='Fig19'),
                calibration=dict(x_origin_px=5,scale_bar_px=[5,105],scale_bar_km=10,depth_ticks=[[5,1],[105,2]]),
                export_metadata=dict(paper_id='Synthetic',figure_id='Fig19',profile_id='L1',source_stage='test',horizon_type='restored_basement',source_type='restored_section'))
            job=base/'job.json';job.write_text(json.dumps(config));before=source.read_bytes()
            run=subprocess.run([sys.executable,'-X','utf8','-B',str(ROOT/'src/services/adaptive_runner.py'),'--job',str(job)],capture_output=True,text=True,encoding='utf-8',timeout=45)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            graph=read_json(out/'graph.json');self.assertTrue(graph['exposed_basement_audit']);self.assertGreater(len(graph['nodes']),100)
            import csv
            with (out/read_json(out/'point_table_export.json')['spec']['filename']).open(encoding='utf-8-sig') as stream:reader=csv.DictReader(stream);rows=list(reader)
            self.assertEqual(len(reader.fieldnames),17);self.assertTrue(all(abs(float(r['depth_km']))<1e-6 for r in rows))
            self.assertEqual(float(rows[0]['chainage_km']),0);self.assertTrue(all(float(a['chainage_km'])<=float(b['chainage_km']) for a,b in zip(rows,rows[1:])))
            self.assertEqual(source.read_bytes(),before)


if __name__=='__main__':unittest.main()
