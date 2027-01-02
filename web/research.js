"use strict";
// Served only in the isolated sample. No signal, comparison or outcome arithmetic.
(() => {
  const tools = document.getElementById("lab-tools");
  const panel = document.getElementById("lab-readings");
  const safe = (s) => String(s ?? "Unknown").replace(/[&"'<>]/g,
    (m) => ({"&":"&amp;", "'":"&#39;", '"':"&quot;", "<":"&lt;", ">":"&gt;"}[m]));
  const amount = (v, decimals=2) => Number.isFinite(v) ? v.toFixed(decimals) : "Unknown";
  const et = (s) => s ? safe(s.slice(11,19)) : "Not filled";
  const tile = (label, value) => "<div><dt>"+safe(label)+"</dt><dd>"+safe(value)+"</dd></div>";
  const line = (a,b,c,d) => '<path d="M'+a+' '+b+' L'+c+' '+d+'" fill="none" stroke="currentColor" stroke-width="1.3" stroke-dasharray="3 4"/>';
  const diamond = (a,b) => '<path d="M'+a+' '+(b-5)+' l5 5 -5 5 -5 -5 Z" fill="var(--surface)" stroke="currentColor" stroke-width="2"/>';
  tools.innerHTML = '<button id="lab-toggle" aria-pressed="true" aria-controls="lab-readings">'
    +'<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3 17 10 10 17 3 10Z"/></svg>'
    +'Research layer</button><span id="lab-state" role="status">Loading fixture</span>'
    +'<a id="lab-open" href="#lab-readings">Inspect event</a>';
  const toggle = document.getElementById("lab-toggle");
  const label = document.getElementById("lab-state");
  const inspect = document.getElementById("lab-open");
  const schema = "submoa.fixture-observation.v1";
  let records=null, failure="", visible=true, key="";
  const update = () => { if (typeof window.chartDesk?.draw === "function") window.chartDesk.draw(); };
  const unavailable = (message) => {
    label.textContent = "Unknown · "+message;
    panel.textContent = "Research unavailable. "+message;
    inspect.hidden = true;
  };
  const show = (symbol, date) => {
    if (failure) { unavailable(failure); return null; }
    if (!records) return null;
    const r = records.find((e)=> e.symbol===symbol && e.session===date && e.source==="fixture");
    const identity = [symbol,date,visible,r?.id].join("/");
    if (identity===key) return r;
    key=identity;
    panel.hidden=!visible;
    inspect.hidden=!visible || !r || r.state==="unknown";
    if (!visible) { label.textContent="Hidden · fixture only"; return null; }
    if (!r || r.state==="unknown") {
      label.textContent="Unknown · "+symbol;
      panel.innerHTML='<h3>Research input unavailable</h3><p>'+safe(r?.reason || "No matching observation.")
        +'. No signal was inferred. No research result is shown for this symbol.</p>';
      return null;
    }
    label.textContent=r.cell+" · "+r.name+" · Fixture";
    const times=[["Bar start",r.bar_start],["Decision",r.decision],["Observed",r.observed],
                 ["Order ready",r.ready],["Intended",r.intended],["Fill proxy",r.fill]];
    panel.innerHTML='<div class="lab-title"><h3>'+safe(r.cell+" · "+r.symbol+" · "+r.name)+'</h3><span>'+safe(r.evidence)
      +' · '+safe(r.freshness)+'</span></div>'
      +'<p id="lab-rationale">'+safe(r.side)+" · "+safe(r.reason)+'</p>'
      +'<p class="lab-exclusion">'+safe(r.eligibility)+'. No demonstrated edge.</p>'
      +'<div class="lab-group"><div class="lab-block"><h4>Observation clock <span>New York · '+safe(r.session)+'</span></h4>'
      +'<dl class="lab-clock">'+times.map(([k,v])=>tile(k,et(v))).join("")+'</dl></div>'
      +'<div class="lab-block"><h4>Underlying <span>'+safe(r.price_label)+'</span></h4>'
      +'<dl class="lab-values">'+tile("Shares",r.quantity)+tile("Entry",amount(r.price))
      +tile("Invalidation",amount(r.invalidation,4))+tile("Time exit (ET)",et(r.time_exit))
      +tile("Exit",amount(r.exit_price))+tile("Exit clock (ET)",et(r.exit_from))
      +tile("Risk · USD",amount(r.risk))+tile("Friction · USD",amount(r.costs))+tile("Net · USD",amount(r.net))+'</dl>'
      +'<p>'+safe(r.outcome)+" · "+safe(r.benchmark)+'</p></div>'
      +'<div class="lab-block"><h4>Option premium <span>'+safe(r.option.evidence)+'</span></h4>'
      +'<p>'+safe(r.option.leg)+' · Premium: '+safe(r.option.premium??"unknown")+". "+safe(r.option.reason)+'</p></div></div>'
      +'<div class="lab-provenance"><span>'+safe(r.definition)+'</span><span>Event '+safe(r.id)+'</span>'
      +'<span>'+safe(r.source)+' · As of '+safe(r.as_of)+'</span></div>';
    return r;
  };
  window.submoaLab = { unavailable, layer: ({symbol,date,x,y,top,bottom,width,start,end,small}) => {
    const r=show(symbol,date);
    if (!visible || !r || r.state!=="setup") return "";
    const inView=(m)=>Number.isFinite(m) && m>=start && m<=end;
    let marks="";
    if (inView(r.decision_minute)) {
      const a=x(r.decision_minute);
      marks+=line(a,top,a,bottom);
      const t=Math.max(3,Math.min(a+6,width-(small?35:66)));
      marks+='<text x="'+t+'" y="'+(top+12)+'" class="lab-svg-caption">'+(small?"Lab":"S03 · Lab")+'</text>';
    }
    for (const [m,v] of [[r.entry_minute,r.price],[r.exit_minute,r.exit_price]]) {
      if (inView(m) && Number.isFinite(v) && y(v)>=top && y(v)<=bottom) marks+=diamond(x(m),y(v));
    }
    if (Number.isFinite(r.price) && Number.isFinite(r.entry_minute) && Number.isFinite(r.exit_minute)
        && r.exit_minute>=start && r.entry_minute<=end && y(r.price)>=top && y(r.price)<=bottom) {
      marks+=line(x(Math.max(r.entry_minute,start)),y(r.price),x(Math.min(r.exit_minute,end)),y(r.price));
    }
    return marks?'<g class="lab-overlay" pointer-events="none" aria-hidden="true"><title>Research simulation only</title>'+marks+'</g>':"";
  }};
  toggle.addEventListener("click",()=>{visible=!visible;toggle.setAttribute("aria-pressed",String(visible));update();});
  inspect.addEventListener("click",e=>{
    e.preventDefault();
    if (document.getElementById("view").classList.contains("expanded")) document.getElementById("expand").click();
    panel.tabIndex=-1;
    panel.focus({preventScroll:true});
    panel.scrollIntoView({block:"start"});
  });
  // Refresh even when the main snapshot has not changed. Local GET only.
  async function read() {
    try {
      const resp=await fetch("/research.json",{cache:"no-store",signal:AbortSignal.timeout(3500)});
      if (!resp.ok) throw new Error("Missing snapshot");
      const obj=await resp.json();
      if (obj.schema!==schema || obj.source!=="fixture" || obj.orders!==false || !Array.isArray(obj.events))
        throw new Error("Invalid source");
      if (JSON.stringify(records)===JSON.stringify(obj.events) && !failure) return;
      records=obj.events; failure=""; key=""; update();
    } catch {
      records=null; key=""; failure="No valid research snapshot"; unavailable(failure); update();
    }
  }
  read();
  setInterval(()=>{if(!document.hidden) read();},15000);
})();
