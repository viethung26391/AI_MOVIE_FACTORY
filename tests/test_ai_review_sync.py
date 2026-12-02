import json
import os
import sqlite3
import subprocess
from pathlib import Path
import pytest

from app import ai_review_sync as r
from AI_REVIEW_SYNC import test_summary as read_test_summary

COMMIT="a"*40

def context(tmp_path):
    workspace=tmp_path/"workspace"
    source=workspace/"01. Muse Video"
    source.mkdir(parents=True)
    ctx=r.Review(workspace,source,COMMIT)
    ctx.init_dirs()
    return ctx

def reports(ctx):
    return list((ctx.root/"03. ERROR_REPORTS").glob("*.json"))

def test_report_dedup_and_safe_exception(tmp_path):
    ctx=context(tmp_path)
    secret="cookie=PRIVATE_CONTENT_123"
    ctx.exception(ValueError("timeout "+secret))
    ctx.exception(ValueError("timeout "+secret))
    paths=reports(ctx)
    assert len(paths)==1
    data=paths[0].read_text(encoding="utf-8")
    assert secret not in data
    assert "TIMEOUT_UNKNOWN" in data
    assert COMMIT in data

def test_projection_never_exports_raw_credentials(tmp_path):
    ctx=context(tmp_path)
    data=ctx.workspace/"02. DATA"
    data.mkdir()
    p=data/"studio.db"
    db=sqlite3.connect(p)
    try:
        db.executescript("""
        CREATE TABLE muse_jobs(id,project_id,shot_id,kind,status,error,created_at,updated_at,provider_jobid,account_email,response_json);
        CREATE TABLE workflow_progress(work_id,project_id,item_id,category,state,detail,created_at,updated_at,account_id);
        CREATE TABLE ai_exchanges(exchange_id,project_id,provider,state,send_boundary,error_code,created_at,updated_at,request_bytes,response_bytes);
        CREATE TABLE r8_control_events(id,project_id,run_id,ts,stage,target,job_id,detail);
        """)
        t="2026-12-01T01:01:00+00:00"
        db.execute("INSERT INTO muse_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            ("J_123456789ABC","MOV_123456789A","SC001_SH001","video","failed","503 token PRIVATE_SECRET",t,t,"task_PRIVATE_SECRET","private@example.org","RAW_PRIVATE_SECRET"))
        db.execute("INSERT INTO workflow_progress VALUES(?,?,?,?,?,?,?,?,?)",
            ("WORK_123456789ABCDEF012","MOV_123456789A","SC001_SH001","PROXY_TEST","FAILED","proxy http://user:PRIVATE_SECRET@example.org",t,t,"PRIVATE_SECRET"))
        db.execute("INSERT INTO ai_exchanges VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("PRIVATE_SECRET","MOV_123456789A","GPT","UNKNOWN",1,"timeout PRIVATE_SECRET",t,t,50,0))
        db.execute("INSERT INTO r8_control_events VALUES(?,?,?,?,?,?,?,?)",
            (1,"MOV_123456789A","PRIVATE_SECRET",t,"STATE","","","REVIEW_REQUIRED"))
        db.commit()
    finally:db.close()
    assert ctx.collect(p)==4
    assert ctx.collect(p)==0
    assert len(reports(ctx))==4
    combined="".join(x.read_text(encoding="utf-8") for x in reports(ctx))
    assert "PRIVATE_SECRET" not in combined and "private@example.org" not in combined
    assert "HTTP_503_UNAVAILABLE_CAUSE_UNKNOWN" in combined
    assert "REVIEW_REQUIRED" in combined and "NOT_RECORDED_BY_LEGACY_LEDGER" in combined
    assert "SC001_SH001" in combined
    muse=[json.loads(x.read_text(encoding="utf-8")) for x in reports(ctx)]
    muse=[x for x in muse if x["kind"]=="MUSE_JOB"]
    assert len(muse)==1 and muse[0]["media_kind"]=="VIDEO"
    summary=(ctx.root/'03. ERROR_REPORTS'/'INCIDENTS_DIGEST.txt').read_text(encoding='utf-8')
    assert 'MUSE_JOB' in summary and 'PRIVATE_SECRET' not in summary and 'private@example.org' not in summary

def test_path_escape_rejected(tmp_path):
    ctx=context(tmp_path)
    outside=tmp_path/"outside"
    outside.mkdir()
    link=ctx.root/"escape"
    if os.name=="nt":
        from app.workspace_paths import make_junction
        make_junction(link,outside)
    else:link.symlink_to(outside,target_is_directory=True)
    with pytest.raises(PermissionError):ctx.write(link/"bad.json",{})
    with pytest.raises(PermissionError):ctx.write(outside/"bad.json",{})
    assert not list(outside.iterdir())

def test_source_policy_excludes_secret_and_private_paths():
    assert r.source_file_allowed("app/media.py")
    assert r.source_file_allowed("tests/test_main_storage_layout.py")
    assert not r.source_file_allowed(".env")
    assert not r.source_file_allowed("data/studio.db")
    assert not r.source_file_allowed("gateway/.env.local")
    assert not r.source_file_allowed("../bad.py")
    assert not r.source_file_allowed("app/cookies.json")
    token="sk-"+"A"*40
    text,reason=r.source_text(("api_key = '"+token+"'").encode())
    assert text is None and reason=="POTENTIAL_SECRET_LITERAL"

def test_committed_source_only_and_repeatable_snapshot(tmp_path):
    ctx=context(tmp_path)
    def git(*args):
        subprocess.run(["git","-C",str(ctx.source),*args],check=True,capture_output=True)
    git("init","-q")
    git("config","user.email","test@example.invalid")
    git("config","user.name","Unit Test")
    (ctx.source/"app").mkdir()
    (ctx.source/"app"/"one.py").write_text("original = True\n",encoding="utf-8")
    (ctx.source/"README.md").write_text("# review\n",encoding="utf-8")
    (ctx.source/".env").write_text("KEY=SECRET_PRIVATE",encoding="utf-8")
    (ctx.source/"bad.py").write_text("api_key='sk-"+"A"*40+"'\n",encoding="utf-8")
    git("add",".")
    git("commit","-qm","fixture")
    ctx.commit=r.commit_at(ctx.source)
    (ctx.source/"app"/"one.py").write_text("dirty = True\n",encoding="utf-8")
    (ctx.source/"untracked.py").write_text("untracked = True\n",encoding="utf-8")
    one=r.publish_source(ctx);two=r.publish_source(ctx)
    assert one==two and one["published"]==2 and one["excluded"]==2
    txt="".join(x.read_text(encoding="utf-8") for x in ctx.root.rglob("*.txt"))
    assert "0001: original = True" in txt
    index=(ctx.root/'01. SOURCE'/ctx.commit/'00_INDEX_AND_DIFF.txt').read_text(encoding='utf-8')
    assert 'app/one.py ->' in index and '.env' not in index
    assert "dirty = True" not in txt and "untracked = True" not in txt
    assert "SECRET_PRIVATE" not in txt and ("sk-"+"A"*40) not in txt

def test_junit_summary_never_copies_failure_text(tmp_path):
    p=tmp_path/"pytest.xml"
    p.write_text("""<testsuites><testsuite tests="2" failures="1" errors="0" skipped="0">
      <testcase classname="tests.test_review" name="test_example[PRIVATE_SECRET]">
      <failure>PRIVATE_SECRET</failure><system-out>PRIVATE_SECRET</system-out></testcase>
      <testcase classname="tests.test_review" name="test_pass"/></testsuite></testsuites>""",encoding="utf-8")
    result=read_test_summary(p)
    assert result["tests"]==2 and result["failures"]==1
    assert result["failed_tests"]==[{"module":"test_review","test":"test_example"}]
    assert "PRIVATE_SECRET" not in json.dumps(result)
    p.write_text('<testsuite tests="1" failures="1"><testcase classname="tests.test_review" name="test_example"><failure type="AssertionError">PRIVATE_SECRET</failure></testcase></testsuite>',encoding='utf-8')
    assert read_test_summary(p)['failed_tests']==[{'module':'test_review','test':'test_example','error_type':'AssertionError'}]

def test_missing_database_and_disabled_isolation(tmp_path,monkeypatch):
    ctx=context(tmp_path)
    with pytest.raises(ValueError):ctx.collect(ctx.workspace/"missing.db")
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.setenv("HUNGPV_D_STORAGE_ROOT",str(ctx.workspace))
    assert r.enabled_review(ctx.source) is None


def test_suite_evidence_is_commit_specific_and_preserves_last_event(tmp_path):
    from AI_REVIEW_SYNC import publish_test_result
    ctx = context(tmp_path)
    folder = ctx.root / "04. TEST_RESULTS"
    passed = {"state": "PARSED", "tests": 2, "failures": 0, "errors": 0, "skipped": 0}
    failed = {**passed, "failures": 1}
    publish_test_result(ctx, "TARGETED", 0, passed)
    publish_test_result(ctx, "FULL", 1, failed)
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))
    assert read(folder / COMMIT / "TARGETED.json")["exit_code"] == 0
    assert read(folder / COMMIT / "FULL.json")["exit_code"] == 1
    assert read(folder / "LATEST_TESTS.json")["suite"] == "FULL"
    second = "b" * 40
    ctx.commit = second
    publish_test_result(ctx, "TARGETED", 0, passed)
    assert not (folder / second / "FULL.json").exists()
    assert read(folder / "LATEST_FULL.json")["commit"] == COMMIT
    assert read(folder / "LATEST_TARGETED.json")["commit"] == second
    assert read(folder / COMMIT / "FULL.json")["exit_code"] == 1


