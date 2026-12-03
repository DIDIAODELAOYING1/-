"""Construct real campus walls and caps using Blender's mesh API."""
import bmesh
import bpy
from mathutils import Vector


PALETTE = (
    ('Wall · warm white', (0.83, 0.84, 0.82, 1)),
    ('Wall · soft white', (0.86, 0.87, 0.85, 1)),
    ('Roof · mineral white', (0.94, 0.95, 0.93, 1)),
    ('Base · light grey', (0.74, 0.76, 0.74, 1)),
)


def materials():
    result = []
    for name, color in PALETTE:
        material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        material.diffuse_color = color
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = color
        shader.inputs['Roughness'].default_value = 0.92
        result.append(material)
    return result


def face_vertices(parts):
    vertices, faces, styles = [], [], []
    dimensions = []
    for part in parts:
        section_count = len(part['sections'])
        ring_sizes = part['rings']
        ring_points = sum(ring_sizes)
        start = len(vertices)
        roof = start + (section_count - 1) * ring_points
        for section in part['sections']:
            vertices.extend(section)
        for face in part['cap_triangles']:
            faces.extend((tuple(start + index for index in reversed(face)), tuple(roof + index for index in face)))
            styles.extend((3, 2))
        for course in range(section_count - 1):
            offset = 0
            lower = start + course * ring_points
            upper = lower + ring_points
            for ring_size in ring_sizes:
                for j in range(ring_size):
                    a, b = offset + j, offset + (j + 1) % ring_size
                    faces.append((lower + a, lower + b, upper + b, upper + a))
                    styles.append(course % 2)
                offset += ring_size
        dimensions.append([section_count - 1, part['area_m2'], part['roof_egm96_m'] - part['base_egm96_m']])
    return vertices, faces, styles, dimensions


def check_mesh(mesh, *, weld=False):
    topology = bmesh.new()
    try:
        topology.from_mesh(mesh)
        if weld:
            bmesh.ops.remove_doubles(topology, verts=list(topology.verts), dist=0.000015)
        topology.normal_update()
        bad_edges = sum(not edge.is_manifold or not edge.is_contiguous for edge in topology.edges)
        degenerate = sum(face.calc_area() <= 1e-9 for face in topology.faces)
        volume = topology.calc_volume(signed=True)
        if bad_edges or degenerate or volume <= 0:
            raise ValueError(f'Non-manifold or badly oriented mesh: edges={bad_edges}, faces={degenerate}, volume={volume}')
        return {'vertices': len(topology.verts), 'nonmanifold_edges': bad_edges,
                'degenerate_faces': degenerate, 'signed_volume_m3': volume}
    finally:
        topology.free()


def build_building(record, lod, surface_materials):
    verts, faces, styles, part_dimensions = face_vertices(record[lod])
    minimum = tuple(min(vertex[i] for vertex in verts) for i in range(3))
    maximum = tuple(max(vertex[i] for vertex in verts) for i in range(3))
    anchor = tuple(round((a + b) / 2, 3) for a, b in zip(minimum, maximum))
    local_vertices = [tuple(vertex[i] - anchor[i] for i in range(3)) for vertex in verts]
    mesh = bpy.data.meshes.new(record['building_id'])
    mesh.from_pydata(local_vertices, [], faces)
    if mesh.validate():
        raise ValueError('Blender mesh validation required repair')
    for material in surface_materials:
        mesh.materials.append(material)
    for polygon, style in zip(mesh.polygons, styles, strict=True):
        polygon.material_index = style
    mesh.update()
    checks = check_mesh(mesh)
    normals = {2: [], 3: []}
    for polygon in mesh.polygons:
        if polygon.material_index in normals:
            normals[polygon.material_index].append(polygon.normal.z)
    if min(normals[2], default=-1) <= 0.999 or max(normals[3], default=1) >= -0.999:
        raise ValueError('A roof or floor has the wrong normal')
    if any(abs(p.normal.z) > 0.01 for p in mesh.polygons if p.material_index < 2):
        raise ValueError('A wall is not vertical in campus ENU')

    expected = sum(area * height for _, area, height in part_dimensions)
    if abs(checks['signed_volume_m3'] - expected) / expected > 0.002:
        raise ValueError('Volume mismatch beyond 0.2% of expected area × height')
    obj = bpy.data.objects.new(record['building_id'], mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = Vector(anchor)
    for field in ['building_id', 'name', 'category', 'dataset', 'source_url', 'source_timestamp', 'height_m',
                  'source_height', 'height_source', 'height_class', 'height_confidence', 'height_rule',
                  'height_estimated', 'height_measurement_verified', 'floors', 'source_floors',
                  'tile_id', 'parcel', 'source_parts', 'source_holes']:
        if record.get(field) is not None:
            obj[field] = record[field]
    obj['geometry_lod'] = lod
    obj['source_wgs84'] = record['coordinates']
    mesh.calc_loop_triangles()
    checks.update(triangles=len(mesh.loop_triangles), floor_faces=len(normals[3]), roof_faces=len(normals[2]),
                  wall_faces=sum(style < 2 for style in styles), wall_courses=max(data[0] for data in part_dimensions),
                  bounds_enu=[minimum, maximum], parts=len(part_dimensions), holes=record['source_holes'])
    return obj, checks
