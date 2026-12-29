"""Local exports and recovery. Only generated fixtures, no real databases."""

import csv
import json
import os
import sqlite3
from html.parser import HTMLParser

import pytest

from genedecision.discovery import verify_discovery_bundle
from genedecision.workbench import exports, store
from genedecision.workbench.audit import verify_report
from genedecision.workbench.brief import render_brief
from genedecision.workbench.service import call
from genedecision.workbench.validation import Problem, checksum, digest
from test_workbench_projects import RAW, add, confirm, create, offline, rejected, select, ws


def output(ws, project, kind, item=None):
    result = call(ws, "export", dict(kind=kind, project=project, id=item))
    folder = ws.directory / result["folder"]
    assert folder.parent == ws.directory / "Exports"
    manifest = json.loads((folder/"manifest.json").read_bytes())
    assert set(manifest["sha256"]) == set(result["files"])
    for name, expected in manifest["sha256"].items():
        file = folder / name
        assert file.is_file() and digest(file.read_bytes()) == expected
        if os.name == "posix":
            assert file.stat().st_mode & 0o077 == 0
    return folder


def test_single_project_backup_is_clean_and_does_not_overwrite(ws, tmp_path):
    p = create(ws)
    other = create(ws, "NOT_IN_THE_EXPORTED_PROJECT")
    add(ws, other, RAW.replace(b"SYN-B", b"OTHER_PROJECT_ONLY"))
    add(ws, p)
    review = select(ws, p)
    report = call(ws, "evaluate", confirm(review))
    backup = output(ws, p, "BACKUP")
    database = backup / "project" / store.DATABASE
    content = database.read_bytes()
    assert b"NOT_IN_THE_EXPORTED_PROJECT" not in content and b"OTHER_PROJECT_ONLY" not in content
    target = tmp_path / "restored library"
    exports.restore(backup, target)
    with pytest.raises(Problem, match="RESTORE_TARGET_EXISTS"):
        exports.restore(backup, target)
    reopened = store.Workspace(target)
    assert [x["id"] for x in call(reopened,"projects",{})["projects"]] == [p]
    assert call(reopened,"report",dict(project=p,id=report["id"])) == report
    assert call(reopened,"verify",dict(project=p))["status"] == "REPLAY_MATCHED"
    assert call(reopened,"candidate",dict(project=p,target=review["target"]))["draft"]["version"] == 1
    assert database.read_bytes() == content
    assert output(ws, p, "BACKUP") != backup


def test_restore_refuses_changed_backup_without_partial_output(ws, tmp_path):
    p = create(ws)
    add(ws, p)
    folder = output(ws, p, "BACKUP")
    file = folder / "project" / store.DATABASE
    file.write_bytes(file.read_bytes() + b"synthetic-alteration")
    dest = tmp_path / "new"
    with pytest.raises(Problem, match="INVALID_BACKUP"):
        exports.restore(folder, dest)
    assert not dest.exists()
    assert call(ws,"verify",dict(project=p))["rows"] == 6


def test_no_export_is_visible_if_any_part_fails(ws, monkeypatch):
    p = create(ws)
    add(ws, p)
    def fail(*args, **kwargs):
        raise OSError("synthetic disk failure")
    monkeypatch.setattr(exports, "_write", fail)
    rejected(ws,"export",dict(project=p,kind="CANDIDATES"),"LOCAL_STORAGE_ERROR")
    assert not list((ws.directory/"Exports").iterdir())


def test_audit_package_keeps_exact_bytes_and_original_settings(ws):
    p = create(ws)
    d = add(ws, p)
    folder = output(ws, p, "TABLE", d["id"])
    assert (folder/"source.bytes").read_bytes() == RAW
    assert json.loads((folder/"options.json").read_bytes())["format"] == "CSV"
    assert json.loads((folder/"declarations.json").read_bytes())["identity"] == "EXACT"
    assert verify_discovery_bundle(folder/"discovery").run_id == d["run_id"]
    assert len((folder/"discovery/observations.jsonl").read_text().splitlines()) == 6


def test_tsv_escapes_formula_prefix_but_json_preserves_original_values(ws):
    p = create(ws)
    for n in ["=1+2","@example","+id","-5","'raw","plain"]:
        call(ws,"add_target",dict(project=p,identifier=n,namespace="=1",taxon="SYNTHETIC"))
    folder = output(ws, p, "CANDIDATES")
    with (folder/"candidates.tsv").open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    assert all(r["namespace"] == "'=1" for r in rows)
    records = [json.loads(line) for line in (folder/"candidates.jsonl").read_text().splitlines()]
    assert len(rows) == len(records) == 6
    for row, record in zip(rows, records):
        assert row["identifier"] == ("" if record["identifier"] == "plain" else "'") + record["identifier"]
        assert record["namespace"] == "=1"
        assert row["warning"] == "SCIENTIFICALLY_UNVERIFIED"
        assert row["independence"] == "NOT_ESTABLISHED"


