"""Synthetic, offline integration checks for the local researcher workflow."""

import copy
import hashlib
import json
import socket
import traceback

import pytest

from genedecision.models.decision_core import DecisionInput, DecisionReport, canonical_decision_snapshot
from genedecision.models.interpretation import InterpretationRequest, validate_rationale_references
from genedecision.workbench import evaluation
from genedecision.workbench.evaluation import EvaluationError, evaluate_case


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network forbidden in synthetic workbench test")
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def item(item_id="synthetic-row-1", **overrides):
    result = {
        "id": item_id, "scope": "USER", "source_type": "manual-table",
        "source_name": "Synthetic fixture", "source_identifier": "synthetic-table-A",
        "summary": "Synthetic measurement for contract testing only.",
        "retrieved_at": None,
        "trace": {"file": "synthetic.tsv", "row": 2,
                  "raw": {"effect": "0.123456789012345678901234567890", "gene": "SYNTH_GENE"},
                  "locators": ["sheet1!A2", {"row": 2}], "blank": None},
        "review": {"support": "UNKNOWN", "directness": "UNKNOWN",
                   "design_type": "UNKNOWN", "mechanistic_relevance": "UNKNOWN",
                   "rationale": "The researcher has not resolved the synthetic relationship."},
        "context": {},
    }
    result.update(overrides)
    return result


def matched(item_id="synthetic-row-1", support="SUPPORT", **overrides):
    result = item(item_id)
    result["review"].update(support=support, directness="DIRECT",
        design_type="PERTURBATIONAL", mechanistic_relevance="MECHANISTIC",
        rationale="Researcher-entered synthetic controlled comparison, not a scientific finding.")
    result["context"] = {"modality": "synthetic-perturbation", "intervention_kind": "GENETIC",
        "comparator_identified": True, "outcome_relevant": True, "model_matches": True,
        "treatment_phenotype_matches": True,
        "basis": "Synthetic fixture declares these facts solely to exercise existing gates."}
    result.update(overrides)
    return result


def case(*items):
    return {"project": {"project_name": "Synthetic Workbench Contract",
        "organism": "UNKNOWN", "disease": "UNKNOWN", "tissue": "UNKNOWN",
        "phenotype": "synthetic phenotype", "drug_or_treatment": "synthetic treatment",
        "research_question": "Synthetic question; no real research included."},
        "gene": "SYNTH_GENE", "hypothesis": "Synthetic hypothesis confirmed by its author.",
        "confirmed": True, "reviewer_id": "synthetic-reviewer", "items": list(items or (item(),))}


def decision(result):
    return result["report"]["assessment"]["decision"]


def expect_error(payload, code):
    with pytest.raises(EvaluationError) as caught:
        evaluate_case(payload)
    error = caught.value
    assert isinstance(error, ValueError)
    assert error.code == code
    assert str(error) == code
    assert error.__context__ is None
    assert error.__cause__ is None
    return error


def test_unknown_is_not_inferred_from_a_discovery_match():
    payload = case()
    payload["items"][0]["trace"]["discovery_match"] = True
    result = evaluate_case(payload)
    assert decision(result) == "COMPUTE_MORE"
    judgment = result["interpretations"][0]["interpretation"]
    assert [judgment[k] for k in ("support", "directness", "design_type", "mechanistic_relevance")] == ["UNKNOWN"] * 4
    context = result["decision_input"]["factual_context"][0]
    for field in ("model_matches", "comparator_identified", "outcome_relevant",
                  "treatment_phenotype_matches", "independence_group", "modality"):
        assert context[field] is None
    assert result["decision_input"]["project_context"]["organism"] == "UNKNOWN"
    assert result["report"]["assessment"]["most_decision_changing_next_analysis"]
    assert result["scientific_validation"] == "NOT_PERFORMED"
    assert result["scientific_status"] == "SCIENTIFICALLY_UNVERIFIED"


