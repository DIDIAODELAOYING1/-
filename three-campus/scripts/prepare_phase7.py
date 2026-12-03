"""Build the flat scene and a traceable inventory without changing the phase 6 data."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import shutil
from xml.etree import ElementTree as ET

import geopandas as gpd
import numpy as np
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

from add_campus_detail import facade
from prepare_photo_campus import ROOT, WEB, SITE, OUTPUT as PHASE6, geo, project
from prepare_scene import read, write


OUTPUT=ROOT/'outputs/phase7'
SCAU='华南农业大学'
LABELS=re.compile('教学楼|教学大楼|图书馆|博物馆|宿舍|饭堂|行政楼|实验楼|体育馆|食堂|文化馆|报告厅|档案馆|校史馆|校医院|会议中心')
INCOMPLETE=re.compile(r'未命名|待核|轮廓 \d')
LANDMARKS={'osm:way:614119172','osm:way:614119155','osm:way:205489317','osm:way:205503560',
           'landmark:south-gate','landmark:southwest-gate','landmark:memorial'}
OFFICIAL={
    'osm:way:614119155':('校史馆','https://scau.edu.cn/2025/0220/c18774a399783/page.htm','2025-02-20','学校建筑介绍与外景；照片日期未注明'),
    'osm:way:205503560':('华南农业博物馆','https://scau.edu.cn/2025/0220/c18772a399731/page.htm','2025-02-20','已核对正门近照，含匾额、格栅、红砖及栏杆；成像日期不明'),
    'osm:way:614119184':('图书馆总馆','https://lib.scau.edu.cn/grgm/list.htm',None,'总馆与主楼、信息楼、后座；外景角度参考馆方首页'),
    'osm:way:360207032':('华农酸奶文化馆','https://scau.edu.cn/2025/1216/c1300a424798/page.htm','2025-12-16','外景、屋顶、室内及景观'),
    'osm:way:1492101744':('奥冠体育馆 · 竞赛馆','https://www.archiposition.com/items/9628ce9147','2025-10-17','设计方外景、立面和东北侧航拍'),
    'osm:way:1492101743':('奥冠体育馆 · 游泳馆','https://www.archiposition.com/items/9628ce9147','2025-10-17','设计方项目外景与航拍'),
    'osm:way:1492101745':('奥冠体育馆 · 训练馆','https://www.archiposition.com/items/9628ce9147','2025-10-17','设计方项目外景与航拍'),
}
EXTRA_PHOTOS={
    'osm:way:614119155':('5号楼校史文化展馆', 'https://scau.edu.cn/2026/0609/c18014a436897/page.htm', '2026-06-09', '校方公布含门廊、檐下和室内的线上全景'),
    'osm:way:614119172':('华农校庆影像 · 行政楼', 'https://115.scau.edu.cn/xqtj/list.htm', None, '校庆馆藏中的前广场正面与花海'),
    'osm:way:205489317':('华农校庆影像 · 红满堂', 'https://115.scau.edu.cn/xqtj/list.htm', None, '校庆馆藏中的圆形馆体外观'),
}
ATTACHMENTS = {
    '5f045f9293cfad57178de209ec5cded4':(('osm:way:614119155',),'校史馆斜向航拍','校史馆'),
    '9d9b8e9ffabf008bc8cff7ece4c0f31c':(('osm:way:1492101744','osm:way:1492101746'),'竞赛馆幕墙、台阶与树伞','奥冠体育馆入口'),
    '41a4b60cf07cd7efde908f9b52043bd3':(('osm:way:1492101744','osm:way:1492101743','osm:way:1492101745'),'体育馆三馆航拍及泳馆屋顶','奥冠体育馆航拍'),
    'db10dd00f82adefa3b663cf0216f82fe':(('osm:way:1492101746','osm:way:1492101744'),'连桥、台阶和树伞街道','奥冠体育馆广场'),
    '35d03c3060cc56eb82a5202bc1bd5281':(('osm:way:360207032',),'馆体三段屋顶、南北侧露台及宿舍','酸奶文化馆'),
    'bd43ef6abdfff512466a3281de2aecf9':(('osm:way:205491391','osm:way:957193796'),'荷园饭堂、启林南邻楼及远端第五教学楼','荷园与第五教学楼'),
    'addca8ff7d52b18c7b625b46ee93fbc2':(('osm:way:614119184',),'中部入口、两翼立面与台阶','图书馆总馆入口'),
}


def probable_label(name):
    return bool(name and nontag(name) not in ('',SCAU,'大学','宿舍','教学楼','建筑','体育馆'))


def nontag(value):
    return ''.join(ch for ch in value if ch.isalnum())


def bearing(geometry):
    rect=list(geometry.minimum_rotated_rectangle.exterior.coords)
    line=max(zip(rect,rect[1:]),key=lambda edge: np.linalg.norm(np.subtract(*edge)))
    delta=np.subtract(line[1],line[0])
    return float(np.degrees(np.arctan2(delta[0],delta[1]))%180)


def build():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    scene=read(WEB/'photo-campus.json')
    audit=read(PHASE6/'reference-catalog.json')
    canonical={f['properties']['feature_id']:f for f in read(ROOT/'outputs/phase3-blender/canonical-buildings.geojson')['features']}
    rows={row['building_id']:row for row in scene['buildings']}
    assert canonical.keys()==rows.keys() and len(rows)==669
    footprints=[project(shape(feature['geometry'])) for feature in canonical.values()]
    ids=list(canonical)
    geometry=dict(zip(ids,footprints,strict=True))
    tree=STRtree(footprints)
    overture_matches=defaultdict(list)
    for feature in read(SITE/'data/upgrade/overture-buildings.geojson')['features']:
        props=feature['properties']
        names=props.get('names') or {}
        name=dict(names.get('common') or ()).get('zh') or names.get('primary') or ''
        if not probable_label(name):
            continue
        outline=project(shape(feature['geometry']))
        if outline.is_empty or not outline.is_valid:
            continue
        ranked=[]
        for index in tree.query(outline,predicate='intersects'):
            plot=footprints[index]
            overlap=outline.intersection(plot).area
            similarity=overlap/(plot.area+outline.area-overlap)
            if similarity>=.20:
                ranked.append((similarity,ids[index],plot,overlap))
        ranked.sort(reverse=True,key=lambda item:item[0])
        if not ranked:
            continue
        score,bid,plot,overlap=ranked[0]
        angle=abs((bearing(plot)-bearing(outline)+90)%180-90)
        reliable=(score>=.76 and overlap/plot.area>=.84 and overlap/outline.area>=.84 and
                  plot.centroid.distance(outline.centroid)<=7 and
                  (angle<=15 or score>=.91) and (len(ranked)==1 or score-ranked[1][0]>=.30))
        source_id=str(props.get('id',''))
        overture_matches[bid].append(dict(name=name,source='https://docs.overturemaps.org/guides/buildings/',
            source_id=source_id,overlap_ratio=round(score,3),orientation_difference_degrees=round(angle,2),
            center_distance_m=round(plot.centroid.distance(outline.centroid),2),reliable=reliable))
    candidates=defaultdict(list)
    nodes={element['id']:element for element in read(SITE/'data/raw/osm-features.json')['elements'] if element['type']=='node'}
    for element in ET.parse(SITE/'data/raw/osm-map.osm').getroot().findall('node'):
        if len(element):
            node_id=int(element.get('id'))
            nodes.setdefault(node_id,dict(id=node_id,type='node',lon=float(element.get('lon')),lat=float(element.get('lat')),
                tags={tag.get('k'):tag.get('v') for tag in element.findall('tag')}))
    for element in nodes.values():
        tags=element.get('tags',{})
        name=tags.get('name:zh') or tags.get('name') or ''
        if element['type']!='node' or not LABELS.search(name) or tags.get('shop') or not probable_label(name):
            continue
        coords=element['lon'],element['lat']
        point=Point(*geo.FWD(*coords))
        matches=tree.query(point,predicate='within')
        for i in matches:
            bid=ids[i]
            plot=footprints[i]
            kind=rows[bid]['kind']
            poi_building=tags.get('building')
            compatible=(kind in name or '教学' in name and kind=='教学楼' or
                        bool(poi_building and poi_building not in ('yes','university') and
                             poi_building==(canonical[bid]['properties'].get('tags') or {}).get('building')))
            candidates[bid].append(dict(name=name,source=f"https://www.openstreetmap.org/node/{element['id']}",
                coords=coords,center_distance_m=round(plot.centroid.distance(point),2),edge_distance_m=round(plot.boundary.distance(point),2),
                matching_footprints=len(matches),type_agrees=bool(compatible),poi_type=tags.get('amenity',tags.get('building',''))))
    original_photos=defaultdict(list)
    for photo in audit['photos']:
        original_photos[photo['building_id']].append(dict(title=photo['title'],source='用户提供的原图',
            path='../phase6/'+photo['original'], published=None,captured=None,view=photo['orientation'],confidence=photo['confidence']))
    local_photos=OUTPUT/'用户参考照片'
    local_photos.mkdir(exist_ok=True)
    for stem,(building_ids,view,title) in ATTACHMENTS.items():
        path=local_photos/f'{title}.jpg'
        if not path.exists():
            patterns=Path.home().glob(f'Documents/xwechat_files/*/temp/RWTemp/2026-12/*/{stem}.jpg')
            attachment=next(patterns,None)
            if attachment is None:
                continue
            shutil.copyfile(attachment,path)
        for bid in building_ids:
            original_photos[bid].append(dict(title=title,source='用户提供的参考原图',
                path=path.relative_to(OUTPUT).as_posix(),published=None,captured=None,view=view,confidence='用户标注，结合已知建筑轮廓定位'))
    details=defaultdict(list)
    owners=defaultdict(list)
    inventory=[]
    for bid,row in rows.items():
        if bid=='osm:way:614119172' and (WEB/'photo/photo-admin-phase7.glb').is_file():
            row.update(replacement='photo/photo-admin-phase7.glb',
                       photo_note='P0 照片 03–05 · 重做主屋面瓦垄、中央玻璃门厅与上层玻璃廊。')
        feature=canonical[bid]
        props=feature['properties']
        tags=props.get('tags') or {}
        raw_name=tags.get('name:zh') or tags.get('name') or row.get('name','')
        label=row['label']
        existing=not INCOMPLETE.search(label) and probable_label(label)
        possibilities=candidates[bid]
        good=[p for p in possibilities if p['matching_footprints']==1 and p['type_agrees'] and p['edge_distance_m']>=1.2]
        aligned=overture_matches[bid]
        aligned_names={nontag(candidate['name']) for candidate in aligned if candidate['reliable']}
        official=OFFICIAL.get(bid)
        if official:
            name,source,published,view=official
            confidence='来源已核对 · 校方或设计方资料与既有轮廓'
        elif existing:
            name=label
            source=row.get('source_url')
            confidence='来源已记录 · 原始地图名称' if probable_label(raw_name) else '来源已记录 · 前期模型定位名称'
            published=None
            view=''
        elif len(good)>0 and len({nontag(p['name']) for p in possibilities})==1:
            name,source=good[0]['name'],good[0]['source']
            confidence='地图匹配 · POI 唯一落入轮廓且类别相符'
            published=None
            view=''
        elif len(aligned_names)==1:
            match=next(candidate for candidate in aligned if candidate['reliable'])
            name,source=match['name'],match['source']
            confidence='地图匹配 · Overture 轮廓、面积与朝向一致'
            published=None
            view=''
        else:
            name,source='',None
            confidence='待核实 · 有候选地图名称' if possibilities or aligned else '待核实 · 缺建筑级名称'
            published=None
            view=''
        if name:
            row['label']=name
        aliases=list(dict.fromkeys(alias for alias in [*(row.get('aliases') or []),raw_name,label] if probable_label(alias) and alias!=name and not INCOMPLETE.search(alias)))
        row.update(aliases=aliases,name_confidence=confidence,name_source=source)
        if official and view:
            row['evidence']=[dict(title='建筑资料与照片',url=source,published=published,captured=None,view=view,confidence='校方或设计方发布')]
        if bid in EXTRA_PHOTOS:
            title,url,date,angle=EXTRA_PHOTOS[bid]
            row.setdefault('evidence',[]).append(dict(title=title,url=url,published=date,captured=None,view=angle,confidence='校方发布或收录'))
        photo_evidence=original_photos[bid]+row.get('evidence',[])
        covered=row.get('replacement','').startswith('photo/') and not INCOMPLETE.search(label) and '宿舍 · 轮廓' not in label
        lod='LOD3' if bid in LANDMARKS and covered else 'LOD2' if covered else 'LOD1'
        row['lod']=lod
        if row.get('facade_source') and bid!='osm:way:360054041':
            per_building=defaultdict(list)
            facade(row,geometry[bid],per_building,geo,np.array(scene['offset']))
            for key,values in per_building.items():
                details[key].extend(values)
                owners[key].extend([bid]*(len(values)//7))
        osm_id=bid if bid.startswith('osm:') else None
        azimuth=bearing(geometry[bid])
        inventory.append(dict(building_id=bid,building_name=name,alias=aliases,building_type=row['kind'],
                              longitude=row['coordinates'][0],latitude=row['coordinates'][1],footprint=feature['geometry'],
                              footprint_area_m2=row['footprint_area_m2'],axis_degrees=round(azimuth,2),height=row['height_m'],
                              floors=row.get('floors'),name_source=source,name_confidence=confidence,amap_poi_id=None,
                              osm_id=osm_id,photo_status='有照片依据' if photo_evidence else '待补照片',
                              model_status=lod,model_asset=row.get('replacement') or row.get('asset'),
                              photos=photo_evidence,osm_poi_candidates=possibilities,overture_candidates=aligned))
    scene.update(flat_ground=True,details=dict(details),detail_owners=dict(owners))
    write(WEB/'phase7-campus.json',scene,compact=True)
    write(OUTPUT/'建筑名称数据库.json',inventory,compact=True)
    pending=[{key:row[key] for key in ('building_id','longitude','latitude','name_confidence','osm_poi_candidates','overture_candidates')}
             for row in inventory if not row['building_name']]
    write(OUTPUT/'待核实建筑.json',pending)
    gis=[{key:json.dumps(value,ensure_ascii=False) if isinstance(value,(list,dict)) else value
          for key,value in row.items() if key not in ('footprint','photos','osm_poi_candidates','overture_candidates')}
         for row in inventory]
    frame=gpd.GeoDataFrame(gis,geometry=[shape(row['footprint']) for row in inventory],crs='EPSG:4326')
    frame.to_file(OUTPUT/'建筑名称数据库.gpkg',layer='buildings',driver='GPKG',engine='pyogrio',index=False)
    counts=dict(total=len(inventory),with_name=len(inventory)-len(pending),pending=len(pending),
                name_confidence=dict(Counter(row['name_confidence'] for row in inventory)),
                lod=dict(Counter(row['model_status'] for row in inventory)),photo_assets=sum(bool(row['photos']) for row in inventory))
    write(OUTPUT/'匹配统计.json',counts)
    write(OUTPUT/'建筑照片资料库.json',[dict(building_id=row['building_id'],name=row['building_name'],photos=row['photos'])
         for row in inventory if row['photos']]+[dict(building_id=bid,name=photos[0]['title'],photos=photos)
          for bid,photos in original_photos.items() if bid not in rows])
    write(OUTPUT/'建筑照片检索清单.json',[dict(building_id=row['building_id'],
        query=f"site:scau.edu.cn 华南农业大学 \"{row['building_name']}\" 照片 外景 航拍 after:2024-12-03",
        verified_sources=len(row['photos']),status='仍可补充角度' if row['photos'] else '等待逐张核对')
        for row in inventory if row['building_name']])
    print(counts,flush=True)


if __name__=='__main__':
    build()
