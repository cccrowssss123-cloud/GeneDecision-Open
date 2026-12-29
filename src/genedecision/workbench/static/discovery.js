(function discovery(){
  "use strict";

  const {h,$,$$,set,icon,num,date,api,ui,GDProblem,on,submit,toast,fail,busy,modal,close,options,btn,link,
    primary,iconbtn,badge,truth,empty,raw,nav,pager,errorBox,jsonView,labels,readForm,byDataset,project,guarded}=GD;
  const operators=[["GE","≥"],["GT",">"],["LE","≤"],["LT","<"],["EQ","="]];
  const roles=[["MEASUREMENT","测量值"],["EFFECT","效应量"],["P_VALUE","P 值"],["ADJUSTED_P_VALUE","校正 P 值"]];
  const allAny=[["ALL","全部满足"],["ANY","任一满足"]];
  const kinds=["CRISPR","RNA-seq","PDX RNA-seq","scRNA-seq","蛋白组","其他已分析结果"];
  const idLabels={BLANK:"空白标识",DECLARED_MISSING:"声明缺失",UNRESOLVED_NOT_FOUND:"未找到映射",
    UNRESOLVED_AMBIGUOUS:"一对多映射",RESOLVED_BY_LOCAL_REFERENCE:"唯一目标"};
  const qcLabels={DECLARED_PASS:"声明通过",DECLARED_FAIL:"声明失败",MIXED_DECLARATIONS:"声明冲突",UNKNOWN:"未知"};
  const statusLabels={FINITE_DECIMAL:"有效十进制数",BLANK:"空值",DECLARED_MISSING_TOKEN:"声明缺失",NON_NUMERIC:"格式无效",NONFINITE_TOKEN:"非有限数",PARSER_LIMIT:"超出解析范围"};
  const operator=key=>operators.find(x=>x[0]===key)?.[1]||key;
  const checked=value=>value?h`checked`:"";
  const tokens=value=>value?value.split("|").filter(v=>v!==""):[];
  const col=(columns,key,label="请选择列")=>options(columns.map(v=>[v,v]),key,label);
  function qcBadge(row){
    if(!row.numeric)return "—";
    const states=new Set(row.numeric.predicates.map(p=>p.qc_status));
    if(states.has("MIXED_DECLARATIONS"))return badge(row.qc_failed?"冲突含失败":"声明冲突","amber");
    if(states.size>1)return badge(row.qc_failed?"部分失败":"部分未知","amber");
    return badge(qcLabels[states.values().next().value]||"未知",row.qc_failed?"amber":"quiet");
  }
  const tabs=["选择文件","定义列","筛选条件","确认导入"];
  let flow=null;
  function startWizard(){
    if(ui.overview.demo)return GD.projectForm(false,"import");
    flow={step:0,format:"CSV",encoding:"utf-8-sig",confirmed:false,plan:{measures:[{role:"MEASUREMENT"}],
      predicates:[{}],numeric_mode:"ALL",quality:[]},catMode:"NONE"};
    wizard();
  }
  on("import",startWizard);
  on("repeat",async id=>{
    if(ui.overview.demo)return;
    const data=await busy("正在从已保存的快照读取原始行…",()=>api("repeat",{project:project(),id}));
    flow={step:1,prior:id,plan:data.plan,preview:data.preview,catMode:data.plan.category?.kind||"NONE"};
    flow.plan.name+=" · 复筛";
    wizard();
  });
  function stopFlow(){flow=null;close();}
  on("cancel-import",stopFlow);
  function wizard(){
    const step=flow.step;
    const pages=[sourcePage,mappingPage,conditionsPage,confirmPage];
    const prev=step>(flow.prior?1:0);
    modal(flow.prior?"基于原表重新筛选":"导入结果表",h`<form data-form="importer" id="import-form" autocomplete="off">
      <ol class="steps">${tabs.map((title,i)=>h`<li class="${i===step?"active":i<step?"done":""}"><span>${i<step?icon("check",14):i+1}</span>${title}</li>`)}</ol>
      <div class="modal-body stack">${pages[step]()}${errorBox()}</div>
      <footer class="modal-foot">${btn("取消","cancel-import")}<span class="grow"></span>${prev?btn("上一步","previous","back"):""}
        ${primary(["读取预览","设置条件","核对设置","保存并筛选"][step],step===3?"check":"next")}</footer>
    </form>`,{wide:true,back:true});
    ui.onCancel=stopFlow;
    if(step===0)bindUpload();
    if(step===1)bindMapping();
    if(step===2)bindConditions();
    $("#modal .modal-body").scrollTop=0;
  }
  function sourcePage(){
    const file=flow.file;
    return h`<div class="banner neutral">${icon("lock",17)}<span>选择一张已经分析好的结果表。只在当前设备处理，不会复制原文件路径。</span></div>
      <label class="drop" id="drop" tabindex="0">${icon("up",30)}<b id="filename">${file?file.name:"选择文件，或将结果表拖到这里"}</b>
        <span>CSV / TSV · 最大 24 MiB · 最多 50,000 行</span><input id="file" type="file" hidden accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values"></label>
      <div class="form-grid"><label>分隔方式<select name="format">${options([["CSV","CSV · 逗号"],["TSV","TSV · 制表符"]],flow.format)}</select></label>
        <label>文本编码<select name="encoding">${options([["utf-8-sig","UTF-8（含 BOM）"],["utf-16","UTF-16（含 BOM）"]],flow.encoding)}</select></label></div>
      <label class="check"><input name="confirmed" type="checkbox" ${checked(flow.confirmed)}>我已确认首行为表头（表头含数字时勾选）</label>`;
  }
  function bindUpload(){
    const drop=$("#drop"), input=$("#file");
    function choose(file){
      if(!file)return;
      if(file.size>24*1024*1024){input.value="";flow.file=null;$("#filename").textContent="请重新选择文件";throw new GDProblem("BYTE_LIMIT");}
      flow.file=file;
      flow.source=null;
      flow.preview=null;
      $("#filename").textContent=file.name;
      $("#import-form [name=format]").value=/\.(tsv|txt)$/i.test(file.name)?"TSV":"CSV";
      set($("#import-form .form-error"),"");
    }
    input.onchange=()=>guarded(()=>choose(input.files[0]));
    drop.onkeydown=e=>{if([" ","Enter"].includes(e.key)){e.preventDefault();input.click();}};
    drop.ondragover=e=>{e.preventDefault();drop.classList.add("target");};
    drop.ondragleave=()=>drop.classList.remove("target");
    drop.ondrop=e=>{e.preventDefault();drop.classList.remove("target");guarded(()=>choose(e.dataTransfer.files[0]));};
  }
  async function asBase64(file){
    const bytes=new Uint8Array(await file.arrayBuffer());
    const parts=[];
    for(let i=0;i<bytes.length;i+=24576) parts.push(btoa(String.fromCharCode(...bytes.subarray(i,i+24576))));
    return parts.join("");
  }
  function previewTable(pre){
    return h`<div class="preview"><div class="between"><strong>原始预览</strong><small>${num(pre.row_count)} 行 · ${num(pre.columns.length)} 列${pre.blank_records?` · 另有 ${pre.blank_records} 条空白记录`:""}</small></div>
      <div class="table-wrap"><table><thead><tr>${pre.columns.map(c=>h`<th>${raw(c)}</th>`)}</tr></thead>
        <tbody>${pre.sample.map(row=>h`<tr>${row.map(v=>h`<td>${raw(v)}</td>`)}</tr>`)}</tbody></table></div></div>`;
  }
  function measureRow(m){
    return h`<div class="measure field-block">
      <div class="between"><strong>测量列</strong>${iconbtn("移除此列","remove-block","close")}</div>
      <div class="form-grid three">
        <label>列名<select name="column" required>${col(flow.preview.columns,m.column)}</select></label>
        <label>类型<select name="role">${options(roles,m.role)}</select></label>
        <label>缺失标记（可选）<input name="missing" placeholder="多个值用 | 分开" value="${(m.missing||[]).join("|")}"></label>
        <label class="span">数值定义<input name="definition" maxlength="32000" required value="${m.definition||""}" placeholder="说明数值、单位、尺度和比较方向"></label>
      </div>
      <label class="check"><input type="checkbox" name="trim" ${checked(m.strip_whitespace)}>解析前移除测量值两端的 ASCII 空白，仍保留原文</label></div>`;
  }
  function mappingPage(){
    const p=flow.plan,c=flow.preview.columns;
    return h`${previewTable(flow.preview)}
      <div class="form-grid"><label>数据表名称<input name="name" required maxlength="500" placeholder="为本次筛选命名" value="${p.name||""}"></label>
      <label>结果类型<select name="kind" required>${options(kinds,p.kind,"选择数据类型")}</select></label></div>
      <details class="expand" ${p.study||p.unit||p.contrast||p.universe?h`open`:""}><summary>补充研究背景与检测范围（可选）</summary>
        <div class="form-grid">${[["study","研究或批次"],["unit","实验单位"],["contrast","比较定义"],["universe","实际纳入检测的范围"]].map(([key,title])=>h`<label>${title}<input name="${key}" maxlength="4096" value="${p[key]||""}"></label>`)}</div></details>
      <h3 class="subhead">基因标识</h3>
      <div class="form-grid three"><label>基因列<select name="gene_column" required>${col(c,p.gene_column)}</select></label>
      <label>物种<input name="taxon" required maxlength="500" placeholder="例如 Homo sapiens" value="${p.taxon||""}"></label>
      <label>原始标识体系<input name="namespace" required maxlength="500" placeholder="例如 Ensembl Gene ID" value="${p.namespace||""}"></label></div>
      <div class="form-grid"><label>基因列定义<input required name="gene_definition" maxlength="32000" placeholder="例如由原表提供的基因标识" value="${p.gene_definition||""}"></label>
      <label>标识符缺失标记（可选）<input name="id_missing" placeholder="多个值用 | 分开，精确匹配" value="${(p.id_missing||[]).join("|")}"></label></div>
      <label>如何确定候选标识符<select required name="identity">${options([["EXACT","我确认这些标识可按原样使用，不改大小写或空格"],["TABLE","使用我提供的两列映射表"]],p.identity,"请选择映射方式")}</select></label>
      <div id="map-extra" class="stack"><div class="form-grid"><label>目标标识体系<input name="target_namespace" maxlength="500" value="${p.target_namespace||""}"></label>
      <label>映射来源及版本<input name="mapping_source" maxlength="4096" value="${p.mapping_source||""}"></label></div>
      <label>原始标识 → 目标标识（无表头）<textarea class="mono" name="mapping_text" rows="4" placeholder="每行两个标识，中间用制表符分隔。可直接从表格中粘贴。">${p.mapping_text||""}</textarea></label>
      <p class="caption">一对多及未映射记录会保留在原始行中，不能直接生成唯一候选。</p></div>
      <div class="between"><h3>测量定义</h3>${btn("添加测量列","add-measure","plus","mini")}</div>
      <div id="measures" class="stack">${p.measures.map(measureRow)}</div>`;
  }
  function bindMapping(){
    const select=$("#import-form [name=identity]");
    const apply=()=>{
      const active=select.value==="TABLE";
      $("#map-extra").hidden=!active;
      $$("#map-extra input,#map-extra textarea").forEach(el=>el.required=active);
    };
    select.onchange=apply;apply();
  }
  function append(selector,fragment){
    const temp=document.createElement("div");
    set(temp,fragment);
    const child=temp.firstElementChild;
    $(selector).append(child);
    child.scrollIntoView({block:"nearest"});
  }
  on("add-measure",()=>append("#measures",measureRow({})));
  on("remove-block",(_,el)=>{
    const block=el.closest(".field-block");
    if(block.classList.contains("measure")&&$$(".measure").length===1)throw new GDProblem("MEASUREMENT_REQUIRED");
    block.remove();if(flow.step===2)syncConditions();
  });
  const val=(parent,name)=>$(`[name="${name}"]`,parent).value;
  function collectMapping(form){
    const f=readForm(form),p=flow.plan;
    for(const k of ["name","kind","study","unit","contrast","universe","gene_definition","namespace","taxon","identity"]) p[k]=f[k].trim();
    p.gene_column=f.gene_column;
    p.id_missing=tokens(f.id_missing);
    p.mapping_text=f.identity==="TABLE"?f.mapping_text:"";
    p.mapping_source=f.identity==="TABLE"?f.mapping_source.trim():"";
    p.target_namespace=f.identity==="TABLE"?f.target_namespace.trim():"";
    p.measures=$$(".measure",form).map(el=>({column:val(el,"column"),definition:val(el,"definition").trim(),
      role:val(el,"role"),missing:tokens(val(el,"missing")),strip_whitespace:$("[name=trim]",el).checked}));
    const names=[p.gene_column,...p.measures.map(m=>m.column)];
    if(new Set(names).size!==names.length)throw new GDProblem("COLUMN_CONFLICT");
    if(!p.name||!p.taxon||!p.namespace||!p.gene_definition||p.measures.some(m=>!m.definition))throw new GDProblem("INVALID_PLAN");
    if(p.identity==="TABLE"&&(!p.target_namespace||!p.mapping_source||!p.mapping_text.trim()))throw new GDProblem("MAPPING_INCOMPLETE");
  }


  function conditionBlock(pred={}){
    return h`<div class="field-block predicate"><div class="compare">
      <label>测量列<select name="column" required>${col(flow.plan.measures.map(m=>m.column),pred.column)}</select></label>
      <label>比较<select name="operator" required>${options(operators,pred.operator,"选择")}</select></label>
      <label>阈值<input required name="threshold" maxlength="4096" placeholder="原始尺度" value="${pred.threshold??""}"></label>
      ${iconbtn("移除数值条件","remove-block","close")}</div></div>`;
  }
  function qualityBlock(q={}){
    return h`<div class="field-block quality">
      <div class="between"><strong>质控声明</strong>${iconbtn("移除质控声明","remove-block","close")}</div>
      <div class="form-grid"><label>质控列<select name="column" required>${col(flow.preview.columns,q.column)}</select></label>
      <label>适用的测量列<select name="scope">${col(flow.plan.measures.map(m=>m.column),q.measures?.[0],"全部测量列")}</select></label>
      <label>通过值<input name="pass_token" placeholder="留空表示不声明" value="${q.pass_token??""}"></label>
      <label>失败值<input name="fail_token" placeholder="留空表示不声明" value="${q.fail_token??""}"></label></div></div>`;
  }
  function conditionsPage(){
    const p=flow.plan,category=p.category||{};
    return h`<div class="banner">${icon("circle")}条件仅用于探索。缺失和无法解析的数值保留为未知，未提供或未通过质控不会覆盖数值结果。</div>
    <div class="between"><h3>数值条件</h3>${btn("添加条件","add-test","plus","mini")}</div>
    <div class="stack" id="predicates">${p.predicates.map(conditionBlock)}</div>
    <label id="mode-field">多条数值条件<select name="numeric_mode">${options(allAny,p.numeric_mode)}</select></label>
    <div class="stack" id="quality-group">
      <div class="between"><div><h3>质控声明（可选）</h3><p class="caption">按原文精确匹配。其他值一律为未知。</p></div>
      ${btn("添加 QC","add-quality","plus","mini")}</div>
      <div id="qualities" class="stack">${p.quality.map(qualityBlock)}</div></div>
    <h3 class="subhead">类别条件</h3>
    <label>本地类别参考<select name="category_mode">${options([["NONE","不使用类别条件"],["LIST","正向成员名单 · 每行一个目标标识符"],["REFERENCE","已生成的 GeneDecision 注释参考 JSON"]],flow.catMode)}</select></label>
    <div id="category-list" class="stack">
      <p class="caption">名单需与目标标识体系和物种一致。未列出的成员为未知，无法据此判定阴性。</p>
      <div class="form-grid">${[["label","类别名"],["definition","类别定义"],["source","名单来源"],["release","版本或日期"]].map(([k,l])=>h`<label>${l}<input name="${k}" required maxlength="500" value="${category[k]||""}"></label>`)}</div>
      <label>成员名单<textarea class="mono" rows="5" required name="members" placeholder="粘贴标识符，每行一个，无表头">${category.members||""}</textarea></label>
    </div>
    <div id="category-ref" class="stack">
      <label>注释参考 JSON<textarea class="mono" rows="5" required name="reference">${category.reference||""}</textarea></label>
      <label>类别 ID（每行一个）<textarea required name="categories" rows="2">${category.categories?.join("\n")||""}</textarea></label>
      <label>多个类别条件<select name="cat_mode">${options(allAny,category.combine||"ALL")}</select></label>
    </div>
    <label id="combine-field">数值与类别两组条件<select name="combine">${options(allAny,p.combine||"","请明确组合方式")}</select></label>`;
  }
  function syncConditions(){
    const f=$("#import-form"),n=$$(".predicate",f).length;
    const mode=val(f,"category_mode");
    for(const [selector,show] of [["#mode-field",n>1],["#quality-group",n>0],["#category-list",mode==="LIST"],
      ["#category-ref",mode==="REFERENCE"],["#combine-field",n>0&&mode!=="NONE"]]){
      const box=$(selector);
      box.hidden=!show;
      $$("input,textarea,select",box).forEach(el=>el.disabled=!show);
    }
    f.elements.combine.required=n>0&&mode!=="NONE";
  }
  function bindConditions(){
    $("#import-form [name=category_mode]").onchange=syncConditions;
    syncConditions();
  }
  on("add-test",()=>{append("#predicates",conditionBlock());syncConditions();});
  on("add-quality",()=>append("#qualities",qualityBlock()));
  function collectConditions(form,back=false){
    const f=readForm(form),p=flow.plan;
    p.predicates=$$(".predicate",form).map(el=>({column:val(el,"column"),operator:val(el,"operator"),threshold:val(el,"threshold")}));
    p.numeric_mode=f.numeric_mode||"ALL";
    p.quality=p.predicates.length?$$(".quality",form).map(el=>{
      const scope=val(el,"scope");
      return {column:val(el,"column"),pass_token:val(el,"pass_token")||null,fail_token:val(el,"fail_token")||null,measures:scope?[scope]:[]};
    }):[];
    flow.catMode=f.category_mode;
    p.category=f.category_mode==="LIST"?{kind:"LIST",label:f.label.trim(),definition:f.definition.trim(),source:f.source.trim(),
      release:f.release.trim(),members:f.members}:f.category_mode==="REFERENCE"?{kind:"REFERENCE",reference:f.reference,
      categories:f.categories.split(/\r?\n/).filter(Boolean),combine:f.cat_mode}:null;
    p.combine=p.category&&p.predicates.length?f.combine:null;
    if(back)return;
    if(!p.predicates.length&&!p.category)throw new GDProblem("CONDITION_REQUIRED");
    if(p.quality.some(q=>q.pass_token===q.fail_token))throw new GDProblem("QC_TOKENS");
    if(p.predicates.some(c=>!/^[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][-+]?[0-9]+)?$/.test(c.threshold)))throw new GDProblem("INVALID_THRESHOLD");
  }
  function criteria(p){
    const numeric=p.predicates.map(t=>`${t.column} ${operator(t.operator)} ${t.threshold}`).join(p.numeric_mode==="ANY"?" 或 ":" 且 ");
    const category=p.category?(p.category.kind==="LIST"?`属于 ${p.category.label}`:`类别 ${p.category.categories.join(p.category.combine==="ANY"?" 或 ":" 且 ")}`):"";
    return [numeric&&category?`(${numeric})`:numeric,category].filter(Boolean).join(p.combine==="ANY"?" 或 ":" 且 ");
  }
  function definitions(p){
    return labels([["数据表",p.name],["结果类型",p.kind],["物种",p.taxon],
      ["基因列",`${p.gene_column} · ${p.gene_definition}`],
      ["标识符",p.identity==="EXACT"?p.namespace+" · 按原样使用":`${p.namespace} → ${p.target_namespace} · ${p.mapping_source}`],
      ...p.measures.map(m=>[m.column,m.definition+(m.missing.length?`（缺失标记 ${m.missing.join("、")}）`:"")]),
      ["条件",criteria(p)],["QC 声明",p.quality.length?p.quality.map(q=>`${q.column} · 通过 ${q.pass_token??"未声明"} / 失败 ${q.fail_token??"未声明"} · 适用 ${q.measures.join("、")||"全部"}`).join("\n"):"未声明"],
      ...(p.study?[["研究",p.study]]:[]),...(p.contrast?[["比较",p.contrast]]:[]),...(p.unit?[["实验单位",p.unit]]:[]),
      ["检测范围",p.universe||"未声明"]]);
  }
  function confirmPage(){
    const p=flow.plan,pre=flow.preview;
    return h`<div class="banner">${icon("table")}即将在「${ui.overview.info.project_name}」中保存 ${num(pre.row_count)} 行、${num(pre.columns.length)} 列。原始文件不变。</div>
      ${definitions(p)}
      <details class="expand"><summary>源文件 SHA-256</summary><code>${pre.sha256}</code></details>
      <label class="check"><input required type="checkbox" name="ack">我已核对标识体系、数值定义与条件，理解筛选命中尚未经过科学验证。</label>`;
  }
  on("previous",()=>{
    if(flow.step===2)collectConditions($("#import-form"),true);
    if(flow.step===1) {
      try {collectMapping($("#import-form"));} catch {}
    }
    flow.step--;wizard();
  });
  submit("importer",async form=>{
    if(flow.step===0){
      if(!flow.file)throw new GDProblem("CHECK_FILE");
      const f=readForm(form);
      flow.format=f.format;flow.encoding=f.encoding;flow.confirmed=!!f.confirmed;
      await busy("正在读取结果表…",async()=>{
        flow.source={format:flow.format,encoding:flow.encoding,confirm_header:flow.confirmed,data:await asBase64(flow.file)};
        flow.preview=await api("preview",flow.source);
      });
      if(flow.preview.columns.length<2)throw new GDProblem("CHECK_SEPARATOR");
    }else if(flow.step===1)collectMapping(form);
    else if(flow.step===2)collectConditions(form);
    else {
      const projectId=project();
      const imported=await busy("正在逐行计算并保存到本机…",()=>api("import",{project:projectId,
        source:flow.source||null,prior:flow.prior||null,sha256:flow.preview.sha256,plan:flow.plan}));
      stopFlow();await GD.refresh(projectId);
      await GD.go("rows",imported.id);
      toast(`已保存 ${num(imported.rows)} 行，得到 ${num(imported.candidates)} 个候选。`);
      return;
    }
    flow.step++;
    wizard();
  });
  on("rows",id=>GD.go("rows",id));
  on("matched",id=>GD.go("candidates","",{filters:{dataset:id}}));
  on("definitions",id=>{
    const d=byDataset(id);
    modal("数据表与筛选声明",h`<div class="modal-body stack">${definitions(d.declarations)}
      ${labels([["保存时间",date(d.created)],["文件指纹",d.sha256],["运行标识",d.run_id],["映射指纹",d.mapping_sha256]])}
      ${jsonView("完整的声明摘要",d.declarations)}${errorBox()}</div>
      <footer class="modal-foot">${btn("导出审计包","export","down","","TABLE:"+id)}${btn("查看原始行","rows","table","primary",id)}</footer>`,{drawer:true});
  });
  function dataPage(){
    const o=ui.overview;
    set("#main",h`${nav("数据表","每次筛选单独保存，原始记录与声明均可回查。",btn("导入结果表","import","up","primary"))}
      ${o.datasets.length?h`<div class="stack">${o.datasets.map(d=>h`<section class="panel dataset-card">
        <div class="panel-head flex-wrap"><div class="row"><span class="tile-icon teal">${icon("table",20)}</span>
          <div class="grow"><h2>${d.name}</h2><small class="muted">${d.declarations.kind} · ${d.declarations.taxon} · ${date(d.created)}</small></div></div>
          <div class="actions">${btn("查看定义","definitions","settings","mini",d.id)}${btn("原始行","rows","table","mini",d.id)}</div></div>
        <div class="panel-body stack">
        <div class="criterion"><span>筛选条件</span>${criteria(d.declarations)}</div>
        <div class="dataset-stats">${[["原始记录",d.rows],["命中",d.truth.T],["未命中",d.truth.F],["未知",d.truth.U],["标识未定",d.unmapped],["QC 失败",d.qc_failed],["候选",d.candidates]].map(([k,v])=>h`<div><span>${k}</span><b>${num(v)}</b></div>`)}</div>
        <div class="between flex-wrap"><div class="actions">${link("导出审计包","export","TABLE:"+d.id,"down")}${!o.demo?link("调整条件复筛","repeat",d.id,"reset"):""}</div>
        ${link("查看本表候选","matched",d.id)}</div></div></section>`)}</div>`:
        h`<section class="panel">${empty("还没有结果表","选择一份 CSV 或 TSV，预览后再定义筛选条件。",btn("选择文件","import","up","primary"),"table")}</section>`}${GD.footnote()}`);
  }


  function rowDetail(row,d=byDataset(row.dataset)){
    const g=row.identifier, p=d.declarations;
    return h`<div class="stack detail-block">
      <div class="between flex-wrap"><h3>${d.name} · 记录 ${row.locator.logical_record}</h3>${truth(row.truth)}</div>
      <div class="caption">物理行尾 ${row.locator.physical_line_end} · ${idLabels[g.status]||g.status} · 原始标识出现 ${num(g.raw_occurrence_count)} 次</div>
      ${row.qc_failed?h`<div class="banner warn">${icon("alert")}这条记录存在声明失败的质控结果。请单独审阅，不可当作已验证的发现。</div>`:""}
      ${labels([["原始标识",raw(g.raw_identifier)],["映射到",g.mapping_targets.length?g.mapping_targets.map((v,i)=>h`${i?" / ":""}${raw(v)}`):"无唯一映射"],
        ["基因列定义",p.gene_definition],["筛选条件",criteria(p)],["检测范围",p.universe||"未声明"]])}
      ${row.numeric?h`<div><h3>数值比较</h3>${row.numeric.predicates.map((pred,i)=>{
        const t=p.predicates[i],cell=pred.cell,m=p.measures.find(x=>x.column===cell.column);
        return h`<div class="predicate-detail"><div class="between"><b>${raw(cell.column)} ${operator(t.operator)} ${t.threshold}</b>${truth(pred.truth)}</div>
        <p>${m?.definition}</p><p>原值 ${raw(cell.raw_value)} · ${statusLabels[cell.status]||cell.status} · QC ${qcLabels[pred.qc_status]||pred.qc_status}</p></div>`;
      })}</div>`:""}
      ${row.category?h`<div><div class="between"><h3>类别成员关系</h3>${truth(row.category_truth)}</div>
        <p>${p.category.label||p.category.categories.join("、")} · ${p.category.source||"绑定的注释参考"} ${p.category.release||""}</p>
        ${jsonView("查看注释、冲突与判定理由",row.category)}</div>`:""}
      <div><h3>原始单元格</h3>${labels(d.columns.map((name,i)=>[raw(name),raw(row.cells[i])]))}</div>
      ${jsonView("运行、原始行与条件记录",{run_id:d.run_id,source_sha256:d.sha256,observation:row})}
      <p class="caption">探索结果，尚未进行科学验证。</p>
    </div>`;
  }
  function rowTable(page,d) {
    if(!page.total)return empty("本次查询没有记录","请尝试其他筛选项或标识符。","","filter");
    const measures=d.declarations.measures.slice(0,3);
    return h`<div class="table-wrap"><table class="source-table"><thead><tr><th>记录</th><th>原始标识</th><th>目标标识</th>
      ${measures.map(m=>h`<th>${raw(m.column)}</th>`)}<th>QC</th><th>条件</th><th>追溯</th></tr></thead>
      <tbody>${page.items.map(r=>h`<tr tabindex="0" data-action="inspect" data-id="${r.id}"><td>${num(r.position)}</td>
        <td>${raw(r.identifier.raw_identifier)}${r.identifier.raw_occurrence_count>1?h`<small>重复 ${r.identifier.raw_occurrence_count} 行</small>`:""}</td>
        <td>${r.key?raw(r.key.identifier):badge(idLabels[r.identifier.status]||"未确定","amber")}</td>
        ${measures.map(m=>h`<td class="mono">${raw(r.cells[d.columns.indexOf(m.column)])}</td>`)}
        <td>${qcBadge(r)}</td><td>${truth(r.truth)}</td><td>${link("查看","inspect",r.id,"chevron")}</td></tr>`)}</tbody></table></div>${pager(page)}`;
  }
  on("inspect",async id=>{
    const row=await api("row",{project:project(),id});
    const canReview=ui.rows?.find(r=>r.id===id)?.candidate_id;
    modal("原始结果追溯",h`<div class="modal-body stack">${rowDetail(row)}</div>
      <footer class="modal-foot">${btn("关闭","close")}${canReview?btn("审阅候选","evidence","review","primary",canReview):""}</footer>`,{drawer:true});
  });
  async function rowsPage(id,ticket) {
    const d=byDataset(id);
    const filters=[["ALL","全部记录"],["T","命中"],["F","未命中"],["U","未知"],["QC","QC 失败"],["UNMAPPED","无唯一标识"],["AMBIGUOUS","多目标"],["REPEATED","重复行"]];
    set("#main",h`${nav(d.name,h`${num(d.rows)} 行 · ${num(d.columns.length)} 列 · ${num(d.candidates)} 个候选`,
      h`${btn("查看定义","definitions","settings","",id)}${!ui.overview.demo?btn("调整条件复筛","repeat","reset","",id):""}${btn("本表候选","matched","dna","primary",id)}`)}
      <div class="stack"><section class="panel"><div class="panel-body stack">
        <div class="between flex-wrap"><div class="criterion"><span>筛选条件</span>${criteria(d.declarations)}</div>
          ${link("导出审计包","export","TABLE:"+id,"down")}</div>
        <div class="tags">${[["T","命中",d.truth.T,"green"],["F","未命中",d.truth.F,"slate"],["U","未知",d.truth.U,"gold"],
        ["UNMAPPED","无唯一标识",d.unmapped,"quiet"],["REPEATED","重复",d.duplicates,"quiet"],["QC","QC 失败",d.qc_failed,"amber"]].map(([status,label,count,tone])=>h`<button data-action="row-filter" data-id="${status}">${badge(label+" "+num(count),tone)}</button>`)}</div></div></section>
        <section class="panel"><div class="panel-head flex-wrap"><h2>原始记录 <small id="total"></small></h2>
          ${GD.filters(filters,{datasets:false,placeholder:"原始或目标标识符"})}</div><div id="list"></div></section></div>
          ${GD.footnote()}`);
    ui.filters.dataset=id;
    let serial=0;
    ui.loadPage=async scroll=>{
      const seq=++serial;
      const page=await api("rows",{project:project(),...ui.filters,dataset:id});
      if(ticket!==ui.view||seq!==serial)return;
      ui.rows=page.items;set("#total",num(page.total));set("#list",rowTable(page,d));
      if(scroll)window.scrollTo(0,0);
    };
    GD.bindFilters(ui.loadPage);
    await ui.loadPage();
  }
  on("row-filter",id=>{ui.filters.status=id;ui.filters.offset=0;$("select[name=status]").value=id;return ui.loadPage(false);});
  Object.assign(GD,{rowsPage,dataPage,rowDetail,criteria,importTable:startWizard});

})();
