"""Prepare the competition hall outline and height from the designer's published project."""
import argparse
from pathlib import Path
import sys

import numpy as np
import shapely
from shapely.geometry import shape

from prepare_scene import read, write


GYM = 'osm:way:1492101744'
DESIGN = 'https://www.archiposition.com/items/9628ce9147'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    root = args.workspace.resolve()
    phase = root / 'outputs/phase3-blender'
    sys.path[:0] = [str(root / 'work/campus-site/scripts/upgrade'), str(phase / 'scripts')]
    import geography as geo
    from prepare_buildings import cap_topology

    original = next(row for row in read(phase / 'canonical-buildings.geojson')['features']
                    if row['properties']['feature_id'] == GYM)
    reference = original['properties']['blender_rebuild']
    footprint = shapely.transform(shape(original['geometry']), geo.FWD, interleaved=False)
    coords, rings, faces = cap_topology(footprint)
    assert len(rings) == 1 and footprint.is_valid
    dem = geo.height(*np.asarray(coords).T)
    height = 23.7
    base, top = float(dem.min()) - 1, float(dem.max()) + height
    x, y = geo.FWD(*reference['coordinates'])
    result = dict(building_id=GYM, height_m=height, height_class='A', height_source='designer_reported',
                  design_url=DESIGN, base_egm96_m=base, roof_egm96_m=top, footprint=original['geometry'],
                  base=geo.vertices(coords, base).tolist(), roof=geo.vertices(coords, top).tolist(),
                  roof_probe=geo.vertices([(x, y)], top)[0].tolist(), cap_faces=faces,
                  evidence='设计方公布综合体育馆高度，竞赛馆模型采用该数值；按公开实景照片简化立面。',
                  confidence='设计方公布综合馆高 23.7 米，用于本体量；独立测量待核')
    write(args.output, result)
    print('GYM_REFERENCE', len(coords), height)


if __name__ == '__main__':
    main()