def test_prioritize_requires_declared_grounded_confirmation():
    first = matched()
    first["context"]["independence_group"] = "synthetic-dataset-A"
    second = matched("synthetic-row-2", scope="PUBLIC", source_name="PubMed",
        source_type="manual-public-record", source_identifier="SYNTHETIC-PUBLIC-ID",
        retrieved_at="2026-12-20T10:00:00+08:00")
    result = evaluate_case(case(first, second))
    assert decision(result) == "PRIORITIZE"
    assessment = result["report"]["assessment"]
    assert assessment["scientific_validation"] == "SCIENTIFICALLY_UNVALIDATED"
    assert assessment["reasoning"]
    assert assessment["red_team_findings"]
    assert result["reviewer_attribution"] == "CALLER_DECLARED"


def test_single_matched_negative_uses_deprioritize_stopping_reason():
    result = evaluate_case(case(matched(support="CONTRADICT")))
    assert decision(result) == "DEPRIORITIZE"
    assert result["report"]["assessment"]["stopping_reason"]
    assert result["interpretations"][0]["interpretation"]["support"] == "CONTRADICT"


def test_opposing_evidence_is_retained_and_blocks_prioritize():
    result = evaluate_case(case(matched(), matched("synthetic-row-2", support="CONTRADICT")))
    assert decision(result) == "COMPUTE_MORE"
    assert {i["interpretation"]["support"] for i in result["interpretations"]} == {"SUPPORT", "CONTRADICT"}
    findings = result["report"]["assessment"]["red_team_findings"]
    assert any(f["category"] == "OPPOSITE_DIRECTION" and f["interpretation_ids"] for f in findings)


def test_bundle_is_complete_detached_json_with_valid_frozen_snapshots():
    payload = case()
    payload["items"][0]["summary"] += "  "
    before = copy.deepcopy(payload)
    result = evaluate_case(payload)
    assert payload == before
    assert result["case"] == before
    reopened = json.loads(json.dumps(result, allow_nan=False))
    report = DecisionReport.model_validate(reopened["report"])
    run = reopened["decision_run"]
    data = DecisionInput.model_validate_json(run["input_snapshot"])
    assert data.model_dump(mode="json") == reopened["decision_input"]
    assert canonical_decision_snapshot(data)[1] == report.input_snapshot_hash
    assert report.input_snapshot_hash == hashlib.sha256(run["input_snapshot"].encode()).hexdigest()
    entry = reopened["interpretations"][0]
    request = InterpretationRequest.model_validate_json(entry["run"]["input_snapshot"])
    assert request.model_dump(mode="json") == entry["request"]
    assert hashlib.sha256(entry["run"]["input_snapshot"].encode()).hexdigest() == entry["run"]["input_snapshot_hash"]
    assert entry["run"]["provider_type"] == "HUMAN"
    assert entry["run"]["reviewer_id"] == payload["reviewer_id"]
    assert entry["run"]["status"] == "SUCCEEDED"
    assert entry["interpretation_id"] in report.selected_interpretation_ids
    assert entry["run_id"] == entry["interpretation"]["run_id"]
    assert data.selected[0].interpretation.evidence_id == entry["evidence_id"]
    records = {r.record_type: r for r in request.source_metadata.records}
    assert records["WorkbenchItem"].fields == before["items"][0]
    assert records["WorkbenchTrace"].fields == before["items"][0]["trace"]
    refs = data.selected[0].interpretation.rationale_references
    validate_rationale_references(request, refs)
    assert any(r.record_type == "EvidenceRecord" and r.field_name == "summary" for r in refs)
    assert any(r.record_type == "WorkbenchItem" and r.field_name == "trace" for r in refs)
    assert any(r.record_type == "WorkbenchTrace" and r.field_name == "raw" for r in refs)
    payload["items"][0]["trace"]["raw"]["effect"] = "changed"
    assert result["case"] == before


def test_only_new_in_memory_database_is_opened(monkeypatch):
    original = evaluation.EvidenceDatabase
    opened = []
    class MemoryOnly(original):
        def __init__(self, path):
            opened.append(path)
            assert path == ":memory:"
            super().__init__(path)
    monkeypatch.setattr(evaluation, "EvidenceDatabase", MemoryOnly)
    evaluate_case(case())
    assert opened == [":memory:"]


