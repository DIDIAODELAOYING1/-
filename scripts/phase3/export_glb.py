"""Blender native GLB export and actual GLB import test."""
import bpy

from build_building import check_mesh


def export_glb(path):
    status = bpy.ops.export_scene.gltf(filepath=str(path), export_format='GLB',
                                       export_yup=True, export_extras=True)
    if status != {'FINISHED'} or not path.is_file():
        raise RuntimeError(f'Blender GLB export did not finish for {path}')
    return sorted(status)


def reimport_glb(path, expected):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    status = bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=True)
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
    actual = {obj.get('building_id'): obj for obj in meshes}
    if status != {'FINISHED'} or set(actual) != set(expected) or len(meshes) != len(expected):
        raise RuntimeError(f'Blender GLB reimport ID mismatch for {path}')
    for key, obj in actual.items():
        obj.data.calc_loop_triangles()
        info = check_mesh(obj.data, weld=True)
        if len(obj.data.loop_triangles) != expected[key]['triangles'] or info['vertices'] != expected[key]['vertices']:
            raise RuntimeError(f'GLB round trip changed mesh connectivity or triangle count for {key}')
        if abs(info['signed_volume_m3'] / expected[key]['signed_volume_m3'] - 1) > 0.00001:
            raise RuntimeError(f'GLB round trip changed volume for {key}')
        if obj.get('height_class') not in ('A', 'B', 'C') or not obj.get('height_source'):
            raise RuntimeError(f'GLB round trip lost the height classification for {key}')
    return {'status': sorted(status), 'verified_buildings': len(actual), 'topology_and_properties_passed': True}
