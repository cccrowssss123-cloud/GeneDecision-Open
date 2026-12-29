"""Concise Chinese reading view for the fixed deterministic baseline.

Translate the chosen rule and gap only. The original assessment, every source
and the exact engine text remain in the accompanying full report and JSON.
"""
from __future__ import annotations

import base64
import hashlib
from html import escape

from .report import _LABELS, _e, _json_input

_GATE = {
    "DIRECT_CONTRADICTION_DOMINATES":
        "所选资料中存在与目标情境匹配、有对照的直接干预反证。当前没有同样切题的直接支持，也未发现可通过现有分析解决的关键冲突。按本版规则，继续投入的优先级较低。",
    "GROUNDED_SUPPORT_WITHOUT_DECISION_CHANGING_GAP":
        "本次评审记录了与目标情境匹配的直接干预支持，并有不同来源或互补测量的印证。当前选定的证据中未发现会改变判断的重要缺口或阻断性反证。",
    "RESOLVE_MATERIAL_GAP_OR_CONFLICT":
        "选定的证据仍有关键缺口或相互冲突。先补充下列分析，结果可能改变当前判断。",
}

_GAPS = {
    "GAP_conflicting_direction": "核对对照与队列定义。在一致的处理条件和模型分层下，重新比较方向相反的结果。",
    "GAP_comparator": "回查原始对照定义，重建处理组与对照组的比较，单独评审与目标匹配的结局。",
    "GAP_outcome": "回查表型定义，区分目标结局与替代读数，再按目标结局复核结果。",
    "GAP_model": "核对模型与队列注释，检查在疾病背景匹配的独立资料中是否能观察到相同方向。",
    "GAP_treatment": "核对处理注释，分层比较处理与未处理样本，检查是否对应目标处理下的表型。",
    "GAP_insufficient_comparator": "回查对照定义，按已声明的目标比较重新分析。",
    "GAP_common_essential_baseline_fitness": "核对同版本的普遍必需性注释，对照基础适应度与目标背景中的依赖性。",
    "GAP_nonspecific_perturbation": "回查干预对照与其他独立干预资料，检查非特异性适应度变化能否解释观察结果。",
    "GAP_treatment_independent_dependency": "按处理或对照条件分层，区分处理特异性与基线依赖性。",
    "GAP_cell_composition": "按已有细胞注释区分组成变化与细胞内表达变化，再核对结果。",
    "GAP_independent_validation": "寻找与目标情境匹配的独立资料，核实数据来源，并对照目标表型方向。",
    "GAP_direct_test": "核对原始文献和可用功能数据，寻找针对已确认假设的直接对照结果，单独记录评审。",
    "GAP_target_evidence": "检查与目标基因、研究背景和表型匹配的公开队列是否有合适的对照。",
    "GAP_search_coverage": "记录文献检索范围和资料可用性。没有检索结果不能证明新颖性。",
    "GAP_mechanistic_context": "回查原始机制研究，区分可解释的机制背景与直接因果证据。",
    "GAP_blocking_review": "回查关键风险对应的来源定义，比较匹配的分层与对照，并记录解决依据。",
}


def guidance(assessment):
    """Read-only translations of baseline v1 labels, never a new assessment."""
    gate = (assessment.get("trace") or {}).get("gate")
    nxt = assessment.get("most_decision_changing_next_analysis") or {}
    gaps = assessment.get("information_gaps") or []
    return dict(
        reason=_GATE.get(gate, assessment.get("reasoning")),
        action=next((_GAPS[k] for k in nxt.get("gap_ids", []) if k in _GAPS), nxt.get("action")),
        gaps={g["gap_id"]: _GAPS[g["gap_id"]] for g in gaps if g.get("gap_id") in _GAPS},
    )


_CSS = """
:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f2f5f5;color:#173637;
font:14px/1.65 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
main{max-width:850px;margin:28px auto;padding:38px 44px;background:white}header,footer{display:flex;
justify-content:space-between;gap:15px;flex-wrap:wrap;font-size:12px;color:#4a6c69}header{border-bottom:2px solid #126957;padding-bottom:14px}
h1{font-size:26px;margin:20px 0 4px}h2{font-size:15px;margin:19px 0 6px}p{margin:5px 0;white-space:pre-wrap}
aside{padding:13px 18px;margin:15px 0;background:#eaf5f1;border-left:4px solid #107560}aside strong{font-size:18px}
.warn{color:#835219;background:#fff4e2;padding:9px 12px;font-size:13px}.line{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.line span{background:#f3f6f6;padding:6px 10px;font-size:13px}table{width:100%;border-collapse:collapse;table-layout:fixed;
font-size:13px}th,td{vertical-align:top;text-align:left;border-bottom:1px solid #dce5e3;padding:7px 6px;white-space:pre-wrap}
th{color:#41645e;font-weight:500}th:first-child{width:32%}th:nth-child(2){width:17%}footer{border-top:1px solid #afc3be;margin-top:22px;
padding-top:10px}small{color:#5b7571}code{font:10px monospace}
@media(max-width:600px){main{padding:20px;margin:0}.line{grid-template-columns:1fr 1fr}h1{font-size:22px}}
@page{size:A4;margin:14mm 16mm;@bottom-right{content:counter(page);font-size:9pt}}
@media print{body{background:white;font-size:10pt}main{padding:0;margin:0;max-width:none}h1{font-size:18pt}h2{margin-top:10pt;font-size:11pt;break-after:avoid}
aside{margin:9pt 0}th,td,.line span,.warn{font-size:9pt}tr,aside{break-inside:avoid}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
""".strip()