@pytest.mark.parametrize("confirmed", [False, None, 1, "true"])
def test_hypothesis_must_be_explicitly_confirmed(confirmed):
    payload = case()
    payload["confirmed"] = confirmed
    expect_error(payload, "HYPOTHESIS_UNCONFIRMED")


@pytest.mark.parametrize("field", ["rationale", "support", "directness", "design_type", "mechanistic_relevance"])
def test_empty_or_missing_review_is_rejected(field):
    payload = case()
    del payload["items"][0]["review"][field]
    expect_error(payload, "INVALID_CASE")


@pytest.mark.parametrize("value", ["", "  ", None])
def test_blank_reviewer_or_rationale_is_rejected(value):
    payload = case()
    payload["reviewer_id"] = value
    expect_error(payload, "INVALID_CASE")
    payload = case()
    payload["items"][0]["review"]["rationale"] = value
    expect_error(payload, "INVALID_CASE")


def test_duplicate_item_ids_are_rejected():
    expect_error(case(item(), item()), "DUPLICATE_ITEM_ID")


@pytest.mark.parametrize("date", [None, "2026-12-20T12:00:00", "bad-date"])
def test_public_sources_require_timezone_provenance(date):
    expect_error(case(item(scope="PUBLIC", retrieved_at=date)), "INVALID_CASE")


@pytest.mark.parametrize("field", ["modality", "independence_group", "intervention_kind",
    "comparator_identified", "outcome_relevant", "model_matches", "treatment_phenotype_matches",
    "treatment_specificity_tested", "perturbation_specificity_tested"])
def test_any_context_declaration_requires_basis(field):
    values = {"modality": "synthetic-assay", "independence_group": "synthetic-A", "intervention_kind": "GENETIC"}
    payload = case()
    payload["items"][0]["context"][field] = values.get(field, False)
    expect_error(payload, "INVALID_CASE")


def test_unknown_context_with_explicit_empty_basis_is_valid():
    payload = case()
    payload["items"][0]["context"] = {"basis": "", "model_matches": None}
    assert decision(evaluate_case(payload)) == "COMPUTE_MORE"


def test_false_context_is_preserved_and_not_coerced():
    payload = case(matched())
    payload["items"][0]["context"]["model_matches"] = False
    result = evaluate_case(payload)
    assert result["decision_input"]["factual_context"][0]["model_matches"] is False
    assert decision(result) == "COMPUTE_MORE"
    payload["items"][0]["context"]["model_matches"] = "false"
    expect_error(payload, "INVALID_CASE")


def test_same_internal_source_cannot_claim_two_independent_groups():
    first, second = matched(), matched("synthetic-row-2", source_name="Changed display name")
    first["context"]["independence_group"] = "synthetic-A"
    second["context"]["independence_group"] = "synthetic-B"
    expect_error(case(first, second), "CONFLICTING_SOURCE_CONTEXT")


def test_distinct_rows_do_not_create_confirmation():
    first, second = matched(), matched("synthetic-row-2")
    second["context"]["modality"] = "different-synthetic-modality"
    result = evaluate_case(case(first, second))
    assert decision(result) == "COMPUTE_MORE"
    assert result["decision_input"]["factual_context"][0]["independence_group"] is None


def test_same_group_with_different_modalities_is_not_confirmation():
    first, second = matched(), matched("synthetic-row-2", source_identifier="synthetic-table-B")
    for row in (first, second):
        row["context"]["independence_group"] = "same-synthetic-origin"
    second["context"]["modality"] = "synthetic-other-assay"
    assert decision(evaluate_case(case(first, second))) == "COMPUTE_MORE"


