"use strict";
(() => {
  const v=id=>document.getElementById(id);
  let items=[],tags=[],selected=null,busy=false,request=0;
  const route=id=>"video/projects/"+id+"/publication";
  const file=(p,name,download=false)=>"/api/video/projects/"+p.id+"/files/"+encodeURIComponent(name)+(download?"?download=true":"");
  function error(message=""){v("readyVideosError").textContent=message?.message||message;}
  function controls(){
    for(const id of ["saveReadyVideo","unmarkReadyVideo","deleteReadyVideo","refreshReadyVideos","readyDescription","readyHashtags","readyTag","readyTagFilter","readyCoverFile","readyRemoveCover","copyReadyText"])v(id).disabled=busy;
  }
  function dirty(){
    return selected&&(v("readyDescription").value!==selected.description||v("readyHashtags").value!==selected.hashtags||v("readyTag").value!==(selected.tag_id||"")||
      v("readyCoverFile").files.length||v("readyRemoveCover").checked);
  }
  function canSwitch(){return !busy&&(!dirty()||window.confirm("Descartar as alterações não salvas da publicação?"));}
  function tagOptions(select, title, value="", filter=false){
    select.replaceChildren(new Option(title,""),...(filter?[new Option("Sem tag","none")]:[]),...tags.map(t=>new Option(t.name,t.id)));
    select.value=(filter&&value==="none")||tags.some(t=>t.id===value)?value:"";
  }
  function renderList(){
    const filter=v("readyTagFilter").value;
    const visible=items.filter(p=>!filter||(filter==="none"?!p.tag_id:p.tag_id===filter));
    const list=v("readyVideoList");list.replaceChildren();list.classList.toggle("empty-small",!visible.length);
    if(!visible.length){list.textContent=filter?"Nenhum vídeo nesta categoria.":"Nenhum vídeo marcado como pronto.";return;}
    for(const p of visible){
      const button=el("button","project-open");button.type="button";button.disabled=busy;
      button.setAttribute("aria-pressed",String(selected?.id===p.id));
      const info=el("div");info.append(el("strong","",p.title),el("p","hint",p.artist));
      if(p.tag_name)info.append(el("span","category-tag",p.tag_name));
      button.append(info,el("span","pill done","Pronto"));
      button.addEventListener("click",()=>{if(selected?.id===p.id||!canSwitch())return;show(p);renderList();});
      list.append(button);
    }
  }
  function show(p){
    selected=p||null;
    window.socialPublication?.(selected,()=>dirty()||busy);
    v("readyVideoDetails").classList.toggle("hidden",!p);
    v("readySaveMessage").textContent="";
    if(!p){v("readyVideoPlayer").pause();v("readyVideoPlayer").removeAttribute("src");v("readyVideoPlayer").load();return;}
    v("readyVideoTitle").textContent=p.title;v("readyVideoArtist").textContent=p.artist;
    const url=file(p,"video.mp4");
    v("readyVideoPlayer").src=url+"?v="+encodeURIComponent(p.ready_at);
    v("readyDownloadVideo").href=file(p,"video.mp4",true);
    tagOptions(v("readyTag"),"Sem tag",p.tag_id||"");
    v("readyDescription").value=p.description||"";v("readyHashtags").value=p.hashtags||"";
    v("readyCoverFile").value="";v("readyRemoveCover").checked=false;
    v("readyCoverPreview").classList.toggle("hidden",!p.cover);
    v("readyCoverEmpty").classList.toggle("hidden",!!p.cover);
    v("readyDownloadCover").classList.toggle("hidden",!p.cover);
    v("readyRemoveCoverRow").classList.toggle("hidden",!p.cover);
    if(p.cover){v("readyCoverPreview").src=file(p,p.cover);v("readyDownloadCover").href=file(p,p.cover,true);}
    else{v("readyCoverPreview").removeAttribute("src");v("readyDownloadCover").removeAttribute("href");}
  }
  async function refresh(id){
    const token=++request;error();
    try{
      const [next,nextTags]=await Promise.all([api("video/ready"),api("kanban/tags")]);
      if(token!==request)return;
      items=next;tags=nextTags;
      tagOptions(v("readyTagFilter"),"Todas as tags",v("readyTagFilter").value,true);
      const p=items.find(x=>x.id===(id||selected?.id))||items[0];
      if(id||!dirty()||p?.id!==selected?.id)show(p);
      else tagOptions(v("readyTag"),"Sem tag",v("readyTag").value);
      renderList();
    }catch(e){if(token===request)error(e);}
  }
  window.openReadyVideo=async id=>{
    navigate("readyVideos");
    // Keep edits in the current publication if they have not been saved.
    if(selected?.id===id&&dirty())return;
    if(!canSwitch())return;
    await refresh(id);
  };
  document.querySelector('[data-page="readyVideos"]').addEventListener("click",()=>{if(!busy)refresh();});
  v("readyTagFilter").addEventListener("change",renderList);
  v("refreshReadyVideos").addEventListener("click",()=>{if(canSwitch())refresh(selected?.id);});
  v("readyVideoForm").addEventListener("submit",async e=>{
    e.preventDefault();if(!selected||busy)return;
    const cover=v("readyCoverFile").files[0];
    if(cover&&cover.size>20*1024*1024){error("A capa excede 20 MB.");return;}
    const form=new FormData();form.append("description",v("readyDescription").value);
    form.append("hashtags",v("readyHashtags").value);
    form.append("tag_id",v("readyTag").value||"none");
    if(cover)form.append("cover",cover);
    form.append("remove_cover",String(v("readyRemoveCover").checked));
    busy=true;++request;controls();renderList();error();
    try{
      const p=await api(route(selected.id),{method:"PUT",body:form});
      items=items.map(x=>x.id===p.id?p:x);show(p);v("readySaveMessage").textContent="Publicação salva.";
    }catch(e){error(e);}finally{busy=false;controls();renderList();}
  });
  v("copyReadyText").addEventListener("click",async()=>{
    try{await navigator.clipboard.writeText([v("readyDescription").value.trim(),v("readyHashtags").value.trim()].filter(Boolean).join("\n\n"));v("readySaveMessage").textContent="Texto copiado.";}
    catch(e){error("Não foi possível copiar. Selecione o texto e copie manualmente.");}
  });
  v("deleteReadyVideo").addEventListener("click",async()=>{
    if(!selected||busy||!window.confirm("Excluir definitivamente o MP4 de \""+selected.title+"\" deste computador? O projeto, a capa e os textos salvos serão mantidos. Vídeos publicados nas redes não serão removidos."))return;
    const target=selected;
    busy=true;++request;controls();renderList();error();
    const restore=releaseLocalMedia(file(target,"video.mp4"));
    try{
      const result=await api("video/projects/"+target.id+"/output?ready_at="+encodeURIComponent(target.ready_at),{method:"DELETE"});
      window.studioMeaningOutputDeleted?.(target.id,result);
      window.studioQuizOutputDeleted?.(target.id,result);
      items=items.filter(p=>p.id!==target.id);show(items[0]);
    }catch(e){restore();error(e);}finally{busy=false;controls();renderList();}
  });
  v("unmarkReadyVideo").addEventListener("click",async()=>{
    if(!selected||busy||!window.confirm("Retirar este vídeo da lista? O MP4 e os últimos dados salvos serão mantidos no projeto."))return;
    busy=true;++request;controls();renderList();error();
    try{await api(route(selected.id),{method:"DELETE"});items=items.filter(p=>p.id!==selected.id);show(items[0]);}
    catch(e){error(e);}finally{busy=false;controls();renderList();}
  });
})();
