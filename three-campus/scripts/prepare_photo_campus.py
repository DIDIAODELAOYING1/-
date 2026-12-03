"""Prepare geographically anchored photo models and a separate display extent."""
import base64
from collections import defaultdict
import heapq
import io
import math
import os
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

import geopandas as gpd
import numpy as np
from PIL import Image
import shapely
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Point, Polygon, box, mapping, shape
from shapely.strtree import STRtree

from photo_catalog import PHOTOS, SOURCES, SOUTH_GATE_NAME
from prepare_scene import drape, read, sha, simple_parts, write
from add_campus_detail import facade
from marked_sites import prepare as prepare_marked
from campus_vegetation import earth_overlay, layout

ROOT = Path(__file__).resolve().parents[4]
SITE = ROOT / 'work/campus-site'
WEB = SITE / 'three-campus/public/data'
OUTPUT = ROOT / 'outputs/phase6'
SCRATCH = ROOT / 'work/phase6'
sys.path.insert(0, str(SITE / 'scripts/upgrade'))
import geography as geo

LANDMARKS = {
    'history': ('osm:way:614119155', '校史馆', '历史建筑', '8915416762', 86, 3, 16.5),
    'admin': ('osm:way:614119172', '行政楼', '行政楼', None, 0, 11, 36.3),
    'museum': ('osm:way:205503560', '华南农业博物馆', '博物馆', '8019792962', 2, 3, 13.2),
    'teaching': ('osm:way:205495146', '第四教学楼', '教学楼', None, 0, None, 19.8),
    'hall': ('osm:way:205489317', '红满堂', '历史建筑', None, 0, None, 9),
    'track': ('osm:way:205495150', '东区操场西看台', '看台', None, 90, None, 12),
    'teaching-annex': ('osm:way:205381523', '公共基础课实验教学中心', '教学楼', None, 0, None, 16.5),
    'teaching-podium': ('osm:way:205495149', '第四教学楼前圆形讲堂（待核名）', '教学区建筑', None, 0, None, 16.5),
}
GYM_SOURCE = 'https://www.archiposition.com/items/9628ce9147'
DAIRY_SOURCE = 'https://scau.edu.cn/2025/1216/c1300a424798/page.htm'
LIBRARY_SOURCE = 'https://lib.scau.edu.cn/grgm/list.htm'
QILIN_SOURCE = 'https://news.southcn.com/node_54a44f01a2/5fb8ba30b1.shtml'
REVISED = {
    'gym-competition': ('1492101744', '奥冠体育馆 · 竞赛馆', '体育馆', 0, None, 23.7, GYM_SOURCE),
    'gym-training': ('1492101745', '奥冠体育馆 · 训练馆', '体育馆', 0, None, 15.8, GYM_SOURCE),
    'gym-pool': ('1492101743', '奥冠体育馆 · 游泳馆', '体育馆', 0, None, 12.3, GYM_SOURCE),
    'gym-terrace': ('1492101746', '奥冠体育馆 · 二层平台与树伞广场', '连廊与广场', 0, None, 6.7, GYM_SOURCE),
    'dairy': ('360207032', '华农酸奶文化馆', '历史建筑', -1, 1, 7.6, DAIRY_SOURCE),
    'dining': ('205491391', '荷园饭堂', '饭堂', -1, 3, 15.0, QILIN_SOURCE),
    'fifth': ('957193796', '第五教学楼', '教学楼', -1, 7, 27.5, QILIN_SOURCE),
    'library': ('614119184', '图书馆总馆', '图书馆', -12, 4, 13.2, LIBRARY_SOURCE),
}
for i,(fid,h) in enumerate(zip(('516062691','516062693','516063459','516063460','939233109'),(12.2,12.2,11.7,12.4,12.4),strict=True),1):
    REVISED[f'dairy-dorm-{i}']=(fid,f'小五山宿舍 · 轮廓 {i}', '宿舍楼', -4, 3, h, DAIRY_SOURCE)
