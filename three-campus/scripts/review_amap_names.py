"""Look up OSM footprint matches in AMap's own coordinate system for local review."""
import argparse
import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from pyproj import Geod
from shapely.geometry import Point, mapping, shape


def api(endpoint, key, **params):
    try:
        with urlopen('https://restapi.amap.com/'+endpoint+'?'+urlencode(params|dict(key=key)),timeout=20) as response:
            result=json.load(response)
    except (URLError, TimeoutError, ValueError) as error:
        raise SystemExit(f'高德请求失败 · {type(error).__name__}') from None
    if result.get('status')!='1':
        raise SystemExit(f'高德请求未通过 · 状态码 {str(result.get("infocode", "unknown"))[:12]}')
    return result


def convert(points,key):
    result=[]
    for page in range(0,len(points),40):
        pairs='|'.join(f'{lon:.6f},{lat:.6f}' for lon,lat in points[page:page+40])
        converted=api('v3/assistant/coordinate/convert',key,locations=pairs,coordsys='gps')['locations']
        result.extend(tuple(map(float,pair.split(','))) for pair in converted.split(';'))
    if len(result)!=len(points):
        raise SystemExit('坐标转换结果数量不符')
    return result


def footprint_gcj(footprint,key):
    polygons=footprint['coordinates'] if footprint['type']=='MultiPolygon' else [footprint['coordinates']]
    converted=iter(convert([point for polygon in polygons for ring in polygon for point in ring],key))
    polygons=[[[next(converted) for _ in ring] for ring in polygon] for polygon in polygons]
    return shape({'type':footprint['type'],'coordinates':polygons if footprint['type']=='MultiPolygon' else polygons[0]})


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('inventory',type=Path,nargs='?')
    parser.add_argument('--id',action='append',default=[])
    parser.add_argument('--keyword',default='华南农业大学')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    key=os.environ.get('AMAP_WEB_SERVICE_KEY') or os.environ.get('AMAP_API_KEY')
    if args.check:
        print(json.dumps({'has_key':bool(key),'api_called':False}))
        return
    if not key:
        parser.exit(2,'缺少 AMAP_WEB_SERVICE_KEY。请申请高德 Web 服务 Key 并设置本机环境变量。\n')
    if not args.id or not args.inventory:
        parser.error('请提供建筑数据库和一个或多个 --id')
    rows={row['building_id']:row for row in json.loads(args.inventory.read_text(encoding='utf8'))}
    if set(args.id)-rows.keys():
        parser.error('建筑 ID 不在数据库中')
    geo=Geod(ellps='WGS84')
    results=[]
    for ident in dict.fromkeys(args.id):
        row=rows[ident]
        point_wgs=row['longitude'],row['latitude']
        center,=convert([point_wgs],key)
        foot=footprint_gcj(row['footprint'],key)
        pois=api('v5/place/around',key,location=','.join(f'{x:.6f}' for x in center),radius=90,
                 keywords=args.keyword,page_size=20).get('pois',[])
        for poi in pois:
            lon,lat=map(float,poi['location'].split(','))
            position=Point(lon,lat)
            name=poi['name']
            known={row['building_name'],*row['alias']}-{''}
            _,_,distance=geo.inv(*center,lon,lat)
            if foot.covers(position) or name in known:
                results.append(dict(building_id=ident,proposed_name=name,amap_poi_id=poi['id'],poi_type=poi.get('type'),
                    gcj02=[lon,lat],building_center_wgs84=point_wgs,building_footprint_gcj02=mapping(foot),
                    building_type=row['building_type'],area_m2=row['footprint_area_m2'],axis_degrees=row['axis_degrees'],
                    within_converted_footprint=foot.covers(position),distance_m=round(distance,1),alias_match=name in known,
                    independent_source=row['name_source'],status='人工核实'))
    print(json.dumps(results,ensure_ascii=True,indent=2))


if __name__=='__main__':
    main()
