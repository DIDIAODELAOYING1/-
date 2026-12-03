"""Build the local Three.js terrain, GIS layers and building inventory from existing data."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import sys

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import Polygon, box, mapping, shape
from shapely.geometry.polygon import orient
from shapely.strtree import STRtree
from height_references import for_prototype


WINDOW = (-942, -322, -425, 305)
BUILDINGS = {
    'osm:way:614119192': ('第一教学大楼', '教学楼', None),
    'osm:way:205503549': ('第三教学楼', '教学楼', 'third-teaching.glb'),
    'osm:way:614119184': ('图书馆总馆', '图书馆', 'main-library.glb'),
    'osm:way:614119172': ('行政楼', '行政楼', 'admin-building.glb'),
    'osm:way:205489317': ('红满堂', '校园建筑', None),
}
LAYER_ORDER = ['boundary', 'roads', 'green', 'water', 'sports', 'trees', 'public']


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, data, compact=False):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=None if compact else 2,
                               separators=(',', ':') if compact else None) + '\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def simple_parts(geometry, kind):
    if geometry.geom_type == kind:
        return [geometry] if not geometry.is_empty else []
    return [part for child in getattr(geometry, 'geoms', []) for part in simple_parts(child, kind)]


class Mesh:
    def __init__(self):
        self.points = []
        self.indices = []
        self.index = {}

    def add(self, triangle):
        for point in triangle:
            key = tuple(round(float(value), 4) for value in point)
            if key not in self.index:
                self.index[key] = len(self.points) // 3
                self.points.extend(key)
            self.indices.append(self.index[key])

    def json(self):
        return {'positions': self.points, 'indices': self.indices}


def terrain_grid(ground):
    x0, y0, x1, y1 = WINDOW
    grid = []
    for x in range(x0 // 30 * 30, x1 + 1, 30):
        for y in range(y0 // 30 * 30, y1 + 1, 30):
            a, b, c, d = (x, y), (x + 30, y), (x + 30, y + 30), (x, y + 30)
            grid.extend(part for ring in [(a, b, c), (a, c, d)]
                        for part in simple_parts(Polygon(ring).intersection(ground), 'Polygon'))
    return grid


def local_points(xy, geography, offset, lift=0):
    xy = np.asarray(xy)
    elevations = geography.height(xy[:, 0], xy[:, 1]) + lift
    return geography.vertices(xy, elevations) - offset


def drape(geometry, grid, lookup, geography, offset, lift):
    mesh = Mesh()
    for i in lookup.query(geometry, predicate='intersects'):
        for patch in simple_parts(geometry.intersection(grid[i]), 'Polygon'):
            if patch.area <= 0.0001:
                continue
            try:
                faces = shapely.constrained_delaunay_triangles(patch).geoms
            except shapely.GEOSException:
                faces = shapely.constrained_delaunay_triangles(shapely.make_valid(patch)).geoms
            for face in faces:
                points = list(orient(face, sign=1).exterior.coords)[:-1]
                mesh.add(local_points(points, geography, offset, lift))
    return mesh


def board_sides(ground, geography, offset, bottom):
    side = Mesh()
    lip = Mesh()
    boundary = []
    for polygon in simple_parts(ground, 'Polygon'):
        for ring in [orient(polygon).exterior, *orient(polygon).interiors]:
            points = list(shapely.segmentize(ring, 3).coords)
            line = local_points(points, geography, offset)
            boundary.append((line + [0, .2, 0]).round(4).tolist())
            for a, b in zip(line[:-1], line[1:], strict=True):
                c, d = [a[0], bottom, a[2]], [b[0], bottom, b[2]]
                e, f = [a[0], bottom + 2.8, a[2]], [b[0], bottom + 2.8, b[2]]
                side.add([a, e, b])
                side.add([e, f, b])
                lip.add([e, c, f])
                lip.add([c, d, f])
    return side, lip, boundary


def ordinary_mesh(record, offset):
    styles = {name: Mesh() for name in ('wall', 'roof', 'base')}
    for part in record['near']:
        low, high = [(np.array(part['sections'][position])[:, [0, 2, 1]] * [1, 1, -1]) - offset
                     for position in (0, -1)]
        for face in part['cap_triangles']:
            styles['roof'].add(high[face])
            styles['base'].add(low[list(reversed(face))])
        index = 0
        for count in part['rings']:
            for edge in range(count):
                a, b = index + edge, index + (edge + 1) % count
                styles['wall'].add([low[a], low[b], high[b]])
                styles['wall'].add([low[a], high[b], high[a]])
            index += count
    return {name: mesh.json() for name, mesh in styles.items()}


def clip_record(feature, geometry, inverse):
    properties = feature['properties']
    source_id = properties.get('feature_id') or f"osm:{properties.get('osm_type')}:{properties.get('osm_id')}"
    return {'type': 'Feature', 'geometry': mapping(inverse(geometry)), 'properties': {
        'source_id': source_id, 'name': properties.get('name', ''), 'source': properties.get('source', 'OpenStreetMap'),
        'source_url': properties.get('source_url', ''), 'width_m': properties.get('width_m'),
        'width_source': properties.get('width_source'), 'height_m': properties.get('height_m'),
        'height_estimated': properties.get('height_estimated'),
        'classification': properties.get('tags', {}).get('highway') or properties.get('tags', {}).get('sport'),
    }}


def prepare_landscape(origin, ground, geo_dir, geography, project, inverse):
    grid = terrain_grid(ground)
    lookup = STRtree(grid)
    surfaces = {'ground': (ground, 0)}
    water_geometries = []
    styles = defaultdict(list)
    exports = {}
    base_source = read(geo_dir / 'boundary.geojson')['features'][0]
    exports['boundary'] = [clip_record(base_source, ground, inverse)]
    trees = []
    for layer in LAYER_ORDER[1:]:
        exports[layer] = []
        for feature in read(geo_dir / f'{layer}.geojson')['features']:
            geom = project(shape(feature['geometry']))
            if not geom.intersects(ground):
                continue
            how = 'LineString' if layer == 'roads' else 'Point' if layer == 'trees' else 'Polygon'
            used = simple_parts(geom.intersection(ground), how)
            if not used:
                continue
            combined = shapely.union_all(used)
            exports[layer].append(clip_record(feature, combined, inverse))
            properties = feature['properties']
            if layer == 'roads':
                width = float(properties['width_m'])
                style = 'paths' if width < 3.6 else 'roads'
                styles[style].append(geom.buffer(width / 2, quad_segs=3).intersection(ground))
            elif layer == 'trees':
                for point in used:
                    trees.append({'position': local_points([(point.x, point.y)], geography, origin, 0.16)[0].round(4).tolist(),
                                  'height': properties['height_m'], 'source_id': exports[layer][-1]['properties']['source_id']})
            elif layer == 'water':
                water_geometries.append(combined)
            else:
                styles[layer].append(combined)
    water = shapely.union_all(water_geometries)
    for name, lift in [('green', .24), ('sports', .39), ('public', .47), ('paths', .69), ('roads', .76)]:
        outline = shapely.union_all(styles[name]).difference(water)
        surfaces[name] = (outline, lift)
    surfaces['banks'] = (water, .58)
    offset_water = shapely.union_all([piece if piece.area < 100 else piece.buffer(-1.5, quad_segs=3)
                                     for piece in simple_parts(water, 'Polygon')])
    surfaces['water'] = (offset_water, .66)
    meshes = {name: drape(geom, grid, lookup, geography, origin, lift)
              for name, (geom, lift) in surfaces.items()}
    bottom = min(meshes['ground'].points[1::3]) - 12.0
    meshes['side'], meshes['lip'], outline = board_sides(ground, geography, origin, bottom)
    return meshes, exports, trees, outline, bottom


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--gis-output', type=Path, required=True)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    output = args.gis_output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    site = workspace / 'work/campus-site'
    app_dir = site / 'three-campus'
    browser = app_dir / 'public/data'
    browser.mkdir(parents=True, exist_ok=True)
    phase = workspace / 'outputs/phase3-blender'
    geo_dir = site / 'dist/upgrade/data'
    sys.path[:0] = [str(site / 'scripts/upgrade'), str(phase / 'scripts')]
    import geography
    from glb_io import native_meshes, read_glb
    from prepare_buildings import build_record

    def project(geom):
        return shapely.transform(geom, geography.FWD, interleaved=False)

    def inverse(geom):
        return shapely.transform(geom, geography.INV, interleaved=False)

    source_path = phase / 'canonical-buildings.geojson'
    source = {row['properties']['feature_id']: row for row in read(source_path)['features']}
    campus_boundary = shapely.union_all([project(shape(f['geometry']))
                                        for f in read(geo_dir / 'boundary.geojson')['features']])
    ground = campus_boundary.intersection(box(*WINDOW))
    assert ground.is_valid and ground.area > 100000
    x0, y0, x1, y1 = WINDOW
    view_offset = np.asarray([(x0 + x1) / 2, 24, -(y0 + y1) / 2])
    meshes, exports, trees, outline, bottom = prepare_landscape(view_offset, ground, geo_dir, geography, project, inverse)
    shutil.copy2(phase / 'pilot/third-teaching.glb', browser / 'third-teaching.glb')
    building_rows = []
    exports['buildings'] = []
    for ident, (label, kind, asset) in BUILDINGS.items():
        raw = for_prototype(source[ident])
        footprint = project(shape(raw['geometry']))
        assert footprint.is_valid and ground.covers(footprint)
        datum = build_record(raw, (footprint, raw['properties']['blender_rebuild']['parcel']), geography)
        item = {key: datum[key] for key in ('building_id', 'name', 'coordinates', 'height_m', 'height_class',
                                            'height_source', 'height_confidence', 'floors', 'dataset', 'source_url',
                                            'footprint_area_m2', 'roof_ellipsoid_m')}
        item.update(label=label, kind=kind, asset=asset)
        if raw['properties'].get('height_reference_url'):
            item.update(height_reference_url=raw['properties']['height_reference_url'],
                        height_confidence='学校公布层数 × 3.3 米推算',
                        previous_height=raw['properties']['previous_height'])
        photo = read(output / 'admin-roof-reference.json') if asset == 'admin-building.glb' else None
        positions = np.vstack([part['sections'][0 if photo else -1] for part in datum['near']])
        lon, lat = datum['coordinates']
        qx, qy = geography.FWD(lon, lat)
        roof_egm96 = max(part['roof_egm96_m'] for part in datum['near'])
        ref = geography.vertices([(qx, qy)], roof_egm96)[0] - view_offset
        if photo:
            ref = np.asarray(photo['roof_probe_world']) - view_offset
            item['photo_reference'] = '用户航拍参考 · 绿瓦坡顶简化为四坡屋面；屋面比例为示意'
        item['roof_point'] = ref.round(5).tolist()
        item['label_point'] = (ref + [0, 7.5, 0]).round(5).tolist()
        if asset:
            file = browser / asset
            doc, _ = read_glb(file)
            model_id, extra, primitives = next(iter(native_meshes(file)))
            assert len(doc['nodes']) == 1 and model_id == ident and extra['height_m'] == datum['height_m']
            model = np.vstack([xyz for _, xyz, _, _ in primitives])
            planned = positions[:, [0, 2, 1]] * [1, 1, -1]
            from scipy.spatial import cKDTree
            drift = float(cKDTree(model).query(planned)[0].max())
            assert drift < .002, (ident, drift)
            if photo:
                planned_ridge = np.asarray(photo['roof_world'])[-2:]
                assert float(cKDTree(model).query(planned_ridge)[0].max()) < .002
            item.update(asset_sha256=sha(file), model_max_source_vertex_drift_m=drift, native_glb_bytes=file.stat().st_size)
        else:
            item['meshes'] = ordinary_mesh(datum, view_offset)
        building_rows.append(item)
        properties = {key: item[key] for key in ('building_id', 'name', 'label', 'kind', 'height_m', 'height_class',
                                                   'height_source', 'height_confidence', 'floors', 'dataset', 'source_url')}
        properties['height_reference_url'] = item.get('height_reference_url')
        exports['buildings'].append({'type': 'Feature', 'geometry': raw['geometry'], 'properties': properties})

    dataset_counts = {}
    for layer, features in exports.items():
        assert features, layer
        directory = output / 'geojson'
        directory.mkdir(exist_ok=True)
        write(directory / f'{layer}.geojson', dict(type='FeatureCollection', features=features), compact=True)
        layer_data = gpd.GeoDataFrame.from_features(features, crs='EPSG:4326')
        assert layer_data.is_valid.all()
        layer_data.to_file(output / 'campus-prototype.gpkg', layer=layer, engine='pyogrio',
                           driver='GPKG', promote_to_multi=False)
        dataset_counts[layer] = len(features)
    georef = {
        'input_crs': 'EPSG:4326', 'ecef_crs': 'EPSG:4978', 'input_axis_order': 'longitude latitude',
        'metric_crs_proj': geography.local.to_proj4(), 'metric_crs_wkt': geography.local.to_wkt(),
        'campus_origin_wgs84': geography.ORIGIN, 'campus_origin_ecef': geography.O.tolist(),
        'ecef_to_enu_rotation': geography.R.tolist(), 'renderer_axes': 'X east, Y up, Z negative north',
        'vertical_datum': 'WGS84 ellipsoid height = SRTM EGM96 orthometric DEM + EGM96 geoid undulation',
        'render_offset_in_campus_glb_xyz_m': view_offset.tolist(), 'crop_aeqd_m': WINDOW,
        'terrain_source': 'Mapzen / USGS SRTM N23E113.hgt.gz, existing 30-m grid',
        'terrain_sha256': sha(site / 'data/raw/N23E113.hgt.gz'), 'geoid_sha256': sha(site / 'data/raw/egm96_15.gtx'),
    }
    write(output / 'georeference.json', georef)
    write(output / 'building-id-map.json', [{key: value for key, value in item.items() if key != 'meshes'}
                                            for item in building_rows])
    water_count = len({row['properties']['name'] for row in exports['water'] if row['properties']['name']})
    scene = {'buildings': building_rows, 'layers': {key: val.json() for key, val in meshes.items()},
             'boundary': outline, 'trees': trees, 'counts': dataset_counts, 'area_m2': ground.area,
             'bottom': bottom, 'width': x1 - x0, 'depth': y1 - y0, 'offset': view_offset.tolist(),
             'water_names': water_count}
    write(browser / 'campus.json', scene, compact=True)
    validation = {'passed': True, 'origin': georef['campus_origin_wgs84'], 'source_audit_sha256': sha(source_path),
                  'input_layer_sha256': {name: sha(geo_dir / f'{name}.geojson') for name in LAYER_ORDER},
                  'lot_area_m2': ground.area, 'geojson_layer_counts': dataset_counts, 'water_named_bodies': water_count,
                  'mapped_tree_instances': len(trees), 'building_count': len(building_rows),
                  'real_building_ids': [item['building_id'] for item in building_rows],
                  'mesh_triangle_counts': {name: len(mesh.indices) // 3 for name, mesh in meshes.items()},
                  'scene_triangle_counts_ordinary_buildings': {item['building_id']: sum(len(mesh['indices']) // 3 for mesh in item['meshes'].values())
                                                              for item in building_rows if 'meshes' in item},
                  'prototype_gpkg_sha256': sha(output / 'campus-prototype.gpkg'), 'campus_json_sha256': sha(browser / 'campus.json')}
    write(output.parent / 'data-validation.json', validation)
    print(json.dumps(validation, ensure_ascii=True))


if __name__ == '__main__':
    main()
