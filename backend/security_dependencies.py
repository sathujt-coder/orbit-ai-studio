"""Bounded offline dependency inventory and OSV explicit-version matching.

No package installation, network, candidate execution, or clearance.
The operator must provision a trusted local advisory export separately.
"""
import hashlib
import json
import os
import re
import stat
from pathlib import PurePosixPath
import security_sast as sast
pp=sast.pp
FLAGS=dict(sast.FLAGS,dependency_waiver_authorized=False)
POLICY=dict(version='orbit-offline-osv-explicit-v1',ecosystems=['PyPI','npm'],
            max_packages=512,max_advisories=10000,max_database_bytes=8_000_000,
            transitive_coverage='NOT_VERIFIED',range_coverage='NOT_VERIFIED',freshness='NOT_VERIFIED',
            requirement_id='SR10')
NAME=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z')
NPM=re.compile(r'(?:@[a-z0-9][a-z0-9._-]{0,63}/)?[a-z0-9][a-z0-9._-]{0,127}\Z')
VERSION=re.compile(r'[0-9][A-Za-z0-9.+!_-]{0,79}\Z')
ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z')
def sha(raw):return hashlib.sha256(raw).hexdigest()
def strict_json(raw):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError('Duplicate JSON key')
            result[k]=v
        return result
    return json.loads(raw,object_pairs_hook=pairs)
def package(ecosystem,name,version):
    if ecosystem not in POLICY['ecosystems'] or not isinstance(name,str) or not isinstance(version,str):
        raise ValueError('Unsupported package')
    if not (NAME if ecosystem=='PyPI' else NPM).fullmatch(name) or not VERSION.fullmatch(version):
        raise ValueError('Unsupported name or nonexact version')
    if ecosystem=='PyPI':name=re.sub(r'[-_.]+','-',name).lower()
    return dict(ecosystem=ecosystem,name=name,version=version)
def inventory(files):
    packages={}; blockers=set(); manifests=[]
    def add(ecosystem,name,version,path):
        p=package(ecosystem,name,version);key=(p['ecosystem'],p['name'],p['version'])
        if key not in packages:packages[key]=dict(**p,paths=[])
        if path not in packages[key]['paths']:packages[key]['paths'].append(path)
        if len(packages)>POLICY['max_packages']:raise ValueError('Package limit')
    for file in files:
        path=file['path'];name=PurePosixPath(path).name;content=file['content']
        if name=='requirements.txt' or name.startswith('requirements-') and name.endswith('.txt'):
            manifests.append(dict(path=path,sha256=file['sha256'],format='pip-exact'))
            for line in content.splitlines():
                line=line.strip()
                if not line or line.startswith('#'):continue
                m=re.fullmatch(r'([A-Za-z0-9][A-Za-z0-9._-]{0,127})==([0-9][A-Za-z0-9.+!_-]{0,79})(?:\s+#.*)?',line)
                if not m:blockers.add('UNSUPPORTED_REQUIREMENT');continue
                add('PyPI',*m.groups(),path)
        elif name=='package-lock.json':
            manifests.append(dict(path=path,sha256=file['sha256'],format='npm-lock-v2-v3'))
            lock=strict_json(content)
            if type(lock.get('lockfileVersion')) is not int or lock['lockfileVersion'] not in (2,3) or not isinstance(lock.get('packages'),dict):
                raise ValueError('Unsupported npm lock')
            if '' not in lock['packages']:raise ValueError('Missing npm root')
            for loc,row in lock['packages'].items():
                if loc=='':continue
                if not isinstance(row,dict) or row.get('link') or not loc.startswith('node_modules/') or not row.get('version'):
                    blockers.add('UNSUPPORTED_NPM_ENTRY');continue
                derived=loc.rsplit('node_modules/',1)[-1]
                if row.get('name',derived)!=derived:
                    blockers.add('NPM_ALIAS_UNVERIFIED');continue
                if not isinstance(row.get('integrity'),str) or not row['integrity'].startswith(('sha512-','sha384-','sha256-')):
                    blockers.add('NPM_INTEGRITY_MISSING')
                add('npm',derived,row['version'],path)
        elif name in ('package.json','pyproject.toml','Pipfile','Pipfile.lock','poetry.lock','uv.lock','yarn.lock','pnpm-lock.yaml','pubspec.yaml','pubspec.lock','setup.py','setup.cfg') or name.startswith('requirements'):
            blockers.add('MANIFEST_RECONCILIATION_UNVERIFIED')
    if not manifests:blockers.add('NO_SUPPORTED_DEPENDENCY_MANIFEST')
    if not packages:blockers.add('EMPTY_OR_UNKNOWN_INVENTORY')
    # No claim of complete transitive/runtime dependencies, even with a lock.
    blockers.add('TRANSITIVE_AND_RUNTIME_COVERAGE_NOT_VERIFIED')
    return sorted(packages.values(),key=lambda x:(x['ecosystem'],x['name'],x['version'])),manifests,sorted(blockers)
