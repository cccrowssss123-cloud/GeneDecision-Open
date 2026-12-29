"""Synthetic report rendering, provenance and inert-HTML security checks."""

import base64
import copy
import hashlib
import json
import socket
import traceback
from html.parser import HTMLParser

import pytest

from genedecision.workbench.evaluation import evaluate_case
from genedecision.workbench.report import VERSION, render_report


class Document(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.texts = []
        self.styles = []
        self.in_style = False
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag == "style":
            self.in_style = True

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, text):
        if self.in_style:
            self.styles.append(text)
        else:
            self.texts.append(text)

    @property
    def text(self):
        return ''.join(self.texts)


def source():
    return {"name": "虚构来源 A", "run_id": "SYNTHETIC-RUN-001", "sha256": "a" * 64,
            "columns": ["gene", "effect", "note", "empty"],
            "declarations": {"basis": "SYNTHETIC-DATASET-DECLARATION-ONCE",
                             "qc": "DECLARED_FAIL", "universe": None},
            "provenance": {"file": "synthetic-only.tsv", "release": "fictional-v1"}}


def evidence(index=1, support="UNKNOWN", structured=True):
    trace = {"dataset": source(), "observation": {
        "position": index, "locator": {"logical_record": index,
            "physical_line_start": index + 1, "physical_line_end": index + 2},
        "cells": ["SYNTH_TARGET", "0.123456789012345678901234567890", "  原文\n第二行\t ", ""],
        "truth": "T", "numeric_truth": "T", "category_truth": "U", "qc_failed": True,
        "numeric": {"predicates": [{"qc_status": "DECLARED_FAIL",
            "has_declared_qc_failure": True, "raw_value": "0.123456789012345678901234567890"}]},
        "category": {"truth": "U", "assertions": []},
        "scientific_validation": "NOT_PERFORMED", "warning": "SCIENTIFICALLY_UNVERIFIED"},
        "extra_trace": {"audit": "虚构额外行出处"}}
    if not structured:
        trace = {"manual": {"sentence": "虚构公开记录原句", "locator": "synthetic paragraph 2"}, "empty": None}
    return {"id": f"synthetic-evidence-{index}", "scope": "USER" if structured else "PUBLIC",
        "source_type": "synthetic-table" if structured else "manual-public-entry",
        "source_name": "虚构本地来源" if structured else "虚构公开来源",
        "source_identifier": "SYNTHETIC-SOURCE-ID",
        "summary": "人工输入的虚构摘要。\n不对应真实研究。", "retrieved_at": "2026-12-20T09:30:00+08:00",
        "trace": trace, "review": {"support": support,
            "directness": "DIRECT" if support != "UNKNOWN" else "UNKNOWN",
            "design_type": "PERTURBATIONAL" if support != "UNKNOWN" else "UNKNOWN",
            "mechanistic_relevance": "UNKNOWN", "rationale": "人工理由原文：仅用于合成测试。"},
        "context": {"modality": "synthetic-assay", "intervention_kind": "GENETIC",
            "comparator_identified": True, "outcome_relevant": True, "model_matches": True,
            "treatment_phenotype_matches": True, "basis": "人工依据原文：虚构控制条件。"}}


def make_record(*items):
    content = evaluate_case({"project": {"project_name": "虚构科研审阅项目", "organism": "UNKNOWN",
        "disease": "UNKNOWN", "tissue": "UNKNOWN", "phenotype": "虚构表型",
        "drug_or_treatment": "虚构处理", "research_question": "虚构问题的原文？"},
        "gene": "SYNTH_TARGET", "hypothesis": "待审阅的虚构假设原文。", "confirmed": True,
        "reviewer_id": "synthetic-reviewer", "items": list(items or (evidence(),))})
    content["coverage"] = {"revision": 17,
        "target": {"identifier": "SYNTH_TARGET", "taxon": "synthetic-taxon",
                   "namespace": "synthetic-namespace", "id": "synthetic-target-id", "extra": "标识元数据原文"},
        "available_rows": 23, "selected_rows": 2, "excluded_rows": 21,
        "qc_flagged_rows": 5, "selected_qc_flagged_rows": 1, "demo": True,
        "datasets": [{"dataset": "synthetic-dataset-id", "name": "虚构来源 A", "observed": 23,
            "matches": 8, "nonmatches": 7, "unknowns": 8, "failed": 5, "repeated": 3}]}
    return {"id": "SYNTHETIC-STORED-REPORT", "sha256": "f" * 64,
            "created": "2026-12-20T10:00:00+08:00", "content": content}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network forbidden in report test")
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


