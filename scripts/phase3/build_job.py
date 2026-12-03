"""Entry point executed by D:\blender.exe, once per school map partition."""
from collections import Counter
import json
import math
from pathlib import Path
import sys
import traceback

import bpy
from mathutils import Euler, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_building import build_building, materials
from export_glb import export_glb, reimport_glb


def set_view(checks):
    vertices = [corner for result in checks.values() for corner in result['bounds_enu']]
    low = Vector(tuple(min(v[i] for v in vertices) for i in range(3)))
    high = Vector(tuple(max(v[i] for v in vertices) for i in range(3)))
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                space = area.spaces.active
                space.overlay.show_floor = False
                space.overlay.show_axis_x = False
                space.overlay.show_axis_y = False
                space.shading.color_type = 'MATERIAL'
                space.shading.show_cavity = True
                space.shading.cavity_type = 'BOTH'
                view = space.region_3d
                view.view_location = (low + high) / 2
                view.view_distance = max(19, (high - low).length * 1.35)
                view.view_rotation = Euler((math.radians(59), 0, math.radians(37)), 'XYZ').to_quaternion()
                view.view_perspective = 'ORTHO'


def begin_scene(job, lod):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene['georeference_axes'] = 'Blender X east, Y north, Z up; GLB Y up; units in metres'
    scene['vertical_datum'] = 'WGS84 ellipsoid = SRTM EGM96 positive height + EGM96 undulation'
    scene['origin_wgs84_lon_lat_height'] = job['origin_wgs84']
    scene['partition'] = job['key']
    scene['lod'] = lod


def main():
    source, folder = (Path(arg).resolve() for arg in sys.argv[sys.argv.index('--') + 1:])
    job = json.loads(source.read_text(encoding='utf-8'))
    folder.mkdir(parents=True, exist_ok=True)
    result = {'key': job['key'], 'mode': job['mode'], 'engine': 'Blender Python API',
              'blender_version': bpy.app.version_string, 'executable': bpy.app.binary_path,
              'blender_build': bpy.app.build_hash.decode(), 'lods': {}, 'failed_buildings': []}
    assert Path(bpy.app.binary_path).resolve() == Path(r'D:\blender.exe').resolve() and bpy.app.version[:2] == (5, 3)
    for lod in (('near', 'far') if job['mode'] == 'batch' else ('near',)):
        begin_scene(job, lod)
        palettes = materials()
        stats = {}
        for entry in job['buildings']:
            key = entry['building_id']
            try:
                _, stats[key] = build_building(entry, lod, palettes)
                print('BUILDING', key, lod, stats[key]['triangles'], flush=True)
            except Exception as error:
                detail = {'building_id': key, 'lod': lod, 'reason': str(error)}
                result['failed_buildings'].append(detail)
                traceback.print_exc()
        if not stats:
            continue
        suffix = f'-{lod}' if job['mode'] == 'batch' else ''
        path = folder / f"{job['key']}{suffix}.glb"
        status = {}
        if lod == 'near':
            set_view(stats)
            blend = folder / f"{job['key']}.blend"
            status['blend'] = blend.name
            if bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True) != {'FINISHED'}:
                raise RuntimeError('Native Blender project was not saved')
        status.update(glb=path.name, export=export_glb(path), buildings=stats)
        status['reimport'] = reimport_glb(path, stats)
        result['lods'][lod] = status
    result['expected_ids'] = [row['building_id'] for row in job['buildings']]
    (folder / f"{job['key']}.checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print('JOB_RESULT', job['key'], dict(Counter(x['lod'] for x in result['failed_buildings'])), flush=True)


if __name__ == '__main__':
    main()
