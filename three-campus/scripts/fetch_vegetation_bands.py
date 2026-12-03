"""Read only the Sentinel-2 red and near-infrared windows aligned to the existing campus crop."""
import hashlib
import json
from pathlib import Path
import sys
from urllib.request import urlopen

import numpy as np
import rasterio
from rasterio.windows import from_bounds


def main(folder):
    source = json.loads((folder/'sentinel-source.json').read_text(encoding='utf8'))
    with urlopen(source['stac'], timeout=20) as response:
        item = json.load(response)
    with rasterio.open(folder/'sentinel-campus.tif') as visual:
        profile, bounds = visual.profile, visual.bounds
    output = folder/'sentinel-ndvi.tif'
    assets, bands = {}, []
    with rasterio.Env(GDAL_HTTP_TIMEOUT='20', GDAL_HTTP_MAX_RETRY='1', GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR'):
        for name in ('red', 'nir'):
            asset = item['assets'][name]
            band, = asset['raster:bands']
            url = asset['href']
            with rasterio.open(url) as src:
                assert src.crs == profile['crs'] and src.res == (10., 10.)
                window = from_bounds(*bounds, transform=src.transform).round(6).round_lengths()
                assert src.window_transform(window).almost_equals(profile['transform'])
                raw = src.read(1, window=window, masked=True)
            reflectance = raw.astype('float32').filled(np.nan)*band['scale']+band.get('offset', 0)
            bands.append(np.maximum(reflectance, 0))
            assets[name] = {key:band[key] for key in ('scale', 'offset') if key in band} | {'url':url}
    red, nir = bands
    ndvi = np.divide(nir-red, nir+red, out=np.full_like(red, np.nan), where=(nir+red)>.02)
    assert np.isfinite(ndvi).mean() > .98
    with rasterio.open(output, 'w', **(profile | dict(count=2, dtype='float32', nodata=float('nan')))) as dst:
        dst.write(ndvi, 1)
        dst.write(red, 2)
        dst.set_band_description(1, 'NDVI (B08 - B04) / (B08 + B04)')
        dst.set_band_description(2, 'B04 surface reflectance')
        dst.update_tags(ITEM=source['item'], ATTRIBUTION=source['attribution'])
    metadata = {key:source[key] for key in ('item', 'acquired_utc', 'resolution_m', 'source_bbox_wgs84', 'raster_crs', 'stac', 'attribution')}
    metadata.update(assets=assets, sha256=hashlib.sha256(output.read_bytes()).hexdigest())
    (folder/'sentinel-ndvi-source.json').write_text(json.dumps(metadata, indent=2), encoding='utf8')
    print('SENTINEL_NDVI', output, np.nanpercentile(ndvi, [5,25,50,75,95]).round(3), flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
