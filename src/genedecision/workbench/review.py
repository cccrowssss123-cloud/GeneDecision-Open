"""Bind a human's draft to actual rows and the exact project revision they saw."""
from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from . import CLASSIFICATION, WARNING, VERSION, store
from .evaluation import Context, EvaluationError, Review, evaluate_case
from .validation import Digest, Key, Label, Payload, Problem, checksum, dumps

Short = Annotated[str, Field(max_length=500)]
Long = Annotated[str, Field(max_length=32000)]


class Project(Payload):
    project_name: Label
    organism: Label = "UNKNOWN"
    disease: Label = "UNKNOWN"
    tissue: Label = "UNKNOWN"
    phenotype: Label = "UNKNOWN"
    drug_or_treatment: Label = "UNKNOWN"
    research_question: Annotated[str, Field(max_length=32000)] = "UNKNOWN"


class Judgment(Payload):
    support: Literal["SUPPORT", "CONTRADICT", "NEUTRAL", "UNKNOWN"] = "UNKNOWN"
    directness: Literal["DIRECT", "INDIRECT", "CONTEXT_ONLY", "UNKNOWN"] = "UNKNOWN"
    design_type: Literal["PERTURBATIONAL", "OBSERVATIONAL", "ASSOCIATIONAL", "UNKNOWN"] = "UNKNOWN"
    mechanistic_relevance: Literal["MECHANISTIC", "NON_MECHANISTIC", "UNKNOWN"] = "UNKNOWN"
    rationale: Long = ""


class Facts(Payload):
    modality: Short | None = None
    independence_group: Short | None = None
    intervention_kind: Literal[
        "GENETIC", "FUNCTIONAL", "LONGITUDINAL_RESPONSE", "OBSERVATIONAL_ASSOCIATION",
        "EXPRESSION_CORRELATION", "UNKNOWN",
    ] | None = None
    comparator_identified: bool | None = None
    outcome_relevant: bool | None = None
    model_matches: bool | None = None
    treatment_phenotype_matches: bool | None = None
    treatment_specificity_tested: bool | None = None
    perturbation_specificity_tested: bool | None = None
    basis: Long = ""


class RowSelection(Payload):
    kind: Literal["ROW"]
    id: Key
    review: Judgment = Judgment()
    context: Facts = Facts()


class Citation(Payload):
    kind: Literal["PUBLIC", "NOTE"]
    id: Key
    source_name: Short = ""
    source_identifier: Short = ""
    summary: Long = ""
    locator: Long = ""
    retrieved_at: Short | None = None
    review: Judgment = Judgment()
    context: Facts = Facts()


class Draft(Payload):
    hypothesis: Long = ""
    reviewer_id: Short = ""
    items: Annotated[list[RowSelection | Citation], Field(max_length=100)] = []
    selection_note: Long = ""


class Selection(Payload):
    project: Key
    target: Digest
    revision: Annotated[int, Field(ge=0)]
    version: Annotated[int, Field(ge=0)]
    content: Draft


class Confirmation(Selection):
    confirmed: bool
    confirmed_hypothesis: str
    scope_confirmed: bool


def read_selection(db, data: Selection):
    project = store.project_record(db, data.project)
    target = store.target_record(db, data.project, data.target)
    if project["revision"] != data.revision:
        raise Problem("PROJECT_CHANGED")
    if store.draft(db, data.project, data.target)["version"] != data.version:
        raise Problem("DRAFT_CONFLICT")
    if len(dumps(data.content.model_dump()).encode()) > 2_000_000:
        raise Problem("REVIEW_TOO_LARGE")
    ids, rows = set(), {}
    for entry in data.content.items:
        if entry.id in ids:
            raise Problem("DUPLICATE_ITEM_ID")
        ids.add(entry.id)
        if isinstance(entry, RowSelection):
            record = store.one(db, "SELECT * FROM observations WHERE project=? AND target=? AND id=?",
                               (data.project, data.target, entry.id))
            row = store.row_view(record)
            if checksum(row["key"]) != data.target:
                raise Problem("SNAPSHOT_DAMAGED")
            rows[entry.id] = row
    return project, target, rows


def save(db, data: Selection):
    read_selection(db, data)
    return store.save_draft(db, data.project, data.target, data.content.model_dump(), data.version)


