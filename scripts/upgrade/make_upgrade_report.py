# SPDX-License-Identifier: AGPL-3.0-or-later
"""Write upgrade-only provenance, audit map, report and run instructions."""
from pathlib import Path
import json,hashlib,html,math,collections,re
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from shapely.geometry import shape,box,mapping
from shapely.ops import transform,unary_union
from geography import FWD,INV
P=Path(__file__).resolve().parents[2];U=P/'dist/upgrade';D=U/'data';RAW=P/'data/upgrade'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
write=lambda p,o:p.write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding='utf-8')
cfg=read(D/'manifest.json');s=cfg['integration'];checks=read(D/'export-checks.json');fs=read(D/'buildings.geojson')['features'];boundary=unary_union([transform(FWD,shape(f['geometry'])) for f in read(D/'boundary.geojson')['features']]);polys=[transform(FWD,shape(f['geometry'])) for f in fs]
building_layer=next(l for l in cfg['tilesets'] if l['layer']=='buildings')
def current_counts(text):
 # Render the fixed snapshot's report template from its final quality-filtered ledger.
 replacements={'690':str(s['buildings']),'398':str(s['overture_added']),'679':str(s['height_sources']['typology_estimate']),'687':str(s['buildings']-3),'45734':str(s['near_triangles']),'11656':str(building_layer['near_triangles']),'10231':str(building_layer['far_triangles']),'129720':str(checks['max_payload_bytes'])}
 return re.sub(r'(?<!\d)(690|398|679|687|45734|11656|10231|129720)(?!\d)',lambda m:replacements[m[0]],text)
minx,miny,maxx,maxy=boundary.bounds;grid=[]
for ix,x in enumerate(np.arange(math.floor(minx/250)*250,maxx,250)):
 for iy,y in enumerate(np.arange(math.floor(miny/250)*250,maxy,250)):
  g=boundary.intersection(box(x,y,x+250,y+250))
  if g.is_empty or g.area<500:continue
  count=sum(g.covers(v.centroid) for v in polys)
  grid.append({'type':'Feature','geometry':mapping(transform(INV,g)),'properties':{'grid_id':f'{ix+1:02d}-{iy+1:02d}','acquired_building_centroids':count,'campus_area_m2':round(g.area),'note':'Zero counts are not proof of missing buildings'}})
write(D/'coverage-grid.geojson',{'type':'FeatureCollection','features':grid})
issues=[];oldpois=read(D/'building_pois_without_footprints.geojson')['features']
for f in oldpois:
 g=shape(f['geometry']);matches=[b['properties']['feature_id'] for b in fs if shape(b['geometry']).covers(g)];issues.append({'osm_id':f['properties']['osm_id'],'spatial_matches':matches,'status':'no_footprint_match' if not matches else 'spatial_candidate_not_identity_confirmation'})
