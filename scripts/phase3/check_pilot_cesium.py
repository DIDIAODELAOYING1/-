"""Render and inspect each actual Blender export at its WGS84 position in CesiumJS."""
import argparse
import hashlib
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


PLACE_MODEL = """async ({path, origin, target}) => {
  const C = Cesium, viewer = campusViewer;
  if (window.pilotModel) viewer.scene.primitives.remove(window.pilotModel);
  const anchor = C.Cartesian3.fromDegrees(...origin);
  const model = await C.Model.fromGltfAsync({
    url: path, modelMatrix: C.Transforms.eastNorthUpToFixedFrame(anchor),
    upAxis: C.Axis.Y, forwardAxis: C.Axis.X
  });
  window.pilotModel = viewer.scene.primitives.add(model);
  window.pilotTarget = C.Cartesian3.fromDegrees(...target);
  viewer.scene.requestRender();
}"""

VIEW_MODEL = """(top) => {
  const C = Cesium, viewer = campusViewer, model = window.pilotModel;
  const target = top ? window.pilotTarget : model.boundingSphere.center;
  viewer.camera.viewBoundingSphere(new C.BoundingSphere(target, model.boundingSphere.radius),
    new C.HeadingPitchRange(top ? 0 : -.49, top ? -Math.PI / 2 : -.65,
      Math.max(top ? 85 : 104, model.boundingSphere.radius * 3.9)));
  viewer.camera.lookAtTransform(C.Matrix4.IDENTITY);
  viewer.scene.requestRender();
}"""

CHECK_POSITION = """() => {
  const C = Cesium, scene = campusViewer.scene, expected = window.pilotTarget;
  const px = C.SceneTransforms.worldToWindowCoordinates(scene, expected);
  const picked = scene.pick(px, 1, 1);
  const found = picked?.primitive === window.pilotModel;
  const actual = found && scene.pickPositionSupported ? scene.pickPosition(px) : undefined;
  if (!actual) return {render_pick:found, depth_supported:scene.pickPositionSupported};
  const toGeo = p => C.Cartographic.fromCartesian(p);
  const a = toGeo(actual), b = toGeo(expected);
  const shift = new C.EllipsoidGeodesic(a, b).surfaceDistance;
  return {render_pick:found, depth_supported:true, horizontal_offset_m:shift, roof_delta_m:a.height-b.height};
}"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--url', default='http://127.0.0.1:8769')
    args = parser.parse_args()
    validation_path = args.output / 'pilot-validation.json'
    validation = json.loads(validation_path.read_text(encoding='utf-8'))
    assert validation['passed'] and len(validation['buildings']) == 5
    target_dir = args.output / 'screenshots'
    target_dir.mkdir(exist_ok=True)
    records = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe', headless=True,
            args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(args.url + '/upgrade/?legacy', wait_until='domcontentloaded')
        page.wait_for_function('window.campusQA?.ready || window.campusQA?.errors.length', timeout=105000)
        assert page.evaluate('campusQA.ready'), page.evaluate('campusQA.errors')
        page.locator('[data-layer="buildings"]').uncheck()
        for name in validation['files']:
            job = json.loads((args.jobs / f'{name}.json').read_text(encoding='utf-8'))
            entry = job['buildings'][0]
            ident = entry['building_id']
            path = f'blender-pilot/{name}.glb'
            with page.expect_response(lambda response: response.url.endswith('/' + path)) as request:
                page.evaluate(PLACE_MODEL, {'path': path, 'origin': job['origin_wgs84'],
                                           'target': [*entry['coordinates'], entry['roof_ellipsoid_m']]})
            response = request.value
            expected_hash = validation['files'][name]['near']['sha256']
            assert response.ok and hashlib.sha256(response.body()).hexdigest() == expected_hash
            page.wait_for_function('window.pilotModel?.ready', timeout=45000)
            page.evaluate(VIEW_MODEL, True)
            page.wait_for_timeout(500)
            measurement = page.evaluate(CHECK_POSITION)
            measurement.update(http_status=response.status, payload_sha256=expected_hash)
            assert (measurement['render_pick'] and measurement['horizontal_offset_m'] < 0.75
                    and abs(measurement['roof_delta_m']) < 1.5), (ident, measurement)
            records[ident] = measurement
            page.evaluate(VIEW_MODEL, False)
            page.wait_for_timeout(320)
            page.screenshot(path=str(target_dir / f'pilot-{name}.png'))
        assert not errors and not page.evaluate('campusQA.errors'), errors
        browser.close()
    validation['cesium_spatial_validation'] = records
    validation_path.write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(records, ensure_ascii=True))


if __name__ == '__main__':
    main()
