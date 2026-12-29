"""Private on-disk project store. Source snapshots and reports are append-only."""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import threading
import uuid
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .validation import Problem, checksum, digest, dumps, stamp

APP_ID = 0x47445742  # GDWB
SCHEMA = 1
DATABASE = "workbench-v1.sqlite3"

_DDL = """
CREATE TABLE projects (
    id TEXT PRIMARY KEY, info TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL, updated TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE datasets (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id), created TEXT NOT NULL,
    name TEXT NOT NULL, run_id TEXT NOT NULL, source_hash TEXT NOT NULL,
    options TEXT NOT NULL, plan TEXT NOT NULL, summary TEXT NOT NULL, raw BLOB NOT NULL,
    UNIQUE(project, run_id)
);
CREATE TABLE observations (
    id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
    dataset TEXT NOT NULL REFERENCES datasets(id), position INTEGER NOT NULL,
    target TEXT, raw_id TEXT NOT NULL, resolved_id TEXT, truth TEXT NOT NULL,
    failed INTEGER NOT NULL, ambiguous INTEGER NOT NULL, repeated INTEGER NOT NULL,
    detail BLOB NOT NULL, sha256 TEXT NOT NULL, UNIQUE(dataset, position)
);
CREATE INDEX by_target ON observations(project, target, dataset);
CREATE INDEX by_dataset ON observations(project, dataset, truth);
CREATE TABLE targets (
    project TEXT NOT NULL REFERENCES projects(id), id TEXT NOT NULL, identifier TEXT NOT NULL,
    namespace TEXT NOT NULL, taxon TEXT NOT NULL, origin TEXT NOT NULL, created TEXT NOT NULL,
    PRIMARY KEY(project, id)
);
CREATE INDEX target_name ON targets(project, identifier, namespace, taxon);
CREATE TABLE drafts (
    project TEXT NOT NULL, target TEXT NOT NULL, content TEXT NOT NULL,
    updated TEXT NOT NULL, version INTEGER NOT NULL,
    PRIMARY KEY(project, target), FOREIGN KEY(project, target) REFERENCES targets(project, id)
);
CREATE TABLE reports (
    id TEXT PRIMARY KEY, project TEXT NOT NULL, target TEXT NOT NULL, created TEXT NOT NULL,
    revision INTEGER NOT NULL, decision TEXT NOT NULL, hypothesis TEXT NOT NULL,
    detail BLOB NOT NULL, sha256 TEXT NOT NULL, FOREIGN KEY(project, target) REFERENCES targets(project, id)
);
CREATE INDEX by_subject ON reports(project, target, created);
"""


def identifier() -> str:
    return uuid.uuid4().hex


def packed(data) -> tuple[bytes, str]:
    raw = dumps(data).encode()
    return zlib.compress(raw, 3), digest(raw)


def unpacked(row):
    try:
        raw = zlib.decompress(row["detail"])
        if digest(raw) != row["sha256"]:
            raise Problem("SNAPSHOT_DAMAGED")
        return json.loads(raw)
    except (zlib.error, ValueError):
        raise Problem("SNAPSHOT_DAMAGED") from None


def private_directory(path: Path) -> Path:
    if path.is_symlink():
        raise Problem("UNSAFE_WORKSPACE")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or (os.name == "posix" and (
            info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077)):
        raise Problem("UNSAFE_WORKSPACE")
    return path.resolve()


def _check_file(path: Path) -> None:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            (os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077))):
        raise Problem("UNSAFE_DATABASE")


def _connect(path: Path) -> sqlite3.Connection:
    _check_file(path)
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=8)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    return db


def _check_version(db):
    if (db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or
            db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA):
        raise Problem("UNRECOGNIZED_DATABASE")


