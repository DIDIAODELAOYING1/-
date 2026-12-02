"""Download the exact source URLs used for this snapshot. Never trace copyrighted maps.
The archived raw files are sufficient to rebuild without calling any external API.
"""
from pathlib import Path
import requests,hashlib,json,datetime
ROOT=Path(__file__).resolve().parents[1];RAW=ROOT/'data/raw';RAW.mkdir(parents=True,exist_ok=True)
urls={
 'osm-map.osm':'https://api.openstreetmap.org/api/0.6/map?bbox=113.337,23.152,113.370,23.169',
 'N23E113.hgt.gz':'https://s3.amazonaws.com/elevation-tiles-prod/skadi/N23/N23E113.hgt.gz',
 'egm96_15.gtx':'https://download.osgeo.org/proj/vdatum/egm96_15/egm96_15.gtx',
}
if __name__=='__main__':
 for name,url in urls.items():
  path=RAW/name
  if path.exists():print('Using archived',name);continue
  r=requests.get(url,headers={'User-Agent':'SCAU-3D-Campus/1.0 educational prototype'},timeout=180);r.raise_for_status();path.write_bytes(r.content);print('Downloaded',name,len(r.content))
 print('For a refreshed OSM snapshot, normalize osm-map.osm with normalize_osm.py before building.')
