"""Private, non-overwriting local exports. No user-controlled file names or remote URLs."""
from __future__ import annotations

import csv
import hashlib
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from ..discovery import verify_discovery_bundle, write_discovery_bundle
from ..discovery.bundle import _tsv_text
from . import CLASSIFICATION, VERSION, WARNING, store
from .audit import checked_report, replay, verify_project
from .validation import Key, Payload, Problem, dumps, stamp


class Export(Payload):
    project: Key
    kind: Literal["REPORT", "TABLE", "CANDIDATES", "BACKUP"]
    id: Key | None = None


def _write(path: Path, data):
    with open(path, "xb", opener=_owner_only) as fp:
        fp.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def _owner_only(path, flags):
    return os.open(path, flags, 0o600)


def _hash(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def _report(db, project, key, folder):
    from .brief import render_brief
    from .report import render_report

    report = checked_report(db, project, key)
    _write(folder / "brief.html", render_brief(report))
    _write(folder / "report.html", render_report(report))
    _write(folder / "report.json", dumps(report))


def _table(db, project, key, folder):
    record, run = replay(db, project, key)
    manifest = write_discovery_bundle(run, folder / "discovery")
    if verify_discovery_bundle(folder / "discovery") != manifest:
        raise Problem("EXPORT_VERIFICATION_FAILED")
    # Keep exact bytes separate from formula-safe, presentation-only TSV.
    _write(folder / "source.bytes", record["raw"])
    _write(folder / "declarations.json", record["plan"])
    _write(folder / "options.json", record["options"])
    _write(folder / "summary.json", record["summary"])


def _candidates(db, project, folder):
    verify_project(db, project)
    fields = ("identifier", "namespace", "taxon", "origin", "matched_tables", "seen_tables", "seen_runs", "matches",
              "nonmatches", "unknowns", "failed", "repeated", "decision", "report_revision",
              "project_revision", "warning", "independence")
    revision = store.project_record(db, project)["revision"]
    with open(folder / "candidates.tsv", "x", encoding="utf-8-sig", newline="", opener=_owner_only) as tsv, \
            open(folder / "candidates.jsonl", "x", encoding="utf-8", opener=_owner_only) as stream:
        writer = csv.writer(tsv, delimiter="\t", lineterminator="\r\n")
        writer.writerow(fields)
        offset = 0
        while True:
            page = store.candidates(db, project, offset=offset, limit=10000)
            for record in page["items"]:
                record.update(warning=WARNING, project_revision=revision, independence="NOT_ESTABLISHED",
                              classification=CLASSIFICATION, scientific_validation="NOT_PERFORMED")
                writer.writerow([_tsv_text(str(record[f])) if record[f] is not None else "" for f in fields])
                record["evidence"] = store.evidence_stats(db, project, record["id"])
                stream.write(dumps(record) + "\n")
            offset += len(page["items"])
            if offset >= page["total"]:
                break
    _write(folder / "datasets.json", dumps(store.dataset_list(db, project)))


def _backup(db, project, folder):
    # Fresh, schema-controlled database with exactly this project. Copying the
    # whole workspace and deleting rows could leave other projects on free pages.
    isolated = store.Workspace(folder / "project")
    with isolated.transaction(write=True) as dest:
        for table in ("projects", "datasets", "observations", "targets", "drafts", "reports"):
            field = "id" if table == "projects" else "project"
            rows = db.execute(f"SELECT * FROM {table} WHERE {field}=? ORDER BY rowid", (project,))
            marks = ",".join("?" for _ in rows.description)
            dest.executemany(f"INSERT INTO {table} VALUES({marks})", rows)
        if dest.execute("PRAGMA foreign_key_check").fetchone():
            raise Problem("EXPORT_VERIFICATION_FAILED")
    with isolated.transaction() as dest:
        verify_project(dest, project)


def export(workspace: store.Workspace, request: Export):
    if (request.kind in ("TABLE", "REPORT")) != bool(request.id):
        raise Problem("INVALID_EXPORT")
    root = store.private_directory(workspace.directory / "Exports")
    name = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ-") +
            request.kind.lower() + "-" + store.identifier()[:10])
    with tempfile.TemporaryDirectory(dir=root, prefix=".preparing-") as temp:
        folder = Path(temp) / "payload"
        folder.mkdir(mode=0o700)
        with workspace.transaction() as db:
            project = store.project_record(db, request.project)
            if request.kind == "REPORT":
                _report(db, request.project, request.id, folder)
            elif request.kind == "TABLE":
                _table(db, request.project, request.id, folder)
            elif request.kind == "CANDIDATES":
                _candidates(db, request.project, folder)
            else:
                _backup(db, request.project, folder)
        paths = sorted(p for p in folder.rglob("*") if p.is_file())
        files = {p.relative_to(folder).as_posix(): _hash(p) for p in paths}
        manifest = dict(version=VERSION, classification=CLASSIFICATION, warning=WARNING,
                        scientific_validation="NOT_PERFORMED", created=stamp(), kind=request.kind,
                        synthetic_example=bool(project["demo"]), project_id=request.project,
                        sha256=files)
        _write(folder / "manifest.json", dumps(manifest))
        if (root / name).exists():
            raise Problem("EXPORT_EXISTS")
        folder.rename(root / name)
    return dict(folder="Exports/" + name, files=list(files), warning=WARNING)


def restore(backup: Path, destination: Path):
    """Restore a trusted local backup into a new folder, never over existing work."""
    from .validation import decode

    if destination.exists() or destination.is_symlink():
        raise Problem("RESTORE_TARGET_EXISTS")
    manifest_file = backup / "manifest.json"
    if (backup.is_symlink() or manifest_file.is_symlink() or not manifest_file.is_file()
            or manifest_file.stat().st_size > 65536):
        raise Problem("INVALID_BACKUP")
    manifest = decode(manifest_file.read_bytes())
    source = backup / "project" / store.DATABASE
    if (not isinstance(manifest, dict) or manifest.get("kind") != "BACKUP" or
            manifest.get("version") != VERSION or manifest.get("classification") != CLASSIFICATION or
            manifest.get("warning") != WARNING or manifest.get("scientific_validation") != "NOT_PERFORMED" or
            (backup / "project").is_symlink() or source.is_symlink() or not source.is_file() or
            not isinstance(manifest.get("sha256"), dict) or
            set(manifest["sha256"]) != {"project/" + store.DATABASE} or
            manifest["sha256"].get("project/" + store.DATABASE) != _hash(source)):
        raise Problem("INVALID_BACKUP")
    destination.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".restore-") as temp:
        rebuilt = Path(temp) / "restored"
        rebuilt.mkdir(mode=0o700)
        path = rebuilt / store.DATABASE
        with source.open("rb") as reader, open(path, "xb", opener=_owner_only) as writer:
            while chunk := reader.read(1024 * 1024):
                writer.write(chunk)
        if _hash(path) != manifest["sha256"]["project/" + store.DATABASE]:
            raise Problem("INVALID_BACKUP")
        workspace = store.Workspace(rebuilt)
        with workspace.transaction() as db:
            projects = store.project_list(db)
            if (len(projects) != 1 or projects[0]["id"] != manifest.get("project_id")
                    or projects[0]["demo"] is not manifest.get("synthetic_example")
                    or db.execute("PRAGMA foreign_key_check").fetchone()):
                raise Problem("INVALID_BACKUP")
            verify_project(db, projects[0]["id"])
        if destination.exists() or destination.is_symlink():
            raise Problem("RESTORE_TARGET_EXISTS")
        rebuilt.rename(destination)
