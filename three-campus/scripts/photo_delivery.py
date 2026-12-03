"""Generate a browsable evidence report and bundle the native project assets."""
import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile


VISUAL_CHECKS = {
    '01': '按补充航拍重建西向院落、高主屋顶、两翼山花及较低的卷棚门廊。瓦当纹样和砖面风化仍简化。',
    '02': '五开间、阶梯状绿瓦与石柱相符。原照石雕比模型丰富，外侧花盆与树仅复现构图。',
    '03': '南侧广场轴、绿瓦逐级屋顶、入口廊和黄粉色花树的关系相符。树有逐株位置误差，中央玻璃被简化。',
    '04': '保留行政楼斜视的屋面、主翼和侧翼层次。远处山线、城市高楼和前景树冠密度与原照差异较大。',
    '05': '湖、楼、广场以及密集楼群的关系可辨。航拍俯角和距离仍需校准，外部互通立交和远景未重建。',
    '06': '三层格窗、中央凸出立面和雕像台座都有几何表达。原照两侧棕榈、石栏和碑文尚未逐件重建。',
    '07': '两侧灰色教学楼、橙黄栏板及圆形讲堂已放回原有空间。圆讲堂投影位置、钟塔和台阶仍未完全对应。',
    '08': '主体圆形、上部环窗和外廊拱可对应。原照树景遮蔽更多，穹顶边缘、坡道和景石仍简化。',
    '09': '草场中线、圈线、跑道和西看台长拱可辨。原照机位更低，屋盖曲率与座席大小需要现场资料复核。',
    '10': '中轴拱券、侧屏、栏杆和临水关系可辨。现有周边建筑在试配视角中露出较多，照片里的树幕、水影和石纹仍有差异。',
}


def link(path,title):
    return f'<a href="{escape(quote(path,safe="/:?#=&%"))}">{escape(title)}</a>'


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


def package(output):
    target=output/'华农照片重建-Blender和QGIS.zip'
    with ZipFile(target,'w',compression=ZIP_DEFLATED,compresslevel=6) as bundle:
        for folder,patterns in {'models':('*.blend','*.glb'),'gis':('*.gpkg','*.qgz','*.tif','*.json','*.png','*.kml')}.items():
            for pattern in patterns:
                for path in sorted((output/folder).glob(pattern)):
                    bundle.write(path,path.relative_to(output))
        for name in ('building-index.json','reference-catalog.json','blender.log','blender-validation.json',
                     'browser-validation.json','offline-validation.json','landmark-index.json',
                     'site-update-blender-validation.json','site-update-blender.log','southwest-gate-blender.log',
                     'photo-architecture-blender.log'):
            bundle.write(output/name,name)
    with ZipFile(target) as bundle:
        assert bundle.testzip() is None


