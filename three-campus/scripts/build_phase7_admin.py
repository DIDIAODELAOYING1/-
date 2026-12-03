"""Export the phase 7 photo upgrade without replacing the source Blender assets."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

import bpy

sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_photo_assets import admin, blender_xyz, export, reimport, studio, transform


def main():
    manifest,output,web=(Path(arg).resolve() for arg in sys.argv[sys.argv.index('--')+1:])
    spec=json.loads(manifest.read_text(encoding='utf8'))['models']['admin']
    assert bpy.app.version[:3]==(5,3,0)
    output.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version=0
    scene=bpy.context.scene
    scene.unit_settings.system='METRIC'
    studio(scene)
    model=transform(admin(spec,phase7=True),spec)
    obj=model.object(spec['name'],{'building_id':spec['id'],'height_m':spec['height'],
        'reference':'P0 photos 03–05; architectural exterior only','registration':'original campus ENU'})
    glb=output/'photo-admin-phase7.glb'
    export(glb,[obj])
    mesh_faces=reimport(glb,spec['id'])
    for area in bpy.context.screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.region_3d.view_location=blender_xyz(spec['origin'])
            area.spaces.active.region_3d.view_distance=143
    bpy.ops.wm.save_as_mainfile(filepath=str(output/'photo-admin-phase7.blend'),compress=True)
    shutil.copyfile(glb,web/glb.name)
    report=dict(blender=bpy.app.version_string,building_id=spec['id'],source_photos=['03','04','05'],
                faces_after_reimport=mesh_faces,sha256=hashlib.sha256(glb.read_bytes()).hexdigest())
    (output/'admin-validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('PHASE7_ADMIN',report,flush=True)


if __name__=='__main__':
    main()
