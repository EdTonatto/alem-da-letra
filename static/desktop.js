"use strict";
(() => {
  const desktop=window.studioDesktop;if(!desktop)return;
  const v=id=>document.getElementById(id);
  v("desktopSettings").classList.remove("hidden");
  for(const id of ["legacyHeygenSetup","legacyOpenAISetup"])v(id).classList.add("hidden");
  v("connectionStorageHint").textContent="As chaves ficam protegidas localmente pelo armazenamento seguro do Windows. Áudios e projetos são salvos na pasta de dados deste usuário.";
  const error=e=>v("desktopSettingsError").textContent=e?.message||"Não foi possível concluir a operação.";
  let busy=false;
  v("desktopSettingsForm").addEventListener("submit",async e=>{
    e.preventDefault();if(busy)return;
    const values={HEYGEN_API_KEY:v("desktopHeyGenKey").value.trim(),OPENAI_API_KEY:v("desktopOpenAIKey").value.trim(),OPENAI_ADMIN_KEY:v("desktopAdminKey").value.trim(),OPENAI_MODEL:v("desktopOpenAIModel").value.trim()};
    for(const key of ["YOUTUBE_ACCESS_TOKEN","YOUTUBE_CLIENT_ID","YOUTUBE_CLIENT_SECRET","YOUTUBE_REFRESH_TOKEN","INSTAGRAM_USER_ID","INSTAGRAM_ACCESS_TOKEN","TIKTOK_ACCESS_TOKEN"])values[key]=v(key).value.trim();
    if(!Object.values(values).some(Boolean))return;
    busy=true;v("desktopSaveSettings").disabled=true;v("desktopSettingsError").textContent="";
    try{await desktop.saveSettings(values);for(const id of ["desktopHeyGenKey","desktopOpenAIKey","desktopAdminKey","desktopOpenAIModel","YOUTUBE_ACCESS_TOKEN","YOUTUBE_CLIENT_ID","YOUTUBE_CLIENT_SECRET","YOUTUBE_REFRESH_TOKEN","INSTAGRAM_USER_ID","INSTAGRAM_ACCESS_TOKEN","TIKTOK_ACCESS_TOKEN"])v(id).value="";}
    catch(e){error(e);busy=false;v("desktopSaveSettings").disabled=false;}
  });
  for(const [id,action] of [["desktopImport","importLegacy"],["desktopOpenData","openData"],["desktopCheckUpdate","checkUpdates"]]){
    v(id).addEventListener("click",async()=>{if(busy)return;busy=true;v(id).disabled=true;v("desktopSettingsError").textContent="";
      try{await desktop[action]();}catch(e){error(e);}finally{busy=false;v(id).disabled=false;}});
  }
})();
