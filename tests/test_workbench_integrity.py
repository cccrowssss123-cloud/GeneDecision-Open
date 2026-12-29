"""Synthetic comparisons against the Discovery contracts and persisted audit records."""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from genedecision.discovery import union_discovery_runs
from genedecision.discovery.contracts import Declaration
from genedecision.discovery.models import StructuralModel
from genedecision.discovery.run import DiscoveryRun
from genedecision.workbench import store
from genedecision.workbench.audit import replay
from genedecision.workbench.discovery import Source
from genedecision.workbench.service import call
from genedecision.workbench.validation import Problem, checksum, digest, dumps
from test_workbench_projects import RAW, add, confirm, create, offline, plan, select, ws


def test_structural_and_declaration_models_check_nested_instances():
    remaining = [StructuralModel, Declaration]
    checked = set()
    while remaining:
        model = remaining.pop()
        if model not in checked and model.__module__.startswith("genedecision.discovery."):
            assert model.model_config["revalidate_instances"] == "always", model
            checked.add(model)
            remaining.extend(model.__subclasses__())
    assert DiscoveryRun in checked


@pytest.mark.parametrize("wrong", [True, 1.0, "1"])
@pytest.mark.parametrize("container", ["observation", "measurement", "declaration"])
def test_mixed_mappings_and_existing_instances_still_validate_locator_types(ws, wrong, container):
    p = create(ws)
    dataset = add(ws, p)
    with ws.transaction() as db:
        _, run = replay(db, p, dataset["id"])
    raw = dict(run)
    observation = run.observations[0]
    locator = observation.locator.model_copy(update={"logical_record": wrong})
    if container == "observation":
        raw["observations"] = (observation.model_copy(update={"locator": locator}), *run.observations[1:])
    else:
        numeric = run.numeric_evaluation
        if container == "measurement":
            audit = numeric.measurement_audit
            first = audit.rows[0]
            record = first.identifier_record.model_copy(update={"locator": locator})
            changed = first.model_copy(update={"identifier_record": record})
            numeric = numeric.model_copy(update={"measurement_audit":
                audit.model_copy(update={"rows": (changed, *audit.rows[1:])})})
        else:
            context = numeric.context
            declarations = list(context.qc_declarations)
            index = next(i for i, d in enumerate(declarations) if observation.locator in d.locators)
            entry = declarations[index]
            locators = tuple(locator if k == observation.locator else k for k in entry.locators)
            declarations[index] = entry.model_copy(update={"locators": locators})
            numeric = numeric.model_copy(update={"context": context.model_copy(
                update={"qc_declarations": tuple(declarations)})})
        raw["numeric_evaluation"] = numeric
    with pytest.raises(ValidationError) as error:
        DiscoveryRun.model_validate(raw)
    assert any("logical_record" in e["loc"] for e in error.value.errors(include_input=False))


def test_repeated_source_is_one_table_in_filters_and_exports(ws):
    p = create(ws)
    first = add(ws, p)
    same = add(ws, p, predicates=[dict(column="v", operator="GE", threshold="0.1")])
    assert first["run_id"] != same["run_id"]
    args = dict(project=p)
    assert call(ws, "candidates", dict(**args, status="MULTIPLE"))["total"] == 0
    page = call(ws, "candidates", dict(**args, status="SINGLE"))
    assert page["total"] == 2
    assert [(c["observed"], c["matches"]) for c in page["items"]] == [(6, 2), (2, 2)]
    exported = call(ws, "export", dict(**args, kind="CANDIDATES"))
    path = ws.directory / exported["folder"] / "candidates.jsonl"
    records = [json.loads(line) for line in path.read_text().splitlines()]
    for entry in records:
        assert (entry["matched_tables"], entry["seen_tables"], entry["seen_runs"]) == (1, 1, 2)
        assert entry["independence"] == "NOT_ESTABLISHED"
        assert len(entry["evidence"]) == 2 and entry["project_revision"] == 2
    add(ws, p, RAW.replace(b"SYN-B", b"SYN-OTHER"))
    assert call(ws, "candidates", dict(**args, status="MULTIPLE"))["total"] == 1


