"""Model the reference gym and gates in Blender; gates keep their local model origins."""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector


MATERIALS = {
    'wall': (0.73, 0.67, 0.53), 'roof': (0.82, 0.81, 0.77), 'foot': (0.50, 0.49, 0.44),
    'gold': (0.63, 0.46, 0.28), 'soft_gold': (0.78, 0.63, 0.44), 'gold_shadow': (0.49, 0.35, 0.22),
    'glass': (0.24, 0.37, 0.39), 'frame': (0.74, 0.73, 0.66), 'canopy': (0.89, 0.86, 0.78),
    'stone': (0.75, 0.71, 0.62), 'stone_shadow': (0.52, 0.51, 0.46), 'green_tile': (0.17, 0.33, 0.25),
    'ridge': (0.29, 0.46, 0.32), 'plaque': (0.37, 0.21, 0.14), 'brass': (0.72, 0.48, 0.24),
}


class Model:
    def __init__(self):
        self.vertices, self.faces, self.styles = [], [], []

    def shape(self, points, faces, appearance):
        offset = len(self.vertices)
        self.vertices.extend(points)
        self.faces.extend(tuple(offset + i for i in face) for face in faces)
        self.styles.extend([appearance] * len(faces))

    def prism(self, polygon, low, high, appearance):
        n = len(polygon)
        self.shape([(*xy, z) for z in (low, high) for xy in polygon],
                   [tuple(reversed(range(n))), tuple(range(n, n * 2)),
                    *((i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n))], appearance)

    def box(self, x, y, z, dx, dy, dz, appearance, angle=0):
        ux, uy = math.cos(angle), math.sin(angle)
        polygon = [(x + u * ux - v * uy, y + u * uy + v * ux)
                   for u, v in [(-dx/2, -dy/2), (dx/2, -dy/2), (dx/2, dy/2), (-dx/2, dy/2)]]
        self.prism(polygon, z - dz / 2, z + dz / 2, appearance)

    def roof(self, x, y, z, width, depth, rise):
        # Cross sections follow the lifted eaves and long central ridge visible in the school photos.
        pts, surface = [], []
        for step, inset, lift in [(0, 0, 0), (1, .12, .23), (2, .40, rise * .63), (3, .68, rise)]:
            a = width * (.5 - .20 * inset)
            b = depth * (.5 - .65 * inset)
            pts.extend((x + sx * a, y + sy * b, z + lift) for sx, sy in [(-1,-1),(1,-1),(1,1),(-1,1)])
            if step:
                k = 4 * step
                surface.extend((k + i - 4, k + (i + 1) % 4 - 4, k + (i + 1) % 4, k + i) for i in range(4))
        self.shape(pts, [(3,2,1,0), *surface, (12,13,14,15)], 'green_tile')
        self.box(x, y, z + rise + .06, width * .69, .11, .15, 'ridge')
        for direction in (-1, 1):
            self.box(x, y + direction * depth * .47, z - .09, width, .17, .19, 'ridge')

    def object(self, name, properties):
        keys = list(dict.fromkeys(self.styles))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.faces)
        assert not mesh.validate()
        mesh.update()
        for key in keys:
            mat = bpy.data.materials.new('SCAU detail ' + key)
            value = (*MATERIALS[key], 1)
            mat.diffuse_color = value
            shader = mat.node_tree.nodes['Principled BSDF']
            shader.inputs['Base Color'].default_value = value
            shader.inputs['Roughness'].default_value = .78
            mesh.materials.append(mat)
        for polygon, appearance in zip(mesh.polygons, self.styles, strict=True):
            polygon.material_index = keys.index(appearance)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        for field, value in properties.items():
            obj[field] = value
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        return obj


