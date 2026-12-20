"use strict";
(()=>{
  const v=id=>document.getElementById(id);
  const platforms={youtube:["socialYoutube","YouTube Shorts"],instagram:["socialInstagram","Instagram Reels"],tiktok:["socialTiktok","TikTok (rascunho)"]};
  const states={queued:"Na fila",uploading:"Enviando",submitted:"Upload aceito",published:"Publicado",draft:"Rascunho entregue",processing:"Processando",error:"Falhou",uncertain:"Conferir na rede"};
  let project=null, isDirty=()=>false, connections={}, history=[], busy=false, timer=null, serial=0;
  const error=e=>v("socialError").textContent=e?.message||e||"";
  const choice=()=>Object.keys(platforms).filter(k=>v(platforms[k][0]).checked&&!v(platforms[k][0]).disabled);
  function controls(){
    for(const [key,[id]] of Object.entries(platforms)){
      v(id).disabled=busy||!connections[key]?.configured||history.some(j=>j.platform===key&&["queued","uploading"].includes(j.status));
      if(!connections[key]?.configured)v(id).checked=false;
    }
    v("socialYoutubeOptions").classList.toggle("hidden",!v("socialYoutube").checked);
    v("socialSubmit").disabled=busy||!project||!choice().length;
    v("socialRefresh").disabled=busy;
  }
  function render(){
    const root=v("socialHistory");root.replaceChildren();
    root.classList.toggle("empty-small",!history.length);
    if(!history.length)root.textContent="Nenhum envio.";
    for(const j of history){
      const row=el("div","project-open");
      const info=el("div");info.append(el("strong","",platforms[j.platform]?.[1]||j.platform),el("p","hint",j.message));
      if(j.url){const link=el("a","secondary","Abrir vídeo");link.href=j.url;link.target="_blank";link.rel="noopener";info.append(link);}
      row.append(info,el("span","pill "+(["published","draft","submitted"].includes(j.status)?"done":j.status==="error"||j.status==="uncertain"?"error":""),states[j.status]||j.status));
      if(j.platform==="tiktok"&&j.remote_id&&!["queued","uploading","published"].includes(j.status)){
        const btn=el("button","secondary","Consultar TikTok");btn.type="button";btn.addEventListener("click",async()=>{
          if(busy||!project)return;busy=true;controls();error();
          try{await api("social/projects/"+project.id+"/jobs/"+j.id+"/check",{method:"POST"});}catch(e){error(e);}finally{busy=false;await refresh();}
        });info.append(btn);
      }
      root.append(row);
    }
    controls();
  }
  async function refresh(){
    if(!project)return;
    const n=++serial,id=project.id;
    clearTimeout(timer);
    try{
      const [c,h]=await Promise.all([api("social/status"),api("social/projects/"+id)]);
      if(n!==serial||project?.id!==id)return;
      connections=c;history=h;
      const root=v("socialConnections");root.replaceChildren();
      for(const [key,[,label]] of Object.entries(platforms))root.append(el("span","pill "+(c[key]?.configured?"done":"error"),label+" · "+(c[key]?.configured?"Credenciais configuradas":"Não configurado")));
      render();
      if(history.some(j=>["queued","uploading"].includes(j.status)))timer=setTimeout(refresh,2000);
    }catch(e){if(n===serial)error(e);}
  }
  window.socialPublication=(p,dirty)=>{
    clearTimeout(timer);++serial;project=p;isDirty=dirty;history=[];connections={};error();
    for(const [id] of Object.values(platforms))v(id).checked=false;
    v("socialAuthorized").checked=false;v("socialKids").value="";render();
    if(p)refresh();
  };
  for(const [id] of Object.values(platforms))v(id).addEventListener("change",controls);
  v("socialRefresh").addEventListener("click",refresh);
  v("socialForm").addEventListener("submit",async e=>{
    e.preventDefault();if(busy||!project)return;
    const selected=choice();if(!selected.length)return;
    if(isDirty()){error("Salve a descrição, hashtags e capa antes de publicar.");return;}
    if(!v("socialAuthorized").checked){error("Confirme a autorização e o envio.");return;}
    if(selected.includes("youtube")&&!v("socialKids").value){error("Informe se o vídeo é destinado a crianças.");return;}
    if(!window.confirm("Enviar agora para "+selected.map(k=>platforms[k][1]).join(", ")+"? YouTube: "+v("socialPrivacy").value+". TikTok será apenas rascunho."))return;
    const id=project.id;busy=true;controls();error();
    try{
      await api("social/projects/"+id,{method:"POST",body:JSON.stringify({platforms:selected,confirm:true,privacy:v("socialPrivacy").value,made_for_kids:v("socialKids").value==="true",ready_at:project.ready_at})});
      v("socialAuthorized").checked=false;
      for(const [field] of Object.values(platforms))v(field).checked=false;
    }catch(e){error(e);}finally{busy=false;await refresh();}
  });
})();
