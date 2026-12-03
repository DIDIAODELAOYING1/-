"""Derive a schematic hip roof inside the mapped administration-building outline."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import shapely
from shapely.geometry import LineString, box, shape
from height_references import for_prototype


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    site = args.workspace.resolve() / 'work/campus-site'
    phase = args.workspace.resolve() / 'outputs/phase3-blender'
    sys.path[:0] = [str(site / 'scripts/upgrade'), str(phase / 'scripts')]
    import geography as geo
    from prepare_buildings import build_record, cap_topology

    ident = 'osm:way:614119172'
    source = json.loads((phase / 'canonical-buildings.geojson').read_text(encoding='utf-8'))
    feature = for_prototype(next(row for row in source['features'] if row['properties']['feature_id'] == ident))
    geometry = shapely.transform(shape(feature['geometry']), geo.FWD, interleaved=False)
    record = build_record(feature, (geometry, feature['properties']['blender_rebuild']['parcel']), geo)
    low = min(section['base_egm96_m'] for section in record['near'])
    high = max(section['roof_egm96_m'] for section in record['near'])
    eave_height = high - 5.8
    coords, rings, faces = cap_topology(geometry)
    assert len(rings) == 1
    left, _, right, top = geometry.bounds
    # The roof silhouette comes from the two reference photos. The rectangle is
    # constrained to the source projection and its rise stays inside the C-class envelope.
    north = top - 1.15
    cross_section = geometry.intersection(LineString([(left, north - 4), (right, north - 4)]))
    west, east = cross_section.bounds[0] + .9, cross_section.bounds[2] - .9
    south = north - 29.0
    rectangle = box(west, south, east, north)
    assert geometry.covers(rectangle)
    northing = (north + south) / 2
    ridge_offset = (north - south) * .48
    eave = [(west, south), (east, south), (east, north), (west, north)]
    ridge = [(west + ridge_offset, northing), (east - ridge_offset, northing)]
    roof = np.vstack([geo.vertices(eave, eave_height - .12), geo.vertices(ridge, high)])
    centerline = ((west + east) / 2, (south + northing) / 2)
    probe = geo.vertices([centerline], (high + eave_height - .12) / 2)[0]
    payload = {
        'building_id': ident, 'name': record['name'], 'height_m': record['height_m'],
        'height_source': record['height_source'], 'height_class': record['height_class'],
        'height_confidence': '学校公布层数 × 3.3 米推算', 'height_estimated': True,
        'floors': record['floors'], 'height_reference_url': feature['properties']['height_reference_url'],
        'source_url': record['source_url'], 'category': record['category'],
        'world_base': geo.vertices(coords, low).tolist(), 'world_eave_body': geo.vertices(coords, eave_height).tolist(),
        'cap_faces': faces, 'roof_world': roof.tolist(), 'roof_probe_world': probe.tolist(),
        'roof_profile': 'Schematic green hip roof from user photos 1 and 2, contained inside the original footprint; dimensions are approximate',
        'photo_roof_max_egm96_m': high, 'roof_eave_egm96_m': eave_height,
        'reference_sources': ['user photo 1', 'user photo 2', 'https://zb.scau.edu.cn/zbzs/2024/0314/c15178a368406/page.htm'],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print('ADMIN_ROOF_READY', ident, len(coords), record['height_m'])


if __name__ == '__main__':
    main()
