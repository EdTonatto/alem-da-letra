"use strict";
(()=>{
 const root=document.getElementById("cloudTasks"),status=document.getElementById("cloudStatus"),button=document.getElementById("cloudSyncNow");
 if(!root||!status||!button)return;
 let busy=false,personalLoaded=false;const toggle=document.getElementById("cloudToggle");let enabled=false,relayEnabled=false;
 const labels={import_draft:"Importar roteiro",edit_draft:"Alterar roteiro",core_edit:"Revisar edição do projeto na nuvem",create_idea:"Criar ideia",narration:"Gerar narração (consome créditos)",prepare:"Preparar montagem (pode consumir créditos GPT)",render:"Renderizar projeto salvo",cover:"Salvar briefing de capa",cover_asset:"Receber imagem de capa",asset_import:"Importar arquivo privado (R2)",wizard_bind:"Conferir seleção do Wizard",media_link:"Corrigir referência de mídia",media_download_corrected:"Baixar mídia com link corrigido"};
 async function refresh(sync=false){
  if(busy)return;busy=true;button.disabled=true;
  try{
   const data=await api("cloud/"+(sync?"sync":"status"),{method:sync?"POST":"GET"});
   status.textContent=!data.configured?"Configure STUDIO_SYNC_TOKEN em Configurações e reinicie o Studio. Ao habilitar, os metadados e roteiros serão sincronizados para a Cloudflare.":(data.error||"Última sincronização: "+(data.last_sync?new Date(data.last_sync*1000).toLocaleString():"aguardando"));
   enabled=data.enabled;relayEnabled=data.relay_enabled;
   const personalBox=document.getElementById("cloudPersonal");
   if(personalBox&&!personalLoaded){
    personalLoaded=true;
    const check=el("input");check.type="checkbox";check.checked=!!data.personal?.enabled;
    const label=el("label",""," Modo pessoal (executar ordens autenticadas do Web sem aprovar cada tarefa no PC)");label.prepend(check);
    const voice=el("select");voice.append(new Option("Sem voz automática – exige revisão local",""));
    try{for(const v of await api("voices"))voice.append(new Option(v.name,v.voice_id))}catch{}
    if(data.personal?.voice_id&&!Array.from(voice.options).some(o=>o.value===data.personal.voice_id))voice.append(new Option("Voz anteriormente configurada",data.personal.voice_id));
    voice.value=data.personal?.voice_id||"";
    const model=el("select");for(const m of ["heygen-voice-1-turbo-free","heygen-voice-1-turbo","heygen-voice-1"])model.append(new Option(m,m));model.value=data.personal?.model||"heygen-voice-1-turbo-free";
    const save=el("button","secondary","Salvar modo pessoal");save.type="button";save.onclick=async()=>{
     if(check.checked&&!confirm("Permitir execução de ordens autenticadas, inclusive narração e montagem que podem consumir créditos? Você confirma os downloads autorizados no Web. Publicação permanece manual."))return;
     try{await api("cloud/personal",{method:"PUT",body:JSON.stringify({enabled:check.checked,voice_id:voice.value||null,model:model.value})});status.textContent="Modo pessoal salvo.";await refresh(true)}catch(e){status.textContent=e.message}
    };
    personalBox.append(label,voice,model,save);
   }
   const relayButton=document.getElementById("cloudRelayToggle"),relayStatus=document.getElementById("cloudRelayStatus");
   if(relayButton){relayButton.disabled=!enabled&&!relayEnabled;relayButton.textContent=relayEnabled?"Desativar acesso remoto a arquivos":"Ativar acesso remoto a arquivos";}
   if(relayStatus)relayStatus.textContent=!relayEnabled?"Arquivos disponíveis apenas no PC.":data.relay_connected?"Canal privado conectado. Arquivos acessíveis no Studio Web.":data.relay_error||"Aguardando conexão privada…";
   const exportButton=document.getElementById("cloudExport");if(exportButton)exportButton.disabled=!data.storage||!enabled;toggle.disabled=!data.configured;toggle.textContent=enabled?"Pausar sincronização":"Ativar sincronização";
   if(data.configured&&!enabled)status.textContent="Sincronização pausada; dados anteriores permanecem na nuvem.";
   root.replaceChildren();
   const pending=(data.tasks||[]).filter(x=>x.status==="awaiting_approval").length;
   const summary=root.closest("details")?.querySelector("summary");if(summary)summary.textContent="Receber do ChatGPT / MCP"+(pending?" · "+pending+" aguardando aprovação":"");
   window.refreshAiDrafts?.();
   for(const row of data.tasks||[]){
    const t=row.task, card=el("div","quiz-step");card.append(el("h3","",t.title),el("p","hint",(labels[t.kind]||t.kind)+" · "+row.status));
    const detail=el("details");detail.append(el("summary","","Dados da solicitação"));const pre=el("pre","");pre.style.whiteSpace="pre-wrap";pre.style.overflowWrap="anywhere";pre.textContent=JSON.stringify(t.payload,null,2);detail.append(pre);card.append(detail);
    if(row.result?.message)card.append(el("p","hint",row.result.message));
    if(row.status==="awaiting_approval"&&enabled){
     let voice,model;
     if(t.kind==="narration"){
      voice=el("select");voice.append(new Option("Escolha voz",""));try{for(const v of await api("voices"))voice.append(new Option(v.name,v.voice_id))}catch(e){card.append(el("p","hint","Vozes indisponíveis; confira a conexão HeyGen."))}card.append(voice);
      model=el("select");for(const m of ["heygen-voice-1-turbo-free","heygen-voice-1-turbo","heygen-voice-1"])model.append(new Option(m,m));card.append(model);
     }
     for(const [approve,label] of [[true,"Aprovar"],[false,"Recusar"]]){
      const b=el("button",approve?"primary":"secondary",label);b.type="button";b.onclick=async()=>{
       if(approve&&!confirm("Aprovar esta tarefa específica? Narração e montagem podem consumir créditos; renderização usa recursos locais."))return;
       b.disabled=true;try{const result=await api("cloud/tasks/"+t.id,{method:"POST",body:JSON.stringify({approve,voice_id:voice?.value||null,model:model?.value||null})});
       if(result.result?.handoff==="wizard")await window.openCloudDraft(result.result.draft_id);
       await refresh(true);
       }catch(e){status.textContent=e.message;b.disabled=false}
      };card.append(b);
     }
    }
    if(row.result?.draft_id&&row.status==="done"){const b=el("button","secondary","Abrir no Wizard");b.onclick=()=>window.openCloudDraft(row.result.draft_id);card.append(b)}
    root.append(card);
   }
  }catch(e){status.textContent=e.message}finally{busy=false;button.disabled=false}
 }
 const exportButton=document.getElementById("cloudExport");
 if(exportButton)exportButton.onclick=async()=>{
  const box=document.getElementById("cloudExportList");box.replaceChildren();
  try{const data=await api("cloud/assets/local");const select=el("select");
   for(const r of data.items)select.append(new Option(r.kind+" · "+r.title+" · "+(r.size/1048576).toFixed(1)+" MB",JSON.stringify({kind:r.kind,id:r.id})));
   const upload=el("button","primary","Enviar selecionado ao R2");upload.type="button";upload.disabled=!data.items.length;
   upload.onclick=async()=>{if(!confirm("Confirma que tem autorização para armazenar este arquivo na nuvem privada? O arquivo local não será apagado."))return;upload.disabled=true;status.textContent="Enviando arquivo ao R2…";
    try{await api("cloud/assets/export",{method:"POST",body:JSON.stringify({...JSON.parse(select.value),authorized:true})});status.textContent="Arquivo enviado ao R2. Disponível no Studio Web.";}catch(e){status.textContent=e.message}finally{upload.disabled=false}};
   box.append(select,upload);
  }catch(e){status.textContent=e.message}
 };
 const relayButton=document.getElementById("cloudRelayToggle");
 if(relayButton)relayButton.onclick=async()=>{if(!relayEnabled&&!confirm("Permitir que sua sessão privada no Studio Web visualize e baixe os arquivos registrados no Studio enquanto este PC estiver ligado? Não são enviados para armazenamento cloud."))return;try{await api("cloud/local-relay",{method:"PUT",body:JSON.stringify({enabled:!relayEnabled})});await refresh()}catch(e){status.textContent=e.message}};
 toggle.onclick=async()=>{try{if(enabled&&!confirm("Pausar envio e recebimento de tarefas? Dados já sincronizados permanecem na nuvem."))return;await api("cloud/enabled",{method:"PUT",body:JSON.stringify({enabled:!enabled})});await refresh(!enabled)}catch(e){status.textContent=e.message}};
 button.onclick=()=>refresh(true);
 document.querySelector('[data-page="aiWizard"]')?.addEventListener("click",()=>refresh());
 refresh();
 setInterval(()=>{if(!document.getElementById("aiWizard").classList.contains("hidden"))refresh()},15000);
})();
