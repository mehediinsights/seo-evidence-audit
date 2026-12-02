#!/usr/bin/env python3
"""Offline, deterministic technical SEO checks on explicitly mapped HTML files."""
import argparse
import csv
import json
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET
from evidence import valid_url, load_http, check_http, link_check, write_csv

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 1000

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titles, self.h1, self.descriptions, self.canonicals = [], [], [], []
        self.robots, self.jsonld, self.links = [], [], []
        self.images = 0
        self.missing_alt = 0
        self.capture = None
        self.buffer = []
        self.base = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('title', 'h1') or (tag == 'script' and (a.get('type') or '').lower().strip() == 'application/ld+json'):
            self.capture = tag
            self.buffer = []
        if tag == 'meta':
            name = (a.get('name') or '').lower().strip()
            if name == 'description': self.descriptions.append((a.get('content') or '').strip())
            if name in ('robots','googlebot','bingbot'): self.robots.append((name, a.get('content') or ''))
        if tag == 'link' and 'canonical' in (a.get('rel') or '').lower().split():
            self.canonicals.append((a.get('href') or '').strip())
        if tag == 'img':
            self.images += 1
            if 'alt' not in a: self.missing_alt += 1
        if tag == 'a' and a.get('href'): self.links.append(a['href'])
        if tag == 'base' and self.base is None and a.get('href'): self.base = a['href']

    def handle_data(self, data):
        if self.capture: self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag == self.capture:
            value = ''.join(self.buffer).strip()
            {'title': self.titles, 'h1': self.h1, 'script': self.jsonld}[tag].append(value)
            self.capture = None
            self.buffer = []


def http_url(value):
    return valid_url(value)

def read_bounded(path):
    if not path.is_file(): raise OSError('expected regular file')
    with path.open('rb') as f:
        raw = f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError('file exceeds 10 MiB')
    return raw.decode('utf-8')


def load_manifest(path, root):
    root = root.resolve()
    rows = []
    seen = set()
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not {'url','file'} <= set(reader.fieldnames or []): raise ValueError('manifest requires url,file columns')
        for row in reader:
            if len(rows) >= MAX_PAGES: raise ValueError('manifest exceeds 1000 pages')
            url = (row['url'] or '').strip()
            raw = (row['file'] or '').strip()
            if not http_url(url) or url in seen: raise ValueError('invalid or duplicate URL: ' + url)
            p = (root / raw).resolve()
            if not raw or Path(raw).is_absolute() or not p.is_relative_to(root) or p.suffix.lower() not in ('.html','.htm'): raise ValueError('invalid local HTML path: ' + raw)
            rows.append((url,p)); seen.add(url)
    if not rows: raise ValueError('empty manifest')
    return rows


def load_sitemap(path):
    raw = read_bounded(path)
    if '<!DOCTYPE' in raw.upper() or '<!ENTITY' in raw.upper(): raise ValueError('DTD/entity declarations not allowed')
    root = ET.fromstring(raw)
    if root.tag.split('}')[-1] != 'urlset': raise ValueError('expected a URL sitemap, not a sitemap index')
    return [n.text.strip() for n in root.findall('./{*}url/{*}loc') if n.text and n.text.strip()]


