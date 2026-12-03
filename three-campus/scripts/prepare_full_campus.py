"""Assemble the three mapped parcels without changing GIS or native models."""
import argparse
from collections import Counter
from pathlib import Path
import shutil
import sys

import numpy as np
import shapely
from shapely.geometry import Point, shape

from prepare_scene import board_sides, read, sha, simple_parts, write


LABELS = {
    'osm:way:205503549': ('第三教学楼', '教学楼'),
    'osm:way:614119184': ('图书馆总馆', '图书馆'),
    'osm:way:614119172': ('行政楼', '行政楼'),
    'osm:way:614119192': ('第一教学大楼', '教学楼'),
    'osm:way:205489317': ('红满堂', '历史建筑'),
    'osm:way:1492101744': ('奥冠体育馆 · 竞赛馆', '体育馆'),
    'osm:way:1492101745': ('奥冠体育馆 · 训练馆', '体育馆'),
    'osm:way:1492101743': ('奥冠体育馆 · 游泳馆', '体育馆'),
    'osm:way:205485826': ('田家炳体育馆', '体育馆'),
}
KINDS = {'dormitory': '学生宿舍', 'university': '校园建筑', 'library': '图书馆',
         'residential': '住宅', 'hospital': '校医院', 'hall': '礼堂', 'grandstand': '看台', 'yes': '建筑'}
LAND_LAYERS = ('terrain', 'roads', 'water', 'green', 'sports', 'public')
PILOT_ASSETS = {'osm:way:205503549', 'osm:way:614119184', 'osm:way:614119172'}
SOURCE_IDS = 669


def project(geo, geom):
    return shapely.transform(geom, geo.FWD, interleaved=False)


def mesh_json(vertices, faces):
    return {'positions': np.round(vertices, 4).squeeze().ravel().tolist(), 'indices': faces.ravel().tolist()}


def read_landscape(file, read_glb, accessor, geo, ground, offset):
    gltf, binary = read_glb(file)
    layers = {}
    bounds = None
    for node in gltf['nodes']:
        if node['name'] not in LAND_LAYERS:
            continue
        primitive, = gltf['meshes'][node['mesh']]['primitives']
        assert not any(key in node for key in ('translation', 'rotation', 'matrix', 'scale'))
        vertices = accessor(gltf, binary, primitive['attributes']['POSITION']).astype(float) - offset
        faces = accessor(gltf, binary, primitive['indices'])
        if node['name'] == 'terrain':
            bounds = (vertices.min(axis=0), vertices.max(axis=0))
        layers['ground' if node['name'] == 'terrain' else node['name']] = mesh_json(vertices, faces)
    assert bounds is not None and len(layers) == len(LAND_LAYERS)
    bottom = bounds[0][1] - 13
    side, lip, boundary = board_sides(ground, geo, offset, bottom)
    layers.update(side=side.json(), lip=lip.json())
    return layers, boundary, float(bottom), [float(bounds[1][i] - bounds[0][i]) for i in (0, 2)]


def load_native_inventory(phase, asset_root, native_meshes):
    checks = read(phase / 'batch-validation.json')
    assert checks['passed']
    native, bundles = {}, []
    for source in sorted((phase / 'batch').glob('*-near.glb')):
        partition = source.name.removesuffix('-near.glb')
        digest = sha(source)
        assert digest == checks['files'][partition]['near']['sha256']
        rel = f'full/{source.name}'
        shutil.copy2(source, asset_root / rel)
        members = set()
        for key, props, primitives in native_meshes(source):
            assert key not in native and primitives and all(len(p[3]) > 0 for p in primitives)
            native[key] = (rel, props, partition)
            members.add(key)
        bundles.append({'url': rel, 'sha256': digest, 'count': len(members), 'partition': partition})
    assert len(bundles) == 21 and len(native) == SOURCE_IDS
    return native, bundles


def collect_trees(paths, geo, ground, offset):
    trees = []
    for i, feature in enumerate(read(paths['trees'])['features']):
        geom = project(geo, shape(feature['geometry']))
        p = feature['properties']
        assert geom.geom_type == 'Point' and ground.buffer(.50).covers(geom)
        position = geo.vertices([(geom.x, geom.y)], float(geo.height(geom.x, geom.y)) + .08)[0] - offset
        measured = p.get('placement_source') == 'OSM mapped tree'
        trees.append({'position': position.round(4).tolist(), 'height': p['height_m'],
                      'source_id': f"osm:node:{p['osm_id']}" if measured else f'prior:tree-grid:{i}',
                      'placement': 'mapped' if measured else 'prior_proxy'})
    return trees


