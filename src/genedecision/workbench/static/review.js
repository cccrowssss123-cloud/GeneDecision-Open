(function review(){
  "use strict";

  const {h,$,$$,set,icon,num,date,api,ui,GDProblem,on,submit,toast,busy,modal,close,options,btn,link,
    primary,iconbtn,badge,truth,decision,decisionText,empty,raw,nav,pager,errorBox,jsonView,labels,readForm,byDataset,project,guarded}=GD;
  const support=[["UNKNOWN","未知"],["SUPPORT","支持"],["CONTRADICT","反证"],["NEUTRAL","中性"]];
  const directness=[["UNKNOWN","未知"],["DIRECT","直接"],["INDIRECT","间接"],["CONTEXT_ONLY","仅背景"]];
  const design=[["UNKNOWN","未知"],["PERTURBATIONAL","干预性"],["OBSERVATIONAL","观察性"],["ASSOCIATIONAL","关联性"]];
  const mechanism=[["UNKNOWN","未知"],["MECHANISTIC","涉及机制"],["NON_MECHANISTIC","不涉及机制"]];
  const intervention=[["GENETIC","遗传干预"],["FUNCTIONAL","功能干预"],["LONGITUDINAL_RESPONSE","纵向响应"],
    ["OBSERVATIONAL_ASSOCIATION","观察关联"],["EXPRESSION_CORRELATION","表达相关"]];
  const facts=[["comparator_identified","已明确对照"],["outcome_relevant","结局相关"],
    ["model_matches","研究模型匹配"],["treatment_phenotype_matches","处理与表型匹配"]];
  const assessments=[["support","判断方向",support],["directness","直接性",directness],["design_type","研究设计",design],["mechanistic_relevance","机制相关性",mechanism]];
  const label=(pairs,value)=>pairs.find(p=>p[0]===value)?.[1]||"未知";
  const needs=(value,code)=>{if(!value)throw new GDProblem(code);};
  const kindLabel={ROW:"结果行",NOTE:"本地资料",PUBLIC:"公开资料摘录"};
  const rs=()=>ui.reviewState;
  const getId=()=>[...crypto.getRandomValues(new Uint8Array(16))].map(b=>b.toString(16).padStart(2,"0")).join("");
  const isDemo=()=>ui.overview.demo;
  const reviewBlank=()=>({support:"UNKNOWN",directness:"UNKNOWN",design_type:"UNKNOWN",mechanistic_relevance:"UNKNOWN",rationale:""});
  const summarizeStats=stats=>stats.reduce((a,r)=>({observed:a.observed+r.observed,failed:a.failed+r.failed,unknowns:a.unknowns+r.unknowns}),{observed:0,failed:0,unknowns:0});
  const pad=n=>String(n).padStart(2,"0");
  function localDate(value){
    if(!value)return "";
    const d=new Date(value);
    if(!Number.isFinite(d.getTime()))return "";
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
  on("evidence",id=>GD.go("evidence",id));
  function dirty() {
    if(isDemo())return;
    ui.dirty=true;
    if($("#save-state"))set("#save-state",badge("草稿未保存","amber"));
  }
  function leaveReview(next){
    ui.resume=next;
    modal("保存本次编辑？",h`<div class="modal-body stack"><p>当前草稿仍有修改。保存后可在这个候选中继续评审。</p>${errorBox()}</div>
      <footer class="modal-foot">${btn("继续编辑","close")}${btn("放弃本次修改","discard")}${btn("保存并继续","save-leave","save","primary")}</footer>`);
  }
  on("discard",async()=>{ui.dirty=false;close();await ui.resume();});
  on("save-leave",async()=>{await saveDraft();close();await ui.resume();});
  window.addEventListener("beforeunload",e=>{if(ui.dirty&&!GD.native){e.preventDefault();e.returnValue="";}});
  function capture(){
    const state=rs();
    if(!state||isDemo())return;
    const form=$("#hypothesis");
    if(!form)return;
    const content=state.content;
    content.hypothesis=form.value;
    content.reviewer_id=$("#reviewer").value.trim();
    content.selection_note=$("#selection-note").value;
    for(const el of $$(".review-entry")){
      const item=content.items.find(x=>x.id===el.dataset.id);
      if(!item)continue;
      const val=name=>$(`[name="${name}"]`,el).value;
      for(const [k] of assessments)item.review[k]=val(k);
      item.review.rationale=val("rationale");
      const context={basis:val("basis")};
      // Preserve archived declarations not offered by the legacy rules in this UI.
      for(const key of ["treatment_specificity_tested","perturbation_specificity_tested"]){
        if(typeof item.context?.[key]==="boolean")context[key]=item.context[key];
      }
      for(const key of ["independence_group","modality","intervention_kind"]){
        const value=val(key).trim();
        if(value)context[key]=value;
      }
      for(const [key] of facts){
        if(val(key))context[key]=val(key)==="true";
      }
      item.context=context;
      if(item.kind!=="ROW"){
        for(const name of ["source_name","source_identifier","summary","locator"])item[name]=["source_name","source_identifier"].includes(name)?val(name).trim():val(name);
        const value=val("retrieved_at");
        if(value!==localDate(item.retrieved_at))item.retrieved_at=value?new Date(value).toISOString():null;
      }
    }
  }
  function current(){
    capture();
    const state=rs();
    return {project:project(),target:state.target.id,version:state.version,revision:ui.overview.revision,content:state.content};
  }
  async function saveDraft(){
    const payload=current();
    const saved=await busy("正在本地保存草稿…",()=>api("draft",payload));
    rs().version=saved.version;
    ui.dirty=false;
    set("#save-state",badge("已保存","green"));
  }
  on("save-draft",async()=>{await saveDraft();toast("已保存本机草稿");});
  function rowSummary(row){
    const d=byDataset(row.dataset);
    return h`<b class="source-name">${d.name} · 第 ${row.locator.logical_record} 条</b>
      <div class="tags">${truth(row.truth)}${row.qc_failed?badge("QC 失败","amber"):""}${row.identifier.raw_occurrence_count>1?badge("重复行","slate"):""}</div>
      <div class="raw-values">${d.declarations.measures.slice(0,4).map(m=>h`<span>${raw(m.column)} <b>${raw(row.cells[d.columns.indexOf(m.column)])}</b></span>`)}</div>`;
  }
  function selectedButton(row){
    const added=rs().content.items.some(i=>i.id===row.id);
    return isDemo()?added?badge("示例已纳入","green"):"":added?btn("已纳入","focus-item","check","mini soft",row.id):btn("纳入","select-row","plus","mini",row.id);
  }
  function renderRows(){
    const state=rs(),page=state.rows;
    set("#available",page.items.length?h`${page.items.map(row=>h`<div class="source-card">
        ${rowSummary(row)}<div class="between">${link("原始行与出处","peek-row",row.id,"expand")}${selectedButton(row)}</div>
      </div>`)}${page.total>page.limit?pager(page,"evidence-page"):""}`:empty("没有关联行","可更改显示范围，或手动摘录资料。","","table"));
  }
  async function loadRows(offset=0){
    const state=rs();
    const serial=++state.request;
    const page=await api("rows",{project:project(),target:state.target.id,limit:8,offset,
      status:$("#row-status").value,dataset:$("#row-dataset").value||null});
    if(state!==rs()||state.request!==serial)return;
    state.rows=page;
    renderRows();
  }
  on("evidence-page",id=>loadRows(Number(id)));
  on("peek-row",id=>{
    const row=rs().rows.items.find(r=>r.id===id);
    modal("结果行与出处",h`<div class="modal-body">${GD.rowDetail(row)}</div>
      <footer class="modal-foot">${btn("返回","close")}${selectedButton(row)}</footer>`,{drawer:true});
  });
  function focusItem(id){
    close();
    const entry=$(`.review-entry[data-id="${id}"]`);
    if(!entry)return;
    entry.open=true;
    entry.scrollIntoView({block:"start"});
  }
  on("focus-item",focusItem);
  function add(item){
    const state=rs();
    if(state.content.items.length>=100)throw new GDProblem("REVIEW_TOO_LARGE");
    if(state.content.items.some(i=>i.id===item.id))return focusItem(item.id);
    capture();
    state.content.items.push({...item,review:reviewBlank(),context:{}});
    dirty();renderItems(item.id);renderRows();focusItem(item.id);
  }
  on("select-row",id=>{
    const row=rs().rows.items.find(i=>i.id===id);
    rs().selected.set(id,row);
    add({kind:"ROW",id});
  });
  on("add-note",id=>add({kind:id,id:getId(),source_name:"",source_identifier:"",summary:"",locator:"",retrieved_at:null}));
  on("exclude",id=>{
    modal("从本次评审中移除？",h`<div class="modal-body"><p>这条证据的本次评审内容将从草稿移除。原始结果行以及已有报告不受影响。</p></div>
      <footer class="modal-foot">${btn("取消","close")}${btn("移出草稿","exclude-confirm","","primary",id)}</footer>`);
  });
  on("exclude-confirm",id=>{
    close();capture();
    rs().content.items=rs().content.items.filter(i=>i.id!==id);
    rs().selected.delete(id);dirty();renderItems();renderRows();
  });
  function manualFields(item){
    const pub=item.kind==="PUBLIC";
    return h`<div class="form-grid">
      <label>来源名称<input maxlength="500" name="source_name" value="${item.source_name}" placeholder="${pub?"如 PubMed 或期刊名称":"记录或研究名称"}"></label>
      <label>来源标识<input maxlength="500" name="source_identifier" value="${item.source_identifier}" placeholder="${pub?"文献编号或 DOI":"本地编号"}"></label>
      <label>获取时间${pub?"":"（可选）"}<input type="datetime-local" name="retrieved_at" value="${localDate(item.retrieved_at)}"></label>
      <label>出处定位<input maxlength="32000" name="locator" value="${item.locator}" placeholder="页码、图号或记录位置"></label>
      <label class="span">内容摘录<textarea rows="3" maxlength="32000" name="summary" placeholder="保留原始结论和适用范围">${item.summary}</textarea></label>
      ${pub?h`<p class="caption span">${icon("lock",14)}公开资料仅在本机保存，不发起检索。获取时间按本机时区记录。</p>`:""}</div>`;
  }
  function reviewItem(item,i,expanded){
    const q=item.review,c=item.context,row=rs().selected.get(item.id);
    const title=row?byDataset(row.dataset).name+" · 记录 "+row.locator.logical_record:item.source_name||kindLabel[item.kind];
    return h`<details class="review-entry" data-id="${item.id}" ${expanded?h`open`:""}>
      <summary><span class="item-number">${i+1}</span><span class="grow">${title}</span><span class="support-badge">${badge(label(support,q.support),q.support==="CONTRADICT"?"red":q.support==="SUPPORT"?"green":"slate")}</span>${icon("caret",16)}</summary>
      <fieldset class="stack" ${isDemo()?h`disabled`:""}>
        ${row?h`<div class="chosen-row">${rowSummary(row)}<details class="expand"><summary>查看原始单元格和出处</summary>${GD.rowDetail(row)}</details></div>`:manualFields(item)}
        <div class="form-grid">${assessments.map(([key,title,pairs])=>h`<label>${title}<select name="${key}">${options(pairs,q[key])}</select></label>`)}</div>
        <label>判断依据<textarea name="rationale" rows="3" maxlength="32000" placeholder="哪些观察支持或反驳假设？如果仍未知，请说明原因。">${q.rationale}</textarea></label>
        <details class="expand facts" ${c.basis?h`open`:""}><summary>事实与来源分组（可选）</summary>
          <p class="caption">相同研究或同一原始来源请使用相同分组。不清楚时留空，表数和行数不能证明独立性。</p>
          <div class="form-grid">
          <label>测量方式<input name="modality" maxlength="500" placeholder="证据类型或测量方式" value="${c.modality||""}"></label>
          <label>来源分组<input name="independence_group" maxlength="500" placeholder="原始来源标识" value="${c.independence_group||""}"></label>
          <label class="span">干预或设计类型<select name="intervention_kind">${options(intervention,c.intervention_kind,"未知")}</select></label>
          ${facts.map(([k,l])=>h`<label>${l}<select name="${k}">${options([["true","是"],["false","否"]],String(c[k]),"未知")}</select></label>`)}
          <label class="span">事实声明依据<textarea rows="2" maxlength="32000" name="basis" placeholder="填写上面任一项后，请注明出处与依据">${c.basis||""}</textarea></label></div>
        </details>
      </fieldset>
      ${!isDemo()?h`<div class="entry-foot">${link("移出本次评审","exclude",item.id,"close")}</div>`:""}</details>`;
  }
  function renderItems(expandId=null){
    const state=rs(),items=state.content.items;
    set("#review-count",num(items.length));
    set("#review-items",items.length?items.map((item,i)=>reviewItem(item,i,expandId?expandId===item.id:i===0)):
      empty("还没有纳入证据","点击原始行旁的「纳入」，或添加本地资料和公开资料摘录。","","review"));
    $$(".review-entry [name=support]").forEach(el=>el.onchange=()=>{
      set($(".support-badge",el.closest(".review-entry")),badge(label(support,el.value),el.value==="CONTRADICT"?"red":el.value==="SUPPORT"?"green":"slate"));
    });
  }


  async function evidencePage(target,ticket){
    const data=await api("candidate",{project:project(),target});
    if(ticket!==ui.view)return;
    const s={...data,content:data.draft.content||{hypothesis:"",reviewer_id:"",selection_note:"",items:[]},
      version:data.draft.version,request:0,selected:new Map(data.selected.map(row=>[row.id,row]))};
    ui.reviewState=s;
    const k=s.target,stats=summarizeStats(s.stats);
    const demo=isDemo();
    const disable=demo?h`disabled`:"";
    set("#main",h`${nav(h`${raw(k.identifier)} ${demo?badge("合成示例","gold"):""}`,h`${k.namespace} · ${k.taxon} · 观察到 ${num(stats.observed)} 行${stats.unknowns?`，其中 ${num(stats.unknowns)} 行未知`:""}`,
      demo?btn("新建自己的项目","create","plus","primary"):h`<span id="save-state">${s.version?badge("已保存","green"):""}</span>${btn("保存草稿","save-draft","save")}${btn("核对并生成报告","confirm","review","primary")}`)}
      <div class="stack">
        ${demo?h`<div class="banner neutral">${icon("flask")}示例为只读，可查看虚构的评审与报告。新建项目后即可评审自己的数据。</div>`:""}
        ${stats.failed?h`<div class="banner warn">${icon("alert")}关联行中有 ${stats.failed} 条声明质控失败。即使数值符合条件，也需要单独审阅。</div>`:""}
        <div class="work-columns">
          <div class="stack sources">
            ${s.reports.total?h`<section class="panel"><div class="panel-head"><h2>历史报告 <small>${s.reports.total}</small></h2>${link("全部","history",k.id)}</div>
            <div class="panel-body">${s.reports.items.slice(0,3).map(r=>h`<button class="history-row" data-action="report" data-id="${r.id}">${decision(r.decision)}<small>${date(r.created)}</small>${icon("chevron",15)}</button>`)}</div></section>`:""}
            <section class="panel"><div class="panel-head"><h2>关联结果行 <small>${num(stats.observed)}</small></h2></div>
              <div class="panel-body stack compact">
                <p class="caption">保留同一标识下的全部观察，包括未命中和未知记录。</p>
                <select id="row-dataset" aria-label="结果表">${options(s.stats.map(x=>[x.dataset,byDataset(x.dataset).name]),"","全部关联表")}</select>
                <select id="row-status" aria-label="结果行筛选">${options([["ALL","全部状态"],["T","命中"],["F","未命中"],["U","未知"],["QC","QC 失败"]],"ALL")}</select>
              </div>
              <div id="available"></div>
            </section>
          </div>
          <div class="stack" id="review-editor">
            <section class="panel"><div class="panel-head"><h2>研究假设</h2>${badge("人工评审","slate")}</div>
              <div class="panel-body stack">
                ${ui.overview.info.research_question!=="UNKNOWN"?h`<p class="caption">${ui.overview.info.research_question}</p>`:""}
                <label>本次要判断的假设<textarea id="hypothesis" rows="3" maxlength="32000" ${disable} placeholder="明确基因、研究情境、比较和关注的结局。">${s.content.hypothesis}</textarea></label>
                <label>评审人<input id="reviewer" maxlength="500" ${disable} value="${s.content.reviewer_id}" placeholder="姓名或本机代号"></label>
              </div></section>
            <section class="panel"><div class="panel-head flex-wrap"><h2>已纳入证据 <small id="review-count"></small></h2>
              ${demo?"":h`<div class="actions">${btn("本地资料","add-note","plus","mini","NOTE")}${btn("公开摘录","add-note","book","mini","PUBLIC")}</div>`}</div>
              <div class="panel-body stack"><p class="caption">每条证据单独评审。筛选命中不会自动成为支持证据。</p>
              <div id="review-items" class="stack compact"></div>
              <label>选取说明（可选）<textarea id="selection-note" rows="2" maxlength="32000" ${disable} placeholder="为什么纳入这些来源？还缺少什么，有哪些反例？">${s.content.selection_note}</textarea></label>
              ${!demo?h`<div class="actions right">${btn("保存草稿","save-draft","save")}${btn("核对并生成报告","confirm","review","primary")}</div>`:""}</div></section>
          </div>
        </div>
      </div>${GD.footnote()}`);
    renderItems();
    $("#row-dataset").onchange=$("#row-status").onchange=()=>guarded(()=>loadRows());
    $("#review-editor").addEventListener("input",dirty);
    $("#review-editor").addEventListener("change",dirty);
    await loadRows();
  }
  on("confirm",()=>{
    const state=rs(),payload=current(),c=payload.content;
    needs(c.hypothesis.trim(),"HYPOTHESIS_UNCONFIRMED");
    needs(c.reviewer_id,"REVIEWER_REQUIRED");
    needs(c.items.length,"EVIDENCE_REQUIRED");
    for(const item of c.items){
      const reason=!item.review.rationale.trim()?"RATIONALE_REQUIRED":Object.keys(item.context).some(k=>k!=="basis")&&!item.context.basis.trim()?"BASIS_REQUIRED":
        item.kind!=="ROW"&&(!item.source_identifier||!item.source_name||!item.summary.trim())?"CITATION_INCOMPLETE":
        item.kind==="PUBLIC"&&!item.retrieved_at?"CITATION_DATE_REQUIRED":null;
      if(reason){focusItem(item.id);throw new GDProblem(reason);}
    }
    const s=summarizeStats(state.stats);
    const selected=c.items.filter(i=>i.kind==="ROW");
    const failCount=selected.filter(i=>state.selected.get(i.id).qc_failed).length;
    const negative=c.items.filter(i=>i.review.support==="CONTRADICT").length;
    state.confirming=structuredClone(payload);
    modal("核对假设与证据",h`<form data-form="confirm"><div class="modal-body stack">
      <div><h3>${raw(state.target.identifier)}</h3><p class="hypothesis-text">${c.hypothesis}</p></div>
      ${labels([["评审人",c.reviewer_id],["纳入证据",`${c.items.length} 条，含 ${negative} 条反证`],
        ["关联行",`纳入 ${selected.length} / ${s.observed} 行，未纳入 ${s.observed-selected.length} 行`],
        ["含 QC 失败",`纳入 ${failCount} / ${s.failed} 行`]])}
      ${s.failed?h`<div class="banner warn">${icon("alert")}声明失败的质控结果不会自动否定或支持假设，请检查你的人工判断。</div>`:""}
      <label class="check"><input required type="checkbox" name="confirm">我确认上述假设原文，并已逐条审核本次判断。</label>
      <label class="check"><input required type="checkbox" name="scope">我已核对纳入范围、反证与未纳入记录，了解结果仅用于研究优先级参考。</label>
      ${errorBox()}</div><footer class="modal-foot">${btn("返回修改","close")}${primary("生成并保存报告","report")}</footer></form>`);
  });
  submit("confirm",async form=>{
    const payload=rs().confirming;
    const result=await busy("正在本机保存评审与决策快照…",()=>api("evaluate",{...payload,
      confirmed:form.elements.confirm.checked,confirmed_hypothesis:payload.content.hypothesis,scope_confirmed:form.elements.scope.checked}));
    ui.dirty=false;
    close();
    await GD.refresh();
    await GD.go("report",result.id);
    toast("已保存新的报告版本");
  });
  on("report",id=>GD.go("report",id));
  on("history",id=>GD.go("reports",id));
  async function reportsPage(target,ticket){
    set("#main",h`${nav(target?"候选历史报告":"决策报告",
      "按保存时间排列。每一版独立保留当时的假设、证据和判断。",target?btn("全部报告","nav","report","","reports"):"")}
      <section class="panel"><div class="panel-head flex-wrap"><h2>报告记录 <small id="total"></small></h2>
      ${GD.filters(null,{datasets:false,placeholder:"搜索标识符或假设"})}</div><div id="list"></div></section>${GD.footnote()}`);
    let serial=0;
    ui.loadPage=async scroll=>{
      const seq=++serial;
      const page=await api("reports",{project:project(),search:ui.filters.search,offset:ui.filters.offset,target:target||null});
      if(ticket!==ui.view||seq!==serial)return;
      set("#total",num(page.total));
      set("#list",page.total?h`<div class="table-wrap"><table><thead><tr><th>候选</th><th>确认的假设</th><th>研究建议</th><th>保存时间</th><th></th></tr></thead>
        <tbody>${page.items.map(r=>h`<tr tabindex="0" data-action="report" data-id="${r.id}"><td><div class="identifier">${raw(r.identifier)}</div><small>${r.namespace} · ${r.taxon}</small></td>
          <td class="long-cell">${r.hypothesis}</td><td>${decision(r.decision)}</td><td>${date(r.created)}${r.revision!==ui.overview.revision?h`<small>项目有更新</small>`:""}</td>
          <td>${link("查看","report",r.id,"chevron")}</td></tr>`)}</tbody></table></div>${pager(page)}`:
        empty("没有符合条件的报告","在候选详情中确认研究假设和证据范围后即可生成。",btn("审阅候选","nav","review","","review"),"report"));
      if(scroll)window.scrollTo(0,0);
    };
    GD.bindFilters(ui.loadPage);
    await ui.loadPage();
  }


  const text={
    INTERNAL_EVIDENCE:"内部证据",INDEPENDENT_EVIDENCE:"独立证据",CAUSAL_EVIDENCE:"因果证据",
    BIOLOGICAL_PLAUSIBILITY:"生物学合理性",NOVELTY:"新颖性",CONTRADICTIONS_RISK:"矛盾与风险",INFORMATION_GAP:"信息缺口",
    STRONG:"强",MODERATE:"中等",WEAK:"弱",ABSENT:"未见",MIXED:"混合",UNKNOWN:"未知",
    COMPARATOR_AWARE_ANALYSIS:"复核对照设置",REPLICATE_VALIDATION:"检查独立重复",STRATIFIED_REANALYSIS:"分层复核",
    ALTERNATIVE_MODEL_CHECK:"核对其他模型",PUBLIC_DATASET_VALIDATION:"对照独立公开数据",DEPENDENCY_CONFOUNDER_ANALYSIS:"复核依赖性混杂",
    TREATMENT_SPECIFIC_ANALYSIS:"检查处理特异性",CELL_TYPE_DECOMPOSITION:"区分细胞类型",LITERATURE_SOURCE_RETRIEVAL:"追溯文献来源",
    OPPOSITE_DIRECTION:"方向相反",OBSERVATIONAL_CAUSAL_MISMATCH:"观察与干预结论不一致",WEAK_REPLICATION:"独立重复不足",
    DISEASE_MODEL_MISMATCH:"疾病模型不匹配",TREATMENT_PHENOTYPE_MISMATCH:"处理或表型不匹配",CELL_COMPOSITION:"细胞组成",
    DUPLICATED_NONINDEPENDENT_EVIDENCE:"重复或非独立证据",INSUFFICIENT_COMPARATOR:"对照不足",MISSING_DIRECT_CAUSAL_TEST:"缺少直接因果检验",
    CONTRADICTORY_EVIDENCE:"证据矛盾",COMMON_ESSENTIAL_BASELINE_FITNESS:"普遍必需性或基线适应度",
    NONSPECIFIC_PERTURBATION:"非特异性干预",TREATMENT_INDEPENDENT_DEPENDENCY:"与处理无关的依赖性",
    BLOCKING:"阻断",MATERIAL:"重要",LIMITED:"有限",UNASSESSED:"未评估",UNRESOLVED:"未解决",PRESENT:"存在"
  };
  const title=key=>text[key]||key;
  function reportEvidence(item,index,r){
    const trace=item.trace;
    const row=trace.observation;
    const name=row?`${trace.dataset.name} · 记录 ${row.locator.logical_record}`:item.source_name;
    const factsList=facts.map(([k,l])=>[l,item.context[k]===true?"是":item.context[k]===false?"否":"未知"]);
    return h`<details class="evidence-note">
      <summary><span class="item-number">${index+1}</span><span class="grow">${name}</span>
        ${row?.qc_failed?badge("QC 失败","amber"):""}${badge(label(support,item.review.support),item.review.support==="CONTRADICT"?"red":item.review.support==="SUPPORT"?"green":"quiet")}
        ${icon("caret",16)}</summary>
      <div class="panel-body stack compact"><p class="hypothesis-text">${item.review.rationale}</p>
        ${labels([...assessments.map(([k,l,v])=>[l,label(v,item.review[k])]),["来源分组",item.context.independence_group||"未知"],
          ["测量方式",item.context.modality||"未知"],["设计类型",label(intervention,item.context.intervention_kind)],...factsList,
          ["事实依据",item.context.basis||"未声明"],["解读标识",r.references[index].interpretation_id]])}
        ${row?GD.rowDetail(row,trace.dataset):labels([["来源类型",item.scope==="PUBLIC"?"公开摘录":"本地资料"],["来源标识",item.source_identifier],
          ["获取时间",date(item.retrieved_at)],["出处定位",trace.locator],["内容摘录",item.summary]])}
      </div></details>`;
  }
  async function reportPage(id,ticket){
    const r=await api("report",{project:project(),id});
    if(ticket!==ui.view)return;
    const c=r.case,cov=r.coverage,a=r.report.assessment,n=a.most_decision_changing_next_analysis;
    const refs=ids=>(ids||[]).map(i=>r.references.findIndex(x=>x.interpretation_id===i)+1).filter(Boolean).map(v=>`[${v}]`).join(" ");
    set("#main",h`${nav(h`${raw(c.gene)} ${decision(a.decision)} ${cov.demo?badge("合成示例","gold"):""}`,
      h`${date(r.created)} · 评审人 ${c.reviewer_id} · ${cov.target.namespace} · ${cov.target.taxon}`,
      h`${btn("返回候选","evidence","arrowleft","",cov.target.id)}${btn("导出报告","export","down","primary","REPORT:"+id)}`)}
      <div class="stack report-view">
        ${cov.revision!==ui.overview.revision?h`<div class="banner warn">${icon("history")}项目内容已有更新。本报告按原始评审快照显示。</div>`:""}
        <div class="banner neutral">${icon("shield")}定性决策基于本次选取的证据和人工声明，未进行独立科学验证。可展开英文规则原文核对。</div>
        <section class="panel"><div class="panel-head"><h2>研究假设</h2>${link("历史版本","history",cov.target.id,"history")}</div>
          <div class="panel-body stack"><p class="hypothesis-text">${c.hypothesis}</p>
            <div class="report-counts"><span>纳入证据 <b>${num(c.items.length)}</b></span><span>纳入结果行 <b>${cov.selected_rows} / ${cov.available_rows}</b></span>
            <span>未纳入行 <b>${cov.excluded_rows}</b></span><span>纳入 QC 失败行 <b>${cov.selected_qc_flagged_rows}</b></span></div>
            ${cov.qc_flagged_rows?h`<div class="banner warn">${icon("alert")}本候选有 ${cov.qc_flagged_rows} 条来源行带有 QC 失败声明，需结合原始记录判断。</div>`:""}
            ${cov.selection_note?h`<p>选取说明 · ${cov.selection_note}</p>`:""}
            ${r.warnings?.includes("SPECIFICITY_DECLARATIONS_CAPTURED_ONLY")?h`<p>特异性声明仅存档，未用于本版规则计算。</p>`:""}
            <details class="expand"><summary>评审时的项目背景</summary>${labels([["项目",c.project.project_name],["研究问题",c.project.research_question],["物种",c.project.organism],["背景",c.project.disease],["组织",c.project.tissue],["目标表型",c.project.phenotype],["处理",c.project.drug_or_treatment]])}</details>
          </div></section>
        <div class="settings-grid report-grid">
          <section class="panel"><div class="panel-head"><h2>决策依据</h2></div><div class="panel-body stack"><p>${r.guidance.reason}</p><details class="expand"><summary>规则原文</summary><p>${a.reasoning}</p></details>
          ${a.stopping_reason?h`<h3>停止理由</h3><p>${a.stopping_reason}</p>`:""}</div></section>
          <section class="panel"><div class="panel-head"><h2>${n?"最可能改变判断的分析":"下一步"}</h2></div><div class="panel-body stack">
            ${n?h`<h3 class="good">${title(n.kind)}</h3><p>${r.guidance.action}</p><details class="expand"><summary>规则原文与选择理由</summary><p>${n.action}</p><p>${n.selection_reason}</p></details>`:h`<p>本次规则未指定进一步的优先分析。</p>`}</div></section>
        </div>
        <section class="panel"><div class="panel-head"><h2>七项判断</h2><small class="muted">展开查看原始理由与引用编号</small></div>
          <div class="panel-body">${a.axes.map(axis=>h`<details class="assessment"><summary><span class="grow">${title(axis.axis)}</span>${badge(title(axis.status),axis.status==="STRONG"?"green":"slate")}${icon("caret",16)}</summary>
          <p>${axis.reasoning}</p>${labels([["支持证据",refs(axis.supporting_interpretation_ids)],["反证",refs(axis.contradictory_interpretation_ids)],["尚缺信息",axis.missing_information.join("\n")],["未解风险",axis.unresolved_risks.join("\n")]])}</details>`)}</div></section>
        <section class="panel"><div class="panel-head"><h2>证据与人工判断 <small>${c.items.length}</small></h2></div>
          <div class="panel-body stack compact">${c.items.map((item,i)=>reportEvidence(item,i,r))}</div></section>
        <section class="panel"><div class="panel-head"><h2>风险复核与信息缺口</h2></div><div class="panel-body">
          ${a.red_team_findings.map(f=>h`<details class="assessment"><summary><span class="grow">${title(f.category)}</span>${badge(title(f.severity),f.severity==="BLOCKING"?"red":f.severity==="MATERIAL"?"gold":"slate")}${icon("caret",16)}</summary>
            <p>${title(f.assessment)} · ${f.explanation} ${refs(f.interpretation_ids)}</p></details>`)}
          ${a.information_gaps.map(g=>h`<details class="assessment"><summary><span class="grow">${r.guidance.gaps[g.gap_id]||g.missing_question}</span>${badge("信息缺口","blue")}${icon("caret",16)}</summary>
            <p>${g.missing_question}</p><p>${g.why_it_matters}</p><p>${g.evidence_type_needed} ${refs(g.interpretation_ids)}</p></details>`)}
          ${jsonView("新颖性与适用范围",a.novelty)}</div></section>
        <section class="panel"><div class="panel-head"><h2>审计记录</h2></div>
          <div class="panel-body stack">${labels([["报告标识",r.report.report_id],["报告快照指纹",r.sha256],["输入指纹",r.report.input_snapshot_hash]])}
          ${jsonView("判定路径",a.trace)}${jsonView("规则版本",r.versions)}</div></section>
      </div>`);
  }
  Object.assign(GD,{evidencePage,reportsPage,reportPage,leaveReview});

})();
