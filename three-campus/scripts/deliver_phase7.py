"""Build the review report from the actual scene, GIS, model, and repository results."""
from argparse import ArgumentParser
from html import escape
import json
from pathlib import Path
import subprocess
from urllib.parse import quote


def main():
    parser=ArgumentParser()
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    folder=args.output
    def read(name):
        return json.loads((folder/name).read_text(encoding='utf8'))
    def link(url,label):
        return f'<a href="{escape(quote(url,safe="/:?#=&%"))}">{escape(label)}</a>'
    def git(*command):
        root=Path(__file__).resolve().parents[2]
        return subprocess.check_output(['git','-C',str(root),*command],encoding='utf8').strip()

    names=read('匹配统计.json')
    edge=read('浏览器验证.json')
    model=read('models/admin-validation.json')
    photos=read('官方照片检索候选.json')
    assert model['sha256']==edge['admin_sha256']
    assert edge['at_zero']+edge['underground_hidden']==names['total']==669
    assert edge['rename_search_alias_persist_restore'] and edge['height_preserved'] and edge['offline_edge']
    branch,commit,remote=git('branch','--show-current'),git('rev-parse','--short','HEAD'),git('remote')
    version=dict(branch=branch,commit=commit,remotes=remote.splitlines(),
                 history=git('log','-3','--oneline').splitlines(),connected=bool(remote))
    (folder/'Git连接状态.json').write_text(json.dumps(version,indent=2,ensure_ascii=False),encoding='utf8')
    keys=[('ground','校园地面'),('context_ground','周边地面'),('green','绿地'),('water','湖泊'),
          ('sports','运动场底图'),('public','广场'),('roads','道路'),('courts','球场划线')]
    grades=''.join(f'<tr><td>{label}</td><td>{edge["grade"]["elevations"][key]:.3f} 米</td></tr>' for key,label in keys)
    maps=''.join(f'<tr><td>{escape(k)}</td><td>{v}</td></tr>' for k,v in names['name_confidence'].items())
    snapshots=[]
    for filename,label in [('统一地面鸟瞰.png','全校统一地面鸟瞰'),('行政楼统一地面近景.png','行政楼近景'),
                           ('行政楼实景机位.png','行政楼照片参考机位'),('网页改名实测.png','建筑名称修改实测')]:
        assert (folder/filename).stat().st_size>15000,filename
        snapshots.append(f'<figure>{link(filename,label)}<img loading="lazy" src="{filename}" alt="{label}"></figure>')
    assets=' · '.join(link(path,label) for path,label in [
        ('建筑名称数据库.gpkg','GeoPackage 数据库'),('建筑名称数据库.json','JSON 数据库'),('待核实建筑.json','待核实建筑'),
        ('建筑照片资料库.json','建筑照片资料库'),('官方照片检索候选.json','校方索引命中'),('建筑照片检索清单.json','建筑照片检索清单')])
    lod=' / '.join(f'{key} {names["lod"].get(key,0)} 栋' for key in ('LOD1','LOD2','LOD3'))
    lo,hi=edge['original_base_range']
    html=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>五山校园沙盘 · 第七阶段报告</title>
