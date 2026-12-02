import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from audit import audit,check_page,load_manifest,load_sitemap,main

URL='https://example.test/'
GOOD='<html><head><title>Example</title><meta name="description" content="A useful description"><link rel="canonical" href="https://example.test/"><script type="application/ld+json">{"@type":"WebPage"}</script></head><body><h1>Example</h1><img src="x" alt=""></body></html>'
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.p=self.root/'index.html';self.p.write_text(GOOD)
    def tearDown(self):self.tmp.cleanup()
    def check(self,html=GOOD):
        self.p.write_text(html);return {c['rule']:c for c in check_page(URL,self.p)['checks']}
    def test_good(self):self.assertTrue(all(c['status']=='PASS' for c in self.check().values()))
    def test_alt(self):self.assertEqual(self.check(GOOD.replace(' alt=""',''))['image_alt']['status'],'REVIEW')
    def test_noindex(self):self.assertEqual(self.check(GOOD.replace('</head>','<meta name="googlebot" content="none"></head>'))['meta_indexability']['status'],'REVIEW')
    def test_canonical(self):self.assertEqual(self.check(GOOD.replace('href="https://example.test/"','href="/other"'))['canonical']['status'],'REVIEW')
    def test_relative_canonical(self):self.assertEqual(self.check(GOOD.replace('href="https://example.test/"','href="/"'))['canonical']['status'],'PASS')
    def test_json(self):self.assertEqual(self.check(GOOD.replace('{"@type":"WebPage"}','{bad}'))['jsonld_syntax']['status'],'REVIEW')
    def test_json_nan(self):self.assertEqual(self.check(GOOD.replace('{"@type":"WebPage"}','{"x":NaN}'))['jsonld_syntax']['status'],'REVIEW')
    def test_multiple_h1(self):self.assertEqual(self.check(GOOD+'<h1>Another</h1>')['h1']['status'],'REVIEW')
    def test_missing_file(self):self.assertEqual(check_page(URL,self.root/'missing.html')['checks'][0]['status'],'ERROR')
    def test_manifest(self):
        m=self.root/'m.csv';m.write_text('url,file\nhttps://example.test/,index.html\n');self.assertEqual(load_manifest(m,self.root),[(URL,self.p.resolve())])
    def test_manifest_escape(self):
        m=self.root/'m.csv';m.write_text('url,file\nhttps://example.test/,../private.html\n');self.assertRaises(ValueError,load_manifest,m,self.root)
    def test_manifest_symlink_escape(self):
        with tempfile.TemporaryDirectory() as outside:
            target=Path(outside)/'outside.html';target.write_text(GOOD)
            (self.root/'alias.html').symlink_to(target)
            m=self.root/'m.csv';m.write_text('url,file\nhttps://example.test/,alias.html\n')
            self.assertRaises(ValueError,load_manifest,m,self.root)
    def test_duplicate_url(self):
        m=self.root/'m.csv';m.write_text('url,file\nhttps://example.test/,index.html\nhttps://example.test/,index.html\n');self.assertRaises(ValueError,load_manifest,m,self.root)
    def test_sitemap(self):
        s=self.root/'s.xml';s.write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.test/</loc></url></urlset>');self.assertEqual(load_sitemap(s),[URL])
    def test_reject_dtd(self):
        s=self.root/'s.xml';s.write_text('<!DOCTYPE urlset><urlset/>');self.assertRaises(ValueError,load_sitemap,s)
    def test_duplicate_title(self):
        r=audit([(URL,self.p),('https://example.test/two',self.p)]);self.assertTrue(any(c['rule']=='duplicate_title' for c in r['pages'][0]['checks']))
    def test_missing_sitemap(self):self.assertEqual(check_page(URL,self.p,set())['checks'][-1]['status'],'REVIEW')
    def test_cli(self):
        m=self.root/'m.csv';m.write_text('url,file\nhttps://example.test/,index.html\n');o=self.root/'out.json';self.assertEqual(main(['--root',str(self.root),'--manifest',str(m),'--output',str(o)]),0);self.assertTrue(o.exists())
if __name__=='__main__':unittest.main()
