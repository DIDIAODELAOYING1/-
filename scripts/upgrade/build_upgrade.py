# SPDX-License-Identifier: AGPL-3.0-or-later
"""SCAU offline adapter for pinned map2model. Original phase-1 files are read-only.
Run with the integration Python environment. Outputs only dist/upgrade/ and data/upgrade/.
"""
from pathlib import Path
import sys,json,math,hashlib,collections,copy,importlib.metadata,struct
import numpy as np
import trimesh
from shapely.geometry import shape,Polygon,mapping
from shapely.ops import transform,unary_union
from shapely import make_valid
from scipy.spatial import cKDTree
P=Path(__file__).resolve().parents[2];U=P/'dist/upgrade';D=U/'data';T=U/'tiles';RAW=P/'data/upgrade'
sys.path.insert(0,str(P/'integrations/map2model/backend'))
from app.services.osm_parse import BuildingFeature
from app.services.building_merge import merge_buildings
from app.services.mesh.extrude import extrude_buildings
from app.services.vector.buildings import BuildingLocal
from geography import FWD,INV,vertices,height,ORIGIN,O,R,polys,building_height

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def write(p,obj):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
def fc(fs):return {'type':'FeatureCollection','features':fs}
baseline=read(P/'dist/data/manifest.json');boundary=unary_union([shape(f['geometry']) for f in read(P/'dist/data/boundary.geojson')['features']]);blocal=transform(FWD,boundary);minx,miny,maxx,maxy=blocal.bounds
osm=read(P/'dist/data/buildings.geojson')['features'];rawpath=RAW/'overture-buildings.geojson'
raw=read(rawpath) if rawpath.exists() and rawpath.stat().st_size>20 else fc([])
overture=[];review=[];osm_b=[];ov_b=[]
def bf(poly,f):
 b=BuildingFeature(outer=list(poly.exterior.coords),inners=[list(r.coords) for r in poly.interiors],height=f['properties'].get('height_m'),name=f['properties'].get('name'),cls=f['properties'].get('building_class'))
 b.provenance=f;return b
for f in osm:
 f=copy.deepcopy(f);p=f['properties'];p.update(feature_id=f'osm:{p["osm_type"]}:{p["osm_id"]}',dataset='OpenStreetMap',geometry_verified=False)
 for part in polys(shape(f['geometry'])):osm_b.append(bf(part,f))
for f in raw['features']:
 g=shape(f['geometry']);p=f['properties'];gid=p.get('id',f.get('id'));name=(p.get('names') or {}).get('primary') or ''
 if not g.is_valid or g.is_empty or not polys(g):
  review.append({**f,'properties':{**p,'review_reason':'invalid_or_nonpolygon'}});continue
 if not g.intersects(boundary):continue
 localg=transform(FWD,g)
 if not boundary.covers(g.representative_point()) and g.intersection(boundary).area/g.area<.5:
  review.append({**f,'properties':{**p,'review_reason':'boundary_membership_uncertain'}});continue
 confidence=p.get('confidence');confidence=float(confidence) if isinstance(confidence,(int,float)) else None
 if confidence is not None and confidence<.8:
  review.append({**f,'properties':{**p,'review_reason':'confidence_below_0.8'}});continue
 h=p.get('height');levels=p.get('num_floors');kind=p.get('class') or p.get('subtype') or 'yes'
 if isinstance(h,(int,float)) and 0<h<150:hm=float(h);hs='overture_height';rule='Overture height attribute; see sources, not independently surveyed'
 elif isinstance(levels,(int,float)) and 0<levels<50:hm=round(levels*3.3,2);hs='overture_levels_estimate';rule='Overture num_floors × assumed 3.3 m'
 else:hm,_,rule=building_height({'building':kind});hs='typology_estimate'
 pr={'feature_id':'overture:'+str(gid),'dataset':'Overture Maps','overture_id':gid,'source_release':'2026-11-18.0','source_url':'https://docs.overturemaps.org/guides/buildings/','license':'ODbL-1.0','sources':p.get('sources',[]),'confidence':confidence,'name':name,'building_class':kind,'height_m':hm,'height_source':hs,'height_rule':rule,'height_estimated':hs!='overture_height','geometry_verified':False,'geometry_origin':'public footprint, possibly ML-derived roofprint; not surveyed by project','footprint_area_m2':round(localg.area,2),'crosses_boundary':not boundary.covers(g),'original_height':h,'original_num_floors':levels}
 of={'type':'Feature','geometry':mapping(g),'properties':pr};overture.append(of)
 for part in polys(g):ov_b.append(bf(part,of))
