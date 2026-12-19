"use strict";
(() => {
  const v=id=>document.getElementById(id);
  let ready=false, jobs=[], busy=false, timer=null, loading=false;
  const active=p=>["queued","running"].includes(p.status);
  const error=e=>v("mediaError").textContent=e?.message||String(e||"");
  function update(){
    const audio=v("mediaFormat").value==="mp3";
    v("mediaQualityRow").classList.toggle("hidden",audio);
    v("mediaFormatHint").textContent=audio?"MP3 de áudio a 192 kbps.":"MP4 com áudio, na maior resolução disponível até o limite escolhido.";
    v("mediaDownload").disabled=!ready||busy||jobs.some(active)||!v("mediaAuthorized").checked;
  }
  async function status(){
    try{
      const s=await api("media/status");ready=s.ready;
      v("mediaStatus").replaceChildren(...Object.entries(s.dependencies).map(([k,on])=>el("span","pill "+(on?"done":"error"),k+" · "+(on?"OK":"Ausente"))));
      v("mediaSetup").classList.toggle("hidden",ready);
    }catch(e){ready=false;error(e);}
    update();
  }
  function button(label,action){
    const btn=el("button","secondary small-btn",label);btn.type="button";btn.addEventListener("click",action);return btn;
  }
  function draw(){
    const root=v("mediaJobs");root.replaceChildren();root.classList.toggle("empty-small",!jobs.length);
    if(!jobs.length){root.textContent="Nenhum download.";return;}
    for(const p of jobs){
      const row=el("div","media-job");
      const top=el("div","label-row");top.append(el("strong","",p.title),el("span","pill "+(p.status==="done"?"done":p.status==="error"?"error":""),p.format.toUpperCase()+" · "+({queued:"Na fila",running:"Baixando",done:"Pronto",error:"Erro",cancelled:"Cancelado"}[p.status]||p.status)));
      row.append(top,el("p","media-message",p.message));
      if(p.size)row.append(el("p","media-message",(p.size/1048576).toFixed(1)+" MB"));
      if(active(p)){
        const prog=el("progress","media-progress");prog.max=100;prog.value=p.progress||0;prog.setAttribute("aria-label","Progresso do download");row.append(prog);
      }
      const actions=el("div","item-actions");
      if(active(p)){
        actions.append(button("Cancelar",async()=>{try{await api("media/jobs/"+p.id+"/cancel",{method:"POST"});await refresh();}catch(e){error(e);}}));
      }else{
        if(p.status==="done"){
          const link=el("a","secondary small-btn","↓ "+p.format.toUpperCase());link.href="/api/media/jobs/"+p.id+"/file";actions.append(link);
          actions.append(button("Usar no vídeo",()=>window.useMediaForVideo(p.id)));
        }
        actions.append(button("Excluir",async()=>{if(!window.confirm("Excluir este arquivo da biblioteca? Projetos que já o copiaram permanecem intactos."))return;
          try{await api("media/jobs/"+p.id,{method:"DELETE"});await refresh();}catch(e){error(e);}
        }));
      }
      row.append(actions);root.append(row);
    }
  }
  async function refresh(){
    if(loading)return;
    clearTimeout(timer);loading=true;
    try{jobs=await api("media/jobs");draw();}
    catch(e){error(e);}
    finally{loading=false;update();if(jobs.some(active))timer=setTimeout(refresh,1200);}
  }
  v("mediaFormat").addEventListener("change",update);
  v("mediaAuthorized").addEventListener("change",update);
  v("mediaForm").addEventListener("submit",async e=>{
    e.preventDefault();if(!ready||busy||jobs.some(active)||!v("mediaAuthorized").checked)return;
    busy=true;error("");update();
    try{
      await api("media/jobs",{method:"POST",body:JSON.stringify({url:v("mediaUrl").value,format:v("mediaFormat").value,quality:v("mediaQuality").value,authorized:v("mediaAuthorized").checked})});
      v("mediaAuthorized").checked=false;v("mediaUrl").value="";await refresh();
    }catch(e){error(e);}finally{busy=false;update();}
  });
  document.querySelector('[data-page="media"]').addEventListener("click",()=>{status();refresh();});
  update();
})();
