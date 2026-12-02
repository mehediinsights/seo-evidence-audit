import sys, unittest, json, tempfile, csv
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from evidence import load_http, check_http, link_check, safe_cell, write_csv, valid_url
from audit import main, check_page
U='https://example.test/'
T='https://example.test/item'
def record(url=U, status=200, **kwargs):
    return dict(url=url,final_url=url,status=status,observed_at='2026-12-02T12:00:00Z',headers={'X-Robots-Tag':[]},**kwargs)
def load(*records):return load_http(json.dumps({'format':'seo-evidence-http-v1','observations':records}))
class EvidenceTests(unittest.TestCase):
    def test_status(self):self.assertEqual(check_http(U,load(record()))[0]['status'],'PASS')
    def test_404(self):self.assertEqual(check_http(U,load(record(status=404)))[0]['status'],'REVIEW')
    def test_unobserved(self):self.assertEqual(check_http(U,{})[0]['status'],'NA')
    def test_invalid_status(self):self.assertRaises(ValueError,load,record(status=True))
    def test_invalid_time(self):
        r=record();r['observed_at']='2026-12-02';self.assertRaises(ValueError,load,r)
    def test_duplicates(self):self.assertRaises(ValueError,load,record(),record())
    def test_duplicate_json_key(self):self.assertRaises(ValueError,load_http,'{"format":"x","format":"seo-evidence-http-v1","observations":[]}')
    def test_redirect(self):
        r=record();r.update(final_url=T,redirects=[dict(url=U,status=301,target=T)])
        self.assertEqual(check_http(U,load(r))[1]['status'],'REVIEW')
    def test_broken_chain(self):
        r=record();r['final_url']=T;self.assertRaises(ValueError,load,r)
    def test_header_noindex(self):
        r=record();r['headers']={'X-Robots-Tag':['googlebot: noindex']};self.assertEqual(check_http(U,load(r))[2]['status'],'REVIEW')
    def test_header_missing(self):
        r=record();r['headers']={};self.assertEqual(check_http(U,load(r))[2]['status'],'NA')
    def test_header_injection(self):
        r=record();r['headers']={'x-robots-tag':['index\r\nfoo']};self.assertRaises(ValueError,load,r)
    def test_bad_url(self):
        for u in ['ftp://a.test/','https://u:p@a.test/','https://a.test:99999/','https://a.test/a b','https://a.test/#x']:
            self.assertFalse(valid_url(u))
    def test_link_unknown(self):
        r=link_check(U,U,['/item','#abc','https://other.test/x'],{U},None)
        self.assertEqual(r['status'],'NA');self.assertEqual(r['evidence']['unobserved'],[U,T])
    def test_link_broken(self):
        r=link_check(U,U,['/item','/item#x'],{U},load(record(T,410)))
        self.assertEqual(r['evidence']['captured_404_410'],[T]);self.assertEqual(r['status'],'REVIEW')
    def test_link_redirect_not_broken(self):
        r=record(T);r.update(final_url=U,redirects=[dict(url=T,status=301,target=U)])
        self.assertEqual(link_check(U,U,['/item'],{U},load(r))['status'],'PASS')
    def test_link_other_status(self):self.assertEqual(link_check(U,U,['/item'],{U},load(record(T,503)))['evidence']['other_non_200'],[T])
    def test_csv_formula(self):
        for s in ['=SUM(1,2)',' +1','-4','@x','\tdata']:
            self.assertTrue(safe_cell(s).startswith("'"))
    def test_csv(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'r.csv';r={'pages':[{'url':U,'checks':[{'rule':'test','status':'PASS','evidence':{'a':1}}]}]};write_csv(r,p)
            with p.open(newline='') as f:self.assertEqual(list(csv.DictReader(f))[0]['rule'],'test')
            self.assertRaises(FileExistsError,write_csv,r,p)
    def test_malformed_canonical(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'index.html';p.write_text('<link rel="canonical" href="https://[bad/">')
            result=check_page(U,p)
            self.assertEqual(next(c['status'] for c in result['checks'] if c['rule']=='canonical'),'REVIEW')
    def test_cli_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'index.html').write_text('<title>A</title><meta name="description" content="A"><h1>A</h1><link rel="canonical" href="/">');(p/'manifest.csv').write_text(f'url,file\n{U},index.html\n');(p/'http.json').write_text(json.dumps({'format':'seo-evidence-http-v1','observations':[record()]}))
            self.assertEqual(main(['--root',d,'--manifest',str(p/'manifest.csv'),'--http-evidence',str(p/'http.json'),'--output',str(p/'report.json'),'--csv-output',str(p/'report.csv')]),0)
            self.assertEqual(json.loads((p/'report.json').read_text())['version'],'0.2.1');self.assertTrue((p/'report.csv').exists())
if __name__=='__main__':unittest.main()
