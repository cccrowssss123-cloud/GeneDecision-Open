(function GeneDecision(){
  "use strict";
  const $ = (selector, node=document) => node.querySelector(selector);
  const $$ = (selector, node=document) => [...node.querySelectorAll(selector)];
  class Markup {
    constructor(value) { this.value = value; }
  }
  function escape(value) {
    if (value instanceof Markup) return value.value;
    if (Array.isArray(value)) return value.map(escape).join("");
    if (value == null || value === false) return "";
    return String(value).replace(/[&<>"']/g, s => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[s]);
  }
  const h = (strings,...values) => new Markup(strings.reduce((s,t,i) => s + t + escape(values[i]),""));
  const set = (el, value) => { (typeof el === "string" ? $(el) : el).innerHTML = escape(value); };
  const paths = {
    dashboard:"M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z",
    table:"M3 5q0-1 2-1h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2z M3 9h18 M3 14.5h18 M9 9v11",
    layers:"m12 3 10 5-10 5L2 8z M2 12l10 5 10-5 M2 16l10 5 10-5",
    database:"M4 6a8 3.5 0 1 0 16 0A8 3.5 0 1 0 4 6M4 6v12c0 4.6 16 4.6 16 0V6M4 12c0 4.6 16 4.6 16 0",
    dna:"M5 3c0 12 14 6 14 18M19 3c0 12-14 6-14 18M6 7h12M6 17h12M9 10h6m-6 4h6",
    review:"M15 5h3a2 2 0 0 1 2 2v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a2 2 0 0 1 2-2h3M9 3h6v4H9z M8 14l3 3 5-6",
    report:"M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6m-6 4h4",
    help:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9.5 9a2.6 2.6 0 1 1 4 2.2Q12 12 12 14M12 17h.01",
    settings:"M4 6h5m4 0h7M4 12h10m4 0h2M4 18h2m4 0h10M13 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M10 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
    shield:"m12 2 8 3v6c0 5-4.2 8.8-8 11-3.8-2.2-8-6-8-11V5z M8.5 11.5l2.5 2.6 4.8-5",
    plus:"M12 5v14M5 12h14", up:"M12 16V4M7 9l5-5 5 5M4 15v5h16v-5",
    down:"M12 4v12m-5-5 5 5 5-5M4 15v5h16v-5", chevron:"m9 5 7 7-7 7",
    back:"m14 5-7 7 7 7", next:"M4 12h16m-6-6 6 6-6 6", caret:"m6 9 6 6 6-6",
    switch:"m8 8 4-4 4 4m0 8-4 4-4-4", close:"M6 6l12 12M6 18 18 6",
    folder:"M3 5h7l2 2h9v12H3z M3 10h18", lock:"M6 10h12v10H6z M8 10V7a4 4 0 0 1 8 0v3 M12 14v2",
    search:"M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0M15 15l6 6",
    circle:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 8v5m0 3h.01",
    check:"m4 12 5 5L20 6", alert:"M12 3 2 20h20L12 3z M12 9v5m0 3h.01",
    filter:"M3 5h18l-7 8v6l-4 2v-8z", edit:"m15 5 4 4M5 15 17 3l4 4L9 19l-5 1z",
    history:"M4 11a8 8 0 1 1 1.7 7M4 11V5m0 6h6M12 7v5l3 2",
    save:"M4 3h13l4 4v14H4z M8 3v6h8V3 M8 21v-8h9v8",
    chart:"M4 18v-5m6 5V6m6 12V9m5 12H2", panel:"M3 4h18v16H3zM9 4v16",
    flask:"M9 3h6M10 3v6L4 19q-.5 2 2 2h12q2.5 0 2-2L14 9V3M8 13h8",
    note:"M5 4h14v11l-5 5H5z M14 20v-5h5M8 8h8m-8 4h5",
    reset:"M4 11A8 8 0 1 1 5 17M4 11V4m0 7h7",
    dots:"M5 12h.01M12 12h.01M19 12h.01",
    book:"M12 6C8 3 5 4 2 5v14c3-1 6-2 10 1 4-3 7-2 10-1V5c-3-1-6-2-10 1v14",
    expand:"m14 3 7 0v7M21 3l-8 8M10 21H3v-7m0 7 8-8",
    arrowleft:"M20 12H4m6-6-6 6 6 6"
  };
  const icon = (name,size=18) => h`<svg class="icon" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${name==="dots"?3:1.7}" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"></path></svg>`;
  const num = value => Number(value||0).toLocaleString("zh-CN");
  const date = value => value ? new Date(value).toLocaleString("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}) : "—";
  const msg = {
    UNAUTHORIZED:"当前会话已失效。请重新启动 GeneDecision。",
    INVALID_REQUEST:"请检查必填字段、列名、输入长度和选项。", LOCAL_REQUEST_FAILED:"处理未完成。请检查输入后重试。",
    REQUEST_TOO_LARGE:"请求过大，请缩小文件或引用列表。", RESPONSE_TOO_LARGE:"显示内容过大，请减少每次选择的行数。",
    INVALID_JSON:"无法识别输入内容。", NOT_FOUND:"找不到这条记录，请重新打开项目。",
    CHECK_PROJECT:"请填写研究问题，或将此项留空。", WORKSPACE_BUSY:"有另一项任务正在运行，请稍后重试。",
    DATABASE_UNAVAILABLE:"无法写入项目。请检查文件权限和可用空间。", LOCAL_STORAGE_ERROR:"无法访问项目目录。请检查权限和可用空间。",
    SNAPSHOT_DAMAGED:"保存的记录未通过一致性检查。请保留当前目录，使用可信备份恢复。", EXAMPLE_READ_ONLY:"合成示例仅供查看，请新建项目后操作。",
    PROJECT_CHANGED:"项目内容已经变化，请重新打开后核对证据再保存。", DRAFT_CONFLICT:"另一个窗口已更改这份草稿。请先保留本页文字，再重新打开。",
    CHECK_SEPARATOR:"只读取到一列，请检查逗号或制表符的选择。", CHECK_FILE:"请选择本机的 CSV 或 TSV 结果表。", INVALID_FILE:"无法读取文件，请重新选择。",
    BYTE_LIMIT:"文件超过 24 MiB。请使用已汇总的结果表。", ROW_LIMIT:"最多支持 50,000 条记录。", CELL_LIMIT:"最多支持 100 万个单元格和 2,000 列。",
    EMPTY_FILE:"文件是空的。", EMPTY_TABLE:"表头下没有数据行。", DUPLICATE_HEADER:"列名重复。请使用不同的表头。", MISSING_HEADER:"请确保每一列都有列名。",
    POSSIBLE_MISSING_HEADER:"首行含数字。确认首行是表头后，请勾选表头确认。", MALFORMED_ROW_WIDTH:"这一行的列数与表头不一致，请检查分隔符或引号。",
    MALFORMED_QUOTING:"引号不配对，或单元格超过读取限制。", INVALID_ENCODING:"文本编码不符，请切换编码或另存为 UTF-8。",
    INVALID_PLAN:"请检查数据表名称、物种、标识体系、列定义和比较条件。", COLUMN_NOT_FOUND:"指定列不存在，请重新选列。",
    MAPPING_CONFLICT:"原样使用标识符时，请清空外部映射设置。", MAPPING_INCOMPLETE:"请提供两列映射、目标标识体系和映射来源。",
    INVALID_MAPPING_ROW:"映射每行应为两个非空标识符，中间用制表符分隔。不要包含表头。", INVALID_MEMBER_ROW:"类别名单每行只填一个标识符。",
    MEMBERS_REQUIRED:"请填写类别成员名单。", CONDITION_REQUIRED:"请明确设置至少一项数值条件或类别条件。", COMBINATION_REQUIRED:"请指定数值和类别条件如何组合。",
    INVALID_THRESHOLD:"阈值需为有限的十进制数，可用科学计数法。", COLUMN_CONFLICT:"基因列和测量列不能重复，同一测量列只需定义一次。",
    MEASUREMENT_REQUIRED:"请为条件选择已定义的测量列。", QC_TOKENS:"QC 通过值和失败值必须不同，至少填写一项。",
    QC_REQUIRES_NUMERIC:"QC 声明需要至少一项数值条件。", INVALID_QC_SCOPE:"请检查质控声明适用的测量列。",
    INVALID_DECLARATIONS:"列、缺失标记或来源声明不符合要求，请检查重复项和空值。", SOURCE_CHANGED:"文件已变化，请重新预览。",
    DUPLICATE_RUN:"这张表和同一筛选方案已经保存，可在数据表中查看。", EVALUATION_LIMIT:"选中行数与测量列或条件数的乘积不能超过 15 万。",
    INVALID_ANNOTATION_REFERENCE:"类别参考文件未通过格式或内容校验。", LOCAL_USE_DISALLOWED:"参考文件声明不允许本地使用。",
    HYPOTHESIS_UNCONFIRMED:"请阅读并确认本次使用的完整假设。", SCOPE_UNCONFIRMED:"请核对纳入和未纳入的证据范围。",
    REVIEWER_REQUIRED:"请填写评审人。", EVIDENCE_REQUIRED:"请先纳入一条结果行或添加资料。",
    RATIONALE_REQUIRED:"每条证据都需要写明判断依据。", BASIS_REQUIRED:"请补充事实声明的来源或依据，或把相关选项留为未知。",
    CITATION_INCOMPLETE:"请补全资料来源、标识和摘要。", CITATION_DATE_REQUIRED:"公开资料需要获取日期。",
    IDENTIFIER_WHITESPACE:"该标识符首尾存在空白。请先用明确的映射表指定目标，原始值会保留。",
    INVALID_CASE:"请核对评审人、假设、来源及含时区的获取日期。", CONFLICTING_SOURCE_CONTEXT:"同一份来源被分到不同独立组。请核对来源分组。",
    REVIEW_TOO_LARGE:"这份评审过大，请减少选取行数或资料篇幅。", DUPLICATE_ITEM_ID:"同一条证据只能选一次。",
    NETWORK:"无法连接本机工作台。请检查程序是否仍在运行，重新打开后查看已保存的记录。"
  };
  const errorText = code => Object.hasOwn(msg,code) ? msg[code] : "操作未完成，请核对输入。";
  class GDProblem extends Error {
    constructor(code,row) {
      super(errorText(code) + (row?"（第 "+row+" 行）":"") + (Object.hasOwn(msg,code)?"":` [${code}]`));
      this.code = code;
    }
  }
  const native = window.webkit?.messageHandlers?.genedecision;
  const sessionKey = "gd-session";
  let token = "";
  if (!native && location.protocol==="http:") {
    token = location.hash.slice(1) || sessionStorage.getItem(sessionKey) || "";
    if (location.hash) {
      sessionStorage.setItem(sessionKey,token);
      history.replaceState(null,"","/");
    }
  }
  async function api(op,args={}) {
    const body=JSON.stringify({op,args});
    let data;
    try {
      if (native) {
        data=JSON.parse(await native.postMessage(body));
      } else {
        const response=await fetch("/api",{method:"POST",cache:"no-store",credentials:"omit",redirect:"error",
          headers:{"Content-Type":"application/json","X-GeneDecision":token},body});
        if (response.status===403) throw new GDProblem("UNAUTHORIZED");
        data=await response.json();
      }
    } catch (e) {
      throw e instanceof GDProblem ? e : new GDProblem("NETWORK");
    }
    if (!data.ok) throw new GDProblem(data.error,data.row);
    return data.result;
  }
  const ui = {overview:null, projects:[], page:"home", detail:null, view:0, busy:0};
  const actions=new Map();
  const forms=new Map();
  function on(name,fn){ actions.set(name,fn); }
  function submit(name,fn){ forms.set(name,fn); }
  let timer;
  function toast(text,type="ok") {
    clearTimeout(timer);
    set("#messages",h`<div class="message ${type}">${icon(type==="ok"?"check":"alert",18)}<span>${text}</span></div>`);
    timer=setTimeout(()=>set("#messages",""),type==="ok"?3500:7000);
  }
  function fail(e) {
    const text=e instanceof GDProblem ? e.message : "未能完成操作。已保存的项目仍在本机。";
    const placeholder=$("#modal[open] .form-error")||$("#page-error");
    if(placeholder) {
      set(placeholder,h`<div class="banner warn" role="alert">${icon("alert")}${text}</div>`);
      placeholder.scrollIntoView({block:"nearest"});
    } else toast(text,"error");
  }
  async function busy(text,fn) {
    if (ui.busy) return;
    ui.busy++;
    $("#pending-text").textContent=text;
    $("#pending").hidden=false;
    document.body.classList.add("is-busy");
    try { return await fn(); }
    finally {
      $("#pending").hidden=true;
      document.body.classList.remove("is-busy");
      ui.busy--;
    }
  }
  const dialog=$("#modal");
  function close(){
    dialog.close();
    dialog.className="";
    set(dialog,"");
    dialog.oncancel=null;
    ui.onCancel=null;
  }
  function modal(title,body,{wide=false,drawer=false,back=false}={}) {
    dialog.className=drawer?"drawer":wide?"wide":"";
    set(dialog,h`<header class="modal-head"><h2 id="dialog-title">${title}</h2>
      <button type="button" class="iconbtn" data-action="${back?"cancel-flow":"close"}" aria-label="关闭">${icon("close",21)}</button></header>
      ${body}`);
    if(!dialog.open) dialog.showModal();
    dialog.oncancel=e=>{ e.preventDefault(); if(!ui.busy) { if(ui.onCancel) ui.onCancel(); else close(); } };
    const first=$("[data-focus]",dialog);
    if(first) first.focus({preventScroll:true});
  }
  function options(pairs,value,blank=null) {
    return [...(blank!=null?[["",blank]]:[]),...pairs].map(item=>{
      const [key,title]=Array.isArray(item)?item:[item,item];
      return h`<option value="${key}" ${key===value?h`selected`:""}>${title}</option>`;
    });
  }
  const btn=(label,action,ico,cls="",id="")=>h`<button type="button" class="btn ${cls}" data-action="${action}" data-id="${id}">${ico?icon(ico,17):""}${label}</button>`;
  const link=(label,action,id="",ico="next")=>h`<button type="button" class="link" data-action="${action}" data-id="${id}">${label}${ico?icon(ico,16):""}</button>`;
  const iconbtn=(label,action,ico,id="")=>h`<button type="button" class="iconbtn" data-action="${action}" data-id="${id}" title="${label}" aria-label="${label}">${icon(ico)}</button>`;
  const primary=(label,ico="check")=>h`<button class="btn primary" type="submit">${ico?icon(ico,17):""}${label}</button>`;
  function badge(label,tone="",dot=false){return h`<span class="badge ${tone}">${dot?h`<i class="dot"></i>`:""}${label}</span>`;}
  function truth(value) { return value?badge({T:"命中",F:"未命中",U:"未知"}[value],{T:"green",F:"slate",U:"amber"}[value],true):h`<span class="muted">—</span>`; }
  const decisionText={PRIORITIZE:"优先研究",COMPUTE_MORE:"补充分析",DEPRIORITIZE:"降低优先级"};
  const decisionTone={PRIORITIZE:"green",COMPUTE_MORE:"blue",DEPRIORITIZE:"slate"};
  function decision(value) {return value?badge(decisionText[value],decisionTone[value],true):badge("待审阅","quiet");}
  const empty=(title,text,action="",ico="folder")=>h`<div class="empty"><span class="empty-icon">${icon(ico,25)}</span><h3>${title}</h3><p>${text}</p>${action}</div>`;
  const raw=value=>h`<bdi class="raw">${value===""?h`<span class="muted">空值</span>`:value??"—"}</bdi>`;
  const nav=(title,description,buttons="")=>h`<header class="page-title"><div><h1>${title}</h1>${description?h`<p>${description}</p>`:""}</div><div class="actions">${buttons}</div></header><div id="page-error"></div>`;
  function pager(page,name="page") {
    const end = Math.min(page.total,page.offset+page.limit);
    return h`<div class="pager"><span>${page.total?num(page.offset+1)+" – "+num(end)+" / ":""}共 ${num(page.total)} 项</span>
      <div><button type="button" class="iconbtn" data-action="${name}" data-id="${Math.max(0,page.offset-page.limit)}" ${page.offset===0?h`disabled`:""} aria-label="上一页">${icon("back",16)}</button>
      <button type="button" class="iconbtn" data-action="${name}" data-id="${end}" ${end>=page.total?h`disabled`:""} aria-label="下一页">${icon("chevron",16)}</button></div></div>`;
  }
  const errorBox=()=>h`<div class="form-error"></div>`;
  const jsonView=(label,data)=>h`<details class="json"><summary>${label}</summary><pre>${JSON.stringify(data,null,2)}</pre></details>`;
  const labels=pairs=>h`<dl class="kv">${pairs.map(([name,val])=>h`<div><dt>${name}</dt><dd>${val||"—"}</dd></div>`)}</dl>`;
  function readForm(form) {return Object.fromEntries(new FormData(form));}
  function byDataset(id){return ui.overview.datasets.find(d=>d.id===id);}
  const project=()=>ui.overview.id;
  async function guarded(task){
    if(ui.busy) return;
    try{ await task(); } catch(e){fail(e);}
  }
  document.addEventListener("click",e=>{
    const el=e.target.closest("[data-action]");
    if(!el || el.disabled || el.closest("[inert]")) return;
    const fn=actions.get(el.dataset.action);
    if(!fn) return;
    if(el.tagName==="TR"&&(e.target.closest("a,button,input,select,label,details")||window.getSelection()?.toString()))return;
    e.preventDefault();
    guarded(()=>fn(el.dataset.id||"",el,e));
  });
  document.addEventListener("submit",e=>{
    e.preventDefault();
    const fn=forms.get(e.target.dataset.form);
    if(fn)guarded(()=>fn(e.target,e));
  });
  document.addEventListener("keydown",e=>{
    if(ui.busy && e.key!=="Tab"){e.preventDefault();return;}
    if(e.target.matches("tr[data-action]")&&["Enter"," "].includes(e.key)){e.preventDefault();e.target.click();}
  });
  on("close",close);
  on("cancel-flow",()=>ui.onCancel?ui.onCancel():close());
  window.GD={h,$,$$,set,icon,num,date,api,native,ui,GDProblem,on,submit,toast,fail,busy,modal,close,options,btn,link,
    primary,iconbtn,badge,truth,decision,decisionText,decisionTone,empty,raw,nav,pager,errorBox,jsonView,labels,
    readForm,byDataset,project,guarded};
})();