def _render(record):
    data = record["content"]
    case, scope = data["case"], data["coverage"]
    assessment = data["report"]["assessment"]
    guide = guidance(assessment)
    items = case["items"]
    label = lambda key: _e(_LABELS.get(key, key))
    risks = [f for f in assessment["red_team_findings"] if f["unresolved"] and
             f["assessment"] in ("PRESENT", "UNRESOLVED") and f["severity"] in ("MATERIAL", "BLOCKING")]
    style = base64.b64encode(hashlib.sha256(_CSS.encode()).digest()).decode("ascii")
    policy = ("default-src 'none'; style-src 'sha256-" + style + "'; base-uri 'none'; form-action 'none'")
    heading = _e(case["gene"]) + " · 决策摘要"
    body = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
            '<meta http-equiv="Content-Security-Policy" content="' + escape(policy, quote=True) + '">',
            '<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1">',
            '<meta name="format-detection" content="telephone=no,date=no,address=no,email=no,url=no">',
            '<title>' + heading + '</title><style>' + _CSS + '</style></head><body><main>',
            '<header><b>GeneDecision · ' + ('虚构示例' if scope.get("demo") else '本地研究记录') +
            '</b><span>' + _e(record["created"]) + '</span></header>',
            '<h1>' + heading + '</h1><small>' + _e(case["project"]["project_name"]) +
            ' · 评审人 ' + _e(case["reviewer_id"]) + ' · ' + _e(scope["target"]["namespace"]) +
            ' · ' + _e(scope["target"]["taxon"]) + '</small>',
            '<h2>已确认的假设</h2><p>' + _e(case["hypothesis"]) + '</p>',
            '<aside><strong>' + label(assessment["decision"]) + '</strong><p>' + _e(guide["reason"]) + '</p>']
    if guide["action"]:
        body.append('<p><b>下一步</b>　' + _e(guide["action"]) + '</p>')
    body.append('</aside><p class="warn">研究优先级仅基于所选人工评审，未经科学验证。来源独立性和资料完整性仍需核实。</p>')
    body.append('<h2>证据范围</h2><p>纳入 ' + str(len(items)) + ' 条证据，其中关联结果行 ' +
                _e(scope["selected_rows"]) + ' / ' + _e(scope["available_rows"]) + ' 行，未纳入 ' +
                _e(scope["excluded_rows"]) + ' 行。纳入的 QC 失败行 ' + _e(scope["selected_qc_flagged_rows"]) +
                ' / ' + _e(scope["qc_flagged_rows"]) + ' 行。</p>')
    if "SPECIFICITY_DECLARATIONS_CAPTURED_ONLY" in data.get("warnings", []):
        body.append('<p class="warn">特异性声明仅保存在证据快照中，未用于本版规则计算。</p>')
    if scope.get("selection_note"):
        body.append('<p>' + _e(scope["selection_note"]) + '</p>')
    if risks:
        body.append('<p class="warn">尚未解决的重要风险　' +
                    '、'.join(dict.fromkeys(label(f["category"]) for f in risks)) + '</p>')
    body.append('<h2>七项判断</h2><div class="line">')
    for axis in assessment["axes"]:
        body.append('<span>' + label(axis["axis"]) + ' · <b>' + label(axis["status"]) + '</b></span>')
    body.append('</div><h2>逐条判断</h2><table><thead><tr><th>来源与定位</th><th>方向</th><th>人工判断依据</th></tr></thead><tbody>')
    for index, item in enumerate(items, 1):
        trace = item["trace"]
        if item["source_type"] == "LOCAL_RESULT_ROW":
            row = trace["observation"]
            origin = (_e(trace["dataset"]["name"]) + ' · 记录 ' + _e(row["locator"]["logical_record"]) +
                      (' · QC 失败' if row["qc_failed"] else ''))
        else:
            origin = _e(item["source_name"]) + ' · ' + _e(item["source_identifier"])
            if trace.get("locator"):
                origin += ' · ' + _e(trace["locator"])
        body.append(f'<tr><td>E{index:02d} · ' + origin + '</td><td>' + label(item["review"]["support"]) +
                    '</td><td>' + _e(item["review"]["rationale"]) + '</td></tr>')
    body.append('</tbody></table><footer><span>完整风险、原始数据与引用见同目录 report.html 和 report.json。</span>'
                '<code>SCIENTIFICALLY_UNVERIFIED · NOT_PERFORMED</code>'
                '<code>SHA-256 ' + _e(record["sha256"]) + '</code></footer></main></body></html>')
    return "".join(body)


def render_brief(record):
    try:
        return _render(_json_input(record))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    raise ValueError("INVALID_REPORT_RECORD")