def gym(spec):
    center = Vector(tuple((max(v[i] for v in spec['base']) + min(v[i] for v in spec['base'])) / 2 for i in range(3)))
    def as_blender(row):
        return (row[0]-center.x, center.z-row[2], row[1]-center.y)
    lower = [as_blender(row) for row in spec['base']]
    upper = [as_blender(row) for row in spec['roof']]
    model = Model()
    n = len(lower)
    model.shape(lower + upper, [tuple(reversed(face)) for face in spec['cap_faces']], 'foot')
    offset = len(model.vertices)
    assert offset == n * 2
    model.faces.extend(tuple(n + i for i in face) for face in spec['cap_faces'])
    model.styles.extend(['roof'] * len(spec['cap_faces']))
    for i, a in enumerate(lower):
        j = (i + 1) % n
        b = lower[j]
        model.faces.append((i, j, j + n, i + n))
        model.styles.append('wall')
        d = math.hypot(b[0]-a[0], b[1]-a[1])
        if d < 4:
            continue
        tx, ty = (b[0]-a[0])/d, (b[1]-a[1])/d
        ox, oy = ty, -tx
        angle = math.atan2(ty, tx)
        roof_z = (upper[i][2]+upper[j][2])/2
        base_z = (a[2]+b[2])/2
        facade_bottom = base_z + 7.2 if oy > .45 else base_z + 5.6
        facade_top = roof_z - .82
        thickness = .25
        model.box((a[0]+b[0])/2 - ox*.13, (a[1]+b[1])/2 - oy*.13, roof_z-.42,
                  d-.06, .55, .72, 'frame', angle)
        count = max(1, int(d / 1.47))
        step = d / count
        for number in range(count):
            u = (number + .5) * step
            fx, fy = a[0]+u*tx, a[1]+u*ty
            band = int((number * 2.2 + i * 2) % 9)
            color = 'soft_gold' if band < 4 else 'gold' if band < 7 else 'gold_shadow'
            model.box(fx + ox*.21, fy + oy*.21, (facade_top+facade_bottom)/2,
                      step*.77, thickness, facade_top-facade_bottom, color, angle + (-.19 if number%2 == 0 else .19))
            if number % 2 == 0:
                z = (base_z+facade_bottom)/2 + .8
                model.box(fx + tx*step*.4 + ox*.13, fy + ty*step*.4 + oy*.13, z,
                          step*1.27, .18, facade_bottom-base_z-2.6, 'glass', angle)
                model.box(fx + ox*.24, fy + oy*.24, z,
                          .12, .28, facade_bottom-base_z-1.9, 'frame', angle)
        if oy > .45 and d > 19:
            for k in range(1, min(5, int(d / 12)) + 1):
                step = d / (min(5, int(d / 12)) + 1)
                wx, wy = a[0]+k*step*tx+ox*1.6, a[1]+k*step*ty+oy*1.6
                model.box(wx, wy, base_z+3.3, .38, .42, 6.6, 'canopy', angle)
                model.box(wx, wy, base_z+6.45, 5.35, 4.14, .30, 'canopy', angle + .15*(-1)**k)
    obj = model.object(spec['building_id'], {key: spec[key] for key in ('building_id', 'height_m', 'height_class',
                                                                        'height_source', 'design_url')})
    obj['appearance_note'] = 'Designer-photo interpretation of the wheat-toned folded facade, glazing and angular entrance canopies.'
    obj.location = (center.x, -center.z, center.y)
    return obj


def south_gate():
    model = Model()
    for z, dim, appearance in [(.15, (22.0, 3.0, .30), 'stone_shadow'),
                               (.38, (21.5, 2.65, .18), 'stone')]:
        model.box(0, 0, z, *dim, appearance)
    pillars = [-9.3,-6.25,-3.2,3.2,6.25,9.3]
    for i, x in enumerate(pillars):
        h = 5.4 if i in (2,3) else 4.35 if i in (1,4) else 3.35
        for z, w, d, dz, color in [(.75,1.43,1.48,.55,'stone_shadow'),(1.13,1.12,1.14,.23,'stone'),
                                     ((h+1.15)/2,.79,.88,h-1.15,'stone'),
                                     (h-.15,1.14,1.2,.25,'stone_shadow'),(h+.03,1.33,1.36,.15,'stone')]:
            model.box(x, 0, z, w, d, dz, color)
    for i, (left, right) in enumerate(zip(pillars[:-1], pillars[1:], strict=True)):
        x, span = (left+right)/2, right-left
        z = 5.4 if i == 2 else 4.29 if i in (1,3) else 3.33
        model.box(x,0,z,span+.42,1.2,.65,'stone')
        model.box(x,-.65,z+.08,span*.71,.10,.36,'plaque')
        model.roof(x,0,z+.36,span+1.45,2.65 if i == 2 else 2.03,.93 if i==2 else .7)
    model.box(0,0,6.82,5.25,1.35,.77,'stone')
    model.roof(0,0,7.24,6.80,2.72,1.30)
    for x in (-10, 10):
        model.box(x,0,.96,1.01,1.50,1.18,'stone')
    return model.object('茶山牌坊门', {'building_id': 'reference:south-gate', 'status': 'photo_reference_unplaced',
                  'reference': 'School description and published photographs; approx. 20 m span; local model coordinates.'})


