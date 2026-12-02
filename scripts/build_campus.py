"""Rebuild all GIS layers and low-poly GLBs from the archived OSM and Skadi data.
No building coordinates are synthesized. Python 3.10+, see requirements.txt.
"""
from pathlib import Path
import json, gzip, math, struct, re, hashlib, shutil, collections
import numpy as np
import trimesh
from shapely.geometry import Polygon, MultiPolygon, LineString, Point, box, shape, mapping
from shapely.ops import polygonize, unary_union, transform
from shapely import make_valid, segmentize
from pyproj import CRS, Transformer

ROOT=Path(__file__).resolve().parents[1]; RAW=ROOT/'data/raw'; DATA=ROOT/'dist/data'; MODELS=ROOT/'dist/models'
DATA.mkdir(parents=True,exist_ok=True);MODELS.mkdir(parents=True,exist_ok=True)
ORIGIN=[113.3532,23.1606,0.0]
local=CRS.from_proj4(f'+proj=aeqd +lat_0={ORIGIN[1]} +lon_0={ORIGIN[0]} +datum=WGS84 +units=m')
FWD=Transformer.from_crs(4326,local,always_xy=True).transform
INV=Transformer.from_crs(local,4326,always_xy=True).transform
ECEF=Transformer.from_crs(4979,4978,always_xy=True)
O=np.array(ECEF.transform(*ORIGIN));lon,lat=map(math.radians,ORIGIN[:2])
R=np.array([[-math.sin(lon),math.cos(lon),0],[-math.sin(lat)*math.cos(lon),-math.sin(lat)*math.sin(lon),math.cos(lat)],[math.cos(lat)*math.cos(lon),math.cos(lat)*math.sin(lon),math.sin(lat)]])
dem=np.frombuffer(gzip.open(RAW/'N23E113.hgt.gz','rb').read(),dtype='>i2');N=int(math.sqrt(dem.size));dem=dem.reshape(N,N)
gd=(RAW/'egm96_15.gtx').read_bytes();lat0,lon0,dy,dx,nr,nc=struct.unpack('>ddddii',gd[:40]);geoid=np.frombuffer(gd[40:],dtype='>f4').reshape(nr,nc)
def bilinear(a,x,y):
 x=np.clip(x,0,a.shape[1]-1.000001);y=np.clip(y,0,a.shape[0]-1.000001);i=np.floor(x).astype(int);j=np.floor(y).astype(int);u=x-i;v=y-j
 return a[j,i]*(1-u)*(1-v)+a[j,i+1]*u*(1-v)+a[j+1,i]*(1-u)*v+a[j+1,i+1]*u*v
def raw_height(x,y):
 lo,la=INV(np.asarray(x),np.asarray(y));h=bilinear(dem,(np.asarray(lo)-113)*(N-1),(24-np.asarray(la))*(N-1))
 return h
def height(x,y):
 # Piecewise linear surface on the SAME 30 m triangles used by every layer.
 x=np.asarray(x);y=np.asarray(y);x0=np.floor(x/30)*30;y0=np.floor(y/30)*30;u=(x-x0)/30;v=(y-y0)/30
 h00=raw_height(x0,y0);h10=raw_height(x0+30,y0);h01=raw_height(x0,y0+30);h11=raw_height(x0+30,y0+30)
 return np.where(u>=v,h00*(1-u)+h10*(u-v)+h11*v,h00*(1-v)+h11*u+h01*(v-u))
def undulation(lo,la):return bilinear(geoid,(np.asarray(lo)-lon0)/dx,(np.asarray(la)-lat0)/dy)
def vertices(xy,h):
 xy=np.asarray(xy);lo,la=INV(xy[:,0],xy[:,1]);h=np.broadcast_to(h,len(xy));xyz=np.array(ECEF.transform(lo,la,h+undulation(lo,la))).T
 enu=(xyz-O)@R.T
 return enu[:,[0,2,1]]*np.array([1,1,-1]) # glTF Y-up; X east, -Z north
def polys(g):
 if g.is_empty:return []
 if isinstance(g,Polygon):return [g]
 return [p for c in getattr(g,'geoms',[]) for p in polys(c)]
