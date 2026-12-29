(function app(){
  "use strict";

  const {h,$,$$,set,icon,num,date,api,ui,on,submit,toast,fail,busy,modal,close,options,btn,link,
    primary,iconbtn,badge,decision,empty,raw,nav,pager,errorBox,labels,readForm,byDataset,project,guarded}=GD;
  const mainPages = [
    ["home","项目概览","dashboard"],["data","数据表","database"],["candidates","候选基因","dna"],
    ["review","证据审阅","review"],["reports","决策报告","report"]
  ];
  const extraPages=[["settings","项目设置","settings"],["help","使用指南","help"]];
  const names=Object.fromEntries([...mainPages,...extraPages]);
  const parents = {rows:"data",evidence:"review",report:"reports"};
  const subtitles={rows:"原始行与条件",evidence:"候选详情",report:"报告详情"};
  const allProjects=async()=>{ui.projects=(await api("projects")).projects;};
  async function refresh(id=project()){
    ui.overview=await api("overview",{project:id});
  }
  function shell() {
    const o=ui.overview;
    const section=parents[ui.page]||ui.page;
    const counts={data:o.datasets.length,candidates:o.counts.candidates,reports:o.recent.total};
    const item=([id,title,symbol])=>h`<button class="nav-item ${id===section?"active":""}" data-action="nav" data-id="${id}" ${id===section?h`aria-current="page"`:""}>
      ${icon(symbol,19)}<span>${title}</span>${counts[id]?h`<small>${num(counts[id])}</small>`:""}</button>`;
    set("#app",h`<aside id="side">
      <div class="brand"><img src="mark.svg" width="32" height="32" alt=""><strong>GeneDecision</strong></div>
      <div class="side-group">
        <button class="project-switch" data-action="projects" title="切换项目">
          <span class="project-avatar">${icon(o.demo?"flask":"folder",18)}</span>
          <span class="project-name"><small>${o.demo?"合成示例":"当前项目"}</small><b>${o.info.project_name}</b></span>${icon("switch",16)}
        </button>
      </div>
      <div class="side-label">工作空间</div>
      <nav>${mainPages.map(item)}</nav>
      <div class="side-bottom">
        <nav>${extraPages.map(item)}</nav>
        <div class="offline">${icon("shield",18)}<span>本地工作台</span><small>v${ui.version}</small></div>
      </div>
    </aside>
    <div class="side-backdrop" data-action="toggle" role="presentation"></div>
    <section id="workspace">
      <header class="bar">
        <div class="trail">${iconbtn("收起或展开侧栏","toggle","panel")}<span class="vline"></span>
          <button data-action="projects" class="crumb">${o.info.project_name}</button>${icon("chevron",13)}
          <button data-action="nav" data-id="${section}" class="crumb current">${names[section]}</button>
          ${parents[ui.page]?h`${icon("chevron",13)}<span class="crumb-detail">${subtitles[ui.page]}</span>`:""}
        </div>
        <div class="bar-end"><span class="private">${icon("lock",14)}仅本机</span>
        <span class="vline"></span>${iconbtn("使用指南","nav","help","help")}</div>
      </header>
      <main id="main" tabindex="-1"></main>
    </section>`);
    document.body.classList.remove("mobile-menu");
  }
  async function go(page="home",id="",opts={}){
    if (ui.dirty && !opts.force) {
      return GD.leaveReview(()=>go(page,id,{...opts,force:true}));
    }
    close();
    ui.dirty=false;
    ui.reviewState=null;
    ui.page=page;
    ui.detail=id;
    const ticket=++ui.view;
    ui.filters={offset:0,search:"",status:"ALL",dataset:null,...opts.filters};
    if(opts.project) await refresh(opts.project);
    if(ticket!==ui.view)return;
    shell();
    const render={home,data:GD.dataPage,rows:GD.rowsPage,candidates:list,review:list,reports:GD.reportsPage,
      evidence:GD.evidencePage,report:GD.reportPage,settings,help};
    if(!render[page])return;
    await render[page](id,ticket);
    if(ticket===ui.view) {
      $("#main").focus({preventScroll:true});
      window.scrollTo(0,0);
    }
  }
  on("nav",id=>go(id));
  on("home",()=>go());
  on("toggle",()=>document.body.classList.toggle(matchMedia("(max-width: 800px)").matches?"mobile-menu":"collapsed"));
  on("projects",async()=>{
    await allProjects();
    modal("切换项目",h`<div class="modal-body project-list">
      ${ui.projects.map(p=>h`<button type="button" data-action="switch" data-id="${p.id}" class="project-choice ${project()===p.id?"chosen":""}">
        <span class="tile-icon ${p.demo?"gold":"mint"}">${icon(p.demo?"flask":"folder",20)}</span>
        <span class="grow"><b>${p.info.project_name} ${p.demo?badge("合成示例","amber"):""}</b>
          <small>${num(p.datasets)} 次筛选 · ${num(p.candidates)} 个候选 · ${num(p.reports)} 份报告</small></span>${project()===p.id?icon("check"):icon("chevron",16)}</button>`)}
      ${errorBox()}</div><footer class="modal-foot">${btn("新建项目","create","plus","primary")}</footer>`);
  });
  on("switch",id=>go("home","",{project:id}));
  const fields=[
    ["organism","物种","与表中物种声明分开记录"],["disease","疾病或研究背景","研究所处的情境"],
    ["tissue","组织或模型","样本、模型或组织"],["phenotype","目标表型","关注的表型或结局"],
    ["drug_or_treatment","处理条件","处理、干预或对照条件"]
  ];
  function projectForm(edit=false,after="home"){
    const info=edit?ui.overview.info:{};
    const val=k=>info[k]==="UNKNOWN"?"":info[k]||"";
    modal(edit?"编辑项目信息":"新建项目",h`<form data-form="project" data-mode="${edit?"edit":"new"}" data-after="${after}" autocomplete="off">
      <div class="modal-body stack"><label>项目名称 <em>必填</em><input name="project_name" required maxlength="500" data-focus value="${info.project_name||""}" placeholder="为本地项目命名"></label>
      <label>研究问题<textarea name="research_question" rows="3" maxlength="32000" placeholder="这次想通过已有结果回答什么问题？">${val("research_question")}</textarea></label>
      <div class="form-grid">${fields.map(([key,title,ph])=>h`<label>${title}<input name="${key}" maxlength="500" value="${val(key)}" placeholder="${ph}"></label>`)}</div>
      <div class="caption">${icon("lock",15)}<span>只保存在本机。留空的研究信息会标为未知。${edit?"已有报告保留当时的项目背景。":"项目中不会加入示例记录。"}</span></div>
      ${errorBox()}</div><footer class="modal-foot">${btn("取消","close")}${primary(edit?"保存更改":after==="import"?"创建并导入":"创建项目",edit?"save":"plus")}</footer></form>`);
  }
  on("create",id=>{
    if (ui.dirty) return GD.leaveReview(()=>projectForm(false,id||"home"));
    projectForm(false,id||"home");
  });
  on("edit-project",()=>projectForm(true));
  submit("project",async form=>{
    const info=Object.fromEntries(Object.entries(readForm(form)).map(([k,v])=>[k,v.trim()||"UNKNOWN"]));
    if(!form.elements.project_name.value.trim())return toast("请填写项目名称。","error");
    const edit=form.dataset.mode==="edit";
    const after=form.dataset.after;
    await busy("正在保存项目…",async()=>{
      const result=await (edit?api("update",{project:project(),revision:ui.overview.revision,info}):api("create",info));
      await allProjects();
      await go(edit?"settings":"home","",{project:result.id});
    });
    if(after==="import") GD.importTable();
    else if(after==="add") addCandidate();
    else toast(edit?"项目已更新，历史报告保持不变。":"项目已创建");
  });
  function addCandidate() {
    if(ui.overview.demo) return projectForm(false,"add");
    modal("手动添加候选",h`<form data-form="target" autocomplete="off"><div class="modal-body stack">
      <p class="caption">手动候选不会被计为筛选命中。相同物种、标识体系、标识符的记录会归入同一候选。</p>
      <label>基因标识符<input data-focus required maxlength="500" name="identifier" placeholder="输入精确的标识符"></label>
      <div class="form-grid"><label>物种<input required maxlength="500" name="taxon" placeholder="与数据表声明一致"></label>
      <label>标识体系<input required maxlength="500" name="namespace" placeholder="例如 HGNC symbol"></label></div>${errorBox()}</div>
      <footer class="modal-foot">${btn("取消","close")}${primary("添加并审阅","plus")}</footer></form>`);
  }
  on("add-target",addCandidate);
  submit("target",async form=>{
    const result=await api("add_target",{project:project(),...readForm(form)});
    await refresh();
    await go("evidence",result.id);
  });
  function mainActions(){
    return h`${ui.overview.demo?btn("新建项目","create","plus"):btn("添加候选","add-target","plus")}${btn("导入结果表","import","up","primary")}`;
  }
  function card(number,label,note,symbol,tone,action,id){
    return h`<button type="button" class="metric" data-action="${action}" data-id="${id}">
      <span class="metric-head"><span>${label}</span><span class="metric-icon ${tone}">${icon(symbol,18)}</span></span>
      <strong>${num(number)}</strong><span class="metric-note">${note}</span></button>`;
  }
  function distribution(o) {
    return h`<section class="panel distributions"><div class="panel-head"><h2>最近筛选结果</h2>${link("全部数据表","nav","data")}</div>
      <div class="legend"><span><i class="dot t"></i>命中</span><span><i class="dot f"></i>未命中</span><span><i class="dot u"></i>未知</span></div>
      <div class="distribution-list">${o.datasets.slice(-3).map(d=>{
        const {T,F,U}=d.truth;
        return h`<button class="distribution-row" data-action="rows" data-id="${d.id}">
          <span class="between"><strong>${d.name}</strong><span>${num(d.rows)} 行</span></span>
          <svg role="img" viewBox="0 0 100 8" preserveAspectRatio="none" aria-label="命中 ${T} 行，未命中 ${F} 行，未知 ${U} 行">
            <rect class="t" width="${100*T/d.rows}" height="8"/><rect class="f" x="${100*T/d.rows}" width="${100*F/d.rows}" height="8"/><rect class="u" x="${100*(T+F)/d.rows}" width="${100*U/d.rows}" height="8"/></svg>
          <span class="bar-counts"><span>命中 <b>${num(T)}</b></span><span>未命中 <b>${num(F)}</b></span><span>未知 <b>${num(U)}</b></span></span>
        </button>`;
      })}</div></section>`;
  }
  function progress(o){
    const total=o.counts.candidates, done=o.counts.reviewed, fraction=total?done/total:0;
    const pct=Math.round(fraction*100);
    return h`<section class="panel progress-panel"><div class="panel-head"><h2>审阅进度</h2>${link("去审阅","nav","review")}</div>
      <div class="progress-content">
        <div class="ring">
          <svg viewBox="0 0 120 120" aria-hidden="true">
            <circle cx="60" cy="60" r="50" fill="none" stroke="#e8efee" stroke-width="11"/>
            ${done?h`<circle cx="60" cy="60" r="50" fill="none" stroke="#148477" stroke-width="11" stroke-linecap="round"
              transform="rotate(-90 60 60)" stroke-dasharray="${314.159*fraction} 315"/>`:""}
          </svg><div><strong>${pct}<small>%</small></strong><span>已出报告</span></div>
        </div>
        <div class="progress-numbers">
          <div><i class="dot t"></i><span>已有报告</span><strong>${num(done)}</strong></div>
          <div><i class="dot f"></i><span>待完成</span><strong>${num(total-done)}</strong></div>
          <button data-action="flagged"><i class="dot u"></i><span>含 QC 失败</span><strong>${num(o.counts.flagged)}</strong></button>
        </div>
      </div>
    </section>`;
  }
  async function home(_,ticket){
    const o=ui.overview, has=o.datasets.length||o.counts.candidates;
    const page=has?await api("candidates",{project:o.id,limit:6}):null;
    if(ticket!==ui.view)return;
    const sum=key=>o.datasets.reduce((n,d)=>n+d[key],0);
    set("#main",h`${nav(h`项目概览 ${o.demo?badge("合成示例","gold"):""}`,
      o.demo?"这里展示虚构的筛选与审阅记录。新建项目即可开始自己的研究。":o.info.research_question==="UNKNOWN"?"已保存到本机。筛选结果仅供探索，尚未经过科学验证。":o.info.research_question,mainActions())}
      ${has?h`<div class="metrics">
        ${card(o.datasets.length,"筛选记录",h`共 ${num(sum("rows"))} 行，含复筛`,"database","teal","nav","data")}
        ${card(o.counts.candidates,"候选基因","按完整标识去重","dna","indigo","nav","candidates")}
        ${card(o.counts.candidates-o.counts.reviewed,"待完成审阅",h`已有 ${num(o.counts.reviewed)} 个候选出具报告`,"review","gold","pending-reviews","")}
        ${card(o.recent.total,"决策报告","保留历次评审版本","report","blue","nav","reports")}
      </div>
      <div class="dashboard-grid">${o.datasets.length?distribution(o):h`<section class="panel">${empty("尚未导入结果表","可继续手动审阅候选，或导入已分析的结果。",btn("导入结果表","import","up"),"database")}</section>`}
      ${progress(o)}</div>
      <section class="panel"><div class="panel-head"><h2>候选基因 <small class="plain-note">按标识符排列</small></h2>${link("查看全部","nav","candidates")}</div>${candidateTable(page,false)}</section>`:
      h`<section class="panel welcome"><div><span class="tile-icon mint">${icon("table",25)}</span><h2>从第一张结果表开始</h2>
      <p>导入已分析的 CSV 或 TSV，指定基因列和测量定义，按你填写的条件筛选。也可以直接添加一个候选，整理手头的证据。</p>
      <div class="actions">${btn("导入结果表","import","up","primary")}${btn("手动添加候选","add-target","plus")}</div></div>
      <ol class="mini-guide"><li>明确标识符和条件</li><li>核对命中行与未知值</li><li>确认假设并审阅证据</li><li>保存带出处的决策报告</li></ol></section>`}
      ${footnote()}`);
  }


  function footnote() {
    return h`<p class="footnote">${icon("circle",14)}筛选与决策辅助均未经科学验证。未观察到记录不代表阴性，表数不代表独立重复。</p>`;
  }
  function candidateTable(page,reviewing) {
    if(!page.total)return empty("没有符合条件的候选","可查看原始行与无法映射的标识，或更改当前筛选。",btn("查看数据表","nav","database","","data"),"dna");
    return h`<div class="table-wrap"><table><thead><tr><th>基因标识符</th><th>命中表 / 观察表</th><th>命中 / 总行数</th><th>需留意</th><th>审阅状态</th><th class="end">${reviewing?"操作":""}</th></tr></thead>
    <tbody>${page.items.map(c=>h`<tr tabindex="0" data-action="evidence" data-id="${c.id}">
      <td><div class="identifier">${raw(c.identifier)}</div><small class="truncate">${c.namespace} · ${c.taxon}</small></td>
      <td>${c.observed?h`<span class="ratio">${num(c.matched_tables)} <span>/ ${num(c.seen_tables)}</span></span>`:badge("手动添加","slate")}</td>
      <td><span class="ratio">${num(c.matches)} <span>/ ${num(c.observed)}</span></span></td>
      <td><span class="tags">${c.failed?badge(`QC 失败 ${num(c.failed)}`,"amber"):""}${c.unknowns?badge(`未知 ${num(c.unknowns)}`,"slate"):""}${c.repeated?badge("重复行","quiet"):""}${!(c.failed||c.unknowns||c.repeated)?h`<span class="muted">—</span>`:""}</span></td>
      <td>${c.decision?decision(c.decision):c.draft_version?badge("草稿","gold",true):decision(null)}
        ${c.decision&&c.report_revision!==ui.overview.revision?h`<small>项目有更新</small>`:""}</td>
      <td class="end">${reviewing?link(ui.overview.demo?"查看":"审阅","evidence",c.id,"chevron"):icon("chevron",16)}</td>
    </tr>`)}</tbody></table></div>`;
  }
  function filters(statuses,{datasets=true,placeholder="搜索基因标识符",target="browse"}={}){
    const f=ui.filters;
    return h`<form class="filters" data-form="${target}" autocomplete="off"><label class="search">${icon("search",17)}
      <input type="search" name="search" value="${f.search}" maxlength="500" aria-label="${placeholder}" placeholder="${placeholder}"></label>
      ${datasets?h`<select name="dataset" aria-label="数据表">${options(ui.overview.datasets.map(d=>[d.id,d.name]),f.dataset,"全部数据表")}</select>`:""}
      ${statuses?h`<select name="status" aria-label="筛选状态">${options(statuses,f.status)}</select>`:""}
      <button type="submit" class="btn mini">查询</button></form>`;
  }
  function bindFilters(fn) {
    const form=$("form.filters");
    if(!form)return;
    let debounce;
    function update(){
      if (!form.isConnected)return;
      const data=readForm(form);
      ui.filters={...ui.filters,...data,offset:0};
      if(!ui.filters.dataset)ui.filters.dataset=null;
      return fn();
    }
    form.addEventListener("change",e=>{if(e.target.tagName==="SELECT")guarded(update);});
    form.addEventListener("input",e=>{
      if(e.target.type!=="search"||e.isComposing)return;
      clearTimeout(debounce);
      debounce=setTimeout(()=>guarded(update),230);
    });
    form.addEventListener("compositionend",()=>guarded(update));
    submit(form.dataset.form,update);
  }
  on("page",id=>{ui.filters.offset=Number(id);return ui.loadPage(true);});
  on("pending-reviews",()=>go("review","",{filters:{status:"PENDING"}}));
  on("flagged",()=>go("candidates","",{filters:{status:"QC"}}));
  async function list(_,ticket){
    const reviewing=ui.page==="review";
    const statuses=[["ALL","全部候选"],["PENDING","待完成审阅"],["NEW","尚未开始"],["DRAFT","已存草稿"],["REVIEWED","已有报告"],
      ["QC","包含 QC 失败行"],["UNKNOWN","包含未知行"],["SINGLE","仅一表命中"],["MULTIPLE","多表命中"],["MANUAL","手动添加"]];
    set("#main",h`${nav(reviewing?"证据审阅":"候选基因",
      reviewing?"选择候选，核对所有关联行，再为明确的假设记录判断。":"任一表有命中且标识符唯一可确定，就进入并集。按标识符排列，不按证据强弱排序。",
      h`${!reviewing&&ui.overview.counts.candidates?btn("导出全部候选","export","down","","CANDIDATES"):""}${ui.overview.demo?btn("新建项目","create","plus","primary"):btn("添加候选","add-target","plus","primary")}`)}
      <section class="panel"><div class="panel-head flex-wrap"><h2>${reviewing?"审阅队列":"候选清单"} <small id="total"></small></h2>${filters(statuses)}</div>
      <div id="list"></div></section>
      <p class="caption">源文件内容完全相同的复筛只计一张表，各次筛选行均保留。表数不代表独立研究数。</p>${footnote()}`);
    let serial=0;
    ui.loadPage=async scroll=>{
      const version=++serial;
      const page=await api("candidates",{project:project(),...ui.filters});
      if(ticket!==ui.view||version!==serial)return;
      set("#total",num(page.total));
      set("#list",h`${candidateTable(page,reviewing)}${page.total?pager(page):""}`);
      if(scroll)window.scrollTo(0,0);
    };
    bindFilters(ui.loadPage);
    await ui.loadPage();
  }
  function settings(){
    const o=ui.overview;
    set("#main",h`${nav("项目设置","管理项目背景、校验记录并生成本地备份。",o.demo?btn("新建项目","create","plus","primary"):btn("编辑项目信息","edit-project","edit"))}
    <div class="settings-grid"><section class="panel"><div class="panel-head"><h2>项目背景</h2>${o.demo?badge("只读示例","gold"):""}</div>
    <div class="panel-body">${labels([["项目名称",o.info.project_name],["研究问题",o.info.research_question],...fields.map(([k,l])=>[l,o.info[k]])].map(([k,v])=>[k,v==="UNKNOWN"?"未填写":v]))}</div></section>
    <div class="stack"><section class="panel"><div class="panel-head"><h2>本地保存</h2>${icon("shield")}</div>
      <div class="panel-body stack"><p>数据保存在所选工作目录。Mac 应用在同级 Projects 文件夹内保存。备份只含当前项目，包括原始数据、草稿和历史报告。</p>
      <div class="banner warn">${icon("alert")}导出与备份含研究材料，未加密。请保存在受保护的本机位置，勿上传或同步。</div>
      <div class="actions">${btn("备份当前项目","export","save","primary","BACKUP")}${btn("校验项目","verify","shield")}</div>
      ${GD.native?btn("打开本地项目文件夹","show-folder","folder"):""}</div></section>
      <section class="panel"><div class="panel-body"><h3>历史记录</h3><p>重新筛选会新增一份记录。修改项目背景不会改写已有报告。草稿只保留最新保存的版本。</p>${link("了解保存和恢复","nav","help")}</div></section></div></div>`);
  }
  function help(){
    const guide=[
      ["准备已分析的表格","使用含表头的 CSV 或 TSV，每行代表一条结果。支持 UTF-8、带 BOM 的 UTF-16。单表最多 24 MiB、5 万行、100 万个单元格。原始测序文件需要先在专用工具中处理。"],
      ["定义基因与条件","选择基因列并填写标识体系和物种。仅当表中标识符已是目标体系时才声明原样使用。映射表使用两列、制表符分隔、无表头，保留一对多。比较基于原始数值尺度，阈值需自行提供。"],
      ["核对未知与质控","T 表示按声明命中，F 表示未命中，U 表示信息不足。类别名单只提供正面注释，缺项仍为未知。QC 缺失与声明失败各自保留，不改变可比较数值。全部条件中有一项为 F 即 F，任一条件中有一项为 T 即 T，其余按三值逻辑保留未知。"],
      ["审阅候选","候选按物种、标识体系和标识符汇总。多表以并集显示，无需在每张表都命中。完全相同的源文件不会自动算作不同来源。也可以手动添加候选。请查看反例、未命中和未知记录，选择要评审的证据。"],
      ["填写科研判断","每条证据单独填写支持方向、直接性、设计、机制相关性和判断依据。来源分组、对照和情境声明需要有依据；没有依据的选项保持未知。公开文献仅在本地手动摘录，程序不向外部服务发送关键词或文件。"],
      ["解释报告","确认假设和证据范围后，已有定性规则给出研究优先级、风险和信息缺口。结果并非基因排名或临床指导。每次保存生成一个新版本；再次编辑时请重新核对假设与判断。"],
      ["导出与恢复","项目设置可生成只含本项目的备份，导出放在工作目录的 Exports 文件夹中。Mac 版可从文件菜单将本机可信备份恢复到新目录。终端版用 genedecision --restore 备份目录 --workspace 新目录。保留备份和 manifest.json 原样。"],
      ["保护本地资料","原始文件、候选清单、报告和备份均可能含敏感内容。请使用非同步目录并保护设备，勿上传 GitHub。项目校验核对重算与快照一致性，无法验证原始研究是否可靠。"]
    ];
    set("#main",h`${nav("使用指南","从一张结果表到可追溯报告。",btn("打开合成示例","example","flask"))}
      <section class="panel guide">${guide.map(([title,text],i)=>h`<article><span>${String(i+1).padStart(2,"0")}</span><div><h3>${title}</h3><p>${text}</p></div></article>`)}</section>`);
  }
  on("example",async()=>go("home","",{project:(await api("example")).current}));
  on("verify",async()=>{
    const result=await busy("正在核对源文件、全部结果行和报告快照…",()=>api("verify",{project:project()}));
    modal("校验通过",h`<div class="modal-body stack"><div class="banner">${icon("shield")}已保存记录与本次重算一致。</div>
      ${labels([["筛选记录",num(result.datasets)],["结果行（含复筛）",num(result.rows)],["决策报告",num(result.reports)]])}
      <p>校验检查内容一致性，不验证科学结论或数据真实性。</p></div><footer class="modal-foot">${btn("完成","close","","primary")}</footer>`);
  });
  on("export",async id=>{
    const [kind,key]=id.split(":");
    const data=await busy("正在本地校验并导出…",()=>api("export",{kind,project:project(),id:key||null}));
    ui.exportPath=data.folder;
    modal("已导出到本机",h`<div class="modal-body stack"><p>文件已保存至工作目录下的文件夹</p>
      <div class="file-path">${icon("folder")}<code>${data.folder}</code></div>
      <div class="small-list">${data.files.slice(0,10).map(f=>h`<span>${icon("report",14)}${f}</span>`)}</div>
      ${kind==="REPORT"?h`<p>打开 brief.html 查看或打印摘要。report.html 可查完整报告，report.json 保留评审快照。</p>`:""}
      ${kind==="BACKUP"?h`<p>恢复时选择整个备份文件夹。请保留其中所有文件。</p>`:""}
      <div class="banner warn">${icon("lock")}导出包含本地资料，未加密，请勿上传或公开分享。</div>${errorBox()}</div>
      <footer class="modal-foot">${GD.native?btn("在访达中显示","reveal","folder"):""}${btn("完成","close","","primary")}</footer>`);
  });
  on("reveal",()=>window.webkit.messageHandlers.reveal.postMessage(ui.exportPath));
  on("show-folder",()=>window.webkit.messageHandlers.reveal.postMessage(""));
  Object.assign(GD,{go,refresh,filters,bindFilters,footnote,projectForm});
  async function start(){
    try{
      const boot=await api("start");
      ui.version=boot.version;
      ui.projects=boot.projects;
      await go("home","",{project:boot.current});
    }catch(e){
      set("#app",h`<div class="splash"><img src="mark.svg" width="40" alt=""><h2>工作台未能打开</h2><p>${e instanceof GD.GDProblem?e.message:"请重新打开本地应用。"}</p>${btn("重试","retry","reset")}</div>`);
    }
  }
  on("retry",start);
  start();

})();
