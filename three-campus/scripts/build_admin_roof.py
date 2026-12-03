"""Generate and export the photographic roof treatment using actual Blender geometry."""
import json
from pathlib import Path
import sys

import bmesh
import bpy


def main():
    source, glb, blend = map(lambda value: Path(value).resolve(), sys.argv[sys.argv.index('--') + 1:])
    args = json.loads(source.read_text(encoding='utf-8'))
    clouds = args['world_base'] + args['world_eave_body'] + args['roof_world']
    center = [(min(row[i] for row in clouds) + max(row[i] for row in clouds)) / 2 for i in range(3)]

    def to_blender(pos):
        return (pos[0] - center[0], center[2] - pos[2], pos[1] - center[1])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.scene.unit_settings.system = 'METRIC'
    points = [to_blender(point) for point in clouds]
    n = len(args['world_base'])
    faces = [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
    style = [0] * n
    for face in args['cap_faces']:
        faces.extend([tuple(i + n for i in face), tuple(reversed(face))])
        style.extend([1, 2])
    roof = [(0, 1, 5, 4), (1, 2, 5), (2, 3, 4, 5), (3, 0, 4), (3, 2, 1, 0)]
    faces.extend(tuple(i + 2 * n for i in face) for face in roof)
    style.extend([3] * len(roof))
    mesh = bpy.data.meshes.new(args['building_id'])
    mesh.from_pydata(points, [], faces)
    assert not mesh.validate()
    mesh.update()
    topology = bmesh.new()
    topology.from_mesh(mesh)
    assert all(edge.is_manifold and edge.is_contiguous for edge in topology.edges) and topology.calc_volume(signed=True) > 0
    topology.free()
    obj = bpy.data.objects.new(args['building_id'], mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = (center[0], -center[2], center[1])
    for key in ('building_id', 'name', 'height_m', 'height_source', 'height_class', 'height_estimated',
                'height_confidence', 'source_url', 'roof_profile', 'category', 'floors', 'height_reference_url'):
        obj[key] = args[key]

    for name, color in [('Wall · warm white', (.84, .82, .76, 1)), ('Roof · pale eave', (.94, .92, .84, 1)),
                        ('Base · light grey', (.72, .71, .67, 1)), ('Roof · reference tile', (.26, .37, .29, 1))]:
        material = bpy.data.materials.new(name)
        material.diffuse_color = color
        material.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = color
        material.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = .92
        mesh.materials.append(material)
    for face, index in zip(mesh.polygons, style, strict=True):
        face.material_index = index
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    assert bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True) == {'FINISHED'}
    assert bpy.ops.export_scene.gltf(filepath=str(glb), export_format='GLB', export_yup=True,
                                    export_extras=True, use_selection=True) == {'FINISHED'}
    print('ADMIN_BLENDER_GLTF', bpy.app.version_string, args['building_id'], len(mesh.polygons), flush=True)


if __name__ == '__main__':
    main()
