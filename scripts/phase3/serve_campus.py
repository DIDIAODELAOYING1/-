"""Serve the existing campus site and the local Blender pilot and batch assets."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


WORKSPACE = Path(__file__).resolve().parents[3]
SITE = WORKSPACE / 'work/campus-site/dist'
OUTPUT = WORKSPACE / 'outputs/phase3-blender'


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.glb': 'model/gltf-binary'}
    routes = {'/upgrade/blender-pilot/': OUTPUT / 'pilot'}

    def translate_path(self, path):
        request = urlsplit(path).path
        for route, directory in self.routes.items():
            if request.startswith(route):
                child = Path(super().translate_path('/' + request[len(route):])).relative_to(SITE)
                resolved = (directory / child).resolve()
                if resolved.is_relative_to(directory.resolve()):
                    return str(resolved)
        return super().translate_path(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', default=8769, type=int)
    args = parser.parse_args()
    handler = partial(Handler, directory=str(SITE))
    with ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
        print(f'http://127.0.0.1:{args.port}/upgrade/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
