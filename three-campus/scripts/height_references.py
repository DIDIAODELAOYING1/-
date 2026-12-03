"""Pilot-only improvement using school-published storey counts."""

REFERENCES = {
    'osm:way:614119172': (11, 'https://hnxb.scau.edu.cn/index.aspx?conid=3015'),
    'osm:way:614119184': (4, 'https://lib.scau.edu.cn/grgm/list.htm'),
}


def for_prototype(feature):
    properties = feature['properties']
    reference = REFERENCES.get(properties['feature_id'])
    if not reference:
        return feature
    floors, url = reference
    before = {key: properties[key] for key in ('height_m', 'height_source')}
    return {**feature, 'properties': {
        **properties, 'tags': {**properties.get('tags', {}), 'building:levels': str(floors)},
        'height_m': round(floors * 3.3, 2), 'height_source': 'levels_estimate',
        'height_rule': 'School-published floor count × inherited 3.3 m per floor, estimated',
        'height_estimated': True, 'height_reference_url': url, 'previous_height': before,
    }}
