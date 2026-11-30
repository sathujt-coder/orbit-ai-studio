import datetime as dt
import io
import json
import unittest
import zipfile
import hashlib
import osv_ranges as o

NOW=dt.datetime.now(dt.timezone.utc)
def snap(record,scope="PyPI:urllib3",now=NOW):
    return o.synthetic_snapshot([record],[scope],now)
def record(ecosystem,name,range_type,events,versions=None,aid="OSV-TEST"):
    affected={"package":{"ecosystem":ecosystem,"name":name},"ranges":[{"type":range_type,"events":events}]}
    if versions is not None:affected["versions"]=versions
    return {"id":aid,"modified":NOW.isoformat(),"affected":[affected]}
def run(ecosystem,name,version,doc):
    raw=doc;return o.match([{"ecosystem":ecosystem,"name":name,"version":version}],raw,o.sha(raw))

class OSVRangeTests(unittest.TestCase):
    def test_pypi_ecosystem_fixed_is_exclusive(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"1.25.4"},{"fixed":"1.26.5"}]))
        self.assertEqual(len(run("PyPI","urllib3","1.26.4",raw)[0]),1)
        self.assertEqual(len(run("PyPI","urllib3","1.26.5",raw)[0]),0)
    def test_pypi_last_affected_is_inclusive(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"1.0"},{"last_affected":"1.2"}]))
        self.assertEqual(len(run("PyPI","urllib3","1.2",raw)[0]),1)
        self.assertEqual(len(run("PyPI","urllib3","1.2.1",raw)[0]),0)
    def test_pypi_multiple_intervals(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"1.0"},{"fixed":"1.2"},{"introduced":"2.0"},{"fixed":"2.2"}]))
        self.assertEqual(len(run("PyPI","urllib3","2.1",raw)[0]),1)
        self.assertEqual(len(run("PyPI","urllib3","1.5",raw)[0]),0)
    def test_pypi_prerelease_order(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"1.0rc1"},{"fixed":"1.0"}]))
        self.assertEqual(len(run("PyPI","urllib3","1.0rc2",raw)[0]),1)
        self.assertEqual(len(run("PyPI","urllib3","1.0",raw)[0]),0)
    def test_pypi_dev_release_precedes_alpha(self):
        self.assertLess(o._pep440("1.0.dev1"),o._pep440("1.0a1"))
    def test_pypi_post_release_follows_final(self):
        self.assertGreater(o._pep440("1.0.post1"),o._pep440("1.0"))
    def test_npm_semver_fixed_is_exclusive(self):
        raw=snap(record("npm","lodash","SEMVER",[{"introduced":"1.2.0"},{"fixed":"1.3.0"}]),"npm:lodash")
        self.assertEqual(len(run("npm","lodash","1.2.9",raw)[0]),1)
        self.assertEqual(len(run("npm","lodash","1.3.0",raw)[0]),0)
    def test_npm_prerelease_order(self):
        raw=snap(record("npm","lodash","SEMVER",[{"introduced":"1.0.0-rc.1"},{"fixed":"1.0.0"}]),"npm:lodash")
        self.assertEqual(len(run("npm","lodash","1.0.0-rc.2",raw)[0]),1)
        self.assertEqual(len(run("npm","lodash","1.0.0",raw)[0]),0)
    def test_npm_build_metadata_does_not_change_precedence(self):
        self.assertEqual(o._semver("1.2.3+build.7"),o._semver("1.2.3"))
    def test_semver_rejects_leading_zero(self):
        with self.assertRaises(ValueError):o._semver("01.2.3")
    def test_pypi_rejects_unparsed_version(self):
        with self.assertRaises(ValueError):o._pep440("latest")
    def test_limit_star_is_open_ended(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"0"},{"limit":"*"}]))
        self.assertEqual(len(run("PyPI","urllib3","99.0",raw)[0]),1)
    def test_invalid_event_order_is_not_silently_ignored(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"fixed":"1.2"}]))
        findings,meta=run("PyPI","urllib3","1.0",raw)
        self.assertEqual(findings,[])
        self.assertIn("UNSUPPORTED_OR_INVALID_OSV_RANGE",meta["blockers"])
    def test_unknown_range_type_blocks_coverage(self):
        raw=snap(record("PyPI","urllib3","MAVEN",[{"introduced":"1.0"},{"fixed":"2.0"}]))
        _,meta=run("PyPI","urllib3","1.5",raw)
        self.assertEqual(meta["range_coverage"],"PARTIAL")
    def test_explicit_versions_do_not_treat_branch_wildcard_as_exact(self):
        rec={"id":"OSV-WILDCARD","affected":[{"package":{"ecosystem":"npm","name":"lodash"},
             "versions":["4.*","4.17.20"],"ranges":[{"type":"GIT","events":[{"introduced":"0"}]}]}]}
        raw=snap(rec,"npm:lodash")
        self.assertEqual(len(run("npm","lodash","4.17.20",raw)[0]),1)
        self.assertEqual(len(run("npm","lodash","4.17.21",raw)[0]),0)
    def test_wildcard_without_exact_versions_or_supported_range_blocks(self):
        rec={"id":"OSV-WILDCARD","affected":[{"package":{"ecosystem":"npm","name":"lodash"},
             "versions":["4.*"],"ranges":[{"type":"GIT","events":[{"introduced":"0"}]}]}]}
        raw=snap(rec,"npm:lodash")
        _,meta=run("npm","lodash","4.17.21",raw)
        self.assertIn("WILDCARD_VERSION_WITHOUT_RANGE",meta["blockers"])
    def test_stale_snapshot_rejected(self):
        old=NOW-dt.timedelta(days=8)
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"0"}]),now=old)
        with self.assertRaises(ValueError):o.match([{"ecosystem":"PyPI","name":"urllib3","version":"1.0"}],raw,o.sha(raw),NOW)
    def test_snapshot_digest_mismatch_rejected(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"0"}]))
        with self.assertRaises(ValueError):o.match([{"ecosystem":"PyPI","name":"urllib3","version":"1.0"}],raw,"0"*64)
    def test_missing_package_scope_is_blocked(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"0"}]))
        _,meta=o.match([{"ecosystem":"PyPI","name":"requests","version":"1.0"}],raw,o.sha(raw))
        self.assertIn("PACKAGE_OUTSIDE_SNAPSHOT_SCOPE",meta["blockers"])
    def test_builder_filters_real_format_zip_records(self):
        record_data=record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"1.0"},{"fixed":"2.0"}])
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:z.writestr("OSV-TEST.json",json.dumps(record_data))
        archive=out.getvalue();modified=NOW.isoformat().replace("+00:00","Z")
        source={"PyPI":{"url":o.SOURCE_BASE+"/PyPI/all.zip","archive_sha256":hashlib.sha256(archive).hexdigest(),
            "last_modified":modified,"etag":"test-etag"}}
        built=o.build_snapshot({"PyPI":archive},source,["PyPI:urllib3"],NOW)
        self.assertEqual(len(run("PyPI","urllib3","1.5",built)[0]),1)
    def test_archive_path_traversal_rejected(self):
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w") as z:z.writestr("../escape.json","{}")
        with self.assertRaises(ValueError):o._read_archive(out.getvalue(),"PyPI",{"urllib3"})

    def test_snapshot_meta_is_deterministic_across_scan_times(self):
        raw=snap(record("PyPI","urllib3","ECOSYSTEM",[{"introduced":"1.0"},{"fixed":"2.0"}]))
        _,first=o.match([{"ecosystem":"PyPI","name":"urllib3","version":"1.5"}],raw,o.sha(raw),NOW)
        _,later=o.match([{"ecosystem":"PyPI","name":"urllib3","version":"1.5"}],raw,o.sha(raw),NOW+dt.timedelta(seconds=37))
        self.assertEqual(first,later)
