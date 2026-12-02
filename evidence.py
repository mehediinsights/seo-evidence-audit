"""Validate explicitly supplied HTTP observations and export audit evidence safely."""
import csv
import json
import re
from datetime import datetime
from urllib.parse import urlsplit, urljoin, urldefrag

MAX_OBSERVATIONS = 1000
MAX_REDIRECTS = 10
MAX_HEADER_VALUES = 20

def valid_url(url):
    if not isinstance(url, str) or len(url) > 8192 or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        u = urlsplit(url)
        _ = u.port
        return u.scheme in ('http', 'https') and bool(u.hostname) and not u.username and not u.password and not u.fragment
    except ValueError:
        return False

def origin(url):
    p = urlsplit(url)
    return p.scheme.lower(), p.hostname.lower(), p.port or (443 if p.scheme == 'https' else 80)

def load_http(raw):
    def reject_duplicates(pairs):
        out = {}
        for key, value in pairs:
            if key in out: raise ValueError('duplicate JSON key: '+key)
            out[key] = value
        return out
    obj = json.loads(raw, object_pairs_hook=reject_duplicates)
    if not isinstance(obj, dict) or obj.get('format') != 'seo-evidence-http-v1':
        raise ValueError('expected HTTP evidence format seo-evidence-http-v1')
    records = obj.get('observations')
    if not isinstance(records, list) or len(records) > MAX_OBSERVATIONS:
        raise ValueError('invalid observation list or limit exceeded')
    out = {}
    for r in records:
        if not isinstance(r, dict): raise ValueError('invalid observation')
        u, end = r.get('url'), r.get('final_url')
        if not valid_url(u) or not valid_url(end) or u in out: raise ValueError('invalid or duplicate HTTP URL')
        at = r.get('observed_at')
        if not isinstance(at, str) or len(at) > 64: raise ValueError('invalid observed_at')
        try:
            dt = datetime.fromisoformat(at.replace('Z', '+00:00'))
            if dt.utcoffset() is None: raise ValueError()
        except ValueError: raise ValueError('observed_at must be an ISO timestamp with timezone') from None
        status = r.get('status')
        if type(status) is not int or not 100 <= status <= 599: raise ValueError('invalid HTTP status')
        chain = r.get('redirects', [])
        if not isinstance(chain, list) or len(chain) > MAX_REDIRECTS: raise ValueError('invalid redirect chain')
        current = u
        for hop in chain:
            if not isinstance(hop, dict) or hop.get('url') != current or type(hop.get('status')) is not int or hop['status'] not in (301,302,303,307,308) or not valid_url(hop.get('target')):
                raise ValueError('invalid or discontinuous redirect hop')
            current = hop['target']
        if current != end: raise ValueError('redirect chain does not end at final_url')
        headers = r.get('headers', {})
        if not isinstance(headers, dict): raise ValueError('invalid headers')
        normalized = {}
        for k, values in headers.items():
            key = k.lower()
            if not re.fullmatch(r'[a-z0-9!#$%&\'*+.^_`|~-]+',key) or key in normalized: raise ValueError('invalid or duplicate header name')
            if not isinstance(values, list) or len(values)>MAX_HEADER_VALUES or any(not isinstance(v,str) or len(v)>8192 or '\r' in v or '\n' in v for v in values): raise ValueError('invalid header values')
            normalized[key] = values
        out[u] = {'url':u,'final_url':end,'observed_at':at,'status':status,'redirects':chain,'headers':normalized}
    return out

def check_http(url, observations):
    r = observations.get(url)
    if r is None:
        return [{'rule':'http_observation','status':'NA','evidence':{'reason':'No captured observation; no request made'}}]
    status = r['status']; end = r['final_url']; chain = r['redirects']; at = r['observed_at']
    result = [{'rule':'http_status','status':'PASS' if status==200 else 'REVIEW','evidence':{'status':status,'final_url':end,'observed_at':at}},
              {'rule':'redirects','status':'PASS' if not chain and end==url else 'REVIEW','evidence':{'count':len(chain),'chain':chain,'scope':'Expected canonical URL should normally resolve directly; redirects may be intentional'}}]
    headers = r['headers']
    if 'x-robots-tag' in headers:
        values = headers['x-robots-tag']
        blocked = any(re.search(r'(?<![\w-])(?:noindex|none)(?![\w-])',v,re.I) for v in values)
        result.append({'rule':'http_indexability','status':'REVIEW' if blocked else 'PASS','evidence':{'x_robots_tag':values,'scope':'Captured header values only; not actual index status'}})
    else:
        result.append({'rule':'http_indexability','status':'NA','evidence':{'reason':'X-Robots-Tag not supplied; absence cannot be confirmed'}})
    return result

def link_check(url, base, links, known, observations):
    internal = set()
    for href in links:
        try:
            absolute = urldefrag(urljoin(base,href))[0]
            if valid_url(absolute) and origin(absolute)==origin(url): internal.add(absolute)
        except ValueError: continue
    broken, review, unobserved = [], [], []
    for target in sorted(internal):
        record = observations.get(target) if observations is not None else None
        if record is None: unobserved.append(target)
        elif record['status'] in (404,410): broken.append(target)
        elif record['status'] != 200: review.append(target)
    return {'rule':'internal_link_evidence','status':'REVIEW' if broken or review else ('PASS' if internal and not unobserved else 'NA'),
            'evidence':{'distinct_internal_urls':len(internal),'in_manifest':sum(t in known for t in internal),'captured_404_410':broken,'other_non_200':review,'unobserved':unobserved,'scope':'Exact same-origin HTML anchors only; absent evidence is not a broken link. Redirected links with a captured final 200 are not classified as broken. No requests made.'}}

def safe_cell(value):
    # Spreadsheet formula protection, including leading whitespace/control characters.
    s = str(value)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s

def write_csv(report, path):
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.writer(f)
        w.writerow(['url','rule','status','evidence_json'])
        for page in report['pages']:
            for c in page['checks']:
                w.writerow([safe_cell(page['url']),safe_cell(c['rule']),safe_cell(c['status']),safe_cell(json.dumps(c['evidence'],ensure_ascii=False,separators=(',',':')))])
