"""Check published asset geometry, exact source footprints and guarded legacy files."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import geopandas as gpd
import numpy as np
from shapely.geometry import shape
import trimesh


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_mesh(groups):
    vertices, faces, offset = [], [], 0
    for positions, indices in groups:
        vertices.extend(positions)
        faces.extend(np.asarray(indices) + offset)
        offset += len(positions)
    mesh = trimesh.Trimesh(vertices, faces, process=True)
    assert mesh.is_watertight and mesh.is_winding_consistent and mesh.volume > 0
    assert np.isfinite(mesh.vertices).all() and np.all(mesh.extents > 0)
    return {'triangles': len(mesh.faces), 'watertight': mesh.is_watertight,
            'winding_consistent': mesh.is_winding_consistent, 'closed_positive_volume': mesh.volume}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', required=True, type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    output = workspace / 'outputs/phase5'
    old = workspace / 'outputs/phase3-blender'
    data = workspace / 'work/campus-site/three-campus/public/data'
    sys.path.insert(0, str(old / 'scripts'))
    from glb_io import native_meshes, read_glb

    audit = read(output / 'asset-audit.json')
    assert all(sha(workspace / file) == expected for file, expected in audit['legacy_guard_hashes'].items())
    assert sha(old / 'canonical-buildings.geojson') == audit['canonical_sha256']
    for group in audit['partitions'].values():
        for lod in ('near', 'far'):
            assert sha(old / 'batch' / group[lod]['file']) == group[lod]['sha256']
        assert sha(old / 'batch' / group['blend']) == group['blend_sha256']
    catalogue = {row['properties']['feature_id']: shape(row['geometry'])
                 for row in read(old / 'canonical-buildings.geojson')['features']}
    clipped = gpd.read_file(output / 'gis/campus-prototype.gpkg', layer='buildings')
    assert clipped.crs.to_epsg() == 4326
    assert all(shape.equals_exact(catalogue[ident], 0) for ident, shape in zip(clipped.building_id, clipped.geometry))
    content = read(data / 'campus.json')
    rows = content['buildings']
    assert set(row['building_id'] for row in rows) == set(clipped.building_id)
    result = {}
    for record in rows:
        ident = record['building_id']
        if record['asset']:
            source = data / record['asset']
            doc, _ = read_glb(source)
            key, extras, primitives = list(native_meshes(source))[0]
            assert len(doc['nodes']) == 1 and key == ident and sha(source) == record['asset_sha256']
            assert extras['height_m'] == record['height_m'] and extras['height_class'] == record['height_class']
            geometry = check_mesh((pos, faces) for _, pos, _, faces in primitives)
            result[ident] = {'asset': source.name, 'file_sha256': sha(source), 'native_exporter': doc['asset']['generator'], **geometry}
        else:
            geometry = check_mesh((np.asarray(style['positions']).reshape(-1, 3), np.asarray(style['indices']).reshape(-1, 3))
                                  for style in record['meshes'].values())
            result[ident] = {'asset': None, 'source': 'GIS footprint extrusion', **geometry}
    evidence = {'passed': True, 'mesh_objects': result, 'five_original_footprints_equal': True,
                'legacy_guard_hashes_match': True, 'source_blends_and_glbs_unchanged': True}
    (output / 'model-validation.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
    print('MODEL_VALIDATION', len(result), sum(item['triangles'] for item in result.values()))


if __name__ == '__main__':
    main()
