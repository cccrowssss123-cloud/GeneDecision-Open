"""Synthetic integration tests at the same command boundary as the shipped UI."""

from __future__ import annotations

import socket

import pytest

from genedecision.workbench import store
from genedecision.workbench.discovery import Source
from genedecision.workbench.service import call
from genedecision.workbench.validation import Problem, checksum, digest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("network disabled")
    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


@pytest.fixture
def ws(tmp_path):
    return store.Workspace(tmp_path / "New project")


def create(w, title="Synthetic Project"):
    return call(w, "create", {"project_name": title, "research_question": "Invented question"})["id"]


def source(raw):
    return Source.from_bytes(raw, format="CSV").model_dump()


def plan(**overrides):
    base = dict(
        name="Synthetic fixture", kind="SYN-TABLE", taxon="SYN-SPECIES", namespace="SYN-ID",
        gene_column="id", gene_definition="Synthetic identifier", identity="EXACT",
        measures=[dict(column="v", definition="Synthetic comparison scale", missing=["NA"])],
        predicates=[dict(column="v", operator="GT", threshold="0.1")],
        quality=[dict(column="flag", pass_token="P", fail_token="F")],
    )
    return {**base, **overrides}


RAW = ("id,v,flag,note\nSYN-A,0.100000000000000001,P,\"text\nhere\"\nSYN-A,0.09,F,below\n"
       "SYN-A,NA,F,none\nSYN-B,0.12,F,other\nSYN-C,0,P,none\n,0.8,X,unknown\n").encode()


def add(w, project, raw=RAW, **options):
    request = source(raw)
    seen = call(w, "preview", request)
    return call(w, "import", {"project": project, "source": request, "sha256": seen["sha256"],
                             "plan": plan(**options)})


def select(w, project):
    target = call(w, "candidates", {"project": project})["items"][0]["id"]
    observed = call(w, "rows", {"project": project, "target": target})["items"][0]
    return dict(project=project, target=target, revision=call(w, "overview", dict(project=project))["revision"],
                version=0, content=dict(reviewer_id="Demo", hypothesis="Synthetic question?",
                    items=[dict(kind="ROW", id=observed["id"], review={"rationale": "No interpretation established."})]))


def confirm(selection):
    return {**selection, "confirmed": True, "confirmed_hypothesis": selection["content"]["hypothesis"],
            "scope_confirmed": True}


def rejected(ws, op, args, code):
    with pytest.raises(Problem) as err:
        call(ws, op, args)
    assert err.value.code == code


def test_synthetic_tutorial_is_isolated_and_replays_all_three_outcomes(ws):
    boot = call(ws, "start", {})
    p = boot["current"]
    overview = call(ws, "overview", {"project": p})
    assert overview["demo"] is True
    assert overview["counts"] == {"candidates": 26, "reviewed": 3, "flagged": 3}
    assert {r["decision"] for r in overview["recent"]["items"]} == {
        "PRIORITIZE", "COMPUTE_MORE", "DEPRIORITIZE"}
    assert call(ws, "verify", {"project": p})["rows"] == 56
    rejected(ws, "draft", select(ws, p), "EXAMPLE_READ_ONLY")
    rejected(ws, "update", dict(project=p, revision=2, info={"project_name":"Changes"}), "EXAMPLE_READ_ONLY")
    other = create(ws)
    assert call(ws, "start", {})["current"] == other
    assert call(ws, "example", {})["current"] == p
    assert call(ws, "candidates", {"project": other})["total"] == 0


