"""Verify anonymous loading and interaction at any HTTP deploy URL."""
import argparse
from hashlib import sha256
import gzip
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('url')
    parser.add_argument('output',type=Path)
    parser.add_argument('--name',default='公开网站')
    args=parser.parse_args()
    audit=json.loads((args.output/'资源审计.json').read_text(encoding='utf8'))
    root=args.url.rstrip('/')+'/'
    with sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            headless=True,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'])
        context=browser.new_context(viewport={'width':1720,'height':1024})
        page=context.new_page()
        assert not context.cookies()
        errors=[]
        models={}
        def capture(response):
            path=urlsplit(response.url).path
            if response.status>=400:
                errors.append(f'{response.status} {path}')
            if path.endswith('.glb') and '/data/' in path:
                models[path.split('/data/',1)[1]]=response
        page.on('response',capture)
        page.on('pageerror',lambda fault:errors.append(str(fault)))
        page.on('requestfailed',lambda request:errors.append(request.failure or 'request failed'))
        response=page.goto(root,wait_until='domcontentloaded',timeout=60000)
        assert response and response.ok and urlsplit(page.url).hostname==urlsplit(root).hostname, page.url
        page.wait_for_function('window.campusPrototype?.inspect().render.triangles > 0 || document.querySelector(\'.loading[role="alert"]\')',timeout=90000)
        assert not page.get_by_role('alert').count(),page.get_by_role('alert').all_inner_texts()
        state=page.evaluate('window.campusPrototype.inspect()')
        assert len(state['buildings'])==669 and state['underground'] and state['grade']['sports_unmatched_vertices']==0
        assert len(state['places'])==6 and state['tree_instances']==2684
        loaded_state=context.request.get(root+'data/phase7-campus.json.gz')
        assert loaded_state.ok
        payload=loaded_state.body()
        payload=gzip.decompress(payload) if payload[:2]==b'\x1f\x8b' else payload
        source=json.loads(payload)
        assert len(source['buildings'])==669 and source['flat_ground']
        assert len(source['photo_views'])==10 and not any(view.get('thumbnail') for view in source['photo_views'])
        expected={row[f] for row in source['buildings']+source.get('places',[]) for f in ('asset','replacement') if row.get(f)}
        expected.update(row['asset'] for row in source.get('scene_models',[]))
        assert models.keys()==expected, (sorted(expected-models.keys()),sorted(models.keys()-expected))
        hashes={rel:sha256(item.body()).hexdigest() for rel,item in models.items()}
        assert all(hashes[rel]==audit['models'][rel]['sha256'] for rel in expected)
        assert page.get_by_role('link',name='© OpenStreetMap contributors').first.is_visible()
        open_data=context.request.get(root+'data/open-campus-data.zip')
        assert open_data.ok and open_data.body()[:4]==b'PK\x03\x04'
        page.screenshot(path=str(args.output/f'{args.name}-全校鸟瞰.png'),animations='disabled')

        search=page.get_by_role('searchbox')
        search.fill('酸奶文化馆')
        page.locator('[data-building-id="osm:way:360207032"]').click()
        assert '华农酸奶文化馆' in page.get_by_label('建筑详情').inner_text()
        page.screenshot(path=str(args.output/f'{args.name}-建筑查询.png'),animations='disabled')
        page.get_by_role('button',name='改名',exact=True).click()
        page.get_by_label('名称',exact=True).fill('文化馆访客测试')
        page.get_by_role('button',name='保存名称').click()
        assert '文化馆访客测试' in page.get_by_label('建筑详情').inner_text()
        page.get_by_role('button',name='改名',exact=True).click()
        page.get_by_role('button',name='恢复资料名称').click()
        search.fill('华南农业大学南门')
        page.locator('[data-building-id="landmark:south-gate"]').click()
        assert '华南农业大学南门' in page.get_by_label('建筑详情').inner_text()
        search.clear()
        page.locator('#photo-view').select_option('03')
        page.wait_for_function('window.campusPrototype.inspect().photo?.id==="03"')
        assert not page.locator('.photo-controls img').count()
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        page.screenshot(path=str(args.output/f'{args.name}-行政楼.png'),animations='disabled')
        page.get_by_role('button',name='恢复 45° 鸟瞰').click()
        canvas=page.locator('canvas').bounding_box()
        x,y=canvas['x']+canvas['width']*.28,canvas['y']+canvas['height']*.62
        prior=page.evaluate('window.campusPrototype.inspect().view')
        page.mouse.move(x,y)
        page.mouse.down()
        page.mouse.move(x+80,y+35,steps=5)
        page.mouse.up()
        page.wait_for_function('(yaw) => Math.abs(window.campusPrototype.inspect().view.yaw-yaw)>.05',arg=prior['yaw'])
        page.get_by_role('button',name='放大',exact=True).click()
        page.wait_for_function('(range) => window.campusPrototype.inspect().view.range < range-10',arg=prior['range'])
        assert not errors,errors

        alternate_hashes={}
        for rel,model in audit['models'].items():
            if rel in hashes:
                continue
            alternate_model=context.request.get(root+'data/'+rel)
            assert alternate_model.ok,rel
            alternate_hashes[rel]=sha256(alternate_model.body()).hexdigest()
            assert alternate_hashes[rel]==model['sha256'],rel
        browser.close()
    result=dict(anonymous=True,url=root,buildings=len(state['buildings']),assets=len(hashes),models_sha256=hashes,
                alternate_models_sha256=alternate_hashes,
                search=True,name_edit=True,rotation=True,zoom=True,photo_view=True,open_data=True,base_plane=0)
    (args.output/f'{args.name}-浏览器验证.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print('PUBLIC_EDGE_PASS',root,len(hashes),len(alternate_hashes),len(state['buildings']),flush=True)


if __name__=='__main__':
    main()