def test_specificity_is_frozen_with_explicit_compatibility_notice():
    payload = case(matched())
    payload["items"][0]["context"].update(treatment_specificity_tested=False,
                                          perturbation_specificity_tested=True)
    result = evaluate_case(payload)
    assert result["warnings"] == ["SPECIFICITY_DECLARATIONS_CAPTURED_ONLY"]
    context = result["decision_input"]["factual_context"][0]
    assert context.get("treatment_specificity_tested") is None
    assert context.get("perturbation_specificity_tested") is None
    record = result["interpretations"][0]["request"]["source_metadata"]["records"][0]
    assert record["fields"]["context"] == payload["items"][0]["context"]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), object(), {1: "not-a-json-key"}])
def test_non_json_trace_is_rejected_without_leaking_data(value):
    payload = case()
    payload["items"][0]["trace"]["private-marker"] = value
    error = expect_error(payload, "INVALID_CASE")
    assert "private-marker" not in "".join(traceback.format_exception(error))


def test_validation_error_does_not_expose_input_or_chain():
    payload = case()
    payload["items"][0]["review"]["support"] = "SENSITIVE-SYNTHETIC-MARKER"
    error = expect_error(payload, "INVALID_CASE")
    assert "SENSITIVE-SYNTHETIC-MARKER" not in "".join(traceback.format_exception(error))


def test_service_errors_are_sanitized_and_database_is_closed(monkeypatch):
    closed = []
    original = evaluation.EvidenceDatabase.close
    def close(self):
        closed.append(True)
        original(self)
    def broken(*args, **kwargs):
        raise RuntimeError("SENSITIVE-SYNTHETIC-MARKER")
    monkeypatch.setattr(evaluation.EvidenceDatabase, "close", close)
    monkeypatch.setattr(evaluation.InterpretationService, "interpret", broken)
    error = expect_error(case(), "EVALUATION_FAILED")
    assert "SENSITIVE-SYNTHETIC-MARKER" not in "".join(traceback.format_exception(error))
    assert closed == [True]


def test_successful_saved_ids_are_checked_before_decision(monkeypatch):
    monkeypatch.setattr(evaluation.EvidenceDatabase, "get_interpretation", lambda *args: None)
    expect_error(case(), "IDENTITY_MISMATCH")


def test_persisted_interpretation_with_wrong_hypothesis_cannot_be_selected(monkeypatch):
    original = evaluation.EvidenceDatabase.get_interpretation
    def mismatched(self, interpretation_id):
        saved = original(self, interpretation_id)
        return saved.model_copy(update={"hypothesis_id": "SYNTHETIC-WRONG-HYPOTHESIS"})
    monkeypatch.setattr(evaluation.EvidenceDatabase, "get_interpretation", mismatched)
    expect_error(case(), "IDENTITY_MISMATCH")


@pytest.mark.parametrize("where", ["project", "item", "review", "context"])
def test_unrecognized_contract_fields_are_rejected(where):
    payload = case()
    target = {"project": payload["project"], "item": payload["items"][0],
              "review": payload["items"][0]["review"], "context": payload["items"][0]["context"]}[where]
    target["invented_score"] = 99
    expect_error(payload, "INVALID_CASE")


def test_empty_items_and_boolean_coercions_are_rejected():
    payload = case()
    payload["items"] = []
    expect_error(payload, "INVALID_CASE")
    payload = case()
    payload["items"][0]["context"] = {"model_matches": 1, "basis": "Synthetic declaration."}
    expect_error(payload, "INVALID_CASE")


def test_provider_rejects_swapped_identity():
    result = evaluate_case(case(item(), item("synthetic-row-2")))
    first, second = [InterpretationRequest.model_validate(x["request"]) for x in result["interpretations"]]
    assessment = evaluation.InterpretationAssessment(
        **case()["items"][0]["review"],
        rationale_references=(evaluation.SourceFieldReference(
            record_type="EvidenceRecord", record_id=first.evidence_record.evidence_id, field_name="summary"),))
    provider = evaluation._HumanReviewProvider("synthetic-reviewer", first, assessment)
    with pytest.raises(EvaluationError, match="IDENTITY_MISMATCH"):
        provider.interpret(first.project_context, first.hypothesis,
                           second.evidence_record, second.source_metadata)