class Workspace:
    """One connection per operation; hold no file open across browser requests."""

    def __init__(self, directory: Path):
        self.directory = private_directory(directory)
        self.path = self.directory / DATABASE
        self.jobs = threading.BoundedSemaphore(1)
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            _check_file(self.path)
            with self.transaction() as db:
                if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise Problem("SNAPSHOT_DAMAGED")
        else:
            os.close(fd)
            db = _connect(self.path)
            try:
                db.executescript(f"BEGIN EXCLUSIVE; PRAGMA application_id={APP_ID};"
                                 f"PRAGMA user_version={SCHEMA};" + _DDL + "COMMIT;")
            finally:
                db.close()

    @contextmanager
    def transaction(self, *, write=False) -> Iterator[sqlite3.Connection]:
        db = _connect(self.path)
        try:
            _check_version(db)
            if not write:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        finally:
            db.close()

    @contextmanager
    def job(self):
        if not self.jobs.acquire(blocking=False):
            raise Problem("WORKSPACE_BUSY")
        try:
            yield
        finally:
            self.jobs.release()


def one(db, query, params=()):
    row = db.execute(query, params).fetchone()
    if not row:
        raise Problem("NOT_FOUND")
    return row


def project_record(db, project: str):
    return one(db, "SELECT * FROM projects WHERE id=?", (project,))


def create(db, info, demo=False):
    now, project = stamp(), identifier()
    db.execute("INSERT INTO projects(id, info, demo, created, updated) VALUES(?,?,?,?,?)",
               (project, dumps(info), int(demo), now, now))
    return project


def project_list(db):
    query = """
        SELECT p.*,
          (SELECT COUNT(*) FROM datasets WHERE project=p.id) AS datasets,
          (SELECT COUNT(*) FROM targets WHERE project=p.id) AS candidates,
          (SELECT COUNT(*) FROM reports WHERE project=p.id) AS reports
        FROM projects p ORDER BY demo, updated DESC
    """
    return [{**dict(row), "info": json.loads(row["info"]), "demo": bool(row["demo"])}
            for row in db.execute(query)]


def dataset_list(db, project):
    results = []
    for row in db.execute("SELECT id, created, name, summary, options FROM datasets "
                          "WHERE project=? ORDER BY rowid", (project,)):
        results.append(dict(id=row["id"], name=row["name"], created=row["created"],
                            options=json.loads(row["options"]), **json.loads(row["summary"])))
    return results


def _key_record(key):
    return checksum(key), key["identifier"], key["namespace"], key["taxon"]


def add_target(db, project, key, *, origin="MANUAL"):
    fields = _key_record(key)
    db.execute("INSERT INTO targets(project,id,identifier,namespace,taxon,origin,created) "
               "VALUES(?,?,?,?,?,?,?) ON CONFLICT(project,id) DO NOTHING",
               (project, *fields, origin, stamp()))
    return fields[0]


def append_run(db, project, run, raw, options, plan, *, dataset_id=None):
    from .discovery import observation_rows, summarize

    summary = summarize(run)
    if summary["sha256"] != digest(raw):
        raise Problem("SOURCE_CHANGED")
    if db.execute("SELECT 1 FROM datasets WHERE project=? AND run_id=?", (project, run.run_id)).fetchone():
        raise Problem("DUPLICATE_RUN")
    now, dataset = stamp(), dataset_id or identifier()
    summary["declarations"] = plan.details()
    summary["plan_hash"] = checksum(plan.model_dump())
    db.execute("INSERT INTO datasets VALUES(?,?,?,?,?,?,?,?,?,?)",
               (dataset, project, now, plan.name, run.run_id, summary["sha256"],
                dumps(options), dumps(plan.model_dump()), dumps(summary), raw))

    def entries():
        for row in observation_rows(run):
            record = row["identifier"]
            yield (identifier(), project, dataset, row["position"], row["key_id"], record["raw_identifier"],
                   row["key"]["identifier"] if row["key"] else None, row["truth"], int(row["qc_failed"]),
                   int(record["status"] == "UNRESOLVED_AMBIGUOUS"), int(record["raw_occurrence_count"] > 1),
                   *packed(row))

    db.executemany("INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", entries())
    db.executemany("INSERT INTO targets VALUES(?,?,?,?,?,?,?) ON CONFLICT(project,id) DO NOTHING",
                   ((project, *_key_record(c.key.model_dump()), "DISCOVERY", now) for c in run.candidates))
    db.execute("UPDATE projects SET revision=revision+1, updated=? WHERE id=?", (now, project))
    return dict(id=dataset, created=now, options=options, **summary)


