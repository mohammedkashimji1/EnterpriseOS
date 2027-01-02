import {advise, starters} from "./agent.mjs";

// Keep this component isolated from the two dashboards' global form styles.
const css = `
:host{display:block;font:14px/1.48 "Segoe UI",Arial,sans-serif;color:#172d45;--ink:#172d45;--muted:#52657b;--edge:#dce5ed;--blue:#184c87}
*{box-sizing:border-box}
button,input{font:inherit;color:inherit;border:0}
button{background:transparent;display:inline-flex;align-items:center;justify-content:center;gap:7px;cursor:pointer;transition:background .15s,box-shadow .15s;border-radius:10px}
button:hover{background:#eaf2fc}
button:focus-visible,input:focus-visible{outline:3px solid #649cea;outline-offset:2px}
button:disabled{opacity:.48;cursor:default}
svg{width:18px;height:18px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round;stroke-linecap:round}
[hidden]{display:none!important}
.launch{position:fixed;bottom:calc(22px + env(safe-area-inset-bottom));right:24px;z-index:15;padding:0 19px 0 13px;height:50px;border-radius:30px;color:white;font-size:15px;font-weight:600;background:linear-gradient(120deg,#163f76,#19558d);box-shadow:0 5px 19px #183b6740,0 0 0 2px #fff}
.launch:hover{background:#133c72;box-shadow:0 6px 26px #183b6759,0 0 0 2px white}
.orb{position:relative;width:30px;height:30px;border-radius:50%;display:grid;place-items:center;background:conic-gradient(from 30deg,#97e7ee,#94acff,#4775dd,#60d0ee,#97e7ee);flex:none}
.orb:before{content:"";position:absolute;inset:3px;border-radius:50%;background:#184475}
.orb svg{position:relative;width:17px;height:17px;color:white}
dialog,.panel{color:var(--ink);padding:0;background:white;border:1px solid var(--edge);overflow:hidden}
dialog{position:fixed;inset:auto 22px calc(20px + env(safe-area-inset-bottom)) auto;margin:0;max-width:none;max-height:none;width:min(425px,calc(100vw - 44px));height:min(684px,calc(100dvh - 40px));border-radius:22px;box-shadow:0 14px 64px #10294536}
dialog::backdrop{background:#19284626}
dialog[open],.panel{display:flex;flex-direction:column}
.panel{height:clamp(470px,71dvh,780px);border-radius:14px}
header,footer{flex:none;background:white;padding:14px 17px}
header{display:flex;gap:10px;align-items:center;border-bottom:1px solid var(--edge)}
header strong{font-size:16px;letter-spacing:-.35px}
header div{flex:1;min-width:0}
small{font-size:12px;color:var(--muted);display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
header button{width:34px;height:34px;flex:none;color:var(--muted)}
.log{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain;background:linear-gradient(#f0f6fc,#f8fafc 210px);padding:18px;scrollbar-width:thin;overflow-wrap:anywhere}
.welcome{padding:6px 2px 12px}
h2{font-weight:650;font-size:23px;letter-spacing:-.8px;line-height:1.16;margin:0 0 9px}
p{margin:0}
p+p{margin-top:8px}
.welcome p{color:var(--muted)}
.chips{display:flex;gap:7px;flex-wrap:wrap;margin:6px 0}
.chips button,.source{font-size:13px;font-weight:550;color:var(--blue);background:white;border:1px solid #ccdbec;text-align:left;padding:8px 12px;border-radius:16px}
.chips button:hover,.source:hover{border-color:#94b6da;background:#e9f2fc}
.chips .more{border:0;background:transparent;padding-inline:7px}
.turn{margin-bottom:18px}
.mine{margin:0 0 12px auto;padding:10px 14px;background:#1a4e85;color:white;width:fit-content;max-width:90%;border-radius:16px 16px 4px 16px;white-space:pre-wrap}
.reply{padding:14px;background:white;border:1px solid var(--edge);border-radius:5px 16px 16px 16px}
.reply section+section{border-top:1px solid var(--edge);margin-top:14px;padding-top:14px}
.reply section>strong{display:block;margin-bottom:8px}
.model{display:flex;align-items:center;justify-content:center;gap:6px;flex-wrap:wrap;font-size:11px;color:var(--muted);margin-top:7px}
.model button{color:var(--blue);text-decoration:underline}
.reply .tip{border-left:3px solid #478c9f;padding:8px 11px;background:#eff8fa;border-radius:0 8px 8px 0;margin-top:12px}
.tip b{display:block;font-size:12px;color:#226478;margin-bottom:2px}
.cite{display:flex;align-items:center;justify-content:space-between;margin-top:13px;gap:5px}
.source{border:0;background:#eff5fd;border-radius:7px;font-size:12px;padding:6px 9px}
.source svg{width:14px;height:14px}
footer{border-top:1px solid var(--edge);padding:11px 14px 13px}
form{display:flex;gap:6px;align-items:center;border:1px solid #c9d8e8;padding:5px 5px 5px 12px;border-radius:15px}
form:focus-within{border-color:#6796c9;box-shadow:0 0 0 3px #ecf4ff}
form input{flex:1;min-width:0;background:transparent;height:38px;outline:none!important}
form button{background:var(--blue);height:38px;width:38px;color:white;border-radius:11px}
form button:hover{background:#11365e}
.tools{display:flex;align-items:center;justify-content:space-between;margin-bottom:7px}
.tools button{font-weight:600;font-size:12px;color:var(--blue);padding:5px}
label{display:flex;align-items:center;gap:4px;font-size:12px;color:var(--muted)}
label input{border:1px solid var(--edge);padding:4px;max-width:152px;border-radius:6px;background:white}
footer small{text-align:center;margin-top:8px;font-size:11.5px;white-space:normal}
@media(max-width:540px){
 dialog{inset:auto 0 0 0;width:100%;height:96dvh;border-radius:19px 19px 0 0}
 .launch{right:14px;bottom:calc(14px + env(safe-area-inset-bottom));height:46px;padding:0 15px 0 10px}
 .log,header{padding:14px}
 footer{padding:9px 11px calc(10px + env(safe-area-inset-bottom))}
 form input{font-size:16px}
 .tools{flex-wrap:wrap}
 .panel{height:max(520px,78dvh)}
}
@media(prefers-reduced-motion:no-preference){
 dialog[open]{animation:enter .17s ease-out}
 @keyframes enter{from{opacity:0;transform:translateY(9px)}}
}
`;