def comparison(row):
    n=escape(row['id'])
    photos=[]
    for suffix,label in [('original','原始照片'),('blender','Blender 按照片机位渲染'),('three','Three.js 浏览器实拍')]:
        file=f'photos/{suffix}/{n}.png'
        photos.append(f'<figure><a href="{file}"><img loading="lazy" src="{file}" alt="{label}"></a>'
                      f'<figcaption>{label}</figcaption></figure>')
    fly, target = (', '.join(f'{float(v):.2f}' for v in row[k]) for k in ('eye','target'))
    return (f'<article id="photo-{n}"><h3>{n} · {escape(row["title"])}</h3>'
            f'<p>{escape(row["orientation"])} {escape(row["photo_observations"])}</p>'
            f'<p><strong>{escape(row["confidence"])}</strong>　'
            f'<span class="muted">{escape(row["capture"])} · {row["px"][0]} × {row["px"][1]} px</span></p>'
            f'<div class="frames">{"".join(photos)}</div>'
            f'<p><strong>视觉复核</strong>　{escape(VISUAL_CHECKS[n])}</p>'
            f'<details><summary>相机参数与资产</summary><p>模型 ID <code>{escape(row["building_id"])}</code>。'
            f'Three.js 机位（东、上、南）<code>{fly}</code> 米，目标 <code>{target}</code> 米，垂直视野 {row["fov"]}°。</p>'
            f'<p>原始文件 SHA-256 <code>{escape(row["sha256"])}</code></p></details></article>')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    out=args.output
    audit=load(out/'reference-catalog.json')
    checks=load(out/'browser-validation.json')
    qa=load(out/'gis/qgis-validation.json')
    offline=load(out/'offline-validation.json')
    model=load(out/'blender-validation.json')
    annotations=load(out/'landmark-index.json')
    additional=load(out/'site-update-blender-validation.json')
    imagery=load(out/'gis/sentinel-source.json')
    assert checks['passed'] and offline['passed'] and qa['project_reopened'] and qa['has_imagery'] and qa['has_ndvi']
    assert set(model)==({p['key'] for p in audit['photos']} | {'teaching-annex','teaching-podium'} | set(audit['architecture_revisions']))
    assert checks['revision_checks']==offline['revision_checks']
    assert all((out/'revisions'/f'{key}.png').stat().st_size>1000 for key in checks['revision_checks'])
    assert len(checks['site_checks'])==len(offline['site_checks'])==len(annotations)==len(additional)==6
    gate=next(item for item in annotations if item['building_id']=='landmark:southwest-gate')
    vegetation=audit['vegetation']
    tree_count=sum(vegetation['counts'].values())
    assert tree_count==qa['layers']['vegetation_trees']['count']==sum(vegetation['parcel_counts'])
    gate_asset=additional['placed-southwest-gate']
    assert (sha256((out/'models'/gate_asset['asset']).read_bytes()).hexdigest()
            ==gate_asset['asset_sha256']==checks['asset_sha256'][gate['asset']]),'西南门导出与网页模型不一致'
    for run in (checks,offline):
        view=run['registered_places'][gate['building_id']]
        assert view['visible'] and view['focus']==gate['roof_point'],'西南门定位未同步'
        assert run['vegetation_toggle'] and run['tree_instances']==tree_count
    assert (out/'southwest-gate-blender.log').stat().st_size>0
    for photo in audit['photos']:
        assert all((out/f'photos/{folder}/{photo["id"]}.png').stat().st_size>1000
                   for folder in ('original','blender','three'))
    stages=''.join(comparison(row) for row in audit['photos'])
    sources=''.join(f'<tr><td>{escape(level)}</td><td>{link(url,name)}</td><td>{escape(date)}</td>'
                    f'<td>{escape(taken)}</td><td>{escape(usage)}</td></tr>'
                    for level,name,date,taken,usage,url in audit['sources'])
    links=''.join(f'<tr><td>地块 {row["from_parcel"]} → {row["to_parcel"]}</td><td>{row["route_m"]:.2f} 米</td>'
                  f'<td>{" · ".join(link("https://www.openstreetmap.org/way/"+id,id) for id in row["source_ids"].split(","))}</td></tr>'
                  for row in audit['links'])
    downloads=''.join(f'<tr><td>{escape(name)}</td><td>{link(f"models/photo-{name}.blend","Blender工程")}</td>'
                      f'<td>{link(f"models/photo-{name}.glb","GLB")}</td>'
                      f'<td>{row["reimport_faces"]:,}</td><td>{", ".join(row["reference_photos"])}</td></tr>'
                      for name,row in model.items())
    site_cards=[]
    for item in annotations:
        key=item['building_id'].split(':')[-1]
        file=f'sites/{key}.png'
        asset=f'placed-{key}'
        x,y=item['coordinates']
        revision=''
        if key=='southwest-gate':
            revision=('<p>本次对照第二次截图，将模型从五山站旁移至粤汉路中心线与校园边界相交处，'
                      '向东约 24 米、向北约 19 米。门柱中心和朝向仍需现场复测。'
                      f'{link("https://www.openstreetmap.org/node/5808417405","现用 OSM 门禁点")} · '
                      f'{link("https://www.openstreetmap.org/way/914308010","粤汉路中心线")}</p>'
                      f'<p>{link("southwest-gate-blender.log","本次西南门 Blender 导出日志")}</p>')
        site_cards.append(f'<article id="{escape(key)}"><h3>{escape(item["label"])}</h3>'
                          f'<figure><a href="{file}"><img loading="lazy" src="{file}" alt="{escape(item["label"])}的沙盘定位截图"></a>'
                          '<figcaption>Edge 浏览器实拍 · Three.js 搜索定位视图</figcaption></figure>'
                          f'<p>{escape(item["photo_note"])}<br>近似场景参考点 {x:.6f}° E，{y:.6f}° N</p>'
                          f'{revision}'
                          f'<p>{link(item["source_url"],"核对资料")} · {link(f"models/{asset}.blend","Blender 工程")} · '
                          f'{link(f"models/{asset}.glb","GLB")}</p></article>')
    package(out)
    css="""
    *{box-sizing:border-box} body{margin:0;background:#eff1ea;color:#25362f;font:15px/1.65 "Microsoft YaHei",system-ui,sans-serif}
    main{max-width:1450px;margin:auto;padding:35px clamp(16px,4vw,64px) 70px} header{margin:12px 0 25px}
    h1,h2,h3{line-height:1.2;margin:0 0 14px} h1{font-size:clamp(30px,5vw,56px);letter-spacing:.02em}
    h2{font-size:23px} h3{font-size:19px} p{margin:8px 0 12px} a{color:#285c4c;text-underline-offset:.2em}
    nav,.stats,.frames{display:grid;gap:12px} nav{display:flex;flex-wrap:wrap;margin-top:20px}
    nav a{background:#245746;color:white;padding:8px 15px;border-radius:6px;text-decoration:none}
    .stats{grid-template-columns:repeat(3,1fr);margin:20px 0}.stats p{padding:12px 16px;background:#fff;border-radius:7px}
    .stats strong{display:block;font-size:25px}.muted,figcaption{color:#597064}.frames{grid-template-columns:repeat(3,minmax(0,1fr))}
    section,article{margin:0 0 20px;background:#fafaf7;border:1px solid #d8dfd4;border-radius:9px;padding:18px}
    article{scroll-margin-top:8px}figure{margin:0}img{display:block;width:100%;height:auto;background:#dce4dd;border-radius:4px}
    figcaption{font-size:12px;margin-top:5px}.wide{max-width:1280px;margin-top:12px} table{width:100%;border-collapse:collapse}
    .scroll{overflow:auto} td,th{text-align:left;vertical-align:top;border-bottom:1px solid #e3e8e0;padding:8px 10px}
    th{color:#3e584c}code{overflow-wrap:anywhere;font-family:Consolas,monospace} summary{cursor:pointer;color:#476758;margin-top:9px}
    @media(max-width:760px){.frames{grid-template-columns:1fr}.stats{grid-template-columns:1fr}.stats p{margin:1px 0}}
    """
    counts=audit['layer_counts']
    planting=vegetation['counts']
    descriptions={
        'history':('校史馆 · 5号楼','恢复面西的门廊院落、绿色瓦垄、两翼山花与中间主屋面。','https://scau.edu.cn/2025/0220/c18774a399783/page.htm'),
        'gym':('奥冠体育馆','三馆、二层交通平台和树伞广场采用原有轮廓与设计资料。按公开资料建了 20 组树伞，每组坐标和尺寸为估算。','https://www.archiposition.com/items/9628ce9147'),
        'dairy':('华农酸奶文化馆及小五山宿舍','乙组膳堂补建三段式绿琉璃瓦屋顶、清水砖墙和露台。周围五栋宿舍沿现有轮廓补建红砖窗列与平屋面。','https://scau.edu.cn/2025/1216/c1300a424798/page.htm'),
        'qilin':('荷园饭堂及启林南宿舍','按具名轮廓和周围道路配准启林南的荷园。饭堂补做浅色大屋盖和前沿立柱，邻楼补做阳台和屋顶板组。','https://news.southcn.com/node_54a44f01a2/5fb8ba30b1.shtml'),
        'fifth':('第五教学楼','保留 OSM 组合轮廓和翼楼关系。高窗、白灰竖向构件和楼体高差按实拍比例表达。','https://lib.scau.edu.cn/grgm/list.htm'),
        'library':('图书馆总馆','按主楼四层、信息楼三层和后座五层表达高差。红砖、入口密格窗和宽台阶参照用户全景及馆方外景。官网外景未注明拍摄日期，后立面与楼层分界为近似。','https://lib.scau.edu.cn/grgm/list.htm'),
    }
    revisions=''.join(f'<article id="revision-{key}"><h3>{name}</h3><p>{note} {link(source,"资料出处")}</p>'
                      f'<figure><a href="revisions/{key}.png"><img loading="lazy" src="revisions/{key}.png" alt="{name}"></a>'
                      '<figcaption>Edge 实际运行截图</figcaption></figure></article>'
                      for key,(name,note,source) in descriptions.items())
    result=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>华南农业大学五山校部 · 照片重建报告</title><style>{css}</style>
