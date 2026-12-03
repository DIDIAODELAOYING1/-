"""Build traceable vegetation symbols from mapped landcover and a Sentinel-2 campus crop."""
from collections import Counter
import json
from xml.etree import ElementTree as ET

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.features import shapes
import shapely
from shapely.geometry import Point, mapping, shape

from prepare_scene import simple_parts


STYLES = {
    'mapped_tree': (8.0, 10.0, .42, 'broadleaf'),
    'woodland': (10.0, 13.5, .46, 'woodland'),
    'orchard': (4.5, 6.5, .39, 'orchard'),
    'garden': (5.5, 8.5, .41, 'broadleaf'),
    'imagery_cluster': (6.5, 10.5, .40, 'broadleaf'),
    'photo_plaza_proxy': (6.0, 7.44, .38, 'broadleaf'),
}
def project(geometry, geo):
    return shapely.transform(geometry, geo.FWD, interleaved=False)


def item(geometry, geo, **properties):
    return {'type':'Feature', 'geometry':mapping(shapely.transform(geometry, geo.INV, interleaved=False)),
            'properties':properties}


def cover(rows, geo):
    return shapely.union_all([project(shape(row['geometry']), geo) for row in rows])


def imagery_cover(path, geo):
    with rasterio.open(path) as dataset:
        ndvi, red = dataset.read([1, 2])
        mask = (ndvi >= .68) & (red <= .075)
        transform = Transformer.from_crs(dataset.crs, geo.local, always_xy=True)
        regions = [shapely.transform(shape(geom), transform.transform, interleaved=False)
                   for geom, _ in shapes(mask.astype('uint8'), mask=mask, transform=dataset.transform)]
    return shapely.union_all([region for region in regions if region.area >= 399])


def layout(data, geo, offset, campus, green, roads, water, sports, public, buildings, nodes, marked, folder):
    photo_trees = [row for row in data['trees'] if row['placement']=='photo_plaza_proxy']
    building_ground = cover([row for row in buildings if row['properties']['feature_id']!='osm:way:360054041'], geo)
    street = shapely.union_all([project(shape(row['geometry']),geo).buffer(row['properties']['width_m']*.5+2.6)
        for row in roads if not row['properties']['tunnel'] or row['properties']['tunnel']=='no'])
    forbidden = shapely.union_all([building_ground.buffer(3.2), water.buffer(2.8), cover(sports,geo).buffer(2.6),
                                    cover(public,geo).buffer(1.5), street,
                                    cover(marked,geo).buffer(10.)])
    available=campus.buffer(-1.5).difference(forbidden)
    image = imagery_cover(folder/'sentinel-ndvi.tif', geo)
    audit = json.loads((folder/'sentinel-ndvi-source.json').read_text(encoding='utf8'))
    green_rows = [(project(shape(row['geometry']),geo), row['properties']) for row in green]
    open_land = shapely.union_all([geom for geom,props in green_rows if props.get('tags',{}).get('landuse')=='grass'
                                   or props.get('tags',{}).get('natural') in ('grassland','heath')])
    rng = np.random.default_rng(221)
    zones, trees, records, positions = [], [], [], []

    def put(point, category, source, url, height, species=None, elevation=None, height_known=False):
        x,y=point.coords[0]
        position=geo.vertices([(x,y)],float(geo.height(x,y))+.09)[0]-offset if elevation is None else elevation
        _,_,ratio,form=STYLES[category]
        trees.append(dict(position=np.round(position,4).tolist(),height=round(height,2),source_id=source,
                          placement=category, crown_m=round(height*ratio*rng.uniform(.86,1.13),2),
                          form=form, tone=round(float(rng.uniform(0,1)),3), **({'species':species} if species else {})))
        positions.append((x,y))
        records.append(item(point,geo,category=category,source_id=source,source_url=url,height_m=round(height,2),
                            height_basis='OSM 标注高度' if height_known else '展示估算',
                            position_basis='OSM 单株点' if category=='mapped_tree' else '示意模型位置',
                            satellite_item=audit['item'] if category in ('imagery_cluster','garden') else ''))

    for node_id,node in sorted(nodes.items()):
        tags=node.get('tags',{})
        if tags.get('natural')!='tree':
            continue
        point=Point(*geo.FWD(node['lon'],node['lat']))
        if campus.covers(point):
            height=geo.num(tags.get('height'))
            put(point,'mapped_tree',f'osm:node:{node_id}',f'https://www.openstreetmap.org/node/{node_id}',
                height or 8.,height_known=bool(height))
    for row in photo_trees:
        x,y,z=np.array(row['position'])+offset
        point=Point(x,-z)
        if available.covers(point) and all(point.distance(Point(p)) > 3. for p in positions):
            put(point,'photo_plaza_proxy',row['source_id'],'https://scau.edu.cn/2025/0225/c18780a399832/page.htm',
                row['height'],row['species'],row['position'])

    def populate(geometry, category, source, url, spacing, stagger=True):
        for part in simple_parts(geometry,'Polygon'):
            if part.area < 100:
                continue
            zones.append(item(part,geo,category=category,source_id=source,source_url=url,area_m2=round(part.area,1),
                              satellite_item=audit['item'] if category in ('imagery_cluster','garden') else ''))
        if geometry.is_empty or geometry.area < 100:
            return
        xmin,ymin,xmax,ymax=geometry.bounds
        lo,hi,_,_=STYLES[category]
        for row,y in enumerate(np.arange(ymin+spacing/2,ymax,spacing*.89 if stagger else spacing)):
            for x in np.arange(xmin+spacing*(.5+.48*(row%2 and stagger)),xmax,spacing):
                jitter=spacing*(.34 if stagger else .11)
                point=Point(np.array([x,y])+rng.uniform(-jitter,jitter,2))
                if not geometry.covers(point):
                    continue
                if positions:
                    delta=np.asarray(positions)-[point.x,point.y]
                    if np.min(np.einsum('ij,ij->i',delta,delta))<(spacing*.61)**2:
                        continue
                put(point,category,source,url,float(rng.uniform(lo,hi)))

    occupied=shapely.GeometryCollection()
    for geom,props in sorted(green_rows,key=lambda row:row[1]['osm_id']):
        tags=props.get('tags',{})
        natural,landuse,leisure=(tags.get(t) for t in ('natural','landuse','leisure'))
        source=f"osm:{props['osm_type']}:{props['osm_id']}"
        interior=geom.buffer(-1.25).intersection(available).difference(occupied)
        if natural=='wood' or landuse=='forest':
            populate(interior,'woodland',source,props['source_url'],15.5)
        elif landuse=='orchard':
            populate(interior,'orchard',source,props['source_url'],11.,False)
        elif leisure in ('garden','park'):
            populate(interior.intersection(image),'garden',source,props['source_url'],15.)
        else:
            continue
        if natural=='wood' or landuse in ('forest','orchard'):
            occupied=occupied.union(geom)
    supplemental=image.intersection(available).difference(open_land.buffer(2)).difference(occupied.buffer(4.))
    populate(supplemental,'imagery_cluster',audit['item'],audit['stac'],20.)
    assert all(available.covers(Point(xy)) for row,xy in zip(trees,positions,strict=True) if row['placement']!='mapped_tree')
    assert len(trees)==len(records) and len(trees)>len(photo_trees)
    data['trees']=trees
    data['counts']['trees']=len(trees)
    data['vegetation_summary']=dict(Counter(t['placement'] for t in trees))
    report=dict(counts=data['vegetation_summary'], zones=len(zones), source=audit,
                ndvi_min=.68, red_max=.075, minimum_image_region_m2=400,
                parcel_counts=[sum(parcel.covers(Point(p)) for p in positions) for parcel in sorted(campus.geoms,key=lambda p:p.centroid.x)])
    return records,zones,report


