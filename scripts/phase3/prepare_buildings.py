"""Audit existing campus datasets and prepare the topology and heights for Blender."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

import geopandas as gpd
import numpy as np
import shapely
from shapely.geometry import shape
from shapely.geometry.polygon import orient
from shapely.strtree import STRtree


PILOTS = {
    'osm:way:205503549': ('third-teaching', '第三教学楼，22 点凹形轮廓和六层墙体分段'),
    'osm:way:205495147': ('zhiyuan', '芷园，四边矩形和四层楼层推算'),
    'osm:way:1492101744': ('competition-hall', '竞赛馆，大跨度不规则轮廓'),
    'osm:relation:8504759': ('courtyards', '原始 OSM 关系记录，两个内院'),
    'overture:61ae0720-df21-47ea-a7bd-b8520b16bac0': ('multipart', '原始 Overture 记录，两个独立建筑部件'),
}


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, data, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=None if compact else 2,
                               separators=(',', ':') if compact else None) + '\n', encoding='utf-8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parts(geometry):
    return list(geometry.geoms) if geometry.geom_type == 'MultiPolygon' else [geometry]


def height_fields(properties):
    tags = properties.get('tags', {})
    levels_value = tags.get('building:levels', properties.get('original_num_floors'))
    match = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*', str(levels_value))
    floors = float(match[1]) if match and float(match[1]) > 0 else None
    value = properties.get('height_m')
    source = properties.get('height_source', 'unknown')
    code, confidence = {
        'osm_height': ('A', 'OSM 直接记载，实测依据未核实'),
        'overture_height': ('A', 'Overture 直接记载，实测依据未核实'),
        'levels_estimate': ('B', '按来源楼层标签换算'),
        'typology_estimate': ('C', '按建筑类型暂估'),
    }.get(source, ('D', '无可用高度'))
    if not value or not 0 < value < 300:
        value, code, confidence = None, 'D', '无可用高度'
    return dict(height_m=value, source_height=tags.get('height', properties.get('original_height')),
                height_source=source, height_rule=properties.get('height_rule', ''),
                height_class=code, height_confidence=confidence, height_estimated=code in ('B', 'C'),
                height_measurement_verified=False, floors=floors, source_floors=levels_value)


def cap_topology(polygon):
    polygon = orient(polygon, sign=1)
    rings = [list(r.coords)[:-1] for r in [polygon.exterior, *polygon.interiors]]
    points = [xy for ring in rings for xy in ring]
    lookup = {xy: i for i, xy in enumerate(points)}
    triangles = []
    for triangle in shapely.constrained_delaunay_triangles(polygon).geoms:
        triangles.append([lookup[xy] for xy in list(orient(triangle, sign=1).exterior.coords)[:-1]])
    area = sum(abs(np.linalg.det(np.array([np.subtract(points[b], points[a]),
                                          np.subtract(points[c], points[a])]))) / 2 for a, b, c in triangles)
    if abs(float(area) - polygon.area) > max(1e-7, polygon.area * 1e-9):
        raise ValueError('Cap triangulation does not cover the polygon area')
    return points, [len(ring) for ring in rings], triangles


def part_geometry(polygon, low, grade, high, floors, geography):
    xy, ring_sizes, triangles = cap_topology(polygon)
    z_sections = [low]
    if floors and floors.is_integer() and 2 <= floors <= 25:
        z_sections.extend(grade + (high - grade) * k / int(floors) for k in range(1, int(floors)))
    z_sections.append(high)
    enu = []
    for z in z_sections:
        y_up = geography.vertices(xy, z)
        enu.append(np.column_stack((y_up[:, 0], -y_up[:, 2], y_up[:, 1])).tolist())
    return {'rings': ring_sizes, 'cap_triangles': triangles, 'sections': enu,
            'area_m2': polygon.area, 'base_egm96_m': low, 'roof_egm96_m': high}


def build_record(feature, spatial_info, geography):
    geom, parcel = spatial_info
    source = feature['properties']
    tags = source.get('tags', {})
    height = height_fields(source)
    center = geom.representative_point()
    lon, lat = geography.INV(center.x, center.y)
    row = dict(building_id=source['feature_id'], name=source.get('name', ''),
               category=tags.get('building', source.get('building_class', 'yes')),
               dataset=source['dataset'], source_url=source['source_url'],
               source_timestamp=source.get('osm_timestamp', source.get('source_release', '')),
               tile_id=source['tile_id'], parcel=parcel, coordinates=[lon, lat],
               source_bounds=list(shape(feature['geometry']).bounds), footprint_area_m2=geom.area,
               shape_type=geom.geom_type, source_parts=len(parts(geom)),
               source_holes=sum(len(part.interiors) for part in parts(geom)), **height)
    if height['height_m'] is None:
        return {**row, 'status': 'pending_height', 'near': [], 'far': []}
    near_parts, far_parts, deviations = [], [], []
    for polygon in parts(geom):
        xy = np.asarray(list(polygon.exterior.coords)[:-1])
        dem = geography.height(xy[:, 0], xy[:, 1])
        if not np.all(np.isfinite(dem)) or min(dem) <= -30000:
            raise ValueError('Missing DEM under building')
        low, grade = float(min(dem)) - 1.0, float(max(dem))
        high = grade + height['height_m']
        simplified = polygon.simplify(1.25, preserve_topology=True)
        deviation = polygon.boundary.hausdorff_distance(simplified.boundary)
        if not simplified.is_valid or len(simplified.interiors) != len(polygon.interiors) or deviation > 1.25:
            simplified, deviation = polygon, 0
        near_parts.append(part_geometry(polygon, low, grade, high, height['floors'], geography))
        far_parts.append(part_geometry(simplified, low, grade, high, None, geography))
        deviations.append(deviation)
    roof = max(part['roof_egm96_m'] for part in near_parts)
    row.update(roof_ellipsoid_m=roof + float(geography.undulation(lon, lat)),
               lod_horizontal_deviation_m=max(deviations), near=near_parts, far=far_parts, status='ready')
    if row['building_id'] in PILOTS:
        row['pilot_file'], row['pilot_role'] = PILOTS[row['building_id']]
    return row


def audit(site, phase, gpkg, geography):
    upgrade = site / 'dist/upgrade/data'
    baseline = site / 'dist/data/buildings.geojson'
    normalized = phase / 'buildings.geojson'
    source = read(normalized)
    features = source['features']
    ids = [f['properties']['feature_id'] for f in features]
    deployed = read(upgrade / 'buildings.geojson')['features']
    deployed_rows = {f['properties']['feature_id']: f for f in deployed}
    baseline_rows = {f"osm:{f['properties']['osm_type']}:{f['properties']['osm_id']}": f
                     for f in read(baseline)['features']}
    geoms = [shape(f['geometry']) for f in features]
    valid = all(g.is_valid and not g.is_empty and g.geom_type in ('Polygon', 'MultiPolygon')
                and np.isfinite(shapely.get_coordinates(g)).all() for g in geoms)
    if not valid or len(set(ids)) != len(ids):
        raise ValueError('Invalid coordinates, invalid polygons or repeated source IDs')
    compare_phase = sum(not geoms[i].equals_exact(shape(deployed_rows[x]['geometry']), 0)
                        for i, x in enumerate(ids))
    baseline_mismatch = [x for i, x in enumerate(ids) if x in baseline_rows
                         and not geoms[i].equals_exact(shape(baseline_rows[x]['geometry']), 0)]
    if set(deployed_rows) != set(ids) or not baseline_rows.keys() <= set(ids) or compare_phase or baseline_mismatch:
        raise ValueError('Existing GeoJSON sources disagree on active IDs or geometry')
    gv = gpd.read_file(gpkg, layer='buildings', engine='pyogrio')
    gpkg_by_id = dict(zip(gv.feature_id, gv.geometry, strict=True))
    gpkg_match = (gv.crs.to_epsg() == 4326 and len(gv) == len(ids) and set(gpkg_by_id) == set(ids)
                  and all(g.equals_exact(gpkg_by_id[x], 0) for x, g in zip(ids, geoms, strict=True)))
    if not gpkg_match:
        raise ValueError('GeoPackage and source GeoJSON disagree')

    geographic_boundary = shape(read(upgrade / 'boundary.geojson')['features'][0]['geometry'])
    projected = shapely.transform(parts(geographic_boundary), geography.FWD, interleaved=False)
    parcel_polygons = sorted(projected, key=lambda x: x.centroid.x)
    project_geoms = list(shapely.transform(geoms, geography.FWD, interleaved=False))
    by_parcel, parcel_sources = Counter(), {}
    parcel_ids = []
    crosses = []
    for key, geom, feature in zip(ids, project_geoms, features, strict=True):
        overlaps = [polygon.intersection(geom).area for polygon in parcel_polygons]
        if not any(overlaps):
            raise ValueError(f'Outside all three campus parcels: {key}')
        parcel = overlaps.index(max(overlaps)) + 1
        by_parcel[parcel] += 1
        parcel_sources.setdefault(parcel, Counter())[feature['properties']['dataset']] += 1
        parcel_ids.append(parcel)
        if max(overlaps) / geom.area < 0.999999:
            crosses.append(key)
    tree = STRtree(project_geoms)
    suspicious = []
    exact = []
    for i, first in enumerate(project_geoms):
        for j in tree.query(first, predicate='intersects'):
            if j <= i:
                continue
            other = project_geoms[j]
            common = first.intersection(other).area
            iou, covered = common / (first.area + other.area - common), common / min(first.area, other.area)
            if first.equals(other):
                exact.append([ids[i], ids[j]])
            if iou >= 0.55 or covered >= 0.8:
                suspicious.append({'ids': [ids[i], ids[j]], 'iou': iou, 'coverage_of_smaller': covered})
    if exact:
        raise ValueError(f'Repeated geometric records: {exact}')

    layer_names = ['boundary', 'roads', 'water', 'green', 'sports', 'public', 'trees',
                   'review-candidates', 'building_pois_without_footprints', 'unverified_buildings',
                   'overture-candidates', 'overture-duplicates']
    layers, layers_geometry_checks = {}, {}
    for name in layer_names:
        entries = [shape(feature['geometry']) for feature in read(upgrade / f'{name}.geojson')['features']]
        layers[name] = len(entries)
        layers_geometry_checks[name] = {
            'valid': sum(geom.is_valid and not geom.is_empty for geom in entries),
            'types': dict(Counter(geom.geom_type for geom in entries)),
        }
        if name in ('boundary', 'roads', 'water', 'green'):
            layer = gpd.read_file(gpkg, layer=name, engine='pyogrio')
            equal = layer.crs.to_epsg() == 4326 and len(layer) == len(entries)
            equal = equal and all(a.equals_exact(b, 0) for a, b in zip(layer.geometry, entries, strict=True))
            if not equal:
                raise ValueError(f'GeoPackage disagrees with GeoJSON layer {name}')
            layers_geometry_checks[name]['geopackage_crs_and_vertices_match'] = True
    reviews = Counter(f['properties']['review_reason'] for f in read(upgrade / 'review-candidates.geojson')['features'])
    sources = Counter(f['properties']['dataset'] for f in features)
    heights = [height_fields(f['properties']) for f in features]
    source_paths = {'canonical_geojson': normalized, 'phase2_geojson': upgrade / 'buildings.geojson',
                    'baseline_geojson': baseline, 'geopackage': gpkg, 'boundary': upgrade / 'boundary.geojson',
                    'dem': site / 'data/raw/N23E113.hgt.gz', 'geoid': site / 'data/raw/egm96_15.gtx'}
    audit_data = dict(crs='EPSG:4326 (longitude,latitude)', source_sha256={k: digest(v) for k, v in source_paths.items()},
                      official_boundary_status='OSM 三地块为工作范围，校园真实完整边界和完整建筑总数待证实',
                      baseline_osm=len(baseline_rows), active_buildings=len(features), datasets=dict(sources),
                      all_baseline_ids_and_footprints_retained=True, geopackage_identical=gpkg_match,
                      valid=len(features), invalid=0, unique_ids=len(set(ids)), exact_geometric_duplicate_pairs=exact,
                      possible_duplicate_pairs=suspicious, cross_parcel_boundary_ids=crosses, parcels=dict(by_parcel),
                      datasets_by_parcel=parcel_sources,
                      geographic_extent_baseline=shapely.total_bounds([shape(f['geometry']) for f in baseline_rows.values()]).tolist(),
                      geographic_extent_active=shapely.total_bounds(geoms).tolist(),
                      boundary_area_m2=sum(p.area for p in parcel_polygons), layers=layers,
                      layers_geometry_checks=layers_geometry_checks,
                      review_reasons=dict(reviews), naming_missing=sum(not f['properties'].get('name') for f in features),
                      geometry_types=dict(Counter(g.geom_type for g in geoms)),
                      polygon_components=sum(len(parts(g)) for g in geoms),
                      interior_rings=sum(len(p.interiors) for g in geoms for p in parts(g)),
                      height_classes={code: sum(h['height_class'] == code for h in heights) for code in 'ABCD'},
                      independently_verified_heights=sum(h['height_measurement_verified'] for h in heights),
                      floor_values_available=sum(h['floors'] is not None for h in heights))
    if 'crs' in source:
        raise ValueError('Review explicit GeoJSON CRS before modeling')
    return source, list(zip(project_geoms, parcel_ids, strict=True)), audit_data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--job-dir', type=Path, required=True)
    parser.add_argument('--mode', choices=['pilot', 'batch', 'single'], default='pilot')
    parser.add_argument('--building-id')
    args = parser.parse_args()
    site = args.workspace / 'work/campus-site'
    sys.path.insert(0, str(site.resolve() / 'scripts/upgrade'))
    import geography

    source, spatial, data = audit(site, args.workspace / 'outputs/phase3',
                                  args.workspace / 'outputs/pro-modeling/campus-qgis-input.gpkg', geography)
    write(args.output / 'data-audit.json', data)
    if args.mode == 'single' and not args.building_id:
        parser.error('--building-id is required for single mode')
    groups, index, issues = {}, [], []
    for feature, info in zip(source['features'], spatial, strict=True):
        ident = feature['properties']['feature_id']
        if args.mode == 'pilot' and ident not in PILOTS or args.mode == 'single' and ident != args.building_id:
            continue
        try:
            record = build_record(feature, info, geography)
        except Exception as exc:
            issues.append({'building_id': ident, 'stage': 'prepare', 'reason': str(exc)})
            continue
        index.append({k: v for k, v in record.items() if k not in ('near', 'far')})
        if record['status'] == 'ready':
            group = (PILOTS[ident][0] if args.mode == 'pilot' else
                     record['tile_id'] if args.mode == 'batch' else 'single-' + re.sub(r'[^a-zA-Z0-9-]+', '-', ident))
            groups.setdefault(group, []).append(record)

    if args.mode == 'single' and not index and not issues:
        parser.error('Unknown building ID')
    for group, records in groups.items():
        write(args.job_dir / f'{group}.json', dict(key=group, mode=args.mode, origin_wgs84=geography.ORIGIN,
              origin_ecef=geography.O.tolist(), enu_rotation=geography.R.tolist(), buildings=records), compact=True)
    write(args.job_dir / 'plan.json', {'mode': args.mode, 'groups': sorted(groups), 'records': index, 'issues': issues})
    if args.mode == 'batch':
        fields = {row['building_id']: row for row in index}
        for feature in source['features']:
            properties = feature['properties']
            properties['prior_model_engine'] = properties.pop('model_engine', None)
            properties['blender_rebuild'] = fields.get(properties['feature_id'])
        write(args.output / 'canonical-buildings.geojson', source, compact=True)
    print(json.dumps(dict(mode=args.mode, audited=data['active_buildings'], selected=len(index),
                          groups=len(groups), issues=issues, parcels=data['parcels'], heights=data['height_classes']),
                     ensure_ascii=True))


if __name__ == '__main__':
    main()
