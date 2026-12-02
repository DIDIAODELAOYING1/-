"""Normalize an OSM API XML export into Overpass-style JSON for the model pipeline."""
from pathlib import Path
import xml.etree.ElementTree as ET,json
R=Path(__file__).resolve().parents[1]/'data/raw';root=ET.parse(R/'osm-map.osm').getroot()
nodes={int(x.attrib['id']):{'lon':float(x.attrib['lon']),'lat':float(x.attrib['lat'])} for x in root.findall('node')}
ways={int(x.attrib['id']):x for x in root.findall('way')};elements=[]
for e in root:
 if e.tag not in ['node','way','relation']:continue
 d={'type':e.tag,'id':int(e.attrib['id']),'tags':{x.attrib['k']:x.attrib['v'] for x in e.findall('tag')},'timestamp':e.attrib.get('timestamp'),'version':e.attrib.get('version')}
 if e.tag=='node':d.update(nodes[d['id']])
 if e.tag=='way':d['geometry']=[nodes[int(n.attrib['ref'])] for n in e.findall('nd') if int(n.attrib['ref']) in nodes]
 if e.tag=='relation':
  d['members']=[]
  for m in e.findall('member'):
   v={'type':m.attrib['type'],'ref':int(m.attrib['ref']),'role':m.attrib.get('role','')}
   if v['type']=='way' and v['ref'] in ways:v['geometry']=[nodes[int(n.attrib['ref'])] for n in ways[v['ref']].findall('nd') if int(n.attrib['ref']) in nodes]
   d['members'].append(v)
 elements.append(d)
(R/'osm-features.json').write_text(json.dumps({'version':.6,'generator':'OSM API normalized','source_url':'https://api.openstreetmap.org/api/0.6/map?bbox=113.337,23.152,113.370,23.169','elements':elements},ensure_ascii=False),encoding='utf-8')
campus=next(e for e in elements if e['type']=='relation' and e['id']==12384400)
if all(m.get('geometry') for m in campus['members'] if m['type']=='way'):
 (R/'osm-boundary.json').write_text(json.dumps({'elements':[campus]},ensure_ascii=False),encoding='utf-8')
print('Normalized',len(elements),'elements')
