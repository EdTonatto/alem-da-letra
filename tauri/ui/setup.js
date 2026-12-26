"use strict";
const invoke=window.__TAURI__.core.invoke;
const $=id=>document.getElementById(id);
let modules=[],running=false;
const setError=e=>{$("error").textContent=String(e?.message||e||"");};
async function refresh(){
  modules=await invoke("modules");
  $("modules").replaceChildren(...modules.map(m=>{
    const label=document.createElement("label");label.className="module";
    const input=document.createElement("input");input.type="checkbox";input.value=m.id;
    input.checked=m.required||m.installed||m.id==="transcription";input.disabled=m.required||m.installed;
    const body=document.createElement("div");const title=document.createElement("strong");title.textContent=m.label;
    const detail=document.createElement("small");detail.textContent=(m.size/1000000).toFixed(1)+" MB"+(m.required?" · necessário":" · opcional");
    body.append(title,detail);const status=document.createElement("span");status.className="status";status.textContent=m.installed?"Instalado":"";
    label.append(input,body,status);return label;
  }));
  $("open").disabled=running||!modules.length||modules.some(m=>m.required&&!m.installed);
  $("install").disabled=running||!modules.length;
}
$("install").onclick=async()=>{
  setError("");running=true;$("install").disabled=$("open").disabled=true;
  const ids=[...$("modules").querySelectorAll("input:checked")].map(e=>e.value);
  let timer=setInterval(()=>invoke("installation_progress").then(t=>$("progress").textContent=t).catch(()=>{}),400);
  try{await invoke("install_modules",{ids});$("progress").textContent="Componentes prontos.";}
  catch(e){setError(e);}finally{clearInterval(timer);running=false;await refresh();}
};
$("open").onclick=async()=>{
  setError("");running=true;$("install").disabled=$("open").disabled=true;$("progress").textContent="Iniciando o Studio…";
  try{await invoke("open_studio");}catch(e){setError(e);running=false;await refresh();}
};
refresh().then(()=>invoke("installation_progress")).then(t=>{$("progress").textContent=t;}).catch(setError);
