"use strict";
(() => {
  const tauri = window.__TAURI__?.core;
  if (!window.studioDesktop && tauri && location.hostname === "127.0.0.1") {
    const call = (path, method="GET", data) => api("desktop/modular/"+path, {
      method, ...(data === undefined ? {} : {body:JSON.stringify(data)})
    });
    window.studioDesktop = Object.freeze({
      saveSettings: async values => {await call("settings","POST",values); return tauri.invoke("restart_studio");},
      importLegacy: async () => {
        const source = await tauri.invoke("choose_legacy");
        if (!source || !confirm("Feche o Studio antigo. Copiar projetos e configurações?")) return false;
        await call("import","POST",{source}); await tauri.invoke("restart_studio"); return true;
      },
      openData: () => call("data","POST"),
      checkUpdates: () => tauri.invoke("external_link",{url:"https://github.com/EdTonatto/alem-da-letra/releases"}),
      componentManager: () => tauri.invoke("component_manager")
    });
    document.addEventListener("click",event=>{
      const link=event.target.closest("a[href]");
      if(link && link.protocol==="https:" && link.origin!==location.origin){
        event.preventDefault(); tauri.invoke("external_link",{url:link.href}).catch(console.error);
      }
    },true);
  }
  const desktop=window.studioDesktop;if(!desktop)return;
  const v=id=>document.getElementById(id);
  v("desktopSettings").classList.remove("hidden");
  for(const id of ["legacyHeygenSetup","legacyOpenAISetup"])v(id).classList.add("hidden");
  v("connectionStorageHint").textContent="As chaves ficam protegidas localmente pelo armazenamento seguro do Windows. Áudios e projetos são salvos na pasta de dados deste usuário.";
  const error=e=>v("desktopSettingsError").textContent=e?.message||String(e||"Não foi possível concluir a operação.");
  let busy=false;
  if(desktop.componentManager){
    const button=document.createElement("button");
    button.className="secondary";button.type="button";button.textContent="Gerenciar componentes";
    v("desktopCheckUpdate").after(button);
    button.addEventListener("click",async()=>{button.disabled=true;try{await desktop.componentManager();}catch(e){error(e);button.disabled=false;}});
    const prefs=document.createElement("div");prefs.className="item-actions";
    const keep=document.createElement("input"), start=document.createElement("input");keep.type=start.type="checkbox";
    const label=(check,text)=>{const l=document.createElement("label");l.className="check";l.append(check,document.createTextNode(text));return l};
    const save=document.createElement("button");save.type="button";save.className="secondary";save.textContent="Salvar preferências";
    prefs.append(label(keep,"Manter na bandeja"),label(start,"Iniciar com Windows"),save);v("desktopSettings").append(prefs);
    api("desktop/modular/preferences").then(p=>{keep.checked=p.keepRunning;start.checked=p.startLogin}).catch(error);
    save.onclick=async()=>{try{const p=await api("desktop/modular/preferences",{method:"PUT",body:JSON.stringify({keepRunning:keep.checked,startLogin:start.checked})});keep.checked=p.keepRunning;start.checked=p.startLogin;}catch(e){error(e)}};
    v("desktopCheckUpdate").textContent="Ver versões disponíveis";
  }
  v("desktopSettingsForm").addEventListener("submit",async e=>{
    e.preventDefault();if(busy)return;
    const values={STUDIO_SYNC_TOKEN:v("desktopSyncToken")?.value.trim()||"",HEYGEN_API_KEY:v("desktopHeyGenKey").value.trim(),OPENAI_API_KEY:v("desktopOpenAIKey").value.trim(),OPENAI_ADMIN_KEY:v("desktopAdminKey").value.trim(),OPENAI_MODEL:v("desktopOpenAIModel").value.trim()};
    for(const key of ["YOUTUBE_ACCESS_TOKEN","YOUTUBE_CLIENT_ID","YOUTUBE_CLIENT_SECRET","YOUTUBE_REFRESH_TOKEN","INSTAGRAM_USER_ID","INSTAGRAM_ACCESS_TOKEN","TIKTOK_ACCESS_TOKEN"])values[key]=v(key).value.trim();
    if(!Object.values(values).some(Boolean))return;
    busy=true;v("desktopSaveSettings").disabled=true;v("desktopSettingsError").textContent="";
    try{await desktop.saveSettings(values);for(const id of ["desktopHeyGenKey","desktopOpenAIKey","desktopAdminKey","desktopOpenAIModel","YOUTUBE_ACCESS_TOKEN","YOUTUBE_CLIENT_ID","YOUTUBE_CLIENT_SECRET","YOUTUBE_REFRESH_TOKEN","INSTAGRAM_USER_ID","INSTAGRAM_ACCESS_TOKEN","TIKTOK_ACCESS_TOKEN"])v(id).value="";if(v("desktopSyncToken"))v("desktopSyncToken").value="";}
    catch(e){error(e);busy=false;v("desktopSaveSettings").disabled=false;}
  });
  for(const [id,action] of [["desktopImport","importLegacy"],["desktopOpenData","openData"],["desktopCheckUpdate","checkUpdates"]]){
    v(id).addEventListener("click",async()=>{if(busy)return;busy=true;v(id).disabled=true;v("desktopSettingsError").textContent="";
      try{await desktop[action]();}catch(e){error(e);}finally{busy=false;v(id).disabled=false;}});
  }
})();
