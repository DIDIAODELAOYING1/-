"""Verify the flattened scene, data identity, and persisted rename in offline Edge."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('page',type=Path)
    cli.add_argument('output',type=Path)
    args=cli.parse_args()
    out=args.output.resolve()
    path=args.page.resolve().as_uri()
    source=Path(__file__).resolve().parents[1]/'public/data'
    prior=json.loads((source/'photo-campus.json').read_text(encoding='utf8'))
    fresh=json.loads((source/'phase7-campus.json').read_text(encoding='utf8'))
    assert [(b['building_id'],b['coordinates'],b['height_m']) for b in prior['buildings']]==[
        (b['building_id'],b['coordinates'],b['height_m']) for b in fresh['buildings']]
    main_id='osm:way:614119172'
    demo_id='osm:way:205503549'
    names=['第三教学楼','三教 · 我的自定义名称']

    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            headless=True,args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'])
        page=browser.new_page(viewport={'width':1720,'height':1024},offline=True)
        errors=[]
        page.on('pageerror',lambda err:errors.append(str(err)))
        def load():
            page.goto(path,wait_until='domcontentloaded',timeout=60000)
            page.wait_for_function('window.campusPrototype?.inspect().render.triangles > 0 || document.querySelector(\'.loading[role="alert"]\')',timeout=90000)
            assert not page.get_by_role('alert').count(),page.get_by_role('alert').all_text_contents()
        load()
        state=page.evaluate('window.campusPrototype.inspect()')
        assert len(state['buildings'])==669 and state['underground']
        assert state['grade']['elevations']['ground']==state['grade']['elevations']['context_ground']==0
        assert state['grade']['sports_unmatched_vertices']==0,state['grade']
        above=[row for row in state['buildings'] if row.get('original_base_y') is not None]
        unexpected=[(row['id'],row['base_y']) for row in above if abs(row['base_y'])>=.001]
        assert len(above)==668 and not unexpected,(len(above),unexpected[:30])
        assert all(abs(row['vertical_extent_m']-row['original_extent_m'])<.001 for row in above)
        assert all(row['actual_roof_xyz'] is not None for row in above)
        assert all(abs(item['bounds'][0][1])<.001 for item in state['places'] if item['id'] in ('landmark:south-gate','landmark:southwest-gate','landmark:memorial'))
        assert state['glb'][main_id]=='photo/photo-admin-phase7.glb'
        search=page.get_by_role('searchbox')
        page.screenshot(path=str(out/'统一地面鸟瞰.png'),animations='disabled')
        search.fill('行政楼')
        page.locator(f'[data-building-id="{main_id}"]').click()
        page.get_by_role('button',name='放大',exact=True).click()
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        page.screenshot(path=str(out/'行政楼统一地面近景.png'),animations='disabled')
        page.locator('#photo-view').select_option('03')
        page.wait_for_function('window.campusPrototype.inspect().photo?.id === "03"')
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        page.screenshot(path=str(out/'行政楼实景机位.png'),animations='disabled')
        page.get_by_role('button',name='恢复 45° 鸟瞰').click()
        search.fill(names[0])
        page.locator(f'[data-building-id="{demo_id}"]').click()
        page.get_by_role('button',name='改名',exact=True).click()
        page.get_by_label('名称',exact=True).fill(names[1])
        page.get_by_role('button',name='保存名称').click()
        detail=page.get_by_label('建筑详情')
        assert names[1] in detail.inner_text() and names[0] in detail.inner_text()
        search.fill(names[1])
        page.locator(f'[data-building-id="{demo_id}"]').wait_for(state='visible')
        page.get_by_role('button',name='地图标签 '+names[1],exact=True).wait_for(state='visible')
        page.screenshot(path=str(out/'网页改名实测.png'),animations='disabled')
        load()
        assert names[1] in detail.inner_text()
        search.fill(names[0])
        page.locator(f'[data-building-id="{demo_id}"]').wait_for(state='visible')
        page.get_by_role('button',name='改名',exact=True).click()
        page.get_by_role('button',name='恢复资料名称').click()
        assert names[1] not in detail.inner_text() and names[0] in detail.inner_text()
        assert not errors,errors
        browser.close()
    report=dict(buildings=len(state['buildings']),at_zero=len(above),underground_hidden=1,grade=state['grade'],
                original_base_range=[min(x['original_base_y'] for x in above),max(x['original_base_y'] for x in above)],
                max_abs_base_m=max(abs(x['base_y']) for x in above),height_preserved=True,
                model=state['glb'][main_id],admin_sha256=sha256((source/state['glb'][main_id]).read_bytes()).hexdigest(),
                rename_search_alias_persist_restore=True,offline_edge=True)
    (out/'浏览器验证.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('PHASE7_EDGE_PASS',report,flush=True)


if __name__=='__main__':
    main()
