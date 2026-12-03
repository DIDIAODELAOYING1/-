"""Add explicitly schematic facade details and landscape symbols to the audited full campus."""
import argparse
from base64 import b64encode
from collections import Counter, defaultdict
import math
from pathlib import Path
import sys

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon, shape
from shapely.geometry.polygon import orient

from prepare_full_campus import project
from prepare_scene import Mesh, local_points, read, sha, simple_parts, write
from prepare_gym import GYM


FACADE_SOURCE = '外窗、入口和屋顶收边为按足迹推演的示意'


def add_box(output, name, point, dimensions, yaw):
    output[name].extend([*(round(float(n), 3) for n in point), *dimensions, round(yaw, 5)])


def facade(row, geometry, stage, geo, offset):
    original_height = float(row['height_m'])
    height = original_height - (5.8 if row['building_id'] == 'osm:way:614119172' else 0)
    documented = row.get('floors')
    levels = int(documented) if documented and float(documented).is_integer() else round(height / 3.35)
    levels = min(24, max(1, levels))
    window_material = 'window_warm' if row.get('category') in ('dormitory', 'residential') else 'window_cool'
    module = 3.45 if window_material == 'window_warm' else 4.7
    if row['kind'] == '体育馆':
        levels, module = 1, 6.4
    added = False
    for part in simple_parts(geometry, 'Polygon'):
        ring = np.asarray(orient(part, sign=1).exterior.coords)
        grade = float(max(geo.height(ring[:, 0], ring[:, 1])))
        lengths = np.linalg.norm(np.diff(ring, axis=0), axis=1)
        longest = int(np.argmax(lengths))
        for edge, ((x, y), (bx, by), distance) in enumerate(zip(ring[:-1], ring[1:], lengths, strict=True)):
            if distance < 2.6:
                continue
            tx, ty = (bx-x)/distance, (by-y)/distance
            ox, oy = ty, -tx
            yaw = math.atan2(ox, -oy)
            eave = geo.vertices([((x+bx)/2, (y+by)/2)], grade+height-.23)[0] - offset
            if distance > 5 and row['kind'] not in ('体育馆', '历史建筑'):
                add_box(stage, 'cornice', eave, (round(float(distance-.09),3), .38, .43), yaw)
            if distance < 6.7 or height < 5 or row['kind'] == '历史建筑':
                continue
            count = max(1, int((distance - 1.3) / module))
            levels_step = height / levels
            sill = min(height-.95, .53 + levels_step * .5)
            elevations = grade + np.arange(levels)*levels_step + sill
            width = round(min(2.3 if window_material == 'window_cool' else 1.56, (distance-1.5)/count*.67), 3)
            win_height = round(min(1.72, levels_step*.55), 3)
            along = np.arange(1, count + 1) / (count + 1) * distance
            points = [(x+t*tx+ox*.11, y+t*ty+oy*.11) for t in along]
            for iy, elevation in enumerate(elevations):
                vertices = geo.vertices(points,elevation) - offset
                for column, vertex in enumerate(vertices):
                    if iy == 0 and column == count // 2 and edge == longest:
                        continue
                    add_box(stage, window_material, vertex, (width, win_height, .14), yaw)
                    if row.get('category') in ('dormitory', 'residential', 'university'):
                        below = vertex + [0,-win_height*.57,0]
                        add_box(stage, 'sill', below, (round(width+.27,3),.17,.26), yaw)
                    added = True
            if edge == longest and distance >= 9:
                center = np.asarray([(x+bx)/2,(y+by)/2])
                grade_door = float(geo.height(*center))
                door = geo.vertices([center+[ox*.21,oy*.21]], grade_door+1.43)[0] - offset
                add_box(stage, 'entry', door,(2.34,2.85,.30),yaw)
                shelter = geo.vertices([center+[ox*.52,oy*.52]], grade_door+3.05)[0] - offset
                add_box(stage, 'sill', shelter,(3.35,.22,.96),yaw)
    if added:
        row.update(facade_rows=levels, facade_source=FACADE_SOURCE)