for i,(fid,h) in enumerate(zip(('1159609632','1159609633','1159609634','1159609638','1159609640'),(21.0,21.0,21.0,23.3,20.2),strict=True),1):
    REVISED[f'qilin-dorm-{i}']=(fid,f'启林南宿舍 · 轮廓 {i}', '宿舍楼', 1, round(h/3.25), h, QILIN_SOURCE)
REVISED['qilin-adjacent']=('1018954948','荷园相邻馆体（待核名）','校园建筑',1,3,13.2,QILIN_SOURCE)
LOCAL = {'south-gate': (SOUTH_GATE_NAME, 20, 6.9),
         'memorial': ('农林讲习所门楼', 19.7, 8.1)}
CAMERAS = [
    ((0,-64,4.0),(0,-1,8.1),32,'中高 · 学校确认坐东向西，位置和焦距试配'),
    ((.5,-29,1.45),(0,0,3.8),24,'局部 · 牌坊在景区中的准确点位与轴线待确认'),
    ((0,-209,58),(0,0,14),29,'中 · 南侧广场轴线与主楼对应'),
    ((-243,-415,121),(0,4,12),24,'低 · 斜向机位和长焦依据照片试配'),
    ((77,-380,264),(4,38,6),53,'中低 · 依据湖岸、广场和主楼关系试配'),
    ((0,-63,2.4),(0,-9,6),57,'中 · 馆名点与门前轴线校核，焦距试配'),
    ((-106,43,12),(38,55,8),44,'低 · 建筑群轴线试配，钟塔平面缺控制点'),
    ((0,-62,1.75),(0,0,8),34,'中低 · 圆形主体可定位，环廊入口朝向试配'),
    ((0,83,1.75),(0,2,6),49,'中高 · 三个独立 OSM 轮廓约束西向视角'),
    ((0,-46,2.3),(0,0,3.3),30,'局部 · 官方定位西岸，未确认精确平面位置'),
]


def project(geom):
    return shapely.transform(geom, geo.FWD, interleaved=False)


def inverse(geom):
    return shapely.transform(geom, geo.INV, interleaved=False)


def feature(geom, **props):
    return {'type': 'Feature', 'properties': props, 'geometry': mapping(geom)}


def layer(name):
    return read(SITE / f'dist/upgrade/data/{name}.geojson')['features']


def frame_outline(geom, turn):
    axis = math.radians(turn)
    u, v = (math.cos(axis), -math.sin(axis)), (math.sin(axis), math.cos(axis))
    poly = max(simple_parts(geom, 'Polygon'), key=lambda p: p.area)
    shell = np.array(poly.exterior.coords)
    uv = shell @ np.array([u, v]).T
    center_uv = (uv.max(axis=0) + uv.min(axis=0)) / 2
    center = center_uv @ np.array([u, v])
    return center, u, v, uv.max(axis=0) - uv.min(axis=0)


def mesh_parts(geom):
    parts=[]
    for polygon in simple_parts(shapely.orient_polygons(geom), 'Polygon'):
        rings=[list(ring.coords)[:-1] for ring in (polygon.exterior,*polygon.interiors)]
        vertices=[point for ring in rings for point in ring]
        indices={point:i for i,point in enumerate(vertices)}
        faces=[[indices[p] for p in face.exterior.coords[:-1]]
               for face in shapely.orient_polygons(shapely.constrained_delaunay_triangles(polygon)).geoms]
        parts.append(dict(vertices=vertices,rings=[len(ring) for ring in rings],faces=faces))
    return parts


