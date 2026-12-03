"""Test actual Cesium 3D Tiles payloads, interaction and cameras in Windows Edge."""
import argparse
import hashlib
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


FRAME = """({point, radius, heading, pitch, range}) => {
  const C = Cesium, viewer = campusViewer;
  const target = C.Cartesian3.fromDegrees(...point);
  viewer.camera.viewBoundingSphere(new C.BoundingSphere(target, radius),
    new C.HeadingPitchRange(C.Math.toRadians(heading), C.Math.toRadians(pitch), range));
  viewer.camera.lookAtTransform(C.Matrix4.IDENTITY);
  viewer.scene.requestRender();
}"""

PICK = """point => {
  const C = Cesium;
  const page = campusViewer.scene;
  const calculated = C.Cartesian3.fromDegrees(...point);
  const p = C.SceneTransforms.worldToWindowCoordinates(page, calculated);
  const canvas = page.canvas.getBoundingClientRect();
  const feature = page.pick(p, 1, 1);
  const actual = page.pickPosition(p);
  const expectedGeo = C.Cartographic.fromCartesian(calculated);
  const measuredGeo = actual && C.Cartographic.fromCartesian(actual);
  return {pixel:[p.x+canvas.left,p.y+canvas.top], id:feature?.getProperty?.('buildingId') ?? null,
      renderedColor:feature?.color?.toCssHexString(),
      horizontalOffsetM:measuredGeo && new C.EllipsoidGeodesic(expectedGeo,measuredGeo).surfaceDistance,
      elevationOffsetM:measuredGeo && measuredGeo.height-expectedGeo.height,
      url:feature?.content?.url};
}"""


def wait_tiles(page):
    page.wait_for_timeout(450)
    page.wait_for_function("""() => {
      campusViewer.scene.requestRender();
      return campusTilesets.buildings.tilesLoaded && campusQA.selected?.buildings?.length > 0;
    }""", timeout=60000)
    page.wait_for_timeout(250)


def frame(page, point, radius, heading, pitch, distance):
    page.evaluate(FRAME, dict(point=point, radius=radius, heading=heading, pitch=pitch, range=distance))
    wait_tiles(page)