def test_standalone_chinese_html_with_fixed_print_layout_and_hash_csp():
    markup = render_report(make_record())
    doc = Document(markup)
    assert markup.startswith('<!doctype html><html lang="zh-CN">')
    assert "科研决策报告" in doc.text and "演示报告 · 虚构数据" in doc.text
    assert len(doc.styles) == 1
    css = ''.join(doc.styles)
    assert '@page{size:A4;' in css
    assert '@media print' in css and 'counter(page)' in css
    assert 'overflow-wrap:anywhere' in css and 'white-space:pre-wrap' in css
    assert 'display:table-header-group' in css
    assert '#163c31' in css and '#f8f5ed' in css
    assert 'url(' not in css and '@import' not in css
    metas = [attrs for tag, attrs in doc.tags if tag == "meta"]
    policy = next(m["content"] for m in metas if m.get("http-equiv") == "Content-Security-Policy")
    digest = base64.b64encode(hashlib.sha256(css.encode()).digest()).decode()
    assert f"style-src 'sha256-{digest}'" in policy
    for directive in ("default-src", "script-src", "connect-src", "img-src", "font-src",
                      "media-src", "object-src", "frame-src", "base-uri", "form-action"):
        assert directive + " 'none'" in policy
    assert "unsafe-inline" not in policy
    assert any(m.get("name") == "format-detection" and "url=no" in m["content"] for m in metas)


def test_all_seven_axes_and_every_risk_gap_and_original_reason_are_present():
    record = make_record()
    doc = Document(render_report(record))
    assessment = record["content"]["report"]["assessment"]
    assert len([a for tag, a in doc.tags if tag == "article" and a.get("class") == "axis"]) == 7
    for axis in assessment["axes"]:
        assert axis["axis"] in doc.text
        assert axis["reasoning"] in doc.text
    for finding in assessment["red_team_findings"]:
        assert finding["finding_id"] in doc.text
        assert finding["category"] in doc.text
        assert finding["explanation"] in doc.text
    for gap in assessment["information_gaps"]:
        assert gap["gap_id"] in doc.text
        assert gap["missing_question"] in doc.text and gap["why_it_matters"] in doc.text
    nxt = assessment["most_decision_changing_next_analysis"]
    assert nxt["action"] in doc.text and nxt["selection_reason"] in doc.text
    assert "UNKNOWN" in doc.text and "UNASSESSED" in doc.text
    assert "SCIENTIFICALLY_UNVERIFIED" in doc.text
    assert "NOT_PERFORMED" in doc.text


def test_original_trace_raw_precision_whitespace_qc_and_all_coverage_counts():
    record = make_record()
    doc = Document(render_report(record))
    for text in ("0.123456789012345678901234567890", "  原文\n第二行\t ",
                 "physical_line_start", "physical_line_end", "logical_record", "SYNTHETIC-RUN-001",
                 "synthetic-only.tsv", "DECLARED_FAIL", "has_declared_qc_failure", "虚构额外行出处",
                 "人工理由原文：仅用于合成测试。", "人工依据原文：虚构控制条件。",
                 "SYNTHETIC-DATASET-DECLARATION-ONCE", "标识元数据原文", "synthetic-namespace"):
        assert text in doc.text
    assert "QC 失败标记（qc_failed）" in doc.text
    assert "空字符串" in doc.text
    for key, value in record["content"]["coverage"].items():
        if type(value) is int:
            assert f'"{key}": {value}' in doc.text
    for key in ("observed", "matches", "nonmatches", "unknowns", "failed", "repeated"):
        assert f'"{key}"' in doc.text


def test_same_source_snapshot_is_displayed_once_without_repeating_engine_input():
    record = make_record(evidence(1), evidence(2))
    markup = render_report(record)
    doc = Document(markup)
    assert doc.text.count("SYNTHETIC-DATASET-DECLARATION-ONCE") == 1
    assert "D01" in doc.text and "D02" not in doc.text
    assert '"input_snapshot":' not in doc.text
    for entry in record["content"]["interpretations"]:
        assert entry["interpretation_id"] in doc.text
        assert entry["run"]["input_snapshot_hash"] in doc.text
        assert entry["run_id"] in doc.text
    assert len(markup) < 2 * len(json.dumps(record, ensure_ascii=False))


