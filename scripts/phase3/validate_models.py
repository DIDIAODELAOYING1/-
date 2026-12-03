"""Validate Blender exports against geographic coordinates and topology in the build input."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Polygon
from shapely.ops import unary_union

from glb_io import native_meshes
from prepare_buildings import digest, read, write


def geometry_check(job, file, stats, lod):
    prepared = {row['building_id']: row for row in job['buildings']}
    result = {}
    for ident, extras, primitives in native_meshes(file):
        expected = prepared[ident]
        model = stats[ident]
        if ident in result or extras['height_class'] != expected['height_class']:
            raise ValueError(f'Duplicate or missing height metadata: {ident}')
        if extras['name'] != expected['name'] or extras['geometry_lod'] != lod or extras['height_m'] != expected['height_m']:
            raise ValueError(f'Changed metadata in Blender export: {ident}')
        packed_y_up = np.vstack([points for _, points, _, _ in primitives])
        actual = packed_y_up[:, [0, 2, 1]] * [1, -1, 1]
        source = np.vstack([section for part in expected[lod] for section in part['sections']])
        deviation = max(cKDTree(actual).query(source)[0].max(), cKDTree(source).query(actual)[0].max())
        if deviation > 0.001:
            raise ValueError(f'GLB vertex deviation {deviation} m for {ident}')

        floors = [np.stack((points[:, 0], -points[:, 2]), axis=1)[triangles]
                  for _, points, normals, triangles in primitives if np.all(normals[:, 1] < -0.999)]
        roofs = [np.stack((points[:, 0], -points[:, 2]), axis=1)[triangles]
                 for _, points, normals, triangles in primitives if np.all(normals[:, 1] > 0.999)]
        surface_errors = []
        for level, caps in [(0, floors), (-1, roofs)]:
            cap_shapes = []
            for part in expected[lod]:
                positions = np.array(part['sections'][level])[:, :2]
                rings = np.split(positions, np.cumsum(part['rings'])[:-1])
                cap_shapes.append(Polygon(rings[0], rings[1:]))
            source_shape = unary_union(cap_shapes)
            actual_shape = unary_union([Polygon(face) for piece in caps for face in piece])
            surface_errors.append(actual_shape.symmetric_difference(source_shape).area)
        surface_error = max(surface_errors)
        if surface_error > max(0.004, source_shape.area * 0.0001):
            raise ValueError(f'Capping changed the horizontal surface or courtyard at {ident} ({surface_error} m²)')
        triangles = sum(len(indices) for _, _, _, indices in primitives)
        if triangles != model['triangles'] or not len(floors) or not len(roofs):
            raise ValueError(f'Triangle or cap mismatch for {ident}')
        result[ident] = {
            'vertices': model['vertices'], 'triangles': triangles, 'wall_faces': model['wall_faces'],
            'floor_faces': model['floor_faces'], 'roof_faces': model['roof_faces'],
            'wall_courses': model['wall_courses'], 'signed_volume_m3': model['signed_volume_m3'],
            'nonmanifold_edges': model['nonmanifold_edges'], 'parts': model['parts'], 'holes': model['holes'],
            'vertex_deviation_m': float(deviation), 'cap_area_difference_m2': float(surface_error),
            'bounds_enu': model['bounds_enu'],
        }
    if set(result) != set(stats):
        raise ValueError('Blender extras do not match verified mesh IDs')
    return result


def validate(jobs, models):
    plan = read(jobs / 'plan.json')
    result = {'mode': plan['mode'], 'buildings': {}, 'issues': list(plan['issues']), 'files': {},
              'engine': 'D:\\blender.exe / Blender 5.3.0; native export, reimport and independent numeric verification'}
    for name in plan['groups']:
        job, checks_path = read(jobs / f'{name}.json'), models / f'{name}.checks.json'
        if not checks_path.is_file():
            result['issues'].extend({'building_id': row['building_id'], 'stage': 'blender', 'reason': 'Missing job result'}
                                    for row in job['buildings'])
            continue
        check = read(checks_path)
        result['issues'].extend(check['failed_buildings'])
        building_results = {}
        file_results = result['files'].setdefault(name, {})
        for lod, value in check['lods'].items():
            if not value['reimport']['topology_and_properties_passed']:
                raise ValueError(f'Blender could not reimport {name} {lod}')
            payload = models / value['glb']
            file_results[lod] = {'file': payload.name, 'sha256': digest(payload), 'bytes': payload.stat().st_size,
                                 'blender_reimport': value['reimport']}
            for ident, stats in geometry_check(job, payload, value['buildings'], lod).items():
                building_results.setdefault(ident, {})[lod] = stats
        expected_lods = {'near', 'far'} if plan['mode'] == 'batch' else {'near'}
        for ident, lods in building_results.items():
            if lods.keys() == expected_lods and ident not in result['buildings']:
                result['buildings'][ident] = {'group': name, **lods}
            else:
                result['issues'].append({'building_id': ident, 'stage': 'validation', 'reason': 'LOD incomplete or duplicate ID'})
    expected_ids = {row['building_id'] for row in plan['records'] if row['status'] == 'ready'}
    result['pending_height'] = [row['building_id'] for row in plan['records'] if row['status'] == 'pending_height']
    result['passed'] = not result['issues'] and result['buildings'].keys() == expected_ids
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = validate(args.jobs, args.models)
    write(args.output, result)
    print(json.dumps({'mode': result['mode'], 'passed': result['passed'], 'buildings': len(result['buildings']),
                      'issues': result['issues'], 'pending_height': result['pending_height']}, ensure_ascii=True))
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