def search(page, term, ident):
    page.locator('#findBuilding').click()
    page.locator('#buildingQuery').fill(term)
    item = page.locator('#buildingResults button').filter(has_text=ident)
    assert item.count() == 1
    item.click()
    page.wait_for_function('id => blenderCampusState.selectedId === id', arg=ident)
    page.wait_for_timeout(1050)
    wait_tiles(page)
    page.wait_for_function('blenderCampusState.highlightedFeatures > 0', timeout=15000)
    assert '19.8 米' in page.locator('.building-details').inner_text()
    assert 'B · 按来源楼层标签换算' in page.locator('.building-details').inner_text()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--url', default='http://127.0.0.1:8770')
    args = parser.parse_args()
    result_dir = args.output
    ss = result_dir / 'screenshots'
    packing = json.loads((result_dir / 'web-packing-validation.json').read_text(encoding='utf-8'))
    catalog = json.loads((result_dir / 'building-model-index.json').read_text(encoding='utf-8'))
    web_hashes = {p['file']: p['sha256'] for cell in packing['cells'].values() for p in cell.values()}
    third_id = 'osm:way:205503549'
    third = next(row for row in catalog['records'] if row['building_id'] == third_id)
    third_point = [*third['coordinates'], third['roof_ellipsoid_m']]
    target = [catalog['origin_wgs84'][0] - .0015, catalog['origin_wgs84'][1], 36]
    records = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            headless=True, args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        for name, width, height, mobile in [('desktop', 1440, 900, False), ('mobile_emulation', 390, 844, True)]:
            context = browser.new_context(viewport={'width': width, 'height': height},
                                          is_mobile=mobile, has_touch=mobile, device_scale_factor=1)
            page = context.new_page()
            failures, errors, web_responses, legacy_urls = [], [], [], []

            def observe(response):
                if response.status >= 400:
                    failures.append([response.status, response.url])
                if '/upgrade/blender-assets/' in response.url and response.url.endswith('.glb'):
                    web_responses.append(response)
                if '/upgrade/tiles/buildings/' in response.url:
                    legacy_urls.append(response.url)

            page.on('response', observe)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(args.url + '/upgrade/', wait_until='domcontentloaded')
            page.wait_for_function('window.campusQA?.ready || window.campusQA?.errors.length', timeout=105000)
            assert page.evaluate('campusQA.ready'), page.evaluate('campusQA.errors')
            page.locator('#loading').wait_for(state='hidden')
            assert page.evaluate('campusQA.buildingEngine') == 'Blender 5.3.0'
            assert page.evaluate('campusQA.buildings') == 669
            far_initial = page.evaluate('campusQA.selected.buildings')
            assert any(uri.endswith('-far.glb') for uri in far_initial)
            if mobile:
                page.screenshot(path=str(ss / 'campus-mobile.png'))
            else:
                frame(page, target, 1690, -13, -71, 4450)
                page.screenshot(path=str(ss / 'campus-birdseye.png'))
                page.locator('#oblique').click()
                page.wait_for_timeout(1180)
                wait_tiles(page)
                pitch = page.evaluate('Cesium.Math.toDegrees(campusViewer.camera.pitch)')
                assert abs(pitch + 45) < 1, pitch
                page.screenshot(path=str(ss / 'campus-45deg.png'))

            search(page, '第三教学楼', third_id)
            selected_near = page.evaluate('campusQA.selected.buildings')
            assert any(uri.endswith('/' + third['web_near_glb']) for uri in selected_near), selected_near
            if not mobile:
                page.screenshot(path=str(ss / 'building-closeup.png'))
            search(page, third_id, third_id)
            page.locator('.building-details .building-close').click()
            frame(page, third_point, 68, 0, -90, 287 if not mobile else 450)
            roof_pick = page.evaluate(PICK, third_point)
            assert roof_pick['id'] == third_id and roof_pick['url'].endswith('/' + third['web_near_glb']), roof_pick
            assert roof_pick['horizontalOffsetM'] < 1 and abs(roof_pick['elevationOffsetM']) < 0.8, roof_pick
            point = roof_pick['pixel']
            if mobile:
                page.touchscreen.tap(*point)
            else:
                page.mouse.click(*point)
            page.wait_for_function('blenderCampusState.lastPickedId === "osm:way:205503549"')
            page.wait_for_function('blenderCampusState.highlightedFeatures > 0')
            selected = page.evaluate(PICK, third_point)
            assert selected['renderedColor'].lower() == '#67b690', selected
            assert '19.8 米' in page.locator('.building-details').inner_text()
            assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
            if mobile:
                page.screenshot(path=str(ss / 'building-mobile.png'))
            else:
                page.screenshot(path=str(ss / 'building-roof.png'))
                frame(page, third_point, 68, -165, -12, 232)
                page.screenshot(path=str(ss / 'building-side.png'))
                before = page.evaluate('campusViewer.camera.pitch')
                page.mouse.move(800, 460)
                page.mouse.down(button='right')
                page.mouse.move(800, 525, steps=10)
                page.mouse.up(button='right')
                page.wait_for_timeout(650)
                after = page.evaluate('campusViewer.camera.pitch')
                assert abs(after-before) > .01, (before, after)
                before_zoom = page.evaluate('campusViewer.camera.positionCartographic.height')
                page.locator('#zoomOut').click()
                page.wait_for_timeout(450)
                after_zoom = page.evaluate('campusViewer.camera.positionCartographic.height')
                assert after_zoom > before_zoom + 1, (before_zoom, after_zoom)

            assert not failures and not errors and not legacy_urls and not page.evaluate('campusQA.errors'), (failures, errors, legacy_urls)
            requested = {}
            for response in web_responses:
                name_in_url = response.url.rsplit('/', 1)[-1]
                if name_in_url in requested:
                    continue
                body = response.body()
                hash_value = hashlib.sha256(body).hexdigest()
                assert hash_value == web_hashes[name_in_url], name_in_url
                requested[name_in_url] = {'sha256': hash_value, 'bytes': len(body), 'http': response.status}
            assert third['web_near_glb'] in requested
            records[name] = dict(viewport=[width, height], engine=page.evaluate('campusQA.buildingEngine'),
                                 buildings=page.evaluate('campusQA.buildings'), initial_far_payloads=far_initial,
                                 detail_payloads=selected_near, selected=selected, roof_spatial_validation=roof_pick,
                                 name_search_passed=True, id_search_passed=True, canvas_pick_and_highlight=True,
                                 actual_bytes_sha256_matches=requested,
                                 old_building_payloads_requested=len(legacy_urls), page_and_network_errors=errors+failures)
            if not mobile:
                records[name].update(pitch_45_verified_deg=pitch, camera_tilt_before_after_rad=[before, after],
                                     zoom_out_height_before_after_m=[before_zoom, after_zoom])
            context.close()
        browser.close()
    proof = {'passed': True, 'browser': 'Windows Edge (headless WebGL, mobile viewport and touch emulation)',
             'tested_url': args.url + '/upgrade/', 'runs': records}
    (result_dir / 'cesium-validation.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({name: {'requests': len(record['actual_bytes_sha256_matches']),
                            'initial_tiles': len(record['initial_far_payloads']),
                            'pick': record['roof_spatial_validation']} for name, record in records.items()}))


if __name__ == '__main__':
    main()
