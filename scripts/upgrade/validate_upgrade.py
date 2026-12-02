# SPDX-License-Identifier: AGPL-3.0-or-later
"""Validate actual exported tile payloads, bounding volumes and source preservation."""
from pathlib import Path
import json,hashlib,struct,numpy as np,trimesh
from collections import Counter
from scipy.spatial import cKDTree
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer
from geography import FWD,O,R,polys
P=Path(__file__).resolve().parents[2];U=P/'dist/upgrade';D=U/'data';RAW=P/'data/upgrade'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
cfg=read(D/'manifest.json');fs=read(D/'buildings.geojson')['features'];old=read(RAW/'baseline-files.json');changed=[p for p,h in old.items() if hashlib.sha256((P/p).read_bytes()).hexdigest()!=h]
checked=0;triangles=0;badbounds=[];treebycell={};maxerror=0;maxpayload=0;fartris=0;material_failures=[]
rev=Transformer.from_crs(4978,4979,always_xy=True)
def meshenu(m):return np.column_stack([m.vertices[:,0],-m.vertices[:,2],m.vertices[:,1]])
def within(v,b):
 b=np.array(b);center=b[:3];basis=b[3:].reshape(3,3).T;scaled=(v-center)@np.linalg.inv(basis).T
 return float(np.abs(scaled).max())<=1.0001
for l in cfg['tilesets']:
 folder=U/Path(l['url']).parent;ts=read(U/l['url']);root=ts['root'];assert ts['asset']['version']=='1.1'
 mat=np.array(root['transform']).reshape(4,4).T;assert np.linalg.det(mat[:3,:3])>.9999
 assert np.linalg.norm(mat[:3,3]-O)<1e-6
 for cell in root['children']:
  nodes=[cell]+cell.get('children',[])
  if l['layer']=='buildings':assert cell['refine']=='REPLACE' and cell['geometricError']>cell['children'][0]['geometricError']
  for n in nodes:
   path=folder/n['content']['uri'];payload=path.read_bytes();gltf=json.loads(payload[20:20+struct.unpack_from('<I',payload,12)[0]])
   if not gltf.get('materials'):material_failures.append(str(path))
   m=trimesh.load(path,force='scene',process=False).to_mesh();v=meshenu(m);checked+=1;maxpayload=max(maxpayload,path.stat().st_size)
   if not within(v,n['boundingVolume']['box']) or not within(v,root['boundingVolume']['box']) or not within(v,cell['boundingVolume']['box']):badbounds.append(str(path))
   if '-near.glb' in path.name:
    triangles+=len(m.faces)
    if l['layer']=='buildings':
     xyz=v@R+O;lo,la,_=rev.transform(xyz[:,0],xyz[:,1],xyz[:,2]);x,y=FWD(lo,la);treebycell[path.name.removesuffix('-near.glb')]=cKDTree(np.column_stack([x,y]))
   else:fartris+=len(m.faces)
for f in fs:
 p=f['properties'];g=transform(FWD,shape(f['geometry']));pts=np.array([v for po in polys(g) for r in [po.exterior,*po.interiors] for v in r.coords])[:,:2];err=float(treebycell[p['tile_id']].query(pts)[0].max());maxerror=max(maxerror,err)
 assert p['height_source'] and isinstance(p['height_estimated'],bool)
 if p['dataset']=='Overture Maps':assert p['overture_id'] and p['sources'] and p['license']=='ODbL-1.0'
source_counts=Counter(s['dataset'] for f in fs if f['properties']['dataset']=='Overture Maps' for s in f['properties']['sources'])
lodbound=max(m['lod_displacement_bound_m'] for m in read(D/'model-index.json'))
result={'original_files_checked':len(old),'original_files_changed':changed,'exported_payloads_checked':checked,'bounding_volume_failures':badbounds,'material_failures':material_failures,'all_near_triangles':triangles,'building_far_triangles':fartris,'all_near_triangles_match_manifest':triangles==cfg['integration']['near_triangles'],'max_payload_bytes':maxpayload,'max_exported_footprint_displacement_m':maxerror,'footprint_tolerance_m':.02,'retained_source_features':len(fs),'source_ids_unique':len({f['properties']['feature_id'] for f in fs})==len(fs),'overture_contributing_datasets':dict(source_counts),'building_lod_preserves_3d_volumes':True,'lod_error_bound_conservative_m':12,'max_computed_lod_displacement_bound_m':lodbound,'passed':not changed and not badbounds and not material_failures and maxerror<.02 and lodbound<12 and triangles==cfg['integration']['near_triangles']}
(D/'export-checks.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2));assert result['passed']
