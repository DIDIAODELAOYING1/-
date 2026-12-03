"""Export one actual mesh from a read-only source Blender partition."""
from pathlib import Path
import sys

import bpy

building_id, output, *new_height = sys.argv[sys.argv.index('--') + 1:]
obj, = [obj for obj in bpy.context.scene.objects
        if obj.type == 'MESH' and obj.get('building_id') == building_id]
if new_height:
    floors, source = new_height
    estimated = round(float(floors) * 3.3, 2)
    difference = estimated - obj['height_m']
    midpoint = (min(v.co.z for v in obj.data.vertices) + max(v.co.z for v in obj.data.vertices)) / 2
    for vertex in obj.data.vertices:
        if vertex.co.z > midpoint:
            vertex.co.z += difference
    obj.data.update()
    obj['height_m'] = estimated
    obj['floors'] = float(floors)
    obj['height_class'] = 'B'
    obj['height_source'] = 'levels_estimate'
    obj['height_estimated'] = True
    obj['height_reference_url'] = source
    obj['height_confidence'] = 'School-published floor count, height estimated at 3.3 m per floor'
bpy.ops.object.select_all(action='DESELECT')
obj.select_set(True)
bpy.context.view_layer.objects.active = obj
assert bpy.ops.export_scene.gltf(filepath=str(Path(output).resolve()), export_format='GLB',
                                 export_extras=True, export_yup=True, use_selection=True) == {'FINISHED'}
print('EXPORTED_LANDMARK', building_id, bpy.app.version_string, flush=True)