export function mountChat(host,config) {
  const root=host.shadowRoot || host.attachShadow({mode:"open"});
  const inline=!!config.inline;
  const icon=path=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
  const orb=`<span class="orb">${icon("M10 4l2.2 6L18 12l-5.8 2-2.2 6-2.1-6L2 12l5.9-2L10 4ZM19 2v6m-3-3h6")}</span>`;
  const tag=inline?"section":"dialog";
  // The template contains constants only. All prompts and record values are text nodes.
  root.innerHTML=`<style>${css}</style>
    <button class="launch" aria-haspopup="dialog" aria-expanded="false" aria-controls="chat">${orb}Ask AI</button>
    <${tag} id="chat" class="${inline?"panel":""}" aria-label="EnterpriseOS assistant">
      <header>${orb}<div><strong>EnterpriseOS AI</strong><small id="scope"></small></div>
        <button title="Clear conversation" aria-label="Clear conversation" id="clear">${icon("M4 6h16M9 6V3h6v3m3 0-1 15H7L6 6m4 4v7m4-7v7")}</button>
        <button title="Close" aria-label="Close assistant" id="close">${icon("M6 6l12 12M18 6 6 18")}</button>
      </header>
      <div class="log" role="log" aria-live="polite" aria-label="Conversation"></div>
      <footer>
        <div class="tools"><button id="ideas">Suggested questions</button><label hidden>Reports <input type="month" min="2000-01" aria-label="Report month" required></label></div>
        <form><input aria-label="Business question" placeholder="Ask about your business…" maxlength="300" autocomplete="off" required>
        <button disabled aria-label="Send question" title="Send question">${icon("M12 19V5m-7 7 7-7 7 7")}</button></form>
        <div class="model" hidden><span id="mode" role="status"></span><button id="enable" hidden>Download on-device AI</button></div>
        <small>Read-only · Check the source before acting.</small>
      </footer>
    </${tag}>`;
  const $=selector=>root.querySelector(selector);
  const panel=$("#chat"), launch=$(".launch"), log=$(".log"), field=$("form input"), send=$("form button"), month=$("label input");
  let ticket=0, busy=false, previous, history=false;
  const controller=new AbortController();
  const enable=$("#enable"), mode=$("#mode"), model=globalThis.LanguageModel;
  async function checkModel() {
    if (!model) return;
    try {
      const state=await model.availability();
      if (controller.signal.aborted || !["available","downloadable","downloading"].includes(state)) return;
      $(".model").hidden=false;
      enable.hidden=state==="available";
      mode.textContent=enable.hidden?"On-device AI ready":"Optional browser download · may use several GB";
    } catch { /* Local matching works without the browser model. */ }
  }
  enable.onclick=async()=>{
    enable.disabled=true;
    mode.textContent="Preparing on-device AI…";
    try {
      const ready=await model.create({signal:controller.signal,monitor(m){
        m.addEventListener("downloadprogress",event=>{
          mode.textContent="Downloading model · "+Math.round(event.loaded*100)+"%";
        });
      }});
      ready.destroy();
      await checkModel();
    } catch {
      mode.textContent="Download unavailable. Local search is still active.";
    } finally {enable.disabled=false;}
  };
  void checkModel();
  launch.hidden=inline;
  $("#close").hidden=inline;
  function node(parent,tag,cls,text) {
    const el=document.createElement(tag);
    el.className=cls;
    if (text!==undefined) el.textContent=text;
    parent.append(el);
    return el;
  }
  function chips(parent,items,expand=false) {
    const box=node(parent,"div","chips");
    const options=()=>starters(config.scope(),config.page());
    const add=q=>{
      const b=node(box,"button","",q);
      b.onclick=()=>ask(q);
    };
    items.forEach(add);
    if (expand && options().length>items.length) {
      const more=node(box,"button","more","More questions ↓");
      more.onclick=()=>{
        more.remove();
        options().filter(q=>!items.includes(q)).forEach(add);
      };
    }
  }
  function setBusy(value) {
    busy=value;
    send.disabled=busy||!field.value.trim();
    field.readOnly=busy;
    month.disabled=busy;
    $("#ideas").disabled=busy;
    log.querySelectorAll("button").forEach(b=>b.disabled=busy);
  }
  function welcome() {
    ++ticket;
    previous=undefined;
    history=false;
    field.value="";
    const s=config.scope();
    $("#scope").textContent=`${s.company} · ${s.role}${s.demo?" · Demo":""}`;
    $("label").hidden=!s.report;
    if (s.report) month.value=month.max=s.today.slice(0,7);
    log.replaceChildren();
    const intro=node(log,"div","welcome");
    node(intro,"h2","","How can I help?");
    node(intro,"p","",s.demo?"Ask about this demo, check a SKU or plan a build. I use the sample records in this tab.":"Ask about your records or get step-by-step guidance. The report month applies to profit and payroll.");
    chips(log,starters(s,config.page()).slice(0,inline?9:5),true);
    log.scrollTop=0;
    setBusy(false);
  }
  function close() {
    if (!inline && panel.open) panel.close();
    launch.setAttribute("aria-expanded","false");
  }
  const focus=()=>field.focus({preventScroll:true});
  async function ask(q) {
    q=q.trim();
    if (!q || busy) return;
    if (!$("label").hidden && (!month.value || !month.reportValidity())) { month.reportValidity(); return; }
    const id=++ticket;
    if (!history) log.replaceChildren();
    history=true;
    log.querySelector(".ideas")?.remove();
    const turn=node(log,"div","turn");
    node(turn,"p","mine",q);
    field.value="";
    setBusy(true);
    const bubble=node(turn,"div","reply","Checking your workspace…");
    log.scrollTop=log.scrollHeight;
    let timer;
    try {
      const reply=await Promise.race([
        (async()=>advise(await config.read(),q,previous,month.value,globalThis.LanguageModel))(),
        new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("Timeout")),12000);})
      ]);
      if (id!==ticket) return;
      previous=reply.context;
      bubble.replaceChildren();
      for (const answer of reply.sections || [reply]) {
        const group=reply.sections?node(bubble,"section",""):bubble;
        if (answer.question) node(group,"strong","",answer.question);
        answer.lines.forEach(t=>node(group,"p","",t));
        if (answer.tip) {
          const tip=node(group,"div","tip");
          node(tip,"b","","Suggested next step");
          node(tip,"p","",answer.tip);
        }
        if (answer.source) {
          const cite=node(group,"div","cite");
          const link=node(cite,"button","source","Source · "+answer.source+" ↗");
          link.onclick=()=>{close();config.go(answer.source);};
          node(cite,"small","",new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"}));
        }
      }
      if (reply.next?.length) chips(turn,reply.next);
    } catch {
      if (id!==ticket) return;
      previous=undefined;
      bubble.textContent="I couldn’t verify the current records. Check your connection and sign-in, then try again.";
      chips(turn,[q]);
    } finally {
      clearTimeout(timer);
      if (id===ticket) {
        while(log.children.length>24) log.firstElementChild.remove();
        setBusy(false);
        log.scrollTop=Math.min(log.scrollHeight,log.scrollTop+turn.getBoundingClientRect().top-log.getBoundingClientRect().top-16);
        if (inline||panel.open) focus();
      }
    }
  }
  launch.onclick=()=>{
    if (!history && !field.value) welcome();
    panel.showModal();
    launch.setAttribute("aria-expanded","true");
    focus();
  };
  $("#close").onclick=close;
  panel.onclose=()=>launch.setAttribute("aria-expanded","false");
  panel.onclick=e=>{
    if (!inline && e.target===panel) {
      const r=panel.getBoundingClientRect();
      if (e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom) close();
    }
  };
  $("#clear").onclick=()=>{welcome();focus();};
  $("#ideas").onclick=()=>{
    if (!history) { $(".more")?.click(); log.scrollTop=0; return; }
    const existing=log.querySelector(".ideas");
    if (existing) {existing.remove();return;}
    const box=node(log,"div","ideas");
    chips(box,starters(config.scope(),config.page()).slice(0,6),true);
    log.scrollTop=log.scrollHeight;
  };
  field.oninput=()=>{send.disabled=busy||!field.value.trim();};
  $("form").onsubmit=e=>{e.preventDefault();void ask(field.value);};
  welcome();
  return {
    reset(){close();welcome();},
    destroy(){++ticket;controller.abort();close();root.replaceChildren();}
  };
}