class Assets(HTMLParser):
    def __init__(self, doc):
        super().__init__()
        self.tags = []
        self.feed(doc)
    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_summary_full_report_and_json_are_inert_and_bound_to_same_version(ws):
    p = create(ws)
    add(ws, p)
    draft = select(ws, p)
    draft["content"]["hypothesis"] = "<script>1</script> 演示"
    draft["content"]["items"][0]["review"]["rationale"] = "<img src='external'>"
    saved = call(ws, "evaluate", confirm(draft))
    folder = output(ws, p, "REPORT", saved["id"])
    data = json.loads((folder/"report.json").read_bytes())
    assert data["sha256"] == saved["sha256"] == checksum(data["content"])
    verify_report(data)
    for name in ["brief.html", "report.html"]:
        markup = (folder/name).read_text()
        assert saved["sha256"] in markup and "&lt;script&gt;" in markup and "&lt;img" in markup
        assert "Content-Security-Policy" in markup
        assert not {tag for tag,_ in Assets(markup).tags} & {"script","img","a","form","object","iframe"}
    assert saved["guidance"]["action"] in (folder/"brief.html").read_text()
    assert saved["report"]["assessment"]["reasoning"] in (folder/"report.html").read_text()


def test_brief_has_all_declared_directions_and_demo_warning(ws):
    p = call(ws, "example", {})["current"]
    for item in call(ws,"reports",dict(project=p))["items"]:
        with ws.transaction() as db:
            record = store.report(db,p,item["id"])
        doc = render_brief(record)
        assert "虚构示例" in doc and "未经科学验证" in doc and "证据范围" in doc
        assert record["content"]["case"]["hypothesis"] in doc
        for evidence in record["content"]["case"]["items"]:
            assert evidence["review"]["rationale"] in doc


@pytest.mark.parametrize("field", ["source", "row", "report", "target"])
def test_changes_to_saved_data_are_detected_by_replay(ws, field):
    p=create(ws)
    add(ws,p)
    call(ws,"evaluate",confirm(select(ws,p)))
    with ws.transaction(write=True) as db:
        if field == "source":
            db.execute("UPDATE datasets SET raw=?", (b"replaced",))
        if field == "row":
            db.execute("UPDATE observations SET truth='U'")
        if field == "report":
            db.execute("UPDATE reports SET sha256=?", ("0"*64,))
        if field == "target":
            db.execute("UPDATE targets SET identifier='other'")
    with pytest.raises(Problem):
        call(ws,"verify",dict(project=p))
    with pytest.raises(Problem):
        call(ws,"export",dict(project=p,kind="BACKUP"))


def test_an_unrelated_database_is_never_reinitialized(tmp_path):
    folder = store.private_directory(tmp_path/"foreign")
    path = folder / store.DATABASE
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE unrelated (n INTEGER)")
    path.chmod(0o600)
    before = path.read_bytes()
    with pytest.raises(Problem, match="UNRECOGNIZED_DATABASE"):
        store.Workspace(folder)
    assert path.read_bytes() == before


@pytest.mark.skipif(os.name!="posix", reason="POSIX private-file policy")
def test_symlinks_and_shared_folders_are_rejected(tmp_path):
    sibling = tmp_path/"other"
    sibling.mkdir(mode=0o700)
    redirect = tmp_path/"link"
    redirect.symlink_to(sibling, target_is_directory=True)
    with pytest.raises(Problem, match="UNSAFE_WORKSPACE"):
        store.Workspace(redirect)
    sibling.chmod(0o755)
    with pytest.raises(Problem, match="UNSAFE_WORKSPACE"):
        store.Workspace(sibling)
    folder = tmp_path/"private"
    folder.mkdir(mode=0o700)
    (folder/store.DATABASE).symlink_to(sibling/"unrelated")
    with pytest.raises(Problem, match="UNSAFE_DATABASE"):
        store.Workspace(folder)
    assert not list(sibling.iterdir())


@pytest.mark.parametrize("change", ["version", "classification", "project_id", "synthetic", "files", "symlink"])
def test_restore_rejects_inconsistent_manifest_or_redirect(ws, tmp_path, change):
    p = create(ws)
    add(ws, p)
    folder = output(ws, p, "BACKUP")
    manifest = folder / "manifest.json"
    data = json.loads(manifest.read_bytes())
    target = tmp_path / "uncreated"
    if change == "version":
        data["version"] = "future"
    elif change == "classification":
        del data["classification"]
    elif change == "project_id":
        data["project_id"] = store.identifier()
    elif change == "synthetic":
        data["synthetic_example"] = True
    elif change == "files":
        data["sha256"]["unknown"] = "0" * 64
    if change == "symlink":
        original = manifest.rename(folder / "original")
        manifest.symlink_to(original)
    else:
        manifest.write_text(json.dumps(data))
    with pytest.raises(Problem, match="INVALID_BACKUP"):
        exports.restore(folder, target)
    assert not target.exists()
    assert call(ws, "verify", {"project": p})["status"] == "REPLAY_MATCHED"