def southwest_gate_model():
    model = Model()
    model.box(0,0,.075,16.0,4.3,.15,'stone_shadow')
    for direction in (-1,1):
        dx = direction * 4.8
        for dy in (-.7,.7):
            model.box(dx,dy,.26,5.45,1.52,.23,'stone_shadow', direction*.12)
            model.box(dx,dy,1.86,5.12,.55,3.10,'stone', direction*.19*(-1 if dy<0 else 1))
            model.box(dx+direction*2.22,dy,2.24,.66,.65,3.86,'stone')
        model.box(dx,-1.07,2.57,3.9,.055,.48,'plaque', -direction*.19)
        model.box(dx,-1.11,2.32,3.88,.028,.048,'brass', -direction*.19)
    return model


def southwest_gate():
    return southwest_gate_model().object('华南农业大学西南门', {'building_id': 'reference:southwest-gate',
             'status': 'photo_reference_unplaced',
             'reference': 'Opened-book profile and two pairs of stone elevations from campus photo history; dimensions are schematic.'})


def setup_studio(model, image):
    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new('参考模型相机')
    camera = bpy.data.objects.new('参考模型相机', camera_data)
    scene.collection.objects.link(camera)
    target = Vector((0,0,1.8))
    camera.location = (15,-31,17)
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z','Y').to_euler()
    camera_data.type = 'ORTHO'
    camera_data.ortho_scale = 30 if model.name == '茶山牌坊门' else 24
    scene.camera = camera
    scene.render.engine = 'BLENDER_WORKBENCH'
    shade = scene.display.shading
    shade.light = 'STUDIO'
    shade.color_type = 'MATERIAL'
    shade.show_shadows = True
    shade.show_cavity = True
    shade.cavity_type = 'BOTH'
    shade.background_type = 'WORLD'
    scene.world = bpy.data.worlds.new('参考模型背景')
    scene.world.color = (.33,.37,.31)
    scene.render.image_settings.file_format = 'PNG'
    scene.render.resolution_x, scene.render.resolution_y = 1000, 645
    scene.render.resolution_percentage = 100
    scene.render.filepath = str(image)
    bpy.ops.render.render(write_still=True)


def main():
    spec, deliver, web = map(Path, sys.argv[sys.argv.index('--')+1:])
    deliver.mkdir(parents=True, exist_ok=True)
    assert bpy.app.version[:3] == (5,3,0)
    for key in ('competition-hall', 'south-gate', 'southwest-gate'):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.context.scene.unit_settings.system = 'METRIC'
        obj = gym(json.loads(spec.read_text('utf8'))) if key == 'competition-hall' else (
              south_gate() if key == 'south-gate' else southwest_gate())
        assert obj.type == 'MESH' and len(obj.data.polygons) > 40
        assert bpy.ops.wm.save_as_mainfile(filepath=str((deliver / f'{key}.blend').resolve()), compress=True) == {'FINISHED'}
        assert bpy.ops.export_scene.gltf(filepath=str((deliver / f'{key}.glb').resolve()),
                                        export_format='GLB', export_yup=True, export_extras=True,
                                        use_selection=True) == {'FINISHED'}
        if key == 'competition-hall':
            import shutil
            shutil.copy2(deliver / f'{key}.glb', web / 'full' / 'competition-hall-detail.glb')
        else:
            setup_studio(obj, (deliver / f'{key}.png').resolve())
        print('SCAU_LANDMARK_DETAIL', key, len(obj.data.polygons), flush=True)


if __name__ == '__main__':
    main()