def _evidence(entry, rows, datasets, key):
    review, context = entry.review.model_dump(), entry.context.model_dump(exclude_none=True)
    try:
        Review.model_validate(review)
    except ValidationError:
        raise Problem("RATIONALE_REQUIRED") from None
    try:
        Context.model_validate(context)
    except ValidationError:
        raise Problem("BASIS_REQUIRED") from None
    common = dict(id=entry.id, review=review, context=context)
    if isinstance(entry, RowSelection):
        row = rows[entry.id]
        dataset = datasets[row["dataset"]]
        summary = (f'{dataset["name"]} · record {row["locator"]["logical_record"]} · '
                   f'identifier {row["identifier"]["raw_identifier"]} · exploratory result {row["truth"]} · '
                   f'{WARNING}')
        if row["qc_failed"]:
            summary += " · DECLARED_QC_FAILURE"
        return dict(**common, scope="USER", source_type="LOCAL_RESULT_ROW",
                    source_name="Local result table", source_identifier=dataset["sha256"],
                    summary=summary, retrieved_at=None,
                    trace=dict(candidate=key, dataset=dataset, observation=row))
    if not all(x.strip() for x in (entry.source_name, entry.source_identifier, entry.summary)):
        raise Problem("CITATION_INCOMPLETE")
    public = entry.kind == "PUBLIC"
    if public and not entry.retrieved_at:
        raise Problem("CITATION_DATE_REQUIRED")
    return dict(**common, scope="PUBLIC" if public else "USER",
                source_type="MANUAL_PUBLIC_EXCERPT" if public else "LOCAL_RESEARCH_NOTE",
                source_name=entry.source_name, source_identifier=entry.source_identifier,
                summary=entry.summary, retrieved_at=entry.retrieved_at,
                trace=dict(candidate=key, locator=entry.locator, origin="CALLER_ENTERED",
                           verification="NOT_PERFORMED"))


def assess(db, data: Confirmation):
    project, target, rows = read_selection(db, data)
    draft = data.content
    if not data.confirmed or not draft.hypothesis.strip() or data.confirmed_hypothesis != draft.hypothesis:
        raise Problem("HYPOTHESIS_UNCONFIRMED")
    if not data.scope_confirmed:
        raise Problem("SCOPE_UNCONFIRMED")
    if not draft.reviewer_id.strip():
        raise Problem("REVIEWER_REQUIRED")
    if not draft.items:
        raise Problem("EVIDENCE_REQUIRED")
    if target["identifier"] != target["identifier"].strip():
        raise Problem("IDENTIFIER_WHITESPACE")
    datasets = {d["id"]: d for d in store.dataset_list(db, data.project)}
    stats = store.evidence_stats(db, data.project, data.target)
    available = sum(s["observed"] for s in stats)
    key = {k: target[k] for k in ("identifier", "taxon", "namespace")}
    if checksum(key) != data.target:
        raise Problem("SNAPSHOT_DAMAGED")
    items = [_evidence(entry, rows, datasets, key) for entry in draft.items]
    if len(dumps(items).encode()) > 6_000_000:
        raise Problem("REVIEW_TOO_LARGE")
    case = dict(project=json.loads(project["info"]), gene=key["identifier"],
                hypothesis=draft.hypothesis, confirmed=True, reviewer_id=draft.reviewer_id, items=items)
    try:
        result = evaluate_case(case)
    except EvaluationError as exc:
        raise Problem(exc.code) from None
    result.update(
        workbench_version=VERSION, classification=CLASSIFICATION, warning=WARNING,
        coverage=dict(
            revision=data.revision, target=target, demo=bool(project["demo"]),
            available_rows=available, selected_rows=len(rows), excluded_rows=available - len(rows),
            qc_flagged_rows=sum(s["failed"] for s in stats),
            selected_qc_flagged_rows=sum(row["qc_failed"] for row in rows.values()),
            datasets=[dict(**s, name=datasets[s["dataset"]]["name"],
                           run_id=datasets[s["dataset"]]["run_id"]) for s in stats],
            selection_note=draft.selection_note, scope_confirmed=True,
            missing_dataset_semantics="NO_OBSERVATION_IS_NOT_NEGATIVE_EVIDENCE",
        ),
    )
    saved = store.save_report(db, data.project, data.target, result)
    store.save_draft(db, data.project, data.target, draft.model_dump(), data.version)
    return saved