def load_database(path,expected):
    # Only operator-controlled configuration, never HTTP parameters or candidate paths.
    if not path or not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected):raise ValueError('Missing advisory configuration')
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as file:
        st=os.fstat(file.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size>POLICY['max_database_bytes']:raise ValueError('Invalid advisory file')
        raw=file.read(POLICY['max_database_bytes']+1)
    if len(raw)>POLICY['max_database_bytes'] or sha(raw)!=expected:raise ValueError('Advisory digest mismatch')
    return raw
def match(packages,raw,expected):
    if len(raw)>POLICY['max_database_bytes'] or sha(raw)!=expected:raise ValueError('Advisory digest mismatch')
    db=strict_json(raw)
    if not isinstance(db,list) or not db or len(db)>POLICY['max_advisories']:raise ValueError('Invalid advisory inventory')
    findings=set();seen=set();ranges=False
    keys={(p['ecosystem'],p['name'],p['version']) for p in packages}
    for record in db:
        aid=record['id']
        if not isinstance(aid,str) or not ID.fullmatch(aid) or aid in seen:raise ValueError('Invalid advisory identifier')
        seen.add(aid)
        if record.get('withdrawn'):continue
        if not isinstance(record['affected'],list) or not record['affected']:raise ValueError('Missing affected inventory')
        for affected in record['affected']:
            pkg=affected['package'];ec=pkg['ecosystem']
            if ec not in POLICY['ecosystems']:continue
            p=package(ec,pkg['name'],'0')
            versions=affected.get('versions',[])
            if not isinstance(versions,list) or any(not isinstance(v,str) for v in versions):raise ValueError('Invalid affected versions')
            if affected.get('ranges'):ranges=True
            if not versions and not affected.get('ranges'):raise ValueError('Incomplete affected inventory')
            for k in keys:
                if k[:2]==(ec,p['name']) and k[2] in versions:findings.add((*k,aid))
    return [dict(ecosystem=e,name=n,version=v,advisory_id=i,requirement_id='SR10') for e,n,v,i in sorted(findings)],ranges
def evaluate(pid,jid,scan,proposal,raw=None,expected=None):
    out=dict(schema='orbit.dependency-security.v1',project_id=pid,job_id=jid,state='BLOCK',security_gate='BLOCK',
        source=None,policy_digest=pp.digest(POLICY),inventory_status='NOT_ASSESSED',advisory_status='NOT_ASSESSED',
        inventory=[],manifests=[],findings=[],blockers=['INVALID_OR_MISSING_SOURCE'],database_digest=None,**FLAGS)
    try:
        if (scan['schema']!='orbit.security-sast.v1' or (scan['project_id'],scan['job_id'])!=(pid,jid)
            or scan['security_gate']!='BLOCK' or scan['evidence_digest']!=pp.digest({k:v for k,v in scan.items() if k!='evidence_digest'})
            or any(scan.get(k) is not False for k in sast.FLAGS) or scan['policy_digest']!=pp.digest(sast.POLICY)):
            raise ValueError('Invalid SAST evidence')
        src=scan['source'];files,digest=sast.manifest(proposal)
        if not src or src['candidate_digest']!=digest or not all(sast.security.registry.hex_digest(src[k]) for k in ('candidate_digest','threat_model_digest','security_evidence_digest','execution_digest','retest_digest')):
            raise ValueError('Source mismatch')
        out['source']=dict(candidate_digest=digest,sast_digest=scan['evidence_digest'],threat_model_digest=src['threat_model_digest'],execution_digest=src['execution_digest'])
        out['inventory'],out['manifests'],out['blockers']=inventory(files)
        out['inventory_status']='DECLARED_EXACT_VERSIONS' if out['inventory'] else 'UNKNOWN'
        if raw is None:
            out['blockers'].append('ADVISORY_DATABASE_UNAVAILABLE')
        else:
            out['findings'],ranges=match(out['inventory'],raw,expected)
            out['database_digest']=expected
            out['advisory_status']='MATCHES_FOUND' if out['findings'] else 'NO_EXPLICIT_VERSION_MATCHES'
            out['blockers'].append('ADVISORY_FRESHNESS_AND_COMPLETENESS_NOT_VERIFIED')
            out['blockers'].append('VERSION_RANGE_EVALUATION_NOT_SUPPORTED')
            if ranges:out['blockers'].append('ADVISORY_CONTAINS_UNEVALUATED_RANGES')
            if out['findings']:out['blockers'].append('VULNERABILITY_MATCHES')
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError,RecursionError,OSError):
        out['inventory_status']='BLOCK';out['advisory_status']='BLOCK';out['blockers']=['INVALID_OR_INCOMPLETE_INPUT']
    out['blockers']=sorted(set(out['blockers']))
    out['evidence_digest']=pp.digest(out)
    return out
def view(c,db,pid,jid):
    if not c.in_transaction:raise ValueError('Consistent transaction required')
    try:
        _,_,proposal,_=sast.security.runner.current(c,db,pid,jid)
        scan=sast.view(c,db,pid,jid)
        path=os.environ.get('ORBIT_OSV_EXPORT','');expected=os.environ.get('ORBIT_OSV_EXPORT_SHA256','')
        if path or expected:
            try:raw=load_database(path,expected)
            except (OSError,ValueError):raw=b''
        else:raw=None
        return evaluate(pid,jid,scan,proposal,raw,expected)
    except sast.security.ERRORS:
        return evaluate(pid,jid,{}, {})
