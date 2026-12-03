"""Place the six campus features reconciled with the browser annotations."""
import math

import numpy as np
import shapely
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Point, Polygon, box, mapping
from shapely.ops import nearest_points

from prepare_scene import drape
from photo_catalog import SOUTH_GATE_NAME

SPORTS = {
    'huashan': ('华山运动场', '922693988', '922693989', '316797587', 8, 9.2, 'track_deep',
                'https://dongke.scau.edu.cn/2026/0918/c9999a446341/page.htm'),
    'liuyi': ('六一区运动场', '362332929', '969710160', '969710161', 8, 9.2, 'track_red',
              'https://scau.edu.cn/2026/1103/c6a450476/page.htm'),
    'qilinnan': ('启林南运动场', '875393855', '875393856', '875393857', 8, 8.2, 'track_warm',
                 'https://scau.edu.cn/2026/0910/c18014a443706/page.htm'),
}
GATES = 'https://bwc.scau.edu.cn/2026/0828/c786a442337/page.htm'
MEMORIAL = 'https://scau.edu.cn/2025/0220/c18772a399727/page.htm'
SOUTHWEST_NODE = '5808417405'
SOUTHWEST_ROAD = '914308010'


def feature(geometry, props):
    return {'type':'Feature','geometry':mapping(geometry),'properties':props}


def way(geo, ways, key):
    coords=[(v['lon'],v['lat']) for v in ways[key]['geometry']]
    return shapely.orient_polygons(Polygon(np.column_stack(geo.FWD(*np.asarray(coords).T))))


def pitch_surfaces(track, pitch, lanes, width, color, geo, grid, tree):
    rectangle=list(pitch.minimum_rotated_rectangle.exterior.coords)[:4]
    p,q=max(zip(rectangle,rectangle[1:]+rectangle[:1]),key=lambda pair: math.dist(*pair))
    u=(np.array(q)-p)/math.dist(p,q)
    v=np.array([-u[1],u[0]])
    center=np.asarray(pitch.minimum_rotated_rectangle.centroid.coords[0])
    extents=(np.asarray(rectangle)-center) @ np.array([u,v]).T
    a,b=(extents.max(axis=0)-extents.min(axis=0))/2

    def located(geom):
        return affine_transform(geom,(u[0],v[0],u[1],v[1],*center))

    inside=track.buffer(-width,quad_segs=3)
    surfaces=[(color,track.difference(inside),1.12),('track_apron',inside.difference(pitch),1.12)]
    for n in range(lanes+1):
        edge=track.buffer(-n*width/lanes,quad_segs=3).boundary
        surfaces.append(('line',edge.buffer(.045).intersection(track),1.135))
    for n in range(12):
        panel=located(box(-a+2*a*n/12,-b-1,-a+2*a*(n+1)/12,b+1))
        surfaces.append(('turf' if n%2 else 'turf_alt',panel.intersection(pitch),1.17))
    lines=[pitch.buffer(-.6).boundary,
           located(LineString([(0,-b+.6),(0,b-.6)])),Point(*center).buffer(9.15,quad_segs=32).boundary]
    for side in (-1,1):
        for length,wing in ((16.5,20.16),(5.5,9.16)):
            z=side*(a-.6)
            lines.append(located(LineString([(z,-wing),(z-side*length,-wing),(z-side*length,wing),(z,wing)])))
        lines.append(located(Point(side*(a-11.6),0).buffer(.15).boundary))
    surfaces.append(('line',shapely.union_all(lines).buffer(.092).intersection(pitch),1.205))
    goals=[]
    for side in (-1,1):
        for xy in [(side*(a-.6),-3.66),(side*(a-.6),3.66)]:
            p=np.asarray(located(Point(xy)).coords[0])
            xyz=geo.vertices([p],float(geo.height(*p))+1.2)[0].tolist()
            goals.append(xyz)
    return [dict(style=style,**drape(poly,grid,tree,geo,[0,0,0],lift).json())
            for style,poly,lift in surfaces if not poly.is_empty],goals


