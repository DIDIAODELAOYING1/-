"""Independent audit of exported GLB vertices against source building footprints."""
from pathlib import Path
import json,math
import numpy as np
import trimesh
from scipy.spatial import cKDTree
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer,CRS
P=Path(__file__).resolve().parents[1];D=P/'dist/data';manifest=json.loads((D/'manifest.json').read_text(encoding='utf-8'));fs=json.loads((D/'buildings.geojson').read_text(encoding='utf-8'))['features']
scene=trimesh.load(P/'dist/models/buildings-individual.glb',force='scene',process=False)
lon,lat,h=manifest['origin'];lo,la=map(math.radians,[lon,lat]);origin=np.array(Transformer.from_crs(4979,4978,always_xy=True).transform(lon,lat,h));rot=np.array([[-math.sin(lo),math.cos(lo),0],[-math.sin(la)*math.cos(lo),-math.sin(la)*math.sin(lo),math.cos(la)],[math.cos(la)*math.cos(lo),math.cos(la)*math.sin(lo),math.sin(la)]])
rev=Transformer.from_crs(4978,4979,always_xy=True);proj=Transformer.from_crs(4326,CRS.from_user_input(manifest['local_crs']),always_xy=True)
missing=[];maxerror=0;maxheighterror=0;checked=0
for f in fs:
 p=f['properties'];name=f'{p["osm_type"]}-{p["osm_id"]}'
 if name not in scene.graph.nodes_geometry:missing.append(name);continue
 matrix,geom=scene.graph[name];m=scene.geometry[geom];vs=trimesh.transform_points(m.vertices,matrix)
 enu=np.column_stack([vs[:,0],-vs[:,2],vs[:,1]]);xyz=enu@rot+origin;lon,lat,hh=rev.transform(xyz[:,0],xyz[:,1],xyz[:,2]);x,y=proj.transform(lon,lat);tree=cKDTree(np.column_stack([x,y]))
 g=transform(proj.transform,shape(f['geometry']));parts=list(g.geoms) if hasattr(g,'geoms') else [g]
 ringpoints=[c for poly in parts for ring in [poly.exterior,*poly.interiors] for c in ring.coords]
 err=float(tree.query(np.array(ringpoints)[:,:2])[0].max());maxerror=max(maxerror,err);maxheighterror=max(maxheighterror,abs(float(np.ptp(hh))-p['height_m']));checked+=1
result={'exported_model_buildings':checked,'missing_nodes':missing,'max_footprint_vertex_displacement_m':round(maxerror,6),'max_building_height_error_m':round(maxheighterror,6),'tolerance_m':.02,'passed':not missing and checked==len(fs) and maxerror<.02 and maxheighterror<.02,'axis_mapping':'glTF(X,Y,Z)->ENU(X,-Z,Y); Cesium forwardAxis=X, upAxis=Y'}
(D/'export-geometry-checks.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2));assert result['passed']