@pytest.mark.parametrize("mode", ["ALL", "ANY", "CATEGORY_ONLY"])
def test_index_matches_discovery_union_for_mixed_runs(ws, mode):
    p = create(ws)
    c = dict(kind="LIST", label="Synthetic class", source="Demo", release="1",
             members="SYN-A\nSYN-C", definition="Class membership in fictional fixture")
    first = add(ws, p)
    config = dict(predicates=[], quality=[]) if mode == "CATEGORY_ONLY" else dict(combine=mode)
    second = add(ws, p, category=c, **config)
    third = add(ws, p, RAW.replace(b"SYN-B", b"SYN-D"))
    with ws.transaction() as db:
        runs = [replay(db, p, d["id"])[1] for d in (first, second, third)]
    union = union_discovery_runs([*runs, runs[0]])
    assert union.independence == "NOT_ESTABLISHED" and len(union.runs) == 3
    hashes = {r.run_id: r.source_sha256 for r in union.runs}
    actual = {r["id"]: r for r in call(ws, "candidates", {"project": p})["items"]}
    assert len(actual) == len(union.candidates)
    for candidate in union.candidates:
        data = actual[checksum(candidate.key.model_dump())]
        evidence = candidate.evidence
        assert data["matches"] == sum(len(e.matching_rows) for e in evidence)
        assert data["nonmatches"] == sum(len(e.nonmatching_rows) for e in evidence)
        assert data["unknowns"] == sum(len(e.unknown_rows) for e in evidence)
        assert data["seen_tables"] == len({hashes[e.run_id] for e in evidence})
        assert data["matched_tables"] == len({hashes[e.run_id] for e in evidence if e.matching_rows})
        assert data["seen_runs"] == len(evidence)


@pytest.mark.parametrize("mode,expected", [("ALL", "U"), ("ANY", "T")])
def test_quality_is_scoped_per_measurement_and_conflicts_do_not_change_truth(ws, mode, expected):
    p = create(ws)
    add(ws, p, b"id,v,w,q,r\nSYN-A,1,NA,P,F\nSYN-B,1,1,P,X\n",
        measures=[dict(column=k, definition=k, missing=["NA"]) for k in "vw"],
        predicates=[dict(column=k, operator="GT", threshold="0") for k in "vw"],
        numeric_mode=mode, quality=[
            dict(column="q", pass_token="P", measures=["v"]),
            dict(column="r", fail_token="F", measures=["v", "w"])])
    first, second = call(ws, "rows", dict(project=p))["items"]
    assert first["truth"] == expected and first["qc_failed"]
    assert [c["qc_status"] for c in first["numeric"]["predicates"]] == [
        "MIXED_DECLARATIONS", "DECLARED_FAIL"]
    assert second["truth"] == "T" and not second["qc_failed"]
    assert [c["qc_status"] for c in second["numeric"]["predicates"]] == ["DECLARED_PASS", "UNKNOWN"]
    assert first["numeric"]["predicates"][1]["cell"]["status"] == "DECLARED_MISSING_TOKEN"
    assert first["warning"] == second["warning"] == "SCIENTIFICALLY_UNVERIFIED"


def test_backups_preserve_incomplete_drafts_and_historical_selection_after_new_imports(ws):
    p = create(ws)
    add(ws, p)
    selection = select(ws, p)
    saved = call(ws, "evaluate", confirm(selection))
    add(ws, p, RAW.replace(b"SYN-B", b"SYN-OTHER"))
    selection.update(revision=2, version=1, content={"hypothesis": "", "items": []})
    call(ws, "draft", selection)
    assert call(ws, "verify", {"project": p})["reports"] == 1
    assert call(ws, "report", dict(project=p, id=saved["id"])) == saved
    assert call(ws, "export", dict(project=p, kind="BACKUP"))["files"] == ["project/" + store.DATABASE]


@pytest.mark.parametrize("damage", [
    "draft_id", "duplicate_draft", "draft_shape", "revision", "dataset_name",
    "project_info", "report_revision", "coverage", "origin", "index_id",
])
def test_project_checks_reject_inconsistent_relations_even_with_readable_records(ws, damage):
    p = create(ws)
    add(ws, p)
    selection = select(ws, p)
    report = call(ws, "evaluate", confirm(selection))
    with ws.transaction(write=True) as db:
        if damage.startswith("draft") or damage == "duplicate_draft":
            content = store.draft(db, p, selection["target"])["content"]
            if damage == "draft_id":
                content["items"][0]["id"] = store.identifier()
            elif damage == "duplicate_draft":
                content["items"] *= 2
            else:
                content["unexpected_field"] = True
            db.execute("UPDATE drafts SET content=?", (dumps(content),))
        elif damage == "coverage":
            original = store.report(db, p, report["id"])["content"]
            original["coverage"]["excluded_rows"] += 1
            db.execute("UPDATE reports SET detail=?,sha256=?", store.packed(original))
        else:
            db.execute({
                "revision": "UPDATE projects SET revision=0",
                "dataset_name": "UPDATE datasets SET name='wrong'",
                "project_info": "UPDATE projects SET info='{}'",
                "report_revision": "UPDATE reports SET revision=3",
                "origin": "UPDATE targets SET origin='unexpected'",
                "index_id": "UPDATE observations SET resolved_id='wrong'",
            }[damage])
    for operation, data in (("verify", {}), ("export", {"kind": "BACKUP"}), ("export", {"kind": "CANDIDATES"})):
        with pytest.raises(Problem, match="SNAPSHOT_DAMAGED"):
            call(ws, operation, dict(project=p, **data))
    assert not list((ws.directory / "Exports").iterdir())


