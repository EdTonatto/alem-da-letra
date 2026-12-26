"use strict";
(()=>{
 const v=id=>document.getElementById(id);
 let current=null, busy=false, rows=[], jobs=[], selections={};
 const error=e=>{v("aiError").textContent=e?.message||e||""};
 const status=s=>v("aiStatus").textContent=s;
 async function refreshLog(open=false){
  if(open)v("aiDiagnostics").open=true;
  try{
   const log=await api("ai/diagnostics");
   const lines=["Modelo configurado: "+log.model];
   for(const e of (log.entries||[]).slice().reverse()){
    lines.push("",e.time+" · "+e.stage+" · "+e.status,"Modelo: "+e.model+" | Log: "+e.trace);
    for(const [key,label] of [["http","HTTP"],["request_id","Request ID"],["code","Código"],["param","Parâmetro"],["error_type","Tipo"],["message","Mensagem"],["elapsed_seconds","Segundos"],["input_tokens","Tokens entrada"],["output_tokens","Tokens saída"]])if(e[key]!==""&&e[key]!=null)lines.push(label+": "+e[key]);
   }
   v("aiLogText").value=lines.join("\n");v("aiLogMessage").textContent="";
  }catch(e){v("aiLogMessage").textContent="Não foi possível carregar o log: "+e.message;}
 }
 v("aiLogRefresh").onclick=()=>refreshLog(true);
 v("aiLogCopy").onclick=async()=>{
  const field=v("aiLogText");
  if(!field.value)await refreshLog(true);
  try{await navigator.clipboard.writeText(field.value);v("aiLogMessage").textContent="Log copiado."}
  catch(_){field.focus();field.select();v("aiLogMessage").textContent="Log selecionado. Use Ctrl+C ou Copiar."}
 };
 v("aiDiagnostics").addEventListener("toggle",()=>{if(v("aiDiagnostics").open)refreshLog()});
 const setBusy=on=>{busy=on;for(const id of ["aiNew","aiDrafts","aiGenerate","aiSave","aiVoice","aiRefresh","aiOpen","aiKind","aiPrompt","aiConfirm","aiApprove","aiNarrationJob","aiScript","aiNarration"])v(id).disabled=on;for(const s of v("aiTracks").querySelectorAll("select"))s.disabled=on;};
 async function run(fn){if(busy)return;setBusy(true);error("");try{await fn()}catch(e){error(e);status("");await refreshLog(true)}finally{setBusy(false)}}
 async function refreshDrafts(){rows=await api("ai/drafts");v("aiDrafts").replaceChildren(new Option("Novo projeto",""),...rows.map(p=>new Option(p.title+" · "+p.kind,p.id)));v("aiDrafts").value=current?.id||""}
 function show(p){current=p;selections={...(p?.selection||{})};v("aiNarrationJob").value="";v("aiPlanForm").classList.toggle("hidden",!!p);v("aiReview").classList.toggle("hidden",!p);v("aiApprove").checked=false;v("aiConfirm").checked=false;
  v("aiProgress").textContent=p?"2 · Revisão e mídia → 3 · Narração → 4 · Montagem":"1 · Planejamento";
  if(!p){v("aiDrafts").value="";return}
  v("aiKind").value=p.kind;v("aiPrompt").value=p.prompt;v("aiTitle").textContent=p.title;v("aiScript").value=p.script;v("aiNarration").value=p.narration;v("aiDescription").value=p.description; if(p.cloud_cover_brief)v("aiDescription").value=p.description+"\n\nBriefing de capa (revisar): "+p.cloud_cover_brief;
  const generated=["quiz","ranking"].includes(p.kind);v("aiScript").readOnly=generated;v("aiNarration").readOnly=generated;v("aiVoice").classList.toggle("hidden",!p.narration);
 }
 async function library(){
  if(!current)return;
  const media=(await api("media/jobs")).filter(j=>j.status==="done");
  jobs=(await api("jobs")).filter(j=>j.status==="done");
  const root=v("aiTracks");root.replaceChildren();
  for(const t of current.tracks){
   const box=el("div","quiz-step"), title=el("label","",t.id+" · "+t.title+" — "+t.artist);box.append(title);
   if(t.youtube_url){const a=el("a","secondary small-btn","Referência no YouTube");a.href=t.youtube_url;a.rel="noopener noreferrer";a.target="_blank";box.append(a)}
   else box.append(el("p","hint","Link não localizado ou não confirmado pela pesquisa."));
   const select=el("select");select.setAttribute("aria-label","Mídia "+t.id);
   select.append(new Option("Selecionar posteriormente no editor",""),...media.map(m=>new Option(m.title+" · "+m.format,m.id)));
   const preferred=selections[t.id]||current.bindings?.[t.id]||media.find(m=>t.youtube_url&&m.url===t.youtube_url)?.id;
   if(preferred&&media.some(m=>m.id===preferred))select.value=preferred;
   selections[t.id]=select.value;select.onchange=()=>{selections[t.id]=select.value;v("aiApprove").checked=false};
   box.append(select);root.append(box);
  }
  const voice=v("aiNarrationJob"), prev=voice.value;
  voice.replaceChildren(new Option("Selecionar posteriormente",""),...jobs.map(j=>new Option(j.title,j.id)));
  const match=jobs.find(j=>j.text===current.narration||j.title===current.title.slice(0,150));
  voice.value=jobs.some(j=>j.id===prev)?prev:(current.narration_job||current.bindings?.NARRACAO||match?.id||"");
 }
 async function save(){if(!current)return;current=await api("ai/drafts/"+current.id,{method:"PUT",body:JSON.stringify({script:v("aiScript").value,narration:v("aiNarration").value,media:Object.fromEntries(Object.entries(selections).filter(([,id])=>id)),narration_job:v("aiNarrationJob").value||null})});}
 v("aiPlanForm").onsubmit=e=>{e.preventDefault();run(async()=>{status("Pesquisando e depois gerando o roteiro… Isso pode levar alguns minutos.");const plan=await api("ai/drafts",{method:"POST",body:JSON.stringify({kind:v("aiKind").value,prompt:v("aiPrompt").value,confirm_usage:v("aiConfirm").checked})});show(plan);await refreshDrafts();await library();status("Plano salvo. Revise antes de continuar.");if(v("aiDiagnostics").open)await refreshLog();})};
 v("aiNew").onclick=()=>{if(!busy){show(null);v("aiPrompt").value="";error("");status("")}};
 v("aiDrafts").onchange=()=>run(async()=>{show(rows.find(p=>p.id===v("aiDrafts").value)||null);await library();status("")});
 v("aiSave").onclick=()=>run(async()=>{await save();status("Roteiro salvo.")});
 v("aiRefresh").onclick=()=>run(async()=>{await library();status("Biblioteca atualizada.")});
 v("aiVoice").onclick=()=>run(async()=>{if(recording||micPending||pending||generationMode==="sts"&&sourceFile)throw Error("Finalize a gravação atual.");await save();if(v("scriptInput").value.trim()&&v("scriptInput").value!==current.narration&&!confirm("Substituir o texto atual da narração?"))return;selectMode("tts");showNarrationTab("create");v("titleInput").value=current.title.slice(0,150);v("scriptInput").value=current.narration;v("confirmUsage").checked=false;counts();navigate("create");});
 v("aiOpen").onclick=()=>run(async()=>{
  if(!v("aiApprove").checked)throw Error("Confirme a revisão do roteiro e mídias.");
  await save();const kind=current.kind, media=Object.fromEntries(Object.entries(selections).filter(([,id])=>id));
  if(kind==="quiz"||kind==="ranking"){
   status("Importando projeto e vinculando mídias locais…");
   current=await api("ai/drafts/"+current.id+"/import",{method:"POST"});
   current=await api("ai/drafts/"+current.id+"/bind",{method:"POST",body:JSON.stringify({media,narration:kind==="quiz"?v("aiNarrationJob").value||null:null,confirm:true})});
   const open=kind==="quiz"?window.openAiQuiz:window.openAiRanking;await open(current.project_id);
  }else{await window.prefillAiVideo(current,media,v("aiNarrationJob").value)}
  status("Projeto encaminhado para revisão no editor.");
 });
 window.openCloudDraft=async id=>{navigate("aiWizard");await run(async()=>{await refreshDrafts();show(rows.find(p=>p.id===id)||null);await library();status("Rascunho sincronizado. Revise antes de continuar.")})};
 document.querySelector('[data-page="aiWizard"]').addEventListener("click",()=>run(async()=>{await refreshDrafts();if(current)await library()}));
})();