<main><header><p class="muted">SC AU 3D CAMPUS · 第六阶段 · 校园植被与西南门修订 2026-12-03</p><h1>五山校部照片重建</h1>
<p>用户提供的 10 张实景照片用于恢复建筑轮廓、立面层次与取景。建筑平面使用既有校园数据，网页以 Three.js 加载 Windows 本机 Blender 5.3.0 实际导出的 GLB。</p>
<nav>{link('../五山校园沙盘-照片重建版.html','打开离线沙盘')}{link('#architecture','查看本轮建筑重建')}{link('#southwest-gate','查看西南门位置修订')}{link('#vegetation','查看植被资料')}{link('#marked','查看六处修正')}{link('#photos','查看 10 组对照')}{link('#routes','查看地块连接')}{link('华农照片重建-Blender和QGIS.zip','下载 Blender 和 QGIS 工程')}</nav></header>
<div class="stats"><p><strong>669 条</strong>原始建筑记录保留</p><p><strong>3 + 3</strong>三处地标落位、三处运动场建模</p><p><strong>10 个</strong>可在校园场景切换的照片机位</p></div>
<section><h2>完整校园</h2><p>三个地块的公开边界覆盖 {audit['area_m2']/1e6:.2f} 平方千米，连同道路和周边地形的展示范围约 {audit['extent_area_m2']/1e6:.2f} 平方千米。场景保留 {counts['water']} 个水系、{counts['green']} 个绿地、{counts['sports']} 个体育设施和 {counts['public']} 个公共空间数据项。</p>
<figure class="wide"><a href="完整校园照片版.png"><img src="完整校园照片版.png" alt="已加载全校 Three.js 视图"></a><figcaption>Microsoft Edge 实际运行截图 · 全校鸟瞰</figcaption></figure>
</section>
<section id="architecture"><h2>本轮实拍建筑重建</h2><p>使用补充实拍、校方资料和 OSM 原始轮廓，重新导出 {1+len(audit['architecture_revisions'])} 个建筑与构筑物模型。{link('photo-architecture-blender.log','Blender 批次日志')}</p><div class="frames">{revisions}</div></section>
<section id="vegetation"><h2>校园植被</h2>
<p>沙盘显示 {tree_count:,} 个树木模型，包括 OSM 标注的 {planting.get('mapped_tree',0):,} 个单株点。示意位置包括林地 {planting.get('woodland',0):,} 处、果园 {planting.get('orchard',0):,} 处、公园及花园 {planting.get('garden',0):,} 处、影像补充 {planting.get('imagery_cluster',0):,} 处和行政楼前照片示意花树 {planting.get('photo_plaza_proxy',0):,} 处。</p>
<p>影像采用 2026 年 10 月 7 日、10 米分辨率的 Sentinel-2 红光与近红外波段。影像候选用 NDVI ≥ {vegetation['ndvi_min']:.2f} 和红光反射率 ≤ {vegetation['red_max']:.3f} 筛出，并与校园边界、OSM 草地、建筑、道路、水系、广场与运动场核对。混合像元可能含草地及灌木，模型树高、树冠和示意位置仍需现场核实。本次影像分析来自 Copernicus Sentinel-2。可将下方 KML 导入 Google Earth 对照。</p>
<p>在 Google Earth 中目视对照了主校区东南侧连续树冠、西侧湖岸的带状绿化，以及操场开敞边界。所见影像未核实成像日期。{link('https://earth.google.com/web/@23.1606,113.3532,30a,3300d,35y,0h,0t,0r','Google Earth 校园视图')}</p>
<figure class="wide"><a href="gis/校园植被核验.png"><img loading="lazy" src="gis/校园植被核验.png" alt="QGIS 植被位置复核图"></a><figcaption>QGIS 植被范围和树木模型点</figcaption></figure>
<p>{link('gis/校园植被与西南门.kml','Google Earth 对照 KML')} · {link('gis/sentinel-ndvi.tif','NDVI 与红光波段裁片')} · {link('gis/sentinel-ndvi-source.json','波段出处和处理记录')} · {link('https://www.openstreetmap.org/copyright','© OpenStreetMap contributors')}</p></section>
<section id="marked"><h2>用户标注与运动场补建</h2>
<p>西南门、南门和农林讲习所根据截图落位，场景中的位置或朝向仍需实测。五山地铁站按照原始地下标签修正显示，源记录仍可搜索。</p>
<p>已结合 SRTM 地形、10 米 Sentinel 影像和现有 OSM 跑道及球场要素核对运动场平面。华山查阅 2026 年校方实景，启林南查阅 2026 年校方活动资料。六一区跑道的细节另以学校建设整体提升工程建议书作参考。照片和影像未能核实的看台、照明和附属设施留待补充。</p>
<div class="frames">{"".join(site_cards)}</div><p>{link('landmark-index.json','新增地标数据及模型索引')} · {link('site-update-blender.log','实际 Blender 批次日志')} · {link('site-update-blender-validation.json','新模型重导入数据')}</p>
</section>
<section id="routes"><h2>三个地块之间的道路</h2><p>从存档 OSM 的完整路径提取 {counts['roads_context']:,} 条展示范围内的道路记录及分段。学校边界保留原样，渲染面按独立展示范围延伸。表中是按同一 OSM 节点的连通结果，通行时间和权限以学校公告为准。</p>
<div class="scroll"><table><thead><tr><th>地块</th><th>QGIS 复核路程</th><th>原始 OSM way</th></tr></thead><tbody>{links}</tbody></table></div>
<figure class="wide"><a href="gis/道路连通校核.png"><img loading="lazy" src="gis/道路连通校核.png" alt="QGIS 道路连通校核地图"></a><figcaption>QGIS 工程渲染，高亮线路为三个地块之间的实际道路连通路径。{link('道路连接正北俯视.png','Three.js 正北俯视')}</figcaption></figure>
<p>{link('gis/五山校部.qgz','QGIS 工程')} · {link('gis/五山校部.gpkg','GeoPackage')} · {link('gis/sentinel-campus.tif','Sentinel-2 影像裁片')} · {link('gis/sentinel-source.json','影像元数据')}</p></section>
<h2 id="photos">照片机位与重建对照</h2>
<p>照片与渲染采用同一横纵比例。两种渲染共用一组试配机位、目标和垂直视野。Blender 对照图保留植被修订前的地形与背景。Three.js 截图显示本次调整后的实际可交互场景。原照的光照、天气、材料老化和远景建筑存在差异。</p>
{stages}
<section><h2>模型与运行验证</h2>
<p>Windows 本机 <code>D:\blender.exe</code> 5.3.0 导出模型并重新导入验证。Microsoft Edge 校验 {len(checks['asset_sha256'])} 个 GLB 文件的 SHA-256。{len(checks['details'])} 个照片替换模型的原数据代表点均能击中实际网格。其余原模型的垂直射线最大偏差 {checks['unchanged_max_registration_error_m']:.4f} 米，为模型与同一数据的技术对齐。</p>
<p>本地网页和断网双击版均逐项切换全部 10 个照片视角，并测试名称搜索、ID 查询、点击选中和运动图层切换。QGIS {escape(qa['version'])} 重开工程，核验 669 个唯一建筑 ID。投影继续用 WGS84 / AEQD 建模，地形为 SRTM/EGM96，输出用东、上、南方向的米制场景坐标。</p>
<div class="scroll"><table><thead><tr><th>模型键</th><th>原生工程</th><th>展示模型</th><th>重导入表面</th><th>照片</th></tr></thead><tbody>{downloads}</tbody></table></div>
<p>{link('models/photo-track-field.glb','跑道与球场 GLB')} · {link('building-index.json','城市坐标与模型索引')} · {link('blender.log','Blender 日志')} · {link('blender-validation.json','重导入检查')} · {link('browser-validation.json','网页验证')} · {link('offline-validation.json','离线验证')} · {link('gis/qgis-validation.json','QGIS 核验')}</p></section>
<section><h2>资料覆盖与待核实项</h2>
<ul><li>华南农业大学南门与西南门已分别按用户标注放入全校场景，门柱比例、准确基准点及朝向仍需实测。</li>
<li>校方记录农林讲习所门楼宽 19.7 米、高 8.1 米，校方报道概述为洪泽湖西侧。当前以用户标记的红满堂一侧岸边对齐，保留为待实测点。网页“10”取景已接入全校三维场景。</li>
<li>第四教学楼和相邻建筑已在原平面上补充橙色栏板、廊道及候选圆形讲堂。钟塔基座、讲堂名称和几何体量需更高分辨率平面及独立视角确认。</li>
<li>东区操场采用 OSM 跑道、球场和看台平面。位置和相对朝向有三处地图要素支持。赛道线距、看台构件、钢拱和外侧设施以照片按比例建模，精确座席排数和构件材料仍缺资料。</li>
<li>校史馆和博物馆通过命名点和门牌定位。博物馆校方资料为地上三层，OSM 标注四层；立面采用三层，保留原始 GIS 属性。大部分普通建筑仍采用来源轮廓和既有简化立面。</li>
<li>高度分级 A {audit['height_counts']['A']}、B {audit['height_counts']['B']}、C {audit['height_counts']['C']}、D {audit['height_counts']['D']}。A 为公布或地图直接记载，B 为楼层或原照片辅助推算，C 为临时估算；建筑总数是模型数据覆盖量，尚无实地资产总表可核算校方全量覆盖率。</li>
<li>Sentinel-2 使用 {escape(imagery['acquired_utc'])} 公开影像，像元 10 米，适合核对草场、湖岸与道路走廊。需有许可的亚米级影像或现场测量才能确认门位、屋面的小尺度装饰、看台细部、照片原始相机和被遮挡立面。{link(imagery['stac'],'STAC 记录')}</li></ul></section>
<section><h2>参考资料库</h2><p>P0 使用用户提供的照片原文件和散列；P1 至 P5 依用户给出的优先级使用。网页只嵌入 P0 缩略图，其他照片资料保留出处和观察内容。4、5 号照片保留原水印。</p>
<div class="scroll"><table><thead><tr><th>级别</th><th>来源</th><th>页面发布</th><th>拍摄日期</th><th>核对内容</th></tr></thead><tbody>{sources}</tbody></table></div>
<p>{link('reference-catalog.json','独立照片分析、机位参数与校核数据 JSON')}</p></section>
</main></html>"""
    (out/'第六阶段照片重建报告.html').write_text(result,encoding='utf8')
    print('PHOTO_DELIVERY',out.resolve(),len(stages),len(downloads),flush=True)


if __name__=='__main__':
    main()
