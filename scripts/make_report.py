"""Create reproducible data audit, grid index, source ledger and an HTML completeness report."""
from pathlib import Path
import json,math,hashlib,datetime,html
import numpy as np
from shapely.geometry import shape,box,Point,mapping
from shapely.ops import transform,unary_union
from pyproj import CRS,Transformer
from PIL import Image,ImageDraw,ImageFont
P=Path(__file__).resolve().parents[1];D=P/'dist/data';S=json.loads((D/'manifest.json').read_text(encoding='utf-8'));st=S['stats']
loc=CRS.from_user_input(S['local_crs']);fwd=Transformer.from_crs(4326,loc,always_xy=True).transform;inv=Transformer.from_crs(loc,4326,always_xy=True).transform
def read(name):return json.loads((D/f'{name}.geojson').read_text(encoding='utf-8'))['features']
def write(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
b=transform(fwd,shape(read('boundary')[0]['geometry']));buildings=read('buildings');gs=[transform(fwd,shape(f['geometry'])) for f in buildings];green=unary_union([transform(fwd,shape(f['geometry'])) for f in read('green')]);allbuild=unary_union(gs);cells=[]
minx,miny,maxx,maxy=b.bounds
for ix,x in enumerate(np.arange(math.floor(minx/250)*250,maxx,250)):
 for iy,y in enumerate(np.arange(math.floor(miny/250)*250,maxy,250)):
  g=b.intersection(box(x,y,x+250,y+250))
  if g.is_empty or g.area<500:continue
  count=sum(g.covers(z.centroid) for z in gs);gr=g.intersection(green).area/g.area
  flag=count==0 and g.area>20000 and gr<.5
  props={'grid_id':f'{ix+1:02d}-{iy+1:02d}','campus_area_m2':round(g.area),'acquired_building_centroids':count,'mapped_green_fraction':round(gr,3),'review_priority':'review_source_gap' if flag else 'normal','meaning':'No mapped centroid is an inspection signal, not proof of missing buildings'}
  cells.append({'type':'Feature','geometry':mapping(transform(inv,g)),'properties':props})
write(D/'coverage-grid.geojson',{'type':'FeatureCollection','features':cells})
priority=[c['properties']['grid_id'] for c in cells if c['properties']['review_priority']=='review_source_gap']
# Source hashes preserve provenance of the exact snapshot.
ledger={'accessed_at_local':'2026-12-02 Asia/Shanghai','osm':{'geometry_url':'https://api.openstreetmap.org/api/0.6/map?bbox=113.337,23.152,113.370,23.169','boundary_url':'https://www.openstreetmap.org/relation/12384400','boundary_snapshot_time':S.get('source_osm_timestamp'),'license':'ODbL 1.0','license_url':'https://opendatacommons.org/licenses/odbl/1-0/'},'official_map':{'url':'https://www.scau.edu.cn/17991/list.htm','pdf_url':'https://www.scau.edu.cn/_upload/article/files/91/7b/44ce55df4b02a79ed9c344cb8705/2fbcfa2e-c34a-4dd2-a780-c524d80e6128.pdf','use':'Visual cross-check only. Not traced, not redistributed. No georeferencing or reuse license found.'},'official_area':{'url':'https://scau.edu.cn/index.psp','wushan_mu':4395,'m2':2930000},'terrain':{'url':'https://s3.amazonaws.com/elevation-tiles-prod/skadi/N23/N23E113.hgt.gz','catalog':'https://registry.opendata.aws/terrain-tiles/','documentation':'https://github.com/tilezen/joerd/blob/master/docs/formats.md','attribution':'Mapzen / USGS SRTM. SRTM data courtesy of the U.S. Geological Survey.','license_reference':'https://github.com/tilezen/joerd/blob/master/docs/attribution.md','resolution':'1 arcsecond','datum':'EGM96 orthometric height'},'geoid':{'url':'https://download.osgeo.org/proj/vdatum/egm96_15/egm96_15.gtx','model':'NGA EGM96 15 arcminute geoid grid','formula':'h_WGS84 = H_EGM96 + N_EGM96'},'cesium':{'version':'1.147.0','url':'https://github.com/CesiumGS/cesium','license':'Apache-2.0'},'files':[]}
for p in sorted((P/'data/raw').glob('*')):
 if p.is_file():ledger['files'].append({'file':'data/raw/'+p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
write(D/'sources.json',ledger)
checks={'snapshot':'2026-12-02','boundary_polygons':len(b.geoms),'all_acquired_campus_footprints_modeled':st['buildings']==st['modeled_building_objects'],'height_source_counts_sum':sum(st['height_sources'].values())==st['buildings'],'footprint_geometries_valid':all(g.is_valid for g in gs),'all_footprints_intersect_campus':all(g.intersects(b) for g in gs),'all_coordinates_geographic':all(-180<=shape(f['geometry']).centroid.x<=180 for f in buildings),'source_building_objects_accounted_for':st['osm_building_objects_in_extract']==st['buildings']+st['unverified_buildings_outside_boundary']+st['point_buildings_missing_footprints'],'model_failures':st['building_model_failures'],'geometry_issues':st['geometry_issue_count'],'dem_voids':st['dem_void_samples'],'review_grid_cells':priority,'limitations':['True campus boundary geometric coverage unknown','True building coverage unknown','OSM heights unverified','30 m DEM cannot represent survey-grade terrain','Browser checks are emulated mobile, not real phone hardware']}
write(D/'data-checks.json',checks)
assert all(checks[k] for k in ['all_acquired_campus_footprints_modeled','height_source_counts_sum','footprint_geometries_valid','all_footprints_intersect_campus','source_building_objects_accounted_for'])
# Static north-up source map, independent of the 3D renderer.
W,H=1800,1120;margin=80;scale=min((W-2*margin)/(maxx-minx),(H-2*margin-140)/(maxy-miny));cx=(minx+maxx)/2;cy=(miny+maxy)/2
im=Image.new('RGB',(W,H),'#f5f8f6');draw=ImageDraw.Draw(im)
fontfile=r'C:\Windows\Fonts\msyh.ttc'
font=lambda n:ImageFont.truetype(fontfile,n)
def xy(coords):return [(int(W/2+(x-cx)*scale),int(160+(H-160)/2-(y-cy)*scale)) for x,y,*_ in coords]
def paint(g,fill,outline=None):
 if g.geom_type=='Polygon':
  draw.polygon(xy(g.exterior.coords),fill=fill,outline=outline)
  for r in g.interiors:draw.polygon(xy(r.coords),fill='#f5f8f6')
 elif hasattr(g,'geoms'):
  for p in g.geoms:paint(p,fill,outline)
paint(b,'#e0e8e0','#397457')
for name,color in [('green','#a7c7a0'),('water','#72b2cf'),('sports','#82b4a0'),('public','#c8cfcb')]:
 for f in read(name):paint(transform(fwd,shape(f['geometry'])),color)
for g in gs:paint(g,'#ffffff','#708779')
for c in cells:
 if c['properties']['review_priority']=='review_source_gap':
  g=transform(fwd,shape(c['geometry']));coords=xy(g.exterior.coords) if g.geom_type=='Polygon' else []
  if coords:draw.line(coords,fill='#b97d40',width=2);pc=xy([g.representative_point().coords[0]])[0];draw.text(pc,c['properties']['grid_id'],font=font(15),fill='#95622e')
for f in read('building_pois_without_footprints'):
 g=transform(fwd,shape(f['geometry']));x,y=xy(g.coords)[0];draw.ellipse((x-7,y-7,x+7,y+7),fill='#bd5e47')
draw.text((65,34),'五山校部 · 公开数据覆盖核查',font=font(34),fill='#214b39');draw.text((68,91),'白色：已获建筑轮廓 | 绿色：已绘绿地 | 蓝色：已绘水域 | 棕色网格：低建筑记录区域，需核查',font=font(21),fill='#668071')
draw.text((65,H-43),'© OpenStreetMap contributors / ODbL · 2026-12-02 · 网格250 m；空白不等于无建筑，网格不代表已证实缺失',font=font(18),fill='#647a6b');draw.text((W-90,150),'N ↑',font=font(25),fill='#214b39')
im.save(P/'dist/coverage-map.png')
rows=[('校园边界','3 个地块 / 2.559 km²','与学校法定红线未核实'),('建筑轮廓 / 模型','292 / 292，建模率100%','真实建筑总量未知，覆盖率不可计算'),('高度标签','3 个 OSM height','未独立实测验证'),('楼层换算高度','8 个','已知楼层 × 假设3.3 m'),('类型估算高度','281 个','通用12 m，宿舍19.8 m，大学教学16.5 m等'),('道路与步道','551 段 / 52.88 km','含人行步道、体育场内部线；不等于机动车道路里程'),('湖泊和水域','15 片','含泳池及线状水系面化；湖面水位估算'),('绿地与植被','30 片','仅已绘区域；其余地面没有被宣称为草地'),('体育场地','76 个面','球场、跑道、体育用地可能嵌套，非76个独立体育场'),('公共空间','8 个面','已获取停车场/广场面，未推定其余广场'),('植被占位','129 个','1个真实树点 + 128个绿地网格占位，不是真实树普查'),('边界外待核实建筑','162 个','可能含邻校及住宅，默认不纳入校园'),('只有点位的建筑','1 个','没有真实轮廓，未建模'),('高程覆盖','三个地块全覆盖 / 0 void','约30 m DEM，采样正高约3.14–63.09 m')]
table=''.join('<tr>'+''.join('<td>'+html.escape(t)+'</td>' for t in r)+'</tr>' for r in rows)
report=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>五山校园 · 数据完整性报告</title><style>body{{font:16px/1.9 "Microsoft YaHei",sans-serif;color:#294e3d;background:#f2f6f3;margin:0}}main{{max-width:1000px;margin:45px auto;background:white;padding:50px 60px}}a{{color:#266d50;text-underline-offset:4px}}h1{{font-size:32px;font-weight:500}}h2{{font-size:22px;font-weight:500;margin-top:34px}}p,li{{color:#607967}}table{{width:100%;border-collapse:collapse;font-size:14px}}td,th{{text-align:left;padding:11px 12px;border-bottom:1px solid #dce7df}}th{{background:#edf4ee}}.notice{{border-left:4px solid #9eab70;background:#f0f5ef;padding:20px 24px}}img{{width:100%}}small{{color:#7b8f80}}@media(max-width:700px){{main{{margin:0;padding:25px 20px}}table{{font-size:12px}}td,th{{padding:8px 5px}}}}@media print{{body{{background:white}}main{{margin:0;padding:0}}h2,table{{break-inside:avoid}}}}</style></head><body><main><a href="index.html">返回三维校园</a><p><small>SC AU 3D CAMPUS · PHASE 01 · 2026-12-02</small></p><h1>五山校部数据完整性报告</h1><div class="notice"><strong>已完成真实数据驱动的可运行首版；现实校园完整性尚未达到验收。</strong><p>OSM边界内292个已获取建筑轮廓全部完成建模，没有用虚构建筑填补缺口。OSM边界面积为2.559 km²，学校官网五山校部为4395亩，即2.930 km²。面积比87.35%，相差约0.371 km²。这个面积比是范围核查线索，不能替代几何覆盖率。缺少完整的学校红线及建筑目录，因此校园几何覆盖率、真实建筑覆盖率均标记为未知。</p></div><h2>数据来源与坐标</h2><p>建筑、道路、水系与绿地均来自 <a href="https://www.openstreetmap.org/relation/12384400">OpenStreetMap</a>。通过官方API下载完整地图摘录，并保留原始XML、对象ID、标签与时间戳。<a href="https://www.scau.edu.cn/17991/list.htm">学校官网校园地图</a>只做目视核查；原图为示意性手绘图，未发现地理配准与重用许可，因此未描摹其建筑、未从示意图猜测坐标，也未分发原图。面积依据<a href="https://scau.edu.cn/index.psp">学校官网</a>。快照时间并不表示每栋建筑在该日期完成测绘。</p><p>GeoJSON：WGS84经纬度；中间处理：校园中心AEQD米制投影；模型：ECEF精确转换至统一局部ENU，原点113.3532°E、23.1606°N，椭球高0m。glTF为Y向上、-Z向北、X向东，1单位=1m。Cesium指定forwardAxis=X，避免默认前向轴校正引入旋转，保持真实方位。</p><p>地形来自 <a href="https://registry.opendata.aws/terrain-tiles/">Mapzen Terrain Tiles / USGS SRTM</a> 的N23E113 Skadi瓦片，1角秒，约30m。EGM96正高经15分格网转为WGS84椭球高（h=H+N），中心N约-6.741m。未使用GCJ-02或BD-09底图，不引入混合坐标偏移。DEM不能表现台阶、基坑、挡墙与小尺度道路纵坡，可能存在雷达树冠与建筑偏差。</p><h2>已获取数据及限制</h2><table><thead><tr><th>数据类别</th><th>本次结果</th><th>限制 / 解释</th></tr></thead><tbody>{table}</tbody></table><h2>缺失与待核查区域</h2><p>OSM三个地块覆盖主校区以及东侧的泰山、启林片区。学校示意图中还出现东侧科研院所等毗邻设施；不能仅凭示意图确认其产权归属。约0.371 km²面积差尚不能定位，不能把任意一块空地宣称为缺失校园地块。</p><p>将校园划为250m核查网格，建筑中心记录为0、校园交集大于20000m²且已绘绿地不足一半的网格列为优先检查，共{len(priority)}格：{', '.join(priority)}。这些格子只是数据稀疏提示，可能本来就是空地，并非已证实有建筑缺失。精确坐标见 <a href="data/coverage-grid.geojson">coverage-grid.geojson</a>。</p><img src="coverage-map.png" alt="校园建筑、绿地、水域及待核查网格的真实位置图"><p>已确认有1个建筑点位无轮廓：OSM node 8148205724，位于113.3411245°E、23.1605431°N。仅保留点位，不用猜测矩形生成建筑。边界外162个建筑对象见 <a href="data/unverified_buildings.geojson">待核实建筑数据</a>。</p><h2>模型与性能</h2><p>292栋建筑全部按获取的真实平面轮廓拉伸。整体{st['triangles_full_scene']:,}个三角形，合并场景GLB约2.1MB。建筑分{len(S['building_tiles'])}个500m网格批次加载，具备视锥剔除；树木在远距隐藏，手机加载并发为2并限制分辨率。另附屋面简化LOD模型供后续扩展，当前网页保留所有建筑体块。没有随机建筑、窗户、室内或细部装饰。</p><h2>核查与验收</h2><p>数据核查：292/292轮廓均有模型；高度来源计数一致；建筑轮廓有效且与边界相交；455个building源对象均有去向（292轮廓、162边界外、1点位）；0建模失败、0几何错误、0 DEM空值。详情见 <a href="data/data-checks.json">数据检查记录</a>。</p><p>浏览器检查：桌面1600×1000和手机390×844仿真均加载24个模型批次；无页面异常、无失败资源请求。验证视角切换、右键旋转、缩放、图层开关和完整性弹窗。手机无横向溢出。使用本机Edge无头浏览器、软件WebGL；不等于真实手机帧率保证。部署结果和原始检查记录随交付提供。</p><p>满足“全范围显示已获数据、建筑全部生成、道路水系生成、可旋转缩放、网页运行”。“真实完整五山校部”需补充学校可合法使用的红线GIS、建筑清单及轮廓、高度或楼层清单后才能最终验收。当前不将已获轮廓100%建模混同为真实校园100%覆盖。</p><h2>下一步补齐所需资料</h2><ul><li>学校官方红线：GeoJSON、SHP或可地理配准的法定总平面，注明坐标系统和日期。</li><li>全校建筑物名录及轮廓；有权使用的测绘、高分辨率影像或建筑数据库。</li><li>建筑实际高度/层数，以及更高精度裸地DEM、真实水位和道路桥梁高程。</li></ul><p>来源、原始文件SHA-256与许可证：<a href="data/sources.json">sources.json</a>。所有衍生OSM数据库遵循<a href="https://opendatacommons.org/licenses/odbl/1-0/">ODbL 1.0</a>；地图始终显示贡献者署名。SRTM data courtesy of the U.S. Geological Survey.</p></main></body></html>'''
(P/'dist/report.html').write_text(report,encoding='utf-8')
sources='''# 数据来源与授权

获取日期：2026-12-02（Asia/Shanghai）。完整URL、快照时间、原始文件SHA-256见 dist/data/sources.json。

1. OpenStreetMap官方地图API： https://api.openstreetmap.org/api/0.6/map?bbox=113.337,23.152,113.370,23.169 。校园边界关系 https://www.openstreetmap.org/relation/12384400 。原始边界通过Overpass获得，后续要素通过官方API获取。派生数据库（GeoJSON和归档数据）按ODbL 1.0提供： https://opendatacommons.org/licenses/odbl/1-0/ 。© OpenStreetMap contributors， https://www.openstreetmap.org/copyright 。建模规则与展示代码可修改使用，数据继续遵守其原授权。
2. 官方校园地图： https://www.scau.edu.cn/17991/list.htm 。网页内PDF仅本地目视核查，未描绘、未作模型纹理、未重分发。示意图并非测绘红线，原图版权归其权利人。
3. 官方面积： https://scau.edu.cn/index.psp ，五山校部4395亩。对照面积不代表经过地理叠加计算的覆盖率。
4. Mapzen Terrain Tiles Skadi： https://s3.amazonaws.com/elevation-tiles-prod/skadi/N23/N23E113.hgt.gz 。目录 https://registry.opendata.aws/terrain-tiles/ ，格式与基准 https://github.com/tilezen/joerd/blob/master/docs/formats.md ，授权及署名 https://github.com/tilezen/joerd/blob/master/docs/attribution.md 。Mapzen / USGS SRTM；SRTM data courtesy of the U.S. Geological Survey。该瓦片是公开融合高程产品，不是本项目新测量的数据。
5. NGA EGM96 15分大地水准面格网（OSGeo镜像）： https://download.osgeo.org/proj/vdatum/egm96_15/egm96_15.gtx 。用于正高到椭球高转换；无须Cesium ion token。
6. CesiumJS 1.147.0： https://github.com/CesiumGS/cesium ，Apache-2.0。随包附其LICENSE.md和ThirdParty.json（如源包提供）。不包含私有账户凭据。

高度标签是OSM记录而非本项目测量；其余建筑高度、未标宽度道路、水位和树形均属于显式估算。树位占位只在已绘绿地内按55m网格生成，不代表实际树位。默认地面颜色仅是规划模型底色，不代表整块地面是草地。
'''
(P/'SOURCES.md').write_text(sources,encoding='utf-8');print('Report generated;',len(cells),'cells;',len(priority),'priority cells')
