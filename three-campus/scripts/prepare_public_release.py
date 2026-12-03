"""Create a public static distribution from the production app and approved data."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
from zipfile import ZIP_DEFLATED, ZipFile

import pyogrio


REPO=Path(__file__).resolve().parents[1]
WORKSPACE=REPO.parents[2]
NOTICE='''SC AU 3D CAMPUS · Public map data

OpenStreetMap contributor data and Overture Maps Buildings data used in this campus map are available under ODbL 1.0.
© OpenStreetMap contributors — https://www.openstreetmap.org/copyright
Overture Maps Buildings attribution and upstream contributors — https://docs.overturemaps.org/attribution/
ODbL 1.0 — https://opendatacommons.org/licenses/odbl/1-0/

open-campus-data.zip contains the campus geometry extract for geographic reuse, including building footprints
and the boundary, terrain-referenced road, water, sports and green-space vectors. Geographic coordinates are WGS84.
Building source identifiers and original geometry attributes are included as available. Scene data (*.json.gz)
is the coordinate/mesh form used by the web viewer. Heights and approximate locations are qualified in the viewer.

Terrain source: NASA/USGS SRTM. Vegetation regions also use modified Copernicus Sentinel data (2026).
The copyright notice for source map data applies to the data. Original reference photographs are separate works.
'''
SCENES=('phase7-campus.json','photo-campus.json','full-campus.json','campus.json')
LOCAL=re.compile(rb'file:/+|[A-Za-z]:[\\/](?:Users|Windows)[\\/]|(?:https?://)(?:localhost|127\.0\.0\.1)[:/]',re.I)
SECRET=re.compile(rb'gh[pousr]_[a-zA-Z0-9]{20,}|github_pat_[a-zA-Z0-9_]{20,}|sk-(?:proj-)?[a-zA-Z0-9_-]{24,}|'
                  rb'-----BEGIN [A-Z ]*PRIVATE KEY-----|[?&](?:api_key|access_token|client_secret)=[a-zA-Z0-9_-]{16,}')


def clean_text(data,name):
    if LOCAL.search(data) or SECRET.search(data):
        raise ValueError(f'unexpected local path or credential pattern in {name}')


def glb_manifest(path):
    content=path.read_bytes()
    magic,version,size,length,kind=struct.unpack_from('<4sIIII',content)
    if (magic,version,size,kind)!=(b'glTF',2,len(content),0x4e4f534a):
        raise ValueError(f'invalid GLB header: {path.name}')
    header=content[20:20+length]
    clean_text(header,path.name)
    doc=json.loads(header)
    for item in [*doc.get('buffers',[]),*doc.get('images',[])]:
        if 'uri' in item:
            raise ValueError(f'external GLB resource must be audited: {path.name}')
    return dict(sha256=sha256(content).hexdigest(),size=len(content),images=len(doc.get('images',[])),
                triangles_hint=sum(len(mesh['primitives']) for mesh in doc.get('meshes',[])),
                building_ids=sorted(node['extras']['building_id'] for node in doc.get('nodes',[])
                                    if isinstance(node.get('extras',{}).get('building_id'),str)))


def open_data(target):
    source=next((WORKSPACE/'outputs/phase6/gis').glob('*.gpkg'))
    dest=target/'campus-geography.gpkg'
    for name in ('campus_boundary','buildings','roads_context','road_links','water','green','sports','public',
                 'vegetation_zones','reconstructed_sports','marked_landmarks'):
        frame=pyogrio.read_dataframe(source,layer=name)
        pyogrio.write_dataframe(frame,dest,layer=name,driver='GPKG')
    with ZipFile(target/'open-campus-data.zip','w',ZIP_DEFLATED) as archive:
        archive.write(dest,dest.name)
        archive.writestr('data-notice.txt',NOTICE)
    dest.unlink()


def main():
    parser=ArgumentParser()
    parser.add_argument('dist',type=Path)
    parser.add_argument('evidence',type=Path)
    args=parser.parse_args()
    dist=args.dist.resolve()
    if not (dist/'index.html').is_file():
        raise ValueError('Run the Vite public-deploy build first')
    source=REPO/'public/data'
    data=dist/'data'
    data.mkdir(exist_ok=True)
    assets=set()
    scenes={}
    expected={}
    for name in SCENES:
        model=json.loads((source/name).read_text(encoding='utf8'))
        views=model.get('photo_views',[])
        removed=sum(view.pop('thumbnail',None) is not None for view in views)
        gallery=len(model.pop('gate_references',[]))
        ids=[]
        for row in model['buildings']+model.get('places',[]):
            ident=row['building_id']
            ids.append(ident)
            for field in ('asset','replacement'):
                if row.get(field):
                    assets.add(row[field])
                    expected.setdefault(row[field],set()).add(ident)
        assert len(ids)==len(set(ids))
        assets.update(row['asset'] for row in model.get('scene_models',[]))
        assets.update(row['url'] for row in model.get('bundles',[]))
        payload=json.dumps(model,ensure_ascii=False,separators=(',',':')).encode('utf8')
        clean_text(payload,name)
        assert b'data:image/' not in payload and b'data:model/' not in payload,name
        (data/(name+'.gz')).write_bytes(gzip.compress(payload,compresslevel=9,mtime=0))
        scenes[name]={'buildings':len(model['buildings']),'photo_views':len(views),'places':len(model.get('places',[])),
                      'local_thumbnails_removed':removed+gallery}
    assert scenes[SCENES[0]]['buildings']==669 and scenes[SCENES[0]]['photo_views']==10
    audit={}
    for rel in sorted(assets):
        name=PurePosixPath(rel)
        if name.is_absolute() or '..' in name.parts or name.suffix!='.glb':
            raise ValueError(f'unexpected model URL: {rel}')
        audit[rel]=glb_manifest(source/rel)
        assert not (expected.get(rel,set())-set(audit[rel]['building_ids'])),rel
        (data/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source/rel,data/rel)
    open_data(data)
    (data/'data-notice.txt').write_text(NOTICE,encoding='utf8')
    # Mutable model URLs use revalidation. Vite's hashed JS and CSS can use long-lived caching.
    (dist/'_headers').write_text('/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n'
        '/data/*\n  Cache-Control: public, max-age=0, must-revalidate\n'
        '/assets/*\n  Cache-Control: public, max-age=31536000, immutable\n',encoding='utf8')
    files=[path for path in dist.rglob('*') if path.is_file()]
    assert max(path.stat().st_size for path in files)<=25*1024*1024
    allow={'','.html','.js','.css','.glb','.gz','.txt','.zip'}
    assert not [path for path in files if path.suffix not in allow or path.name.startswith('.')]
    for path in files:
        if path.suffix in ('.html','.js','.css','.txt'):
            clean_text(path.read_bytes(),path.name)
    counts=Counter(path.suffix or '(config)' for path in files)
    report=dict(scenes=scenes,files=len(files),types=dict(counts),bytes=sum(path.stat().st_size for path in files),
                largest_bytes=max(path.stat().st_size for path in files),models=audit,credentials_patterns_found=0,
                bundled_textures=sum(row['images'] for row in audit.values()))
    args.evidence.parent.mkdir(parents=True,exist_ok=True)
    args.evidence.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('PUBLIC_RELEASE',len(files),len(audit),report['bytes'],report['largest_bytes'],flush=True)


if __name__=='__main__':
    main()
