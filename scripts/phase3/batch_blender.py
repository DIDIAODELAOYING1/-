"""Run and resume a verified set of Windows Blender background jobs."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess


BLENDER = Path(r'D:\blender.exe')
SCRIPTS = Path(__file__).resolve().parent


def run_group(key, jobs, models, logs, signature):
    source = jobs / f'{key}.json'
    check = models / f'{key}.checks.json'
    stamp = logs / f'{key}.sha256'
    current = hashlib.sha256(signature + source.read_bytes()).hexdigest()
    if stamp.is_file() and stamp.read_text() == current and check.is_file():
        saved = json.loads(check.read_text(encoding='utf-8'))
        files_exist = all((models / path).is_file() for lod in saved['lods'].values()
                          for path in (lod.get('blend'), lod['glb']) if path)
        if files_exist and not saved['failed_buildings']:
            return {'key': key, 'status': 'reused', 'exit_code': 0}
    log = logs / f'{key}.log'
    command = [str(BLENDER), '--background', '--factory-startup', '--disable-autoexec', '--threads', '2',
               '--python-exit-code', '1', '--python', str(SCRIPTS / 'build_job.py'), '--', str(source), str(models)]
    with log.open('wb') as output:
        output.write((subprocess.list2cmdline(command) + '\n').encode())
        output.flush()
        process = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT)
    valid = process.returncode == 0 and check.is_file()
    if valid and not json.loads(check.read_text(encoding='utf-8'))['failed_buildings']:
        stamp.write_text(current)
    return {'key': key, 'status': 'finished' if valid else 'failed', 'exit_code': process.returncode,
            'log': log.name}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--logs', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--pilot-proof', type=Path)
    args = parser.parse_args()
    jobs, models, logs = (path.resolve() for path in (args.jobs, args.models, args.logs))
    plan = json.loads((jobs / 'plan.json').read_text(encoding='utf-8'))
    if plan['mode'] == 'batch':
        if not args.pilot_proof or not args.pilot_proof.is_file():
            parser.error('Validate the five pilot buildings and their Cesium positions first')
        proof = json.loads(args.pilot_proof.read_text(encoding='utf-8'))
        if not proof.get('passed') or len(proof.get('buildings', {})) != 5 or not proof.get('cesium_spatial_validation'):
            parser.error('The five-building pilot gate did not pass')
    models.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    signature = b''.join((SCRIPTS / name).read_bytes() for name in ['build_job.py', 'build_building.py', 'export_glb.py'])
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_group, key, jobs, models, logs, signature) for key in plan['groups']]
        result = [future.result() for future in futures]
    (logs / 'job-results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))
    if plan['issues'] or any(row['status'] == 'failed' for row in result):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