def architectural_parts(spec, local_geom):
    key=spec['key']
    if key=='library':
        west=local_geom.intersection(box(-130,-130,-30,130))
        rear=local_geom.intersection(box(-30,28,130,130))
        main=local_geom.difference(west.union(rear))
        spec['library_blocks']=[dict(parts=mesh_parts(region),height=h,floors=levels)
                                for region,h,levels in ((main,13.2,4),(west,10.4,3),(rear,16.5,5))]
        poly=max(simple_parts(shapely.orient_polygons(main),'Polygon'),key=lambda p:p.area)
        edges=list(zip(poly.exterior.coords,list(poly.exterior.coords)[1:]))
        candidates=[(a,b) for a,b in edges if b[0]-a[0]>17 and abs(b[1]-a[1])<2
                    and abs((a[0]+b[0])/2)<29]
        if not candidates:
            raise ValueError('图书馆中央入口轴线未与轮廓匹配')
        a,b=min(candidates,key=lambda edge: (edge[0][1]+edge[1][1])/2)
        spec['front']=[(a[0]+b[0])/2,(a[1]+b[1])/2]
    if key in ('dining','fifth','qilin-adjacent') or key.startswith('qilin-dorm-'):
        xmin,ymin,xmax,ymax=local_geom.bounds
        dx,dy=(3.2,7.3) if key.startswith('qilin-dorm-') else (13.,8.)
        spec['roof_bays']=[[float(x),float(y),dx,dy] for x in np.arange(xmin+4,xmax,dx+1.0)
                           for y in np.arange(ymin+4,ymax,dy+.95)
                           if local_geom.covers(box(x-dx/2,y-dy/2,x+dx/2,y+dy/2))]


def export_roads(extent, parcels):
    xml_path = SITE / 'data/raw/osm-map.osm'
    osm = ET.parse(xml_path).getroot()
    nodes = {int(node.attrib['id']): (float(node.attrib['lon']), float(node.attrib['lat'])) for node in osm.findall('node')}
    en = geo.FWD(*np.asarray(list(nodes.values())).T)
    coords = dict(zip(nodes, zip(*en, strict=True), strict=True))
    graph, roads = defaultdict(list), []
    drape_groups = defaultdict(list)
    for way in osm.findall('way'):
        tags = {tag.attrib['k']: tag.attrib['v'] for tag in way.findall('tag')}
        highway = tags.get('highway')
        refs = [int(nd.attrib['ref']) for nd in way.findall('nd')]
        if not highway or highway in ('proposed', 'construction', 'abandoned', 'raceway') or len(refs) < 2:
            continue
        if any(ref not in coords for ref in refs):
            continue
        line = LineString([coords[ref] for ref in refs])
        pieces = simple_parts(line.intersection(extent), 'LineString')
        if not pieces:
            continue
        fid = way.attrib['id']
        width = geo.num(tags.get('width'))
        widths = {'motorway': 12, 'trunk': 9, 'primary': 8, 'secondary': 8, 'tertiary': 6, 'service': 4.4,
                  'residential': 5.2, 'unclassified': 5, 'living_street': 4.2, 'cycleway': 2.2, 'steps': 1.6}
        used_width = width if width and .7 <= width <= 35 else widths.get(highway, 2.1)
        for piece in pieces:
            roads.append(feature(inverse(piece), source_id=f'osm:way:{fid}', name=tags.get('name', ''),
                                 highway=highway, width_m=used_width, width_source='OSM / 类型暂估',
                                 length_m=round(piece.length, 2), source_url=f'https://www.openstreetmap.org/way/{fid}',
                                 bridge=tags.get('bridge',''), tunnel=tags.get('tunnel','')))
            if tags.get('tunnel', 'no') == 'no':
                drape_groups['context_roads' if used_width >= 3.5 else 'context_paths'].append(
                    piece.buffer(used_width / 2, quad_segs=2).intersection(extent))
        if highway.startswith(('motorway', 'trunk')) or tags.get('access') in ('no', 'private') or tags.get('foot') == 'no':
            continue
        for a,b in zip(refs, refs[1:]):
            if extent.covers(Point(coords[a])) and extent.covers(Point(coords[b])):
                distance = math.dist(coords[a], coords[b])
                if distance > .001:
                    graph[a].append((distance, b, fid))
                    graph[b].append((distance, a, fid))
    parcel_nodes = [{node for node in graph if polygon.covers(Point(coords[node]))} for polygon in parcels]
    links = []
    for i,j in ((0,1),(1,2),(0,2)):
        starts, targets = parcel_nodes[i], parcel_nodes[j]
        heap = [(0,node) for node in starts]
        heapq.heapify(heap)
        distance = dict.fromkeys(starts, 0.0)
        previous = {}
        while heap:
            cost, node = heapq.heappop(heap)
            if cost != distance[node]:
                continue
            if node in targets:
                track, sources = [node], []
                while node in previous:
                    node, fid = previous[node]
                    track.append(node)
                    sources.append(fid)
                path = LineString([coords[k] for k in reversed(track)])
                links.append(feature(inverse(path), source_ids=','.join(dict.fromkeys(reversed(sources))),
                                     from_parcel=i+1, to_parcel=j+1, route_m=round(cost,2),
                                     usage='OSM 节点连通；通行状态由校方公布'))
                break
            for weight,nxt,fid in graph[node]:
                if cost+weight < distance.get(nxt, math.inf):
                    distance[nxt] = cost + weight
                    previous[nxt] = node, fid
                    heapq.heappush(heap,(cost+weight,nxt))
    return roads, links, drape_groups


