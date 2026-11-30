#!/usr/bin/env python3
"""Download official free OSV ecosystem exports and build a bounded local snapshot."""
import argparse,datetime as dt,hashlib,json,os,sys,email.utils
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request,urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
import osv_ranges
BASE="https://storage.googleapis.com/osv-vulnerabilities"
def download(ecosystem):
    url=BASE+"/"+ecosystem+"/all.zip"
    request=Request(url,headers={"User-Agent":"ORBIT-Dependency-Security/1.0"})
    with urlopen(request,timeout=180) as response:
        final=urlparse(response.geturl())
        if final.scheme!="https" or final.hostname not in ("osv-vulnerabilities.storage.googleapis.com","storage.googleapis.com"):raise ValueError("Unexpected OSV redirect target")
        chunks=[];size=0
        while True:
            chunk=response.read(1024*1024)
            if not chunk:break
            size+=len(chunk)
            if size>500_000_000:raise ValueError("OSV download size limit")
            chunks.append(chunk)
        last_modified=response.headers.get("Last-Modified");etag=response.headers.get("ETag")
        if not last_modified or not etag:raise ValueError("OSV export missing freshness or ETag metadata")
        parsed=email.utils.parsedate_to_datetime(last_modified)
        if parsed.tzinfo is None:parsed=parsed.replace(tzinfo=dt.timezone.utc)
        age=(dt.datetime.now(dt.timezone.utc)-parsed.astimezone(dt.timezone.utc)).total_seconds()
        if age < -300 or age>osv_ranges.MAX_SOURCE_AGE_SECONDS:raise ValueError("OSV export is stale")
    raw=b"".join(chunks)
    return raw,dict(url=url,archive_sha256=hashlib.sha256(raw).hexdigest(),last_modified=parsed.astimezone(dt.timezone.utc).isoformat().replace("+00:00","Z"),etag=etag)
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--package",action="append",required=True)
    parser.add_argument("--output",required=True)
    args=parser.parse_args();archives={};sources={}
    for ecosystem in sorted({x.split(":",1)[0] for x in args.package}):archives[ecosystem],sources[ecosystem]=download(ecosystem)
    blob=osv_ranges.build_snapshot(archives,sources,args.package)
    with Path(args.output).open("xb") as output:output.write(blob)
    digest=hashlib.sha256(blob).hexdigest()
    print(json.dumps({"schema":"orbit.osv.snapshot-build.v1","sha256":digest,"bytes":len(blob),"packages":sorted(args.package)},sort_keys=True))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"],"a") as output:output.write("snapshot_sha256="+digest+"\n")
if __name__=="__main__":main()
