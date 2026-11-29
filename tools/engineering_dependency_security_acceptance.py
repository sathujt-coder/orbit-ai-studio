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
    require(set(points)==set(sast['isolated'])=={'first_closed','stale','final'},'Missing isolated checkpoints')
    for k,v in points.items():
        require(v==d.evaluate(pid,jid,sast['isolated'][k],proposal),'Independent inventory mismatch')
        require(v['source'] is not None and v['advisory_status']=='NOT_ASSESSED','Missing actual source or false advisory assessment')
    require(all(http[k] is True for k in ('viewer_read','cross_project_denied','post_denied','csrf_denied')),'HTTP controls missing')
    for k in ('open','recovered','stale'):
        require(http[k]==d.evaluate(pid,jid,sast['http'][k],proposal),'HTTP mismatch')
    require(http['stale']['source'] is None and http['open']['evidence_digest']!=http['recovered']['evidence_digest'],'Stale source')
    for v in (*points.values(),*(http[k] for k in ('open','recovered','stale'))):
        require(v['state']==v['security_gate']=='BLOCK' and all(v.get(k) is False for k in d.FLAGS),'False clearance')
    # Explicitly synthetic advisory: exercise the engine, never represent it as a CVE feed.
    raw=json.dumps([dict(id='TEST-ONLY-1',affected=[dict(package=dict(ecosystem='PyPI',name='fixture-package'),versions=['1.0'])])]).encode()
    def control(version):
        p=d.sast.cf.validate_proposal({'files':[dict(path='requirements.txt',content='fixture-package=='+version)]})
        files,_=d.sast.manifest(p);packages,_,_=d.inventory(files)
        findings,_=d.match(packages,raw,d.sha(raw));return findings
    positive=control('1.0');negative=control('2.0')
    require(len(positive)==1 and positive[0]['advisory_id']=='TEST-ONLY-1' and not negative,'Advisory matching controls failed')
    out=dict(schema='orbit.dependency-security-acceptance.v1',**identity,gate='PASS',security_gate='BLOCK',
        sast_sha256=d.sha(sr),retest_sha256=d.sha(rr),policy=d.POLICY,policy_digest=d.pp.digest(d.POLICY),
        isolated=points,http=http,controls=dict(scope='SYNTHETIC_TEST_ONLY',positive=positive,negative=negative),
        real_advisory_coverage='NOT_ASSESSED',**d.FLAGS)
    blob=json.dumps(out,sort_keys=True,separators=(',',':')).encode()
    with Path(sys.argv[5]).open('xb') as file:file.write(blob)
    with open(os.environ['GITHUB_OUTPUT'],'a') as file:file.write('evidence_sha256='+d.sha(blob)+'\n')
if __name__=='__main__':main()