def test_test_evidence_rejects_stale_commit_and_dirty_tracked_source(tmp_path):
    from AI_REVIEW_SYNC import validate_test_source
    ctx = context(tmp_path)
    def git(*args):
        subprocess.run(["git", "-C", str(ctx.source), *args], check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Unit Test")
    tracked = ctx.source / "one.py"
    tracked.write_text("x = 1\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "fixture")
    ctx.commit = r.commit_at(ctx.source)
    with pytest.raises(ValueError, match="COMMIT_MISMATCH"):
        validate_test_source(ctx, "0" * 40)
    validate_test_source(ctx, ctx.commit)
    (ctx.source / "untracked.tmp").write_text("test fixture", encoding="utf-8")
    validate_test_source(ctx, ctx.commit)
    tracked.write_text("x = 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="TRACKED_SOURCE_DIRTY"):
        validate_test_source(ctx, ctx.commit)


def test_verification_checkout_same_repository_and_pinned_commit(tmp_path):
    from AI_REVIEW_SYNC import verification_checkout, validate_test_source, publish_test_result
    ctx = context(tmp_path)
    def git(*args):
        subprocess.run(["git", "-C", str(ctx.source), *args], check=True, capture_output=True)
    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Unit Test")
    (ctx.source / "one.py").write_text("x = 1\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "base")
    base = r.commit_at(ctx.source)
    (ctx.source / "one.py").write_text("x = 2\n", encoding="utf-8")
    git("commit", "-qam", "candidate")
    candidate = r.commit_at(ctx.source)
    checkout = ctx.workspace / "07. BACKUPS" / "MAIN_UPDATES" / "run1" / "candidate"
    checkout.parent.mkdir(parents=True)
    git("worktree", "add", "--detach", str(checkout), candidate)
    git("checkout", "--detach", base)
    assert verification_checkout(ctx.source, checkout, candidate) == checkout.resolve()
    ctx.commit = candidate
    validate_test_source(ctx, candidate, checkout)
    result = publish_test_result(ctx, "GATEWAY", 0, {"state":"PARSED","tests":1,"failures":0,"errors":0,"skipped":0})
    assert result["commit"] == candidate and result["suite"] == "GATEWAY"
    assert (ctx.root / "04. TEST_RESULTS" / candidate / "GATEWAY.json").is_file()
    assert not (ctx.root / "08. CURRENT_STATUS" / "CURRENT.json").exists()
    assert r.commit_at(ctx.source) == base
    with pytest.raises(ValueError, match="COMMIT_MISMATCH"):
        verification_checkout(ctx.source, checkout, base)
    with pytest.raises(ValueError, match="LOCATION_INVALID"):
        verification_checkout(ctx.source, ctx.source, base)
    (checkout / "one.py").write_text("dirty = True\n", encoding="utf-8")
    with pytest.raises(ValueError, match="TRACKED_SOURCE_DIRTY"):
        validate_test_source(ctx, candidate, checkout)


def test_test_only_review_survives_production_root_failure(tmp_path,monkeypatch):
    import AI_REVIEW_SYNC as cli
    ctx=context(tmp_path)
    monkeypatch.setattr(cli,"read_policy",lambda _: {"state":"READY"})
    def fail(_):
        raise PermissionError("PRODUCTION_STORAGE_NOT_READY")
    monkeypatch.setattr(cli,"active_roots",fail)
    with pytest.raises(PermissionError):
        cli.root_review(ctx.source,COMMIT)
    review,roots=cli.root_review(ctx.source,COMMIT,test_only=True)
    assert roots is None and review.commit==COMMIT
    cli.publish_test_result(review,"GATEWAY",0,{"state":"PARSED","tests":57,"failures":0,"errors":0,"skipped":0})
    assert (ctx.root/"04. TEST_RESULTS"/COMMIT/"GATEWAY.json").is_file()
    assert not (ctx.root/"08. CURRENT_STATUS"/"CURRENT.json").exists()


def test_junit_count_integrity_rejects_inflated_summary(tmp_path):
    p=tmp_path/"result.xml"
    p.write_text('<testsuite tests="1430" failures="0" errors="0" skipped="0"><testcase name="test_one"/></testsuite>',encoding="utf-8")
    assert not read_test_summary(p)["counts_consistent"]
    p.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="test_one"/></testsuite>',encoding="utf-8")
    assert read_test_summary(p)["counts_consistent"]
    p.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="test_one"><failure/></testcase></testsuite>',encoding="utf-8")
    assert not read_test_summary(p)["counts_consistent"]


def test_candidate_snapshot_pinned_and_never_advances_current(tmp_path):
    from AI_REVIEW_SYNC import publish_candidate_snapshot,publish_test_result
    from workspace_media_audit import release_integrity
    ctx=context(tmp_path)
    def git(*args):
        subprocess.run(["git","-C",str(ctx.source),*args],check=True,capture_output=True)
    git("init","-q")
    git("config","user.email","test@example.invalid")
    git("config","user.name","Unit Test")
    git("config","core.autocrlf","false")
    (ctx.source/"PROJECT_MEMORY").mkdir()
    (ctx.source/"PROJECT_MEMORY"/"MEGA08_FIX01D1_REVIEW_RESOLUTION.md").write_bytes(b"review candidate\n")
    (ctx.source/"one.py").write_bytes(b"x=1\n")
    git("add",".");git("commit","-qm","fixture")
    ctx.commit=r.commit_at(ctx.source)
    checkout=ctx.workspace/"07. BACKUPS"/"MAIN_UPDATES"/"run1"/"candidate"
    checkout.parent.mkdir(parents=True)
    git("worktree","add","--detach",str(checkout),ctx.commit)
    current=ctx.root/"08. CURRENT_STATUS"/"CURRENT.json"
    ctx.write(current,{"commit":"b"*40})
    before=current.read_bytes()
    data,_=release_integrity(checkout,ctx.commit)
    sha=checkout.parent/"SHA256SUMS_COMMITTED_SOURCE.txt"
    sha.write_bytes(data)
    for suite in ("TARGETED","FULL","GATEWAY","SR04_UFS"):
        xml=checkout.parent/(suite.lower().replace("_","-")+"-junit.xml")
        xml.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="test_one"/></testsuite>',encoding="utf-8")
        publish_test_result(ctx,suite,0,read_test_summary(xml))
    result=publish_candidate_snapshot(ctx,checkout,checkout.parent)
    assert result["state"]=="CANDIDATE_EVIDENCE_ONLY"
    assert result["integrity"]["tracked_files"]==2
    assert result["suites"]["FULL"]["counts_consistent"]
    assert result["suites"]["SR04_UFS"]["counts_consistent"]
    assert current.read_bytes()==before
    assert (ctx.root/"07. RESOLUTION"/ctx.commit/"RESOLUTION_LEDGER.md").is_file()
    assert not (ctx.root/"05. GPT_HANDOFF"/"LATEST_HANDOFF.md").exists()
    sha.write_bytes(b"tampered")
    with pytest.raises(ValueError,match="MANIFEST_MISMATCH"):
        publish_candidate_snapshot(ctx,checkout,checkout.parent)
    assert current.read_bytes()==before
