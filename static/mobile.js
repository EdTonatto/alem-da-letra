"use strict";
(() => {
  const v=id=>document.getElementById(id), desktop=window.studioDesktop;
  const remote=location.protocol==="https:"&&!desktop;
  const nav=document.querySelector(".sidebar nav"), more=v("mobileMore");
  more.addEventListener("click",()=>{
    const expanded=nav.classList.toggle("more-open");more.setAttribute("aria-expanded",String(expanded));
  });
  document.querySelectorAll(".sidebar nav [data-page]").forEach(btn=>btn.addEventListener("click",()=>{
    nav.classList.remove("more-open");more.setAttribute("aria-expanded","false");
    if(matchMedia("(max-width:800px)").matches)window.scrollTo(0,0);
  }));
  let refreshTimer=null, activityLoading=false;
  const labels={queued:"Na fila",analyzing:"Analisando",rendering:"Renderizando",running:"Processando",uploading:"Enviando",done:"Concluído",ready:"Em edição",error:"Revisar",canceled:"Cancelado"};
  async function activity(){
    if(activityLoading)return;
    activityLoading=true;
    try{
      const [video,quiz,voice,media]=await Promise.all([api("video/projects"),api("quiz/projects"),api("jobs"),api("media/jobs")]);
      const pending=new Set(["queued","analyzing","rendering","running","uploading"]);
      const data=[...video.map(x=>({...x,kind:x.video_type==="sample"?"Samples":"Significado",route:"video"})),...quiz.map(x=>({...x,kind:"Quiz",route:"video",quiz:true})),...voice.map(x=>({...x,kind:"Narração",route:"create"})),...media.map(x=>({...x,kind:"Mídia",route:"media"}))]
        .sort((a,b)=>Number(pending.has(b.status))-Number(pending.has(a.status))||String(b.created_at||"").localeCompare(String(a.created_at||""))).slice(0,30);
      // Only active jobs need a detailed status; the list itself is cheap.
      await Promise.all(data.filter(x=>pending.has(x.status)&&x.route==="video").map(async x=>{
        try{const d=await api((x.quiz?"quiz":"video")+"/projects/"+x.id);x.message=d.message;x.progress=d.quiz_render_progress;const frames=/HTML cinematográfico: (\d+)\/(\d+) quadros/.exec(d.message||"");if(frames)x.progress={completed:+frames[1],total:+frames[2],unit:"quadros"};}catch(_){}
      }));
      const root=v("activityList"), fragment=document.createDocumentFragment();
      for(const x of data){
        const card=el("article","activity-item");const heading=el("div","label-row");heading.append(el("strong","",x.title||x.name||x.kind),el("span","pill "+(pending.has(x.status)?"running":x.status),labels[x.status]||x.status));card.append(heading,el("p","hint",x.kind+(x.message?" · "+x.message:"")));
        if(x.progress&&Number.isFinite(x.progress.completed)&&x.progress.total>0){const progress=document.createElement("progress");progress.max=x.progress.total;progress.value=x.progress.completed;progress.style.width="100%";card.append(progress,el("p","hint",x.progress.completed+" / "+x.progress.total+(x.progress.unit?" "+x.progress.unit:"")));}
        if(pending.has(x.status)&&!x.progress)card.append(el("p","hint","Em processamento no PC"));
        const button=el("button","secondary","Abrir área");button.type="button";button.addEventListener("click",()=>{document.querySelector('[data-page="'+x.route+'"]').click();if(x.route==="video")v(x.quiz?"quizType":x.video_type==="sample"?"sampleType":"meaningType").click();});card.append(button);fragment.append(card);
      }
      if(!data.length)fragment.append(el("p","hint","Nenhum trabalho registrado."));
      root.replaceChildren(fragment);v("activityError").textContent="";
    }catch(e){v("activityError").textContent=e.message||"Não foi possível consultar o PC.";}
    finally{activityLoading=false;}
  }
  v("activityRefresh").addEventListener("click",activity);
  document.querySelector('[data-page="activity"]').addEventListener("click",activity);
  setInterval(()=>{if(!document.hidden&&!v("activity").classList.contains("hidden"))activity();},3500);
  if(remote){
    // Upload progress is real bytes sent, not a simulated timer. An aborted
    // request is never retransmitted automatically (it may already be processed).
    let uploads=new Set();
    window.studioMobileUpload=(url,options)=>new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest(), status=v("mobileUploadStatus"), progress=v("mobileUploadProgress");
      xhr.open(options.method||"POST",url);for(const [key,value] of Object.entries(options.headers||{}))xhr.setRequestHeader(key,value);
      uploads.add(xhr);status.classList.remove("hidden");v("mobileUploadCancel").disabled=false;progress.removeAttribute("value");
      v("mobileUploadText").textContent="Enviando arquivo…";
      const finish=()=>{uploads.delete(xhr);if(!uploads.size)status.classList.add("hidden");};
      xhr.upload.onprogress=e=>{if(e.lengthComputable){progress.value=Math.round(e.loaded/e.total*100);v("mobileUploadText").textContent="Enviando · "+progress.value+"%";}};
      xhr.upload.onload=()=>{progress.value=100;v("mobileUploadText").textContent="Enviado · processando no PC…";v("mobileUploadCancel").disabled=true;};
      xhr.onload=()=>{finish();resolve({ok:xhr.status>=200&&xhr.status<300,status:xhr.status,json:async()=>JSON.parse(xhr.responseText)});};
      xhr.onerror=()=>{finish();reject(Error("Conexão interrompida. Confira se o arquivo ou projeto já chegou ao PC antes de reenviar."));};
      xhr.onabort=()=>{finish();reject(Error("Envio interrompido. Confira os projetos no PC antes de reenviar."));};
      xhr.send(options.body);
    });
    v("mobileUploadCancel").addEventListener("click",()=>{for(const xhr of uploads)xhr.abort();});
    if(navigator.share&&navigator.canShare){
      const button=v("mobileShareVideo"), status=v("mobileShareStatus");let prepared=null;
      button.classList.remove("hidden");status.classList.remove("hidden");
      button.addEventListener("click",async()=>{
        const url=v("readyDownloadVideo").href;
        if(!url||!v("readyDownloadVideo").getAttribute("href"))return;
        if(prepared?.url===url){
          try{await navigator.share({files:[prepared.file]});}catch(e){if(e.name!=="AbortError")status.textContent="Não foi possível abrir o compartilhamento. Use Baixar MP4.";}
          return;
        }
        prepared=null;button.disabled=true;status.textContent="Preparando o MP4 no celular…";
        try{
          const result=await fetch(url);if(!result.ok)throw Error("Vídeo indisponível.");
          // Cap in-memory sharing to 100 MB; the direct download has no such cap.
          if(Number(result.headers.get("Content-Length"))>100*1024*1024)throw Error("Vídeo grande. Use Baixar MP4.");
          const blob=await result.blob();if(blob.size>100*1024*1024)throw Error("Vídeo grande. Use Baixar MP4.");
          const file=new File([blob],"alem-da-letra.mp4",{type:"video/mp4"});
          if(!navigator.canShare({files:[file]}))throw Error("Compartilhamento de arquivo indisponível. Use Baixar MP4.");
          prepared={url,file};button.textContent="Compartilhar MP4";status.textContent="Arquivo pronto. Toque em Compartilhar MP4.";
        }catch(e){status.textContent=e.message;button.textContent="Preparar compartilhamento";}finally{button.disabled=false;}
      });
      new MutationObserver(()=>{prepared=null;button.textContent="Preparar compartilhamento";status.textContent="";}).observe(v("readyDownloadVideo"),{attributes:true,attributeFilter:["href"]});
    }
    v("remoteSettings").classList.remove("hidden");v("mobileOnline").classList.remove("hidden");
    ["legacyHeygenSetup","legacyOpenAISetup"].forEach(id=>v(id).classList.add("hidden"));
    v("connectionStorageHint").textContent="As chaves e arquivos ficam exclusivamente no computador. Altere as credenciais pelo Studio Windows.";
    if("serviceWorker" in navigator&&window.isSecureContext)navigator.serviceWorker.register("/sw.js").catch(()=>{});
    function message(text,expired=false){
      const banner=v("mobileBanner");banner.replaceChildren(document.createTextNode(text));
      if(expired){const link=el("a","","Parear novamente (salve o que puder antes de sair)");link.href="/mobile/pair";banner.append(document.createElement("br"),link);}
      banner.classList.remove("hidden");v("mobileOnline").textContent=expired?"Sessão expirada":"PC indisponível";v("mobileOnline").classList.add("offline");
    }
    async function check(){
      try{
        const session=await api("mobile/session");
        if(!session.mobile)throw Error("Entrada mobile indisponível.");
        v("mobileDeviceLabel").textContent=session.label||"Dispositivo autorizado";
        v("mobileOnline").textContent="● PC online";v("mobileOnline").classList.remove("offline");v("mobileBanner").classList.add("hidden");
      }catch(e){message(e.status===401||e.status===403?"A sessão não está mais autorizada. Abra Conexões no PC para parear.":"Sem conexão com o PC. Verifique o Studio e o Tailscale; trabalhos já iniciados continuam no computador.",e.status===401||e.status===403);}
    }
    check();setInterval(()=>{if(!document.hidden)check();},5000);
    window.addEventListener("online",check);window.addEventListener("offline",()=>message("Sem conexão com o PC."));
    document.addEventListener("visibilitychange",()=>{if(!document.hidden){check();if(!v("activity").classList.contains("hidden"))activity();}});
    v("mobileLogout").addEventListener("click",async()=>{
      if(!confirm("Desconectar este dispositivo? Será necessário parear novamente."))return;
      try{await api("mobile/logout",{method:"POST"});location.replace("/mobile/pair");}catch(e){v("remoteError").textContent=e.message;}
    });
  }
  if(!desktop)return;
  v("mobileSettings").classList.remove("hidden");
  let config=null,busy=false,pair=null;
  function clearPair(){pair=null;clearTimeout(refreshTimer);v("mobilePairBox").classList.add("hidden");v("mobilePairQR").removeAttribute("src");v("mobilePairCode").textContent="";}
  function show(data,updateInput=true){
    config=data;
    if(updateInput)v("mobileOrigin").value=data.origin||"";
    v("mobileStatus").textContent=!data.available?"Porta 8768 ocupada. Libere-a e reinicie o Studio.":data.origin?"Ativado · "+data.origin:"Desativado · somente desktop";
    v("mobileStatus").className="mobile-status "+(data.origin&&data.available?"mobile-online":"hint");
    v("mobileEnable").disabled=busy||!data.available;v("mobileDisable").disabled=busy||!data.origin;
    v("mobileMakePair").disabled=busy||!data.available||!data.origin;
    const root=v("mobileDevices");root.replaceChildren();
    if(!data.devices.length)root.append(el("p","hint","Nenhum dispositivo autorizado."));
    for(const d of data.devices){
      const row=el("div","mobile-device"),desc=el("div");desc.append(el("strong","",d.label),el("span","hint",d.identity));const button=el("button","secondary delete","Revogar");
      button.type="button";button.addEventListener("click",async()=>{if(!confirm("Revogar acesso de "+d.label+"?"))return;await perform(async()=>{await api("mobile/admin/devices/"+d.id,{method:"DELETE"});return api("mobile/admin");});});
      row.append(desc,button);root.append(row);
    }
  }
  async function perform(fn){if(busy)return;busy=true;v("mobileError").textContent="";if(config)show(config,false);
    try{const data=await fn();if(data?.devices)show(data);}catch(e){v("mobileError").textContent=e.message||"Não foi possível configurar.";}
    finally{busy=false;if(config)show(config,false);}}
  async function load(){try{show(await api("mobile/admin"));}catch(e){v("mobileError").textContent=e.message;}}
  v("mobileConfigForm").addEventListener("submit",e=>{e.preventDefault();const origin=v("mobileOrigin").value.trim();if(config?.origin&&config.origin!==origin&&!confirm("Alterar endereço revogará todos os dispositivos. Continuar?"))return;perform(async()=>{const data=await api("mobile/admin",{method:"PUT",body:JSON.stringify({origin})});clearPair();return data;});});
  v("mobileDisable").addEventListener("click",()=>{if(confirm("Desativar o acesso e revogar todos os dispositivos?"))perform(async()=>{const data=await api("mobile/admin",{method:"PUT",body:JSON.stringify({origin:""})});clearPair();return data;});});
  v("mobileMakePair").addEventListener("click",()=>perform(async()=>{
    const data=await api("mobile/admin/pair",{method:"POST"});clearPair();pair=data;
    v("mobilePairCode").textContent=data.code;v("mobilePairBox").classList.remove("hidden");
    v("mobilePairQR").classList.toggle("hidden",!data.qr);if(data.qr)v("mobilePairQR").src=data.qr;
    refreshTimer=setTimeout(clearPair,Math.max(0,data.expires*1000-Date.now()));
  }));
  v("mobileCopyPair").addEventListener("click",async()=>{if(!pair)return;try{await navigator.clipboard.writeText(pair.url);v("mobilePairExpiry").textContent="Link copiado · válido por cinco minutos.";}catch(_){v("mobileError").textContent="Não foi possível copiar. Use o QR Code ou o código temporário."; }});
  document.querySelector('[data-page="connection"]').addEventListener("click",load);load();
  if(desktop.mobilePreferences&&desktop.setMobilePreferences){
    const save=async()=>{try{const prefs=await desktop.setMobilePreferences({keepRunning:v("mobileKeepRunning").checked,startLogin:v("mobileStartLogin").checked});v("mobileKeepRunning").checked=prefs.keepRunning;v("mobileStartLogin").checked=prefs.startLogin;}catch(e){v("mobileError").textContent=e.message;}};
    desktop.mobilePreferences().then(p=>{v("mobileKeepRunning").checked=p.keepRunning;v("mobileStartLogin").checked=p.startLogin;}).catch(e=>v("mobileError").textContent=e.message);
    v("mobileKeepRunning").addEventListener("change",save);v("mobileStartLogin").addEventListener("change",save);
  }else{v("mobileKeepRunning").disabled=true;v("mobileStartLogin").disabled=true;}
})();
