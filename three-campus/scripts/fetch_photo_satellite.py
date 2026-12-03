"""Crop public Sentinel color imagery for the GIS reference, with acquisition metadata."""
from datetime import datetime, UTC
import hashlib
import json
from pathlib import Path
import sys
from urllib.request import urlopen

import rasterio
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds, Window


def main(out):
    bbox=(113.337,23.152,113.370,23.169)
    item_url='https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a/items/S2A_T49QGF_20261007T030148_L2A'
    with urlopen(item_url,timeout=20) as response:
        item=json.load(response)
    src_url=item['assets']['visual']['href']
    dest=out/'sentinel-campus.tif'
    with rasterio.Env(GDAL_HTTP_TIMEOUT='18',GDAL_HTTP_MAX_RETRY='1',GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR'):
        with rasterio.open(src_url) as src:
            request=from_bounds(*transform_bounds('EPSG:4326',src.crs,*bbox),transform=src.transform)
            actual=request.round_offsets().round_lengths().intersection(Window(0,0,src.width,src.height))
            pixels=src.read([1,2,3],window=actual)
            profile=dict(driver='GTiff',width=pixels.shape[2],height=pixels.shape[1],count=3,dtype=pixels.dtype,
                         crs=src.crs,transform=src.window_transform(actual),compress='deflate')
    assert (pixels.max(axis=0)>0).mean()>.98
    with rasterio.open(dest,'w',**profile) as rgb:
        rgb.write(pixels)
        rgb.update_tags(ATTRIBUTION='Contains modified Copernicus Sentinel data (2026)',
                        ITEM=item['id'],ACQUIRED=item['properties']['datetime'])
    metadata=dict(item=item['id'],acquired_utc=item['properties']['datetime'],
                  tile_cloud_percentage=item['properties']['eo:cloud_cover'],
                  attribution='Contains modified Copernicus Sentinel data (2026)',
                  stac=item_url,asset=src_url,source_bbox_wgs84=bbox,resolution_m=10,raster_crs=str(profile['crs']),
                  downloaded_utc=datetime.now(UTC).isoformat(),sha256=hashlib.sha256(dest.read_bytes()).hexdigest())
    (out/'sentinel-source.json').write_text(json.dumps(metadata,indent=2),encoding='utf8')
    print('SENTINEL',metadata,flush=True)


if __name__=='__main__':
    main(Path(sys.argv[1]).resolve())
