"""Offline OSV snapshot validation and range-aware version matching (stdlib only)."""
import datetime as dt, hashlib, json, re
SOURCE_BASE="https://storage.googleapis.com/osv-vulnerabilities"
MAX_AGE_SECONDS=7*86400
MAX_SOURCE_AGE_SECONDS=30*86400
MAX_RECORDS=10000
MAX_BYTES=8_000_000
_PEP=re.compile(r"^v?(?:(\d+)!)?(\d+(?:\.\d+)*)(?:(a|b|c|rc|alpha|beta|pre|preview)(\d+)?)?(?:[-_.]?post[-_.]?(\d+))?(?:[-_.]?dev[-_.]?(\d+))?(?:\+([a-z0-9]+(?:[-_.][a-z0-9]+)*))?$",re.I)
_SEMVER=re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$")
_HEX=re.compile(r"[0-9a-f]{64}\Z")
_ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
def sha(raw):return hashlib.sha256(raw).hexdigest()
def strict_json(raw):
    def pairs(items):
        out={}
        for k,v in items:
            if k in out:raise ValueError("Duplicate JSON key")
            out[k]=v
        return out
    return json.loads(raw,object_pairs_hook=pairs)
def _date(value):
    if not isinstance(value,str):raise ValueError("Missing timestamp")
    try:result=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
    except ValueError as exc:raise ValueError("Invalid timestamp") from exc
    if result.tzinfo is None:raise ValueError("Timestamp must include timezone")
    return result.astimezone(dt.timezone.utc)
def _pep440(value):
    if not isinstance(value,str) or len(value)>128:raise ValueError("Unsupported PEP 440 version")
    m=_PEP.fullmatch(value.lower())
    if not m:raise ValueError("Unsupported PEP 440 version")
    epoch=int(m.group(1) or 0);release=[int(x) for x in m.group(2).split(".")]
    while len(release)>1 and release[-1]==0:release.pop()
    tag=m.group(3);serial=int(m.group(4) or 0)
    if tag:pre=(1,{"a":0,"alpha":0,"b":1,"beta":1,"c":2,"rc":2,"pre":2,"preview":2}[tag],serial)
    elif m.group(6) is not None and m.group(5) is None:pre=(0,0,0)
    else:pre=(2,0,0)
    post=(0,int(m.group(5))) if m.group(5) is not None else (-1,0)
    dev=(0,int(m.group(6))) if m.group(6) is not None else (1,0)
    local=None
    if m.group(7):
        local=tuple((1,int(x)) if x.isdigit() else (0,x) for x in re.split(r"[-_.]",m.group(7).lower()))
    return epoch,tuple(release),pre,post,dev,((-1,) if local is None else (0,*local))
def _semver(value):
    if not isinstance(value,str) or len(value)>128:raise ValueError("Unsupported SemVer version")
    m=_SEMVER.fullmatch(value)
    if not m:raise ValueError("Unsupported SemVer version")
    pre=[]
    if m.group(4):
        for part in m.group(4).split("."):
            if part.isdigit():
                if len(part)>1 and part[0]=="0":raise ValueError("Invalid SemVer numeric prerelease")
                pre.append((0,int(part)))
            else:pre.append((1,part))
    return int(m.group(1)),int(m.group(2)),int(m.group(3)),tuple(pre)
def _cmp(ecosystem,kind,left,right):
    if left=="0":return -1
    if right=="0":return 1
    if kind=="SEMVER" or ecosystem=="npm":
        a,b=_semver(left),_semver(right)
        if a[:3]!=b[:3]:return (a[:3]>b[:3])-(a[:3]<b[:3])
        if not a[3] and b[3]:return 1
        if a[3] and not b[3]:return -1
        for x,y in zip(a[3],b[3]):
            if x!=y:return (x>y)-(x<y)
        return (len(a[3])>len(b[3]))-(len(a[3])<len(b[3]))
    if ecosystem=="PyPI":
        a,b=_pep440(left),_pep440(right);return (a>b)-(a<b)
    raise ValueError("Unsupported ecosystem range")
