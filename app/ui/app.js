"use strict";
const el = id => document.getElementById(id);
const put = (id, value) => el(id).textContent = value;
const json = data => JSON.stringify(data, null, 2);
const userPath = () => {
  const name = el("user").value.trim();
  if (!/^[a-z0-9_.-]{1,100}$/i.test(name) || name === "." || name === "..")
    throw Error("Enter an opaque user ID using letters, digits, underscores, dots or dashes.");
  return "/v1/users/" + name;
};
const purpose = () => el("purpose").value;
let config, active, report;
async function api(url, method="GET", body, headers={}) {
  const res = await fetch(url, {method, headers:{"Content-Type":"application/json", ...headers}, body:JSON.stringify(body)});
  const data = await res.json();
  if (!res.ok) throw Error(res.status+" · "+(data.error?.message || data.detail || "Request failed"));
  return data;
}
function notify(message="") {
  el("alert").hidden = !message;
  put("alert",message);
}
function action(fn) {
  return async event => {
    notify();
    const btn = event?.currentTarget;
    if (btn) btn.disabled=true;
    try { await fn(); }
    catch (err) { notify(err.message); }
    finally { if (btn) btn.disabled=false; }
  };
}
function reset() {
  put("masked","Run the proxy to inspect the outbound message.");
  el("masked").className="idle";
  put("timing","Values are masked before forwarding.");
  el("details").hidden=true;
  put("reply",""); put("payload","");
}
function record(parent, key, value) {
  const div=document.createElement("div");
  div.className="record";
  div.append(document.createTextNode(key));
  const b=document.createElement("strong");
  b.textContent=value;
  div.append(b);
  el(parent).append(div);
}
async function refresh() {
  const path=userPath();
  const data=await api(path+"/consent");
  if(path!==userPath()) return;
  active=data.consents.find(c=>c.purpose===purpose() && c.active);
  put("status",active?"Consent active · v"+active.version:"Consent required");
  el("status").className="pill"+(active?" ok":"");
  put("quick",active?"Revoke":"Grant consent");
  el("allow").checked=!!active?.rehydrate;
  put("grants",data.consents.length?"":"No consent records for this user.");
  for (const c of data.consents)
    record("grants",c.purpose,(c.active?"Active":"Revoked")+" · v"+c.version+(c.active&&c.rehydrate?" · restore":""));
  put("counts","");
  const labels={consent:"Consent rows",vault:"Vault leases",cache:"Session cache",audit_links:"Linked audit rows"};
  for (const [key,value] of Object.entries(data.counts)) record("counts",labels[key],value);
}
async function change(grant) {
  const path=userPath()+"/consent";
  if (grant) await api(path,"POST",{purpose:purpose(),rehydrate:el("allow").checked});
  else await api(path+"/"+purpose(),"DELETE");
  reset(); await refresh();
}
async function erase() {
  if(!confirm("Erase all local records for "+el("user").value+" and remove their audit links?")) return;
  const receipt=await api(userPath()+"/data","DELETE");
  reset(); put("prompt",""); el("prompt").value="";
  const check=await api("/v1/erasures/verify","POST",receipt);
  put("verified",(receipt.already_erased?"Already clear":"Erasure complete")+" · "+(check.valid?"Signature verified":"Verification failed"));
  put("receipt",json(receipt)); el("receiptBox").hidden=false;
  await refresh();
}
function sample(i) {
  if (!config) return;
  reset(); notify();
  el("prompt").value=config.samples[i];
  document.querySelectorAll("[data-sample]").forEach(b=>b.classList.toggle("active",+b.dataset.sample===i));
}
async function run() {
  reset();
  if(!config) throw Error("Service configuration unavailable.");
  const path=userPath(), text=el("prompt").value, scope=purpose();
  if(!text.trim()) throw Error("Enter a synthetic message.");
  const body={model:config.model,messages:[{role:"user",content:text}],rehydrate_response:el("restore").checked};
  let data;
  try {
    data=await api("/demo/run","POST",body,{"X-User-Id":path.split("/").pop(),"X-Purpose":scope});
  } catch(err) {
    put("masked","Request blocked"); put("timing","Check permissions and service status.");
    throw err;
  } finally { await refresh(); }
  if(path!==userPath() || scope!==purpose() || text!==el("prompt").value) return;
  const out=el("masked");
  out.replaceChildren(); out.className="";
  for(const part of data.outbound.messages[0].content.split(/(<[A-Z]+_\d+>)/g)){
    const node=/^<[A-Z]+_\d+>$/.test(part)?document.createElement("mark"):document.createTextNode("");
    node.textContent=part;out.append(node);
  }
  const count=Object.values(data.counts).reduce((a,b)=>a+b,0);
  put("timing",count+" masked · "+data.ms.toFixed(3)+" ms detection · forwarded");
  put("payload",json(data.outbound));put("reply",data.reply.choices[0].message.content);
  el("details").hidden=false;
}
function row(id,values) {
  const tr=document.createElement("tr");
  for(const value of values){
    const td=document.createElement("td");
    td.textContent=value;tr.append(td);
  }
  el(id).append(tr);
}
const pct=x=>+(100*x).toFixed(4)+"%";
function score() {
  const {baseline_regex:b,dpdp_shield_hybrid:h,messages,values,slices,rounds,assumptions:a}=report;
  put("meta",messages+" messages · "+values+" labeled values · "+slices.hard_negative+" hard negatives. These templates informed rule changes. Results may differ on new data.");
  put("scores","");put("rates","");
  const mode=el("match").value;
  for(const kind of Object.keys(b[mode])) {
    const support=b[mode][kind].tp+b[mode][kind].fn;
    row("scores",[kind+" · "+support,...[b,h].flatMap(m=>["precision","recall","f1"].map(k=>pct(m[mode][kind][k])))]);
  }
  for(const [name,show] of [
    ["Hard-negative false positives",m=>m.hard_negative_fp+" · "+pct(m.fpr)],
    ["Full values leaked upstream",m=>m.leaks+" · "+pct(m.leak_rate)],
    ["Masking p50 / p95 / p99 (ms)",m=>Object.values(m.latency_ms).join(" / ")],
    ["Local proxy p50 / p95 / p99 (ms)",m=>Object.values(m.proxy_ms).join(" / ")],
    ["Token change per 1,000",m=>m.token_delta_per_1k],
    ["Estimated USD per 1,000",m=>m.cost_usd_per_1k.toFixed(9)]
  ]) row("rates",[name,show(b),show(h)]);
  put("assumptions",rounds+" warm masking passes and "+report.proxy_rounds+" full proxy passes with the mock. Estimate uses "+a.bytes_per_token+" UTF-8 bytes per token, $"+a.input_usd_per_million+" per million input tokens and $"+a.compute_usd_per_second+" per compute second. No model fees for local runs.");
}
document.querySelectorAll("[data-page]").forEach(button=>button.onclick=action(async()=>{
  const page=button.dataset.page;
  document.querySelectorAll("section").forEach(s=>s.hidden=s.id!==page);
  document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("selected",b===button));
  el("context").hidden=page==="eval";
  if(page==="eval"){report=await api("/v1/eval/latest");score();}
  else await refresh();
}));
document.querySelectorAll("[data-sample]").forEach(b=>b.onclick=()=>sample(+b.dataset.sample));
el("prompt").oninput=reset;
el("user").oninput=()=>{reset();el("receiptBox").hidden=true;put("status","Checking consent");active=null;put("grants","");put("counts","");};
for(const id of ["user","purpose"]) el(id).onchange=action(async()=>{reset();await refresh();});
el("match").onchange=score;
for (const [id,fn] of Object.entries({grant:()=>change(true),revoke:()=>change(false),quick:()=>change(!active),run,erase,refresh}))
  el(id).onclick=action(fn);
action(async()=>{
  reset();config=await api("/demo/config");
  put("mode",config.mock?"Local mock":"Remote upstream");
  if(!config.mock) put("run","Send to remote model →");
  sample(0); await refresh();
})();
