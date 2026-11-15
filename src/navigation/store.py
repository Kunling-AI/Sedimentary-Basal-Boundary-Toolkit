"""Append-only survey-origin records; original extraction outputs stay intact."""
import csv
from datetime import datetime,timezone
import io
import json
from pathlib import Path
import re
import secrets
import threading

FIELDS=['paper_id','profile_id','longitude_deg_e','latitude_deg_n','coordinate_crs','coordinate_role',
        'reference_page','navigation_method','estimated_registration_error_m','review_status','provider_id','source_url','record_id','notes']


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


class RecordStore:
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock()

    def folder(self,ident):
        if not isinstance(ident,str) or not re.fullmatch(r'nav_[0-9a-f]{24}',ident):
            raise ValueError('定位记录不存在。')
        return self.root/ident

    def add(self,value,overlay=None):
        with self.lock:
            ident='nav_'+secrets.token_hex(12);destination=self.folder(ident);folder=self.root/(ident+'.pending')
            if not folder.resolve().is_relative_to(self.root.resolve()) or not destination.resolve().is_relative_to(self.root.resolve()):
                raise ValueError('定位存储地址无效。')
            folder.mkdir()
            record=dict(value,record_id=ident,saved_at=stamp())
            (folder/'record.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
            stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader()
            row={k:record.get(k,'') for k in FIELDS}
            # Spreadsheet-safe identity fields. Coordinates remain numeric.
            for k,v in row.items():
                if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):row[k]="'"+v
            writer.writerow(row)
            (folder/'profile_start.csv').write_text(stream.getvalue(),encoding='utf-8-sig',newline='')
            geo={'type':'Feature','geometry':{'type':'Point','coordinates':[record['longitude_deg_e'],record['latitude_deg_n']]},
                 'properties':{k:v for k,v in record.items() if k not in ('controls','reference','longitude_deg_e','latitude_deg_n')}}
            (folder/'profile_start.geojson').write_text(json.dumps(geo,ensure_ascii=False,indent=2),encoding='utf-8')
            route=record.get('route_points') or [dict(point_order=0,point_role='start',longitude_deg_e=record['longitude_deg_e'],latitude_deg_n=record['latitude_deg_n'])]
            route_fields=['paper_id','profile_id','point_order','point_role','longitude_deg_e','latitude_deg_n','reference_page','record_id','estimated_registration_error_m']
            with (folder/'profile_route.csv').open('w',encoding='utf-8-sig',newline='') as route_file:
                writer=csv.DictWriter(route_file,fieldnames=route_fields);writer.writeheader()
                for i,point in enumerate(route):
                    row={k:record.get(k,'') for k in route_fields};row.update({k:point[k] for k in route_fields if k in point});row['point_order']=i
                    for key,value in row.items():
                        if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):row[key]="'"+value
                    writer.writerow(row)
            geometry={'type':'LineString','coordinates':[[p['longitude_deg_e'],p['latitude_deg_n']] for p in route]} if len(route)>1 else geo['geometry']
            (folder/'profile_route.geojson').write_text(json.dumps({'type':'Feature','geometry':geometry,'properties':{'paper_id':record['paper_id'],'profile_id':record['profile_id'],'record_id':ident,'coordinate_role':'modern_original_survey_route'}},ensure_ascii=False,indent=2),encoding='utf-8')
            if overlay is not None:(folder/'location_overlay.png').write_bytes(overlay)
            folder.rename(destination)
            return record

    def get(self,ident):
        path=self.folder(ident)/'record.json'
        if not path.is_file():raise ValueError('定位记录不存在。')
        return json.loads(path.read_text(encoding='utf-8'))

    def listing(self,limit=200):
        with self.lock:
            records=[]
            for path in self.root.glob('nav_*/record.json'):
                try:records.append(self.get(path.parent.name))
                except (ValueError,OSError,json.JSONDecodeError):continue
            return sorted(records,key=lambda r:(r['saved_at'],r['record_id']),reverse=True)[:limit]
