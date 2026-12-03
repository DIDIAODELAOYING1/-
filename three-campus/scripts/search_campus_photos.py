"""Find name matches in public school indexes and queue candidates for visual review."""
import argparse
from collections import defaultdict
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser


INDEXES=('https://115.scau.edu.cn/xqtj/list.htm','https://scau.edu.cn/xywhlx/list.htm',
         'https://scau.edu.cn/djszlx/list.htm','https://lib.scau.edu.cn/grgm/list.htm')
AGENT='SCAU-Campus-Reference-Index/1.0'


class Index(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url=url
        self.anchor=None
        self.entries=[]

    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=='a':
            self.anchor=(urljoin(self.url,attrs.get('href','')),[attrs.get('title','')],[])
        if tag=='img' and self.anchor:
            self.anchor[1].extend([attrs.get('alt',''),attrs.get('title','')])
            if attrs.get('src'):
                self.anchor[2].append(urljoin(self.url,attrs['src']))

    def handle_data(self,data):
        if self.anchor:
            self.anchor[1].append(data.strip())

    def handle_endtag(self,tag):
        if tag=='a' and self.anchor:
            href,parts,images=self.anchor
            text=' '.join(part for part in parts if part).strip()
            host=urlsplit(href).hostname or ''
            if text and (host=='scau.edu.cn' or host.endswith('.scau.edu.cn')):
                self.entries.append((href,text,images))
            self.anchor=None


def load_index(url):
    robot_url=urljoin(url,'/robots.txt')
    rules=RobotFileParser(robot_url)
    try:
        with urlopen(Request(robot_url,headers={'User-Agent':AGENT}),timeout=10) as response:
            rules.parse(response.read(100_000).decode('utf8',errors='replace').splitlines())
        if not rules.can_fetch(AGENT,url):
            return [],'robots.txt 排除'
    except HTTPError as error:
        if error.code!=404:
            return [],f'robots.txt HTTP {error.code}'
    except (URLError, TimeoutError):
        return [],'robots.txt 暂不可访问'
    try:
        with urlopen(Request(url,headers={'User-Agent':AGENT}),timeout=12) as response:
            parser=Index(response.url)
            parser.feed(response.read(3_000_000).decode(response.headers.get_content_charset() or 'utf8',errors='replace'))
    except (URLError, TimeoutError):
        return [],'站点暂不可访问'
    return parser.entries,'已扫描公开索引'


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('output',type=Path)
    dest=cli.parse_args().output
    inventory=json.loads((dest/'建筑名称数据库.json').read_text(encoding='utf8'))
    names=defaultdict(set)
    for row in inventory:
        if row['building_name']:
            for name in [row['building_name'],*row['alias']]:
                if len(name)>=3 and name not in ('华南农业大学','五山'):
                    names[name].add(row['building_id'])
    matches={}
    scans=[]
    for url in INDEXES:
        entries,status=load_index(url)
        scans.append({'url':url,'status':status,'links_read':len(entries)})
        for href,title,images in entries:
            if len(title)>130:
                continue
            date=re.search(r'/(20\d{2})/(\d{2})(\d{2})/',href)
            published='-'.join(date.groups()) if date else None
            hits=set().union(*(ids for name,ids in names.items() if name in title))
            if (published and published<'2024-12-03') or not hits:
                continue
            for bid in sorted(hits):
                matches.setdefault((bid,href),dict(building_id=bid,title=title,url=href,published_candidate=published,
                    captured=None,angle=None,index=url,candidate_thumbnails=images,status='仅索引命中 · 待核对逐张照片'))
    report=dict(scans=scans,candidates=list(matches.values()))
    (dest/'官方照片检索候选.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    print('CAMPUS_PHOTO_INDEX',scans,len(matches),flush=True)


if __name__=='__main__':
    main()
