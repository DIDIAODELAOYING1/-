# SPDX-License-Identifier: AGPL-3.0-or-later
"""Use the official Overture client; archive full IDs/sources. Never overwrite phase 1."""
from pathlib import Path
import subprocess,sys,json
P=Path(__file__).resolve().parents[2];out=P/'data/upgrade/overture-buildings.geojson'
if out.exists() and out.stat().st_size>20:
 data=json.loads(out.read_text(encoding='utf-8'));assert data['type']=='FeatureCollection';print('Using archived Overture snapshot:',len(data['features']),'features');raise SystemExit(0)
out.parent.mkdir(parents=True,exist_ok=True);temp=out.with_suffix('.partial.geojson')
cmd=[sys.executable,'-m','overturemaps','download','-r','2026-11-18.0','--bbox=113.337,23.152,113.370,23.169','-f','geojson','--type=building','--connect_timeout','15','--request_timeout','60','-o',str(temp)]
result=subprocess.run(cmd)
if result.returncode:
 print('STAC request failed; trying official-client direct S3 query for the same pinned release.')
 subprocess.run(cmd+['--no-stac'],check=True)
data=json.loads(temp.read_text(encoding='utf-8'));assert data['type']=='FeatureCollection' and data['features']
temp.replace(out);print('Archived',len(data['features']),'Overture building records; no GCJ conversion')