def test_table_snapshot_no_rounding_no_implicit_inclusion_or_qc_gate(ws):
    p = create(ws)
    a = add(ws, p)
    assert a["truth"] == {"T": 3, "F": 2, "U": 1}
    assert (a["unmapped"], a["candidates"], a["duplicates"], a["qc_failed"]) == (1, 2, 3, 3)
    assert a["qc_matched"] == 1
    rows = call(ws, "rows", {"project": p, "status": "T"})["items"]
    assert rows[0]["cells"] == ["SYN-A", "0.100000000000000001", "P", "text\nhere"]
    assert rows[0]["locator"]["physical_line_end"] == 3
    assert rows[1]["qc_failed"] and rows[1]["numeric"]["scientific_hit_status"] == "NOT_CONFIRMED"
    assert rows[2]["candidate_id"] is None and rows[2]["key"] is None
    assert rows[2]["numeric"]["predicates"][0]["qc_status"] == "UNKNOWN"
    c = call(ws, "candidates", {"project": p, "search": "syn-A"})["items"][0]
    assert [c[k] for k in ("observed", "matches", "nonmatches", "unknowns", "failed")] == [3, 1, 1, 1, 2]
    assert call(ws, "rows", dict(project=p, target=c["id"], status="REPEATED"))["total"] == 3
    assert call(ws, "candidates", {"project": p, "limit": 1, "offset": 1})["items"][0]["identifier"] == "SYN-B"


def test_union_asserts_no_independence_and_keeps_false_and_unknown_companions(ws):
    p = create(ws)
    first = add(ws, p)
    second = add(ws, p, b"id,v,flag,note\nSYN-A,0,P,no\nSYN-B,0.3,P,ok\nSYN-D,0.4,P,ok\n")
    add(ws, p, namespace="ANOTHER-ID")
    all_items = call(ws, "candidates", dict(project=p))
    assert all_items["total"] == 5
    assert call(ws, "candidates", dict(project=p, status="MULTIPLE"))["total"] == 1
    assert call(ws, "candidates", dict(project=p, status="SINGLE"))["total"] == 4
    assert call(ws, "candidates", dict(project=p, dataset=first["id"]))["total"] == 2
    second_keys = call(ws, "candidates", dict(project=p, dataset=second["id"]))["items"]
    assert [c["identifier"] for c in second_keys] == ["SYN-B", "SYN-D"]
    assert call(ws, "verify", dict(project=p))["rows"] == 15


def test_repeat_requires_matching_bytes_and_keeps_provenance(ws):
    p = create(ws)
    first = add(ws, p)
    repeated = call(ws, "repeat", {"project": p, "id": first["id"]})
    args = dict(project=p, prior=first["id"], plan=repeated["plan"], sha256=first["sha256"])
    rejected(ws, "import", args, "DUPLICATE_RUN")
    args["plan"]["predicates"][0]["threshold"] = "0.15"
    rejected(ws, "import", {**args, "sha256":"0"*64}, "SOURCE_CHANGED")
    result = call(ws, "import", args)
    assert result["run_id"] != first["run_id"] and result["sha256"] == first["sha256"]
    assert result["candidates"] == 0
    assert call(ws, "verify", {"project":p})["datasets"] == 2


def test_foreign_rows_and_drafts_are_rejected_even_for_identical_keys(ws):
    p, other = create(ws), create(ws)
    ds = add(ws, p)
    add(ws, other)
    first, second = select(ws, p), select(ws, other)
    assert first["target"] == second["target"]
    wrong = {**second, "content":first["content"]}
    rejected(ws, "draft", wrong, "NOT_FOUND")
    rejected(ws, "evaluate", confirm(wrong), "NOT_FOUND")
    rejected(ws, "repeat", dict(project=other, id=ds["id"]), "NOT_FOUND")
    report = call(ws, "evaluate", confirm(first))
    rejected(ws, "report", dict(project=other, id=report["id"]), "NOT_FOUND")
    rejected(ws, "export", dict(project=other, id=report["id"], kind="REPORT"), "NOT_FOUND")
    assert call(ws, "reports", dict(project=other))["total"] == 0


def test_injection_of_forged_table_provenance_is_rejected(ws):
    p = create(ws)
    add(ws, p)
    review = select(ws, p)
    review["content"]["items"][0]["trace"] = {"cells": ["forged"]}
    rejected(ws, "evaluate", confirm(review), "INVALID_REQUEST")


