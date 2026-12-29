"use strict";
(()=>{
 const root=document.getElementById("projectOverview"),checks=document.getElementById("setupChecks");
 const labels={plan:"Roteiro",media:"Mídias",voice:"Narração",assembly:"Montagem",meaning:"Significado",sample:"Sample",quiz:"Quiz",ranking:"Ranking",done:"Concluído",rendering:"Renderizando",analyzing:"Analisando",queued:"Na fila",ready:"Em edição",error:"Revisar"};
 let loading=false;
 const search=document.getElementById("projectSearch");
 search.addEventListener("input",()=>window.refreshProjectHub());
 document.getElementById("openMcpInbox").onclick=()=>{const box=document.getElementById("mcpInbox");box.open=true;box.scrollIntoView({block:"start",behavior:"smooth"});document.getElementById("cloudSyncNow").focus()};
 window.refreshProjectHub=async()=>{
  if(loading)return;loading=true;
  try{
   const all=await api("project-hub"), query=search.value.trim().toLocaleLowerCase();
   const rows=all.filter(p=>[p.title,p.source,labels[p.kind]].join(" ").toLocaleLowerCase().includes(query));root.replaceChildren();
   if(!rows.length){root.append(el("p","hint","Nenhum projeto encontrado. Crie com GPT ou envie pelo MCP."));return;}
   const list=el("div","project-hub-list");
   for(const p of rows){
    const row=el("div","project-hub-row"), text=el("div");
    text.append(el("strong","",p.title),el("p","hint",[p.source,labels[p.kind],labels[p.status]||labels[p.step]].filter(Boolean).join(" · ")));
    const open=el("button","secondary","Abrir");open.type="button";
    open.onclick=async()=>{try{
     if(p.draft)await window.openCloudDraft(p.id);
     else if(p.kind==="quiz")await window.openAiQuiz(p.id);
     else if(p.kind==="ranking")await window.openAiRanking(p.id);
     else await window.openAiVideoProject({kind:p.kind,project_id:p.id});
    }catch(e){alert(e.message)}};
    const remove=el("button","secondary","Excluir");remove.type="button";
    remove.disabled=["queued","analyzing","rendering"].includes(p.status);
    remove.onclick=async()=>{try{
     if(p.draft)await window.deleteStudioDraft(p.id);
     else if(confirm("Mover esta montagem para a lixeira local? Mídias e narrações serão mantidas.")){
      await api("project-hub/assembly/"+p.id,{method:"DELETE"});await window.refreshProjectHub();
     }
    }catch(e){alert(e.message)}};
    row.append(text,open,remove);list.append(row);
   }root.append(list);
  }catch(e){root.replaceChildren(el("p","error",e.message))}finally{loading=false}
 };
 async function setup(){
  checks.replaceChildren(el("p","hint","Verificando…"));
  const requests=await Promise.allSettled([api("status"),api("video/status"),api("cloud/status"),api("media/status")]);
  const [voice,video,cloud,media]=requests.map(x=>x.status==="fulfilled"?x.value:{});
  const options=[
   ["HeyGen",voice.configured,"Insira a chave HeyGen abaixo."],
   ["OpenAI",video.configured,"Insira a chave OpenAI abaixo."],
   ["MCP",cloud.configured,"Insira o token de sincronização abaixo."],
   ["FFmpeg",video.ffmpeg,"Instale o componente Media."],
   ["Whisper",video.whisper,"Instale o componente Transcription (alinhamento automático)."],
   ["Ferramentas de importação",media.ready,"Opcional: instale Import tools."]
  ];
  checks.replaceChildren(...options.map(([name,ok,hint])=>{const r=el("div","setup-row");r.append(el("strong","",name),el("span","pill "+(ok?"done":"error"),ok?"Configurado":"Pendente"),el("p","hint",ok?"":hint));return r}));
 }
 document.getElementById("setupRefresh").onclick=setup;
 document.querySelector('[data-page="connection"]').addEventListener("click",setup);
 window.refreshProjectHub();
})();