merged,dropped=merge_buildings(osm_b,ov_b)
# Preserve complete source objects, including every component of an OSM MultiPolygon.
kept={b.provenance['properties']['feature_id']:b.provenance for b in merged};merged_ids=set(kept)
sport_areas=unary_union([transform(FWD,shape(f['geometry'])) for f in read(P/'dist/data/sports.geojson')['features'] if f['properties']['tags'].get('leisure') in ['pitch','track']])
lake_areas=unary_union([transform(FWD,shape(f['geometry'])) for f in read(P/'dist/data/water.geojson')['features'] if f['properties']['tags'].get('natural')=='water'])
conflict_ids=[];features=[]
for f in kept.values():
 if f['properties']['dataset']=='Overture Maps':
  g=transform(FWD,shape(f['geometry']));spfrac=g.intersection(sport_areas).area/g.area;wfrac=g.intersection(lake_areas).area/g.area
  if max(spfrac,wfrac)>.35:
   review.append({**f,'properties':{**f['properties'],'review_reason':'overlap_with_mapped_pitch_track_or_lake','pitch_track_overlap_fraction':spfrac,'lake_overlap_fraction':wfrac}});conflict_ids.append(f['properties']['feature_id']);continue
 features.append(f)
idset={f['properties']['feature_id'] for f in features}
assert all(f'osm:{f["properties"]["osm_type"]}:{f["properties"]["osm_id"]}' in idset for f in osm)
write(D/'buildings.geojson',fc(features));write(D/'overture-candidates.geojson',fc(overture));write(D/'review-candidates.geojson',fc(review))
dups=[f for f in overture if f['properties']['feature_id'] not in merged_ids];write(D/'overture-duplicates.geojson',fc(dups))
colors={'buildings':[239,242,241,255],'terrain':[204,215,207,255],'roads':[185,194,194,255],'water':[86,158,191,255],'green':[114,157,111,255],'sports':[100,155,134,255],'public':[209,214,210,255],'trees':[73,119,83,255],'boundary':[34,107,88,255]}
def paint(mesh,color=[239,242,241,255]):
 mesh=mesh.copy();mesh.unmerge_vertices();c=np.array(color,dtype=float)/255;c[:3]=np.where(c[:3]<=.04045,c[:3]/12.92,((c[:3]+.055)/1.055)**2.4)
 mesh.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(baseColorFactor=c,metallicFactor=0,roughnessFactor=.95,doubleSided=True));return mesh
class Terrain:
 def sample(self,x,y):return float(height(x,y))
terrain=Terrain();near_groups=collections.defaultdict(list);far_groups=collections.defaultdict(list);models=[];maxerr=0;maxloderr=0;counts=collections.Counter()
def makebody(poly,hm):
 # Reuse map2model public meshing interface. Preserve source geometry, including holes.
 m=extrude_buildings([BuildingLocal(poly=poly,height=hm,name=None)],terrain)
 assert len(m.faces)>0
 xy=m.vertices[:,:2].copy();hh=m.vertices[:,2].copy();m.vertices=vertices(xy,hh)
 return m
