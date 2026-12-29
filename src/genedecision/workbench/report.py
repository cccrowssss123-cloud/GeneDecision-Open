"""Static, offline HTML presentation of a frozen local report; no inference or I/O.

Only fixed labels are translated. User prose, raw cells and provenance remain
verbatim text. Source snapshots are displayed once and referred to by local
display labels; full engine input snapshots stay in the stored JSON record.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
from html import escape


VERSION = "workbench-html-report-v1"
_AXES = (
    "INTERNAL_EVIDENCE", "INDEPENDENT_EVIDENCE", "CAUSAL_EVIDENCE",
    "BIOLOGICAL_PLAUSIBILITY", "NOVELTY", "CONTRADICTIONS_RISK", "INFORMATION_GAP",
)
_LABELS = {
    "PRIORITIZE": "优先研究", "COMPUTE_MORE": "补充分析", "DEPRIORITIZE": "降低优先级",
    "INTERNAL_EVIDENCE": "内部证据", "INDEPENDENT_EVIDENCE": "独立来源证据",
    "CAUSAL_EVIDENCE": "因果证据", "BIOLOGICAL_PLAUSIBILITY": "生物学合理性",
    "NOVELTY": "新颖性", "CONTRADICTIONS_RISK": "矛盾与风险", "INFORMATION_GAP": "信息缺口",
    "STRONG": "强", "MODERATE": "中等", "WEAK": "弱", "ABSENT": "所选资料中未见",
    "MIXED": "混合", "UNKNOWN": "未知", "SUPPORT": "支持", "CONTRADICT": "反对",
    "NEUTRAL": "中性", "DIRECT": "直接", "INDIRECT": "间接", "CONTEXT_ONLY": "仅背景",
    "PERTURBATIONAL": "扰动研究", "OBSERVATIONAL": "观察研究", "ASSOCIATIONAL": "关联研究",
    "MECHANISTIC": "机制相关", "NON_MECHANISTIC": "非机制相关",
    "USER": "用户证据", "PUBLIC": "公开来源手工记录", "HUMAN": "研究者人工评审",
    "RULE_BASED": "规则引擎", "BLOCKING": "阻断性", "MATERIAL": "重要",
    "LIMITED": "有限", "UNASSESSED": "未评估", "PRESENT": "存在", "UNRESOLVED": "未解决",
    "CONTRADICTORY_EVIDENCE": "反证", "COMMON_ESSENTIAL_BASELINE_FITNESS": "共同必需与基础适应度",
    "NONSPECIFIC_PERTURBATION": "非特异性扰动", "TREATMENT_INDEPENDENT_DEPENDENCY": "处理无关依赖",
    "OPPOSITE_DIRECTION": "方向相反", "OBSERVATIONAL_CAUSAL_MISMATCH": "观察与扰动证据不一致",
    "WEAK_REPLICATION": "重复验证不足", "DISEASE_MODEL_MISMATCH": "疾病模型不匹配",
    "TREATMENT_PHENOTYPE_MISMATCH": "处理与表型不匹配", "CELL_COMPOSITION": "细胞组成",
    "DUPLICATED_NONINDEPENDENT_EVIDENCE": "重复或非独立证据", "INSUFFICIENT_COMPARATOR": "比较对照不足",
    "MISSING_DIRECT_CAUSAL_TEST": "缺少直接因果检验", "KNOWN": "已有研究",
    "PARTIALLY_ESTABLISHED": "部分已有研究", "POTENTIALLY_NOVEL": "可能新颖",
    "SCIENTIFICALLY_UNVERIFIED": "科学上未经验证", "SCIENTIFICALLY_UNVALIDATED": "科学上未经验证",
    "NOT_PERFORMED": "尚未实施", "CALLER_DECLARED": "调用者声明",
    "DETERMINISTIC_BASELINE": "确定性基线", "MANUAL_CODEX_DECISION_BRIDGE": "手工决策桥接",
    "COMPUTATIONAL_PUBLIC": "计算／公开资料", "WET_LAB": "湿实验",
    "COULD_STRENGTHEN": "可能加强", "COULD_WEAKEN": "可能削弱",
    "COULD_RESOLVE_CONTRADICTION": "可能解决矛盾",
    "STRATIFIED_REANALYSIS": "分层重分析", "REPLICATE_VALIDATION": "重复验证",
    "COMPARATOR_AWARE_ANALYSIS": "考虑对照的分析", "ALTERNATIVE_MODEL_CHECK": "替代模型核查",
    "PUBLIC_DATASET_VALIDATION": "公开数据集验证", "DEPENDENCY_CONFOUNDER_ANALYSIS": "依赖性混杂核查",
    "TREATMENT_SPECIFIC_ANALYSIS": "处理特异性分析", "CELL_TYPE_DECOMPOSITION": "细胞类型分解",
    "LITERATURE_SOURCE_RETRIEVAL": "文献来源检索", "GENETIC": "遗传扰动", "FUNCTIONAL": "功能干预",
    "LONGITUDINAL_RESPONSE": "纵向响应", "OBSERVATIONAL_ASSOCIATION": "观察关联",
    "EXPRESSION_CORRELATION": "表达相关", "T": "真", "F": "假", "U": "未知",
    "DECLARED_PASS": "声明通过", "DECLARED_FAIL": "声明失败", "CONFLICTING": "声明冲突", "MIXED_DECLARATIONS": "声明冲突",
    "SPECIFICITY_DECLARATIONS_CAPTURED_ONLY": "特异性声明仅冻结保留，未进入确定性上下文",
    "project_name": "项目", "organism": "物种", "disease": "疾病", "tissue": "组织",
    "phenotype": "表型", "drug_or_treatment": "药物／处理", "research_question": "研究问题",
    "modality": "模态", "independence_group": "独立组声明", "intervention_kind": "干预类型",
    "comparator_identified": "已确定比较对照", "outcome_relevant": "结局相关",
    "model_matches": "模型匹配", "treatment_phenotype_matches": "处理与表型匹配",
    "treatment_specificity_tested": "已检验处理特异性",
    "perturbation_specificity_tested": "已检验扰动特异性", "basis": "声明依据原文",
}

_CSS = """
:root{color-scheme:light;--ink:#163c31;--paper:#f8f5ed;--muted:#53675d;--line:#d5dcd1;--accent:#ad754b}
*{box-sizing:border-box}html{background:#e9ece5}body{margin:0;color:var(--ink);font:14px/1.7 'PingFang SC','Microsoft YaHei',system-ui,sans-serif}
.paper{max-width:1050px;margin:30px auto;padding:46px 52px;background:var(--paper);box-shadow:0 12px 50px #163c3112}
.masthead{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid var(--ink);padding-bottom:16px;gap:20px}
.brand{font-size:19px;font-weight:750;letter-spacing:.04em}.mark{display:inline-block;background:var(--ink);color:var(--paper);padding:3px 8px;margin-right:10px;font:700 13px/1.7 monospace}
.eyebrow,.muted{color:var(--muted)}.eyebrow{font-size:11px;letter-spacing:.14em}.hero{margin:30px 0 24px}.hero h1{font:600 32px/1.4 'Songti SC','Noto Serif CJK SC',serif;margin:7px 0 14px}
h2{font-size:19px;line-height:1.5;margin:0 0 16px}h3{font-size:15px;margin:0 0 10px}h4{font-size:13px;margin:14px 0 5px}
.section{border-top:1px solid var(--line);padding-top:24px;margin-top:28px}.section-head{display:flex;justify-content:space-between;gap:18px;align-items:baseline}
.section-no{font:12px monospace;color:var(--accent);margin-right:10px}.decision{border-left:4px solid var(--ink);padding:16px 20px;background:#edf1e8;margin:18px 0}
.decision strong{font-size:23px}.warning{border:1px solid #b68b65;background:#f4ecdf;padding:10px 14px;margin:14px 0;font-size:12px}
p{margin:8px 0}.prose{white-space:pre-wrap;overflow-wrap:anywhere}.caption{font-size:12px;color:var(--muted)}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.axis,.card{border:1px solid var(--line);padding:16px;min-width:0;background:#ffffff40}
.axis h3{display:flex;justify-content:space-between;gap:14px}.status{font-size:12px;font-weight:500;color:var(--muted)}.axis p{font-size:12px}
.metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));border:1px solid var(--line);margin:16px 0}
.metric{padding:12px;border-right:1px solid var(--line);min-width:0}.metric:last-child{border:0}.metric b{display:block;font-size:23px;font-weight:550;overflow-wrap:anywhere}.metric span{font-size:11px;color:var(--muted)}
dl{margin:8px 0}.kv{display:grid;grid-template-columns:140px minmax(0,1fr);gap:6px 16px}.kv dt{color:var(--muted);font-size:12px}.kv dd{margin:0;min-width:0;white-space:pre-wrap;overflow-wrap:anywhere}
code,.mono{font:11px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace;overflow-wrap:anywhere;white-space:pre-wrap}.enum-code{font-size:10px;color:var(--muted);margin-left:5px}
table{width:100%;border-collapse:collapse;font-size:12px;table-layout:fixed;margin:12px 0}th,td{text-align:left;vertical-align:top;border-bottom:1px solid var(--line);padding:8px;overflow-wrap:anywhere}th{background:#e8ede3;font-weight:600}thead{display:table-header-group}
.coverage th:first-child{width:30%}.references th:first-child{width:64px}.raw-cells th:first-child{width:44px}.raw-cells th:nth-child(2){width:28%}.raw{white-space:pre-wrap;font-family:ui-monospace,SFMono-Regular,Consolas,monospace}
.evidence{margin-top:20px;border-top:1px solid var(--line);padding-top:18px}.evidence-head{display:flex;justify-content:space-between;gap:16px}.pill{font-size:11px;border:1px solid var(--line);padding:1px 7px;display:inline-block;margin:2px 5px 2px 0}
.counter{border-left:3px solid var(--accent);padding-left:15px}.risk,.gap{border-bottom:1px solid var(--line);padding:13px 0}.risk p,.gap p{margin:5px 0}.refs{font-size:11px;color:var(--muted)}
pre{font:11px/1.65 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0;background:#edf0e7;padding:12px;border:1px solid var(--line)}
details{margin-top:12px}summary{font-size:12px;font-weight:600;cursor:pointer}footer{border-top:2px solid var(--ink);margin-top:30px;padding-top:12px;font-size:11px;color:var(--muted)}
@media(max-width:700px){.paper{margin:0;padding:24px 18px}.grid{grid-template-columns:1fr}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.kv{grid-template-columns:100px minmax(0,1fr)}.hero h1{font-size:26px}.masthead{align-items:flex-start}}
@page{size:A4;margin:16mm 14mm 18mm;@bottom-right{content:counter(page);font-size:9pt;color:#53675d}}
@media print{html,body{background:#fff}body{font-size:10pt;line-height:1.6}.paper{max-width:none;margin:0;padding:0;box-shadow:none;background:#fff}.hero h1{font-size:24pt}.section{margin-top:18pt;padding-top:16pt}.grid{gap:9pt}.axis,.card{padding:10pt}.metrics{grid-template-columns:repeat(5,minmax(0,1fr))}h1,h2,h3,h4,summary{break-after:avoid}.axis,.metric,.decision{break-inside:avoid}.evidence,.risk,.gap,pre,tr{break-inside:auto}p{orphans:3;widows:3}pre{font-size:8pt}details{display:block}details>*{display:block}thead{display:table-header-group}*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
""".strip()


def _text(value):
    if value is None:
        return "未提供（null）"
    if value is True:
        return "是（true）"
    if value is False:
        return "否（false）"
    if value == "":
        return "（空字符串）"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    return str(value)


def _e(value):
    return escape(_text(value), quote=True)


def _enum(value):
    label = _LABELS.get(value) if isinstance(value, str) else None
    if label:
        return escape(label) + '<code class="enum-code">' + _e(value) + '</code>'
    return _e(value)


def _p(value, cls="prose"):
    return f'<p class="{cls}">{_e(value)}</p>'


def _kv(pairs):
    return '<dl class="kv">' + ''.join(
        '<dt>' + escape(label) + '</dt><dd>' + _e(value) + '</dd>' for label, value in pairs) + '</dl>'


def _audit(title, value):
    # Compact JSON keeps the complete audit payload without tall whitespace-only
    # indentation. Raw string whitespace remains escaped inside JSON strings.
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False) if isinstance(value, (dict, list)) else value
    return '<details open><summary>' + escape(title) + '</summary><pre>' + _e(raw) + '</pre></details>'


class _References:
    """Display identical citations once, retaining exact quotes and offsets."""

    def __init__(self):
        self.entries = []
        self.keys = {}

    def cite(self, refs):
        if not refs:
            return _p("未提供来源字段引用", "refs")
        labels = []
        for ref in refs:
            key = json.dumps(ref, ensure_ascii=False, sort_keys=True, allow_nan=False)
            if key not in self.keys:
                label = f'R{len(self.entries) + 1:03d}'
                self.keys[key] = label
                self.entries.append((label, ref))
            labels.append(self.keys[key])
        return _ids("来源字段引用", labels)

    def render(self):
        body = '<table class="references"><thead><tr><th>引用编号</th><th>字段引用原文（含引句与偏移）</th></tr></thead><tbody>'
        for label, ref in self.entries:
            raw = json.dumps(ref, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            body += '<tr><td>' + label + '</td><td class="raw">' + _e(raw) + '</td></tr>'
        return body + '</tbody></table>'


def _section(number, title, body):
    return '<section class="section"><h2><span class="section-no">' + number + '</span>' + title + '</h2>' + body + '</section>'


def _ids(label, values):
    raw = json.dumps(values, ensure_ascii=False, allow_nan=False) if isinstance(values, (dict, list)) else values
    return '<p class="refs">' + escape(label) + '：<code>' + _e(raw) + '</code></p>'


def _axes(assessment):
    supplied = assessment.get("axes", [])
    ordered = [a for name in _AXES for a in supplied if a.get("axis") == name]
    ordered += [a for a in supplied if a.get("axis") not in _AXES]
    cards = []
    for name in _AXES:
        if not any(a.get("axis") == name for a in supplied):
            ordered.append({"axis": name})
    for axis in ordered:
        body = '<h3><span>' + _enum(axis.get("axis")) + '</span><span class="status">' + _enum(axis.get("status")) + '</span></h3>'
        body += _p(axis.get("reasoning"))
        for key, label in (("supporting_interpretation_ids", "支持评审"),
                           ("contradictory_interpretation_ids", "反对评审"),
                           ("missing_information", "缺失信息原文"), ("unresolved_risks", "未解决风险 ID")):
            body += _ids(label, axis.get(key))
        cards.append('<article class="axis">' + body + '</article>')
    return '<div class="grid">' + ''.join(cards) + '</div>'


def _risks(assessment, references):
    risks = []
    for finding in assessment.get("red_team_findings", []):
        title = '<h3>' + _enum(finding.get("category")) + '</h3>'
        state = '<p>' + _enum(finding.get("severity")) + ' · ' + _enum(finding.get("assessment")) + '</p>'
        risks.append('<article class="risk">' + title + state + _p(finding.get("explanation"))
            + _p('风险 ID：' + _text(finding.get("finding_id")) + ' · 尚未解决：' + _text(finding.get("unresolved")), "refs")
            + _p('解决问题原文：' + _text(finding.get("resolution_question")), "refs")
            + _ids("评审 ID", finding.get("interpretation_ids")) + _ids("证据 ID", finding.get("evidence_ids"))
            + references.cite(finding.get("source_references")) + '</article>')
    return ''.join(risks) or _p("未提供风险记录")


def _gaps(assessment):
    parts = []
    for gap in assessment.get("information_gaps", []):
        parts.append('<article class="gap"><h3>' + _e(gap.get("gap_id")) + '</h3>'
            + _p(gap.get("missing_question")) + _p(gap.get("why_it_matters"))
            + '<p>' + _enum(gap.get("priority")) + ' · ' + _enum(gap.get("route"))
            + ' · ' + _enum(gap.get("expected_decision_impact")) + '</p>'
            + _kv((("所需证据类型", gap.get("evidence_type_needed")), ("可执行", gap.get("actionable")),
                   ("主要分析类型", gap.get("primary_analysis_kind"))))
            + _ids("评审 ID", gap.get("interpretation_ids")) + '</article>')
    return ''.join(parts) or _p("未提供信息缺口记录")


def _next(assessment):
    nxt = assessment.get("most_decision_changing_next_analysis")
    body = ''
    if nxt:
        body += '<h3>' + _enum(nxt.get("kind")) + '</h3>' + _p(nxt.get("action"))
        body += '<h4>选择理由原文</h4>' + _p(nxt.get("selection_reason"))
        body += _ids("缺口 ID", nxt.get("gap_ids")) + _ids("评审 ID", nxt.get("interpretation_ids"))
    else:
        body += _p("未提供下一步分析")
    if assessment.get("stopping_reason") is not None:
        body += '<h3>停止理由原文</h3>' + _p(assessment["stopping_reason"])
    trace = assessment.get("trace")
    if trace is not None:
        body += _audit("决策门槛与选择轨迹原文", trace)
    return body


def _coverage(coverage):
    fields = (("available_rows", "可用行数"), ("selected_rows", "选入行数"),
              ("excluded_rows", "未选入行数"), ("qc_flagged_rows", "QC 失败标记行数"),
              ("selected_qc_flagged_rows", "选入且带 QC 失败标记"))
    body = '<p class="caption">覆盖与 QC 按冻结记录原样展示。</p><div class="metrics">'
    body += ''.join('<div class="metric"><b>' + _e(coverage.get(key)) + '</b><span>' + label + '</span></div>' for key, label in fields)
    body += '</div>' + _kv((("数据修订号", coverage.get("revision")), ("演示数据", coverage.get("demo"))))
    columns = (("name", "数据集"), ("observed", "观测"), ("matches", "真 T"),
               ("nonmatches", "假 F"), ("unknowns", "未知 U"), ("failed", "QC 失败标记"), ("repeated", "重复"))
    body += '<table class="coverage"><thead><tr>' + ''.join('<th>' + label + '</th>' for _, label in columns) + '</tr></thead><tbody>'
    for dataset in coverage.get("datasets", []):
        body += '<tr>' + ''.join('<td>' + _e(dataset.get(key)) + '</td>' for key, _ in columns) + '</tr>'
    body += '</tbody></table>'
    body += _audit("覆盖记录与目标标识原文", coverage)
    return body


class _Sources:
    """Deduplicate identical display payloads, without inferring independence."""

    def __init__(self):
        self.entries = []
        self.keys = {}

    def use(self, dataset):
        key = json.dumps(dataset, ensure_ascii=False, sort_keys=True, allow_nan=False)
        if key not in self.keys:
            label = f'D{len(self.entries) + 1:02d}'
            self.keys[key] = label
            self.entries.append((label, dataset))
        return self.keys[key]

    def render(self):
        body = _p("相同内容的 dataset 元数据合并展示；展示编号不代表独立来源。", "caption")
        for label, dataset in self.entries:
            body += '<article class="evidence"><h3>' + label + ' · ' + _e(dataset.get("name")) + '</h3>'
            body += _audit("dataset 完整原文（含列名、声明、来源哈希）", dataset) + '</article>'
        return body


def _trace(trace, sources):
    if not isinstance(trace, dict):
        return _audit("trace 原文", trace)
    dataset, observation = trace.get("dataset"), trace.get("observation")
    if not isinstance(dataset, dict) or not isinstance(observation, dict):
        return _audit("trace 完整原文", trace)
    label = sources.use(dataset)
    body = _kv((("trace.dataset 展示编号", label), ("数据集名称", dataset.get("name")),
                ("运行 ID", dataset.get("run_id")), ("来源 SHA-256", dataset.get("sha256"))))
    body += '<h4>原始单元格</h4>'
    cells, columns = observation.get("cells"), dataset.get("columns", [])
    rest = dict(observation)
    if isinstance(cells, list):
        names = columns if isinstance(columns, list) else []
        body += '<table class="raw-cells"><thead><tr><th>列序</th><th>原始列名</th><th>原始单元格文本</th></tr></thead><tbody>'
        for index in range(max(len(cells), len(names))):
            name = _e(names[index]) if index < len(names) else '未提供列名'
            value = _e(cells[index]) if index < len(cells) else '未提供单元格'
            body += '<tr><td>' + str(index + 1) + '</td><td class="raw">' + name + '</td><td class="raw">' + value + '</td></tr>'
        body += '</tbody></table>'
        rest.pop("cells")
    else:
        body += _p("未提供 cells 数组；原始值见下方 observation。", "caption")
    body += _kv((("QC 失败标记（qc_failed）", observation.get("qc_failed")),))
    body += '<p>行判定：' + _enum(observation.get("truth")) + ' · 数值判定：' + _enum(observation.get("numeric_truth")) + ' · 类别判定：' + _enum(observation.get("category_truth")) + '</p>'
    body += _audit("observation 原文（单元格数组已逐列列于上方，其余字段完整保留）", rest)
    extra = {k: v for k, v in trace.items() if k not in ("dataset", "observation")}
    if extra:
        body += _audit("trace 其他字段原文", extra)
    return body


def _interpretation(entry, item, references):
    saved, run = entry.get("interpretation", {}), entry.get("run", {})
    body = '<h4>已保存人工解读</h4><p>'
    for key in ("support", "directness", "design_type", "mechanistic_relevance"):
        body += '<span class="pill">' + _enum(saved.get(key)) + '</span>'
    body += '</p>' + _p(saved.get("rationale"))
    body += _kv((("评审者（调用者声明）", run.get("reviewer_id")), ("评审提供者", run.get("provider_type")),
                 ("证据 ID", saved.get("evidence_id")), ("假设 ID", saved.get("hypothesis_id")),
                 ("解读 ID", saved.get("interpretation_id")), ("评审运行 ID", saved.get("run_id")),
                 ("评审运行状态", run.get("status")), ("解读时间", saved.get("created_at")),
                 ("运行开始", run.get("started_at")), ("运行完成", run.get("completed_at")),
                 ("评审输入 SHA-256", run.get("input_snapshot_hash"))))
    body += references.cite(saved.get("rationale_references"))
    review = item.get("review", {})
    if any(review.get(key) != saved.get(key) for key in review):
        body += _audit("录入评审原文（与保存解读不同）", review)
    metadata = {k: v for k, v in run.items() if k != "input_snapshot"}
    body += _audit("评审运行元数据（完整输入快照另存于本地 JSON）", metadata)
    request = entry.get("request", {})
    for record in request.get("source_metadata", {}).get("records", []):
        known_item = record.get("record_type") == "WorkbenchItem" and record.get("fields") == item
        known_trace = record.get("record_type") == "WorkbenchTrace" and record.get("fields") == item.get("trace")
        if known_item or known_trace:
            body += _kv((("冻结来源记录类型", record.get("record_type")), ("冻结来源记录 ID", record.get("record_id")),
                         ("冻结来源证据 ID", record.get("evidence_id"))))
        else:
            body += _audit("其他冻结来源记录原文", record)
    evidence = request.get("evidence_record")
    if evidence is not None:
        body += _audit("标准化 EvidenceRecord 原文", evidence)
    return body


def _evidence(content, sources, references):
    entries = content.get("interpretations", [])
    used = set()
    pieces = []
    for index, item in enumerate(content.get("case", {}).get("items", []), 1):
        related = [(i, entry) for i, entry in enumerate(entries)
                   if entry.get("item_id", entry.get("evidence_id")) == item.get("id")]
        is_counter = item.get("review", {}).get("support") == "CONTRADICT" or any(
            entry.get("interpretation", {}).get("support") == "CONTRADICT" for _, entry in related)
        body = '<article class="evidence' + (' counter' if is_counter else '') + '"><div class="evidence-head"><h3>'
        body += f'E{index:02d} · ' + _e(item.get("id")) + '</h3><span>' + _enum(item.get("scope")) + '</span></div>'
        body += _kv((("来源类型", item.get("source_type")), ("来源名称", item.get("source_name")),
                     ("来源标识", item.get("source_identifier")), ("来源录入／检索时间", item.get("retrieved_at"))))
        body += '<h4>证据摘要原文</h4>' + _p(item.get("summary"))
        body += '<h4>人工上下文声明</h4>' + _kv(tuple((_LABELS.get(k, k), v) for k, v in item.get("context", {}).items()))
        if not related:
            body += _p("未提供对应的已保存解读") + _audit("录入评审原文", item.get("review"))
        for i, entry in related:
            used.add(i)
            body += _interpretation(entry, item, references)
        body += '<h4>逐行出处与原始数据</h4>' + _trace(item.get("trace"), sources)
        extra = {k: v for k, v in item.items() if k not in (
            "id", "scope", "source_type", "source_name", "source_identifier", "retrieved_at", "summary", "context", "review", "trace")}
        if extra:
            body += _audit("证据其他字段原文", extra)
        pieces.append(body + '</article>')
    for index, entry in enumerate(entries):
        if index not in used:
            pieces.append('<article class="evidence"><h3>未关联到 case.items 的保存解读原文</h3>'
                + _kv((("条目标识", entry.get("item_id")), ("解读 ID", entry.get("interpretation_id"))))
                + _interpretation(entry, {}, references) + '</article>')
    return ''.join(pieces) or _p("未提供证据条目")


def _json_input(record):
    def check(value):
        if value is None or type(value) in (str, int, bool):
            return
        if type(value) is float and math.isfinite(value):
            return
        if type(value) is dict and all(type(key) is str for key in value):
            for child in value.values():
                check(child)
            return
        if type(value) is list:
            for child in value:
                check(child)
            return
        raise ValueError("INVALID_REPORT_RECORD")
    if type(record) is not dict:
        raise ValueError("INVALID_REPORT_RECORD")
    check(record)
    # Detach from the caller, validate Unicode, never mutate the stored record.
    payload = json.dumps(record, ensure_ascii=False, allow_nan=False)
    payload.encode("utf-8")
    return json.loads(payload)


def _render(record):
    record = _json_input(record)
    content = record["content"]
    case, report = content["case"], content["report"]
    assessment = report["assessment"]
    coverage = content.get("coverage", {})
    title = str(case.get("gene", "未提供目标")) + " · 科研决策报告"
    status = assessment.get("decision")
    provider = content.get("decision_input", {}).get("provider", {})
    references = _References()
    body = '<main class="paper"><header class="masthead"><div class="brand"><span class="mark">GD</span>GeneDecision</div><div class="eyebrow">本地研究者审阅 · 冻结报告</div></header>'
    body += '<section class="hero"><div class="eyebrow">RESEARCH REVIEW / ' + _e(record.get("created")) + '</div><h1>' + escape(title) + '</h1>'
    if coverage.get("demo") is True:
        body += '<p class="warning">演示报告 · 虚构数据</p>'
    body += '<div class="decision"><strong>' + _enum(status) + '</strong>' + _p(assessment.get("reasoning")) + '</div>'
    body += '<dl class="kv">' + ''.join('<dt>' + label + '</dt><dd>' + _enum(value) + '</dd>'
        for label, value in (("科学状态", content.get("scientific_status")), ("科学验证", content.get("scientific_validation")),
            ("引擎验证标记", assessment.get("scientific_validation")), ("评审者归属", content.get("reviewer_attribution")))) + '</dl>'
    for warning in content.get("warnings", []):
        body += '<p class="warning">' + _enum(warning) + '</p>'
    body += '</section>'
    project = case.get("project", {})
    hypothesis = '<h3>确认假设原文</h3>' + _p(case.get("hypothesis"))
    hypothesis += _kv((("研究者确认", case.get("confirmed")), ("评审者标识", case.get("reviewer_id"))))
    hypothesis += _kv(tuple((_LABELS.get(k, k), v) for k, v in project.items()))
    hypothesis += _audit("冻结假设标识与确认时间", content.get("hypothesis"))
    body += _section("01", "研究问题与假设", hypothesis)
    body += _section("02", "纳入范围与 QC", _coverage(coverage))
    body += _section("03", "七轴证据审阅", _axes(assessment))
    novelty = assessment.get("novelty", {})
    body += _section("04", "新颖性与不确定性", '<h3>' + _enum(novelty.get("status")) + '</h3>'
                     + _p(novelty.get("reasoning")) + references.cite(novelty.get("search_provenance")))
    body += _section("05", "全部风险与反证", _risks(assessment, references))
    body += _section("06", "信息缺口", _gaps(assessment))
    body += _section("07", "下一步与停止理由", _next(assessment))
    sources = _Sources()
    body += _section("08", "逐条证据与人工解读", _evidence(content, sources, references))
    if sources.entries:
        body += _section("09", "来源快照目录", sources.render())
    run = content.get("decision_run", {})
    metadata = _kv((("本地记录 ID", record.get("id")), ("记录 SHA-256", record.get("sha256")),
        ("记录保存时间", record.get("created")), ("引擎报告 ID", report.get("report_id")),
        ("决策运行 ID", report.get("run_id")), ("报告生成时间", report.get("created_at")),
        ("假设 ID", report.get("hypothesis_id")), ("决策输入 SHA-256", report.get("input_snapshot_hash")),
        ("运行输入 SHA-256", run.get("input_snapshot_hash")), ("决策开始", run.get("started_at")),
        ("决策完成", run.get("completed_at")), ("决策运行状态", run.get("status")),
        ("输入序列化版本", run.get("snapshot_serialization_version")),
        ("输入哈希算法", run.get("snapshot_hash_algorithm")), ("HTML 渲染版本", VERSION)))
    metadata += _ids("选定解读 ID", report.get("selected_interpretation_ids"))
    metadata += _audit("版本与决策提供者", {"schema_version": content.get("schema_version"),
        "report_schema": report.get("schema_version"), "versions": content.get("versions"), "provider": provider,
        "decision_schema": content.get("decision_input", {}).get("schema_version"),
        "rubric_version": content.get("decision_input", {}).get("rubric_version"),
        "synthesis_label": assessment.get("synthesis_label")})
    metadata += _audit("兼容性与边界说明原文", content.get("compatibility_notes"))
    metadata += '<h3>来源字段引用目录</h3>' + references.render()
    body += _section("10", "版本与冻结标识", metadata)
    body += '<footer>本地科研记录 · 原文与数值保持输入文本 · 完整冻结输入快照保存在对应本地 JSON 记录中</footer></main>'
    style_hash = base64.b64encode(hashlib.sha256(_CSS.encode()).digest()).decode("ascii")
    policy = "default-src 'none'; script-src 'none'; style-src 'sha256-" + style_hash + "'; "
    policy += "connect-src 'none'; img-src 'none'; font-src 'none'; media-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'"
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">' \
        + '<meta http-equiv="Content-Security-Policy" content="' + escape(policy, quote=True) + '">' \
        + '<meta name="viewport" content="width=device-width,initial-scale=1">' \
        + '<meta name="referrer" content="no-referrer">' \
        + '<meta name="format-detection" content="telephone=no,date=no,address=no,email=no,url=no">' \
        + '<title>' + escape(title) + '</title><style>' + _CSS + '</style></head><body>' + body + '</body></html>'


def render_report(record: dict) -> str:
    """Render a stored report as standalone HTML; never open files or network.

    Malformed records raise a fixed, data-free ValueError with no exception
    chain. No scientific status, counts, original prose or judgments are derived.
    """
    try:
        return _render(record)
    except Exception:
        pass
    raise ValueError("INVALID_REPORT_RECORD")