def test_identical_citations_are_displayed_once_with_exact_quotes_and_offsets():
    record = make_record()
    citation = {"record_type": "SyntheticQuotedRecord", "record_id": "SYNTHETIC-REFERENCE-ONCE",
                "field_name": "original", "quote": '原文 <tag> "引句"', "text_start": 3, "text_end": 16}
    entry = record["content"]["interpretations"][0]
    entry["interpretation"]["rationale_references"].append(citation)
    for finding in record["content"]["report"]["assessment"]["red_team_findings"]:
        finding["source_references"].append(copy.deepcopy(citation))
    doc = Document(render_report(record))
    assert doc.text.count("SYNTHETIC-REFERENCE-ONCE") == 1
    assert json.dumps(citation, ensure_ascii=False, separators=(",", ":")) in doc.text
    assert "R001" in doc.text and "来源字段引用目录" in doc.text


def test_sources_with_same_id_but_different_content_are_not_deduplicated():
    one, two = evidence(1), evidence(2)
    two["trace"]["dataset"]["declarations"]["basis"] = "SECOND-SYNTHETIC-SOURCE-CONTENT"
    doc = Document(render_report(make_record(one, two)))
    assert "D01" in doc.text and "D02" in doc.text
    assert doc.text.count("SYNTHETIC-DATASET-DECLARATION-ONCE") == 1
    assert doc.text.count("SECOND-SYNTHETIC-SOURCE-CONTENT") == 1


def test_manual_public_evidence_preserves_arbitrary_json_and_provenance():
    item = evidence(structured=False)
    item["trace"]["complex"] = [False, None, {"unexpected field": "原始字段原文"}]
    doc = Document(render_report(make_record(item)))
    assert "公开来源手工记录" in doc.text
    assert "SYNTHETIC-SOURCE-ID" in doc.text and "2026-12-20T09:30:00+08:00" in doc.text
    assert "虚构公开记录原句" in doc.text and "synthetic paragraph 2" in doc.text
    assert '"complex": [' in doc.text and '"unexpected field": "原始字段原文"' in doc.text
    assert "来源快照目录" not in doc.text


def test_counterevidence_and_deprioritize_stopping_reason_are_retained():
    record = make_record(evidence(support="CONTRADICT"))
    doc = Document(render_report(record))
    assessment = record["content"]["report"]["assessment"]
    assert assessment["decision"] == "DEPRIORITIZE"
    assert "降低优先级" in doc.text and assessment["stopping_reason"] in doc.text
    assert "CONTRADICT" in doc.text and "反对" in doc.text
    assert any(a.get("class") == "evidence counter" for tag, a in doc.tags if tag == "article")


def test_support_and_counterevidence_conflict_keeps_both_human_judgments():
    doc = Document(render_report(make_record(evidence(1, "SUPPORT"), evidence(2, "CONTRADICT"))))
    assert "COMPUTE_MORE" in doc.text and "SUPPORT" in doc.text and "CONTRADICT" in doc.text
    assert "OPPOSITE_DIRECTION" in doc.text
    assert "synthetic-evidence-1" in doc.text and "synthetic-evidence-2" in doc.text


def test_versions_timestamps_hashes_and_record_ids_are_printed():
    record = make_record()
    doc = Document(render_report(record))
    assert VERSION in doc.text and record["id"] in doc.text and record["sha256"] in doc.text
    assert record["created"] in doc.text
    for key in ("report_id", "run_id", "input_snapshot_hash", "hypothesis_id", "created_at"):
        assert record["content"]["report"][key] in doc.text
    assert record["content"]["decision_input"]["provider"]["provider_version"] in doc.text
    assert "评审者（调用者声明）" in doc.text
    assert "CALLER_DECLARED" in doc.text and "SCIENTIFICALLY_UNVALIDATED" in doc.text


def test_renderer_does_not_mutate_or_summarize_scientific_prose():
    record = make_record()
    record["content"]["report"]["assessment"]["reasoning"] = "  原始理由\nUNKNOWN 与支持不能互换。  "
    before = copy.deepcopy(record)
    first = render_report(record)
    assert record == before
    assert first == render_report(record)
    assert before["content"]["report"]["assessment"]["reasoning"] in Document(first).text