def _version_list_match(ecosystem,version,item):
    if not isinstance(item,str):raise ValueError("Invalid OSV version")
    # OSV wildcard branch labels are not exact package versions; use a supported range or block.
    if "*" in item:return False
    return _cmp(ecosystem,"ECOSYSTEM",version,item)==0
def _range_contains(ecosystem,version,record):
    kind=record.get("type")
    if kind=="GIT":return None
    if kind not in ("ECOSYSTEM","SEMVER"):raise ValueError("Unsupported OSV range type")
    events=record.get("events")
    if not isinstance(events,list) or not events or len(events)>256:raise ValueError("Invalid OSV range events")
    active=None;found=False
    for event in events:
        if not isinstance(event,dict) or len(event)!=1:raise ValueError("Invalid OSV event")
        event_type,boundary=next(iter(event.items()))
        if event_type not in ("introduced","fixed","last_affected","limit") or not isinstance(boundary,str):raise ValueError("Invalid OSV event")
        if event_type=="introduced":
            if active is not None:raise ValueError("Overlapping OSV intervals")
            if boundary!="0":_cmp(ecosystem,kind,boundary,boundary)
            active=boundary;continue
        if active is None:raise ValueError("OSV interval closes before introduction")
        lower=_cmp(ecosystem,kind,version,active)>=0
        upper_cmp=None if event_type=="limit" and boundary=="*" else _cmp(ecosystem,kind,version,boundary)
        upper=True if upper_cmp is None else (upper_cmp<0 if event_type in ("fixed","limit") else upper_cmp<=0)
        found=found or (lower and upper);active=None
    if active is not None:found=found or _cmp(ecosystem,kind,version,active)>=0
    return found
def _snapshot(raw,expected,now=None):
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES or not isinstance(expected,str) or not _HEX.fullmatch(expected):raise ValueError("Invalid OSV snapshot bytes")
    if sha(raw)!=expected:raise ValueError("OSV snapshot digest mismatch")
    doc=strict_json(raw)
    if not isinstance(doc,dict) or doc.get("schema")!="orbit.osv.snapshot.v1":raise ValueError("Unsupported OSV snapshot schema")
    generated=_date(doc.get("generated_at"));now=now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:raise ValueError("Clock must be timezone aware")
    age=(now.astimezone(dt.timezone.utc)-generated).total_seconds()
    if age < -300 or age>MAX_AGE_SECONDS:raise ValueError("OSV snapshot expired or future dated")
    scopes=doc.get("packages")
    if not isinstance(scopes,list) or not scopes or len(scopes)>512 or len(scopes)!=len(set(scopes)):raise ValueError("Invalid OSV package scope")
    sources=doc.get("sources")
    if not isinstance(sources,dict):raise ValueError("Missing OSV source provenance")
    ecosystems=set()
    for scope in scopes:
        if not isinstance(scope,str) or ":" not in scope:raise ValueError("Invalid package scope")
        ecosystem,name=scope.split(":",1)
        if ecosystem not in ("PyPI","npm") or not name:raise ValueError("Unsupported package scope")
        ecosystems.add(ecosystem)
    for ecosystem in ecosystems:
        source=sources.get(ecosystem);url=SOURCE_BASE+"/"+ecosystem+"/all.zip"
        if not isinstance(source,dict) or source.get("url")!=url:raise ValueError("Untrusted OSV source")
        if not isinstance(source.get("archive_sha256"),str) or not _HEX.fullmatch(source["archive_sha256"]):raise ValueError("Missing OSV archive digest")
        modified=_date(source.get("last_modified"));source_age=(now.astimezone(dt.timezone.utc)-modified).total_seconds()
        if source_age < -300 or source_age>MAX_SOURCE_AGE_SECONDS:raise ValueError("OSV source export is stale")
        if not isinstance(source.get("etag"),str) or not source["etag"]:raise ValueError("Missing OSV source ETag")
    records=doc.get("records")
    if not isinstance(records,list) or not records or len(records)>MAX_RECORDS:raise ValueError("Invalid OSV record inventory")
    seen=set()
    for record in records:
        if not isinstance(record,dict) or not isinstance(record.get("id"),str) or not _ID.fullmatch(record["id"]) or record["id"] in seen:raise ValueError("Invalid or duplicate OSV record")
        seen.add(record["id"])
        if not isinstance(record.get("affected"),list):raise ValueError("Missing OSV affected packages")
        if record.get("modified") and _date(record["modified"])>generated+dt.timedelta(minutes=5):raise ValueError("OSV record modified after snapshot")
    return doc,dict(generated_at=doc["generated_at"],age_seconds=max(0,int(age)),
        sources={k:dict(archive_sha256=v["archive_sha256"],last_modified=v["last_modified"],etag=v["etag"]) for k,v in sources.items() if k in ecosystems},
        package_scope=sorted(scopes))
