"""Trace the complete data chain through the real desktop Three.js renderer."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--url', default='http://127.0.0.1:8782/')
    parser.add_argument('--baseline', action='store_true')
    args = parser.parse_args()
    audit = json.loads((args.output / 'data-audit.json').read_text(encoding='utf-8'))
    data_root = Path(__file__).resolve().parents[1] / 'dist/data'
    expected = {row['url']: row['sha256'] for row in audit['native_glbs']}
    manifest = json.loads((data_root / 'full-campus.json').read_text(encoding='utf-8'))
    expected.update({record['replacement']: sha(data_root / record['replacement'])
                     for record in manifest['buildings'] if record.get('replacement')})
    expected_ids = {row['building_id'] for row in manifest['buildings']}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist',
                                  '--disable-background-timer-throttling', '--disable-renderer-backgrounding'])
        page = browser.new_page(viewport={'width': 1600, 'height': 1000})
        http, page_errors, failed = {}, [], []
        page.on('pageerror', lambda error: page_errors.append(str(error)))
        def record(response):
            pathname = urlsplit(response.url).path
            if pathname.endswith('.glb'):
                http[pathname.split('/data/', 1)[1]] = response
            if response.status >= 400:
                failed.append(response.url)
        page.on('response', record)
        page.goto(args.url, wait_until='domcontentloaded')
        page.wait_for_function("""window.campusPrototype?.inspect()?.render.triangles > 0 ||
                                  document.querySelector('.loading[role="alert"]')""", timeout=90000)
        assert not page.locator('.loading[role="alert"]').count(), page.locator('.loading').all_inner_texts()
        state = page.evaluate('window.campusPrototype.inspect()')
        assert len(state['buildings']) == len(state['glb']) == 669
        assert {row['id'] for row in state['buildings']} == expected_ids
        unmatched = [row for row in state['buildings'] if row['roof_delta_m'] is None or abs(row['roof_delta_m']) > .05]
        assert not unmatched, unmatched[:12]
        assert set(http) == set(expected), (sorted(http), sorted(expected))
        actual = {name: hashlib.sha256(res.body()).hexdigest() for name, res in http.items()}
        assert actual == expected
        assert all(state['visible_layers'][layer] for layer in ('ground','roads','water','green','sports','trees'))
        page.wait_for_timeout(550)
        page.screenshot(path=str(args.output / ('全校底板.png' if args.baseline else '完整校园鸟瞰.png')))
        results = {'passed': True, 'verified_buildings': len(state['buildings']),
                   'building_roof_max_numeric_delta_m': max(abs(row['roof_delta_m']) for row in state['buildings']),
                   'view': state['view'], 'render': state['render'], 'verified_asset_sha256': actual,
                   'layers': state['visible_layers']}

        search = page.get_by_role('searchbox')
        search.fill('奥冠')
        assert page.locator('[data-building-id]').count() == 3
        page.locator('[data-building-id="osm:way:1492101744"]').click()
        assert '奥冠体育馆' in page.get_by_label('建筑详情').inner_text()
        page.wait_for_timeout(650)
        target = 'osm:way:1492101744'
        point = page.evaluate('id => window.campusPrototype.screenPoint(id)', target)
        page.mouse.click(point['x'], point['y'])
        page.wait_for_function('''id => {
            const state = window.campusPrototype.inspect();
            return state.selected === id && state.selectionMethod === 'raycaster' &&
                   state.buildings.some(b => b.id === id && b.highlighted);
        }''', arg=target, timeout=20000)
        results['name_search_and_model_pick'] = target
        if not args.baseline:
            page.screenshot(path=str(args.output / '奥冠体育馆近景.png'))
        unnamed = next(item for item in manifest['buildings'] if item['label'] == '未命名建筑')
        search.fill(unnamed['building_id'])
        assert page.locator('[data-building-id]').count() == 1
        assert page.locator('[data-building-id]').get_attribute('data-building-id') == unnamed['building_id']
        results['full_id_search'] = unnamed['building_id']
        search.fill('')
        page.locator('#parcel-select').select_option('3')
        assert f"{sum(b['parcel'] == 3 for b in manifest['buildings'])} 个结果" in page.locator('.building-filter').inner_text()
        results['parcel_filter'] = 3
        if not args.baseline:
            assert state['visible_layers']['courts'] and state['visible_layers']['details'] and state['visible_layers']['public']
            page.get_by_role('button', name='立面细节', exact=True).click()
            page.wait_for_function('window.campusPrototype.inspect().visible_layers.details === false')
            page.get_by_role('button', name='立面细节', exact=True).click()
            page.wait_for_function('window.campusPrototype.inspect().visible_layers.details === true')
            page.get_by_role('button', name='校门参考', exact=True).click()
            gallery = page.get_by_role('dialog', name='校门照片参考模型')
            assert gallery.locator('article').count() == 2
            assert all(gallery.locator('img').evaluate_all('items => items.map(item => item.complete && item.naturalWidth > 0)'))
            with page.expect_download() as download:
                gallery.get_by_role('link', name='下载 GLB').first.click()
            assert sha(Path(download.value.path())) == sha(args.output/'models/south-gate.glb')
            results['gate_gallery_models'] = 2
            gallery.get_by_role('button', name='关闭校门参考').click()
        page.get_by_role('button', name='水系', exact=True).click()
        page.wait_for_function('window.campusPrototype.inspect().visible_layers.water === false')
        assert not failed and not page_errors, (failed, page_errors)
        if not args.baseline:
            page.get_by_role('link', name='五栋试点', exact=True).click()
            page.wait_for_function('window.campusPrototype?.inspect().buildings.length === 5', timeout=45000)
            results['retained_pilot_rendered'] = True
        browser.close()
    target = args.output / ('baseline-browser-validation.json' if args.baseline else 'browser-validation.json')
    target.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in results.items() if key != 'verified_asset_sha256'}))


if __name__ == '__main__':
    main()