def check_page(url, path, sitemap=None, known=None, observations=None):
    result = {'url':url, 'checks':[], 'observations':{}}
    def add(rule, state, evidence): result['checks'].append({'rule':rule,'status':state,'evidence':evidence})
    try:
        p = Page(); p.feed(read_bounded(path)); p.close()
    except (OSError, UnicodeError, ValueError) as e:
        add('html_read','ERROR',type(e).__name__); return result
    add('title','PASS' if len(p.titles)==1 and p.titles[0] else 'REVIEW', {'count':len(p.titles),'values':p.titles})
    add('description','PASS' if len(p.descriptions)==1 and p.descriptions[0] else 'REVIEW', {'count':len(p.descriptions),'values':p.descriptions})
    add('h1','PASS' if len(p.h1)==1 and p.h1[0] else 'REVIEW', {'count':len(p.h1),'values':p.h1})
    try:
        document_base = urljoin(url,p.base or '')
        if not http_url(document_base): document_base = url
    except ValueError:
        document_base = url
    resolved = []
    for x in p.canonicals:
        try: resolved.append(urljoin(document_base,x) if x else '')
        except ValueError: resolved.append('')
    add('canonical','PASS' if len(resolved)==1 and resolved[0]==url else 'REVIEW', {'declared':p.canonicals,'resolved':resolved,'expected':url})
    flags = []
    for agent, value in p.robots:
        tokens = value.lower().replace(',',' ').split()
        if 'noindex' in tokens or 'none' in tokens: flags.append({'agent':agent,'value':value})
    add('meta_indexability','REVIEW' if flags else 'PASS', {'blocking_directives':flags,'scope':'HTML meta only; not HTTP headers or actual index status'})
    invalid = []
    for i, value in enumerate(p.jsonld,1):
        try:
            obj = json.loads(value,parse_constant=lambda v: (_ for _ in ()).throw(ValueError(v)))
            if not isinstance(obj,(dict,list)): invalid.append(i)
        except (ValueError, RecursionError): invalid.append(i)
    add('jsonld_syntax','REVIEW' if invalid else ('PASS' if p.jsonld else 'NA'), {'blocks':len(p.jsonld),'invalid_blocks':invalid,'scope':'syntax only, not schema validity or rich-result eligibility'})
    add('image_alt','REVIEW' if p.missing_alt else ('PASS' if p.images else 'NA'), {'images':p.images,'missing_alt_attribute':p.missing_alt,'scope':'empty alt may be appropriate; quality not assessed'})
    if sitemap is not None:
        add('sitemap_membership','PASS' if url in sitemap else 'REVIEW',{'listed':url in sitemap})
    if known is not None:
        result['checks'].append(link_check(url,document_base,p.links,known,observations))
    if observations is not None:
        result['checks'].extend(check_http(url,observations))
    result['observations']={'title':p.titles[0] if len(p.titles)==1 else None,'description':p.descriptions[0] if len(p.descriptions)==1 else None,'anchor_count':len(p.links)}
    return result


def audit(rows,sitemap=None,observations=None):
    known={u for u,p in rows}
    pages=[check_page(u,p,sitemap,known,observations) for u,p in rows]
    for key in ('title','description'):
        counts=Counter(p['observations'].get(key).casefold() for p in pages if p['observations'].get(key))
        for p in pages:
            val=p['observations'].get(key)
            if val and counts[val.casefold()]>1:
                p['checks'].append({'rule':'duplicate_'+key,'status':'REVIEW','evidence':{'matching_pages':counts[val.casefold()]}})
    counts=Counter(c['status'] for p in pages for c in p['checks'])
    return {'tool':'SEO Evidence Audit','version':'0.2.1','mode':'offline static HTML and optional captured HTTP observations','pages_checked':len(pages),'summary':dict(sorted(counts.items())),'pages':pages,'limitations':['No network requests or browser rendering.','HTTP checks assess supplied observations only, not current live responses. No robots.txt, actual index, performance, accessibility or AI citation verification.','REVIEW is a human-review candidate, not necessarily an SEO defect.']}


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',required=True,type=Path,help='directory containing your authorized HTML snapshots')
    ap.add_argument('--manifest',required=True,type=Path,help='CSV mapping url,file')
    ap.add_argument('--sitemap',type=Path,help='optional local URL sitemap XML')
    ap.add_argument('--output',type=Path,help='new JSON report path; refuses overwrite')
    ap.add_argument('--http-evidence',type=Path,help='optional captured HTTP observations JSON')
    ap.add_argument('--csv-output',type=Path,help='new CSV report path; refuses overwrite')
    args=ap.parse_args(argv)
    try:
        rows=load_manifest(args.manifest,args.root.resolve())
        if args.output and args.csv_output and args.output.resolve()==args.csv_output.resolve(): raise ValueError('JSON and CSV paths must differ')
        for p in (args.output,args.csv_output):
            if p is not None and p.exists(): raise FileExistsError(f'report already exists: {p}')
        report=audit(rows,set(load_sitemap(args.sitemap)) if args.sitemap else None,load_http(read_bounded(args.http_evidence)) if args.http_evidence else None)
        payload=json.dumps(report,indent=2,ensure_ascii=False)+'\n'
        if args.output:
            with args.output.open('x',encoding='utf-8') as f:f.write(payload)
        else:print(payload,end='')
        if args.csv_output:write_csv(report,args.csv_output)
        return 2 if report['summary'].get('ERROR') else 1 if report['summary'].get('REVIEW') else 0
    except (OSError,ValueError,ET.ParseError) as e:
        ap.exit(2,f'Input error: {e}\n')

if __name__=='__main__': raise SystemExit(main())