def match(packages,raw,expected,now=None):
    doc,meta=_snapshot(raw,expected,now);blockers=[]
    if not packages:return [],dict(snapshot=meta,range_coverage="NOT_ASSESSED",blockers=["EMPTY_OR_UNKNOWN_INVENTORY"])
    keys=set()
    for item in packages:
        if not isinstance(item,dict):raise ValueError("Invalid dependency inventory")
        ecosystem,name,version=item.get("ecosystem"),item.get("name"),item.get("version")
        if ecosystem not in ("PyPI","npm") or not isinstance(name,str) or not isinstance(version,str):raise ValueError("Invalid dependency inventory")
        if ecosystem=="PyPI":name=re.sub(r"[-_.]+","-",name).lower();_pep440(version)
        else:name=name.lower();_semver(version)
        keys.add((ecosystem,name,version))
    scopes=set()
    for scope in doc["packages"]:
        ecosystem,name=scope.split(":",1)
        if ecosystem=="PyPI":name=re.sub(r"[-_.]+","-",name).lower()
        else:name=name.lower()
        scopes.add((ecosystem,name))
    missing=sorted({(e,n) for e,n,_ in keys}-scopes)
    if missing:blockers.append("PACKAGE_OUTSIDE_SNAPSHOT_SCOPE")
    findings=set();unresolved=set()
    for record in doc["records"]:
        if record.get("withdrawn"):continue
        for affected in record["affected"]:
            if not isinstance(affected,dict) or not isinstance(affected.get("package"),dict):raise ValueError("Invalid OSV affected package")
            pkg=affected["package"];ecosystem,name=pkg.get("ecosystem"),pkg.get("name")
            if ecosystem not in ("PyPI","npm") or not isinstance(name,str):continue
            name=re.sub(r"[-_.]+","-",name).lower() if ecosystem=="PyPI" else name.lower()
            candidates=[key for key in keys if key[:2]==(ecosystem,name)]
            if not candidates:continue
            versions=affected.get("versions",[]);ranges=affected.get("ranges",[])
            if not isinstance(versions,list) or not isinstance(ranges,list):raise ValueError("Invalid OSV affected version data")
            if not versions and not ranges:unresolved.add("OSV_AFFECTED_VERSION_DATA_MISSING")
            supported_ranges=any(isinstance(r,dict) and r.get("type") in ("ECOSYSTEM","SEMVER") for r in ranges)
            exact_versions=[v for v in versions if isinstance(v,str) and "*" not in v]
            if any(isinstance(v,str) and "*" in v for v in versions) and not exact_versions and not supported_ranges:
                unresolved.add("WILDCARD_VERSION_WITHOUT_RANGE")
            for e,n,version in candidates:
                try:exact=any(_version_list_match(e,version,item) for item in exact_versions)
                except ValueError:unresolved.add("UNSUPPORTED_OSV_VERSION");exact=False
                ranged=False
                for version_range in ranges:
                    if not isinstance(version_range,dict):unresolved.add("INVALID_OSV_RANGE");continue
                    if version_range.get("type")=="GIT":
                        if not versions:unresolved.add("GIT_RANGE_WITHOUT_ENUMERATED_VERSIONS")
                        continue
                    try:ranged=ranged or bool(_range_contains(e,version,version_range))
                    except ValueError:unresolved.add("UNSUPPORTED_OR_INVALID_OSV_RANGE")
                if exact or ranged:findings.add((e,n,version,record["id"]))
    blockers.extend(sorted(unresolved))
    return [dict(ecosystem=e,name=n,version=v,advisory_id=aid,requirement_id="SR10") for e,n,v,aid in sorted(findings)],dict(
        snapshot=meta,range_coverage="PARTIAL" if unresolved else "SUPPORTED_RANGES_EVALUATED",blockers=sorted(set(blockers)))
