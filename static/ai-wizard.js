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
 let stage="plan", mediaRows=[], batchRunning=false, batchStop=false, batchChecks=new Set(), mediaLoading=false, voiceLoading=false, voiceChoice="", draftLoading=null, voicePendingId="";
 const stages=["plan","media","voice","assembly"], stageNames=["Roteiro","Mídias","Narração","Montagem"];
 const stageErrors={plan:"aiError",media:"aiMediaError",voice:"aiVoiceError",assembly:"aiVoiceError"};
 const stagePanels={media:"aiMediaStage",voice:"aiVoiceStage",assembly:"aiVideoStage"};
 const setBusy=on=>{
  busy=on;
  for(const id of ["aiNew","aiDrafts","aiGenerate","aiSave","aiNextMedia","aiResume","aiNextVoice","aiOpen","aiBackPlan","aiBackMedia","aiBackVoice","aiBackWizard","aiRefresh","aiVoiceRefresh","aiKind","aiPrompt","aiConfirm","aiApprove","aiPlanApproved","aiNarrationJob","aiScript","aiNarration","aiDescription","aiCoverFile","aiCoverRemove","aiBatch"])v(id).disabled=on;
  for(const x of v("aiTracks").querySelectorAll("select,input,button"))x.disabled=on;
  if(!on)updateActions();
 };
 async function run(fn){
  if(busy||batchRunning)return;setBusy(true);
  for(const id of Object.values(stageErrors))v(id).textContent="";
  try{await fn()}catch(e){v(stageErrors[stage]||"aiError").textContent=e.message||String(e);if(stage==="plan"){status("");await refreshLog(true)}}
  finally{setBusy(false)}
 }
 function progress(){
  const i=stages.indexOf(stage);
  for(const id of ["aiProgress","aiMediaProgress","aiVoiceProgress","aiVideoProgress"]){
   const root=v(id);root.replaceChildren(...stages.map((key,index)=>{
    const skipped=key==="voice"&&current?.kind==="ranking";
    const node=el("div","ai-step"+(skipped?" skipped":index===i?" current":index<i?" complete":""));
    node.append(el("span","",skipped?"–":index<i?"✓":String(index+1)),el("span","",stageNames[index]));
    if(index===i&&!skipped)node.setAttribute("aria-current","step");
    if(skipped)node.title="Ranking não exige narração.";
    return node;
   }));
  }
 }
 function setStage(next){
  stage=next;progress();
  for(const [key,id] of Object.entries(stagePanels))v(id).classList.toggle("hidden",!current||key!==stage);
  if(current)for(const id of ["aiMediaTitle","aiVoiceTitle","aiVideoTitle"])v(id).textContent=current.title;
  updateActions();
 }
 function updateActions(){
  v("aiDelete").disabled=busy||batchRunning||!current;
  if(!current)return;
  const count=current.tracks.filter(t=>mediaRows.some(m=>m.id===selections[t.id]&&m.status==="done")).length;
  v("aiMediaCount").textContent=count+" / "+current.tracks.length+" prontas";
  v("aiNextVoice").textContent=current.kind==="ranking"?"Seguir para montagem →":"Seguir para narração →";
  v("aiNextVoice").disabled=busy||batchRunning||count!==current.tracks.length||!v("aiApprove").checked;
  v("aiNextMedia").disabled=busy||!v("aiPlanApproved").checked;
  v("aiOpen").disabled=busy||!jobs.some(j=>j.id===voiceChoice&&j.status==="done");
  v("aiBatch").disabled=busy||batchRunning||!batchChecks.size;
  v("aiBatchStop").classList.toggle("hidden",!batchRunning);
  v("aiBackPlan").disabled=busy||batchRunning;v("aiBatchFormat").disabled=busy||batchRunning;v("aiBatchQuality").disabled=busy||batchRunning;
  v("aiRefresh").disabled=busy||batchRunning;
 }
 async function refreshDrafts(){
  if(draftLoading)return draftLoading;
  draftLoading=(async()=>{
   rows=await api("ai/drafts");
   v("aiDrafts").replaceChildren(new Option("Novo projeto",""),...rows.map(p=>new Option(p.title+" · "+p.kind+(p.wizard_step&&p.wizard_step!=="plan"?" · "+stageNames[stages.indexOf(p.wizard_step)]:"")+(p.cloud_task?" · MCP":""),p.id)));
   v("aiDrafts").value=current?.id||"";
   window.refreshProjectHub?.();
   if(current){const saved=rows.find(p=>p.id===current.id);if(saved?.project_id)current.project_id=saved.project_id;if(saved&&saved.cover!==current.cover){current.cover=saved.cover;drawCover();}}
  })();
  try{await draftLoading}finally{draftLoading=null}
 }
 window.refreshAiDrafts=()=>refreshDrafts().catch(()=>{});
 function show(p){
  current=p;selections={...(p?.selection||{})};voiceChoice=p?.narration_job||p?.bindings?.NARRACAO||"";batchChecks.clear();mediaRows=[];jobs=[];voicePendingId="";
  v("aiPlanForm").classList.toggle("hidden",!!p);v("aiReview").classList.toggle("hidden",!p);
  v("aiApprove").checked=false;v("aiPlanApproved").checked=false;v("aiConfirm").checked=false;v("aiNarrationJob").value="";
  setStage("plan");v("aiTracks").replaceChildren();
  if(!p){v("aiDrafts").value="";return}
  v("aiKind").value=p.kind;v("aiPrompt").value=p.prompt;v("aiTitle").textContent=p.title;v("aiScript").value=p.script;v("aiNarration").value=p.narration;v("aiDescription").value=p.description;
  drawCover();
  const generated=["quiz","ranking"].includes(p.kind);v("aiScript").readOnly=generated;v("aiNarration").readOnly=generated;
  v("aiResume").classList.toggle("hidden",!p.wizard_step||p.wizard_step==="plan");
  if(p.wizard_step&&p.wizard_step!=="plan")v("aiResume").textContent="Retomar: "+stageNames[stages.indexOf(p.wizard_step)]+" →";
 }
 function drawCover(){
  if(!current)return;
  const present=!!current.cover;
  v("aiCoverPreview").classList.toggle("hidden",!present);v("aiCoverEmpty").classList.toggle("hidden",present);v("aiCoverRemove").classList.toggle("hidden",!present);
  if(present)v("aiCoverPreview").src="/api/ai/drafts/"+current.id+"/cover?v="+encodeURIComponent(current.cover);
  else v("aiCoverPreview").removeAttribute("src");
  v("aiCoverBrief").textContent=current.cloud_cover_brief||"A capa selecionada acompanhará o projeto até Vídeos prontos.";
 }
 v("aiCoverFile").onchange=()=>run(async()=>{
  const file=v("aiCoverFile").files[0];if(!file||!current)return;
  if(file.size>20*1024*1024)throw Error("A capa excede 20 MB.");
  const data=new FormData();data.append("cover",file);
  const p=await api("ai/drafts/"+current.id+"/cover",{method:"PUT",body:data});
  current.cover=p.cover;drawCover();v("aiCoverFile").value="";v("aiCoverStatus").textContent="Capa vinculada ao projeto.";
 });
 v("aiCoverRemove").onclick=()=>run(async()=>{
  if(!current||!confirm("Remover a capa deste rascunho?"))return;
  const p=await api("ai/drafts/"+current.id+"/cover",{method:"DELETE"});
  current.cover=p.cover;drawCover();v("aiCoverStatus").textContent="Capa removida.";
 });
 function trackStatus(t){
  const items=mediaRows.filter(m=>t.youtube_url&&m.url===t.youtube_url);
  return items.find(m=>["queued","running"].includes(m.status))||items[0];
 }
 function drawMedia(){
  if(!current)return;
  const root=v("aiTracks");root.replaceChildren();
  const ready=mediaRows.filter(j=>j.status==="done");
  for(const t of current.tracks){
   const box=el("div","ai-track"),top=el("div","label-row");top.append(el("strong","",t.id+" · "+t.title+" — "+t.artist));
   const match=ready.find(m=>t.youtube_url&&m.url===t.youtube_url);
   const preferred=Object.hasOwn(selections,t.id)?selections[t.id]:(current.bindings?.[t.id]||match?.id);
   if(preferred&&ready.some(m=>m.id===preferred))selections[t.id]=preferred;else if(Object.hasOwn(selections,t.id))selections[t.id]="";
   top.append(el("span","pill "+(selections[t.id]?"done":""),selections[t.id]?"Vinculada":"Pendente"));box.append(top);
   if(t.youtube_url){const a=el("a","small-btn","Conferir referência ↗");a.href=t.youtube_url;a.rel="noopener noreferrer";a.target="_blank";box.append(a)}
   else box.append(el("p","hint","Sem link confirmado na pesquisa. Importe ou selecione a mídia local."));
   const select=el("select");select.setAttribute("aria-label","Mídia "+t.id);
   select.append(new Option("Selecionar arquivo da biblioteca",""),...ready.map(m=>new Option(m.title+" · "+m.format.toUpperCase(),m.id)));
   select.value=selections[t.id]||"";
   select.onchange=()=>{selections[t.id]=select.value;v("aiApprove").checked=false;drawMedia()};box.append(select);
   const actions=el("div","item-actions"),file=el("input");file.type="file";file.accept=".mp3,.mp4";file.className="hidden";file.setAttribute("aria-label","Importar arquivo "+t.id);
   const importBtn=el("button","secondary small-btn","Importar MP3 / MP4");importBtn.type="button";importBtn.onclick=()=>file.click();
   file.onchange=()=>{const f=file.files[0];if(!f)return;run(async()=>{
    if(!confirm("Confirma que possui autorização para usar este arquivo local?"))return;
    const data=new FormData();data.append("file",f);data.append("authorized","true");
    const result=await api("media/import",{method:"POST",body:data});selections[t.id]=result.id;v("aiApprove").checked=false;await library();
   })};actions.append(importBtn,file);box.append(actions);
   if(t.youtube_url&&!selections[t.id]){
    const label=el("label","check"),checkbox=el("input");checkbox.type="checkbox";checkbox.checked=batchChecks.has(t.id);
    checkbox.onchange=()=>{checkbox.checked?batchChecks.add(t.id):batchChecks.delete(t.id);updateActions()};
    label.append(checkbox,el("span","","Esta é uma gravação própria ou comprovadamente em domínio público, e o download é permitido pela plataforma."));box.append(label);
    const job=trackStatus(t);
    if(job)box.append(el("p","hint",({queued:"Na fila",running:"Baixando "+Math.round(job.progress||0)+"%",error:"Erro no download",cancelled:"Cancelado",done:"Disponível"}[job.status]||job.status)+" · "+job.message));
   }
   if(busy||batchRunning)for(const e of box.querySelectorAll("button,input,select"))e.disabled=true;
   root.append(box);
  }
  updateActions();
 }
 async function library(){
  if(!current||mediaLoading)return;
  mediaLoading=true;const id=current.id;
  try{const data=await api("media/jobs");if(current?.id!==id)return;const changed=JSON.stringify(data)!==JSON.stringify(mediaRows);mediaRows=data;if(changed||!v("aiTracks").children.length)drawMedia();else updateActions()}
  finally{mediaLoading=false}
 }
 async function refreshVoice(){
  if(!current||voiceLoading)return;voiceLoading=true;const id=current.id;
  try{
   const list=await api("jobs");if(current?.id!==id)return;
   jobs=list;const done=jobs.filter(j=>j.status==="done"),voice=v("aiNarrationJob");
   const matching=done.find(j=>j.id===voicePendingId)||done.find(j=>j.text===current.narration&&JSON.stringify(j.voice_direction||[])===JSON.stringify(current.voice_direction||[]));
   if(matching?.id===voicePendingId){voiceChoice=matching.id;voicePendingId="";}
   if(!done.some(j=>j.id===voiceChoice))voiceChoice=matching?.id||"";
   voice.replaceChildren(new Option("Selecione uma narração concluída",""),...done.map(j=>new Option(j.title+" · "+(j.voice_name||"HeyGen"),j.id)));
   voice.value=voiceChoice;
   const active=jobs.find(j=>["queued","running"].includes(j.status)&&(j.id===voicePendingId||j.text===current.narration));
   v("aiVoiceState").textContent=active?"Gerando narração…":voiceChoice?"Narração pronta":"Aguardando narração";
   updateActions();
  }finally{voiceLoading=false}
 }
 async function save(next=stage){
  if(!current)return;
  if(current.narration!==v("aiNarration").value){voiceChoice="";voicePendingId="";}
  current=await api("ai/drafts/"+current.id,{method:"PUT",body:JSON.stringify({script:v("aiScript").value,narration:v("aiNarration").value,description:v("aiDescription").value,media:Object.fromEntries(Object.entries(selections).filter(([,id])=>id)),narration_job:voiceChoice||null,wizard_step:next})});
 }
 async function toMedia(){
  await save("media");setStage("media");v("aiTracks").replaceChildren();document.querySelector('[data-page="media"]').click();v("aiApprove").checked=false;await library();
 }
 async function toVoice(){
  if(recording||micPending||pending||generationMode==="sts"&&sourceFile)throw Error("Finalize a gravação atual.");
  if(v("scriptInput").value.trim()&&v("scriptInput").value!==current.narration&&!confirm("Substituir o texto atual da narração pelo roteiro do projeto?"))return;
  await save("voice");setStage("voice");selectMode("tts");showNarrationTab("create");
  v("titleInput").value=current.title.slice(0,150);v("scriptInput").value=current.narration;window.setVoiceDirection?.(current.voice_direction||[]);v("confirmUsage").checked=false;counts();navigate("create");await refreshVoice();
 }
 async function toAssembly(){
  await save("assembly");const kind=current.kind,media=Object.fromEntries(Object.entries(selections).filter(([,id])=>id));
  if(kind==="quiz"||kind==="ranking"){
   current=await api("ai/drafts/"+current.id+"/import",{method:"POST"});
   current=await api("ai/drafts/"+current.id+"/bind",{method:"POST",body:JSON.stringify({media,narration:kind==="quiz"?voiceChoice||null:null,confirm:true})});
   await (kind==="quiz"?window.openAiQuiz:window.openAiRanking)(current.project_id);
  }else{
   const opened=current.project_id?await window.openAiVideoProject(current):await window.prefillAiVideo(current,media,voiceChoice);
   if(opened===false)return;
  }
  setStage("assembly");
 }
 async function resume(){
  if(!current)return;const requested=current.wizard_step;
  if(requested==="media")return toMedia();
  if(requested==="voice"||requested==="assembly"){
   await library();
   if(current.tracks.some(t=>!mediaRows.some(m=>m.id===selections[t.id]&&m.status==="done")))return toMedia();
   if(current.kind==="ranking")return toAssembly();
   if(requested==="assembly"){await refreshVoice();if(voiceChoice)return toAssembly()}
   return toVoice();
  }
 }
 const delay=ms=>new Promise(r=>setTimeout(r,ms));
 v("aiBatch").onclick=async()=>{
  if(busy||batchRunning||!current||!batchChecks.size)return;
  const selected=current.tracks.filter(t=>batchChecks.has(t.id)&&t.youtube_url&&!selections[t.id]);
  if(!selected.length||!confirm("Baixar somente as gravações próprias ou comprovadamente em domínio público que você marcou? "+selected.length+" referência(s)."))return;
  batchRunning=true;batchStop=false;v("aiMediaError").textContent="";v("aiApprove").checked=false;drawMedia();
  try{
   for(let i=0;i<selected.length&&!batchStop;i++){
    const t=selected[i];let list=await api("media/jobs");let existing=list.find(m=>m.url===t.youtube_url&&m.status==="done");
    if(existing){selections[t.id]=existing.id;continue}
    // Existing serial downloader remains responsible for validation and the actual authorized download.
    while(list.some(m=>["queued","running"].includes(m.status))&&!batchStop){await delay(1200);list=await api("media/jobs")}
    if(batchStop)break;
    existing=list.find(m=>m.url===t.youtube_url&&m.status==="done");if(existing){selections[t.id]=existing.id;continue}
    const quality=v("aiBatchQuality").value,format=v("aiBatchFormat").value;
    const job=await api("media/jobs",{method:"POST",body:JSON.stringify({url:t.youtube_url,format,quality,authorized:true})});
    v("aiMediaStatus").textContent="Baixando "+(i+1)+" de "+selected.length+" · "+t.title;
    while(!batchStop){
     await delay(1200);list=await api("media/jobs");mediaRows=list;drawMedia();
     const item=list.find(m=>m.id===job.id);
     if(!item||!["queued","running"].includes(item.status)){
      if(item?.status==="done"){selections[t.id]=item.id;batchChecks.delete(t.id)}
      else v("aiMediaError").textContent+="Não concluído: "+t.title+"\n";
      break;
     }
    }
   }
   await library();await save("media");
   v("aiMediaStatus").textContent=batchStop?"Fila interrompida. O download já iniciado pode terminar.":"Fila concluída. Confira os arquivos.";
  }catch(e){v("aiMediaError").textContent=e.message}finally{batchRunning=false;drawMedia()}
 };
 v("aiBatchStop").onclick=()=>{batchStop=true;v("aiMediaStatus").textContent="Interrompendo fila…"};
 v("aiPlanForm").onsubmit=e=>{e.preventDefault();run(async()=>{
  status("Pesquisando e preparando o roteiro…");const plan=await api("ai/drafts",{method:"POST",body:JSON.stringify({kind:v("aiKind").value,prompt:v("aiPrompt").value,confirm_usage:v("aiConfirm").checked})});
  show(plan);await refreshDrafts();status("Plano salvo. Revise antes de continuar.");if(v("aiDiagnostics").open)await refreshLog()
 })};
 window.deleteStudioDraft=async id=>{if(busy||batchRunning)throw Error("Aguarde a tarefa atual.");
  if(!confirm("Mover o projeto e sua montagem vinculada para a lixeira local? Mídias e narrações da biblioteca serão mantidas."))return;
  await api("project-hub/draft/"+id,{method:"DELETE"});
  if(current?.id===id)show(null);await refreshDrafts();status("Projeto movido para a lixeira local.");
 };
 v("aiDelete").onclick=()=>window.deleteStudioDraft(current.id).catch(error);
 v("aiNew").onclick=()=>{if(!busy&&!batchRunning){show(null);v("aiPrompt").value="";error("");status("");v("aiPrompt").focus()}};
 v("aiDrafts").onchange=()=>run(async()=>{show(rows.find(p=>p.id===v("aiDrafts").value)||null);status("")});
 v("aiSave").onclick=()=>run(async()=>{await save("plan");status("Roteiro salvo.")});
 v("aiNextMedia").onclick=()=>run(toMedia);
 v("aiResume").onclick=()=>run(resume);
 v("aiRefresh").onclick=()=>run(library);
 v("aiApprove").onchange=updateActions;v("aiPlanApproved").onchange=updateActions;
 v("aiBackPlan").onclick=()=>run(async()=>{await save("plan");setStage("plan");navigate("aiWizard")});
 v("aiNextVoice").onclick=()=>run(async()=>{if(!v("aiApprove").checked)throw Error("Confirme a revisão de todas as mídias.");if(current.kind==="ranking")await toAssembly();else await toVoice()});
 v("aiBackMedia").onclick=()=>run(toMedia);
 v("aiNarrationJob").onchange=()=>{voiceChoice=v("aiNarrationJob").value;updateActions()};
 v("aiVoiceRefresh").onclick=()=>run(refreshVoice);
 v("aiOpen").onclick=()=>run(async()=>{if(!voiceChoice)throw Error("Selecione uma narração concluída.");await toAssembly()});
 v("aiBackVoice").onclick=()=>run(current?.kind==="ranking"?toMedia:toVoice);
 window.addEventListener("studio:narration-created",e=>{if(current&&stage==="voice"){voicePendingId=e.detail.id;refreshVoice().catch(()=>{})}});
 v("aiBackWizard").onclick=()=>run(async()=>{setStage("plan");v("aiResume").classList.remove("hidden");v("aiResume").textContent="Retomar: Montagem →";navigate("aiWizard")});
 window.openCloudDraft=async id=>{navigate("aiWizard");await run(async()=>{await refreshDrafts();const draft=rows.find(p=>p.id===id);if(!draft)throw Error("Projeto não encontrado ou excluído.");show(draft);status("Projeto aberto. Revise ou retome a etapa salva.")})};
 document.querySelector('[data-page="aiWizard"]').addEventListener("click",()=>{if(!busy&&!batchRunning){setStage("plan");if(current?.wizard_step&&current.wizard_step!=="plan"){v("aiResume").classList.remove("hidden");v("aiResume").textContent="Retomar: "+stageNames[stages.indexOf(current.wizard_step)]+" →"}window.refreshAiDrafts()}});
 setInterval(()=>{if(current&&!busy&&!batchRunning&&stage==="media"&&!v("media").classList.contains("hidden"))library().catch(()=>{});if(current&&!busy&&stage==="voice"&&!v("create").classList.contains("hidden"))refreshVoice().catch(()=>{})},3000);
 progress();window.refreshAiDrafts();
})();
