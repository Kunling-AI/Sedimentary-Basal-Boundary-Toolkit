"""Create a labelled synthetic example, never real paper coordinates or accuracy evidence."""
from pathlib import Path
import csv,json,hashlib,sys
from PIL import Image,ImageDraw,ImageFont
from reportlab.pdfgen.canvas import Canvas
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.results import table_tools


def main():
    base=ROOT/'runtime/demos/route_twt_v12';out=base/'results'
    if out.exists():return {'demo':str(out),'existing':True}
    out.mkdir(parents=True);pdf=base/'synthetic_demo.pdf';c=Canvas(str(pdf),pagesize=(600,800))
    for y,text in [(770,'SYNTHETIC DEMONSTRATION - NOT A PUBLISHED PAPER'),(740,'Fig. 1. Balanced cross section of line L1.'),(715,'Line L1 start 120E 30N WGS84'),(695,'Line L1 turn 1 120.2E 30.1N WGS84'),(675,'Line L1 end 120.4E 30N WGS84')]:c.drawString(30,y,text)
    c.drawString(30,635,'Synthetic location schematic. S=start, T1=turn, E=end.');c.setStrokeColorRGB(.1,.5,.6);c.lines([(80,400,300,550),(300,550,520,400)])
    for x,y,t in [(80,400,'S'),(300,550,'T1'),(520,400,'E')]:c.circle(x,y,5,fill=1);c.drawString(x+10,y+10,t)
    c.save();sha=hashlib.sha256(pdf.read_bytes()).hexdigest();(out/'job.json').write_text(json.dumps({'pdf':str(pdf.resolve())}),'utf-8');sections=[]
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
    for i,kind in enumerate(['time','distance','unknown'],1):
        sid=f'section_{i:02d}';d=out/sid;d.mkdir();im=Image.new('RGB',(1000,360),'white');draw=ImageDraw.Draw(im);draw.text((20,10),'SYNTHETIC DEMO - '+kind.upper()+' - NOT A REAL PAPER',fill='#a33b00',font=font);draw.rectangle((80,50,920,290),outline='#50616a',width=2)
        points=[(80+j*84,150+(j%5)*12) for j in range(11)];draw.polygon([(80,51),(919,51)]+list(reversed(points)),fill='#b7d6b3');draw.line(points,fill='#222222',width=2)
        for j in [0,5,10]:draw.line((80+j*84,290,80+j*84,298),fill='black');draw.text((74+j*84,302),str(j/5),fill='black',font=font)
        draw.text((420,332),'TWT (s)' if kind=='time' else 'Distance (km)' if kind=='distance' else 'Axis unit unreadable',fill='black',font=font);im.save(d/'input.png')
        identity=dict(paper_id='SYNTHETIC_DEMO',figure_id='Fig1',profile_id='L1',source_type='restored_section',source_stage='demo_'+kind,horizon_name='synthetic boundary',horizon_type='uncertain_boundary')
        name=f'SYNTHETIC_DEMO_Fig1_L1_demo_{kind}_uncertain_boundary_unscaled_pending_review.csv';nodes=[dict(node_id='N'+str(j+1),pixel_x=x,pixel_y=y,needs_review=False) for j,(x,y) in enumerate(points)];edges=[dict(from_node=a['node_id'],to_node=b['node_id'],status='validated',accepted=True) for a,b in zip(nodes[:-1],nodes[1:])]
        report=dict(patches=[dict(kind='unit',text='TWT (s)')],depth_ticks_read=[[50,0],[170,1],[290,2]]) if kind=='time' else dict(accepted_scale=dict(scale_bar_km=10),depth_unit_km_confirmed=True) if kind=='distance' else {}
        # Explicit horizontal axis metadata is source geometry of this fixture.
        config=dict(image_provenance=dict(pdf_page=1,source_figure_id='Fig1'),automatic_calibration=report)
        if kind=='time':report['patches']=[]
        (d/'job.json').write_text(json.dumps(config),'utf-8');(d/'source_preview.png').write_bytes((d/'input.png').read_bytes());(d/'graph.json').write_text(json.dumps(dict(nodes=nodes,edges=edges,pending=[],calibration=dict(physical_calibrated=kind=='distance'))),'utf-8');(d/'point_table_export.json').write_text(json.dumps({'spec':{'filename':name,'identity':identity}}),'utf-8');(d/'run_metadata.json').write_text(json.dumps(dict(automatic_calibration=report)),'utf-8')
        with (d/name).open('w',encoding='utf-8-sig',newline='') as f:
            fields=['paper_id','figure_id','profile_id','point_id','source_type','source_stage','horizon_name','horizon_type','chainage_km','x_type','depth_method','twt_ms','depth_km','longitude_deg_e','latitude_deg_n','navigation_method','notes'];w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
            for j,n in enumerate(nodes):w.writerow(dict(identity,point_id=f'p{j+1:04d}',chainage_km='',x_type='unscaled_pending_review',notes='SYNTHETIC DEMONSTRATION; node_id='+n['node_id']+'; not real paper data'))
        sections.append(dict(id=sid,name='合成演示（非论文） · '+kind,status='done',source_figure_id='Fig1',source_pdf_page=1))
    (out/'batch.json').write_text(json.dumps(dict(sections=sections,section_count=3,success_count=3),ensure_ascii=False),'utf-8');(out/'pdf_discovery.json').write_text(json.dumps(dict(pdf_sha256=sha,candidates=[dict(selected=True,figure_id='Fig1',page=1,caption='Fig. 1. Balanced cross section of line L1.')])), 'utf-8')
    (base/'velocity_example.csv').write_text('twt_s,velocity_m_s\n0,2000\n1,2500\n2,3000\n','utf-8-sig')
    # Only the fixture's known horizontal coordinates are declared here.
    from types import SimpleNamespace
    from services.postprocessing import PostprocessingService,write_json
    from services.time_depth import parse_ticks
    state=SimpleNamespace(data=ROOT/'runtime');service=PostprocessingService(state);job=dict(id='postprocess-demo',out=out)
    ticks,fit,error=parse_ticks([[80,0],[500,1],[920,2]],minimum=3)
    axis=dict(type='time',axis='x',unit='s',ticks_px=ticks,linear_fit=fit,fit_max_error=error,calibrated=True,travel_time_kind='twt',source='synthetic_fixture_known_axis')
    write_json(service.root/'postprocess-demo/section_01/current.json',dict(basis=service.basis(job,out/'section_01'),axis=axis,revision='synthetic_fixture_v1'))
    return {'demo':str(out),'synthetic':True}

if __name__=='__main__':print(json.dumps(main(),ensure_ascii=False))