def _page(db, query, params, offset, limit, order):
    total = db.execute(f"SELECT COUNT(*) FROM ({query})", params).fetchone()[0]
    rows = db.execute(query + f" ORDER BY {order} LIMIT ? OFFSET ?", (*params, limit, offset))
    return dict(total=total, offset=offset, limit=limit, items=[dict(row) for row in rows])


def target_record(db, project, target):
    return dict(one(db, "SELECT * FROM targets WHERE project=? AND id=?", (project, target)))


def candidates(db, project, *, search="", dataset=None, status="ALL", offset=0, limit=30):
    filters = ["t.project=?"]
    params = [project]
    if search:
        filters.append("instr(lower(t.identifier),lower(?))>0")
        params.append(search)
    if dataset:
        filters.append("""EXISTS (SELECT 1 FROM observations m WHERE m.project=t.project AND m.target=t.id
                          AND m.dataset=? AND m.truth='T')""")
        params.append(dataset)
    if status == "DRAFT":
        filters.append("d.version IS NOT NULL")
    if status == "REVIEWED":
        filters.append("r.decision IS NOT NULL")
    if status == "PENDING":
        filters.append("r.decision IS NULL")
    if status == "NEW":
        filters.append("r.decision IS NULL AND d.version IS NULL")
    if status == "MANUAL":
        filters.append("t.origin='MANUAL'")
    extra = {"QC": "HAVING SUM(o.failed)>0", "MULTIPLE": "HAVING matched_tables>1",
             "SINGLE": "HAVING matched_tables=1", "UNKNOWN": "HAVING unknowns>0"}.get(status, "")
    query = f"""
        SELECT t.*, COUNT(o.id) AS observed,
          COUNT(DISTINCT CASE WHEN o.truth='T' THEN src.source_hash END) AS matched_tables,
          COUNT(DISTINCT src.source_hash) AS seen_tables, COUNT(DISTINCT o.dataset) AS seen_runs,
          COALESCE(SUM(o.truth='T'),0) AS matches, COALESCE(SUM(o.truth='F'),0) AS nonmatches,
          COALESCE(SUM(o.truth='U'),0) AS unknowns, COALESCE(SUM(o.failed),0) AS failed,
          COALESCE(SUM(o.repeated),0) AS repeated, d.version AS draft_version,
          r.decision, r.id AS report_id, r.revision AS report_revision
        FROM targets t LEFT JOIN observations o ON o.project=t.project AND o.target=t.id
        LEFT JOIN datasets src ON src.id=o.dataset AND src.project=t.project
        LEFT JOIN drafts d ON d.project=t.project AND d.target=t.id
        LEFT JOIN reports r ON r.id=(SELECT rr.id FROM reports rr WHERE rr.target=t.id AND rr.project=t.project
                                     ORDER BY rr.created DESC LIMIT 1)
        WHERE {" AND ".join(filters)} GROUP BY t.project,t.id {extra}
    """
    return _page(db, query, params, offset, limit, "t.identifier,t.namespace,t.taxon")


def row_view(row):
    result = unpacked(row)
    rec, key = result["identifier"], result["key"]
    if ((result["position"], result["key_id"], result["truth"], rec["raw_identifier"],
         key["identifier"] if key else None, int(result["qc_failed"]),
         int(rec["status"] == "UNRESOLVED_AMBIGUOUS"), int(rec["raw_occurrence_count"] > 1)) !=
            tuple(row[k] for k in ("position", "target", "truth", "raw_id", "resolved_id",
                                    "failed", "ambiguous", "repeated"))
            or (checksum(key) if key else None) != result["key_id"]):
        raise Problem("SNAPSHOT_DAMAGED")
    return dict(id=row["id"], dataset=row["dataset"], **result)


