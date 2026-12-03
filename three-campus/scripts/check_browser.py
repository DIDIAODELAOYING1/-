"""Verify network GLB bytes, spatial positions and real desktop/mobile input."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from playwright.sync_api import sync_playwright


def view(page):
    return page.evaluate('window.campusPrototype.inspect().view')


def wait_view(page):
    page.wait_for_timeout(620)
    return view(page)


def rotate_mouse(page, x, y):
    before = view(page)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 70, y + 31, steps=9)
    page.mouse.up()
    after = wait_view(page)
    assert abs(before['yaw'] - after['yaw']) > .15
    return [before['yaw'], after['yaw']]


def pan_mouse(page, x, y):
    before = view(page)
    page.mouse.move(x, y)
    page.mouse.down(button='right')
    page.mouse.move(x - 56, y + 28, steps=9)
    page.mouse.up(button='right')
    after = wait_view(page)
    delta = math.dist(before['target'], after['target'])
    assert delta > 10
    return delta


def touch_gesture(cdp, start, end):
    def emit(kind, coords):
        cdp.send('Input.dispatchTouchEvent',
                 {'type': kind, 'touchPoints': [{'x': x, 'y': y, 'id': i} for i, (x, y) in enumerate(coords)]})
    emit('touchStart', start)
    for i in range(1, 7):
        fraction = i / 6
        emit('touchMove', [(a + (c - a) * fraction, b + (d - b) * fraction)
                           for (a, b), (c, d) in zip(start, end, strict=True)])
    emit('touchEnd', [])


def test_run(browser, mobile, url, assets, output):
    dimensions = (390, 844) if mobile else (1440, 900)
    context = browser.new_context(viewport={'width':dimensions[0], 'height':dimensions[1]},
                                  has_touch=mobile, is_mobile=mobile, device_scale_factor=1)
    page = context.new_page()
    errors, failed, responses = [], [], {}
    page.on('pageerror', lambda error: errors.append(str(error)))

    def record(response):
        if response.status >= 400:
            failed.append([response.status, response.url])
        if response.url.endswith('.glb'):
            responses[response.url.rsplit('/', 1)[-1]] = response

    page.on('response', record)
    page.goto(url, wait_until='domcontentloaded')
    page.wait_for_function('''window.campusPrototype?.inspect()?.render.triangles > 0 ||
      document.querySelector('.loading[role="alert"]')''', timeout=90000)
    assert not page.locator('.loading[role="alert"]').count(), page.locator('.loading').all_inner_texts()
    page.locator('.loading').wait_for(state='hidden')
    page.wait_for_timeout(800)
    snapshot = page.evaluate('window.campusPrototype.inspect()')
    assert len(snapshot['buildings']) == 5 and set(snapshot['glb'].values()) == set(assets)
    assert abs(snapshot['view']['polar'] - math.pi / 4) < .001
    assert abs(snapshot['view']['yaw'] - math.pi / 4) < .001
    assert all(row['roof_delta_m'] is not None and abs(row['roof_delta_m']) < .015 and row['vertical_extent_m'] > 10
               for row in snapshot['buildings']), snapshot['buildings']
    assert snapshot['render']['calls'] < 100 and snapshot['render']['triangles'] < 18000, snapshot['render']
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert page.locator('.map-pin:not([hidden])').count() == 5
    records = {}
    for name, source in assets.items():
        response = responses[name]
        body = response.body()
        assert response.status == 200 and hashlib.sha256(body).hexdigest() == source['asset_sha256']
        records[name] = dict(bytes=len(body), sha256=hashlib.sha256(body).hexdigest(), status=response.status)
    page.screenshot(path=str(output / ('手机尺寸.png' if mobile else '桌面原型.png')))

    canvas = page.locator('canvas')
    rect = canvas.bounding_box()
    assert rect
    x, y = rect['x'] + rect['width'] * .37, rect['y'] + rect['height'] * .40
    if mobile:
        cdp = context.new_cdp_session(page)
        before = view(page)
        touch_gesture(cdp, [(x, y)], [(x + 57, y + 26)])
        after = wait_view(page)
        assert abs(after['yaw'] - before['yaw']) > .12
        rotation = [before['yaw'], after['yaw']]
        touch_gesture(cdp, [(x - 25, y), (x + 25, y)], [(x - 48, y), (x + 48, y)])
        zoom_after = wait_view(page)
        assert zoom_after['range'] < after['range'] * .9
        pan_x = rect['x'] + rect['width'] * .49
        pan_y = rect['y'] + rect['height'] * .78
        fingers = [(pan_x - 29, pan_y), (pan_x + 29, pan_y)]
        assert page.evaluate('points => points.every(([x,y]) => document.elementFromPoint(x,y)?.tagName === "CANVAS")', fingers)
        touch_gesture(cdp, fingers, [(px + 36, py - 27) for px, py in fingers])
        panned = wait_view(page)
        translation = math.dist(zoom_after['target'], panned['target'])
        assert translation > 12, (translation, zoom_after, panned)
        zoom = [after['range'], zoom_after['range']]
    else:
        rotation = rotate_mouse(page, x, y)
        before = view(page)
        page.mouse.move(x, y)
        page.mouse.wheel(0, -360)
        after = wait_view(page)
        assert after['range'] < before['range'] * .95
        zoom = [before['range'], after['range']]
        translation = pan_mouse(page, x, y)

    page.get_by_role('button', name='恢复 45° 鸟瞰').click()
    wait_view(page)
    library = 'osm:way:614119184'
    point = page.evaluate('id => window.campusPrototype.screenPoint(id)', library)
    assert page.evaluate('p => document.elementFromPoint(p.x,p.y)?.tagName === "CANVAS"', point), point
    if mobile:
        page.touchscreen.tap(point['x'], point['y'])
    else:
        page.mouse.click(point['x'], point['y'])
    page.wait_for_function('''id => {
        const p = window.campusPrototype.inspect();
        return p.selected === id && p.selectionMethod === "raycaster" &&
          p.buildings.some(b => b.id===id && b.highlighted);
    }''', arg=library)
    detail = page.get_by_label('建筑详情')
    assert '图书馆总馆' in detail.inner_text() and '13.2' in detail.inner_text()

    search = page.get_by_role('searchbox')
    search.fill('行政楼')
    assert page.locator('[data-building-id]').count() == 1
    search.fill('osm:way:614119172')
    assert page.locator('[data-building-id]').count() == 1
    page.locator('[data-building-id]').click()
    assert '照片参考屋面' in detail.inner_text() and '36.3' in detail.inner_text()
    if not mobile:
        wait_view(page)
        page.screenshot(path=str(output / '行政楼照片参考模型.png'))
    search.fill('')
    page.get_by_role('button', name='水系', exact=True).click()
    page.wait_for_function('window.campusPrototype.inspect().visible_layers.water === false')
    page.get_by_role('button', name='水系', exact=True).click()
    page.wait_for_function('window.campusPrototype.inspect().visible_layers.water === true')
    assert not errors and not failed, (errors, failed)
    context.close()
    return dict(viewport=dimensions, asset_responses=records, render=snapshot['render'],
                initial_view=snapshot['view'], building_world_checks=snapshot['buildings'],
                rotation_yaw_before_after=rotation, zoom_range_m_before_after=zoom,
                pan_target_displacement_m=translation, canvas_pick_highlight='osm:way:614119184',
                name_search=True, id_search=True, layer_toggle=True, errors=[])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--url', default='http://127.0.0.1:8782/')
    args = parser.parse_args()
    asset_list = json.loads((args.output / 'gis/building-id-map.json').read_text(encoding='utf-8'))
    assets = {item['asset']: item for item in asset_list if item.get('asset')}
    result = {'url': args.url, 'browser': 'Microsoft Edge (local Windows; WebGL2 in headless browser)',
              'mobile': '390×844, emulated mobile viewport and CDP touch input'}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe', headless=True,
            args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist',
                  '--disable-background-timer-throttling', '--disable-renderer-backgrounding'])
        result['desktop'] = test_run(browser, False, args.url, assets, args.output)
        result['mobile_emulation'] = test_run(browser, True, args.url, assets, args.output)
        browser.close()
    result['passed'] = True
    (args.output / 'browser-validation.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({platform: row['render'] for platform, row in result.items() if isinstance(row, dict)}))


if __name__ == '__main__':
    main()