def woodland(site, geo, offset, exclusion):
    src = site / 'green.geojson'
    records = read(src)['features']
    cover = shapely.union_all([project(geo,shape(record['geometry'])) for record in records
                               if record['properties'].get('tags',{}).get('landuse') == 'forest'
                               or record['properties'].get('tags',{}).get('natural') == 'wood'])
    allowed = cover.buffer(-2.8).difference(exclusion)
    if allowed.is_empty:
        return []
    minx,miny,maxx,maxy = allowed.bounds
    # Hexagonal symbols are spaced uniformly within mapped woodland only.
    spacing = 19
    positions = []
    for i, y in enumerate(np.arange(miny,maxy,spacing*.87)):
        xs = np.arange(minx + (i % 2)*spacing*.5,maxx,spacing)
        keep = shapely.contains_xy(allowed,xs,np.full(xs.shape,y))
        positions.extend((float(x),float(y)) for x in xs[keep])
    if not positions:
        return []
    positions = np.asarray(positions)
    heights = geo.height(positions[:,0],positions[:,1])
    coordinates = geo.vertices(positions,heights+.05)-offset
    return [{'position': point.round(4).tolist(), 'height': (8.7+(i%5)*.85),
             'source_id': f'woodland:symbol:{i+1}', 'placement':'woodland_proxy'} for i,point in enumerate(coordinates)]