@pytest.mark.parametrize("field", [
    "scientific_status", "interpretation_run", "decision_project",
    "source_identity", "reviewer", "scope_link", "run_link", "assessment", "coverage", "frozen_context", "project_name",
])
def test_report_replay_rejects_internally_inconsistent_but_rehashed_records(ws, field):
    p = create(ws)
    add(ws, p)
    selection = select(ws, p)
    report = call(ws, "evaluate", confirm(selection))
    with ws.transaction(write=True) as db:
        data = store.report(db, p, report["id"])["content"]
        first = data["interpretations"][0]
        if field == "scientific_status":
            data["scientific_status"] = "CONFIRMED"
        elif field == "interpretation_run":
            first["run"]["hypothesis_id"] = "different"
        elif field == "decision_project":
            data["decision_run"]["project_name"] = "different"
        elif field == "source_identity":
            first["evidence_id"] = store.identifier()
        elif field == "reviewer":
            first["run"]["reviewer_id"] = "OTHER"
            data["case"]["reviewer_id"] = "OTHER"
        elif field == "scope_link":
            data["case"]["items"][0]["trace"]["dataset"]["id"] = store.identifier()
        elif field == "coverage":
            data["coverage"]["available_rows"] += 1
        elif field == "frozen_context":
            data["case"]["project"]["phenotype"] = "different"
            data["project"]["phenotype"] = "different"
        elif field == "project_name":
            data["case"]["project"]["project_name"] = "different"
        elif field == "run_link":
            first["run_id"] = store.identifier()
        else:
            data["report"]["assessment"]["reasoning"] = "a different reason"
        db.execute("UPDATE reports SET detail=?,sha256=?", store.packed(data))
    for operation, values in [("verify", {}), ("report", dict(id=report["id"])),
                              ("export", dict(kind="REPORT", id=report["id"]))]:
        with pytest.raises(Problem, match="SNAPSHOT_DAMAGED"):
            call(ws, operation, dict(project=p, **values))


def test_multilingual_tsv_quoted_text_and_context_survive_audit(ws):
    p = create(ws, "演示项目")
    raw = 'id\tv\tflag\tnote\r\nSYN-例\t2.0e-1\tP\t"甲\t乙\r\n丙"\r\n'.encode("utf-16")
    source = Source.from_bytes(raw, format="TSV", encoding="utf-16")
    declared = plan(name="演示表", universe="仅限指定记录", study="虚构", contrast="一项演示")
    data = call(ws, "import", dict(project=p, source=source.model_dump(), plan=declared, sha256=digest(raw)))
    assert data["truth"] == {"T": 1, "F": 0, "U": 0}
    chosen = select(ws, p)
    chosen["content"]["hypothesis"] = "  保留假设的首尾空格\n及换行。  "
    first = chosen["content"]["items"][0]
    first["review"]["rationale"] = "  原文含空格。  "
    first["context"] = dict(model_matches=False, treatment_specificity_tested=True, basis="演示假设")
    record = call(ws, "evaluate", confirm(chosen))
    stored = record["case"]["items"][0]
    assert stored["trace"]["observation"]["cells"] == ["SYN-例", "2.0e-1", "P", "甲\t乙\r\n丙"]
    assert record["case"]["hypothesis"] == chosen["content"]["hypothesis"]
    assert stored["review"]["rationale"] == first["review"]["rationale"]
    assert record["warnings"] == ["SPECIFICITY_DECLARATIONS_CAPTURED_ONLY"]
    exported = call(ws, "export", dict(project=p, kind="REPORT", id=record["id"]))
    brief = (ws.directory / exported["folder"] / "brief.html").read_text()
    assert "特异性声明仅保存在证据快照中" in brief and "SCIENTIFICALLY_UNVERIFIED" in brief
    assert call(ws, "verify", dict(project=p))["reports"] == 1
