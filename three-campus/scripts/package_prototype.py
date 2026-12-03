"""Package the independently runnable Vite build, project source and evidence."""
import argparse
import json
from pathlib import Path
import shutil
from zipfile import ZIP_DEFLATED, ZipFile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', required=True, type=Path)
    workspace = parser.parse_args().workspace
    app = workspace / 'work/campus-site/three-campus'
    evidence = workspace / 'outputs/phase5'
    for name in ('asset-audit', 'qgis-validation', 'model-validation', 'data-validation', 'browser-validation'):
        assert json.loads((evidence / f'{name}.json').read_text(encoding='utf-8'))['passed'], name
    for file in (app / 'public/data').glob('*.glb'):
        assert file.read_bytes() == (app / 'dist/data' / file.name).read_bytes()
        shutil.copy2(file, evidence / 'models' / file.name)
    shutil.copy2(app / 'README.md', evidence / '运行说明.md')
    shutil.copy2(workspace / 'work/phase5/blender-audit.log', evidence / 'blender-inventory.log')
    archive = workspace / 'outputs/SC-AU-3D-CAMPUS-ThreeJS-Prototype.zip'
    start = ('@echo off\r\ncd /d "%~dp0"\r\necho Open http://127.0.0.1:8782/ in Edge or Chrome.\r\n'
             'py -3.12 -m http.server 8782 --bind 127.0.0.1 --directory "%~dp0site"\r\n')
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=7) as bundle:
        bundle.writestr('start-three-campus.bat', start)
        bundle.writestr('README.txt', ('SC AU 3D CAMPUS - Three.js prototype\r\n'
                        'Run start-three-campus.bat and open http://127.0.0.1:8782/.\r\n'
                        'Open acceptance-report for screenshots, QGIS data and verification.\r\n'
                        'The source directory contains the React, TypeScript, Vite and data pipeline source.\r\n'))
        for file in sorted((app / 'dist').rglob('*')):
            if file.is_file():
                bundle.write(file, 'site/' + file.relative_to(app / 'dist').as_posix())
        for name in ('src', 'scripts', 'public'):
            for file in sorted((app / name).rglob('*')):
                if file.is_file() and file.suffix != '.pyc' and '__pycache__' not in file.parts:
                    bundle.write(file, 'source/' + file.relative_to(app).as_posix())
        for name in ('index.html', 'package.json', 'package-lock.json', 'tsconfig.json', 'vite.config.ts', 'README.md', '.gitignore'):
            bundle.write(app / name, 'source/' + name)
        for file in sorted(evidence.rglob('*')):
            if file.is_file() and not file.name.endswith(('~', '.qgd', '.blend1', '.gpkg-wal', '.gpkg-shm')):
                bundle.write(file, 'acceptance-report/' + file.relative_to(evidence).as_posix())
    with ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert bundle.read('site/index.html') == (app / 'dist/index.html').read_bytes()
        for path in (app / 'dist/data').iterdir():
            assert bundle.read('site/data/' + path.name) == path.read_bytes()
        print('ZIP', archive, archive.stat().st_size, len(bundle.namelist()))


if __name__ == '__main__':
    main()
