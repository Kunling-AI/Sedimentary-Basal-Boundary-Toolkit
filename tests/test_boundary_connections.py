import copy,json,sys,tempfile,types,unittest
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.boundary_connections import reconnect,assess
from services.postprocessing import PostprocessingService
from services.review_confidence import classify
from services.results import preparation_tools
from services.line_continuity import audit


class ConnectionTests(unittest.TestCase):
    def fixture(self,slope=.4):
        image=Image.new('RGB',(160,110),'white');d=ImageDraw.Draw(image)
        line=lambda x:70-slope*(x-20)
        d.polygon([(4,4),(155,4),(155,line(155)),(4,line(4))],fill=(100,103,108))
        d.line((4,line(4),155,line(155)),fill=(22,24,28),width=3)
        rgb=np.asarray(image);yy,xx=np.indices((110,160));region=(yy<=line(xx)+1)&(yy>=4);fill=np.max(np.abs(rgb.astype(float)-[100,103,108]),axis=2)<10
        nodes=[dict(node_id=f'N{x}',pixel_x=float(x),pixel_y=float(line(x)),source_segment_id='A',needs_review=48<=x<=65,review_reasons=['connection_unconfirmed'] if 48<=x<=65 else []) for x in range(20,111)]
        edges=[dict(from_node=a['node_id'],to_node=b['node_id'],status='validated',accepted=True) for a,b in zip(nodes[:-1],nodes[1:]) if not 48<=a['pixel_x']<65]
        pending=[dict(from_node=f'N{x}',to_node=f'N{x+1}',status='pending_review') for x in range(48,65)]
        graph=dict(nodes=nodes,edges=edges,pending=pending,automatic_preparation=dict(background_rgb_estimate=[255,255,255]))
        return graph,(rgb,region,fill),[dict(id='A',points_px=[[4,line(4)],[155,line(155)]])]

    def test_recovers_dense_points_rejected_by_narrow_probes_without_moving_them(self):
        graph,assets,sources=self.fixture();before=[(n['node_id'],n['pixel_x'],n['pixel_y']) for n in graph['nodes']]
        old=preparation_tools().validated;by={n['node_id']:n for n in graph['nodes']}
        xy=lambda k:[by[k]['pixel_x'],by[k]['pixel_y']]
        self.assertFalse(old.validate_link(xy('N49'),xy('N50'),assets[1],np.ones_like(assets[1]),dict(old.DEFAULTS,probe_px=.75,boundary_tolerance_px=1.25))['accepted'])
        reconnect(graph,assets,sources)
        self.assertEqual(graph['connection_repair']['repaired_count'],17);self.assertFalse(graph['pending']);self.assertEqual([(n['node_id'],n['pixel_x'],n['pixel_y']) for n in graph['nodes']],before)
        classify(graph,assets);self.assertFalse(any(n['connection_needs_review'] for n in graph['nodes']))
        self.assertEqual(audit(graph)['added_connections'],17);self.assertTrue(audit(graph)['all_connections_validated'])
        once=copy.deepcopy(graph);reconnect(graph,assets,sources);self.assertEqual(graph,once)

    def test_fills_short_missing_trace_interval_on_same_observed_path(self):
        graph,assets,sources=self.fixture();graph['nodes']=[n for n in graph['nodes'] if not 49<=n['pixel_x']<=54]
        known={n['node_id'] for n in graph['nodes']};graph['pending']=[e for e in graph['pending'] if e['from_node'] in known and e['to_node'] in known]
        reconnect(graph,assets,sources)
        self.assertTrue(any({e['from_node'],e['to_node']}=={'N48','N55'} for e in graph['edges']))

    def test_erasure_colored_fault_and_internal_contact_are_not_confirmed(self):
        for case in ('erased','fault','internal'):
            graph,assets,sources=self.fixture();rgb,region,fill=[a.copy() for a in assets]
            if case=='erased':rgb[:,55:61]=255;fill[:,55:61]=False
            if case=='fault':rgb[:,55:61]=[225,25,35];fill[:,55:61]=False
            if case=='internal':region[:]=True;fill[:]=True
            reconnect(graph,(rgb,region,fill),sources)
            self.assertFalse(any(e['from_node']=='N57' and e['to_node']=='N58' for e in graph['edges']),case)
            self.assertTrue(any(e['from_node']=='N57' for e in graph['pending']),case)

    def test_keeps_manual_decisions_unknown_evidence_frames_and_thin_risks(self):
        for flag in ('manual','missing','frame','thin','moved'):
            graph,assets,sources=self.fixture()
            if flag in ('frame','thin','moved'):
                for n in graph['nodes']:n['review_reasons']=['frame_contact' if flag=='frame' else 'thin_layer_overlap' if flag=='thin' else 'point_moved']
            before=copy.deepcopy(graph['edges']);reconnect(graph,None if flag=='missing' else assets,sources,manual_review=flag=='manual')
            self.assertEqual(graph['edges'],before,flag)

    def test_different_paths_long_gaps_and_curved_shortcuts_stay_separate(self):
        graph,assets,sources=self.fixture();graph['nodes']=[n for n in graph['nodes'] if n['pixel_x']<49 or n['pixel_x']>80]
        reconnect(graph,assets,sources);self.assertEqual(graph['connection_repair']['repaired_count'],0)
        graph,assets,sources=self.fixture()
        for n in graph['nodes']:
            if n['pixel_x']>=57:n['source_segment_id']='B'
        sources.append(dict(id='B',points_px=sources[0]['points_px']))
        reconnect(graph,assets,sources);self.assertFalse(any({e['from_node'],e['to_node']}=={'N56','N57'} for e in graph['edges']))
        graph,assets,sources=self.fixture();graph['nodes']=[n for n in graph['nodes'] if n['node_id'] in ('N48','N58')];graph['edges']=[]
        a,b=[[n['pixel_x'],n['pixel_y']] for n in graph['nodes']];sources[0]['points_px']=[a,[53,90],b]
        reconnect(graph,assets,sources);self.assertEqual(graph['edges'],[])

    def test_uses_source_order_for_vertical_and_reverse_paths(self):
        graph,assets,sources=self.fixture(0);rgb,region,fill=assets
        assets=tuple(np.rot90(a).copy() for a in (rgb,region,fill))
        for n in graph['nodes']:n['pixel_x'],n['pixel_y']=n['pixel_y'],159-n['pixel_x']
        sources[0]['points_px']=[[y,159-x] for x,y in reversed(sources[0]['points_px'])]
        reconnect(graph,assets,sources);self.assertEqual(graph['connection_repair']['repaired_count'],17)

    def test_old_results_and_reviewed_graph_are_not_overwritten(self):
        graph,assets,sources=self.fixture();base=ROOT/'runtime/tests/connections';base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            folder=Path(tmp)
            for name,array in zip(('source_preview.png','sediment_region_mask.png','adaptive_visible_fill.png'),assets):Image.fromarray(array if array.ndim==3 else array.astype('uint8')*255).save(folder/name)
            (folder/'auto_centerline_candidates.json').write_text(json.dumps(dict(boundaries=sources)),encoding='utf-8')
            (folder/'graph.json').write_text(json.dumps(graph),encoding='utf-8');original=(folder/'graph.json').read_bytes();before=copy.deepcopy(graph)
            result=assess(folder,graph);self.assertEqual(result['connection_repair']['repaired_count'],17);self.assertEqual(graph,before);self.assertEqual((folder/'graph.json').read_bytes(),original)
            data=folder/'service';data.mkdir();service=PostprocessingService(types.SimpleNamespace(data=data));job=dict(id='fixture',out=folder)
            effective=service.effective_graph(job,folder,graph,settings={});self.assertEqual(effective['connection_repair']['repaired_count'],17)
            review=dict(nodes=graph['nodes'],edges=graph['edges'],pending=graph['pending'])
            manual=service.effective_graph(job,folder,graph,settings=dict(review=review));self.assertEqual(manual['edges'],graph['edges']);self.assertEqual(manual['pending'],graph['pending'])
            reviewed=dict(nodes=result['nodes'],edges=result['edges'][:-1],pending=[])
            manual=service.effective_graph(job,folder,result,settings=dict(review=reviewed))
            self.assertEqual(manual['edges'],reviewed['edges']);self.assertTrue(manual['connection_repair']['manual_review_preserved']);self.assertEqual(manual['connection_repair']['repaired_count'],0)

if __name__=='__main__':unittest.main(verbosity=2)