def test_review_restart_confirmation_and_immutable_report(ws):
    p = create(ws)
    add(ws, p)
    draft = select(ws, p)
    saved = call(ws, "draft", draft)
    rejected(ws, "draft", draft, "DRAFT_CONFLICT")
    rejected(ws, "evaluate", confirm(draft), "DRAFT_CONFLICT")
    reopened = store.Workspace(ws.directory)
    saved_draft = call(reopened, "candidate", dict(project=p, target=draft["target"]))
    assert saved_draft["draft"]["version"] == saved["version"] == 1
    assert saved_draft["selected"][0]["cells"][1] == "0.100000000000000001"
    draft["version"] = 1
    completed = confirm(draft)
    rejected(ws, "evaluate", {**completed, "confirmed_hypothesis": "changed"}, "HYPOTHESIS_UNCONFIRMED")
    rejected(ws, "evaluate", {**completed, "scope_confirmed":False}, "SCOPE_UNCONFIRMED")
    view = call(ws, "evaluate", completed)
    assert view["report"]["assessment"]["decision"] == "COMPUTE_MORE"
    assert view["coverage"]["excluded_rows"] == 2 and view["coverage"]["qc_flagged_rows"] == 2
    assert view["case"]["items"][0]["trace"]["dataset"]["sha256"] == digest(RAW)
    assert view["case"]["items"][0]["trace"]["observation"]["cells"][3] == "text\nhere"
    call(ws, "update", dict(project=p, revision=1, info={"project_name":"New project context"}))
    rejected(ws, "evaluate", {**completed, "version":2}, "PROJECT_CHANGED")
    second = call(ws, "evaluate", {**completed, "version":2, "revision":2})
    assert second["id"] != view["id"]
    assert call(ws, "report", dict(project=p, id=view["id"])) == view
    assert call(reopened, "verify", dict(project=p))["reports"] == 2


def test_manual_target_explicitly_separate_from_match(ws):
    p = create(ws)
    k = dict(taxon="Synthetic", namespace="manual", identifier="SYN-OFFLINE")
    key = call(ws, "add_target", {**k,"project":p})["id"]
    assert key == checksum(k)
    data = call(ws, "candidates", dict(project=p))["items"][0]
    assert data["origin"] == "MANUAL" and data["matches"] == 0
    item = dict(id=store.identifier(),kind="PUBLIC",source_name="Synthetic catalog",
                source_identifier="SYN-1",summary="Invented",review={"rationale":"Unknown"})
    payload = dict(project=p, target=key, revision=0, version=0,
                   content=dict(reviewer_id="R", hypothesis="Example", items=[item]))
    rejected(ws, "evaluate", confirm(payload), "CITATION_DATE_REQUIRED")
    item["retrieved_at"] = "2026-01-01T11:00:00+08:00"
    item["context"] = dict(outcome_relevant=False)
    rejected(ws, "evaluate", confirm(payload), "BASIS_REQUIRED")
    item["context"]["basis"] = "Explicit synthetic declaration"
    report = call(ws, "evaluate", confirm(payload))
    assert report["coverage"]["available_rows"] == 0
    assert report["case"]["items"][0]["scope"] == "PUBLIC"
    assert call(ws, "verify", dict(project=p))["reports"] == 1


def test_exact_mapping_list_missing_annotation_is_unknown_even_if_numeric_passes(ws):
    p = create(ws)
    raw = b"id,v,flag,note\nP,1,P,one\nQ,1,P,two\nR,1,F,three\nS,NA,X,four\n"
    d = add(ws, p, raw, identity="TABLE", mapping_text="P\tA\nQ\tB\nQ\tC\nR\tD\nS\tA",
            target_namespace="SYN-TARGET", mapping_source="Synthetic mapping v1",
            category=dict(kind="LIST", label="Member", source="Synthetic fixture",
                          release="v1", members="A\nB\nC", definition="Member of the fictional list"),
            combine="ALL")
    assert d["truth"] == {"T":1,"U":3,"F":0}
    observations = call(ws,"rows",{"project":p})["items"]
    assert observations[1]["identifier"]["mapping_targets"] == ["B","C"]
    assert observations[1]["category_truth"] == "U" and observations[1]["candidate_id"] is None
    assert observations[2]["category_truth"] == "U" and observations[2]["qc_failed"]
    assert observations[3]["category_truth"] == "T" and observations[3]["numeric_truth"] == "U"
    assert call(ws,"verify",{"project":p})["rows"] == 4