for i,f in enumerate(features):
 p=f['properties'];g=transform(FWD,shape(f['geometry']));hm=p['height_m'];parts=[];farparts=[];loderr=0
 for poly in polys(g):
  m=makebody(poly,hm);parts.append(m)
  simp=poly.simplify(1.5,preserve_topology=True)
  if not isinstance(simp,Polygon) or simp.area<.1:simp=poly
  farparts.append(makebody(simp,hm));loderr=max(loderr,poly.hausdorff_distance(simp))
 near=paint(trimesh.util.concatenate(parts));far=paint(trimesh.util.concatenate(farparts))
 cell=(math.floor((g.centroid.x-minx)/500),math.floor((g.centroid.y-miny)/500));near_groups[cell].append(near);far_groups[cell].append(far)
 enu=np.column_stack([near.vertices[:,0],-near.vertices[:,2],near.vertices[:,1]]);xyz=enu@R+O
 from pyproj import Transformer
 lo,la,_=Transformer.from_crs(4978,4979,always_xy=True).transform(xyz[:,0],xyz[:,1],xyz[:,2]);xx,yy=FWD(lo,la);tree=cKDTree(np.column_stack([xx,yy]));rings=[v for poly in polys(g) for ring in [poly.exterior,*poly.interiors] for v in ring.coords];err=float(tree.query(np.array(rings)[:,:2])[0].max());maxerr=max(maxerr,err)
 p.update(model_engine='map2model 97458a08f324417b980c1f31f8592d75be44735d',foundation_rule='base=min DEM ring -1m; roof=max DEM ring + height_m; foundation and slope are modeled, not measured',tile_id=f'{cell[0]}-{cell[1]}',lod_footprint_tolerance_m=1.5)
 vertical_lod_delta=max(abs(near.vertices[:,1].min()-far.vertices[:,1].min()),abs(near.vertices[:,1].max()-far.vertices[:,1].max()))
 p['lod_actual_planar_deviation_m']=round(loderr,4)
 lodbound=float(math.hypot(loderr,vertical_lod_delta)+.05);assert lodbound<12
 models.append({'feature_id':p['feature_id'],'tile_id':p['tile_id'],'near_triangles':len(near.faces),'far_triangles':len(far.faces),'footprint_error_m':err,'lod_displacement_bound_m':lodbound});counts[p['height_source']]+=1;maxloderr=max(maxloderr,loderr)
 if i%100==0:print('Modeling',i,'/',len(features),flush=True)
write(D/'buildings.geojson',fc(features));write(D/'model-index.json',models)

# 3D Tiles box is in ENU, whereas GLB payload remains Y-up. Bounds include ALL vertices.
def enu_of(mesh):return np.column_stack([mesh.vertices[:,0],-mesh.vertices[:,2],mesh.vertices[:,1]])
def volume(v):
 mi=v.min(axis=0)-.05;ma=v.max(axis=0)+.05;c=(mi+ma)/2;r=np.maximum((ma-mi)/2,.05)
 return {'box':[float(c[0]),float(c[1]),float(c[2]),float(r[0]),0,0,0,float(r[1]),0,0,0,float(r[2])]}
transformmat=np.eye(4);transformmat[:3,:3]=R.T;transformmat[:3,3]=O
alltiles=[];layers=[];fullscene=trimesh.Scene()
def export_tiles(key,nearby,farby=None):
 folder=T/key;folder.mkdir(parents=True,exist_ok=True);children=[];allv=[];neartris=0;fartris=0;bs=0
 for cell,ml in sorted(nearby.items()):
  name=f'{cell[0]}-{cell[1]}';mesh=trimesh.util.concatenate(ml);pts=enu_of(mesh);allv.append(pts);mesh.export(folder/f'{name}-near.glb');neartris+=len(mesh.faces)
  node={'boundingVolume':volume(pts),'geometricError':0,'content':{'uri':f'{name}-near.glb'}}
  if farby is not None:
   far=trimesh.util.concatenate(farby[cell]);far.export(folder/f'{name}-far.glb');fartris+=len(far.faces);both=np.concatenate([pts,enu_of(far)]);allv[-1]=both
   node={'boundingVolume':volume(both),'geometricError':12,'refine':'REPLACE','content':{'uri':f'{name}-far.glb'},'children':[node]}
  children.append(node);bs+=len(ml)
  alltiles.append({'layer':key,'tile_id':name,'near_triangles':len(mesh.faces),'near_bytes':(folder/f'{name}-near.glb').stat().st_size,'source_objects':len(ml)})
 assert children
 root={'boundingVolume':volume(np.concatenate(allv)),'geometricError':1024,'refine':'REPLACE','transform':transformmat.T.reshape(-1).tolist(),'children':children}
 ts={'asset':{'version':'1.1','generator':'SCAU map2model integration; pinned engine, ENU georeference'},'geometricError':2048,'root':root};write(folder/'tileset.json',ts)
 layers.append({'layer':key,'url':f'tiles/{key}/tileset.json','cells':len(children),'near_triangles':neartris,'far_triangles':fartris,'has_lod':farby is not None})
 print('Tiled',key,len(children),'cells;',neartris,'/',fartris,'triangles',flush=True)
 fullscene.add_geometry(trimesh.util.concatenate([m for ml in nearby.values() for m in ml]),node_name=key,geom_name=key)