def build_building_index(source, prior, pilot, native, geo, offset, pilot_offset):
    metadata = []
    for feature in source:
        p = feature['properties']
        key = p['feature_id']
        rel, props, partition = native[key]
        before = prior[key]
        assert props['height_class'] == before['height_class'] and props['height_m'] == before['height_m']
        display = {k: before[k] for k in ('building_id', 'name', 'coordinates', 'height_m', 'height_class',
                                          'height_source', 'height_confidence', 'floors', 'dataset', 'source_url',
                                          'footprint_area_m2')}
        geom = project(geo, shape(feature['geometry']))
        assert geom.is_valid and not geom.is_empty
        x, y = geo.FWD(*display['coordinates'])
        part, = [item for item in simple_parts(geom, 'Polygon') if item.covers(Point(x, y)) or
                 item.distance(Point(x, y)) < 1e-5]
        ring = np.asarray(list(part.exterior.coords)[:-1])
        high = float(np.max(geo.height(ring[:, 0], ring[:, 1]))) + before['height_m']
        roof = geo.vertices([(x, y)], high)[0] - offset
        observed_name = p.get('name') or ''
        kind = KINDS.get(before['category'], '建筑')
        label, kind = LABELS.get(key, (observed_name.removeprefix('华南农业大学 ').removeprefix('华南农业大学') or '未命名建筑', kind))
        display.update(label=label, kind=kind, asset=rel, partition=partition, parcel=before['parcel'],
                       aliases=[], category=before['category'],
                       roof_point=roof.round(5).tolist(), label_point=(roof + [0, 10, 0]).round(5).tolist(),
                       height_estimated=before['height_estimated'])
        if key in PILOT_ASSETS:
            override = pilot[key]
            if override.get('height_reference_url'):
                for field in ('height_m', 'height_class', 'height_source', 'height_confidence', 'height_reference_url', 'floors'):
                    display[field] = override[field]
            if override.get('photo_reference'):
                display['photo_reference'] = override['photo_reference']
            roof = np.asarray(override['roof_point']) + pilot_offset - offset
            display.update(replacement=override['asset'], roof_point=roof.round(5).tolist(),
                           label_point=(roof + [0, 10, 0]).round(5).tolist())
        if key in LABELS:
            display['featured'] = key not in ('osm:way:1492101745', 'osm:way:1492101743')
        if key in ('osm:way:1492101744', 'osm:way:1492101745', 'osm:way:1492101743'):
            display['aliases'] += ['华南农业大学综合体育馆', '奥冠', observed_name]
        metadata.append(display)
    return metadata


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args()
    workspace, evidence = args.workspace.resolve(), args.evidence.resolve()
    site = workspace / 'work/campus-site'
    phase = workspace / 'outputs/phase3-blender'
    trial = workspace / 'outputs/phase5'
    web = site / 'three-campus/public/data'
    (web / 'full').mkdir(exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)
    sys.path[:0] = [str(site / 'scripts/upgrade'), str(phase / 'scripts')]
    import geography as geo
    from glb_io import accessor, native_meshes, read_glb

    paths = {name: site / 'dist/upgrade/data' / f'{name}.geojson'
             for name in ('boundary', 'roads', 'water', 'green', 'sports', 'public', 'trees')}
    boundary = read(paths['boundary'])['features']
    ground = shapely.union_all([project(geo, shape(item['geometry'])) for item in boundary])
    assert len(simple_parts(ground, 'Polygon')) == 3 and ground.is_valid
    bounds = ground.bounds
    offset = np.asarray([(bounds[0] + bounds[2]) / 2, 24, -(bounds[1] + bounds[3]) / 2])
    landscape = site / 'dist/upgrade/campus-integrated.glb'
    layers, lines, bottom, (width, depth) = read_landscape(landscape, read_glb, accessor, geo, ground, offset)

    source_path = phase / 'canonical-buildings.geojson'
    source = read(source_path)['features']
    ids = {f['properties']['feature_id'] for f in source}
    prior = {row['building_id']: row for row in read(phase / 'building-model-index.json')['records']}
    pilot = {row['building_id']: row for row in read(trial / 'gis/building-id-map.json')}
    pilot_offset = np.asarray(read(trial / 'gis/georeference.json')['render_offset_in_campus_glb_xyz_m'])
    native, bundles = load_native_inventory(phase, web, native_meshes)
    assert len(source) == len(ids) == SOURCE_IDS and ids == prior.keys() == native.keys()
    buildings = build_building_index(source, prior, pilot, native, geo, offset, pilot_offset)
    layers_counts = {key: len(read(file)['features']) for key, file in paths.items()}
    layers_counts.update(buildings=len(buildings), parcels=3)
    trees = collect_trees(paths, geo, ground, offset)
    counts = Counter(item['placement'] for item in trees)
    areas = [float(part.area) for part in simple_parts(ground, 'Polygon')]
    scene = dict(mode='full', buildings=buildings, bundles=bundles, layers=layers, boundary=lines, trees=trees,
                 counts=layers_counts, area_m2=float(ground.area), bottom=bottom, width=width, depth=depth,
                 offset=offset.tolist(), water_names=sum(bool(f['properties'].get('name')) for f in read(paths['water'])['features']))
    write(web / 'full-campus.json', scene, compact=True)
    write(evidence / 'building-index.json', buildings)
    audit = dict(passed=True, valid_geometry_records=len(ids), invalid_geometry_records=0, native_exact_ids=len(native),
                 unmatched_ids=[], partitions=len(bundles), parcels=areas, area_m2=ground.area,
                 source_crs='EPSG:4326', campus_origin=geo.ORIGIN, render_offset_m=offset.tolist(),
                 source_geojson_sha256=sha(source_path), existing_landscape_sha256=sha(landscape),
                 landscape_source='phase 2 campus-integrated GLB, building layer excluded',
                 layers=layers_counts, layer_input_sha256={key: sha(file) for key, file in paths.items()},
                 landscape_triangles={name: len(mesh['indices']) // 3 for name, mesh in layers.items()},
                 native_glbs=bundles, trees_by_provenance=counts, height_class=Counter(b['height_class'] for b in buildings),
                 current_official_boundary_coverage='unknown')
    write(evidence / 'data-audit.json', audit)
    print('FULL_CAMPUS', len(ids), len(bundles), layers_counts, counts)


if __name__ == '__main__':
    main()
