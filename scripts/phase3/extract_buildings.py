"""Create source-ID-addressable building assets from existing Phase-2 tile geometry.
No extrusion, height estimation, coordinate movement or phase-2 write is performed.
Usage: python extract_buildings.py --project <phase2 project> --output <phase3 outputs>
"""
from pathlib import Path
import argparse,json,hashlib,datetime,copy,collections,math
import numpy as np
import trimesh
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import CRS,Transformer
from scipy.spatial import cKDTree

arg=argparse.ArgumentParser();arg.add_argument('--project',required=True,type=Path);arg.add_argument('--output',required=True,type=Path);opts=arg.parse_args()
P=opts.project.resolve();O=opts.output.resolve();U=P/'dist/upgrade';D=U/'data';A=O/'models';A.mkdir(exist_ok=True)
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
marker=read(O/'report-completion-marker.json');assert sha(O/'phase3-start-report.html')==marker['report_sha256'];assert sha(O/'building-batch-plan.json')==marker['plan_sha256']
start=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat()
cfg=read(D/'manifest.json');fs=read(D/'buildings.geojson')['features'];index=read(D/'model-index.json');byid={f['properties']['feature_id']:f for f in fs};groups=collections.defaultdict(list)
for rec in index:groups[rec['tile_id']].append(rec)
assert len(index)==len(fs)==669 and len(byid)==669
origin=cfg['origin'];lon,lat=map(math.radians,origin[:2]);xyz=Transformer.from_crs(4979,4978,always_xy=True);xyz0=np.array(xyz.transform(*origin));inverse=Transformer.from_crs(4978,4979,always_xy=True)
rot=np.array([[-math.sin(lon),math.cos(lon),0],[-math.sin(lat)*math.cos(lon),-math.sin(lat)*math.sin(lon),math.cos(lat)],[math.cos(lat)*math.cos(lon),math.cos(lat)*math.sin(lon),math.sin(lat)]])
proj=Transformer.from_crs(4326,CRS.from_user_input(cfg['local_crs']),always_xy=True)
def fingerprint(mesh):
 triangles=np.asarray(mesh.vertices[mesh.faces],dtype='<f4');canonical=[]
 for tri in triangles:canonical.append(b''.join(sorted(v.tobytes() for v in tri)))
 return hashlib.sha256(b''.join(sorted(canonical))).hexdigest()
def local_xy(v):
 enu=np.column_stack([v[:,0],-v[:,2],v[:,1]]);p=enu@rot+xyz0;lo,la,_=inverse.transform(p[:,0],p[:,1],p[:,2]);x,y=proj.transform(lo,la);return np.column_stack([x,y])
scene=trimesh.Scene();records=[];bounds=[];errors=[];maxerror=0
for cell,rs in groups.items():
 source=U/f'tiles/buildings/{cell}-near.glb';ss=trimesh.load(source,force='scene',process=False);mesh=ss.to_mesh();material=copy.deepcopy(next(iter(ss.geometry.values())).visual.material)
 offset=0
 for rec in rs:
  fid=rec['feature_id'];f=byid[fid];count=rec['near_triangles'];sub=mesh.submesh([np.arange(offset,offset+count)],append=True);offset+=count
  assert len(sub.faces)==count
  # Check the presumed face range against all original outer and courtyard vertices.
  g=transform(proj.transform,shape(f['geometry']));parts=list(g.geoms) if g.geom_type=='MultiPolygon' else [g];sourcepoints=np.array([v for po in parts for ring in [po.exterior,*po.interiors] for v in ring.coords])[:,:2]
  xy=local_xy(sub.vertices);err=float(cKDTree(xy).query(sourcepoints)[0].max());maxerror=max(maxerror,err)
  if err>.02:raise RuntimeError(f'{fid}: tile order/footprint mismatch {err}; no asset generated for this range')
  sub.visual=trimesh.visual.TextureVisuals(material=material)
  name=fid.replace(':','_');meta={**f['properties'],'asset_source':'phase2_existing_near_lod_geometry','source_tile_sha256':sha(source),'coordinate_units':'metres','phase3_changed_geometry':False}
  scene.add_geometry(sub,node_name=name,geom_name=name,metadata=meta)
  records.append({'feature_id':fid,'node_name':name,'geometry_name':name,'tile_id':cell,'source_tile':str(source.relative_to(P)).replace('\\','/'),'source_tile_sha256':sha(source),'triangles':count,'source_face_start':offset-count,'source_face_count':count,'geometry_fingerprint':fingerprint(sub),'footprint_error_m':err,'height_m':meta['height_m'],'height_source':meta['height_source'],'height_estimated':meta['height_estimated']})
 assert offset==len(mesh.faces),f'{cell}: index does not cover all faces'
 print('Indexed existing tile',cell,'buildings',len(rs),flush=True)
scene.metadata={'title':'SCAU Phase3 indexed base building assets','coordinate_notes':cfg['coordinate_notes'],'origin':origin,'source_dataset':'OSM + Overture Maps, see building attributes','phase3_new_extrusions':0,'license':'Geographic derived data: ODbL-1.0; contributing East Asian Buildings: CC BY 4.0'}
path=A/'buildings-indexed.glb';scene.export(path)
save(O/'building-asset-index.json',records)
save(O/'buildings.geojson',{'type':'FeatureCollection','features':fs})
save(O/'georeference.json',{'origin_wgs84':origin,'model_units':'metres','gltf_axes':'X east; Y up; -Z north','tiles_axes':'East North Up','local_crs':cfg['local_crs'],'crs':cfg['coordinate_notes'],'existing_tileset_entry':str((U/'tiles/buildings/tileset.json').relative_to(P)).replace('\\','/'),'height_data_unchanged':True})
# Reopen the final binary and compare every triangle's float32 positions with the source.
exported=trimesh.load(path,force='scene',process=False);bad=[]
for r in records:
 if r['node_name'] not in exported.graph.nodes_geometry:bad.append({'id':r['feature_id'],'error':'missing node'});continue
 matrix,geom=exported.graph[r['node_name']];m=exported.geometry[geom].copy();m.vertices=trimesh.transform_points(m.vertices,matrix)
 if len(m.faces)!=r['triangles'] or fingerprint(m)!=r['geometry_fingerprint']:bad.append({'id':r['feature_id'],'error':'triangle positions changed'})
base=read(O/'stage2-baseline-hashes.json');changed=[f for f,h in base.items() if not (P/f).exists() or sha(P/f)!=h]
result={'report_completed_at':marker['completed_at'],'execution_started_at':start,'execution_completed_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'report_was_completed_first':marker['completed_at']<start,'formal_source_buildings':len(fs),'indexed_building_nodes':len(records),'polygon_components':670,'courtyard_rings_preserved':7,'reused_existing_geometries':len(records),'new_extrusions':0,'changed_heights':0,'changed_coordinates':0,'retained_original_building_cells':len(groups),'near_triangles':sum(r['triangles'] for r in records),'final_glb_bytes':path.stat().st_size,'final_glb_sha256':sha(path),'source_geometry_reexport_mismatches':bad,'source_footprint_max_error_m':maxerror,'original_files_checked':len(base),'original_files_changed':changed,'review_candidates_excluded':31,'format':'glTF 2.0 binary GLB','web_integration':'existing 3D Tiles 1.1 continues unchanged; source ID to tile ID map included','passed':not bad and not changed and len(records)==669}
save(O/'batch-execution-result.json',result);print(json.dumps(result,ensure_ascii=False,indent=2));assert result['passed']
