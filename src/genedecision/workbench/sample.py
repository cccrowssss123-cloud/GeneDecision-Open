"""A reproducible, entirely fictional tutorial. Never stage a user's data as a demo."""
from __future__ import annotations

from . import store
from .discovery import Plan, discover
from .review import Confirmation, Project, assess
from .validation import checksum, digest

SPECIES = "Synthetic model"
NAMESPACE = "DEMO-ID"
PROJECT = Project(
    project_name="候选探索练习", organism=SPECIES, disease="虚构场景", tissue="模型 A",
    phenotype="读数 Y", drug_or_treatment="条件 X",
    research_question="在虚构条件 X 中，哪些标识符值得进一步审阅？",
)
OPTIONS = dict(format="CSV", encoding="utf-8-sig", confirm_header=False)


def examples():
    # The comparisons are arbitrary software fixtures. Not recommended cutoffs.
    rows = ["feature,change,adjusted,qc,batch"]
    for i in range(1, 33):
        value = "NA" if i in (9, 28) else f"{(41 * i % 170 + 38) / 100:.2f}"
        adjusted = f"{(21 * i % 100 + 5) / 1000:.3f}"
        qc = "fail" if i in (6, 11, 19) else "pass"
        rows.append(f"SYN-{i:03},{value},{adjusted},{qc},A")
    rows.extend(["SYN-001,-0.10,0.065,pass,B", "SYN-002,0.980,NA,fail,B",
                 "SYN-003,1.24,0.046,pass,B", ",1.440,0.021,pass,B"])
    yield ("\n".join(rows) + "\n").encode(), Plan(
        name="筛选结果 · 模型 A", kind="CRISPR（合成）", study="演示研究 A",
        contrast="示例 X 与对照的虚构比较", unit="合成批次", universe="仅用于演示的数据行",
        gene_column="feature", gene_definition="示例中的稳定标识符", namespace=NAMESPACE,
        taxon=SPECIES, identity="EXACT",
        measures=[dict(column="change", definition="虚构读数的变化", role="EFFECT", missing=["NA"]),
                  dict(column="adjusted", definition="虚构的校正值", role="ADJUSTED_P_VALUE", missing=["NA"])],
        predicates=[dict(column="change", operator="GE", threshold="0.70"),
                    dict(column="adjusted", operator="LT", threshold="0.080")],
        numeric_mode="ALL", quality=[dict(column="qc", pass_token="pass", fail_token="fail")],
    )
    rows = ["probe,signal,group"]
    mapping = []
    for n in (1, 2, 4, 5, 6, 8, 9, 10, 13, 15, 18, 20, 25, 31, 33, 34, 35, 36):
        value = "NA" if n == 5 else f"{(29 * n % 140 + 55) / 100:.3f}"
        rows.append(f"PROBE-{n},{value},B")
        mapping.append(f"PROBE-{n}\tSYN-{n:03}")
    rows.extend(["PROBE-X,1.1,B", "PROBE-Y,1.8,B"])
    mapping.extend(["PROBE-X\tSYN-001", "PROBE-X\tSYN-002"])
    yield ("\n".join(rows) + "\n").encode(), Plan(
        name="表达结果 · 模型 B", kind="RNA-seq（合成）", study="演示研究 B",
        contrast="虚构信号", unit="合成样本", gene_column="probe", gene_definition="虚构探针",
        namespace="DEMO-PROBE", taxon=SPECIES, identity="TABLE", mapping_text="\n".join(mapping),
        mapping_source="演示映射 1", target_namespace=NAMESPACE,
        measures=[dict(column="signal", definition="合成信号读数", missing=["NA"])],
        predicates=[dict(column="signal", operator="GT", threshold="0.80")],
        category=dict(kind="LIST", label="演示类别", definition="仅用于检查成员关系的虚构列表",
                      source="本地合成列表", release="demo-1",
                      members="\n".join(f"SYN-{n:03}" for n in range(1, 36) if n % 4)),
        combine="ALL",
    )


def _practice(db, project, n, direction):
    gene = f"SYN-{n:03}"
    key = checksum(dict(identifier=gene, namespace=NAMESPACE, taxon=SPECIES))
    selected = store.observations(db, project, target=key, status="T")["items"][0]
    declared = direction != "UNKNOWN"
    context = {
        "basis": "本条与所有数据均为虚构，用于软件分支测试。",
        "modality": "演示方式 A", "independence_group": "DEMO-A",
        "intervention_kind": "GENETIC", "comparator_identified": True,
        "outcome_relevant": True, "model_matches": True, "treatment_phenotype_matches": True,
    } if declared else {}
    review = dict(
        support=direction, directness="DIRECT" if declared else "UNKNOWN",
        design_type="PERTURBATIONAL" if declared else "UNKNOWN",
        mechanistic_relevance="MECHANISTIC" if declared else "UNKNOWN",
        rationale={"UNKNOWN": "仅有一条演示读数，无法判定与假设的关系。",
                   "CONTRADICT": "在本虚构场景中，示例评审人明确将这条比较标为反证。",
                   "SUPPORT": "在本虚构场景中，示例评审人明确将这条比较标为支持。"}[direction],
    )
    items = [dict(kind="ROW", id=selected["id"], review=review, context=context)]
    if direction == "SUPPORT":
        items.append(dict(
            kind="PUBLIC", id=store.identifier(), source_name="虚构资料库",
            source_identifier="DEMO-REFERENCE-01", locator="虚构条目 · 图 A",
            retrieved_at="2026-01-01T00:00:00+00:00", summary="用于演示的第二项虚构观察。",
            review={**review, "rationale": "示例评审人将此虚构条目标为支持。"},
            context={**context, "independence_group": "DEMO-B", "modality": "演示方式 B"},
        ))
    text = f"演示假设 · {gene} 在虚构条件 X 下与读数 Y 的变化相关。"
    return assess(db, Confirmation(
        project=project, target=key, revision=2, version=0,
        content=dict(hypothesis=text, reviewer_id="合成示例评审人", items=items,
                     selection_note="选择部分演示行以展示三种不同的评审结果。全部为合成数据。"),
        confirmed=True, confirmed_hypothesis=text, scope_confirmed=True,
    ))


def ensure_example(db):
    prior = db.execute("SELECT id FROM projects WHERE demo=1").fetchone()
    if prior:
        return prior["id"]
    project = store.create(db, PROJECT.model_dump(), demo=True)
    for raw, plan in examples():
        run = discover(raw, OPTIONS, plan, digest(raw))
        store.append_run(db, project, run, raw, OPTIONS, plan)
    for n, direction in ((1, "UNKNOWN"), (2, "SUPPORT"), (3, "CONTRADICT")):
        _practice(db, project, n, direction)
    return project
