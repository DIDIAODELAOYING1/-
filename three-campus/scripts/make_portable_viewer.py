"""Package the verified Vite build and its local data into one offline HTML file."""
from base64 import b64encode
import argparse
import gzip
import json
from pathlib import Path
import re


workspace = Path(__file__).resolve().parents[4]
parser = argparse.ArgumentParser()
parser.add_argument('--full', action='store_true')
parser.add_argument('--photo', action='store_true')
parser.add_argument('--phase7', action='store_true')
args = parser.parse_args()
all_data = args.full or args.photo or args.phase7
dist = workspace / 'work/campus-site/three-campus/dist'
html = (dist / 'index.html').read_text(encoding='utf-8')
script_tag = re.compile(r'<script type="module"[^>]*src="(\./assets/[^"]+)"[^>]*></script>')
style_tag = re.compile(r'<link rel="stylesheet"[^>]*href="(\./assets/[^"]+)"[^>]*>')
script_path, = script_tag.findall(html)
style_path, = style_tag.findall(html)
app = (dist / script_path).read_text(encoding='utf-8')
style = (dist / style_path).read_text(encoding='utf-8')
items = {}
for path in sorted((dist / 'data').rglob('*') if all_data else (dist / 'data').iterdir()):
    if path.suffix in ('.glb', '.json'):
        if not args.phase7 and path.name=='phase7-campus.json':
            continue
        if not (args.photo or args.phase7) and (path.parent.name == 'photo' or path.name == 'photo-campus.json'):
            continue
        assert path.name not in items
        as_json = path.suffix == '.json'
        compress = all_data and as_json
        contents = path.read_bytes()
        if compress:
            contents = gzip.compress(contents, mtime=0)
        items[path.name] = [b64encode(contents).decode('ascii'),
                            'application/json' if as_json else 'model/gltf-binary', compress]
assert 'campus.json' in items and (('full-campus.json' in items) if all_data else len(items) == 4)
if args.photo or args.phase7:
    assert 'photo-campus.json' in items
if args.phase7:
    assert 'phase7-campus.json' in items

# The local fetch binding serves only the packaged data; the original app and
# GLTFLoader process exactly the same byte sequences as in the Vite build.
bridge = r'''
const WUSHAN_OFFLINE_FILES = Object.freeze(EMBEDDED_DATA);
const fetch = (request, options) => {
  const raw = request instanceof Request ? request.url : String(request);
  let key = new URL(raw, document.baseURI).pathname.split('/').pop();
  if (key === 'phase7-campus.json' && !Object.hasOwn(WUSHAN_OFFLINE_FILES, key))
    key = 'photo-campus.json';
  if (key === 'photo-campus.json' && !Object.hasOwn(WUSHAN_OFFLINE_FILES, key))
    key = Object.hasOwn(WUSHAN_OFFLINE_FILES, 'full-campus.json') ? 'full-campus.json' : 'campus.json';
  const asset = Object.hasOwn(WUSHAN_OFFLINE_FILES, key) ? WUSHAN_OFFLINE_FILES[key] : undefined;
  if (!asset) return globalThis.fetch(request, options);
  const [content, type, gzip] = asset;
  const bytes = Uint8Array.from(atob(content), character => character.charCodeAt(0));
  if (gzip) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    return Promise.resolve(new Response(stream, {headers: {'content-type': type}}));
  }
  return Promise.resolve(new Response(bytes, {
    headers: {'content-type': type, 'content-length': String(bytes.length)}
  }));
};
'''.replace('EMBEDDED_DATA', json.dumps(items, separators=(',', ':')), 1)
inline = re.sub(r'</script', lambda found: '<\\/' + found[0][2:], bridge + app, flags=re.I)
html = script_tag.sub(lambda _: '<script type="module">\n' + inline + '\n</script>', html, count=1)
html = style_tag.sub(lambda _: '<style>\n' + style + '\n</style>', html, count=1)
filename = ('五山校园沙盘-第七阶段.html' if args.phase7 else '五山校园沙盘-照片重建版.html' if args.photo
            else '五山校园沙盘-全校版.html' if args.full else '五山校园沙盘-直接打开.html')
dest = workspace / 'outputs' / filename
dest.write_text(html, encoding='utf-8')
print(dest, dest.stat().st_size)
