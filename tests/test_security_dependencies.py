import json
import sqlite3
import unittest
import tempfile
from pathlib import Path
import security_dependencies as d
import auth_policy
class DependencySecurityTests(unittest.TestCase):
    def proposal(self,files):
        return d.sast.cf.validate_proposal({'files':[dict(path=k,content=v) for k,v in files.items()]})
    def scan(self,p):
        _,digest=d.sast.manifest(p)
        v=dict(schema='orbit.security-sast.v1',project_id='p',job_id='j',security_gate='BLOCK',policy_digest=d.pp.digest(d.sast.POLICY),
            source=dict(candidate_digest=digest,**dict.fromkeys(('threat_model_digest','security_evidence_digest','execution_digest','retest_digest'),'a'*64)),**d.sast.FLAGS)
        v['evidence_digest']=d.pp.digest(v);return v
    def db(self,version='1.0',ranges=None):
        affected=dict(package=dict(ecosystem='PyPI',name='example-pkg'),versions=[version])
        if ranges:affected['ranges']=ranges
        raw=d.osv_ranges.synthetic_snapshot([dict(id='TEST-ONLY-1',affected=[affected])],['PyPI:example-pkg']);return raw,d.sha(raw)
    def evaluate(self,files,raw=None,h=None):
        p=self.proposal(files);return d.evaluate('p','j',self.scan(p),p,raw,h)
    def test_no_manifest_blocks(self):
        v=self.evaluate({'main.py':'x=1'});self.assertIn('NO_SUPPORTED_DEPENDENCY_MANIFEST',v['blockers']);self.assertEqual(v['state'],'BLOCK')
    def test_exact_pypi_normalization(self):
        v=self.evaluate({'requirements.txt':'Example_Pkg==1.0\n'});self.assertEqual(v['inventory'][0]['name'],'example-pkg')
    def test_unpinned_blocks(self):
        self.assertIn('UNSUPPORTED_REQUIREMENT',self.evaluate({'requirements.txt':'foo>=1'} )['blockers'])
    def test_direct_url_blocks(self):
        self.assertIn('UNSUPPORTED_REQUIREMENT',self.evaluate({'requirements.txt':'foo @ https://example.invalid/a'})['blockers'])
    def test_npm_transitive_inventory(self):
        lock=dict(lockfileVersion=3,packages={'':{},'node_modules/foo':dict(version='1.2.3',integrity='sha512-test'),'node_modules/foo/node_modules/bar':dict(version='2.0.0',integrity='sha512-test')})
        v=self.evaluate({'package-lock.json':json.dumps(lock)});self.assertEqual({x['name'] for x in v['inventory']},{'foo','bar'})
    def test_npm_link_rejected(self):
        lock=dict(lockfileVersion=3,packages={'':{},'node_modules/foo':dict(link=True,version='1.0.0')})
        self.assertIn('UNSUPPORTED_NPM_ENTRY',self.evaluate({'package-lock.json':json.dumps(lock)})['blockers'])
    def test_npm_integrity_missing(self):
        lock=dict(lockfileVersion=3,packages={'':{},'node_modules/foo':dict(version='1.0.0')})
        self.assertIn('NPM_INTEGRITY_MISSING',self.evaluate({'package-lock.json':json.dumps(lock)})['blockers'])
    def test_duplicate_json_rejected(self):
        self.assertEqual(self.evaluate({'package-lock.json':'{"lockfileVersion":3,"lockfileVersion":2,"packages":{}}'})['inventory_status'],'BLOCK')
    def test_database_missing(self):
        self.assertIn('ADVISORY_DATABASE_UNAVAILABLE',self.evaluate({'requirements.txt':'example-pkg==1.0'})['blockers'])
    def test_positive_advisory(self):
        raw,h=self.db();v=self.evaluate({'requirements.txt':'example-pkg==1.0'},raw,h)
        self.assertEqual(v['advisory_status'],'MATCHES_FOUND');self.assertEqual(v['findings'][0]['advisory_id'],'TEST-ONLY-1')
        self.assertEqual(v['security_gate'],'BLOCK')
    def test_nonmatch_not_clearance(self):
        raw,h=self.db();v=self.evaluate({'requirements.txt':'example-pkg==2.0'},raw,h)
        self.assertEqual(v['advisory_status'],'NO_EXPLICIT_VERSION_MATCHES');self.assertEqual(v['state'],'BLOCK')
        self.assertTrue(all(v[k] is False for k in d.FLAGS))
    def test_range_not_silently_passed(self):
        raw,h=self.db(ranges=[dict(type='ECOSYSTEM',events=[dict(introduced='0')])])
        self.assertEqual(self.evaluate({'requirements.txt':'example-pkg==2.0'},raw,h)['range_coverage'],'SUPPORTED_RANGES_EVALUATED')
    def test_bad_database_hash(self):
        raw,h=self.db();self.assertEqual(self.evaluate({'requirements.txt':'example-pkg==1.0'},raw,'0'*64)['advisory_status'],'BLOCK')
    def test_empty_database_blocks(self):
        raw=d.osv_ranges.synthetic_snapshot([],['PyPI:example-pkg']);self.assertEqual(self.evaluate({'requirements.txt':'example-pkg==1.0'},raw,d.sha(raw))['advisory_status'],'BLOCK')
    def test_tampered_source(self):
        p=self.proposal({'requirements.txt':'example-pkg==1.0'});v=self.scan(p);p['files'][0]['content']='foo==2'
        self.assertIsNone(d.evaluate('p','j',v,p)['source'])
    def test_foreign_scope(self):
        p=self.proposal({'main.py':'x=1'});self.assertIsNone(d.evaluate('other','j',self.scan(p),p)['source'])
    def test_no_source_leak(self):
        v=self.evaluate({'requirements.txt':'private-token-value @ https://example.invalid/'})
        self.assertNotIn('private-token-value',str(v))
    def test_local_database_digest_and_symlink(self):
        raw,h=self.db()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'db';p.write_bytes(raw);self.assertEqual(d.load_database(str(p),h),raw)
            link=Path(tmp)/'link';link.symlink_to(p)
            with self.assertRaises(OSError):d.load_database(str(link),h)
    def test_read_only(self):
        path='/api/projects/p/engineering/dependency-security/j'
        self.assertEqual(auth_policy.scope(None,'GET',path),('p','read'));self.assertIsNone(auth_policy.scope(None,'POST',path))
    def test_transaction_required(self):
        with sqlite3.connect(':memory:') as c:
            with self.assertRaises(ValueError):d.view(c,'unused','p','j')
