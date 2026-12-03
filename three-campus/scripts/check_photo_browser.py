"""Exercise all presets in Microsoft Edge and capture the actual rendered frames."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


RECONSTRUCTION_VIEWS = {
    'history': ('校史馆', '614119155', 1),
    'gym': ('奥冠体育馆', '1492101744', 3),
    'dairy': ('酸奶文化馆', '360207032', 2),
    'qilin': ('荷园饭堂', '205491391', 2),
    'fifth': ('第五教学楼', '957193796', 1),
    'library': ('图书馆总馆', '614119184', 1),
}


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--file',type=Path)
    args=parser.parse_args()
    output=args.output.resolve()
    matches=output/'photos/three'
    matches.mkdir(parents=True,exist_ok=True)
    assets=Path(__file__).resolve().parents[1]/'dist/data'
    source=json.loads((assets/'photo-campus.json').read_text(encoding='utf8'))
    baseline=json.loads((assets/'full-campus.json').read_text(encoding='utf8'))
    old={b['building_id']:b for b in baseline['buildings']}
    current={b['building_id']:b for b in source['buildings']}
    assert current.keys()==old.keys() and len(current)==669
    assert all(current[k]['coordinates']==old[k]['coordinates'] and current[k]['asset']==old[k]['asset'] for k in old)
    files={row[field] for row in current.values() for field in ('replacement','asset') if row.get(field)}
    files.update(m['asset'] for m in source['scene_models'])
    places={place['building_id']:place for place in source.get('places',[])}
    files.update(place['asset'] for place in places.values())
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                   headless=True,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist',
                                       '--disable-background-timer-throttling','--disable-renderer-backgrounding'])
        page=browser.new_page(viewport={'width':1720,'height':1024},offline=bool(args.file))
        errors,failed,http=[],[],{}
        page.on('pageerror',lambda err: errors.append(str(err)))
        page.on('requestfailed',lambda req: failed.append(req.url))
        def record(res):
            if res.status>=400:
                failed.append(res.url)
            path=urlsplit(res.url).path
            if path.endswith('.glb') and '/data/' in path:
                http[path.split('/data/',1)[1]]=res
        page.on('response',record)
        url=(args.file.resolve().as_uri() if args.file else 'http://127.0.0.1:8782/')+'?view=photo'
        page.goto(url,wait_until='domcontentloaded',timeout=45000)
        page.wait_for_function('window.campusPrototype?.inspect().render.triangles > 0 || document.querySelector(\'.loading[role="alert"]\')',
                               timeout=90000)
        assert not page.get_by_role('alert').count(),page.locator('.loading').all_inner_texts()
        state=page.evaluate('window.campusPrototype.inspect()')
        assert set(state['glb'])==set(current)
        registered={place['id']:place for place in state['places']}
        assert len(registered)==6 and registered.keys()==places.keys()
        assert all(place['visible'] and place['asset']==places[key]['asset'] and
                   all(place['bounds'][0][i]<=place['focus'][i]<=place['bounds'][1][i] for i in range(3))
                   for key,place in registered.items()),registered
        assert state['underground']
        updated={row['id']:row for row in state['buildings'] if row['asset'].startswith('photo/')}
        expected={row['building_id'] for row in current.values() if row.get('replacement','').startswith('photo/')}
        assert updated.keys()==expected and all(row['actual_roof_xyz'] is not None for row in updated.values()),updated
        unchanged={row['id']:row for row in state['buildings'] if row['id'] not in updated}
        assert all(row['roof_delta_m'] is not None and abs(row['roof_delta_m'])<.05 for row in unchanged.values())
        assert all(state['visible_layers'][l] for l in ('ground','context_ground','roads','context_roads','water','green',
                                                      'sports','trees','fieldDetail'))
        assert state['tree_instances']==len(source['trees'])>0
        page.get_by_role('button',name='绿地',exact=True).click()
        page.wait_for_function('window.campusPrototype.inspect().visible_layers.trees === false')
        page.get_by_role('button',name='绿地',exact=True).click()
        page.wait_for_function('window.campusPrototype.inspect().visible_layers.trees === true')
        actual={name:hashlib.sha256(res.body()).hexdigest() for name,res in http.items()}
        if not args.file:
            assert actual=={name:sha(assets/name) for name in files},(set(actual)-files,files-set(actual))
            page.screenshot(path=str(output/'完整校园照片版.png'),animations='disabled')
        checked=[]
        for photo in source['photo_views']:
            page.locator('#photo-view').select_option(photo['id'])
            page.wait_for_function('(id) => window.campusPrototype.inspect().photo?.id===id',arg=photo['id'])
            payload=page.evaluate('window.campusPrototype.inspect()')
            frame=payload['photo']['frame']
            assert abs(frame['width']/frame['height']-photo['aspect'])<.008
            assert math.dist(payload['view']['eye'],photo['eye']) < .025,(photo['id'],payload['view'])
            assert math.dist(payload['view']['target'],photo['target']) < .025
            assert payload['view']['fov']==photo['fov'] and payload['photo']['scope']==photo['scope']
            assert page.locator('.photo-controls img').evaluate('(img) => img.complete && img.naturalWidth>0')
            if photo['scope']=='reference':
                assert payload['additional_assets'][f"photo/photo-{photo['key']}.glb"]
            if not args.file:
                canvas=page.locator('canvas').bounding_box()
                page.screenshot(path=str(matches/f"{photo['id']}.png"),
                                clip=dict(x=canvas['x']+frame['x'],y=canvas['y']+frame['y'],width=frame['width'],height=frame['height']),
                                style='.map-controls { visibility: hidden !important }',
                                animations='disabled')
            checked.append({'id':photo['id'],'scope':photo['scope'],'camera':payload['view'],'frame':frame})
        page.get_by_role('button',name='恢复 45° 鸟瞰').click()
        plane=page.locator('canvas').bounding_box()
        x,y=plane['x']+plane['width']*.27,plane['y']+plane['height']*.62
        page.wait_for_function('([x,y]) => document.elementFromPoint(x,y)?.tagName==="CANVAS"',arg=[x,y])
        prior=page.evaluate('window.campusPrototype.inspect().view')
        page.mouse.move(x,y)
        page.mouse.down()
        page.mouse.move(x+111,y-20,steps=6)
        page.mouse.up()
        page.wait_for_function('(yaw) => Math.abs(window.campusPrototype.inspect().view.yaw-yaw) > .04',
                               arg=prior['yaw'])
        page.mouse.wheel(0,-170)
        page.wait_for_function('(meters) => window.campusPrototype.inspect().view.range < meters-5',
                               arg=prior['range'])
        page.get_by_role('button',name='恢复 45° 鸟瞰').click()
        page.wait_for_function('window.campusPrototype.inspect().photo === null')
        page.get_by_role('button', name='正北俯视').click()
        page.wait_for_function('window.campusPrototype.inspect().view.polar < .065')
        if not args.file:
            page.screenshot(path=str(output/'道路连接正北俯视.png'),animations='disabled')
        page.get_by_role('button',name='恢复 45° 鸟瞰').click()
        page.get_by_role('searchbox').fill('行政楼')
        admin='osm:way:614119172'
        page.locator(f'[data-building-id="{admin}"]').click()
        assert '行政楼' in page.get_by_label('建筑详情').inner_text()
        page.wait_for_timeout(400)
        picked=page.evaluate('window.campusPrototype.screenPoint',admin)
        page.mouse.click(picked['x'],picked['y'])
        page.wait_for_function('window.campusPrototype.inspect().selectionMethod === "raycaster"')
        assert page.evaluate('window.campusPrototype.inspect().selected')==admin
        page.get_by_role('searchbox').fill('osm:way:205495150')
        assert '东区操场西看台' in page.locator('.building-list').inner_text()
        revision_checks={}
        if not args.file:
            (output/'revisions').mkdir(exist_ok=True)
        for name,(query,osm_id,zoom) in RECONSTRUCTION_VIEWS.items():
            key=f'osm:way:{osm_id}'
            page.get_by_role('searchbox').fill(query)
            page.locator(f'[data-building-id="{key}"]').click()
            page.wait_for_function('(id) => window.campusPrototype.inspect().selected===id',arg=key)
            assert current[key]['label'] in page.get_by_label('建筑详情').inner_text()
            revision_checks[name]={'id':key,'asset':updated[key]['asset']}
            if not args.file:
                for _ in range(zoom):
                    page.get_by_role('button',name='缩小').click()
                page.screenshot(path=str(output/'revisions'/f'{name}.png'),animations='disabled')
        site_checks=[]
        if not args.file:
            (output/'sites').mkdir(exist_ok=True)
        for key,place in places.items():
            search=page.get_by_role('searchbox')
            search.fill(place['label'])
            row=page.locator(f'[data-building-id="{key}"]')
            row.click()
            page.wait_for_function('(id) => window.campusPrototype.inspect().selected===id',arg=key)
            assert place['label'] in page.get_by_label('建筑详情').inner_text()
            if key=='landmark:south-gate':
                assert place['label']=='华南农业大学南门'
                page.get_by_role('button',name='地图标签 华南农业大学南门',exact=True).wait_for(state='visible')
                search.fill('茶山牌坊')
                row.wait_for(state='visible')
                search.fill(place['label'])
            result=page.evaluate('window.campusPrototype.inspect()')
            assert math.dist(result['view']['target'],place['roof_point'])<.025
            if not args.file:
                page.screenshot(path=str(output/'sites'/f'{key.split(":")[-1]}.png'),animations='disabled')
            site_checks.append({'id':key,'asset':registered[key]['asset'],'placed':True,'found_by_search':True})
        page.get_by_role('button',name='运动场',exact=True).click()
        page.wait_for_function('window.campusPrototype.inspect().visible_layers.fieldDetail === false')
        visible=page.evaluate('window.campusPrototype.inspect().places')
        assert all(not item['visible'] for item in visible if places[item['id']]['place_type']=='sport')
        assert not errors and not failed,(errors,failed)
        if not args.file:
            page.get_by_role('link',name='此前全校版').click()
            page.wait_for_function('window.campusPrototype?.inspect().buildings.length === 669',timeout=60000)
            assert not page.locator('#photo-view').count()
            assert page.evaluate('window.campusPrototype.inspect().glb')['osm:way:614119172']=='admin-building.glb'
        browser.close()
    result=dict(passed=True,offline=bool(args.file),buildings=669,details=updated,photos=checked,asset_sha256=actual,
                supplemental=state['additional_assets'],layers=state['visible_layers'],render=state['render'],
                unchanged_max_registration_error_m=max(abs(row['roof_delta_m']) for row in unchanged.values()),
                name_pick_and_id_search=True,mouse_rotate_and_zoom=True,legacy_verified=not args.file,
                registered_places=registered,site_checks=site_checks,vegetation_toggle=True,tree_instances=state['tree_instances'],
                revision_checks=revision_checks)
    (output/('offline-validation.json' if args.file else 'browser-validation.json')).write_text(
        json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8')
    print('EDGE_PASS',url,669,len(checked),len(actual),flush=True)


if __name__=='__main__':
    main()