def earth_overlay(path, zones, gate):
    root=ET.Element('kml',xmlns='http://www.opengis.net/kml/2.2')
    document=ET.SubElement(root,'Document')
    ET.SubElement(document,'name').text='华南农业大学五山校部 · 植被与西南门'
    for key,color in {'woodland':'88548638','orchard':'887c9da6','garden':'8859aa80','imagery_cluster':'8878a968'}.items():
        style=ET.SubElement(document,'Style',id=key)
        ET.SubElement(ET.SubElement(style,'PolyStyle'),'color').text=color
    names=dict(woodland='OSM 林地',orchard='OSM 果园',garden='公园植被',imagery_cluster='Sentinel-2 高植被覆盖候选')
    for feature in zones:
        props=feature['properties']
        mark=ET.SubElement(document,'Placemark')
        ET.SubElement(mark,'name').text=names[props['category']]
        ET.SubElement(mark,'description').text=f"{props['source_id']} | {props['source_url']} | 植被范围用于沙盘示意"
        ET.SubElement(mark,'styleUrl').text='#'+props['category']
        polygon=ET.SubElement(mark,'Polygon')
        for index,ring in enumerate(feature['geometry']['coordinates']):
            boundary=ET.SubElement(polygon,'outerBoundaryIs' if index==0 else 'innerBoundaryIs')
            ET.SubElement(ET.SubElement(boundary,'LinearRing'),'coordinates').text=' '.join(f'{x:.8f},{y:.8f},0' for x,y in ring)
    mark=ET.SubElement(document,'Placemark')
    ET.SubElement(mark,'name').text='西南门 · 用户标注校正'
    ET.SubElement(mark,'description').text=gate['properties']['notes']
    ET.SubElement(ET.SubElement(mark,'Point'),'coordinates').text=','.join(map(str,gate['geometry']['coordinates']))+',0'
    ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)