write(D/'poi-match-checks.json',issues)
sources={'baseline_ledger':'../../data/sources.json','baseline_boundary':'https://www.openstreetmap.org/relation/12384400','overture':{'release':'2026-11-18.0','client':'overturemaps 2.1.1','query_bbox':[113.337,23.152,113.370,23.169],'catalog':'https://stac.overturemaps.org/2026-11-18.0/collections.parquet','public_data':'s3://overturemaps-us-west-2/release/2026-11-18.0/theme=buildings/type=building/','download_command':'python -m overturemaps download -r 2026-11-18.0 --no-stac --bbox=113.337,23.152,113.370,23.169 -f geojson --type=building -o data/upgrade/overture-buildings.geojson','license':'ODbL-1.0','official_licensing':'https://docs.overturemaps.org/guides/buildings/','attribution':'© OpenStreetMap contributors; © Overture Maps Foundation; East Asian Buildings, Qian Shi et al., CC BY 4.0, doi:10.5281/zenodo.8174931','contributing_source_for_398_added':'doi:10.5281/zenodo.8174931','source_geometry_date':'not established by this project; release date is not imagery capture date','acquired_at':'2026-12-02T07:32:25.845942+00:00','height':'All 398 added features lacked usable height/num_floors; estimated 12 m, explicitly flagged','coordinate_system':'WGS84; no GCJ-02 rectification'},'code':read(RAW/'opensource-repositories.json'),'files':[]}
for p in RAW.iterdir():
 if p.is_file():sources['files'].append({'file':'data/upgrade/'+p.name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
sources['overture']['height']=current_counts(sources['overture']['height'])
sources['overture']['contributing_source_for_added']=sources['overture'].pop('contributing_source_for_398_added')
sources['quality_filter']={'excluded_spatial_conflicts':s['spatial_conflict_candidates'],'threshold':.35,'reference_features':'OSM leisure=pitch/track or natural=water','meaning':'candidate withheld for review; not a claim that either input is certainly incorrect'}
write(D/'sources.json',sources)
W,H=1800,1100;sc=min((W-150)/(maxx-minx),(H-250)/(maxy-miny));cx=(minx+maxx)/2;cy=(miny+maxy)/2
im=Image.new('RGB',(W,H),'#f6f9f6');dr=ImageDraw.Draw(im);font=lambda n:ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',n)
def xy(r):return [(round(W/2+(x-cx)*sc),round(150+(H-180)/2-(y-cy)*sc)) for x,y,*_ in r]
def drawpoly(g,fill,outline=None):
 if g.geom_type=='Polygon':
  dr.polygon(xy(g.exterior.coords),fill=fill,outline=outline)
  for r in g.interiors:dr.polygon(xy(r.coords),fill='#e2ebe2')
 elif hasattr(g,'geoms'):
  for p in g.geoms:drawpoly(p,fill,outline)
drawpoly(boundary,'#e2ebe2','#4d8269')
for f in read(D/'water.geojson')['features']:drawpoly(transform(FWD,shape(f['geometry'])),'#9bc6d9')
for f,g in zip(fs,polys):
 added=f['properties']['dataset']=='Overture Maps';drawpoly(g,'#bad5d7' if added else '#ffffff','#4f818a' if added else '#6d8875')
dr.text((60,30),'五山校部 · 新增公开建筑轮廓',font=font(32),fill='#25513d');dr.text((65,85),current_counts('白色：保留292个OSM轮廓 | 蓝灰色：新增398个Overture轮廓 | 非测绘验收图'),font=font(22),fill='#65816e');dr.text((W-100,150),'N ↑',font=font(24),fill='#25513d');dr.text((55,H-40),'© OpenStreetMap contributors / ODbL · Overture Maps · Qian Shi et al., East Asian Buildings / CC BY 4.0',font=font(17),fill='#6e8375');im.save(U/'coverage-map.png')
metrics=[('建筑体块','690','292个OSM + 398个Overture；全部有源对象ID'),('已获轮廓建模完成率','100%','不等于现实建筑覆盖率'),('OSM高度标签','3','未独立测量核验'),('按楼层估算','8','假设3.3m/层，标为估算'),('按类型估算','679','含新增398个通用12m估算；不宣称真实高度'),('校园边界','2.559km² / 3地块','官网2.930km²；面积比87.35%，几何覆盖率未知'),('道路 / 水域 / 绿地','551 / 15 / 30','继续复用原始真实地理要素和模型'),('体育面 / 公共空间','76 / 8','体育面可嵌套；不等于76个独立体育场'),('建筑分区','21个约500m分区','整栋归属一个分区；原始轮廓不裁碎'),('瓦片与LOD','9个分层tileset / 159个GLB','建筑REPLACE父子LOD；其余要素分区流式加载'),('三角形','全细节45734；粗级建筑10231','细级建筑11656；粗级仍保留所有建筑体块'),('单瓦片最大文件','129720字节','约125.3KiB，不把单一完整模型作为网页运行输入'),('导出坐标误差','0.000061m以下','相对于输入轮廓；不表示源数据测绘精度'),('原有文件','437个检查，0个改变','原页面和phase1工程包保留')]
rows=''.join('<tr>'+''.join('<td>'+html.escape(current_counts(t))+'</td>' for t in row)+'</tr>' for row in metrics)
style='body{font:16px/1.9 "Microsoft YaHei",sans-serif;color:#284d3c;background:#f1f6f2;margin:0}main{max-width:1050px;background:white;margin:40px auto;padding:45px 55px}h1{font-size:30px;font-weight:500}h2{font-size:23px;font-weight:500;margin-top:34px}p,li{color:#607a67}a{color:#276e50;text-underline-offset:4px}table{width:100%;border-collapse:collapse;font-size:14px}td,th{text-align:left;border-bottom:1px solid #dae6dd;padding:12px}th{background:#eff5f0}.note{padding:16px 22px;border-left:4px solid #71976d;background:#edf5ed}small{font-size:12px;color:#7e9384}img{width:100%}code{font-size:13px;background:#edf4ee;padding:2px 5px}pre{white-space:pre-wrap;background:#edf4ee;padding:18px;font-size:13px}@media(max-width:700px){main{padding:24px 18px;margin:0}table{font-size:12px}td,th{padding:8px 4px}}'
page=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>开源集成与校园模型升级报告</title><style>{style}</style></head><body><main><a href="index.html">打开升级版校园</a> · <a href="opensource-assessment.html">安装前开源项目评估</a> · <a href="../index.html">原有版本</a><p><small>SC AU 3D CAMPUS · 2026-12-02 · 实际集成结果</small></p><h1>开源集成与三维校园升级报告</h1><div class="note"><strong>已实现map2model离线模块与Cesium3D Tiles的实际集成。</strong><p>建筑由292个增加至690个，完成分区、自动LOD与手机尺寸验证。现有边界和真实建筑总量仍未得到学校GIS资料核实，当前不能宣称现实五山校部100%完整复原。未用虚构建筑填充空白。</p></div><h2>技术选择与实际运行范围</h2><p>复用map2model固定提交97458a08的merge_buildings、BuildingFeature、BuildingLocal及extrude_buildings接口；保留上游源文件和AGPL许可证。没有重做其建筑三角化、内院侧壁或空间判重。原有AEQD/EGM96/ECEF坐标公式复用为无写盘副作用的geography.py，原文件不改。新适配层补充完整来源账本、校园筛选、三维瓦片包围盒与父子LOD。</p><p>仅在隔离Python环境补装httpx、pydantic-settings、overturemaps及所需依赖；没有安装完整map2model网页、OSM2World/Java、Blender或插件。OSM2World的批量GLB和3D Tiles能力经源码确认，未声称在本机执行过；BlenderGIS和Blosm保留为第二阶段选择。继续使用已经验证的CesiumJS1.147.0。</p><h2>数据取得与来源核查</h2><p>使用<a href="https://docs.overturemaps.org/getting-data/overturemaps-py/">Overture官方客户端</a>2.1.1提取2026-11-18.0发布版、范围113.337–113.370°E / 23.152–23.169°N，取得2093条完整记录。开始时STAC目录返回429，后改为同一官方客户端的直接S3查询完成；没有以空结果冒充成功。原始GeoJSON、下载状态、发布版本和文件SHA-256已归档。</p><p>筛选得到677个校园候选；map2model按IoU≥0.55或交集/较小轮廓≥0.8识别279个与OSM重复记录，保留原有OSM版本；余398个加入。10个无效或校园边界归属不明确的候选单独存为<a href="data/review-candidates.geojson">待核查数据</a>，未纳入模型。每个新增对象都有GERS ID及sources列表。</p><p>这398个新增对象的实际来源均为<a href="https://zenodo.org/records/8174931">East Asian Buildings，Qian Shi等，doi:10.5281/zenodo.8174931</a>，源记录标CC BY4.0；经Overture建筑主题分发，主题整体遵循<a href="https://docs.overturemaps.org/guides/buildings/">ODbL</a>。它们是公开影像提取轮廓，可能是屋顶投影，未由本项目逐栋测绘核验。发布版日期不等于影像采集日期。没有对WGS84轮廓执行GCJ逆变换，也没有移动建筑。</p><h2>当前成果与数据完整性</h2><table><thead><tr><th>检查项</th><th>结果</th><th>说明</th></tr></thead><tbody>{rows}</tbody></table><img src="coverage-map.png" alt="保留的OSM轮廓和新增Overture建筑轮廓的空间分布"><h2>高度和地形</h2><p>所有687个没有高度标签的建筑均明确标记height_estimated=true。8个按原OSM楼层换算，679个按类型估算。新增398个对象没有可用height/num_floors，均采用12m的通用估算，绝不把它们标为实测。3个原OSM height标签也没有经过独立实测验证。</p><p>map2model的地基规则为轮廓边缘DEM最低点减1m、屋面为最高点加height_m。这是贴坡地基建模规则，体块总垂直范围可能大于height_m，已写入foundation_rule，不把地形落差宣称为建筑真实高度。地形仍为约30m的公开Skadi高程；EGM96正高通过格网转为WGS84椭球高。米制比例、统一原点和真实相对位置保持一致。</p><h2>分区和LOD检查</h2><p>9个独立图层tileset使用3D Tiles1.1，GLB维持Y向上，瓦片坐标为ENU；根transform转换到WGS84 ECEF。包围盒使用全部顶点计算；验证159个实际导出文件，无越界、无材质缺失。细级建筑保留源轮廓；粗级只对轮廓做1.5m参数的拓扑保持简化，仍保留每个建筑体块。实际最大平面偏差2.067m，计算的三维位移界约{checks['max_computed_lod_displacement_bound_m']:.3f}m；geometricError采用保守12m，细级0m，REPLACE切换。</p><p>桌面SSE4、手机SSE10，手机每主机请求上限4并限制分辨率；手机每图层缓存目标8MiB、溢出4MiB。Cesium根据视锥与屏幕误差调度，空闲时按需渲染。完整campus-integrated.glb仅为离线交换成果，不作为网页单一大模型加载。</p><h2>浏览器运行检查</h2><p>桌面1600×1000和手机390×844仿真均通过。已观察远景-far.glb与近景-near.glb实际切换，验证建筑开关改变tileset可见性、旋转、缩放、垂直俯视和数据弹窗。原有页面仍显示292个建筑并正常运行。截图检查发现分区处理丢失材质，已修复并重新检查所有瓦片材料；不把仅HTTP成功作为画面正确的证据。</p><p>最终浏览器记录见<a href="data/browser-checks.json">browser-checks.json</a>，几何与原文件保护记录见<a href="data/export-checks.json">export-checks.json</a>。本机软件WebGL的首屏Cesium瓦片资源约3MiB量级，不是浏览器总内存，也不代表真实手机硬件帧率。完整模型总量较小，远景可能一次看见大多数分区，这是全校园视图的正常行为。</p><h2>仍待补齐</h2><ul><li>OSM边界比官网面积少约0.371km²，缺少可地理配准的学校红线，无法定位全部面积差。保持三个已获地块，不猜测扩界。</li><li>真实建筑覆盖率不可计算；增加398个有来源轮廓提高了已知覆盖，但不证明现实建筑全部获取。</li><li>10个候选归属/几何待核实；原建筑点OSM node8148205724仍未空间匹配到有效轮廓，继续保留待补充。</li><li>新增轮廓可能有历史时效、影像误检与屋顶偏移；建筑高度仍大量估算。需要学校GIS/建筑名录、实际高度与高精度DEM才能最终验收。</li></ul><h2>来源和许可证</h2><p><a href="data/sources.json">完整来源、发布版、贡献者与原始文件SHA-256</a>。map2model及新离线适配器的AGPL相应源码和LICENSE随工程提供；软件许可证不替代ODbL和CC BY4.0数据义务。Cesium沿用Apache2.0及其第三方声明。没有部署map2model网络服务，没有引入需要令牌的付费底图或摄影测量服务。</p></main></body></html>'''
page=current_counts(page).replace('余377个加入。','不重复的候选又经过场地冲突检查，最终377个加入。另有21个与已绘球场或水域重叠超过35%的候选移入待核查，未渲染。').replace('10个候选归属/几何待核实','31个候选的归属、几何或场地冲突待核实')
(U/'report.html').write_text(page,encoding='utf-8')
readme='''# SC AU 开源集成与3D Tiles升级版

原有文件全部保留。新页面在 `dist/upgrade/index.html`；双击 `start-upgrade.bat` 后访问 http://localhost:8765/upgrade/ 。原版仍在 http://localhost:8765/ 。运行现成网页仅需Python提供静态HTTP服务，不需要安装建模依赖、不需要API Key。

新成果：690个体块（292 OSM + 398 Overture）、21个建筑分区、9个分层3D Tiles集合、159个GLB载荷；远近两级建筑LOD按SSE实际切换。道路、水域、绿地、地形和体育场地继续使用原版数据。完整交换模型为 `dist/upgrade/campus-integrated.glb`，网页不全量加载这个文件。

安装前评估：`dist/upgrade/opensource-assessment.html`；集成和完整性报告：`dist/upgrade/report.html`。模型、GIS、验证记录和来源均在 `dist/upgrade/`。

## 重建

在工程目录使用独立Python环境；没有安装Java、Blender、OSM2World、BlenderGIS或Blosm的必要：

```powershell
python -m venv --system-site-packages .upgrade-venv
.upgrade-venv/Scripts/python.exe -m pip install -r integration-requirements.txt
.upgrade-venv/Scripts/python.exe scripts/upgrade/download_overture.py
.upgrade-venv/Scripts/python.exe scripts/upgrade/build_upgrade.py
.upgrade-venv/Scripts/python.exe scripts/upgrade/validate_upgrade.py
.upgrade-venv/Scripts/python.exe scripts/upgrade/make_upgrade_report.py
```

默认复用归档的Overture与原版OSM/DEM，重建不重复请求数据。Overture固定发布版2026-11-18.0未来可能从在线服务移除；随包归档可继续重建。`data/upgrade/runtime-versions.json`记录本次实际依赖版本。不要直接运行原版build_campus.py来重建新版本；新适配器只写upgrade目录。

## 复用与许可

map2model固定提交97458a08f324417b980c1f31f8592d75be44735d。未修改的后端源文件、LICENSE和README在 `integrations/map2model/`。通过merge_buildings、BuildingFeature、BuildingLocal、extrude_buildings调用真实接口，没有另写三角化或空间判重。新适配器位于 `scripts/upgrade/`，采用AGPL-3.0-or-later并附许可证；原有网页与代码未改标许可证。

Overture官方客户端2.1.1用于下载2093条完整记录，保留GERS ID、sources和属性。校内677个候选中279个与OSM重复，398个补充；10个无效/边界归属不明确候选单独保存。实际补充来源均为Qian Shi等East Asian Buildings（doi:10.5281/zenodo.8174931，CC BY4.0），经Overture建筑主题按ODbL提供。数据日期不代表现状测绘日期。

## 重要范围限制

新690个已获建筑全部建模。3个带OSM高度标签，8个按楼层估算，679个按类型估算；新增398个均为显式12m估算。没有随机建筑。边界仍2.559km²，和官网面积比87.35%，不是几何覆盖率；真实建筑覆盖率未知。新轮廓可能是机器学习屋顶轮廓，未逐栋实测。

WGS84输入，AEQD米制中间坐标，EGM96→椭球高，再经ECEF转统一ENU；glTF的X东/Y上/-Z北。3D Tiles根transform为ENU→ECEF，不重复换轴、不强行做GCJ转换。LOD细级保留真实轮廓，粗级只作为视距简化；完整属性仍在buildings.geojson。

## 已完成核查

437个原有文件哈希未改变；690个源ID唯一，全部旧OSM对象保留；159个瓦片包围盒与材质验证通过；实际导出轮廓误差小于0.02m阈值（仅对输入而言）。桌面/手机尺寸的旋转、缩放、俯视、图层和LOD切换通过，原页面继续运行。浏览器为Edge无头软件WebGL，不是实际手机硬件性能认证。
'''
readme=current_counts(readme).replace('10个无效/边界归属不明确候选单独保存。','31个候选单独保存：10个无效/边界归属不明确，21个与已绘球场/水域重叠超过35%。')
(P/'UPGRADE-README.md').write_text(readme,encoding='utf-8');print('Generated upgrade report, coverage map, source ledger and run guide')
