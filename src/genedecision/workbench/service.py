"""Finite local command surface. No arbitrary file path, query, or process command."""
from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Literal, TypeVar

from pydantic import Field, ValidationError

from . import VERSION, WARNING, store
from .audit import checked_report, verify_project
from .brief import guidance
from .discovery import Source, discover, preview, validated_plan
from .exports import Export, export
from .review import Confirmation, Project, Selection, assess, save
from .sample import ensure_example
from .validation import Digest, Key, Label, Payload, Problem, stamp

T = TypeVar("T", bound=Payload)


class Empty(Payload):
    pass


class ProjectId(Payload):
    project: Key


class ChangeProject(ProjectId):
    info: Project
    revision: int


class Target(ProjectId):
    target: Digest


class AddTarget(ProjectId):
    identifier: Label
    namespace: Label
    taxon: Label


class Item(ProjectId):
    id: Key


class Page(ProjectId):
    search: Annotated[str, Field(max_length=500)] = ""
    offset: Annotated[int, Field(ge=0, le=100_000_000)] = 0
    limit: Annotated[int, Field(ge=1, le=100)] = 24


class Candidates(Page):
    dataset: Key | None = None
    status: Literal["ALL", "NEW", "DRAFT", "REVIEWED", "PENDING", "QC", "UNKNOWN", "SINGLE", "MULTIPLE", "MANUAL"] = "ALL"


class Rows(Page):
    dataset: Key | None = None
    target: Digest | None = None
    status: Literal["ALL", "T", "F", "U", "QC", "REPEATED", "UNMAPPED", "AMBIGUOUS"] = "ALL"


class Reports(Page):
    target: Digest | None = None


class Import(ProjectId):
    source: Source | None = None
    prior: Key | None = None
    sha256: Digest
    plan: dict


def _check_project(info: Project):
    if not info.research_question.strip() or info.research_question != info.research_question.strip():
        raise Problem("CHECK_PROJECT")
    return info.model_dump()


def _read_write_project(db, project):
    record = store.project_record(db, project)
    if record["demo"]:
        raise Problem("EXAMPLE_READ_ONLY")
    return record


def _stored_source(db, project, dataset):
    row = store.one(db, "SELECT raw,options,plan FROM datasets WHERE id=? AND project=?", (dataset, project))
    return Source.from_bytes(row["raw"], **json.loads(row["options"])), json.loads(row["plan"])


def _import(workspace, request: Import):
    if bool(request.source) == bool(request.prior):
        raise Problem("ONE_SOURCE_REQUIRED")
    with workspace.transaction() as db:
        _read_write_project(db, request.project)
        source = request.source or _stored_source(db, request.project, request.prior)[0]
    raw = source.unpack()
    options = source.model_dump(exclude={"data"})
    plan = validated_plan(request.plan)
    run = discover(raw, options, plan, request.sha256)
    with workspace.transaction(write=True) as db:
        _read_write_project(db, request.project)
        return store.append_run(db, request.project, run, raw, options, plan)


def _overview(db, project):
    record = store.project_record(db, project)
    counts = db.execute("""
        SELECT COUNT(*) AS candidates,
          SUM(EXISTS (SELECT 1 FROM reports r WHERE r.project=t.project AND r.target=t.id)) AS reviewed,
          SUM(EXISTS (SELECT 1 FROM observations o WHERE o.project=t.project AND o.target=t.id
              AND o.failed=1)) AS flagged
        FROM targets t WHERE project=?
    """, (project,)).fetchone()
    reports = store.reports(db, project, limit=5)
    return dict(id=project, info=json.loads(record["info"]), demo=bool(record["demo"]),
                revision=record["revision"], datasets=store.dataset_list(db, project),
                counts={k: v or 0 for k, v in dict(counts).items()}, recent=reports)


def _candidate(db, data):
    target = store.target_record(db, data.project, data.target)
    draft = store.draft(db, data.project, data.target)
    ids = [item["id"] for item in (draft["content"] or {}).get("items", []) if item["kind"] == "ROW"]
    selected = [store.row_view(store.one(db, "SELECT * FROM observations WHERE id=? AND project=? AND target=?",
                                         (key, data.project, data.target))) for key in ids]
    return dict(target=target, draft=draft, selected=selected,
                stats=store.evidence_stats(db, data.project, data.target),
                reports=store.reports(db, data.project, target=data.target, limit=10))


