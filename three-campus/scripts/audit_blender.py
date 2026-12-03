"""Open the 21 original Blender projects and inspect their actual mesh objects."""
from pathlib import Path
import json
import sys
import bpy

root, output = map(Path, sys.argv[sys.argv.index('--') + 1:])
files = sorted(root.glob('*.blend'))
assert len(files) == 21
models = {}
for file in files:
    bpy.ops.wm.open_mainfile(filepath=str(file.resolve()), load_ui=False)
    rows = {}
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH':
            continue
        key = obj['building_id']
        assert key not in rows and obj.data.polygons and obj.dimensions.z > 0
        rows[key] = {
            'vertices': len(obj.data.vertices),
            'faces': len(obj.data.polygons),
            'height': obj['height_m'],
            'height_class': obj['height_class'],
            'height_source': obj['height_source'],
        }
    models[file.stem] = rows
data = {'version': bpy.app.version_string, 'executable': bpy.app.binary_path, 'partitions': models}
output.write_text(json.dumps(data, indent=2), encoding='utf-8')
print('BLENDER_AUDIT', len(files), sum(len(rows) for rows in models.values()), flush=True)