def lines(g):
 if isinstance(g,LineString):return [g]
 return [p for c in getattr(g,'geoms',[]) for p in lines(c)]
def relpoly(e):
 rings={}
 for role in ['outer','inner']:
  ls=[LineString([(p['lon'],p['lat']) for p in m['geometry']]) for m in e.get('members',[]) if m['type']=='way' and m.get('geometry') and m.get('role','outer')==role]
  rings[role]=unary_union(list(polygonize(ls))) if ls else Polygon()
 return make_valid(rings['outer'].difference(rings['inner']))
def geom(e):
 if e['type']=='relation':return relpoly(e)
 if e['type']=='node':return Point(e['lon'],e['lat'])
 c=[(p['lon'],p['lat']) for p in e.get('geometry',[])]
 if len(c)<2:return None
 if len(c)>3 and c[0]==c[-1]:return make_valid(Polygon(c))
 return LineString(c)
def feature(g,p):return {'type':'Feature','geometry':mapping(transform(INV,g)),'properties':p}
def writejson(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
def save_geo(name,fs):writejson(DATA/f'{name}.geojson',{'type':'FeatureCollection','features':fs})
raw=json.loads((RAW/'osm-features.json').read_text(encoding='utf-8')); boundary_element=json.loads((RAW/'osm-boundary.json').read_text(encoding='utf-8'))['elements'][0]
boundary=transform(FWD,relpoly(boundary_element));bounds=boundary.bounds
save_geo('boundary',[feature(boundary,{'osm_type':'relation','osm_id':12384400,'source':'OpenStreetMap','status':'OSM mapped boundary; legal/official completeness unverified','area_m2':round(boundary.area,2)})])
records=[];errors=[];consumed=set()
for e in raw['elements']:
 if e['type']=='relation' and ('building' in e['tags'] or e['tags'].get('type')=='multipolygon'):
  if any(k in e['tags'] for k in ['building','natural','landuse','leisure','water']):consumed.update(m['ref'] for m in e.get('members',[]) if m['type']=='way')
for e in raw['elements']:
 if not e['tags']:continue
 if e['type']=='way' and e['id'] in consumed:continue
 try:
  g=geom(e)
  if g is None or g.is_empty:continue
  g=transform(FWD,g)
  records.append((e,g))
 except Exception as ex:errors.append({'osm_type':e['type'],'osm_id':e['id'],'reason':str(ex)})
groups={k:[] for k in ['buildings','roads','water','green','sports','public','trees','unverified_buildings','building_pois_without_footprints']}
COLORS={'terrain':[204,215,207,255],'buildings':[239,242,241,255],'roads':[185,194,194,255],'water':[86,158,191,255],'green':[114,157,111,255],'sports':[100,155,134,255],'public':[209,214,210,255],'trees':[73,119,83,255],'boundary':[34,107,88,255]}
meshes={k:[] for k in COLORS};building_meshes=[];tile_groups=collections.defaultdict(list);height_sources=collections.Counter();skipped=[]
def props(e):return {'osm_type':e['type'],'osm_id':e['id'],'source':'OpenStreetMap','source_url':f'https://www.openstreetmap.org/{e["type"]}/{e["id"]}','osm_timestamp':e.get('timestamp'),'tags':e['tags'],'name':e['tags'].get('name',e['tags'].get('name:en',''))}
def num(s):
 try:return float(re.search(r'-?\d+(?:\.\d+)?',str(s)).group())
 except:return None
def building_height(t):
 h=num(t.get('height'))
 if h and h>0:return h,'osm_height','OSM height tag, not independently surveyed'
 l=num(t.get('building:levels'))
 if l and l>0:return round(l*3.3,2),'levels_estimate','OSM building:levels × assumed 3.3 m per floor'
 kind=t.get('building','yes'); est={'dormitory':19.8,'residential':19.8,'apartments':19.8,'university':16.5,'college':16.5,'school':16.5,'hall':9.0,'sports_hall':12.0,'stadium':12.0,'greenhouse':4.0,'shed':3.0,'roof':3.0,'garage':3.0}.get(kind,12.0)
 return est,'typology_estimate','Unknown height: fixed typology rule; not a measured height'
def surface(g,key,offset=.12,flat=None,grid=True):
 pieces=[]
 if grid:
  a,b,c,d=g.bounds
  for x in np.arange(math.floor(a/30)*30,c,30):
   for y in np.arange(math.floor(b/30)*30,d,30):
    if g.intersects(box(x,y,x+30,y+30)):
     for tri in [Polygon([(x,y),(x+30,y),(x+30,y+30)]),Polygon([(x,y),(x+30,y+30),(x,y+30)])]:
      pieces.extend(polys(g.intersection(tri)))
 else:pieces=polys(g)
 out=[]
 for p in pieces:
  if p.area<.01:continue
  try:
   xy,faces=trimesh.creation.triangulate_polygon(p,engine='earcut')
   hh=height(xy[:,0],xy[:,1])+offset if flat is None else np.full(len(xy),flat+offset)
   m=trimesh.Trimesh(vertices(xy,hh),faces,process=False);m.fix_normals();out.append(m)
  except Exception as ex:errors.append({'layer':key,'reason':str(ex),'area':p.area})
 if out:meshes[key].append(trimesh.util.concatenate(out))

print('Boundary established',round(boundary.area),flush=True)
# One exact terrain footprint for every mapped campus polygon, sampled on a 30 m grid.
surface(boundary,'terrain',0)
for e,g in records:
 t=e['tags'];p=props(e)
 if 'building' in t and t['building']!='no':
  if not polys(g):
   if boundary.intersects(g):groups['building_pois_without_footprints'].append(feature(g,{**p,'status':'missing_footprint'}))
   continue
  if not g.intersects(boundary):
   groups['unverified_buildings'].append(feature(g,{**p,'campus_membership':'outside_osm_boundary_unverified'}));continue
  h,source,rule=building_height(t);height_sources[source]+=1
  base=float(height(g.centroid.x,g.centroid.y));p.update(height_m=h,height_source=source,height_rule=rule,height_estimated=source!='osm_height',ground_height_egm96_m=round(base,2),footprint_area_m2=round(g.area,2),campus_membership='intersects_osm_boundary',crosses_boundary=not boundary.covers(g))
  groups['buildings'].append(feature(g,p));part=[]
  for poly in polys(g):
   try:
    m=trimesh.creation.extrude_polygon(poly,h,engine='earcut');xy=np.asarray(m.vertices[:,:2]);m.vertices=vertices(xy,base+m.vertices[:,2]);m.fix_normals();part.append(m)
   except Exception as ex:skipped.append({**p,'reason':str(ex)})
  if part:
   m=trimesh.util.concatenate(part);meshes['buildings'].append(m);building_meshes.append((p,m))
   tile_groups[(int((g.centroid.x-bounds[0])//500),int((g.centroid.y-bounds[1])//500))].append(m)
  continue
 if not g.intersects(boundary):continue
 clipped=g.intersection(boundary)
 if 'highway' in t and t['highway'] not in ['bus_stop','traffic_signals','crossing','street_lamp','turning_circle','elevator','proposed','construction','stop','give_way','motorway_junction','speed_camera']:
  lns=lines(g)
  if lns:
   realwidth=num(t.get('width'));width=realwidth or {'footway':2,'path':1.8,'steps':2,'cycleway':2.5,'pedestrian':5,'service':5,'residential':6,'unclassified':6,'tertiary':8,'secondary':10,'primary':12,'motorway':18,'motorway_link':8}.get(t['highway'],5)
   width=max(.5,min(40,width));p.update(width_m=width,width_source='osm_width' if realwidth else 'class_estimate',length_m=round(clipped.length,2))
   groups['roads'].append(feature(clipped,p));surface(g.buffer(width/2,cap_style=2).intersection(boundary),'roads',.3)
  elif polys(g) and t.get('area')=='yes':groups['public'].append(feature(clipped,p));surface(clipped,'public',.28)
 if t.get('natural')=='water' or 'water' in t or t.get('waterway') in ['river','stream','canal','drain','riverbank'] or t.get('leisure')=='swimming_pool':
  gg=clipped
  if lines(gg):p['width_m']=num(t.get('width')) or 3;p['width_source']='osm_width' if t.get('width') else 'estimated';gg=gg.buffer(p['width_m']/2).intersection(boundary)
  if polys(gg):
   p['water_level_source']='median DEM, estimated; not measured water level';groups['water'].append(feature(gg,p))
   # Flattening all water vertices onto a plausible DEM median, terrain is cut below separately below.
   for po in polys(gg):
    pts=np.asarray(segmentize(po.exterior,10).coords);level=float(np.median(height(pts[:,0],pts[:,1])))
    surface(po,'water',.55,flat=level,grid=False)
 if t.get('landuse') in ['grass','forest','meadow','orchard','farmland','plant_nursery','vineyard'] or t.get('natural') in ['wood','grassland','scrub','heath'] or t.get('leisure') in ['garden','park']:
  if polys(clipped):groups['green'].append(feature(clipped,p));surface(clipped,'green',.16)
 if t.get('leisure') in ['pitch','track','stadium','sports_centre']:
  if polys(clipped):groups['sports'].append(feature(clipped,p));surface(clipped,'sports',.2)
 if t.get('amenity')=='parking' or t.get('place')=='square' or t.get('landuse')=='plaza':
  if polys(clipped):groups['public'].append(feature(clipped,p));surface(clipped,'public',.25)
 if t.get('natural')=='tree' and isinstance(g,Point):groups['trees'].append(feature(g,{**p,'placement_source':'OSM mapped tree','height_m':6,'height_estimated':True}))

# Cut actual mapped water footprints out of the terrain, so lakes cannot be hidden.
water_shapes=[shape(f['geometry']) for f in groups['water']]
water_local=[transform(FWD,g) for g in water_shapes]
if water_local:
 waters=unary_union(water_local)
 meshes['terrain']=[];surface(boundary.difference(waters),'terrain',0)

# Tree placeholders use a deterministic grid ONLY inside mapped vegetation; no invented trees in unknown land.
green=unary_union([transform(FWD,shape(f['geometry'])) for f in groups['green']]) if groups['green'] else Polygon()
obstacles=unary_union([transform(FWD,shape(f['geometry'])).buffer(4) for f in groups['buildings']]+water_local+[transform(FWD,shape(f['geometry'])).buffer(f['properties'].get('width_m',5)/2+3) for f in groups['roads']])
for x in np.arange(math.ceil(bounds[0]/55)*55,bounds[2],55):
 for y in np.arange(math.ceil(bounds[1]/55)*55,bounds[3],55):
  pt=Point(x,y)
  if green.contains(pt) and not obstacles.intersects(pt):groups['trees'].append(feature(pt,{'placement_source':'vegetation_grid_placeholder','not_a_surveyed_tree':True,'height_m':6,'height_estimated':True}))
for f in groups['trees']:
 g=transform(FWD,shape(f['geometry']));base=float(height(g.x,g.y));m=trimesh.creation.icosphere(subdivisions=0,radius=3.5);m.vertices=m.vertices*np.array([1,1,1.4])+[g.x,g.y,base+5];xy=m.vertices[:,:2].copy();m.vertices=vertices(xy,m.vertices[:,2]);meshes['trees'].append(m)
# Exact campus boundary, a narrow raised ribbon.
surface(boundary.boundary.buffer(1.5),'boundary',.8)
for k,v in groups.items():save_geo(k,v)
writejson(DATA/'geometry-issues.json',{'issues':errors,'building_failures':skipped})

def materialize(mesh,key):
 m=mesh.copy();m.unmerge_vertices()
 color=np.array(COLORS[key],dtype=float)/255;rgb=color[:3];color[:3]=np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)
 m.visual=trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(baseColorFactor=color,metallicFactor=0,roughnessFactor=.95,doubleSided=True));return m
allscene=trimesh.Scene();manifest=[]
for key,ml in meshes.items():
 if not ml:continue
 m=materialize(trimesh.util.concatenate(ml),key);out=MODELS/f'{key}.glb';m.export(out)
 allscene.add_geometry(m,node_name=key,geom_name=key)
 manifest.append({'layer':key,'url':f'models/{key}.glb','triangles':len(m.faces),'vertices':len(m.vertices),'bytes':out.stat().st_size})
allscene.export(MODELS/'campus.glb')
bs=trimesh.Scene()
for p,m in building_meshes:bs.add_geometry(materialize(m,'buildings'),node_name=f'{p["osm_type"]}-{p["osm_id"]}',metadata=p)
bs.export(MODELS/'buildings-individual.glb')
tiles=[]
for (i,j),ml in tile_groups.items():
 m=materialize(trimesh.util.concatenate(ml),'buildings');name=f'building-tiles/{i}-{j}.glb';path=MODELS/name;path.parent.mkdir(exist_ok=True);m.export(path)
 # Roof-only LOD retains every footprint; cut the vertical faces at very long distances.
 mask=np.abs(m.face_normals[:,1])>.5;far=m.submesh([np.flatnonzero(mask)],append=True);far.export(MODELS/f'building-tiles/{i}-{j}-far.glb')
 tiles.append({'url':f'models/{name}','far_url':f'models/building-tiles/{i}-{j}-far.glb','buildings':len(ml),'triangles':len(m.faces),'far_triangles':len(far.faces)})
hh=[]
for x in np.arange(bounds[0],bounds[2],30):
 for y in np.arange(bounds[1],bounds[3],30):
  if boundary.contains(Point(x,y)):hh.append(float(height(x,y)))
stats={'osm_building_objects_in_extract':sum('building' in e['tags'] for e in raw['elements']),'buildings':len(groups['buildings']),'modeled_building_objects':len(building_meshes),'building_model_failures':len(skipped),'height_sources':dict(height_sources),'roads':len(groups['roads']),'road_length_m':round(sum(f['properties']['length_m'] for f in groups['roads'])),'water':len(groups['water']),'green':len(groups['green']),'sports':len(groups['sports']),'public':len(groups['public']),'trees':len(groups['trees']),'tree_placeholders':sum(f['properties'].get('not_a_surveyed_tree',False) for f in groups['trees']),'unverified_buildings_outside_boundary':len(groups['unverified_buildings']),'point_buildings_missing_footprints':len(groups['building_pois_without_footprints']),'osm_boundary_area_m2':round(boundary.area,2),'official_area_mu':4395,'official_area_m2':2930000,'boundary_area_ratio_to_official_percent':round(boundary.area/2930000*100,2),'campus_boundary_geometric_coverage_percent':None,'real_building_coverage_percent':None,'acquired_footprint_model_completion_percent':round(len(building_meshes)/len(groups['buildings'])*100,2),'terrain_min_egm96_m':round(min(hh),2),'terrain_max_egm96_m':round(max(hh),2),'dem_post_spacing_arcseconds':3600/(N-1),'dem_void_samples':sum(h<=-32000 for h in hh),'geoid_undulation_m':round(float(undulation(*ORIGIN[:2])),3),'geometry_issue_count':len(errors),'triangles_full_scene':sum(m['triangles'] for m in manifest)}
config={'title':'华南农业大学 · 五山校部','origin':ORIGIN,'bounds_wgs84':list(transform(INV,boundary).bounds),'local_crs':local.to_string(),'coordinate_notes':'GeoJSON WGS84; mesh ECEF-derived local ENU, glTF Y-up (east, up, -north); 1 model unit = 1 metre; H(EGM96)+N(EGM96 grid)=h(WGS84).','stats':stats,'layers':manifest,'building_tiles':tiles,'snapshot':'2026-12-02','osm_boundary_relation':12384400,'source_osm_timestamp':json.loads((RAW/'osm-boundary.json').read_text(encoding='utf-8')).get('osm3s',{}).get('timestamp_osm_base')}
writejson(DATA/'manifest.json',config)
# Small browser overview for footprint-based metadata inspection and labels.
print(json.dumps(stats,ensure_ascii=False,indent=2),flush=True)
assert not skipped, 'Every acquired campus building must model successfully'
assert not errors, 'Review geometry issues before delivery'
assert stats['dem_void_samples']==0