def _report_view(report):
    data = report["content"]
    return {
        **{k: report[k] for k in ("id", "created", "sha256")},
        **{k: data[k] for k in ("case", "coverage", "report", "warnings", "hypothesis", "versions")},
        "guidance": guidance(data["report"]["assessment"]),
        "references": [{k: item[k] for k in ("item_id", "interpretation_id", "run_id")}
                       for item in data["interpretations"]],
    }


def _dispatch(workspace, operation, args):
    def parse(model: type[T]) -> T:
        return model.model_validate(args)

    if operation in ("start", "example"):
        parse(Empty)
        with workspace.transaction(write=True) as db:
            projects = store.project_list(db)
            if not projects or operation == "example":
                current = ensure_example(db)
                projects = store.project_list(db)
            else:
                current = projects[0]["id"]
            return dict(projects=projects, current=current, version=VERSION, warning=WARNING)
    if operation == "create":
        info = _check_project(parse(Project))
        with workspace.transaction(write=True) as db:
            return dict(id=store.create(db, info))
    if operation == "update":
        data = parse(ChangeProject)
        info = _check_project(data.info)
        with workspace.transaction(write=True) as db:
            current = _read_write_project(db, data.project)
            if data.revision != current["revision"]:
                raise Problem("PROJECT_CHANGED")
            from .validation import dumps
            db.execute("UPDATE projects SET info=?,revision=revision+1,updated=? WHERE id=?",
                       (dumps(info), stamp(), data.project))
            return _overview(db, data.project)
    if operation == "add_target":
        data = parse(AddTarget)
        with workspace.transaction(write=True) as db:
            _read_write_project(db, data.project)
            key = store.add_target(db, data.project, data.model_dump(exclude={"project"}))
            db.execute("UPDATE projects SET updated=? WHERE id=?", (stamp(), data.project))
            return dict(id=key)
    if operation in ("import", "export", "preview", "repeat", "verify"):
        with workspace.job():
            if operation == "import":
                return _import(workspace, parse(Import))
            if operation == "export":
                return export(workspace, parse(Export))
            if operation == "preview":
                return preview(parse(Source))
            if operation == "repeat":
                item = parse(Item)
                with workspace.transaction() as db:
                    source, plan = _stored_source(db, item.project, item.id)
                return dict(preview=preview(source), plan=plan)
            with workspace.transaction() as db:
                return verify_project(db, parse(ProjectId).project)
    if operation in ("draft", "evaluate"):
        with workspace.transaction(write=True) as db:
            if operation == "draft":
                data = parse(Selection)
                _read_write_project(db, data.project)
                return save(db, data)
            data = parse(Confirmation)
            _read_write_project(db, data.project)
            saved = assess(db, data)
            return _report_view(checked_report(db, data.project, saved["id"]))
    with workspace.transaction() as db:
        if operation == "projects":
            parse(Empty)
            return dict(projects=store.project_list(db))
        if operation == "overview":
            return _overview(db, parse(ProjectId).project)
        if operation == "candidate":
            return _candidate(db, parse(Target))
        if operation == "candidates":
            return store.candidates(db, **parse(Candidates).model_dump())
        if operation == "rows":
            return store.observations(db, **parse(Rows).model_dump())
        if operation == "row":
            data = parse(Item)
            return store.row_view(store.one(db, "SELECT * FROM observations WHERE id=? AND project=?",
                                             (data.id, data.project)))
        if operation == "reports":
            return store.reports(db, **parse(Reports).model_dump())
        if operation == "report":
            data = parse(Item)
            return _report_view(checked_report(db, data.project, data.id))
    raise Problem("UNKNOWN_OPERATION")


def call(workspace: store.Workspace, operation: str, args: dict):
    if type(operation) is not str or type(args) is not dict:
        raise Problem("INVALID_REQUEST")
    try:
        return _dispatch(workspace, operation, args)
    except Problem:
        raise
    except ValidationError:
        raise Problem("INVALID_REQUEST") from None
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise Problem("WORKSPACE_BUSY") from None
        raise Problem("DATABASE_UNAVAILABLE") from None
    except (sqlite3.Error, OSError):
        raise Problem("LOCAL_STORAGE_ERROR") from None