export_tiles('buildings',near_groups,far_groups)
# Reuse phase-1 roads/water/terrain/vegetation geometry unchanged; only spatially batch faces.
for layer in baseline['layers']:
 key=layer['layer']
 if key=='buildings':continue
 scene=trimesh.load(P/'dist'/layer['url'],force='scene',process=False);mesh=scene.to_mesh();pts=enu_of(mesh);cent=pts[mesh.faces].mean(axis=1);ids=np.floor((cent[:,:2]-[minx,miny])/500).astype(int);batches=collections.defaultdict(list)
 for cell in np.unique(ids,axis=0):
  use=np.flatnonzero(np.all(ids==cell,axis=1));sub=mesh.submesh([use],append=True);batches[tuple(cell)].append(paint(sub,colors[key]))
 export_tiles(key,batches)
fullscene.export(U/'campus-integrated.glb')
summary={'baseline_osm_buildings':len(osm),'overture_raw_buildings_in_bbox':len(raw['features']),'overture_campus_candidates':len(overture),'overture_duplicates_dropped':len(dups),'map2model_duplicate_parts_dropped':dropped,'overture_added':sum(f['properties']['dataset']=='Overture Maps' for f in features),'review_candidates':len(review),'spatial_conflict_candidates':len(conflict_ids),'spatial_conflict_ids':conflict_ids,'buildings':len(features),'height_sources':dict(counts),'modeled_buildings':len(models),'model_failures':0,'max_footprint_displacement_m':maxerr,'max_lod_planar_deviation_m':maxloderr,'campus_boundary_area_m2':baseline['stats']['osm_boundary_area_m2'],'real_campus_coverage_percent':None,'real_building_coverage_percent':None,'original_files_unchanged':True,'overture_release':'2026-11-18.0','software_engine':'map2model','upstream_commit':'97458a08f324417b980c1f31f8592d75be44735d','building_cells':len(near_groups),'tilesets':len(layers),'near_triangles':sum(l['near_triangles'] for l in layers),'all_source_osm_ids_preserved':len(osm)==len({f['properties']['feature_id'] for f in features if f['properties']['dataset']=='OpenStreetMap'})}
stats=copy.deepcopy(baseline['stats']);stats.update(buildings=len(features),modeled_building_objects=len(features),height_sources=dict(counts),overture_added=summary['overture_added'],triangles_full_scene=summary['near_triangles'])
config={**baseline,'stats':stats,'tilesets':layers,'integration':summary};config.pop('building_tiles',None);config.pop('layers',None)
write(D/'manifest.json',config);write(D/'integration-checks.json',summary);write(D/'tile-index.json',alltiles)
hashes=read(RAW/'baseline-files.json');changed=[str(p) for p,h in hashes.items() if hashlib.sha256((P/p).read_bytes()).hexdigest()!=h];assert not changed,changed
assert len(models)==len(features) and maxerr<.02 and summary['all_source_osm_ids_preserved']
write(RAW/'runtime-versions.json',{n:importlib.metadata.version(n) for n in ['overturemaps','pyarrow','httpx','pydantic-settings','numpy','trimesh','shapely','pyproj']})
print(json.dumps(summary,indent=2),flush=True)