def observations(db, project, *, dataset=None, target=None, search="", status="ALL", offset=0, limit=30):
    filters, params = ["o.project=?"], [project]
    if dataset:
        filters.append("o.dataset=?")
        params.append(dataset)
    if target:
        filters.append("o.target=?")
        params.append(target)
    if search:
        filters.append("(instr(lower(o.raw_id),lower(?))>0 OR instr(lower(o.resolved_id),lower(?))>0)")
        params.extend([search, search])
    if status in ("T", "F", "U"):
        filters.append("o.truth=?")
        params.append(status)
    extra = {"QC": "o.failed=1", "REPEATED": "o.repeated=1", "UNMAPPED": "o.target IS NULL",
             "AMBIGUOUS": "o.ambiguous=1"}.get(status)
    if extra:
        filters.append(extra)
    query = f"""SELECT o.*, d.created AS imported, t.id AS candidate_id
        FROM observations o JOIN datasets d ON o.dataset=d.id
        LEFT JOIN targets t ON o.project=t.project AND o.target=t.id
        WHERE {" AND ".join(filters)}"""
    page = _page(db, query, params, offset, limit, "imported,o.position")
    page["items"] = [dict(candidate_id=row["candidate_id"], **row_view(row)) for row in page["items"]]
    return page


def evidence_stats(db, project, target):
    return [dict(row) for row in db.execute("""
        SELECT dataset, COUNT(*) AS observed, SUM(truth='T') AS matches,
               SUM(truth='F') AS nonmatches, SUM(truth='U') AS unknowns,
               SUM(failed) AS failed, SUM(repeated) AS repeated
        FROM observations WHERE project=? AND target=? GROUP BY dataset
    """, (project, target))]


def draft(db, project, target):
    row = db.execute("SELECT * FROM drafts WHERE project=? AND target=?", (project, target)).fetchone()
    if not row:
        return {"version": 0, "content": None}
    return dict(version=row["version"], updated=row["updated"], content=json.loads(row["content"]))


def save_draft(db, project, target, content, version):
    if draft(db, project, target)["version"] != version:
        raise Problem("DRAFT_CONFLICT")
    now = stamp()
    db.execute("""INSERT INTO drafts VALUES(?,?,?,?,?) ON CONFLICT(project,target) DO UPDATE SET
                  content=excluded.content, updated=excluded.updated, version=excluded.version""",
               (project, target, dumps(content), now, version + 1))
    db.execute("UPDATE projects SET updated=? WHERE id=?", (now, project))
    return dict(version=version + 1, updated=now)


def reports(db, project, *, target=None, offset=0, limit=30, search=""):
    filters, params = ["r.project=?"], [project]
    if target:
        filters.append("r.target=?")
        params.append(target)
    if search:
        filters.append("(instr(lower(t.identifier),lower(?))>0 OR instr(lower(r.hypothesis),lower(?))>0)")
        params.extend([search, search])
    query = f"""
        SELECT r.id,r.created,r.revision,r.decision,r.hypothesis,r.sha256,r.target,
               t.identifier,t.namespace,t.taxon FROM reports r JOIN targets t
        ON t.project=r.project AND t.id=r.target WHERE {" AND ".join(filters)}
    """
    return _page(db, query, params, offset, limit, "r.created DESC")


def report(db, project, report_id):
    row = one(db, "SELECT * FROM reports WHERE project=? AND id=?", (project, report_id))
    return dict(id=report_id, sha256=row["sha256"], created=row["created"], content=unpacked(row))


def save_report(db, project, target, content):
    now, report_id = stamp(), identifier()
    db.execute("INSERT INTO reports VALUES(?,?,?,?,?,?,?,?,?)",
               (report_id, project, target, now, content["coverage"]["revision"],
                content["report"]["assessment"]["decision"], content["case"]["hypothesis"], *packed(content)))
    db.execute("UPDATE projects SET updated=? WHERE id=?", (now, project))
    return report(db, project, report_id)