def prepare(data, specs, geo, offset, nodes, ways, grid, grid_index, canonical):
    """The OSM/hydro points are support for the browser notes, not a survey."""
    def osm_node(key):
        node=nodes[key]
        return np.array(geo.FWD(node['lon'],node['lat']))

    sw=osm_node(SOUTHWEST_NODE)
    road=np.array([geo.FWD(v['lon'],v['lat']) for v in ways[SOUTHWEST_ROAD]['geometry']])
    road_vertex=int(np.argmin(np.linalg.norm(road-sw,axis=1)))
    assert np.linalg.norm(road[road_vertex]-sw)<.01
    assert 0<road_vertex<len(road)-1
    tangent=road[road_vertex+1]-road[road_vertex-1]
    east,north=tangent*np.sign(tangent[1])
    southwest_turn=round(math.degrees(math.atan2(east,north)),2)
    south=(osm_node('5809450716')+osm_node('5809450721'))/2
    lake=way(geo,ways,'205382436')
    # Visual registration of the browser shoreline marker; snap toward the dry side.
    _,shore=nearest_points(Point(-708.4,-267.8),lake.boundary)
    memorial=np.array([shore.x,shore.y+4.4])
    assert not lake.covers(Point(*memorial))
    shoreline=LineString([(-729,-275),(-685.7,-275.3)])
    assert shoreline.distance(Point(*memorial))<8
    placed=(
        ('southwest-gate','西南门',sw,southwest_turn,16,4.17,4.3,GATES,
         f'osm:node:{SOUTHWEST_NODE};osm:way:{SOUTHWEST_ROAD}',
         '按最新截图移至粤汉路穿过校园边界的门禁处。门体横跨道路，轴线根据道路中心线估算。'),
        ('south-gate',SOUTH_GATE_NAME,south,-3,20,7.09,3.9,GATES,'osm:node:5809450716;osm:node:5809450721',
         '用户标注及岳洲路两侧门禁节点；牌坊轴线按两侧门禁与道路方向推定。'),
        ('memorial','农林讲习所门楼',memorial,1,19.7,8.1,6,MEMORIAL,'osm:way:205382436',
         '受用户截图与洪泽湖岸线约束，落在红满堂一侧岸边；校方的“西侧”概述与截图标注有差异，保留点位为近似。'),
    )
    locations,fields,places=[],[],[]
    rows={record['building_id']:record for record in data['buildings']}
    for key,name,xy,turn,w,h,depth,url,anchor,note in placed:
        ident=f'landmark:{key}'
        base=float(geo.height(*xy))+.5
        origin=geo.vertices([xy],base)[0]
        asset=f'photo/placed-{key}.glb'
        specs['placed-'+key]=dict(key=key,id=ident,name=name,width=w,depth=depth,height=h,turn=turn,origin=origin.tolist(),
                                  placement=note)
        # Keep the first-pass local viewer asset in the deliverables and add a world-space copy.
        x,y,z=(origin-offset).tolist()
        places.append(dict(building_id=ident,name=name,label=name,kind='历史地标' if key=='memorial' else '校园出入口',
                           place_type='landmark',featured=True,asset=asset,source_url=url,photo_note=note,
                           coordinates=list(geo.INV(*xy)),height_m=h,height_class='A' if key=='memorial' else 'C',
                           height_source='published' if key=='memorial' else 'reference_estimate',
                           height_confidence='校方公布高度' if key=='memorial' else '照片比例估算',floors=None,
                           footprint_area_m2=w*depth,roof_point=[x,y+h*.48,z],label_point=[x,y+h+6,z],
                           aliases=['正门','茶山牌坊'] if key=='south-gate' else (['农林讲习所'] if key=='memorial' else ['五山站','老南门'])))
        locations.append(feature(Point(*geo.INV(*xy)),dict(site_id=ident,name=name,anchors=anchor,
            confidence='用户截图落位 · 近似',orientation_degrees=turn,source_url=url,asset=asset,notes=note)))

    for key,(name,site_id,track_id,pitch_id,lanes,width,color,url) in SPORTS.items():
        area,track,pitch=[way(geo,ways,k) for k in (site_id,track_id,pitch_id)]
        assert all(p.is_valid for p in (area,track,pitch))
        assert track.buffer(1).covers(pitch) and area.buffer(1).covers(track),name
        center=tuple(pitch.centroid.coords[0])
        xyz=geo.vertices([center],float(geo.height(*center))+1.2)[0]-offset
        ident=f'landmark:{key}'
        asset=f'photo/placed-{key}.glb'
        layers,goals=pitch_surfaces(track,pitch,lanes,width,color,geo,grid,grid_index)
        specs['placed-'+key]=dict(id=ident,name=name,field_meshes=layers,goals=goals,origin=[0,0,0],height=0,turn=0)
        note='场地平面与方向来自 OSM。草纹、线距和球门按资料简化。'
        if key=='huashan':
            note+='地图记载 8 条跑道。'
        else:
            note+='跑道建模道数为估算。'
        places.append(dict(building_id=ident,name=name,label=name,kind='田径场',place_type='sport',featured=True,
                           coordinates=list(geo.INV(*center)),asset=asset,source_url=url,photo_note=note,
                           height_m=0,height_class='D',height_source='not_applicable',height_confidence='场地',
                           floors=None,footprint_area_m2=track.area,roof_point=xyz.tolist(),
                           label_point=(xyz+[0,10,0]).tolist(),aliases=['操场','足球场']))
        for geometry,part,fid in ((track,'跑道',track_id),(pitch,'足球场',pitch_id)):
            shape4326=shapely.transform(geometry,geo.INV,interleaved=False)
            fields.append(feature(shape4326,dict(site_id=ident,name=name,part=part,source_id=f'osm:way:{fid}',
                                                 lanes=lanes if part=='跑道' else None, source_url=url, asset=asset,confidence=note)))
    station=rows['osm:way:360054041']
    tags=canonical[station['building_id']]['properties']['tags']
    assert tags.get('layer')=='-1' and tags.get('subway')=='yes'
    station.update(place_type='underground',label='五山站（地下）',kind='地铁站',
                   photo_note='OSM 标注在地下。地上沙盘隐藏车站体块，保留索引和资料。')
    data['places']=places
    return locations,fields
