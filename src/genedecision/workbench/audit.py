"""Read-only consistency checks. A digest is not authentication or scientific validation."""
from __future__ import annotations

import json
from itertools import zip_longest

from ..decision.deterministic import DeterministicDecisionProvider
from ..decision.red_team import screen_red_team
from ..models.decision_core import DecisionInput, DecisionReport, DecisionRun
from ..models.interpretation import InterpretationRequest, InterpretationRun, validate_rationale_references
from . import CLASSIFICATION, WARNING, store
from .discovery import Source, discover, observation_rows, summarize, validated_plan
from .evaluation import EvaluationCase
from .review import Project, Selection, read_selection
from .validation import Problem, checksum, digest


def _same(verified):
    if not verified:
        raise Problem("SNAPSHOT_DAMAGED")


def replay(db, project, dataset):
    record = store.one(db, "SELECT * FROM datasets WHERE id=? AND project=?", (dataset, project))
    options = json.loads(record["options"])
    Source(data="", **options)
    plan = validated_plan(json.loads(record["plan"]))
    run = discover(record["raw"], options, plan, record["source_hash"])
    _same(run.run_id == record["run_id"] and plan.name == record["name"])
    summary = {**summarize(run), "declarations": plan.details(), "plan_hash": checksum(plan.model_dump())}
    _same(summary == json.loads(record["summary"]))
    rows = db.execute("SELECT * FROM observations WHERE dataset=? AND project=? ORDER BY position",
                      (dataset, project))
    for stored, expected in zip_longest(rows, observation_rows(run)):
        _same(stored is not None and expected is not None)
        _same(store.row_view(stored) == dict(id=stored["id"], dataset=dataset, **expected))
    return record, run


def verify_report(record):
    try:
        data = record["content"]
        _same(checksum(data) == record["sha256"])
        case, decision = data["case"], data["decision_run"]
        EvaluationCase.model_validate(case)
        DecisionRun.model_validate(decision)
        _same(data["scientific_status"] == WARNING and data["scientific_validation"] == "NOT_PERFORMED")
        _same(data["project"] == dict(**case["project"], candidate_genes=[case["gene"]]))
        report = DecisionReport.model_validate(data["report"])
        request = DecisionInput.model_validate_json(decision["input_snapshot"])
        _same(request.model_dump(mode="json") == data["decision_input"])
        _same(digest(decision["input_snapshot"].encode()) ==
              report.input_snapshot_hash == decision["input_snapshot_hash"])
        _same(decision["status"] == "SUCCEEDED" and report.run_id == decision["run_id"])
        _same(request.hypothesis.exact_text == case["hypothesis"])
        _same(request.gene == case["gene"] and request.hypothesis.hypothesis_id == report.hypothesis_id)
        _same(request.hypothesis.model_dump(mode="json") == data["hypothesis"])
        _same(request.project_name == case["project"]["project_name"] == report.project_name == decision["project_name"])
        _same(decision["hypothesis_id"] == request.hypothesis.hypothesis_id)
        project_context = dict(case["project"], gene=case["gene"])
        project_context["treatment"] = project_context.pop("drug_or_treatment")
        _same(request.project_context.model_dump(mode="json") == project_context)
        _same(request.provider == DeterministicDecisionProvider.identity)
        _same(request.provider.model_dump(mode="json") == decision["provider"])
        _same(screen_red_team(request.selected, request.factual_context) == request.red_team_review)
        _same(DeterministicDecisionProvider().assess(request) == report.assessment)
        selected = {s.interpretation.interpretation_id: s for s in request.selected}
        contexts = {c.interpretation_id: c for c in request.factual_context}
        _same(len(selected) == len(data["interpretations"]) == len(case["items"]) == len(contexts))
        _same(len(set(item["id"] for item in case["items"])) == len(selected))
        _same(len({e["interpretation_id"] for e in data["interpretations"]}) == len(selected))
        _same(set(selected) == set(report.selected_interpretation_ids))
        for item, entry in zip(case["items"], data["interpretations"], strict=True):
            run = entry["run"]
            InterpretationRun.model_validate(run)
            _same(digest(run["input_snapshot"].encode()) == run["input_snapshot_hash"])
            _same(run["provider_type"] == "HUMAN" and run["status"] == "SUCCEEDED")
            _same(run["reviewer_id"] == case["reviewer_id"])
            req = InterpretationRequest.model_validate_json(run["input_snapshot"])
            _same(req.model_dump(mode="json") == entry["request"])
            _same(req.hypothesis == request.hypothesis and req.project_context == request.project_context)
            _same(run["hypothesis_id"] == report.hypothesis_id and run["project_name"] == request.project_name)
            _same(item["id"] == entry["evidence_id"] == run["evidence_id"])
            _same(item["id"] == req.evidence_record.evidence_id == entry["item_id"])
            sources = {r.record_type: r.fields for r in req.source_metadata.records}
            _same(sources["WorkbenchItem"] == item and sources["WorkbenchTrace"] == item["trace"])
            match = selected[entry["interpretation_id"]]
            _same(match.interpretation_snapshot_hash == run["input_snapshot_hash"])
            _same(run["run_id"] == entry["run_id"] == match.run_id == match.interpretation.run_id)
            _same(match.interpretation.evidence_id == item["id"] == match.provenance.evidence_id)
            _same(match.provider.reviewer_id == case["reviewer_id"])
            _same(req.evidence_record.gene == case["gene"] and req.evidence_record.summary == item["summary"].strip())
            _same(req.evidence_record.source_scope.value == item["scope"] == match.provenance.source_scope.value)
            for key in ("source_name", "source_type", "source_identifier"):
                _same(getattr(req.evidence_record, key) == item[key] == getattr(match.provenance, key))
            for key, value in item["review"].items():
                _same(entry["interpretation"][key] == value)
            context = contexts[entry["interpretation_id"]]
            fields = context.model_dump(mode="json", exclude={"interpretation_id", "source_references", "risk_observations"})
            # The baseline has no fields for the two archived specificity flags.
            for key, value in fields.items():
                default = "UNKNOWN" if key == "intervention_kind" else None
                _same(item["context"].get(key, default) == value)
            validate_rationale_references(req, context.source_references)
            _same(match.interpretation.model_dump(mode="json") == entry["interpretation"])
            validate_rationale_references(req, match.interpretation.rationale_references)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        raise Problem("SNAPSHOT_DAMAGED") from None