def main():
    for path in (OUTPUT/'photos/original', OUTPUT/'gis', SCRATCH, WEB/'photo'):
        path.mkdir(parents=True, exist_ok=True)
    data = read(WEB/'full-campus.json')
    offset = np.array(data['offset'])
    original = read(ROOT/'outputs/phase3-blender/canonical-buildings.geojson')['features']
    canonical = {f['properties']['feature_id']: f for f in original}
    buildings = {f['building_id']: f for f in data['buildings']}
    assert set(buildings) == set(canonical) and len(buildings) == 669 and all(shape(f['geometry']).is_valid for f in original)
    raw = read(SITE/'data/raw/osm-features.json')['elements']
    nodes = {str(el['id']): el for el in raw if el['type'] == 'node'}
    ways = {str(el['id']): el for el in raw if el['type'] == 'way'}
    boundary = layer('boundary')
    union = shapely.union_all([project(shape(row['geometry'])) for row in boundary])
    parcels = sorted(simple_parts(union, 'Polygon'), key=lambda p: p.centroid.x)
    assert len(parcels) == 3
    extent = box(*union.buffer(95).bounds)
    roads, links, surfaces = export_roads(extent, parcels)
    x0,y0,x1,y1 = map(int, extent.bounds)
    grid = [Polygon(tri) for x in range(x0//30*30,x1+30,30) for y in range(y0//30*30,y1+30,30)
            for tri in [((x,y),(x+30,y),(x+30,y+30)), ((x,y),(x+30,y+30),(x,y+30))]]
    tree = STRtree(grid)
    water = shapely.union_all([project(shape(row['geometry'])) for row in layer('water')])
    outside = extent.difference(union)
    data['layers']['context_ground'] = drape(outside, grid, tree, geo, offset, -.045).json()
    for style, parts in surfaces.items():
        outside_roads = shapely.union_all(parts).intersection(outside).difference(water)
        data['layers'][style] = drape(outside_roads, grid, tree, geo, offset, .52).json()
    data['layers'].pop('side', None)
    data['layers'].pop('lip', None)
    data['counts']['context_roads'] = len(roads)
    data['counts']['verified_links'] = len(links)
    data['display_extent_m2'] = extent.area
    specs, points = {}, []
    revised_landmarks={key:(f'osm:way:{fid}',name,kind,None,turn,floors,h)
                       for key,(fid,name,kind,turn,floors,h,source) in REVISED.items()}
    for key,(bid,name,kind,nid,turn,floors,h) in (LANDMARKS | revised_landmarks).items():
        row = buildings[bid]
        geom = project(shape(canonical[bid]['geometry']))
        assert geom.is_valid
        if nid:
            node = nodes[nid]
            assert geom.covers(Point(geo.FWD(node['lon'],node['lat'])))
        center,u,v,size = frame_outline(geom,turn)
        base = geo.vertices([center], geo.height(*center))[0]
        spec = dict(key=key,id=bid,name=name,origin=base.tolist(),turn=turn,width=size[0],depth=size[1],height=h,floors=floors)
        local_geom=affine_transform(geom,(*u,*v,-float(center@u),-float(center@v)))
        spec['parts']=mesh_parts(local_geom)
        architectural_parts(spec,local_geom)
        specs[key] = spec
        asset = f'photo/photo-{key}.glb'
        row.update(label=name, kind=kind, replacement=asset, featured=True, photo_reference='用户照片 P0',
                   photo_note='照片重建 · 尺寸与未见立面包含估算')
        row.pop('facade_rows',None)
        row.pop('facade_source',None)
        if key == 'history':
            row.update(height_class='B', floors=3, height_m=h, height_source='official_floor_reference',
                       height_confidence='校方记载三层，高度按照片和层高估算', height_reference_url=SOURCES[0][-1],
                       photo_note='按正面及补充航拍重建西向庭院、主阁大屋顶、两翼山花及卷棚门廊。')
        if key in REVISED:
            source=REVISED[key][-1]
            measured=key=='gym-competition'
            levels=key=='library'
            row.update(height_m=h,floors=floors,height_class='A' if measured else 'B' if levels else 'C',
                       height_source='designer_reported' if measured else 'official_floor_reference' if levels else 'photo_proportion_estimate',
                       height_confidence=('设计方公布综合馆高度，应用于竞赛馆' if measured else
                                          '馆方公布主楼 4 层，信息楼 3 层，后座 5 层；层高按约 3.3 米估算' if levels else '实景比例与可见楼层估算'),
                       appearance_reference_url=source,height_reference_url=source,
                       photo_note='P0 实拍与既有轮廓配准；饰面参数、局部标高与未见立面为估算。')
            if key=='dairy':
                row['aliases']+=['乙组膳堂','香园','酸奶文化馆']
            if key=='dining':
                row['aliases']+=['荷园','启林南']
            if key.startswith('gym-'):
                row['aliases']+=['奥冠','华南农业大学综合体育馆']
        if key=='gym-terrace':
            candidates=[(x,y) for x,ys in ((35.5,(-571,-581,-593,-605,-617)),(58.6,(-571,-581,-592,-603,-614,-625)),
                                          (71.8,(-579,-590,-601,-612,-623)),(46,(-644,-655)),(63,(-644,-655))) for y in ys]
            canopies=[]
            for i,(x,y) in enumerate(candidates):
                pos=geo.vertices([(x,y)],geo.height(x,y)+.05)[0]-base
                canopies.append([float(pos[0]),float(-pos[2]),float(pos[1]),5.1+(i%4)*.44,math.radians((i%3)*13+3)])
            spec['canopies']=canopies
            spec['stairs']=[[-17,-46,3.15,7.6,8.30],[19,-12,3.85,9.1,8.8]]
            spec['bridge_piers']=[[-17,-15,-2.5],[4,-15,-.7],[23,-15,.1]]
        if key == 'museum':
            row.update(height_class='B', floors=3, height_m=h, height_source='official_floor_reference',
                       height_confidence='馆方与照片显示地上三层；OSM 标四层，原始记录保留', height_reference_url=SOURCES[5][-1])
        if key == 'track':
            row['aliases'] += ['泰山区运动场','东区操场']
        if key == 'teaching-podium':
            row.update(height_m=9, height_class='C', height_source='photo_proportion_estimate',
                       height_confidence='圆形轮廓和照片匹配为候选，高度按照片比例暂估')
            spec.update(height=9)
        point = geom.representative_point()
        points.append(feature(inverse(point), building_id=bid, name=name, point_source=f'OSM way; POI {nid or ""}',
                              asset=asset, orientation_degrees=turn, floor_display=floors, height_m=h,
                              height_class=row['height_class']))
    for key,(name,w,h) in LOCAL.items():
        specs[key] = dict(key=key,id=f'reference:{key}',name=name,origin=[0,0,0],turn=0,width=w,depth=4,height=h)
    pitch_rows, raw_fields = {}, {}
    track_spec = specs['track']
    a = math.radians(track_spec['turn'])
    u,v = (math.cos(a),-math.sin(a)),(math.sin(a),math.cos(a))
    track_center = np.array(frame_outline(project(shape(canonical[track_spec['id']]['geometry'])),90)[0])
    pitch_keys = {'outline': '865195424', 'football': '205495157'}
    for key,fid in pitch_keys.items():
        row = ways[fid]
        pts = geo.FWD(*np.array([(p['lon'],p['lat']) for p in row['geometry']]).T)
        poly = Polygon(list(zip(*pts, strict=True)))
        assert poly.is_valid
        raw_fields[key] = poly
        pitch_rows[key] = [list((np.array(p)-track_center) @ np.array([u,v]).T) for p in poly.exterior.coords[:-1]]
    specs['track']['sport'] = pitch_rows
    track, field = raw_fields['outline'], raw_fields['football']
    center,u,v,dims = frame_outline(field,90)
    xyz = field.minimum_rotated_rectangle
    coords = list(xyz.exterior.coords)[:4]
    long_edge = max(zip(coords,coords[1:]+coords[:1]),key=lambda pair: math.dist(*pair))
    u = (np.array(long_edge[1])-long_edge[0])/math.dist(*long_edge)
    v = np.array([-u[1],u[0]])
    center = np.array(xyz.centroid.coords[0])
    extents = (np.array(coords)-center) @ np.array([u,v]).T
    half_u,half_v = (extents.max(axis=0)-extents.min(axis=0))/2
    def field_geo(geom):
        from shapely.affinity import affine_transform
        return affine_transform(geom,(u[0],v[0],u[1],v[1],*center))
    field_layers = [('track_red', track.difference(track.buffer(-7.4)), 1.01),
                    ('turf',track.buffer(-7.4).difference(field),1.01)]
    for k in range(1,8):
        path = track.buffer(-k*.94).boundary
        field_layers.append(('line',path.buffer(.027),1.025))
    for k,low in enumerate(np.linspace(-half_u,half_u,13)[:-1]):
        stripe = box(low,-half_v-2,low+half_u/6,half_v+2)
        field_layers.append(('turf' if k%2 else 'turf_alt',field_geo(stripe).intersection(field),1.035))
    field_markings = [field.buffer(-.45).boundary,field_geo(LineString([(0,-half_v+.5),(0,half_v-.5)])),
                      Point(*center).buffer(9.15,quad_segs=32).boundary]
    for sign in (-1,1):
        for depth,half_width in [(16.5,20.15),(5.5,9.15)]:
            edge=half_u-.65
            field_markings.append(field_geo(LineString([(sign*edge,-half_width),(sign*(edge-depth),-half_width),
                                                        (sign*(edge-depth),half_width),(sign*edge,half_width)])))
    field_layers.append(('line',shapely.union_all(field_markings).buffer(.066).intersection(field),1.06))
    specs['track']['field_meshes'] = [dict(style=style,**drape(geom,grid,tree,geo,[0,0,0],lift).json())
                                     for style,geom,lift in field_layers]
    marked_locations,new_fields=prepare_marked(data,specs,geo,offset,nodes,ways,grid,tree,canonical)
    data['scene_models'] = [
        {'key':'track-field','asset':'photo/photo-track-field.glb','layer':'sports'},
    ]
    photos, camera_points = [], []
    for i,((token,title,key,view,content),(eye,target,fov,confidence)) in enumerate(zip(PHOTOS,CAMERAS,strict=True),1):
        source = Path(os.environ['TEMP'])/f'codex-clipboard-{token}.png'
        if not source.exists():
            source = OUTPUT/'photos/original'/f'{i:02}.png'
        dest = OUTPUT/'photos/original'/f'{i:02}.png'
        if source != dest:
            shutil.copy2(source,dest)
        with Image.open(dest) as image:
            width,height = image.size
            exif = image.getexif()
            stamp = str(exif.get(36867) or '未提供 EXIF 拍摄日期')
            image.thumbnail((460,280))
            thumb = io.BytesIO()
            image.convert('RGB').save(thumb,'JPEG',quality=79,optimize=True)
        spec = specs.get('placed-'+key,specs[key])
        turn = math.radians(spec['turn'])
        def model_coords(p):
            x,n,y=p
            e,n = x*math.cos(turn) + n*math.sin(turn), -x*math.sin(turn)+n*math.cos(turn)
            return np.asarray([e,y,-n])+spec['origin']
        is_local = spec['id'].startswith('reference:')
        if key in LOCAL and not is_local:
            view='按用户标注的校园落位；构图机位和朝向为试配。'
            confidence='校园机位 · 用户截图校准，地标朝向近似'
        camera = dict(id=f'{i:02}',title=title,key=key,building_id=spec['id'],scope='reference' if is_local else 'campus',
                      eye=(model_coords(eye)-(0 if is_local else offset)).round(5).tolist(),
                      target=(model_coords(target)-(0 if is_local else offset)).round(5).tolist(),
                      blender_eye=model_coords(eye).round(5).tolist(),blender_target=model_coords(target).round(5).tolist(),
                      fov=fov,aspect=width/height,confidence=confidence,photo_observations=content,orientation=view,
                      original=f'photos/original/{i:02}.png',sha256=sha(dest),px=[width,height],capture=stamp,
                      thumbnail='data:image/jpeg;base64,'+base64.b64encode(thumb.getvalue()).decode())
        photos.append(camera)
        if not is_local:
            absolute = model_coords(eye)
            camera_points.append(feature(Point(geo.INV(absolute[0],-absolute[2])),
                                         photo=camera['id'], name=title, building_id=spec['id'], fov_vertical=fov,
                                         origin_x=round(float(absolute[0]),3), origin_y=round(float(-absolute[2]),3),
                                         camera_y_enu=round(float(absolute[1]),3), confidence=confidence))
    data['photo_views'] = [{k:p[k] for k in ('id','title','key','building_id','scope','eye','target','fov','aspect','confidence','thumbnail')}
                           for p in photos]
    current_ids={s['id'] for s in specs.values()}
    details=defaultdict(list)
    landscape_buildings=[]
    for bid,row in buildings.items():
        if bid in current_ids or row.get('place_type')=='underground':
            continue
        geom=project(shape(canonical[bid]['geometry']))
        if row.get('facade_source'):
            facade(row,geom,details,geo,offset)
        plan=[]
        for poly in simple_parts(shapely.orient_polygons(geom), 'Polygon'):
            outer=np.asarray(poly.exterior.coords)[:-1]
            height=float(np.max(geo.height(outer[:,0],outer[:,1])))
            shell=geo.vertices(outer,height)
            plan.append(shell.round(3).tolist())
        landscape_buildings.append(dict(plans=plan,height=row['height_m']))
    data['details']=dict(details)
    flowering=[]
    admin=specs['admin']
    base_e,width=admin['origin'][0],admin['width']
    north=-admin['origin'][2]
    garden_source='https://scau.edu.cn/2025/0225/c18780a399832/page.htm'
    for side in (-1,1):
        for row,count in enumerate((14,7,7)):
            for col in range(count):
                e=base_e+side*(width*.16+row*13.6+2.5*(col%2))
                n=north-29-col*(6.65 if row==0 else 11.7)-row*3.2
                point=Point(e,n)
                if not union.covers(point) or water.buffer(2).covers(point):
                    continue
                tree_xy=geo.vertices([(e,n)],float(geo.height(e,n)))[0]-offset
                ident=f'photo:admin-plaza:{side}:{row}:{col}'
                species='gold' if row==0 else 'pink'
                data['trees'].append(dict(position=tree_xy.round(4).tolist(),height=6.0+(col%4)*.48,source_id=ident,
                                          placement='photo_plaza_proxy',species=species))
                flowering.append(feature(inverse(point),source_id=ident,species=species,confidence='P5 景观示意点',
                                         source_url=garden_source))
    greens,sport_land,public_land=(layer(name) for name in ('green','sports','public'))
    tree_points,plant_zones,vegetation=layout(data,geo,offset,union,greens,roads,water,sport_land,public_land,
                                            original,nodes,marked_locations,OUTPUT/'gis')
    gate=next(row for row in marked_locations if row['properties']['site_id']=='landmark:southwest-gate')
    assert union.boundary.distance(project(shape(gate['geometry'])))<.01
    earth_overlay(OUTPUT/'gis/校园植被与西南门.kml',plant_zones,gate)
    write(WEB/'photo-campus.json',data,compact=True)
    write(SCRATCH/'models.json',dict(models=specs,photos=photos))
    write(SCRATCH/'render-context.json',landscape_buildings,compact=True)
    full_index = []
    for row in data['buildings']:
        full_index.append({k:row.get(k) for k in ('building_id','label','coordinates','source_url','parcel','asset','replacement',
                                                  'height_m','height_class','height_confidence','height_source','floors','photo_note')})
    write(OUTPUT/'building-index.json',full_index,compact=True)
    write(OUTPUT/'landmark-index.json',data['places'])
    for f in original:
        row = buildings[f['properties']['feature_id']]
        f['properties'].update(model_asset=row.get('replacement',row.get('asset')), display_label=row['label'],
                               model_height_m=row['height_m'], model_height_class=row['height_class'])
    layers = dict(display_extent=[feature(inverse(extent),description='Existing OSM extract, display context only')],
                  campus_boundary=boundary, buildings=original, roads_context=roads, road_links=links,
                  water=layer('water'), green=greens, sports=sport_land, public=public_land,
                  key_landmarks=points, photo_cameras=camera_points, photo_vegetation=flowering,
                  marked_landmarks=marked_locations, reconstructed_sports=new_fields,
                  vegetation_trees=tree_points, vegetation_zones=plant_zones)
    for name, features in layers.items():
        if not features:
            continue
        frame = gpd.GeoDataFrame.from_features(features,crs='EPSG:4326')
        for field in frame.columns.drop('geometry'):
            frame[field] = frame[field].map(lambda v: str(v) if isinstance(v,(dict,list)) else v)
        frame.to_file(OUTPUT/'gis/五山校部.gpkg',layer=name,driver='GPKG',engine='pyogrio',index=False)
    report = dict(buildings=len(buildings),parcels=len(parcels),area_m2=data['area_m2'],extent_area_m2=extent.area,
                  layer_counts={name:len(rows) for name,rows in layers.items()},links=[f['properties'] for f in links],
                  source_bboxes_aps=extent.bounds, height_counts={k:sum(x['height_class']==k for x in buildings.values()) for k in 'ABCD'},
                  crs=dict(raw='EPSG:4326',analytic=geo.local.to_proj4(),location=geo.ORIGIN,
                           offset=data['offset'], Z_reference='SRTM/EGM96 via ENU; not a survey'),
                  sources=SOURCES,photos=[{k:v for k,v in p.items() if k!='thumbnail'} for p in photos],
                  marked_landmarks=marked_locations,reconstructed_sports=new_fields,vegetation=vegetation,
                  architecture_revisions=list(REVISED))
    write(OUTPUT/'reference-catalog.json',report)
    print('PHOTO_GIS',report['layer_counts'],report['height_counts'],report['links'],flush=True)


if __name__ == '__main__':
    main()