def synthetic_snapshot(records,packages,now=None):
    now=now or dt.datetime.now(dt.timezone.utc);stamp=now.astimezone(dt.timezone.utc).isoformat().replace("+00:00","Z")
    sources={}
    for ecosystem in sorted({x.split(":",1)[0] for x in packages}):
        sources[ecosystem]=dict(url=SOURCE_BASE+"/"+ecosystem+"/all.zip",archive_sha256="0"*64,last_modified=stamp,etag='"synthetic-test-only"')
    return json.dumps(dict(schema="orbit.osv.snapshot.v1",generated_at=stamp,packages=sorted(packages),sources=sources,records=records),sort_keys=True,separators=(",",":")).encode()
def _read_archive(raw,ecosystem,wanted):
    import io,stat,zipfile
    if not raw or len(raw)>500_000_000:raise ValueError("OSV archive size limit")
    found={};total=0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        infos=archive.infolist()
        if len(infos)>400000:raise ValueError("OSV archive entry limit")
        for info in infos:
            if info.is_dir():continue
            name=info.filename
            if name.startswith("/") or "\\" in name or any(x in ("",".","..") for x in name.split("/")):raise ValueError("Unsafe OSV archive path")
            if stat.S_ISLNK(info.external_attr>>16):raise ValueError("OSV archive symlink")
            total+=info.file_size
            if total>2_000_000_000 or info.file_size>2_000_000:raise ValueError("OSV archive expansion limit")
            if not name.lower().endswith(".json"):continue
            record=strict_json(archive.read(info))
            if not isinstance(record,dict) or not isinstance(record.get("id"),str):raise ValueError("Invalid OSV archive record")
            matched=any(isinstance(a,dict) and isinstance(a.get("package"),dict) and a["package"].get("ecosystem")==ecosystem and a["package"].get("name") in wanted for a in record.get("affected",[]))
            if matched:
                old=found.get(record["id"])
                if old is not None and old!=record:raise ValueError("Conflicting duplicate OSV record")
                found[record["id"]]=record
    return found
def build_snapshot(archives,sources,packages,generated_at=None):
    wanted={"PyPI":set(),"npm":set()}
    for scope in packages:
        if not isinstance(scope,str) or ":" not in scope:raise ValueError("Invalid package selector")
        ecosystem,name=scope.split(":",1)
        if ecosystem not in wanted or not name:raise ValueError("Unsupported package selector")
        wanted[ecosystem].add(name)
    records={}
    for ecosystem in ("PyPI","npm"):
        if not wanted[ecosystem]:continue
        if ecosystem not in archives or ecosystem not in sources:raise ValueError("Missing ecosystem archive")
        selected=_read_archive(archives[ecosystem],ecosystem,wanted[ecosystem])
        if not selected:raise ValueError("No official advisories for selected package scope")
        records.update(selected)
    if not records:raise ValueError("Empty OSV snapshot")
    now=generated_at or dt.datetime.now(dt.timezone.utc);stamp=now.astimezone(dt.timezone.utc).isoformat().replace("+00:00","Z")
    out=dict(schema="orbit.osv.snapshot.v1",generated_at=stamp,packages=sorted(packages),sources=sources,records=[records[k] for k in sorted(records)])
    blob=json.dumps(out,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
    if len(blob)>MAX_BYTES:raise ValueError("Filtered OSV snapshot exceeds size limit")
    _snapshot(blob,sha(blob),now)
    return blob