def courts(site, geo, offset):
    marks = Mesh()
    sports = {'basketball', 'badminton', 'tennis', 'soccer', 'volleyball'}
    counters = Counter()
    for item in read(site / 'sports.geojson')['features']:
        sport = item['properties'].get('tags', {}).get('sport')
        if sport not in sports:
            continue
        ground = project(geo,shape(item['geometry']))
        if not isinstance(ground,Polygon) or ground.area < 30:
            continue
        oriented = ground.minimum_rotated_rectangle
        if ground.area / oriented.area < .82:
            continue
        corners = np.asarray(oriented.exterior.coords[:-1]); center = corners.mean(axis=0)
        inner = center+(corners-center)*.84
        lengths = np.linalg.norm(np.roll(inner,-1,axis=0)-inner,axis=1)
        k = int(np.argmax(lengths))
        a,b,c,d = np.roll(inner,-k,axis=0)
        strokes = [(a,b),(b,c),(c,d),(d,a),((a+b)/2,(c+d)/2)]
        if sport == 'soccer':
            extent = max(lengths)
            ring = np.asarray(Point(*center).buffer(extent*.089, quad_segs=7).exterior.coords)
            strokes.extend(zip(ring[:-1],ring[1:],strict=True))
        for first, second in strokes:
            width = .23 if sport=='soccer' else .13
            strip = LineString([first,second]).buffer(width,cap_style='flat').intersection(ground)
            for strip_part in simple_parts(strip,'Polygon'):
                for polygon in shapely.constrained_delaunay_triangles(strip_part).geoms:
                    points = list(orient(polygon,sign=1).exterior.coords)[:-1]
                    marks.add(local_points(points,geo,offset, .83))
        counters[sport] += 1
    return marks.json(), dict(counters)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args()
    workspace, evidence = args.workspace.resolve(), args.evidence.resolve()
    project_root = workspace / 'work/campus-site'
    source = project_root / 'dist/upgrade/data'
    phase = workspace / 'outputs/phase3-blender'
    web = project_root / 'three-campus/public/data'
    sys.path[:0] = [str(project_root / 'scripts/upgrade'), str(phase / 'scripts')]
    import geography as geo
    from glb_io import native_meshes
    scene = read(web / 'full-campus.json')
    offset = np.asarray(scene['offset'])
    assert 'details' not in scene, 'Regenerate the baseline before adding details'
    catalogue = {row['properties']['feature_id']: project(geo,shape(row['geometry']))
                 for row in read(phase/'canonical-buildings.geojson')['features']}
    gym = read(evidence / 'gym-design-reference.json')
    model_path = web / 'full/competition-hall-detail.glb'
    (ident, extras, native), = list(native_meshes(model_path))
    assert ident == GYM and extras['height_m'] == gym['height_m']
    declared = np.asarray(gym['roof_probe']) - offset
    staging = defaultdict(list)
    for row in scene['buildings']:
        key = row['building_id']
        if key == GYM:
            row.update(replacement='full/competition-hall-detail.glb', height_m=gym['height_m'],
                       height_class=gym['height_class'], height_source=gym['height_source'],
                       height_reference_url=gym['design_url'], height_confidence=gym['confidence'],
                       appearance_reference_url=gym['design_url'], height_estimated=False,
                       roof_point=declared.round(5).tolist(),label_point=(declared+[0,10,0]).round(5).tolist())
        elif key == 'osm:way:205489317':
            row['appearance_reference_url'] = 'https://scau.edu.cn/2025/0220/c18772a399730/page.htm'
        else:
            facade(row,catalogue[key],staging,geo,offset)

    exclusion = shapely.union_all(list(catalogue.values())).buffer(4)
    for kind, distance in [('roads',4.2),('water',4.0),('sports',2.1)]:
        shapes = [project(geo,shape(f['geometry'])).buffer(distance) for f in read(source/f'{kind}.geojson')['features']]
        exclusion = exclusion.union(shapely.union_all(shapes))
    scene['trees'] += woodland(source,geo,offset,exclusion)
    court_markings, court_count = courts(source,geo,offset)
    scene['layers']['courts'] = court_markings
    scene['details'] = dict(staging)
    scene['vegetation_summary'] = dict(Counter(t['placement'] for t in scene['trees']))
    gate_specs = [
        ('south-gate', '南门 · 茶山牌坊门', '校方照片中的双层绿瓦牌楼和五个开间。学校校报公布跨度约 20 米。',
         'https://dzxy.scau.edu.cn/_t432/2023/0421/c7000a343513/page.psp'),
        ('southwest-gate', '西南门', '校园照片中的展开书页外形。模型比例根据外观简化。',
         'https://www.thepaper.cn/newsDetail_forward_15325348'),
    ]
    scene['gate_references'] = [
        {'title': title, 'description': caption, 'url': url,
         'thumbnail': 'data:image/png;base64,' + b64encode((evidence/'models'/f'{key}.png').read_bytes()).decode(),
         'model': 'data:model/gltf-binary;base64,' + b64encode((evidence/'models'/f'{key}.glb').read_bytes()).decode(),
         'filename': f'{key}.glb'}
        for key, title, caption, url in gate_specs
    ]
    details = {'passed': True, 'buildings_with_facade_rules': sum(bool(x.get('facade_source')) for x in scene['buildings']),
               'facade_components': {kind: len(values)//7 for kind, values in scene['details'].items()},
               'sports_courts_with_schematic_lines': court_count,
               'vegetation': scene['vegetation_summary'], 'gym': dict(source=gym['design_url'], id=GYM,
                                               lod='single detailed model', sha256=sha(model_path),
                                               triangles=sum(len(t) for _,_,_,t in native), height_m=gym['height_m']),
               'gate_status': {'south-gate': 'native GLB ready, geometric control points pending',
                               'southwest-gate': 'native GLB ready, geometric control points pending'},
               'roof_and_windows_evidence': 'OpenStreetMap/Overture footprint aligned; facade openings and roof trims illustrative unless a photo reference is stated.'}
    write(web/'full-campus.json', scene, compact=True)
    write(evidence/'building-index.json', scene['buildings'])
    write(evidence/'detail-validation.json',details)
    print('CAMPUS_DETAIL', details)


if __name__=='__main__':
    main()
