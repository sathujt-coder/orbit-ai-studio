"""Reconstruct actual candidate inventory; exercise offline OSV matching controls."""
import json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import security_dependencies as d
def require(ok,msg):
    if not ok:raise ValueError(msg)
def read(path):
    raw=Path(path).read_bytes();return raw,json.loads(raw)
def main():
    sr,sast=read(sys.argv[1]);rr,retest=read(sys.argv[2]);_,http=read(sys.argv[3])
    p=Path(sys.argv[4])
    try:proposal=json.loads(p.read_bytes())
    finally:p.unlink()
    identity=dict(source_commit=os.environ['GITHUB_SHA'],run_id=os.environ['GITHUB_RUN_ID'],run_attempt=os.environ['GITHUB_RUN_ATTEMPT'])
    require(all(v[k]==x for v in (sast,retest,http) for k,x in identity.items()),'CI identity mismatch')
    require(sast['gate']==retest['gate']=='PASS' and sast['retest_sha256']==d.sha(rr),'Upstream mismatch')
    o=retest['observations'];pid,jid=o['project_id'],o['job_id'];points=o['dependency_points']
    snapshot_raw=Path(sys.argv[5]).read_bytes();snapshot_sha=d.sha(snapshot_raw)
    require(os.environ.get('ORBIT_OSV_EXPORT_SHA256')==snapshot_sha,'Official OSV snapshot digest mismatch')
    require(set(points)==set(sast['isolated'])=={'first_closed','stale','final'},'Missing isolated checkpoints')
    for k,v in points.items():
        require(v==d.evaluate(pid,jid,sast['isolated'][k],proposal,snapshot_raw,snapshot_sha),'Independent inventory mismatch')
        require(v['source'] is not None and v['advisory_status']=='NOT_ASSESSED','Missing actual source or false advisory assessment')
    require(all(http[k] is True for k in ('viewer_read','cross_project_denied','post_denied','csrf_denied')),'HTTP controls missing')
    for k in ('open','recovered','stale'):
        require(http[k]==d.evaluate(pid,jid,sast['http'][k],proposal,snapshot_raw,snapshot_sha),'HTTP mismatch')
    require(http['stale']['source'] is None and http['open']['evidence_digest']!=http['recovered']['evidence_digest'],'Stale source')
    for v in (*points.values(),*(http[k] for k in ('open','recovered','stale'))):
        require(v['state']==v['security_gate']=='BLOCK' and all(v.get(k) is False for k in d.FLAGS),'False clearance')
    synthetic=d.osv_ranges.synthetic_snapshot([dict(id='TEST-ONLY-1',affected=[dict(package=dict(ecosystem='PyPI',name='fixture-package'),versions=['1.0'])])],['PyPI:fixture-package'])
    def control(version):
        p=d.sast.cf.validate_proposal({'files':[dict(path='requirements.txt',content='fixture-package=='+version)]})
        files,_=d.sast.manifest(p);packages,_,_=d.inventory(files)
        findings,_=d.match(packages,synthetic,d.sha(synthetic));return findings
    positive=control('1.0');negative=control('2.0')
    require(len(positive)==1 and positive[0]['advisory_id']=='TEST-ONLY-1' and not negative,'Synthetic matcher controls failed')
    vulnerable,coverage=d.match([dict(ecosystem='PyPI',name='urllib3',version='1.26.4')],snapshot_raw,snapshot_sha)
    fixed,_=d.match([dict(ecosystem='PyPI',name='urllib3',version='1.26.5')],snapshot_raw,snapshot_sha)
    require(any(x['advisory_id']=='PYSEC-2021-108' for x in vulnerable),'Real PyPI range positive control missing')
    require(not any(x['advisory_id']=='PYSEC-2021-108' for x in fixed),'Real PyPI fixed-version negative control failed')
    npm_vulnerable,_=d.match([dict(ecosystem='npm',name='lodash',version='4.17.10')],snapshot_raw,snapshot_sha)
    npm_fixed,_=d.match([dict(ecosystem='npm',name='lodash',version='4.17.11')],snapshot_raw,snapshot_sha)
    require(any(x['advisory_id']=='GHSA-x5rq-j2xg-h7qm' for x in npm_vulnerable),'Real npm positive control missing')
    require(not any(x['advisory_id']=='GHSA-x5rq-j2xg-h7qm' for x in npm_fixed),'Real npm fixed-version negative control failed')
    out=dict(schema='orbit.dependency-security-acceptance.v2',**identity,gate='PASS',security_gate='BLOCK',
        sast_sha256=d.sha(sr),retest_sha256=d.sha(rr),policy=d.POLICY,policy_digest=d.pp.digest(d.POLICY),
        isolated=points,http=http,controls=dict(scope='SYNTHETIC_TEST_ONLY',positive=positive,negative=negative),
        real_advisory=dict(snapshot_sha256=snapshot_sha,coverage=coverage,positive=vulnerable,fixed_negative=fixed,
            npm_positive=npm_vulnerable,npm_fixed_negative=npm_fixed,range_engine='PEP440_AND_SEMVER'),
        real_advisory_snapshot_sha256=snapshot_sha,real_advisory_validation='PASS',
        real_advisory_coverage='NOT_ASSESSED',**d.FLAGS)
    blob=json.dumps(out,sort_keys=True,separators=(',',':')).encode()
    with Path(sys.argv[6]).open('xb') as file:file.write(blob)
    with open(os.environ['GITHUB_OUTPUT'],'a') as file:file.write('evidence_sha256='+d.sha(blob)+'\n')
if __name__=='__main__':main()
