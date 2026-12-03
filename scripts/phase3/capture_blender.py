"""Take a native Blender viewport screenshot from an already opened pilot .blend."""
import math
from pathlib import Path
import sys

import bpy
from mathutils import Euler


destination = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
attempts = 0


def quit_current_instance():
    bpy.ops.wm.quit_blender()
    return None


def set_view():
    window = bpy.context.window_manager.windows[0]
    for area in window.screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.shading.background_type = 'VIEWPORT'
            space.shading.background_color = (0.09, 0.11, 0.12)
            space.region_3d.view_rotation = Euler((math.radians(41), 0, math.radians(28)), 'XYZ').to_quaternion()
            space.region_3d.view_distance *= 0.82
            area.tag_redraw()
    return None


def capture():
    global attempts
    attempts += 1
    window = bpy.context.window_manager.windows[0]
    area = next(area for area in window.screen.areas if area.type == 'VIEW_3D')
    region = next(region for region in area.regions if region.type == 'WINDOW')
    with bpy.context.temp_override(window=window, area=area, region=region):
        result = bpy.ops.screen.screenshot(filepath=str(destination))
    if result == {'FINISHED'} and destination.is_file():
        print('NATIVE_BLENDER_SCREENSHOT', destination, flush=True)
        bpy.app.timers.register(quit_current_instance, first_interval=1)
        return None
    if attempts >= 4:
        raise RuntimeError(f'Blender screenshot failed: {result}')
    return 2


bpy.app.timers.register(set_view, first_interval=1)
bpy.app.timers.register(capture, first_interval=4)