<style>
body{{margin:auto;max-width:1180px;padding:36px 22px 70px;background:#eef1e9;color:#24382f;font:16px/1.65 "Microsoft YaHei",sans-serif}}
h1{{font-size:clamp(28px,4vw,50px);line-height:1.12;margin:.3em 0}}h2{{margin:0 0 12px}}p{{margin:.65em 0}}a{{color:#245947}}
article{{background:#fbfbf7;border:1px solid #d9e0d4;border-radius:9px;padding:18px;margin:20px 0}}
figure{{margin:0}}figure img{{display:block;width:100%;margin-top:6px;border-radius:6px}}.grid{{display:grid;grid-template-columns:repeat(2,1fr);gap:15px}}
table{{border-collapse:collapse;width:100%;margin:8px 0}}td,th{{border-bottom:1px solid #dde5d9;padding:5px 8px;text-align:left}}
@media(max-width:740px){{.grid{{grid-template-columns:1fr}}}}
</style>
<header><p>SC AU 3D CAMPUS · 2026-12-03</p><h1>五山校园沙盘 · 第七阶段</h1>
<p>{link('../五山校园沙盘-第七阶段.html','打开可改名的新版离线沙盘')} · {link('../五山校园沙盘-照片重建版.html','查看第六阶段地形版')}</p></header>
<article><h2>统一地面和网页改名</h2><p>旧版地面分为校内和校外两层地形网格，地上建筑底部在旧显示坐标中介于 {lo:.2f} 米与 {hi:.2f} 米。新版把两张承载地面铺在 0 米，以加载后每栋建筑的真实几何底面做整体竖向平移。Edge 复核了 {edge['at_zero']} 栋地上建筑，底部高度误差最大 {edge['max_abs_base_m']:.4f} 米，原有地下车站仍可查询。建筑内各楼层的高度关系、原始 GIS 坐标和 Blender 文件保持可追溯。</p>
<p>改名与建筑 ID 绑定，在当前浏览器刷新后会保留。旧名称与别名依然可搜索，也可以恢复资料名称。已用断网 Edge 验证保存、刷新、原名搜索和恢复。</p>
<table><tr><th>图层</th><th>场景高度</th></tr>{grades}</table>
<p>{link('浏览器验证.json','完整浏览器核验记录')}</p><div class="grid">{''.join(snapshots)}</div></article>
<article><h2>建筑名称匹配</h2><p>{names['total']} 条记录保留原建筑 ID、WGS84 坐标、面积与轮廓。{names['with_name']} 条有可引用名称，{names['pending']} 条待核实。校方资料、原始地图名称与空间匹配结果分级保存。OSM 命名点匹配检查唯一包含、边缘距离和类别。Overture 候选还评估轮廓交并比、面积、中心距离及长轴方向。</p>
<table><tr><th>可信度</th><th>记录</th></tr>{maps}</table>
<p>本机未配置高德 Web 服务 Key，高德实时查询待授权。申请 Web 服务类型的 Key 后，将其设置为本机环境变量 <code>AMAP_WEB_SERVICE_KEY</code>。脚本使用高德官方接口将检索样本与轮廓转换为 GCJ‑02 后对照，继续用 WGS84 保存原始建筑坐标。{link('https://console.amap.com/dev/key/app','高德开放平台控制台')} · {link('https://lbs.amap.com/api/webservice/guide/api-advanced/newpoisearch','高德 POI 接口')}</p>
<p>{assets}</p></article>
<article><h2>照片核对与 Blender</h2><p>{names['photo_assets']} 栋有已挂接的公开或用户照片资料。校方公开索引产生 {len(photos['candidates'])} 条待复核候选。公开页的发布日期和实际拍摄日期独立记录。照片缺失及被遮挡立面继续待补。</p>
<p>行政楼依据用户提供的 03–05 号照片更新主屋面的瓦垄、门厅玻璃细部及上层长廊。由 Windows 本机 Blender {model['blender']} 导出并重新导入，得到 {model['faces_after_reimport']:,} 个面，与离线场景中的 GLB 一致。当前场景建筑分层为 {lod}；校门等独立标志物沿用上一阶段照片模型。</p>
<p>{link('models/photo-admin-phase7.blend','行政楼 Blender 工程')} · {link('models/photo-admin-phase7.glb','行政楼 GLB')} · {link('Blender行政楼运行.log','Blender 实际运行日志')}</p></article>
<article><h2>GitHub 接入状态</h2><p>本地分支 <code>{escape(branch)}</code>，提交 <code>{escape(commit)}</code>。{'已检测到 Git 远程名称。' if remote else '尚无远程仓库配置，需指定 GitHub 仓库地址并在本机完成官方授权。'} 本次提交包含前端、构建脚本与运行文档。</p>
<p>{link('Git连接状态.json','仓库检查记录')} · {link('https://docs.github.com/en/get-started/git-basics/managing-remote-repositories','GitHub 远程仓库文档')} · {link('https://cli.github.com/manual/gh_auth_login','GitHub 本地授权文档')}</p></article></html>'''
    (folder/'第七阶段验收报告.html').write_text(html,encoding='utf8')
    print('PHASE7_REPORT',commit,names['with_name'],names['pending'],flush=True)


if __name__=='__main__':
    main()