@pytest.mark.parametrize("attack", [
    '</style><script>alert("synthetic")</script>',
    '<img src="https://invalid.example/private" onerror="alert(1)">',
    '<form action="https://invalid.example"><input name="secret"></form>',
    '<a href="javascript:alert(1)">click</a>',
    '<iframe srcdoc="<script>alert(1)</script>"></iframe>',
    'https://invalid.example/path?secret=synthetic&x=<>&y="quoted"',
])
def test_user_content_is_inert_escaped_text_everywhere(attack):
    item = evidence()
    item["summary"] = attack
    item["trace"]["dataset"]["declarations"][attack] = attack
    item["trace"]["observation"]["cells"][1] = attack
    item["review"]["rationale"] = attack
    item["context"]["basis"] = attack
    record = make_record(item)
    record["id"] = attack
    record["content"]["case"]["gene"] = attack
    record["content"]["report"]["assessment"]["reasoning"] = attack
    record["content"]["coverage"]["target"][attack] = attack
    record["content"]["versions"][attack] = attack
    doc = Document(render_report(record))
    assert attack in doc.text
    forbidden = {"script", "iframe", "object", "embed", "form", "input", "button", "a", "img", "link", "svg", "math", "base"}
    assert not (forbidden & {tag for tag, _ in doc.tags})
    for tag, attrs in doc.tags:
        assert not any(key.startswith("on") for key in attrs)
        assert not ({"href", "src", "srcdoc", "action", "formaction", "style"} & attrs.keys())
    assert len(doc.styles) == 1


def test_urls_emails_and_phone_numbers_are_plain_text_not_links():
    item = evidence(structured=False)
    item["summary"] = "https://invalid.example/synthetic user@example.invalid +86 000 0000 0000"
    markup = render_report(make_record(item))
    assert item["summary"] in Document(markup).text
    assert not any(tag == "a" for tag, _ in Document(markup).tags)


def test_missing_counts_remain_missing_and_demo_is_not_assumed():
    record = make_record()
    record["content"]["coverage"] = {"selected_rows": 0, "demo": False}
    doc = Document(render_report(record))
    assert "未提供（null）" in doc.text and '"selected_rows": 0' in doc.text
    assert "演示报告 · 虚构数据" not in doc.text
    assert '"excluded_rows":' not in doc.text


def test_false_and_missing_qc_flags_are_distinct_and_do_not_become_pass():
    one, two = evidence(1), evidence(2)
    one["trace"]["observation"]["qc_failed"] = False
    two["trace"]["observation"]["qc_failed"] = None
    doc = Document(render_report(make_record(one, two)))
    assert "否（false）" in doc.text and "未提供（null）" in doc.text
    assert "QC 通过" not in doc.text


def test_specificity_compatibility_notice_is_visible():
    item = evidence()
    item["context"]["treatment_specificity_tested"] = False
    record = make_record(item)
    doc = Document(render_report(record))
    assert "SPECIFICITY_DECLARATIONS_CAPTURED_ONLY" in doc.text
    assert "特异性声明仅冻结保留，未进入确定性上下文" in doc.text
    assert "已检验处理特异性" in doc.text


def test_unmatched_interpretations_and_extra_source_records_are_not_dropped():
    record = make_record()
    entry = record["content"]["interpretations"][0]
    entry["request"]["source_metadata"]["records"].append({"record_type": "SyntheticExtra",
        "record_id": "extra-record", "evidence_id": "synthetic-evidence-1", "fields": {"extra": "额外冻结来源原文"}})
    extra = copy.deepcopy(entry)
    extra["item_id"] = "not-in-case"
    extra["interpretation_id"] = "UNMATCHED-SYNTHETIC-INTERPRETATION"
    record["content"]["interpretations"].append(extra)
    doc = Document(render_report(record))
    assert "额外冻结来源原文" in doc.text and "UNMATCHED-SYNTHETIC-INTERPRETATION" in doc.text


def test_all_audit_details_are_open_for_offline_review_and_print():
    doc = Document(render_report(make_record()))
    details = [attrs for tag, attrs in doc.tags if tag == "details"]
    assert details and all("open" in attrs for attrs in details)


@pytest.mark.parametrize("record", [None, [], {}, {"content": "SYNTHETIC-PRIVATE-MARKER"},
    {"content": {"case": {}, "report": {"assessment": None}}},
    {"content": {"private-marker": float("nan")}}, {"content": {1: "private-marker"}}])
def test_malformed_records_have_data_free_errors_without_chains(record):
    with pytest.raises(ValueError) as caught:
        render_report(record)
    assert str(caught.value) == "INVALID_REPORT_RECORD"
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert "PRIVATE-MARKER" not in ''.join(traceback.format_exception(caught.value))


def test_large_snapshot_bytes_are_not_embedded_or_repeated():
    record = make_record()
    marker = "SYNTHETIC-ENGINE-SNAPSHOT-BYTES" * 2000
    record["content"]["decision_run"]["input_snapshot"] = marker
    for entry in record["content"]["interpretations"]:
        entry["run"]["input_snapshot"] = marker
    markup = render_report(record)
    assert marker not in markup
    assert "完整冻结输入快照保存在对应本地 JSON 记录中" in Document(markup).text
