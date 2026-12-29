"""Offline researcher review bridge to the existing interpretation/decision engines.

This module supplies no scientific judgments. A named researcher supplies every
assessment and contextual claim; the existing deterministic baseline supplies the
decision. The returned bundle contains all inputs needed to inspect that result.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from genedecision.decision.core import DecisionExecutionError, DecisionService
from genedecision.decision.deterministic import DeterministicDecisionProvider
from genedecision.interpretation.core import InterpretationExecutionError, InterpretationService
from genedecision.models.decision_core import DecisionInput, EvidenceContext
from genedecision.models.evidence import EvidenceRecord
from genedecision.models.interpretation import (
    Hypothesis, InterpretationAssessment, InterpretationRequest, InterpretationStatus,
    ProjectInterpretationContext, ProviderType, SourceFieldReference,
    SourceMetadataView, SourceRecord,
)
from genedecision.models.project import Project
from genedecision.storage.database import EvidenceDatabase


VERSION = "workbench-evaluation-v1"
_ERROR_CODES = frozenset({
    "INVALID_CASE", "HYPOTHESIS_UNCONFIRMED", "DUPLICATE_ITEM_ID",
    "CONFLICTING_SOURCE_CONTEXT", "IDENTITY_MISMATCH",
    "INTERPRETATION_FAILED", "DECISION_FAILED", "EVALUATION_FAILED",
})


class EvaluationError(ValueError):
    """A stable, data-free error boundary for the workbench caller."""

    def __init__(self, code: str):
        self.code = code if type(code) is str and code in _ERROR_CODES else "EVALUATION_FAILED"
        super().__init__(self.code)


Text = Annotated[str, Field(min_length=1)]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @field_validator("*", mode="after")
    @classmethod
    def nonblank_strings(cls, value, info):
        if info.field_name != "basis" and isinstance(value, str) and not value.strip():
            raise ValueError("nonblank string required")
        return value


class Review(_StrictModel):
    support: Literal["SUPPORT", "CONTRADICT", "NEUTRAL", "UNKNOWN"]
    directness: Literal["DIRECT", "INDIRECT", "CONTEXT_ONLY", "UNKNOWN"]
    design_type: Literal["PERTURBATIONAL", "OBSERVATIONAL", "ASSOCIATIONAL", "UNKNOWN"]
    mechanistic_relevance: Literal["MECHANISTIC", "NON_MECHANISTIC", "UNKNOWN"]
    rationale: Text


class Context(_StrictModel):
    modality: Text | None = None
    independence_group: Text | None = None
    intervention_kind: Literal[
        "GENETIC", "FUNCTIONAL", "LONGITUDINAL_RESPONSE",
        "OBSERVATIONAL_ASSOCIATION", "EXPRESSION_CORRELATION", "UNKNOWN",
    ] | None = None
    comparator_identified: bool | None = None
    outcome_relevant: bool | None = None
    model_matches: bool | None = None
    treatment_phenotype_matches: bool | None = None
    treatment_specificity_tested: bool | None = None
    perturbation_specificity_tested: bool | None = None
    basis: str = ""

    @model_validator(mode="after")
    def claims_have_basis(self):
        claims = self.model_dump(exclude={"basis"})
        if any(v is not None for v in claims.values()) and not self.basis.strip():
            raise ValueError("contextual declarations require basis")
        return self


class CaseProject(_StrictModel):
    project_name: Text
    organism: Text
    disease: Text
    tissue: Text
    phenotype: Text
    drug_or_treatment: Text
    research_question: Text


class CaseItem(_StrictModel):
    id: Text
    scope: Literal["USER", "PUBLIC"]
    source_type: Text
    source_name: Text
    source_identifier: Text
    summary: Text
    retrieved_at: str | None = None
    trace: dict[str, object]
    review: Review
    context: Context

    @model_validator(mode="after")
    def dated_public_record(self):
        if self.scope == "PUBLIC" and self.retrieved_at is None:
            raise ValueError("public record requires date")
        if self.retrieved_at is not None:
            date = datetime.fromisoformat(self.retrieved_at)
            if date.tzinfo is None or date.utcoffset() is None:
                raise ValueError("timezone required")
        return self


class EvaluationCase(_StrictModel):
    project: CaseProject
    gene: Text
    hypothesis: Text
    confirmed: Literal[True]
    reviewer_id: Text
    items: Annotated[list[CaseItem], Field(min_length=1)]

    @model_validator(mode="after")
    def canonical_identities(self):
        # Core storage trims these strings. Reject an identity it would change.
        identities = [*self.project.model_dump().values(), self.gene, self.reviewer_id]
        for item in self.items:
            identities.extend((item.id, item.source_type, item.source_name, item.source_identifier))
        if any(s != s.strip() for s in identities):
            raise ValueError("canonical identity required")
        return self


def _json_copy(value):
    """Accept actual JSON only, without coercing identifiers or raw measurements."""
    def check(node):
        if node is None or type(node) in (str, bool, int):
            return
        if type(node) is float and math.isfinite(node):
            return
        if type(node) is list:
            for child in node:
                check(child)
            return
        if type(node) is dict and all(type(k) is str for k in node):
            for child in node.values():
                check(child)
            return
        raise EvaluationError("INVALID_CASE")

    check(value)
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


class _HumanReviewProvider:
    """Case-bound researcher attribution, with no automated inference.

    reviewer_id is caller attribution, not an assertion of verified identity or
    electronic signature. The provider returns exactly the entered judgment.
    """

    provider_type = ProviderType.HUMAN
    provider_name = "workbench-researcher"
    provider_version = VERSION
    model_version = None
    prompt_version = None
    rule_version = None

    def __init__(self, reviewer_id, request, assessment):
        self.reviewer_id = reviewer_id
        self._request = request
        self._assessment = assessment

    def interpret(self, project_context, hypothesis, evidence_record, source_metadata):
        supplied = InterpretationRequest(project_context=project_context,
            hypothesis=hypothesis, evidence_record=evidence_record, source_metadata=source_metadata)
        if supplied != self._request:
            raise EvaluationError("IDENTITY_MISMATCH")
        return self._assessment


def _reference(record_type, record_id, field_name):
    return SourceFieldReference(record_type=record_type, record_id=record_id, field_name=field_name)


def _evaluate(raw):
    if type(raw) is not dict:
        raise EvaluationError("INVALID_CASE")
    if raw.get("confirmed") is not True:
        raise EvaluationError("HYPOTHESIS_UNCONFIRMED")
    original = _json_copy(raw)
    case = EvaluationCase.model_validate(original)
    ids = [item.id for item in case.items]
    if len(ids) != len(set(ids)):
        raise EvaluationError("DUPLICATE_ITEM_ID")
    # Distinct rows of one declared internal source cannot declare distinct
    # independent origins. Missing groups remain missing, never inferred.
    source_groups = {}
    for item in case.items:
        if item.scope == "USER" and item.context.independence_group is not None:
            group = item.context.independence_group
            previous = source_groups.setdefault(item.source_identifier, group)
            if previous != group:
                raise EvaluationError("CONFLICTING_SOURCE_CONTEXT")

    project = Project(**case.project.model_dump(), candidate_genes=[case.gene])
    context = ProjectInterpretationContext(project_name=project.project_name, gene=case.gene,
        disease=project.disease, phenotype=project.phenotype, treatment=project.drug_or_treatment,
        organism=project.organism, tissue=project.tissue, research_question=project.research_question)
    hypothesis = Hypothesis.confirm(project_name=project.project_name,
        exact_text=case.hypothesis, confirmed_at=datetime.now(timezone.utc))
    interpretations, contexts = [], []
    warnings = []
    with EvidenceDatabase(":memory:") as database:
        database.save_project(project)
        database.save_hypothesis(hypothesis)
        service = InterpretationService(database)
        for item, entered in zip(case.items, original["items"], strict=True):
            evidence = EvidenceRecord(evidence_id=item.id, gene=case.gene,
                source_scope=item.scope, source_type=item.source_type,
                source_name=item.source_name, source_identifier=item.source_identifier,
                summary=item.summary,
                retrieved_at=datetime.fromisoformat(item.retrieved_at) if item.retrieved_at else None)
            database.save_evidence(evidence, project_name=project.project_name)
            # The whole untouched entry includes raw trace, review, dates and
            # context. A second view permits validated references to raw fields.
            records = (
                SourceRecord(record_type="WorkbenchItem", record_id=item.id,
                    evidence_id=item.id, fields=_json_copy(entered)),
                SourceRecord(record_type="WorkbenchTrace", record_id=item.id,
                    evidence_id=item.id, fields=_json_copy(item.trace)),
            )
            request = InterpretationRequest(project_context=context, hypothesis=hypothesis,
                evidence_record=evidence, source_metadata=SourceMetadataView(records=records))
            refs = (_reference("EvidenceRecord", item.id, "summary"),
                    _reference("WorkbenchItem", item.id, "trace"))
            refs += tuple(_reference("WorkbenchTrace", item.id, field)
                          for field in item.trace if field)
            assessment = InterpretationAssessment(**item.review.model_dump(), rationale_references=refs)
            provider = _HumanReviewProvider(case.reviewer_id, request, assessment)
            run, interpretation = service.interpret(request, provider)
            # Re-read successful persisted records before using their IDs.
            stored_run = database.get_interpretation_run(run.run_id)
            stored = database.get_interpretation(interpretation.interpretation_id)
            if stored_run != run or stored != interpretation or run.status is not InterpretationStatus.SUCCEEDED:
                raise EvaluationError("IDENTITY_MISMATCH")
            frozen_request = InterpretationRequest.model_validate_json(stored_run.input_snapshot)
            interpretations.append({"item_id": item.id, "evidence_id": stored.evidence_id,
                "interpretation_id": stored.interpretation_id, "run_id": stored.run_id,
                "interpretation": stored.model_dump(mode="json"),
                "request": frozen_request.model_dump(mode="json"),
                "run": stored_run.model_dump(mode="json")})
            facts = item.context.model_dump(exclude={"basis", "treatment_specificity_tested",
                                                        "perturbation_specificity_tested"})
            if facts["intervention_kind"] is None:
                facts["intervention_kind"] = "UNKNOWN"
            contexts.append(EvidenceContext(interpretation_id=stored.interpretation_id, **facts,
                source_references=(_reference("WorkbenchItem", item.id, "context"),)))
            if (item.context.treatment_specificity_tested is not None
                    or item.context.perturbation_specificity_tested is not None):
                warnings = ["SPECIFICITY_DECLARATIONS_CAPTURED_ONLY"]

        decision_run, report = DecisionService(database).decide(
            project_name=project.project_name, gene=case.gene, hypothesis_id=hypothesis.hypothesis_id,
            interpretation_ids=[entry["interpretation_id"] for entry in interpretations],
            factual_context=tuple(contexts), provider=DeterministicDecisionProvider())
        stored_report = database.get_decision_report(report_id=report.report_id)
        stored_decision_run = database.get_decision_run(decision_run.run_id)
        if stored_report != report or stored_decision_run != decision_run:
            raise EvaluationError("IDENTITY_MISMATCH")
        decision_input = DecisionInput.model_validate_json(decision_run.input_snapshot)
        result = {
            "schema_version": VERSION,
            "versions": {"workbench": VERSION, "interpretation": "interpretation-input-v1",
                         "decision": decision_input.schema_version,
                         "decision_provider": decision_input.provider.model_dump(mode="json")},
            "scientific_validation": "NOT_PERFORMED",
            "scientific_status": "SCIENTIFICALLY_UNVERIFIED",
            "reviewer_attribution": "CALLER_DECLARED",
            "warnings": warnings,
            "compatibility_notes": {
                "specificity": "Specificity declarations remain in frozen WorkbenchItem.context; "
                    "the existing deterministic DecisionInput does not accept them as factual-context fields.",
                "independence": "Groups and source identity are caller declarations; biological independence is not verified.",
                "public_evidence": "Manually entered local records; no public search or retrieval performed.",
            },
            "case": original,
            "project": project.model_dump(mode="json"),
            "hypothesis": hypothesis.model_dump(mode="json"),
            "interpretations": interpretations,
            "decision_input": decision_input.model_dump(mode="json"),
            "decision_run": decision_run.model_dump(mode="json"),
            "report": report.model_dump(mode="json"),
        }
    return _json_copy(result)


def evaluate_case(case: dict) -> dict:
    """Evaluate one confirmed, human-reviewed case entirely in volatile storage.

    Only fixed EvaluationError codes escape. Validation/provider exceptions and
    their data-bearing exception chains are discarded before raising the code.
    """
    try:
        return _evaluate(case)
    except EvaluationError as error:
        code = error.code
    except ValidationError:
        code = "INVALID_CASE"
    except InterpretationExecutionError:
        code = "INTERPRETATION_FAILED"
    except DecisionExecutionError:
        code = "DECISION_FAILED"
    except Exception:
        code = "EVALUATION_FAILED"
    raise EvaluationError(code)
