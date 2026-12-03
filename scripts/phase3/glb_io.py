"""Read Blender's binary glTF output and write Cesium's packed glTF payloads."""
import json
import struct

import numpy as np


TYPES = {5121: 'u1', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
SIZES = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


def read_glb(path):
    data = path.read_bytes()
    magic, version, length, json_length, json_type = struct.unpack_from('<4sIII4s', data)
    assert (magic, version, length, json_type) == (b'glTF', 2, len(data), b'JSON')
    end = 20 + json_length
    binary_length, binary_type = struct.unpack_from('<I4s', data, end)
    assert binary_type == b'BIN\0' and end + 8 + binary_length == len(data)
    return json.loads(data[20:end]), data[end + 8:]


def accessor(document, binary, number):
    item = document['accessors'][number]
    view = document['bufferViews'][item['bufferView']]
    dtype = np.dtype(TYPES[item['componentType']])
    components = SIZES[item['type']]
    assert not item.get('sparse') and view.get('buffer', 0) == 0
    stride = view.get('byteStride', dtype.itemsize * components)
    start = view.get('byteOffset', 0) + item.get('byteOffset', 0)
    return np.ndarray((item['count'], components), dtype=dtype, buffer=binary,
                      offset=start, strides=(stride, dtype.itemsize))


def native_meshes(path):
    document, binary = read_glb(path)
    assert 'Blender' in document['asset']['generator']
    for node in document['nodes']:
        assert not any(key in node for key in ('matrix', 'rotation', 'scale', 'children'))
        extras = node['extras']
        ident = extras['building_id']
        translation = np.array(node.get('translation', (0, 0, 0)), dtype=np.float64)
        primitives = []
        for primitive in document['meshes'][node['mesh']]['primitives']:
            assert primitive.get('mode', 4) == 4
            attributes = primitive['attributes']
            positions = accessor(document, binary, attributes['POSITION']).astype(np.float64) + translation
            normals = accessor(document, binary, attributes['NORMAL'])
            indices = accessor(document, binary, primitive['indices']).reshape((-1, 3))
            assert indices.max() < len(positions) and np.isfinite(positions).all()
            primitives.append((primitive['material'], positions, normals, indices))
        yield ident, extras, primitives


class GlbWriter:
    def __init__(self, document):
        self.document = document
        self.binary = bytearray()
        self.document.update(bufferViews=[], accessors=[])

    def append_view(self, values, target=None):
        self.binary.extend(b'\0' * (-len(self.binary) % 4))
        view = dict(buffer=0, byteOffset=len(self.binary), byteLength=len(values))
        if target:
            view['target'] = target
        self.binary.extend(values)
        self.document['bufferViews'].append(view)
        return len(self.document['bufferViews']) - 1

    def append_accessor(self, values, component_type, element_type, target=None, bounds=False):
        values = np.ascontiguousarray(values, dtype=TYPES[component_type])
        view = self.append_view(values.tobytes(), target)
        entry = dict(bufferView=view, componentType=component_type, count=len(values), type=element_type)
        if bounds:
            entry.update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())
        self.document['accessors'].append(entry)
        return len(self.document['accessors']) - 1

    def save(self, path):
        self.document['buffers'] = [{'byteLength': len(self.binary)}]
        self.binary.extend(b'\0' * (-len(self.binary) % 4))
        encoded = json.dumps(self.document, ensure_ascii=False, separators=(',', ':')).encode()
        encoded += b' ' * (-len(encoded) % 4)
        path.write_bytes(struct.pack('<4sIII4s', b'glTF', 2, 28 + len(encoded) + len(self.binary),
                                     len(encoded), b'JSON') + encoded
                         + struct.pack('<I4s', len(self.binary), b'BIN\0') + self.binary)