def _verify_drafts(db, project, revision):
    for row in db.execute("SELECT * FROM drafts WHERE project=?", (project,)):
        content = json.loads(row["content"])
        selection = Selection(project=project, target=row["target"], revision=revision,
                              version=row["version"], content=content)
        _same(selection.version > 0 and selection.content.model_dump() == content)
        # An unfinished review is legitimate. Only saved structure, identity and
        # the link to the original evidence are checked. Do not require approval.
        read_selection(db, selection)


def _verify_coverage(db, project, row, data, datasets):
    cov = data["coverage"]
    target = store.target_record(db, project["id"], row["target"])
    _same(cov["target"] == target and cov["demo"] == bool(project["demo"]))
    _same(cov["scope_confirmed"] is True and data["case"]["confirmed"] is True)
    _same(0 <= cov["revision"] == row["revision"] <= project["revision"])
    key = {k: target[k] for k in ("identifier", "taxon", "namespace")}
    _same(data["case"]["gene"] == key["identifier"])
    # Later imports must not invalidate earlier reports. Compare only the
    # immutable runs included in the original coverage snapshot.
    stats = {s["dataset"]: s for s in store.evidence_stats(db, project["id"], row["target"])}
    included = set()
    observed, failed = 0, 0
    for original in cov["datasets"]:
        dataset = original["dataset"]
        _same(dataset not in included)
        included.add(dataset)
        expected = stats[dataset]
        source = datasets[dataset]
        _same(original == dict(**expected, name=source["name"], run_id=source["run_id"]))
        observed += expected["observed"]
        failed += expected["failed"]
    selected, flagged = 0, 0
    for item in data["case"]["items"]:
        _same(item["trace"]["candidate"] == key)
        if item["source_type"] != "LOCAL_RESULT_ROW":
            continue
        stored = store.one(db, "SELECT * FROM observations WHERE id=? AND target=? AND project=?",
                           (item["id"], row["target"], project["id"]))
        _same(stored["dataset"] in included)
        source = datasets[stored["dataset"]]
        _same(source == item["trace"]["dataset"] and item["source_identifier"] == source["sha256"])
        _same(store.row_view(stored) == item["trace"]["observation"])
        selected += 1
        flagged += stored["failed"]
    _same((observed, selected, observed - selected, failed, flagged) ==
          tuple(cov[k] for k in ("available_rows", "selected_rows", "excluded_rows",
                                 "qc_flagged_rows", "selected_qc_flagged_rows")))


def _checked_report(db, record, row, by_id):
    report = store.report(db, record["id"], row["id"])
    verify_report(report)
    data = report["content"]
    _same(data["classification"] == CLASSIFICATION and data["warning"] == WARNING)
    _verify_coverage(db, record, row, data, by_id)
    _same(data["report"]["assessment"]["decision"] == row["decision"])
    _same(data["case"]["hypothesis"] == row["hypothesis"])
    return report


def checked_report(db, project, report_id):
    record = store.project_record(db, project)
    row = store.one(db, "SELECT id,target,revision,decision,hypothesis FROM reports WHERE id=? AND project=?",
                    (report_id, project))
    try:
        return _checked_report(db, record, row, {d["id"]: d for d in store.dataset_list(db, project)})
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, RecursionError):
        raise Problem("SNAPSHOT_DAMAGED") from None


def _verify_project(db, project):
    record = store.project_record(db, project)
    info = Project.model_validate_json(record["info"])
    _same(info.research_question.strip() == info.research_question and bool(info.research_question))
    datasets = store.dataset_list(db, project)
    _same(record["demo"] in (0, 1) and record["revision"] >= len(datasets))
    by_id = {d["id"]: d for d in datasets}
    _same(len(by_id) == len(datasets))
    keys = set()
    for dataset in datasets:
        _, run = replay(db, project, dataset["id"])
        keys.update(checksum(c.key.model_dump()) for c in run.candidates)
        del run
    for target in db.execute("SELECT * FROM targets WHERE project=?", (project,)):
        key = {k: target[k] for k in ("identifier", "taxon", "namespace")}
        _same(checksum(key) == target["id"])
        _same(target["origin"] in ("DISCOVERY", "MANUAL"))
        _same(target["id"] in keys or target["origin"] == "MANUAL")
        keys.discard(target["id"])
    _same(not keys)
    _verify_drafts(db, project, record["revision"])
    count = 0
    for row in db.execute("SELECT id,target,revision,decision,hypothesis FROM reports WHERE project=?", (project,)):
        _checked_report(db, record, row, by_id)
        count += 1
    return dict(datasets=len(datasets), rows=sum(d["rows"] for d in datasets), reports=count,
                status="REPLAY_MATCHED", warning=WARNING, scientific_validation="NOT_PERFORMED")


def verify_project(db, project):
    store.project_record(db, project)
    try:
        return _verify_project(db, project)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, RecursionError):
        raise Problem("SNAPSHOT_DAMAGED") from None
