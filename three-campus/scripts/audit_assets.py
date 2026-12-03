"""Reconcile actual native and GLB objects against the source inventory."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import geopandas as gpd
from shapely.geometry import shape


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('workspace', type=Path)
    parser.add_argument('scratch', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    source = args.workspace / 'outputs/phase3-blender'
    site = args.workspace / 'work/campus-site'
    sys.path.insert(0, str(source / 'scripts'))
    from glb_io import native_meshes

    canonical = source / 'canonical-buildings.geojson'
    features = read(canonical)['features']
    data = {row['properties']['feature_id']: row for row in features}
    gpkg_path = args.workspace / 'outputs/pro-modeling/campus-qgis-input.gpkg'
    gpkg = gpd.read_file(gpkg_path, layer='buildings', engine='pyogrio')
    assert len(data) == len(features) == len(gpkg) == 669
    assert gpkg.crs.to_epsg() == 4326 and set(gpkg.feature_id) == data.keys()
    assert all(geom.is_valid and geom.equals_exact(shape(data[key]['geometry']), 0)
               for key, geom in zip(gpkg.feature_id, gpkg.geometry, strict=True))
    index_path = source / 'building-model-index.json'
    index = {row['building_id']: row for row in read(index_path)['records']}
    near, far = set(), set()
    blend = read(args.scratch / 'native-audit.json')
    qgis = read(args.scratch / 'qgis-audit.json')
    assert set(qgis['layers']['buildings']['unique_ids']) == data.keys()
    prior = read(source / 'batch-validation.json')
    assert prior['passed'] and set(prior['buildings']) == data.keys()
    actual = {}
    for partition, objects in sorted(blend['partitions'].items()):
        native_file = source / 'batch' / f'{partition}.blend'
        row = actual[partition] = {'blend': native_file.name, 'blend_sha256': digest(native_file),
                                   'native_mesh_objects': len(objects)}
        assert set(objects) == {key for key, item in index.items() if item['tile_id'] == partition}
        for lod, seen in [('near', near), ('far', far)]:
            file = source / 'batch' / f'{partition}-{lod}.glb'
            glb, triangles = set(), 0
            for ident, extras, primitives in native_meshes(file):
                assert ident in objects and ident not in glb and ident not in seen
                assert extras['height_class'] == index[ident]['height_class'] == objects[ident]['height_class']
                assert extras['height_source'] == index[ident]['height_source'] == objects[ident]['height_source']
                assert extras['height_m'] == index[ident]['height_m'] == objects[ident]['height']
                glb.add(ident)
                triangles += sum(len(faces) for _, _, _, faces in primitives)
            assert glb == set(objects)
            seen.update(glb)
            sha = digest(file)
            assert sha == prior['files'][partition][lod]['sha256']
            assert prior['files'][partition][lod]['blender_reimport']['topology_and_properties_passed']
            row[lod] = {'file': file.name, 'sha256': sha, 'mesh_objects': len(glb), 'triangles': triangles}
    assert near == far == data.keys() == index.keys()
    legacy_files = [site / 'dist/upgrade/index.html', site / 'dist/upgrade/app.js',
                    site / 'dist/upgrade/blender-assets/tileset.json']
    audit = {
        'phase': '5A+B', 'audit_date': '2026-12-02', 'project': 'work/campus-site', 'legacy_entry': 'dist/upgrade/index.html',
        'original_frontend': {'engine': 'CesiumJS', 'react': False, 'typescript': False, 'vite': False,
                              'unrelated_frontend': 'work/research/map2model/repo/frontend'},
        'source_records': len(data), 'source_crs': 'EPSG:4326', 'native_blender': blend['version'],
        'native_partitions': len(actual), 'verified_native_objects': len(near), 'near_glb_files': len(actual),
        'far_glb_files': len(actual), 'verified_near_ids': len(near), 'verified_far_ids': len(far),
        'height_class': dict(Counter(row['height_class'] for row in index.values())),
        'height_independent_measurement_count': sum(row['height_measurement_verified'] for row in index.values()),
        'qgis': {**qgis, 'layers': {name: {k: v for k, v in row.items() if k != 'unique_ids'}
                                    for name, row in qgis['layers'].items()}},
        'canonical_sha256': digest(canonical), 'geopackage_sha256': digest(gpkg_path),
        'model_index_sha256': digest(index_path), 'partitions': actual,
        'legacy_guard_hashes': {str(path.relative_to(args.workspace)).replace('\\', '/'): digest(path) for path in legacy_files},
        'pilot_glb_files': sorted(path.name for path in (source / 'pilot').glob('*.glb')),
        'passed': True}
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
    print('ASSET_AUDIT', len(data), len(actual), len(near), len(far), qgis['version'])


if __name__ == '__main__':
    main()
