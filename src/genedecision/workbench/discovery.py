"""Translate explicit form declarations to the existing, replayable Discovery contracts.

No inferred identifier normalization, category completeness, cutoffs or QC.
All input readers below operate only on bytes supplied by the caller.
"""
from __future__ import annotations

import base64
import binascii
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from ..discovery import (
    AnnotationReference, CategoryCondition, ColumnContract, DatasetInspectionError,
    DiscoveryRun, LocalMappingReference, MappingEntry, MeasurementAuditContract,
    NumericCondition, NumericContext, inspect_measurements, load_annotation_reference,
    run_discovery,
)
from ..discovery.numeric_contracts import threshold_value
from ..discovery.tables import _inspect_table_with_rows
from . import CLASSIFICATION, WARNING
from .validation import Label, Payload, Problem, Prose, checksum, digest

MAX_BYTES = 24 * 1024 * 1024
MAX_ROWS = 50_000
MAX_CELLS = 1_000_000
MAX_EVALUATIONS = 150_000
MAX_PREVIEW_CELLS = 2_000
MAX_DECLARATION = 8 * 1024 * 1024
Mode = Literal["ALL", "ANY"]
Column = Annotated[str, Field(min_length=1, max_length=2048)]


class Source(Payload):
    format: Literal["CSV", "TSV"]
    encoding: Literal["utf-8-sig", "utf-16", "utf-8"] = "utf-8-sig"
    confirm_header: bool = False
    data: Annotated[str, Field(max_length=(MAX_BYTES * 4 // 3) + 4)]

    def unpack(self) -> bytes:
        try:
            raw = base64.b64decode(self.data, validate=True)
        except (binascii.Error, ValueError):
            raise Problem("INVALID_FILE") from None
        if len(raw) > MAX_BYTES:
            raise Problem("BYTE_LIMIT")
        return raw

    @classmethod
    def from_bytes(cls, data: bytes, **options):
        return cls(data=base64.b64encode(data).decode("ascii"), **options)


class Measure(Payload):
    column: Column
    definition: Prose
    role: Literal["MEASUREMENT", "EFFECT", "P_VALUE", "ADJUSTED_P_VALUE"] = "MEASUREMENT"
    missing: Annotated[list[str], Field(max_length=100)] = []
    strip_whitespace: bool = False


class Test(Payload):
    column: Column
    operator: Literal["LT", "LE", "GT", "GE", "EQ"]
    threshold: Annotated[str, Field(min_length=1, max_length=4096)]


class Quality(Payload):
    column: Column
    pass_token: str | None = None
    fail_token: str | None = None
    measures: list[Column] = []

    @model_validator(mode="after")
    def distinct(self):
        if self.pass_token == self.fail_token or any(
                x is not None and not x.strip() for x in (self.pass_token, self.fail_token)):
            raise Problem("QC_TOKENS")
        return self


class MemberList(Payload):
    kind: Literal["LIST"]
    label: Label
    definition: Prose
    source: Label
    release: Label
    members: Annotated[str, Field(min_length=1, max_length=MAX_DECLARATION)]


class BoundCategory(Payload):
    kind: Literal["REFERENCE"]
    reference: Annotated[str, Field(min_length=1, max_length=MAX_DECLARATION)]
    categories: Annotated[list[Label], Field(min_length=1, max_length=32)]
    combine: Mode


class Plan(Payload):
    name: Label
    kind: Label
    study: str = ""
    contrast: str = ""
    unit: str = ""
    universe: str = ""
    namespace: Label
    taxon: Label
    gene_column: Column
    gene_definition: Prose
    id_missing: Annotated[list[str], Field(max_length=100)] = []
    identity: Literal["EXACT", "TABLE"]
    mapping_text: Annotated[str, Field(max_length=MAX_DECLARATION)] = ""
    mapping_source: str = ""
    target_namespace: str = ""
    measures: Annotated[list[Measure], Field(min_length=1, max_length=32)]
    predicates: Annotated[list[Test], Field(max_length=32)] = []
    numeric_mode: Mode = "ALL"
    quality: Annotated[list[Quality], Field(max_length=8)] = []
    category: MemberList | BoundCategory | None = None
    combine: Mode | None = None

    @model_validator(mode="after")
    def coherent(self):
        if not self.predicates and not self.category:
            raise Problem("CONDITION_REQUIRED")
        if bool(self.predicates and self.category) != (self.combine is not None):
            raise Problem("COMBINATION_REQUIRED")
        if self.identity == "EXACT" and (self.mapping_text or self.mapping_source or self.target_namespace):
            raise Problem("MAPPING_CONFLICT")
        if self.identity == "TABLE" and not all(s.strip() for s in (
                self.mapping_text, self.mapping_source, self.target_namespace)):
            raise Problem("MAPPING_INCOMPLETE")
        if any(len(s) > 4096 for s in (self.study, self.contrast, self.unit, self.universe,
                                      self.mapping_source, self.target_namespace)):
            raise Problem("DECLARATION_TOO_LONG")
        selected = {m.column for m in self.measures}
        if len(selected) != len(self.measures) or self.gene_column in selected:
            raise Problem("COLUMN_CONFLICT")
        if self.quality and not self.predicates:
            raise Problem("QC_REQUIRES_NUMERIC")
        for test in self.predicates:
            if test.column not in selected:
                raise Problem("MEASUREMENT_REQUIRED")
            if threshold_value(test.threshold).status != "FINITE_DECIMAL":
                raise Problem("INVALID_THRESHOLD")
        for qc in self.quality:
            if set(qc.measures) - selected or len(qc.measures) != len(set(qc.measures)):
                raise Problem("INVALID_QC_SCOPE")
        return self

    def details(self) -> dict:
        """Declaration summary for evidence. Keep unrelated reference rows out."""
        details = self.model_dump(exclude={"mapping_text", "category"})
        if self.category:
            details["category"] = self.category.model_dump(exclude={"members", "reference"})
        return details


def validated_plan(data) -> Plan:
    try:
        return Plan.model_validate(data)
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_url=False):
            reason = error.get("ctx", {}).get("error")
            if isinstance(reason, Problem):
                raise reason from None
        raise Problem("INVALID_PLAN") from None


@contextmanager
def snapshot(raw: bytes, options: dict):
    with tempfile.TemporaryDirectory(prefix="gd-table-") as temp:
        path = Path(temp) / "input"
        path.write_bytes(raw)
        args = dict(input_format=options["format"], encoding=options["encoding"],
                    confirm_header=options["confirm_header"], max_rows=MAX_ROWS, max_bytes=MAX_BYTES)
        try:
            inspection, rows = _inspect_table_with_rows(path, **args)
            manifest = inspection.manifest
            if len(rows) * manifest.column_count > MAX_CELLS or manifest.column_count > MAX_PREVIEW_CELLS:
                raise Problem("CELL_LIMIT")
            yield path, args, manifest, rows
        except DatasetInspectionError as exc:
            raise Problem(exc.code, getattr(exc, "row_number", None)) from None


def preview(source: Source) -> dict:
    with snapshot(source.unpack(), source.model_dump(exclude={"data"})) as (_, _, manifest, rows):
        columns = list(manifest.ordered_column_names)
        return {
            "sha256": manifest.source_file_sha256,
            "row_count": len(rows), "blank_records": manifest.blank_record_count,
            "columns": columns, "warnings": [w.code for w in manifest.warnings],
            "profiles": [c.model_dump(mode="json") for c in manifest.columns],
            "sample": [[row.values[c] for c in columns]
                       for row in rows[:min(6, MAX_PREVIEW_CELLS // len(columns))]],
        }


def _lines(text: str):
    # Preserve significant spaces and duplicate declarations. Ignore empty lines.
    for number, value in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        if value:
            yield number, value


def _mapping(plan: Plan, rows) -> LocalMappingReference:
    entries = []
    if plan.identity == "EXACT":
        # Explicit declaration by the owner that the input is already in the
        # target namespace. Do not strip, change case or resolve aliases.
        values = dict.fromkeys(row.values[plan.gene_column] for row in rows)
        for value in values:
            if value.strip() and value not in plan.id_missing:
                entries.append(MappingEntry(source=value, target=value))
    else:
        for index, line in _lines(plan.mapping_text):
            pair = line.split("\t")
            if len(pair) != 2 or not all(part.strip() for part in pair):
                raise Problem("INVALID_MAPPING_ROW", index)
            entries.append(MappingEntry(source=pair[0], target=pair[1]))
        if not entries:
            raise Problem("MAPPING_INCOMPLETE")
    return LocalMappingReference.from_entries(
        reference_id=plan.mapping_source or "CALLER_DECLARED_EXACT_IDENTIFIERS",
        source_namespace=plan.namespace, target_namespace=plan.target_namespace or plan.namespace,
        taxon=plan.taxon, entries=tuple(entries),
    )


def _positive_list(spec: MemberList, mapping: LocalMappingReference):
    source = dict(source_id=spec.source, release=spec.release)
    entities = []
    for n, label in _lines(spec.members):
        if not label.strip() or "\t" in label:
            raise Problem("INVALID_MEMBER_ROW", n)
        entities.append(dict(
            entity_record_id=f"E{n}", target_identifier=label, source_record_ids=["LIST"],
            assertions=[dict(assertion_id=f"A{n}", category_id="MEMBER", state="PRESENT",
                             source_binding=source, source_record_ids=["LIST"])],
        ))
    if not entities:
        raise Problem("MEMBERS_REQUIRED")
    return AnnotationReference.from_declarations(
        reference_id="LOCAL_POSITIVE_LIST", release=spec.release,
        namespace=mapping.target_namespace, taxon=mapping.taxon,
        provenance=dict(description=spec.source, source_versions=[dict(**source, description=spec.source)]),
        license=dict(identifier="UNKNOWN", notes="User-supplied local list",
                     local_use="UNKNOWN", redistribution="UNKNOWN"),
        vocabulary=[dict(category_id="MEMBER", label=spec.label, definition=spec.definition,
                         definition_source="LIST")],
        source_records=[dict(record_id="LIST", source_binding=source, source_locator=spec.source)],
        entities=entities, complete_scopes=[],
    )


def _categories(spec, mapping):
    if spec is None:
        return {}
    if isinstance(spec, MemberList):
        reference = _positive_list(spec, mapping)
        ids, mode = ["MEMBER"], "ALL"
    else:
        reference = load_annotation_reference(spec.reference)
        if reference.license.local_use == "DISALLOWED":
            raise Problem("LOCAL_USE_DISALLOWED")
        ids, mode = spec.categories, spec.combine
    condition = CategoryCondition.from_declarations(
        annotation_binding=reference.binding, association_mode="BOUND_MAPPING_TARGET",
        predicates=[dict(condition_id=f"C{i}", category_id=cid) for i, cid in enumerate(ids, 1)],
        combine=mode,
    )
    return dict(annotation_reference=reference, category_condition=condition)


def _context(plan, rows, audit, ids, source_hash):
    records, declarations = [], []
    for n, rule in enumerate(plan.quality, 1):
        source = dict(source_id="LOCAL_TABLE", release=source_hash)
        record_id = f"Q{n}"
        records.append(dict(record_id=record_id, **source, source_locator=rule.column,
                            statement=rule.model_dump_json()))
        for status, token in (("DECLARED_FAIL", rule.fail_token), ("DECLARED_PASS", rule.pass_token)):
            if token is None:
                continue
            locators = [audit.rows[i].identifier_record.locator for i, row in enumerate(rows)
                        if row.values[rule.column] == token]
            if locators:
                declarations.append(dict(
                    declaration_id=f"{record_id}_{status}", status=status, source_binding=source,
                    source_record_ids=[record_id], scope="ROWS", locators=locators,
                    measurement_ids=[ids[col] for col in (rule.measures or ids)],
                ))
    if not records and not plan.universe:
        return None
    return NumericContext.from_declarations(
        context_id="DECLARED_CONTEXT", release=source_hash, measurement_audit_id=audit.audit_id,
        source_records=records, qc_declarations=declarations, tested_universe_text=plan.universe or None,
    )


def _numeric(path, args, plan, rows, mapping, columns, source_hash):
    if not plan.predicates:
        return {}
    ids = {m.column: f"M{i}" for i, m in enumerate(plan.measures, 1)}
    audit_contract = MeasurementAuditContract.from_declarations(
        column_contract_sha256=columns.content_sha256,
        policies=[dict(measurement_id=ids[m.column], column=m.column, missing_tokens=m.missing,
                       strip_ascii_whitespace=m.strip_whitespace) for m in plan.measures],
        caller_context_text=plan.contrast or None,
    )
    audit = inspect_measurements(path, columns, audit_contract, mapping_reference=mapping, **args)
    context = _context(plan, rows, audit, ids, source_hash)
    condition = NumericCondition.from_declarations(
        measurement_audit_id=audit.audit_id, context_sha256=context.content_sha256 if context else None,
        predicates=[dict(predicate_id=f"P{i}", measurement_id=ids[pred.column],
                         operator=pred.operator, threshold=pred.threshold,
                         provenance="Caller-declared exploratory comparison")
                    for i, pred in enumerate(plan.predicates, 1)],
        combine=plan.numeric_mode,
    )
    return dict(measurement_audit_contract=audit_contract, numeric_condition=condition, numeric_context=context)


def discover(raw: bytes, options: dict, plan: Plan, expected_sha256: str) -> DiscoveryRun:
    if digest(raw) != expected_sha256:
        raise Problem("SOURCE_CHANGED")
    with snapshot(raw, options) as (path, args, manifest, rows):
        columns_used = {plan.gene_column, *(m.column for m in plan.measures),
                        *(rule.column for rule in plan.quality)}
        if not columns_used.issubset(manifest.ordered_column_names):
            raise Problem("COLUMN_NOT_FOUND")
        if len(rows) * max(len(plan.predicates), len(plan.measures)) > MAX_EVALUATIONS:
            raise Problem("EVALUATION_LIMIT")
        try:
            mapping = _mapping(plan, rows)
            columns = ColumnContract(
                primary_gene=dict(column=plan.gene_column, definition=plan.gene_definition),
                measurements=[m.model_dump(include={"column", "role", "definition"}) for m in plan.measures],
                missing_identifier_tokens=plan.id_missing, namespace=plan.namespace, taxon=plan.taxon,
                mapping_reference=mapping.binding,
            )
            return run_discovery(
                path, columns, mapping_reference=mapping, expected_source_sha256=expected_sha256,
                combine=plan.combine, max_cells=MAX_CELLS, max_evaluations=MAX_EVALUATIONS,
                **args, **_categories(plan.category, mapping),
                **_numeric(path, args, plan, rows, mapping, columns, expected_sha256),
            )
        except ValidationError:
            raise Problem("INVALID_DECLARATIONS") from None


def summarize(run: DiscoveryRun) -> dict:
    manifest = run.identifiers.inspection.manifest
    truth = Counter(o.truth for o in run.observations)
    numbers = run.numeric_evaluation
    return dict(
        run_id=run.run_id, sha256=manifest.source_file_sha256,
        dataset_id=manifest.dataset_id, inspection_id=manifest.inspection_id,
        declaration_sha256=run.identifiers.contract_sha256,
        mapping_sha256=run.mapping_reference.content_sha256,
        annotation_sha256=(run.category_evaluation.annotation_reference.content_sha256
                           if run.category_evaluation else None),
        columns=list(manifest.ordered_column_names), rows=manifest.row_count,
        blank_records=manifest.blank_record_count, candidates=len(run.candidates),
        truth={k: truth[k] for k in "TFU"},
        unmapped=sum(o.canonical_key is None for o in run.observations),
        ambiguous=sum(r.status == "UNRESOLVED_AMBIGUOUS" for r in run.identifiers.identifiers),
        duplicates=sum(r.raw_occurrence_count > 1 for r in run.identifiers.identifiers),
        qc_failed=numbers.counts.qc_flagged_row_count if numbers else 0,
        qc_matched=sum(bool(numbers and numbers.rows[i].has_declared_qc_failure and o.truth == "T")
                       for i, o in enumerate(run.observations)),
        warning=WARNING, scientific_validation="NOT_PERFORMED", classification=CLASSIFICATION,
    )


def observation_rows(run: DiscoveryRun):
    """Lossless row views for the local index and the human review trace."""
    for index, row in enumerate(run.observations):
        record = run.identifiers.identifiers[index]
        numeric = run.numeric_evaluation.rows[index] if run.numeric_evaluation else None
        category = run.category_evaluation.rows[index] if run.category_evaluation else None
        key = row.canonical_key.model_dump() if row.canonical_key else None
        yield dict(
            position=index + 1, locator=row.locator.model_dump(),
            cells=list(row.raw_cells), key=key, key_id=checksum(key) if key else None,
            identifier=record.model_dump(mode="json", exclude={"locator"}),
            truth=row.truth, numeric_truth=row.numeric_truth, category_truth=row.category_truth,
            numeric=numeric.model_dump(mode="json", exclude={"identifier_record"}) if numeric else None,
            category=category.model_dump(mode="json", exclude={"identifier_record"}) if category else None,
            qc_failed=bool(numeric and numeric.has_declared_qc_failure), warning=WARNING,
            scientific_validation="NOT_PERFORMED",
        )
