"""Batch Blender-exported faces into Cesium 3D Tiles 1.1 without rebuilding them."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from glb_io import GlbWriter, accessor, native_meshes, read_glb
from prepare_buildings import digest, read, write


FEATURES = 'EXT_mesh_features'
METADATA = 'EXT_structural_metadata'
SCHEMA = {'id': 'scauCampusBlender', 'classes': {
    'building': {'properties': {'buildingId': {'type': 'STRING', 'required': True}}}}}


def tile_payload(source, destination, feature_ids):
    source_document, _ = read_glb(source)
    primitives_by_material = defaultdict(list)
    positions_all = []
    features = {key: index for index, key in enumerate(feature_ids)}
    scene_models = set()
    for ident, _, primitives in native_meshes(source):
        feature = features[ident]
        scene_models.add(ident)
        for material, vertices, normals, faces in primitives:
            primitives_by_material[material].append((feature, vertices, normals, faces))
            positions_all.append(vertices)
    if scene_models != set(feature_ids):
        raise ValueError(f'Cannot pack incomplete Blender file {source}')
    gltf = {'asset': {'version': '2.0', 'generator': 'Blender 5.3.0 + SCAU material batching',
                     'extras': {'blenderSourceSha256': digest(source)}},
            'extensionsUsed': [FEATURES, METADATA], 'scene': 0,
            'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}], 'materials': source_document['materials'],
            'meshes': [{'primitives': []}]}
    writer = GlbWriter(gltf)
    mesh_primitives = gltf['meshes'][0]['primitives']
    materials_mesh = sorted(primitives_by_material.items())
    for material, building_meshes in materials_mesh:
        points, normals, indices, ids = [], [], [], []
        offset = 0
        for feature, vertices, directions, faces in building_meshes:
            points.append(vertices)
            normals.append(directions)
            indices.append(faces.astype(np.uint32).reshape(-1) + offset)
            ids.append(np.full(len(vertices), feature))
            offset += len(vertices)
        index_component = 5123 if offset < 65535 else 5125
        mesh_primitives.append({
            'attributes': {'POSITION': writer.append_accessor(np.vstack(points), 5126, 'VEC3', 34962, bounds=True),
                           'NORMAL': writer.append_accessor(np.vstack(normals), 5126, 'VEC3', 34962),
                           '_FEATURE_ID_0': writer.append_accessor(np.concatenate(ids), 5126, 'SCALAR', 34962)},
            'indices': writer.append_accessor(np.concatenate(indices), index_component, 'SCALAR', 34963),
            'material': material,
            'extensions': {FEATURES: {'featureIds': [
                {'featureCount': len(feature_ids), 'attribute': 0, 'propertyTable': 0, 'label': 'building'}]}},
        })

    strings = [ident.encode('utf-8') for ident in feature_ids]
    ends = np.cumsum([0, *map(len, strings)], dtype='<u4')
    text_view = writer.append_view(b''.join(strings))
    offsets_view = writer.append_view(ends.tobytes())
    gltf['extensions'] = {METADATA: {'schema': SCHEMA, 'propertyTables': [
        {'class': 'building', 'count': len(feature_ids), 'properties': {
            'buildingId': {'values': text_view, 'stringOffsets': offsets_view, 'stringOffsetType': 'UINT32'}}}]}}
    writer.save(destination)
    check = check_pack(destination, materials_mesh, feature_ids)
    check.update(sha256=digest(destination), bytes=destination.stat().st_size, file=destination.name,
                 blender_source=source.name, blender_source_sha256=digest(source))
    points = np.vstack(positions_all)
    enu = points[:, [0, 2, 1]] * [1, -1, 1]
    return check, (enu.min(axis=0), enu.max(axis=0))


def check_pack(path, source_materials, feature_ids):
    gltf, blob = read_glb(path)
    prop = gltf['extensions'][METADATA]['propertyTables'][0]['properties']['buildingId']
    values = gltf['bufferViews'][prop['values']]
    offsets = gltf['bufferViews'][prop['stringOffsets']]
    start = values['byteOffset']
    cuts = np.frombuffer(blob, '<u4', len(feature_ids) + 1, offsets['byteOffset'])
    assert [blob[start + a:start + b].decode('utf-8') for a, b in zip(cuts[:-1], cuts[1:], strict=True)] == feature_ids
    triangles_total, max_error = 0, 0
    gltf_primitives = gltf['meshes'][0]['primitives']
    for (_, source), packed in zip(source_materials, gltf_primitives, strict=True):
        attributes = packed['attributes']
        vertex_ids = accessor(gltf, blob, attributes['_FEATURE_ID_0']).ravel()
        points = accessor(gltf, blob, attributes['POSITION'])
        normals = accessor(gltf, blob, attributes['NORMAL'])
        indices = accessor(gltf, blob, packed['indices']).reshape(-1, 3)
        offset = 0
        face_offset = 0
        for feature, original, directions, faces in source:
            target = slice(offset, offset + len(original))
            face_range = slice(face_offset, face_offset + len(faces))
            assert np.all(vertex_ids[target] == feature)
            assert np.array_equal(directions, normals[target])
            assert np.array_equal(faces.astype(np.uint32) + offset, indices[face_range])
            distance = np.linalg.norm(original - points[target], axis=1).max()
            max_error = max(max_error, float(distance))
            triangles_total += len(faces)
            offset += len(original)
            face_offset += len(faces)
        assert offset == len(points) and face_offset == len(indices)
    assert max_error < 0.001
    return dict(draw_primitives=len(gltf_primitives), triangles=triangles_total, feature_count=len(feature_ids),
                max_packing_displacement_m=max_error, triangle_indices_feature_ids_normals_preserved=True)


def bounds_box(pair):
    low, high = pair
    x, y, z = (high - low) / 2 + 0.03
    return [*((low + high) / 2).tolist(), x, 0, 0, 0, y, 0, 0, 0, z]


def merge_bounds(bounds):
    return np.min([pair[0] for pair in bounds], axis=0), np.max([pair[1] for pair in bounds], axis=0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--native', type=Path, required=True)
    parser.add_argument('--validation', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    validation = read(args.validation)
    plan = read(args.jobs / 'plan.json')
    if not validation['passed'] or plan['mode'] != 'batch':
        raise ValueError('Expected verified Blender batch files')
    args.output.mkdir(parents=True, exist_ok=True)
    children, cells, all_bounds = [], {}, []
    rotation, anchor, origin = None, None, None
    for cell in plan['groups']:
        source = read(args.jobs / f'{cell}.json')
        ids = sorted(row['building_id'] for row in source['buildings'])
        assert all(validation['buildings'][ident]['group'] == cell for ident in ids)
        cells[cell] = {}
        cell_bounds = []
        for lod in ['far', 'near']:
            native_file = args.native / validation['files'][cell][lod]['file']
            info, bounds = tile_payload(native_file, args.output / f'{cell}-{lod}.glb', ids)
            assert info['blender_source_sha256'] == validation['files'][cell][lod]['sha256']
            cells[cell][lod] = info
            cell_bounds.append(bounds)
        pair = merge_bounds(cell_bounds)
        all_bounds.append(pair)
        box = {'box': bounds_box(pair)}
        children.append(dict(boundingVolume=box, geometricError=16, refine='REPLACE',
                             content={'uri': f'{cell}-far.glb'}, children=[
                                 dict(boundingVolume=box, geometricError=0, content={'uri': f'{cell}-near.glb'})]))
        rotation, anchor, origin = source['enu_rotation'], source['origin_ecef'], source['origin_wgs84']

    transform = np.eye(4)
    transform[:3, :3] = np.array(rotation).T
    transform[:3, 3] = anchor
    tile_doc = dict(asset={'version': '1.1', 'generator': 'Blender 5.3.0 native mesh export + SCAU'},
                    geometricError=1024,
                    root=dict(boundingVolume={'box': bounds_box(merge_bounds(all_bounds))}, geometricError=512,
                              transform=transform.flatten(order='F').tolist(), refine='REPLACE', children=children))
    write(args.output / 'tileset.json', tile_doc, compact=True)
    model_index = []
    for row in plan['records']:
        ident, cell = row['building_id'], row['tile_id']
        stats = validation['buildings'].get(ident)
        if stats:
            order = sorted(key for key, entry in validation['buildings'].items() if entry['group'] == cell)
            row.update(status='modeled', feature_index=order.index(ident),
                       blend_file=f'batch/{cell}.blend', native_near_glb=f'batch/{cell}-near.glb',
                       native_far_glb=f'batch/{cell}-far.glb', web_near_glb=f'{cell}-near.glb',
                       web_far_glb=f'{cell}-far.glb', near_triangles=stats['near']['triangles'],
                       far_triangles=stats['far']['triangles'])
        model_index.append(row)
    full_index = dict(origin_wgs84=origin, building_count=len(validation['buildings']), records=model_index)
    write(args.output.parent / 'building-model-index.json', full_index)
    browser_keys = ('building_id', 'name', 'category', 'height_m', 'height_class', 'height_confidence',
                    'height_source', 'height_estimated', 'height_measurement_verified', 'dataset', 'source_url',
                    'floors', 'coordinates', 'roof_ellipsoid_m', 'footprint_area_m2', 'web_near_glb', 'web_far_glb')
    write(args.output / 'index.json', dict(origin_wgs84=origin, building_count=len(validation['buildings']),
          records=[{k: row[k] for k in browser_keys} for row in model_index if row['status'] == 'modeled']), compact=True)
    results = dict(completed=len(validation['buildings']), cells=cells, count=len(cells), payloads=len(cells) * 2,
                   near_triangles=sum(c['near']['triangles'] for c in cells.values()),
                   far_triangles=sum(c['far']['triangles'] for c in cells.values()),
                   near_bytes=sum(c['near']['bytes'] for c in cells.values()),
                   far_bytes=sum(c['far']['bytes'] for c in cells.values()),
                   max_packing_displacement_m=max(m['max_packing_displacement_m'] for c in cells.values() for m in c.values()),
                   tileset_sha256=digest(args.output / 'tileset.json'), passed=True)
    write(args.output.parent / 'web-packing-validation.json', results)
    print({k: v for k, v in results.items() if k != 'cells'})


if __name__ == '__main__':
    main()
