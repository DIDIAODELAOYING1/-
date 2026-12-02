# Reused unchanged coordinate/DEM formulas from phase 1; no generation side effects.
from pathlib import Path
import json, gzip, math, struct, re, hashlib, shutil, collections
import numpy as np
import trimesh
from shapely.geometry import Polygon, MultiPolygon, LineString, Point, box, shape, mapping
from shapely.ops import polygonize, unary_union, transform
from shapely import make_valid, segmentize
from pyproj import CRS, Transformer
ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT/"data/raw"
ORIGIN = [113.3532, 23.1606, 0.0]
local = CRS.from_proj4(f'+proj=aeqd +lat_0={ORIGIN[1]} +lon_0={ORIGIN[0]} +datum=WGS84 +units=m')
FWD = Transformer.from_crs(4326, local, always_xy=True).transform
INV = Transformer.from_crs(local, 4326, always_xy=True).transform
ECEF = Transformer.from_crs(4979, 4978, always_xy=True)
O = np.array(ECEF.transform(*ORIGIN))
lon, lat = map(math.radians, ORIGIN[:2])
R = np.array([[-math.sin(lon), math.cos(lon), 0], [-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat)], [math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)]])
dem = np.frombuffer(gzip.open(RAW / 'N23E113.hgt.gz', 'rb').read(), dtype='>i2')
N = int(math.sqrt(dem.size))
dem = dem.reshape(N, N)
gd = (RAW / 'egm96_15.gtx').read_bytes()
lat0, lon0, dy, dx, nr, nc = struct.unpack('>ddddii', gd[:40])
geoid = np.frombuffer(gd[40:], dtype='>f4').reshape(nr, nc)

def bilinear(a, x, y):
    x = np.clip(x, 0, a.shape[1] - 1.000001)
    y = np.clip(y, 0, a.shape[0] - 1.000001)
    i = np.floor(x).astype(int)
    j = np.floor(y).astype(int)
    u = x - i
    v = y - j
    return a[j, i] * (1 - u) * (1 - v) + a[j, i + 1] * u * (1 - v) + a[j + 1, i] * (1 - u) * v + a[j + 1, i + 1] * u * v

def raw_height(x, y):
    lo, la = INV(np.asarray(x), np.asarray(y))
    h = bilinear(dem, (np.asarray(lo) - 113) * (N - 1), (24 - np.asarray(la)) * (N - 1))
    return h

def height(x, y):
    x = np.asarray(x)
    y = np.asarray(y)
    x0 = np.floor(x / 30) * 30
    y0 = np.floor(y / 30) * 30
    u = (x - x0) / 30
    v = (y - y0) / 30
    h00 = raw_height(x0, y0)
    h10 = raw_height(x0 + 30, y0)
    h01 = raw_height(x0, y0 + 30)
    h11 = raw_height(x0 + 30, y0 + 30)
    return np.where(u >= v, h00 * (1 - u) + h10 * (u - v) + h11 * v, h00 * (1 - v) + h11 * u + h01 * (v - u))

def undulation(lo, la):
    return bilinear(geoid, (np.asarray(lo) - lon0) / dx, (np.asarray(la) - lat0) / dy)

def vertices(xy, h):
    xy = np.asarray(xy)
    lo, la = INV(xy[:, 0], xy[:, 1])
    h = np.broadcast_to(h, len(xy))
    xyz = np.array(ECEF.transform(lo, la, h + undulation(lo, la))).T
    enu = (xyz - O) @ R.T
    return enu[:, [0, 2, 1]] * np.array([1, 1, -1])

def polys(g):
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    return [p for c in getattr(g, 'geoms', []) for p in polys(c)]

def num(s):
    try:
        return float(re.search('-?\\d+(?:\\.\\d+)?', str(s)).group())
    except:
        return None

def building_height(t):
    h = num(t.get('height'))
    if h and h > 0:
        return (h, 'osm_height', 'OSM height tag, not independently surveyed')
    l = num(t.get('building:levels'))
    if l and l > 0:
        return (round(l * 3.3, 2), 'levels_estimate', 'OSM building:levels × assumed 3.3 m per floor')
    kind = t.get('building', 'yes')
    est = {'dormitory': 19.8, 'residential': 19.8, 'apartments': 19.8, 'university': 16.5, 'college': 16.5, 'school': 16.5, 'hall': 9.0, 'sports_hall': 12.0, 'stadium': 12.0, 'greenhouse': 4.0, 'shed': 3.0, 'roof': 3.0, 'garage': 3.0}.get(kind, 12.0)
    return (est, 'typology_estimate', 'Unknown height: fixed typology rule; not a measured height')
