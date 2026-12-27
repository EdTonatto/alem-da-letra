"use strict";
(() => {
  const v = id => document.getElementById(id);
  const captions = window.StudioCaptions;
  let sampleMode=false;
  let project = null, draft = null, busy = false, timer = null, opening = false, requestedId = null, pollFailures = 0;
  let selectedIndex=null, selectedTail=false, manualOrigins=null, sourceShiftDirty=false, editHistory=[];
  let segmentPreview=null, segmentPreviewTimer=null;
  let cinemaMotion=null, cinemaRaf=null, cinemaModel=null;
  const cinemaIds=["videoRenderer","cinemaTheme","cinemaDim","cinemaBlur","cinemaWave","musicLoudVolume"];
  const sampleFields=["sampleYearA","sampleYearB","sampleTitleB","sampleArtistB","sampleRelation","sampleConnection"];
  function sampleMetadata(){
    const track=(title,artist,year)=>({title:v(title).value.trim(),artist:v(artist).value.trim(),year:v(year).value?Number(v(year).value):null});
    return {a:track("videoTitle","videoArtist","sampleYearA"),b:track("sampleTitleB","sampleArtistB","sampleYearB"),relationship:v("sampleRelation").value||"sample",connection:v("sampleConnection").value.trim()};
  }
  function sampleControls(){
    for(const id of ["sampleInput","sampleMetadataFields"])v(id).classList.toggle("hidden",!sampleMode);
    for(const id of sampleFields)v(id).disabled=!sampleMode;
    for(const id of ["sampleTitleB","sampleArtistB"])v(id).required=sampleMode;
    v("sampleKit").disabled=!sampleMode;
    v("extraMusic").required=sampleMode;v("extraMusic").multiple=!sampleMode;
    v("extraMusicLabel").textContent=sampleMode?"Música B · áudio ou videoclipe original":"Músicas ou videoclipes adicionais B–D (opcional)";
    v("analysisMode").disabled=sampleMode;
    if(sampleMode){v("analysisMode").value="auto";v("scriptFormat").value="detailed";v("inputBackgroundPriority").value="background";}
    changeMode();updateTrackList();
  }
  function selectVideoKind(kind){
    const next=kind==="sample";
    if(next!==sampleMode){
      if(!canReplaceProject())return false;
      resetVideoProject(false);sampleMode=next;sampleControls();list();
    }
    return true;
  }
  window.selectStudioVideoKind=selectVideoKind;
  v("sampleKit").addEventListener("change",async()=>{
    const file=v("sampleKit").files[0];if(!file)return;
    try{
      if(file.size>100000)throw Error("O JSON excede 100 KB.");
      const k=JSON.parse(await file.text()),m=k.metadata;
      if(k.schema!=="alem-da-letra-sample/v1"||!m?.a||!m?.b||typeof k.script!=="string"||!k.script.trim()||k.script.length>30000)throw Error("Importe Sample_Projeto.json válido, gerado pela skill.");
      for(const t of [m.a,m.b])if(typeof t.title!=="string"||!t.title.trim()||t.title.length>100||typeof t.artist!=="string"||!t.artist.trim()||t.artist.length>100||t.year!=null&&(!Number.isInteger(t.year)||t.year<1800||t.year>2100))throw Error("Confira títulos, artistas e anos no kit.");
      if(!["sample","interpolation","comparison","cover"].includes(m.relationship)||typeof(m.connection??"")!=="string"||(m.connection??"").length>160)throw Error("Relação inválida.");
      for(const [id,value] of [["videoTitle",m.a.title],["videoArtist",m.a.artist],["sampleYearA",m.a.year??""],["sampleTitleB",m.b.title],["sampleArtistB",m.b.artist],["sampleYearB",m.b.year??""],["sampleRelation",m.relationship],["sampleConnection",m.connection||""],["videoScript",k.script]])v(id).value=value;
      sampleControls();error("inputWizardError","");setInputStep(1);
    }catch(e){error("inputWizardError",e);}finally{v("sampleKit").value="";}
  });
  function cinemaSettings(){return {theme:v("cinemaTheme").value||"cinematic",dim:+v("cinemaDim").value,blur:+v("cinemaBlur").value,visualizer:+v("cinemaWave").value,dynamic:v("cinemaDynamic").checked,retention:v("cinemaRetention").checked,hook_text:v("cinemaHookText").value.trim()};}
  function cinemaControls(){
    const enabled=v("videoRenderer").value==="cinematic";
    v("retentionControls").classList.toggle("hidden",false);v("cinemaHookText").disabled=!v("cinemaRetention").checked;
    v("cinemaSettings").classList.toggle("hidden",!enabled);v("cinemaReview").classList.toggle("hidden",!enabled);
    for(const [id,suffix] of [["cinemaDim","%"],["cinemaBlur",""],["cinemaWave","%"],["musicLoudVolume","%"]])v(id+"Label").textContent=v(id).value+suffix;
  }
  function setCinemaSettings(p){
    const c=p.cinematic_settings||{};
    v("videoRenderer").value=p.video_type==="sample"?"cinematic":p.video_renderer||"classic";v("videoRenderer").disabled=p.video_type==="sample";v("sampleRenderHint").classList.toggle("hidden",p.video_type!=="sample");v("cinemaTheme").value=c.theme||"cinematic";
    v("cinemaDim").value=c.dim??32;v("cinemaBlur").value=c.blur??0;v("cinemaWave").value=c.visualizer??65;
    v("cinemaRetention").checked=!!c.retention;v("cinemaHookText").value=c.hook_text||"";
    v("cinemaDynamic").checked=c.dynamic??true;v("musicLoudVolume").value=Math.round((p.music_loud_volume??.95)*100);cinemaControls();
  }
  function cinemaOptions(){return {video_renderer:v("videoRenderer").value,cinematic_settings:cinemaSettings(),music_loud_volume:+v("musicLoudVolume").value/100};}
  function stopCinemaPreview(clear=false){
    v("cinemaPreviewVideo").pause();
    if(cinemaRaf!==null){cancelAnimationFrame(cinemaRaf);cinemaRaf=null;}
    if(clear){cinemaMotion=null;cinemaModel=null;v("cinemaPreviewVideo").removeAttribute("src");v("cinemaPreviewVideo").load?.();v("cinemaPreviewLayer").replaceChildren();v("cinemaPreviewShell").classList.add("hidden");v("cinemaTransport").classList.add("hidden");v("cinemaPreviewStatus").textContent="Prévia vertical com a mesma timeline, fundos e mixagem do MP4.";}
  }
  function cinemaSeek(){
    if(!cinemaMotion||!cinemaModel)return;
    const time=v("cinemaPreviewVideo").currentTime;
    cinemaMotion.seek(Math.floor(time*cinemaModel.fps));
    v("cinemaScrub").value=String(time);v("cinemaTime").textContent=fmt(time)+" / "+fmt(cinemaModel.duration);
  }
  v("cinemaPlay").addEventListener("click",async()=>{const player=v("cinemaPreviewVideo");if(player.paused){try{await player.play();}catch(e){v("cinemaPreviewStatus").textContent=e.message;}}else player.pause();});
  v("cinemaScrub").addEventListener("input",()=>{if(cinemaMotion){v("cinemaPreviewVideo").currentTime=+v("cinemaScrub").value;cinemaSeek();}});
  v("cinemaPreviewVideo").addEventListener("play",()=>{v("cinemaPlay").textContent="⏸ Pausar";});
  for(const event of ["pause","ended"])v("cinemaPreviewVideo").addEventListener(event,()=>{v("cinemaPlay").textContent="▶ Reproduzir";});
  function cinemaTick(){cinemaSeek();cinemaRaf=v("cinemaPreviewVideo").paused?null:requestAnimationFrame(cinemaTick);}
  function cinemaResize(){if(cinemaMotion)cinemaMotion.root.style.transform="scale("+v("cinemaPreviewShell").clientWidth/1080+")";}
  if(typeof ResizeObserver!=="undefined")new ResizeObserver(cinemaResize).observe(v("cinemaPreviewShell"));
  v("cinemaPreviewVideo").addEventListener("play",()=>{stopSegmentPreview();v("musicPreview").pause();v("narrationPreview").pause();v("outputVideo").pause();if(cinemaRaf===null)cinemaTick();});
  v("outputVideo").addEventListener("play",()=>stopCinemaPreview());
  for(const event of ["seeked","timeupdate","loadedmetadata"])v("cinemaPreviewVideo").addEventListener(event,cinemaSeek);
  for(const id of [...cinemaIds,"cinemaDynamic","cinemaRetention","cinemaHookText"])v(id).addEventListener("input",()=>{cinemaControls();stopCinemaPreview(true);refreshReadyButton();});

  const wizardTitles=["Timeline e cortes","Imagens e transições","Legendas","Áudio e mixagem","Revisão e renderização"];
  let wizardStep=0, savedEditorState=null, framingDraft={};
  let tagProject=null, tagLoading=false, tagRequest=0, tagChanged=false;
  function editorState(){
    if(!draft)return null;
    return JSON.stringify([draft,framingDraft,cinemaOptions(),v("backgroundPriority").value,v("framingMode").value,v("clipBackground").checked,...["captionMode","captionMusicMode","captionFont","captionSize","captionPosition","captionColor","captionWords","captionText","timelineJson","videoVolume","musicFade","musicBedMode","sceneFade","sceneZoom"].map(id=>v(id).value)]);
  }
  function canReplaceProject(){
    if(busy)return false;
    return !draft||editorState()===savedEditorState||window.confirm("Há alterações não salvas neste projeto. Deseja sair sem salvar?");
  }
  function showVideoTab(tab){
    const saved=tab==="saved";
    v("videoWorkspace").classList.toggle("hidden",saved);
    v("videoProjectList").classList.toggle("hidden",!saved);
    for(const [id,on] of [["videoCreateTab",!saved],["videoProjectsTab",saved]]){
      v(id).classList.toggle("active",on);v(id).setAttribute("aria-pressed",String(on));
    }
    if(saved){stopCinemaPreview();stopSegmentPreview();list();}
  }
  function captionSettings(){
    const integer=(id,lo,hi,fallback)=>{const x=Number(v(id).value);return Number.isInteger(x)&&x>=lo&&x<=hi?x:fallback;};
    return {mode:v("captionMode").value||"classic",music_mode:v("captionMusicMode").value||"follow",font:v("captionFont").value||"Arial",
      size:integer("captionSize",36,82,56),position:v("captionPosition").value||"bottom",
      highlight:v("captionColor").value||"#aa91ff",words_per_group:integer("captionWords",2,8,5)};
  }
  function captionControls(){
    const mode=v("captionMode").value;
    const music=v("captionMusicMode").value==="follow"?mode:v("captionMusicMode").value;
    v("captionColor").disabled=mode==="classic"&&music==="classic";
    v("captionWords").disabled=[mode,music].every(m=>m==="classic"||m==="word");
  }
  function setCaptionSettings(p){
    const c=p.caption_settings||{};
    v("captionMode").value=c.mode||"classic";v("captionMusicMode").value=c.music_mode||"follow";v("captionFont").value=c.font||"Arial";
    v("captionSize").value=c.size??56;v("captionPosition").value=c.position||"bottom";
    v("captionColor").value=c.highlight||"#aa91ff";v("captionWords").value=c.words_per_group??5;
    captionControls();
  }
  function refreshReadyButton(){
    const rendered=project?.status==="done";
    const dirty=!!draft&&editorState()!==savedEditorState;
    v("markReadyVideo").disabled=busy||!rendered||dirty||!!manualOrigins||tagLoading;
    v("markReadyHint").textContent=dirty&&rendered?"Renderize novamente para incluir as alterações da edição.":rendered?"Salve o vídeo na área de publicação, sem publicar automaticamente.":"Renderize e revise o vídeo para liberá-lo para publicação.";
  }
  function setWizardStep(step,focus=false){
    wizardStep=Math.max(0,Math.min(wizardTitles.length-1,step));
    if(wizardStep!==0)stopSegmentPreview();
    if(wizardStep!==4)stopCinemaPreview(true);
    document.querySelectorAll("[data-wizard-panel]").forEach(panel=>panel.classList.toggle("hidden",+panel.dataset.wizardPanel!==wizardStep));
    document.querySelectorAll("[data-video-step]").forEach(btn=>{
      const index=+btn.dataset.videoStep;
      btn.classList.toggle("visited",index<wizardStep);
      if(index===wizardStep)btn.setAttribute("aria-current","step");else btn.removeAttribute("aria-current");
    });
    v("wizardTitle").textContent=wizardTitles[wizardStep];
    v("wizardProgress").textContent="Etapa "+(wizardStep+1)+" de "+wizardTitles.length;
    v("wizardBack").disabled=wizardStep===0;
    v("wizardNext").classList.toggle("hidden",wizardStep===wizardTitles.length-1);
    if(draft){
      v("reviewDuration").textContent=v("totalLength").textContent;
      v("reviewSegments").textContent=draft.segments.length;
      v("reviewCaptions").textContent=v("captionText").value.split(/\r?\n/).filter(line=>line.trim()).length;
    }
    v("videoOutput").classList.toggle("hidden",wizardStep!==4||project?.status!=="done"||!!manualOrigins||sourceShiftDirty);
    if(wizardStep===4&&project)loadReadyTags();
    refreshReadyButton();
    if(focus)v("wizardTitle").focus();
  }
  function moveWizard(step){
    if(busy||active(project)||!draft)return;
    setWizardStep(step,true);
  }
  v("quizType").addEventListener("click",()=>{stopCinemaPreview();stopSegmentPreview();v("musicPreview").pause();v("narrationPreview").pause();v("outputVideo").pause();});
  v("videoCreateTab").addEventListener("click",()=>showVideoTab("create"));
  v("videoProjectsTab").addEventListener("click",()=>showVideoTab("saved"));
  v("openSavedProjects").addEventListener("click",()=>showVideoTab("saved"));
  v("wizardBack").addEventListener("click",()=>moveWizard(wizardStep-1));
  v("wizardNext").addEventListener("click",()=>moveWizard(wizardStep+1));
  document.querySelectorAll("[data-video-step]").forEach(btn=>btn.addEventListener("click",()=>moveWizard(+btn.dataset.videoStep)));
  const inputTitles=["Identificação do projeto","Roteiro","Arquivos de áudio e fundo","Revisão e montagem"];
  const inputFields=[
    ["videoTitle","videoArtist","analysisMode",...sampleFields],
    ["scriptFormat","videoScript","scriptFile"],
    ["libraryMusic","musicFile","musicLang","extraMusic","narrationChoice","narrationFile","backgroundFile"],
    ["timingMode","allowVoiceSpeed","inputFramingMode","videoConfirm"]
  ];
  let inputStep=0;
  function updateInputReview(){
    const fileNames=id=>Array.from(v(id).files,file=>file.name);
    const narrator=v("narrationChoice");
    v("inputReviewProject").textContent=[v("videoTitle").value.trim(),v("videoArtist").value.trim()].filter(Boolean).join(" — ")||"Não identificado";
    v("inputReviewScript").textContent=v("videoScript").value.trim()?"Roteiro preenchido":"Sem roteiro";
    v("inputReviewMusic").textContent=[...(selectedMedia()?[mediaName(selectedMedia())]:fileNames("musicFile")),...fileNames("extraMusic")].join(" · ")||"Não selecionada";
    v("inputReviewVoice").textContent=narrator.value?(Array.from(narrator.options).find(o=>o.value===narrator.value)?.textContent||"Narração salva"):fileNames("narrationFile").join("")||"Não selecionada";
    syncInputBackgroundPriority();
    const clips=musicFiles().some(isVideoClip)&&v("useMusicClips").checked;
    const fallback=fileNames("backgroundFile").join("")||"Fundo escuro padrão";
    v("inputReviewBackground").textContent=clips?(fileNames("backgroundFile").length&&v("inputBackgroundPriority").value==="background"?fallback+" · prioridade sobre o videoclipe":"Videoclipe sincronizado · alternativo: "+fallback):fallback;
  }
  function setInputStep(step,focus=false){
    inputStep=Math.max(0,Math.min(inputTitles.length-1,step));
    document.querySelectorAll("[data-input-panel]").forEach(panel=>panel.classList.toggle("hidden",+panel.dataset.inputPanel!==inputStep));
    document.querySelectorAll("[data-input-step]").forEach(btn=>{
      const index=+btn.dataset.inputStep;
      btn.classList.toggle("visited",index<inputStep);
      if(index===inputStep)btn.setAttribute("aria-current","step");else btn.removeAttribute("aria-current");
    });
    v("inputWizardTitle").textContent=inputTitles[inputStep];
    v("inputWizardProgress").textContent="Etapa "+(inputStep+1)+" de "+inputTitles.length;
    v("inputWizardBack").disabled=inputStep===0;
    const last=inputStep===inputTitles.length-1;
    v("inputWizardNext").classList.toggle("hidden",last);
    v("prepareVideo").classList.toggle("hidden",!last);
    if(last)updateInputReview();
    if(focus)v("inputWizardTitle").focus();
  }
  // Hidden form controls still have to be validated. Reveal the first invalid
  // step before asking the browser to focus/report the corresponding field.
  function validateInputSteps(through){
    for(let step=0;step<=through;step++){
      for(const id of inputFields[step]){
        const field=v(id);
        if(field.willValidate&&!field.checkValidity()){
          setInputStep(step);field.reportValidity();return false;
        }
      }
    }
    return true;
  }
  function moveInputStep(step){
    if(busy)return;
    error("inputWizardError","");
    if(step>inputStep&&!validateInputSteps(step-1))return;
    setInputStep(step,true);
  }
  v("inputWizardBack").addEventListener("click",()=>moveInputStep(inputStep-1));
  v("inputWizardNext").addEventListener("click",()=>moveInputStep(inputStep+1));
  document.querySelectorAll("[data-input-step]").forEach(btn=>btn.addEventListener("click",()=>moveInputStep(+btn.dataset.inputStep)));
  const active = p => ["queued","analyzing","rendering"].includes(p?.status);
  const fmt = n => Number.isFinite(n) ? Math.floor(n/60)+":"+String(Math.floor(n%60)).padStart(2,"0")+"."+String(Math.floor(n*10)%10) : "–";
  const error = (id,e) => v(id).textContent = e?.message || String(e || "");
  const path = (name, download=false) => "/api/video/projects/"+project.id+"/files/"+name+(download?"?download=true":"");
  const trackKey = track => track==="A"?"music":"music_"+track.toLowerCase();
  const tracks = p => p.music_tracks?.length?p.music_tracks:[{id:"A",name:"Música principal"}];
  function musicSummary(p){
    const list=tracks(p);
    return list.length===1?fmt(p.durations?.music):list.length+" faixas";
  }
  let mediaItems=[];
  const selectedMedia=()=>mediaItems.find(item=>item.id===v("libraryMusic").value);
  const mediaName=item=>item.title+"."+item.format;
  function musicFiles(){
    return [...(selectedMedia()?[{name:mediaName(selectedMedia())}]:Array.from(v("musicFile").files)),...Array.from(v("extraMusic").files)];
  }
  function changeMusicSource(){
    const fromLibrary=!!selectedMedia();
    v("musicUpload").classList.toggle("hidden",fromLibrary);
    v("musicFile").required=!fromLibrary;
    updateTrackList();
  }
  async function loadMedia(preferred){
    try{
      const items=await api("media/jobs");
      mediaItems=items.filter(item=>item.status==="done");
      const select=v("libraryMusic"), prev=preferred||select.value;
      select.replaceChildren(new Option("Enviar arquivo do computador",""),...mediaItems.map(item=>new Option(mediaName(item),item.id)));
      if(mediaItems.some(item=>item.id===prev))select.value=prev;
      changeMusicSource();
      if(inputStep===3)updateInputReview();
      return !!selectedMedia();
    }catch(e){error("inputWizardError",e);return false;}
  }
  v("libraryMusic").addEventListener("change",changeMusicSource);
  const isStill=name=>/\.(png|jpe?g|webp)$/i.test(name||"");
  function syncInputBackgroundPriority(){
    const still=isStill(v("backgroundFile").files[0]?.name);
    const select=v("inputBackgroundPriority");
    if(still)select.value="background";
    select.disabled=still;
  }
  v("backgroundFile").addEventListener("change",syncInputBackgroundPriority);
  const isVideoClip=file=>/\.(mp4|mov|webm|mkv|m4v)$/i.test(file.name);
  function updateTrackList(){
    const main=selectedMedia()?[{name:mediaName(selectedMedia())}]:Array.from(v("musicFile").files);
    const files=[...main.map(file=>({id:"A",file})),...Array.from(v("extraMusic").files,(file,i)=>({id:["B","C","D"][i]||"?",file}))];
    v("useMusicClipsRow").classList.toggle("hidden",!files.some(({file})=>isVideoClip(file)));
    v("musicTrackList").textContent=files.length?files.map(({id,file})=>id+" · "+file.name).join(" / ")+(v("extraMusic").files.length>3?" — máximo de quatro músicas.":""):"Envie até quatro músicas. Para comparações, use o roteiro detalhado e indique Música A, B, C ou D em cada trecho. Os idiomas das faixas adicionais são detectados automaticamente.";
    v("extraMusic").setCustomValidity(sampleMode&&v("extraMusic").files.length!==1?"Envie exatamente a faixa B.":v("extraMusic").files.length>3?"Envie até três músicas adicionais.":"");
  }
  function selectTrack(p, selectId, playerId, selected){
    const dropdown=v(selectId), player=v(playerId);
    const list=tracks(p);
    if(dropdown.dataset.project!==p.id){
      dropdown.replaceChildren(...list.map(t=>new Option(t.id+" · "+t.name+" ("+fmt(p.durations?.[trackKey(t.id)])+")",t.id)));
      dropdown.dataset.project=p.id;
    }
    if(selected)dropdown.value=selected;
    const src=path(trackKey(dropdown.value||"A")+".wav");
    if(player.getAttribute("src")!==src)player.src=src;
  }
  // Timeline clicks audition a source cut, not the entire remaining file.
  function stopSegmentPreview(){
    clearTimeout(segmentPreviewTimer);segmentPreviewTimer=null;
    const previous=segmentPreview;segmentPreview=null;
    if(previous)previous.player.pause();
  }
  function checkSegmentPreview(player){
    const preview=segmentPreview;
    if(!preview||preview.player!==player||preview.pending)return;
    clearTimeout(segmentPreviewTimer);segmentPreviewTimer=null;
    if(player.currentTime>=preview.end){
      stopSegmentPreview();
      player.currentTime=preview.end;
      return;
    }
    if(!player.paused){
      const remaining=(preview.end-player.currentTime)*1000/(player.playbackRate||1);
      segmentPreviewTimer=setTimeout(()=>checkSegmentPreview(player),Math.max(1,Math.min(40,remaining)));
    }
  }
  function startSegmentPreview(player){
    const preview=segmentPreview;
    if(!preview||preview.player!==player||!preview.pending||player.readyState<1)return;
    preview.pending=false;
    if(Number.isFinite(player.duration))preview.end=Math.min(preview.end,player.duration);
    if(preview.end<=preview.start){stopSegmentPreview();return;}
    try{
      player.currentTime=preview.start;
      player.play().then(()=>{if(segmentPreview===preview)checkSegmentPreview(player);})
        .catch(()=>{if(segmentPreview===preview)stopSegmentPreview();});
      checkSegmentPreview(player);
    }catch(_){stopSegmentPreview();}
  }
  function previewCut(player,start,end){
    stopCinemaPreview();
    if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start)return;
    segmentPreview={player,start:Math.max(0,start),end,pending:true};
    startSegmentPreview(player);
  }
  for(const id of ["musicPreview","narrationPreview"]){
    const player=v(id);
    player.addEventListener("loadedmetadata",()=>startSegmentPreview(player));
    for(const event of ["timeupdate","playing","play","pause","ratechange"])player.addEventListener(event,()=>checkSegmentPreview(player));
    for(const event of ["ended","error"])player.addEventListener(event,()=>{if(segmentPreview?.player===player)stopSegmentPreview();});
  }
  v("musicFile").addEventListener("change",updateTrackList);
  v("extraMusic").addEventListener("change",updateTrackList);
  v("musicPreviewTrack").addEventListener("change",()=>{stopSegmentPreview();if(project)selectTrack(project,"musicPreviewTrack","musicPreview");});
  v("pendingMusicTrack").addEventListener("change",()=>{if(project)selectTrack(project,"pendingMusicTrack","pendingMusic");});
  function changeMode(){
    const auto = v("analysisMode").value==="auto";
    const paid=auto||v("inputFramingMode").value==="smart";
    v("videoConfirmRow").classList.toggle("hidden",!paid);
    v("timingSettings").classList.toggle("hidden",!auto);
    v("speedRow").classList.toggle("hidden",v("timingMode").value!=="fixed");
    const detailed = v("scriptFormat").value==="detailed";
    v("scriptFormat").disabled=sampleMode||!auto;
    v("detailedScriptGuide").classList.toggle("hidden",!auto||!detailed);
    v("scriptFormatHint").textContent=detailed?"Cole o documento completo. Para iniciar pelo refrão, use M01 — SOMENTE MÚSICA A com FUNÇÃO: GANCHO MUSICAL, seguido de N01. PERFIL: ALTA RETENÇÃO e GANCHO VISUAL ativam a abertura HTML. Envie o videoclipe para a abertura sincronizada. Não precisa preparar as linhas de legenda. Para travar horários finais, use a seção [TIMELINE FINAL].":"Inclua os horários acumulados do vídeo (ex.: 0 | 4 | frase; 4 | 8 | [MÚSICA] letra). Pausas entre falas ficam no mesmo trecho. Também aceita blocos N01/M01.";
    v("videoScript").placeholder=detailed?"Cole o roteiro de direção completo, incluindo falas, letras, tempo de origem, duração planejada, volumes e observações visuais.":"Cole a lista de legendas ou os blocos do vídeo com seus timestamps acumulados.";
    v("videoConfirm").required=paid;v("videoScript").required=auto;
    v("prepareVideo").textContent=auto?"Gerar timeline automática":"Preparar edição manual";
  }
  function changeNarration(){
    const useHistory = !!v("narrationChoice").value;
    v("narrationUpload").classList.toggle("hidden",useHistory);
    v("narrationFile").required=!useHistory;
  }
  async function configuration(){
    try{
      const s=await api("video/status");
      v("videoStatus").replaceChildren();
      for(const [label,ok] of [["GPT "+s.model,s.configured],["Whisper local",s.whisper],["FFmpeg",s.ffmpeg]]){
        v("videoStatus").append(el("span","pill "+(ok?"done":"error"),label+" · "+(ok?"Disponível":"Não configurado")));
      }
      v("openAIConnection").textContent=(s.configured?"Chave configurada":"Chave ausente")+" · Whisper "+(s.whisper?"instalado":"não instalado")+" · FFmpeg "+(s.ffmpeg?"disponível":"indisponível");
    }catch(e){v("videoStatus").textContent=e.message;}
  }
  async function loadNarrations(preferred){
    try{
      const items=await api("jobs");
      const select=v("narrationChoice"), prev=preferred||select.value;
      select.replaceChildren(new Option("Enviar arquivo pronto",""));
      for(const item of items.filter(j=>j.status==="done")) select.append(new Option(item.title+" · "+(item.voice_name||"HeyGen"),item.id));
      if([...select.options].some(o=>o.value===prev)) select.value=prev;
      changeNarration();
    }catch(e){error("videoFormError",e);}
  }
  async function list(){
    try{
      const all=await api("video/projects"),items=all.filter(p=>sampleMode?p.video_type==="sample":p.video_type!=="sample"), root=v("projectList");root.replaceChildren();
      root.classList.toggle("empty-small",!items.length);
      if(!items.length){root.textContent="Nenhum vídeo ainda.";return;}
      const labels={queued:"Na fila",analyzing:"Analisando",ready:"Em edição",rendering:"Renderizando",done:"Concluído",error:"Revisar"};
      for(const p of items){
        const btn=el("button","project-open");btn.type="button";
        const text=el("div");text.append(el("strong","",p.title),el("p","hint",p.artist));
        btn.append(text,el("span","pill "+p.status,labels[p.status]||p.status));btn.addEventListener("click",()=>{
          if(project?.id===p.id){showVideoTab("create");return;}
          if(!canReplaceProject())return;
          showVideoTab("create");open(p.id);
        });root.append(btn);
      }
    }catch(e){error("videoFormError",e);}
  }
  function stopPolling(){clearTimeout(timer);timer=null;}
  function schedule(id,delay=1400){stopPolling();timer=setTimeout(()=>open(id,true),delay);}
  async function open(id,poll=false){
    if(!poll){stopCinemaPreview(true);stopSegmentPreview();stopPolling();requestedId=id;pollFailures=0;localStorage.setItem("studioVideoProject",id);}
    if(requestedId!==id)return;
    if(opening){schedule(id,200);return;}
    opening=true;
    try{
      const p=await api("video/projects/"+id);
      if(requestedId!==id)return;
      if(pollFailures>0)error("videoFormError","");
      pollFailures=0;
      const changedProject=project?.id!==id;
      if(changedProject&&!poll){
        sampleMode=p.video_type==="sample";sampleControls();
        // Keep the type badge aligned with saved projects reopened from storage.
        if(!v("quizType").classList.contains("active"))for(const [id,on] of [["meaningType",!sampleMode],["sampleType",sampleMode]]){v(id).classList.toggle("active",on);v(id).setAttribute("aria-pressed",String(on));}
      }
      const newDraft=changedProject||active(project)&&!active(p)||!draft;
      if(changedProject)wizardStep=p.status==="done"||p.status==="rendering"?4:0;
      if(p.pending_assembly)wizardStep=0;
      project=p;
      localStorage.setItem("studioVideoProject",id);
      if(p.pending_assembly)draft=null;
      else if(newDraft){draft=p.timeline?structuredClone(p.timeline):null;selectedIndex=null;selectedTail=false;manualOrigins=null;sourceShiftDirty=false;editHistory=[];error("segmentError","");}
      v("videoEmpty").classList.add("hidden");v("videoWork").classList.remove("hidden");v("workTitle").textContent=p.title+" — "+p.artist;
      v("workStatus").textContent=p.message;
      const htmlProgress=/HTML cinematográfico: (\d+)\/(\d+) quadros/.exec(p.message||"");
      v("cinemaRenderProgress").classList.toggle("hidden",!htmlProgress||p.status!=="rendering");
      if(htmlProgress){v("cinemaRenderProgress").max=+htmlProgress[2];v("cinemaRenderProgress").value=+htmlProgress[1];}
      v("captionAlignmentWarning").textContent=p.caption_alignment_warning||"";
      v("captionAlignmentWarning").classList.toggle("hidden",!p.caption_alignment_warning);
      v("timingStatus").textContent=p.timing_mode==="fixed"?(p.planned_slots?.length?"Timing fixo · "+p.planned_slots.length+" janelas do roteiro · "+fmt(p.planned_slots[p.planned_slots.length-1].end):"Timing fixo · horários interpretados pelo GPT (revise a EDL)"):"Timing adaptável";
      if(p.manual_timing_override)v("timingStatus").textContent="Timing editado manualmente";
      if(p.keep_narration_windows)v("timingStatus").textContent+=" · música por tag";
      v("captionScheduleUpdate").classList.toggle("hidden",!p.caption_schedule_update_available);
      v("videoTokens").textContent=p.usage?"Uso GPT: "+(p.usage.input_tokens||0).toLocaleString("pt-BR")+" tokens de entrada · "+(p.usage.output_tokens||0).toLocaleString("pt-BR")+" de saída.":"";
      v("rejectedEdl").classList.toggle("hidden",!p.edl_candidate);
      v("videoActivity").classList.toggle("hidden",!active(p));
      v("videoFailureActions").classList.toggle("hidden",p.status!=="error");
      v("retryPreparation").classList.toggle("hidden",p.failure_phase==="render");
      v("freshPlan").classList.toggle("hidden",!(p.automatic&&p.status==="error"&&p.edl_candidate&&!p.retry_needs_confirmation&&p.failure_phase!=="render"));
      v("retryPreparation").textContent=p.retry_needs_confirmation?"Retomar preparação":p.edl_candidate?"Revalidar plano salvo (sem API)":"Retomar preparação";
      v("downloadDiagnostic").classList.toggle("hidden",!p.diagnostic);
      if(p.diagnostic)v("downloadDiagnostic").href=path("diagnostico.txt",true);
      v("plannedPreview").classList.toggle("hidden",!p.pending_assembly);
      if(p.pending_assembly)drawPlanned(p);
      v("videoEdit").classList.toggle("hidden",!draft||active(p)||p.pending_assembly);

      if(draft&&!active(p)){
        if(newDraft){
          error("sceneError","");
          v("musicLength").textContent=musicSummary(p);v("narrationLength").textContent=fmt(p.durations.narration);
          selectTrack(p,"musicPreviewTrack","musicPreview");v("narrationPreview").src=path("narration.wav");
          v("videoVolume").value=p.music_volume*100;volumeLabel();
          v("musicFade").value=p.music_fade_seconds??0.5;fadeLabel();
          v("musicBedMode").value=p.music_bed_mode??"continuous";musicBedHint();
          v("clipBackgroundRow").classList.toggle("hidden",!tracks(p).some(t=>t.clip));v("clipBackground").checked=!!p.use_music_clips;
          v("backgroundPriority").value=p.background_priority||"clip";
          v("sceneFade").value=p.scene_fade_seconds??.6;v("sceneZoom").value=p.scene_zoom_percent??3;sceneLabels();
          framingDraft=structuredClone(p.scene_framing||{});v("framingMode").value=p.framing_mode||"center";
          setCaptionSettings(p);setCinemaSettings(p);drawEditor();savedEditorState=editorState();
        }else drawScenes();
      }
      if(p.status==="done"){
        v("outputVideo").src=path("video.mp4")+"?v="+Date.now();
        v("downloadVideo").href=path("video.mp4",true);v("downloadSrt").href=path("legendas.srt",true);
      }
      setWizardStep(wizardStep);
      if(!poll||!active(p)) list();
      if(active(p))schedule(id);else stopPolling();
    }catch(e){
      if(requestedId!==id)return;
      const transient=e.status===undefined||[500,502,503,504].includes(e.status);
      if(transient&&pollFailures<12){
        pollFailures++;
        error("videoFormError","Falha temporária ao consultar o progresso. Reconectando automaticamente… ("+pollFailures+"/12). Nenhum novo trabalho será solicitado.");
        schedule(id,Math.min(1000*2**Math.min(pollFailures-1,4),10000));
      }else{
        error("videoFormError",e.message+" Abra novamente o projeto salvo para consultar o andamento; não é necessário gerar a timeline outra vez.");
        stopPolling();
      }
    }
    finally{opening=false;}
  }
  function drawPlanned(p){
    const slots=p.schedule_preview||[],total=slots.at(-1)?.end;
    v("plannedMusicLength").textContent=musicSummary(p);
    v("plannedVoiceLength").textContent=fmt(p.durations?.narration);
    v("plannedLength").textContent=fmt(total);
    v("plannedStatus").textContent=slots.length?"Timing do roteiro · "+slots.length+" intervalos · "+fmt(total):"Aguardando interpretação do roteiro";
    const track=v("plannedTrack");track.replaceChildren();
    track.classList.toggle("hidden",!slots.length);v("plannedKey").classList.toggle("hidden",!slots.length);
    for(const slot of slots){
      const name=slot.type==="music"?"Música"+(slot.music_track?" "+slot.music_track:""):"Narração", range=fmt(slot.start)+"–"+fmt(slot.end);
      const block=el("div",slot.type,(slot.music_track?slot.music_track+" · ":"")+range);block.style.flex=(slot.end-slot.start)+" 1 0";block.title=name+" · "+range;block.setAttribute("aria-label",block.title);track.append(block);
    }
    v("plannedNotice").textContent=p.schedule_error||"Prévia dos horários do roteiro. Os cortes de origem e as legendas ainda precisam ser sincronizados. A renderização será liberada após a validação.";
    const canListen=!!p.durations?.music&&!!p.durations?.narration&&!active(p);
    v("checkPreparedAudio").classList.toggle("hidden",!canListen);
    if(canListen){
      selectTrack(p,"pendingMusicTrack","pendingMusic");
      for(const [id,name] of [["pendingVoice","narration.wav"]]){
        const url=path(name);if(v(id).getAttribute("src")!==url)v(id).src=url;
      }
      v("pendingTranscript").classList.toggle("hidden",!p.has_transcription);
      if(p.has_transcription)v("pendingTranscript").href=path("transcription.json",true);
    }
    const canRetake=p.status==="error"&&p.automatic;
    v("retryScriptBox").classList.toggle("hidden",!canRetake);
    if(canRetake&&v("retryScript").dataset.project!==p.id){
      v("retryScript").value=p.script||"";v("retryScriptFormat").value=p.script_format||"timestamped";v("retryScript").dataset.project=p.id;
    }
    if(!canRetake)v("retryScript").dataset.project="";
    const canRepair=p.status==="error"&&!!p.edl_candidate;
    v("candidateRepair").classList.toggle("hidden",!canRepair);
    if(canRepair && v("candidateJson").dataset.project!==p.id){
      v("candidateJson").value=JSON.stringify(p.edl_candidate,null,2);v("candidateJson").dataset.project=p.id;
    }
    if(!canRepair){v("candidateJson").dataset.project="";error("candidateError","");}
  }
  v("saveCandidate").addEventListener("click",async()=>{
    if(busy||!project?.pending_assembly)return;
    busy=true;v("saveCandidate").disabled=true;error("candidateError","");
    try{
      const timeline=JSON.parse(v("candidateJson").value);
      const p=await api("video/projects/"+project.id+"/timeline",{method:"POST",body:JSON.stringify({revision:project.revision??0,timeline,music_volume:project.music_volume??.025,music_fade_seconds:project.music_fade_seconds??.5})});
      draft=null;await open(p.id);
    }catch(e){error("candidateError",e);}
    finally{busy=false;v("saveCandidate").disabled=false;}
  });
  function sync(){
    if(!draft)return;
    v("timelineJson").value=JSON.stringify(draft,null,2);
    v("timelineNotes").textContent=draft.notes || "Revise as legendas e os cortes.";
    const bounds=captions.ranges(draft),total=bounds[bounds.length-1].end;
    v("totalLength").textContent=fmt(total);const visual=v("timelineVisual");visual.replaceChildren();
    const addBlock=(type,start,end,source,track="A",index=0,tail=false)=>{
      if(end-start<.002)return;
      const btn=el("button",type,(type==="music"&&tracks(project).length>1?track+" · ":"")+fmt(start)+"–"+fmt(end));btn.type="button";
      btn.classList.toggle("selected",selectedIndex===index&&selectedTail===tail);
      btn.setAttribute("aria-pressed",String(selectedIndex===index&&selectedTail===tail));
      btn.style.flex=(end-start)+" 1 0";
      btn.title=(type==="music"?"Música "+track:"Narração")+" · vídeo "+fmt(start)+"–"+fmt(end)+(source===null?" · fundo automático calculado na renderização":" · origem "+fmt(source));
      btn.addEventListener("click",()=>{
        selectedIndex=index;selectedTail=tail;error("segmentError","");showSegmentEditor(true);sync();
        stopSegmentPreview();
        v("musicPreview").pause();v("narrationPreview").pause();
        if(source===null)return;
        const player=v(type==="music"?"musicPreview":"narrationPreview");
        if(type==="music")selectTrack(project,"musicPreviewTrack","musicPreview",track);
        const sourceEnd=tail?source+(end-start):draft.segments[index].end;
        previewCut(player,source,sourceEnd);
      });visual.append(btn);
    };
    draft.segments.forEach((s,i)=>{
      const range=bounds[i];
      if(!project.keep_narration_windows&&s.type==="narration"&&range.voiceEnd<range.end-.002){
        addBlock("narration",range.start,range.voiceEnd,s.start,s.music_track||"A",i);
        const musicStart=(s.music_start+range.voiceEnd-range.start)%project.durations[trackKey(s.music_track||"A")];
        addBlock("music",range.voiceEnd,range.end,v("musicBedMode").value==="continuous"?null:musicStart,s.music_track||"A",i,true);
      }else addBlock(s.type,range.start,range.end,s.start,s.music_track||"A",i);
    });
    showSegmentEditor();drawScenes();refreshReadyButton();
  }
  function showSegmentEditor(reset=false){
    const selected=selectedIndex!=null&&draft?.segments?.[selectedIndex];
    v("segmentEditor").classList.toggle("hidden",!selected);
    v("manualEditNotice").classList.toggle("hidden",!manualOrigins&&!sourceShiftDirty);
    v("manualEditHint").textContent=sourceShiftDirty?"O início do áudio mudou, mas os horários do vídeo foram preservados. Salve e revise as legendas.":"Os horários seguintes serão ajustados. Ao salvar, os horários originais do roteiro deixam de ser obrigatórios e as imagens dos trechos mantidos são reposicionadas.";
    v("undoSegmentEdit").disabled=!editHistory.length;
    if(!selected)return;
    const r=captions.ranges(draft)[selectedIndex], s=draft.segments[selectedIndex], duration=r.end-r.start;
    v("selectedSegment").textContent=(s.type==="music"?(selectedIndex===0&&project.video_type!=="sample"&&/^FUNÇÃO:\s*GANCHO MUSICAL\s*$/mi.test(project.script||"")?"Gancho musical ":"Música ")+(s.music_track||"A"):"Narração")+" · trecho "+(selectedIndex+1)+" · "+fmt(r.start)+"–"+fmt(r.end);
    v("segmentBounds").textContent="Duração: "+Number(duration.toFixed(3))+" s"+(selectedTail?" · selecionou o preenchimento musical ao fim da fala. Remover exclui somente esse preenchimento.":"");
    v("removeSegment").textContent=selectedTail?"Remover preenchimento":"Remover trecho";
    v("removeSegment").disabled=!selectedTail&&draft.segments.length===1;
    const sourceEdit=!selectedTail;
    v("sampleSourceEdit").classList.toggle("hidden",!sourceEdit);
    if(sourceEdit&&reset){
      v("sampleSourceStart").value=s.start;
      v("sampleSourceStart").max=Math.max(0,Number((sourceLength(s)-(s.end-s.start)).toFixed(6)));
      updateSourceBounds();
    }
    v("segmentFrom").max=duration;v("segmentTo").max=duration;
    if(reset){v("segmentFrom").value="0";v("segmentTo").value=Number(duration.toFixed(6));}
  }
  function sourceLength(seg){
    return project.durations[seg.type==="music"?trackKey(seg.music_track||"A"):"narration"];
  }
  function updateSourceBounds(){
    const seg=draft?.segments?.[selectedIndex];
    if(!seg||selectedTail)return;
    const input=v("sampleSourceStart"),from=Number(input.value),duration=seg.end-seg.start;
    const valid=input.value!==""&&Number.isFinite(from)&&from>=0&&from+duration<=sourceLength(seg)+.000001;
    v("sourceCutBounds").textContent=(seg.type==="music"?"Faixa "+(seg.music_track||"A"):"Narração")+" · "+(valid?from.toFixed(3)+"–"+(from+duration).toFixed(3)+" s":"Informe um início entre 0 e "+input.max+" s")+" · duração "+duration.toFixed(3)+" s";
    v("sampleListenCut").disabled=!valid;v("sampleMoveCut").disabled=!valid;
  }
  function sampleShift(apply){
    if(busy||active(project)||!draft||selectedIndex==null||selectedTail)return;
    try{
      const seg=draft.segments[selectedIndex],raw=v("sampleSourceStart").value,from=raw===""?NaN:Number(raw),track=seg.music_track||"A";
      let next=captions.shiftSource(draft,selectedIndex,from,sourceLength(seg));
      if(apply&&Math.abs(from-seg.start)>.000001){
        if(manualOrigins)throw Error("Salve os cortes manuais antes de alterar a origem.");
        if(!sourceShiftDirty&&sourceSignature(draft)!==sourceSignature(project.timeline))
          throw Error("Salve as alterações do JSON avançado antes de ajustar a origem.");
        applyCaptions();
        next=captions.shiftSource(draft,selectedIndex,from,sourceLength(seg));
        editHistory.push({draft:structuredClone(draft),origins:null,index:selectedIndex,tail:false,sourceShift:sourceShiftDirty});
        draft=next;sourceShiftDirty=true;
        v("videoOutput").classList.add("hidden");
        drawEditor();showSegmentEditor(true);
      }
      stopSegmentPreview();v("musicPreview").pause();v("narrationPreview").pause();
      if(seg.type==="music")selectTrack(project,"musicPreviewTrack","musicPreview",track);
      const cut=next.segments[selectedIndex];
      previewCut(v(seg.type==="music"?"musicPreview":"narrationPreview"),cut.start,cut.end);
      error("segmentError","");
    }catch(e){error("segmentError",e);}
  }
  v("sampleSourceStart").addEventListener("input",updateSourceBounds);
  document.querySelectorAll("[data-source-nudge]").forEach(btn=>btn.addEventListener("click",()=>{
    const input=v("sampleSourceStart"),seg=draft?.segments?.[selectedIndex];
    if(!seg||selectedTail)return;
    const current=input.value!==""&&Number.isFinite(Number(input.value))?Number(input.value):seg.start;
    input.value=String(Number(Math.max(0,Math.min(Number(input.max),current+Number(btn.dataset.sourceNudge))).toFixed(6)));
    updateSourceBounds();
  }));
  v("sampleListenCut").addEventListener("click",()=>sampleShift(false));
  v("sampleMoveCut").addEventListener("click",()=>sampleShift(true));
  function sourceSignature(timeline){
    return JSON.stringify(timeline.segments.map(s=>[s.type,s.music_track||"A",s.start,s.end,s.output_start,s.output_end]));
  }
  function editSelected(remove){
    if(busy||active(project)||selectedIndex==null||!draft)return;
    error("segmentError","");
    try{
      if(sourceShiftDirty)throw Error("Salve o ajuste de origem antes de cortar ou remover trechos.");
      applyCaptions();
      if(!manualOrigins&&sourceSignature(draft)!==sourceSignature(project.timeline))
        throw Error("Salve as alterações do JSON avançado antes de usar o corte visual.");
      const bounds=captions.ranges(draft), range=bounds[selectedIndex];
      const duration=range.end-range.start;
      if(!remove&&(!v("segmentFrom").value||!v("segmentTo").value))throw Error("Informe os dois limites do corte.");
      let options=remove?{remove:true}:{from:+v("segmentFrom").value,to:+v("segmentTo").value};
      if(remove&&selectedTail)options={from:0,to:range.voiceEnd-range.start};
      if(!options.remove&&Math.abs(options.from)<.000001&&Math.abs(options.to-duration)<.000001)return;
      if(remove&&!window.confirm(selectedTail?"Remover apenas o preenchimento musical ao fim da fala?":"Remover o trecho selecionado e deslocar os seguintes? Você poderá desfazer antes de salvar."))return;
      const lengths=Object.fromEntries(tracks(project).map(t=>[t.id,project.durations[trackKey(t.id)]]));
      const result=captions.editSegment(draft,selectedIndex,options,lengths);
      editHistory.push({draft:structuredClone(draft),origins:manualOrigins?[...manualOrigins]:null,index:selectedIndex,tail:selectedTail});
      if(!manualOrigins)manualOrigins=draft.segments.map((_,i)=>i);
      if(options.remove)manualOrigins.splice(selectedIndex,1);
      draft=result.timeline;
      selectedIndex=Math.min(selectedIndex,draft.segments.length-1);selectedTail=false;
      v("videoOutput").classList.add("hidden");
      drawEditor();showSegmentEditor(true);
      if(result.partialCaptions)error("segmentError","O corte atravessou "+result.partialCaptions+" legenda(s). Os horários foram ajustados; confira as palavras nas extremidades.");
    }catch(e){error("segmentError",e);}
  }
  v("trimSegment").addEventListener("click",()=>editSelected(false));
  v("removeSegment").addEventListener("click",()=>editSelected(true));
  v("closeSegmentEditor").addEventListener("click",()=>{selectedIndex=null;selectedTail=false;sync();});
  v("undoSegmentEdit").addEventListener("click",()=>{
    if(busy||!editHistory.length)return;
    const previous=editHistory.pop();
    draft=previous.draft;manualOrigins=previous.origins;sourceShiftDirty=!!previous.sourceShift;selectedIndex=previous.index;selectedTail=previous.tail;
    stopSegmentPreview();drawEditor();showSegmentEditor(true);error("segmentError","");
    setWizardStep(wizardStep);
  });
  function sceneLabels(){
    v("sceneFadeLabel").textContent=Number(v("sceneFade").value).toLocaleString("pt-BR",{maximumFractionDigits:1})+" s";
    v("sceneZoomLabel").textContent=Number(v("sceneZoom").value).toLocaleString("pt-BR",{maximumFractionDigits:1})+"%";
  }
  for(const id of ["sceneFade","sceneZoom"])v(id).addEventListener("input",sceneLabels);
  function draftSceneChanged(){
    try{return JSON.stringify(captions.ranges(draft))!==JSON.stringify(captions.ranges(project.timeline));}
    catch(_){return true;}
  }
  function setSceneControls(disabled){
    v("sceneImages").querySelectorAll("button").forEach(btn=>btn.disabled=disabled);
  }
  async function changeScene(key,file){
    if(busy||active(project)||draftSceneChanged())return;
    const id=project.id;
    busy=true;setSceneControls(true);error("sceneError","");
    try{
      let next;
      if(file){
        if(file.size>20*1024*1024)throw Error("A imagem excede 20 MB.");
        const form=new FormData();form.append("scene_key",key);form.append("image",file);
        next=await api("video/projects/"+id+"/scene-images",{method:"POST",body:form});
      }else next=await api("video/projects/"+id+"/scene-images/"+encodeURIComponent(key),{method:"DELETE"});
      if(project?.id!==id||requestedId!==id)return;
      project=next;
      v("videoOutput").classList.add("hidden");v("workStatus").textContent=next.message;
      list();
    }catch(e){if(project?.id===id)error("sceneError",e);}
    finally{busy=false;if(project?.id===id){drawScenes();refreshReadyButton();}}
  }
  v("clipBackground").addEventListener("change",()=>{if(draft)drawScenes();});
  v("backgroundPriority").addEventListener("change",()=>{if(draft)drawScenes();refreshReadyButton();});
  v("framingMode").addEventListener("change",()=>{drawScenes();refreshReadyButton();});
  v("inputFramingMode").addEventListener("change",changeMode);
  v("analyzeFraming").addEventListener("click",async()=>{
    if(busy||active(project)||!draft)return;
    if(editorState()!==savedEditorState){error("sceneError","Salve a edição antes da análise visual.");return;}
    if(!window.confirm("Enviar até 48 quadros reduzidos à OpenAI para sugerir enquadramentos? Pode consumir créditos e substituir sugestões dos trechos analisados."))return;
    busy=true;v("analyzeFraming").disabled=true;
    try{const p=await api("video/projects/"+project.id+"/framing/analyze",{method:"POST",body:JSON.stringify({confirm_usage:true})});project=p;await open(p.id);}
    catch(e){error("sceneError",e);}finally{busy=false;v("analyzeFraming").disabled=false;}
  });
  function framingControls(scene,dirty){
    const panel=el("div","scene-framing"),current={x_start:.5,y_start:.5,x_end:.5,y_end:.5,...framingDraft[scene.key]};
    const preview=el("img","framing-preview hidden");preview.alt="Prévia local do recorte 9:16";preview.loading="lazy";
    const sliders={};
    const store=()=>{framingDraft[scene.key]={...current};refreshReadyButton();};
    const makeSlider=(key,label)=>{
      const wrap=el("label","framing-slider",label),input=el("input"),value=el("span","hint",Math.round(current[key]*100)+"%");
      input.type="range";input.min="0";input.max="100";input.step="1";input.value=Math.round(current[key]*100);input.disabled=dirty;
      input.addEventListener("input",()=>{current[key]=Number(input.value)/100;value.textContent=input.value+"%";store();});
      sliders[key]={input,value};wrap.append(input,value);panel.append(wrap);
    };
    const presets=el("div","item-actions");
    for(const [label,x] of [["Esquerda",0],["Centro",.5],["Direita",1]]){
      const button=el("button","secondary",label);button.type="button";button.disabled=dirty;
      button.addEventListener("click",()=>{Object.assign(current,{x_start:x,x_end:x,y_start:.5,y_end:.5});for(const [k,s] of Object.entries(sliders)){s.input.value=Math.round(current[k]*100);s.value.textContent=s.input.value+"%";}store();});
      presets.append(button);
    }
    panel.append(presets);
    for(const [key,label] of [["x_start","Início · horizontal"],["y_start","Início · vertical"],["x_end","Fim · horizontal"],["y_end","Fim · vertical"]])makeSlider(key,label);
    const buttons=el("div","item-actions");
    for(const [label,end] of [["Prévia início",false],["Prévia fim",true]]){
      const button=el("button","secondary",label);button.type="button";button.disabled=dirty;
      button.addEventListener("click",()=>{
        const suffix=end?"end":"start";
        preview.classList.remove("hidden");
        preview.src="/api/video/projects/"+project.id+"/framing/preview?scene_key="+encodeURIComponent(scene.key)+"&x="+current["x_"+suffix]+"&y="+current["y_"+suffix]+"&end="+end+"&v="+Date.now();
      });
      buttons.append(button);
    }
    preview.addEventListener("error",()=>{preview.classList.add("hidden");error("sceneError","Não foi possível carregar o quadro. Salve as alterações e confira o vídeo de origem.");});
    panel.append(buttons,preview);
    return panel;
  }
  function drawScenes(){
    const root=v("sceneImages");root.replaceChildren();
    const still=isStill(project?.background);
    v("backgroundPriority").disabled=still;
    if(still)v("backgroundPriority").value="background";
    v("backgroundPriorityHint").textContent=still?"A imagem geral tem prioridade sobre todos os videoclipes. Uma imagem individual substitui apenas seu trecho.":"O videoclipe só é utilizado se estiver habilitado e disponível na faixa.";
    const scenes=project?.visual_scenes||[],images=project?.scene_images||{};
    const dirty=draftSceneChanged(), orphan=Object.keys(images).filter(k=>!scenes.some(s=>s.key===k)).length;
    v("sceneImageCount").textContent=scenes.filter(s=>images[s.key]).length+" / "+scenes.length+" imagens";
    v("sceneNotice").classList.toggle("hidden",!dirty&&!orphan);
    v("sceneNotice").textContent=dirty?"Os horários foram alterados. Salve a edição para atualizar os trechos antes de escolher as imagens.":orphan?"Algumas imagens pertencem a horários anteriores. Elas não serão usadas nesses novos cortes; selecione os fundos novamente.":"";
    for(const [i,scene] of scenes.entries()){
      const name=images[scene.key],row=el("div","scene-image");
      const clip=v("clipBackground").checked&&!(project.background&&v("backgroundPriority").value==="background")&&tracks(project).some(t=>t.id===scene.music_track&&t.clip);
      const generalImage=still?project.background:null;
      const image=name||generalImage;
      const sourceLabel=name?"Imagem escolhida":clip?"Videoclipe sincronizado":generalImage?"Imagem geral":project.background?"Vídeo de fundo":"Fundo escuro";
      const thumb=image?el("img","scene-thumb"):el("div","scene-thumb",sourceLabel);
      if(image){thumb.src=path(image);thumb.alt=sourceLabel+" do trecho "+(i+1);thumb.loading="lazy";}
      const info=el("div","scene-info");
      const kind=el("span","scene-kind "+scene.type,scene.type==="music"?"Música"+(tracks(project).length>1?" "+(scene.music_track||"A"):""):"Narração");
      info.append(kind,el("strong","",fmt(scene.start)+" – "+fmt(scene.end)),el("p","hint",sourceLabel));
      const actions=el("div","scene-actions"),choose=el("button","secondary",name?"Trocar imagem":"Escolher imagem");
      choose.type="button";choose.disabled=dirty;
      const input=el("input");input.type="file";input.accept=".png,.jpg,.jpeg,.webp";input.className="hidden";
      choose.addEventListener("click",()=>{if(!busy)input.click();});
      input.addEventListener("change",()=>{const f=input.files[0];if(f)changeScene(scene.key,f);input.value="";});
      actions.append(choose,input);
      if(name){const remove=el("button","secondary","Remover");remove.type="button";remove.disabled=dirty;remove.addEventListener("click",()=>changeScene(scene.key,null));actions.append(remove);}
      info.append(actions);
      if(!name&&(clip||(!generalImage&&String(project.background||"").match(/\.(mp4|mov|webm|mkv|m4v)$/i)))&&v("framingMode").value!=="center")info.append(framingControls(scene,dirty));
      row.append(thumb,info);root.append(row);
    }
  }
  function drawEditor(){
    const flat=captions.flatten(draft);
    v("captionText").value=captions.format(flat.captions);
    countCaptions();
    sync();
  }
  function countCaptions(){
    const count=v("captionText").value.split(/\r?\n/).filter(x=>x.trim()).length;
    v("captionCount").textContent=count+" legenda"+(count===1?"":"s");
  }
  function applyCaptions(){
    draft=captions.apply(draft,v("captionText").value);
    sync();
    return captions.flatten(draft);
  }
  function downloadText(filename,text,media){
    const url=URL.createObjectURL(new Blob([text],{type:media}));
    const a=el("a");a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  v("captionText").addEventListener("input",()=>{countCaptions();error("timelineError","");});
  v("captionFile").addEventListener("change",async()=>{
    const input=v("captionFile"),file=input.files[0];
    if(!file)return;
    try{
      if(file.size>300000)throw Error("O TXT excede o limite de 300 KB.");
      v("captionText").value=await file.text();countCaptions();
      applyCaptions();error("timelineError","");
    }catch(e){error("timelineError",e);}finally{input.value="";}
  });
  function musicBedHint(){
    v("musicBedHint").textContent=v("musicBedMode").value==="continuous"
      ?"A música acompanha o trecho anterior e antecipa o seguinte. Saltos inevitáveis são dissolvidos durante a fala. Os recortes com letra e os horários não mudam."
      :"Usa exatamente os campos music_start definidos para cada narração na EDL. Podem ocorrer cortes entre fundos; ajuste os valores manualmente.";
  }
  v("musicBedMode").addEventListener("change",()=>{musicBedHint();if(draft)sync();});
  function volumeLabel(){v("videoVolumeLabel").textContent=Number(v("videoVolume").value).toLocaleString("pt-BR")+"%";}
  v("videoVolume").addEventListener("input",volumeLabel);
  function fadeLabel(){v("musicFadeLabel").textContent=Number(v("musicFade").value).toLocaleString("pt-BR",{maximumFractionDigits:1})+" s";}
  v("musicFade").addEventListener("input",fadeLabel);
  v("applyJson").addEventListener("click",()=>{
    try{if(manualOrigins||sourceShiftDirty)throw Error("Salve ou desfaça os cortes visuais antes de aplicar outro JSON.");const next=JSON.parse(v("timelineJson").value);
      if(!Array.isArray(next.segments)||typeof next.notes!=="string"||next.segments.some(s=>!["music","narration"].includes(s.type)||!tracks(project).some(t=>t.id===(s.music_track||"A"))||!Array.isArray(s.captions)||![s.start,s.end,s.music_start].every(Number.isFinite)||s.captions.some(c=>typeof c.text!=="string"||(c.translation_pt!=null&&(typeof c.translation_pt!=="string"||s.type!=="music"||c.translation_pt.length>250))||![c.start,c.end].every(Number.isFinite))))throw Error("JSON inválido: confira os campos da timeline.");
      captions.ranges(next);draft=next;drawEditor();error("timelineError","");
    }catch(e){error("timelineError",e);}
  });
  v("downloadTimeline").addEventListener("click",()=>{
    try{
      const flat=applyCaptions();
      downloadText("legendas.json",JSON.stringify({timebase:"video",unit:"seconds",...flat},null,2),"application/json");
      error("timelineError","");
    }catch(e){error("timelineError",e);}
  });
  v("downloadCaptionsTxt").addEventListener("click",()=>{
    try{const flat=applyCaptions();downloadText("legendas.txt",captions.format(flat.captions),"text/plain;charset=utf-8");error("timelineError","");}
    catch(e){error("timelineError",e);}
  });
  v("rejectedEdl").addEventListener("click",()=>{
    if(project?.edl_candidate){v("timelineJson").value=JSON.stringify(project.edl_candidate,null,2);error("timelineError","Plano rejeitado carregado no JSON para revisão; ele não será renderizado sem passar na validação.");}
  });
  v("downloadAssembly").addEventListener("click",()=>{
    try{applyCaptions();downloadText("edl.json",JSON.stringify(draft,null,2),"application/json");error("timelineError","");}
    catch(e){error("timelineError",e);}
  });
  v("saveTimeline").addEventListener("click",async()=>{
    if(busy||active(project))return;
    try{applyCaptions();}catch(e){setWizardStep(2,true);error("timelineError",e);return;}
    busy=true;v("saveTimeline").disabled=true;error("timelineError","");
    try{const p=await api("video/projects/"+project.id+"/timeline",{method:"POST",body:JSON.stringify({revision:project.revision??0,timeline:draft,...cinemaOptions(),caption_settings:captionSettings(),manual_origins:manualOrigins,source_shift:sourceShiftDirty,music_volume:+v("videoVolume").value/100,music_fade_seconds:+v("musicFade").value,music_bed_mode:v("musicBedMode").value,use_music_clips:v("clipBackground").checked,background_priority:v("backgroundPriority").value||"clip",scene_fade_seconds:+v("sceneFade").value,scene_zoom_percent:+v("sceneZoom").value,framing_mode:v("framingMode").value||"center",scene_framing:framingDraft})});draft=null;await open(p.id);}
    catch(e){error("timelineError",e);}finally{busy=false;v("saveTimeline").disabled=false;drawScenes();refreshReadyButton();}
  });
  v("cinemaPreviewBtn").addEventListener("click",async()=>{
    if(busy||active(project))return;
    if(manualOrigins||sourceShiftDirty){setWizardStep(0,true);error("timelineError","Salve a edição dos trechos antes de preparar a prévia.");return;}
    try{applyCaptions();}catch(e){setWizardStep(2,true);error("timelineError",e);return;}
    if(draftSceneChanged()&&Object.keys(project.scene_images||{}).length){setWizardStep(1,true);error("timelineError","Salve os novos horários e revise os fundos por trecho.");return;}
    stopCinemaPreview(true);stopSegmentPreview();v("musicPreview").pause();v("narrationPreview").pause();v("outputVideo").pause();
    busy=true;v("cinemaPreviewBtn").disabled=true;v("cinemaPreviewStatus").textContent="Preparando a montagem sincronizada…";
    try{
      cinemaModel=await api("video/projects/"+project.id+"/cinematic-preview",{method:"POST",body:JSON.stringify({revision:project.revision??0,timeline:draft,...cinemaOptions(),caption_settings:captionSettings(),music_volume:+v("videoVolume").value/100,music_fade_seconds:+v("musicFade").value,music_bed_mode:v("musicBedMode").value,use_music_clips:v("clipBackground").checked,background_priority:v("backgroundPriority").value||"clip",scene_fade_seconds:+v("sceneFade").value,scene_zoom_percent:+v("sceneZoom").value,framing_mode:v("framingMode").value||"center",scene_framing:framingDraft})});
      cinemaMotion=await window.StudioCinema.mount(v("cinemaPreviewLayer"),cinemaModel);
      v("cinemaPreviewVideo").src=path("cinematic-preview.mp4")+"?v="+Date.now();
      v("cinemaPreviewShell").classList.remove("hidden");v("cinemaTransport").classList.remove("hidden");v("cinemaScrub").max=String(cinemaModel.duration);cinemaResize();cinemaSeek();
      v("cinemaPreviewStatus").textContent="Prévia pronta · "+(cinemaModel.estimated?"Algumas palavras com tempos aproximados.":"Áudio e animação sincronizados.");
    }catch(e){stopCinemaPreview(true);v("cinemaPreviewStatus").textContent=e.message||String(e);}
    finally{busy=false;v("cinemaPreviewBtn").disabled=false;refreshReadyButton();}
  });
  v("renderVideo").addEventListener("click",async()=>{
    if(busy||active(project))return;
    if(manualOrigins||sourceShiftDirty){setWizardStep(0,true);error("timelineError","Salve a edição dos trechos antes de renderizar.");return;}
    try{applyCaptions();}catch(e){setWizardStep(2,true);error("timelineError",e);return;}
    if(draftSceneChanged()&&Object.keys(project.scene_images||{}).length){setWizardStep(1,true);error("timelineError","Salve os novos horários e revise os fundos por trecho antes de renderizar.");return;}
    const missingMusic=captions.ranges(draft).some((r,i)=>(r.type==="music"&&!draft.segments[i].captions.length)||(!project.keep_narration_windows&&r.type==="narration"&&r.end-r.voiceEnd>.05));
    if(missingMusic&&!window.confirm("Há trechos musicais sem legenda. Confirme que são instrumentais ou que você revisou os recortes e deseja continuar sem essas legendas."))return;
    stopCinemaPreview(true);busy=true;v("renderVideo").disabled=true;error("timelineError","");
    try{const p=await api("video/projects/"+project.id+"/render",{method:"POST",body:JSON.stringify({revision:project.revision??0,timeline:draft,...cinemaOptions(),caption_settings:captionSettings(),music_volume:+v("videoVolume").value/100,music_fade_seconds:+v("musicFade").value,music_bed_mode:v("musicBedMode").value,use_music_clips:v("clipBackground").checked,background_priority:v("backgroundPriority").value||"clip",scene_fade_seconds:+v("sceneFade").value,scene_zoom_percent:+v("sceneZoom").value,framing_mode:v("framingMode").value||"center",scene_framing:framingDraft})});project=p;await open(p.id);}
    catch(e){error("timelineError",e);}finally{busy=false;v("renderVideo").disabled=false;if(!active(project)&&draft)drawScenes();refreshReadyButton();}
  });
  v("captionMode").addEventListener("change",captionControls);
  v("captionMusicMode").addEventListener("change",captionControls);
  for(const id of ["captionMode","captionMusicMode","captionFont","captionSize","captionPosition","captionColor","captionWords","captionText","timelineJson","videoVolume","musicFade","musicBedMode","sceneFade","sceneZoom","clipBackground"]){
    v(id).addEventListener("input",refreshReadyButton);
    v(id).addEventListener("change",refreshReadyButton);
  }
  async function loadReadyTags(){
    const id=project.id, token=++tagRequest, select=v("markReadyTag");
    if(tagProject!==id)tagChanged=false;
    const selected=tagProject===id?select.value:project.publication?.tag_id||"";
    tagLoading=true;select.disabled=true;
    try{
      const tags=await api("kanban/tags");
      if(token!==tagRequest||project?.id!==id)return;
      select.replaceChildren(new Option("Sem tag",""),...tags.map(t=>new Option(t.name,t.id)));
      select.value=tags.some(t=>t.id===selected)?selected:"";
      tagProject=id;select.disabled=false;
    }catch(e){
      if(token===tagRequest){tagProject=null;select.replaceChildren(new Option("Tags indisponíveis",""));error("timelineError",e);}
    }finally{if(token===tagRequest){tagLoading=false;refreshReadyButton();}}
  }
  v("markReadyTag").addEventListener("change",()=>{tagChanged=true;});
  v("markReadyVideo").addEventListener("click",async()=>{
    refreshReadyButton();
    if(v("markReadyVideo").disabled)return;
    const id=project.id;
    busy=true;refreshReadyButton();error("timelineError","");
    try{
      const tag=tagChanged&&tagProject===id&&!v("markReadyTag").disabled?"?tag_id="+encodeURIComponent(v("markReadyTag").value||"none"):"";
      const published=await api("video/projects/"+id+"/publication"+tag,{method:"POST"});
      tagChanged=false;project.publication={...project.publication,tag_id:published.tag_id};
      await window.openReadyVideo(id);
    }catch(e){error("timelineError",e);}finally{busy=false;refreshReadyButton();}
  });
  v("updateCaptionSchedule").addEventListener("click",async()=>{
    if(busy||active(project)||!project?.caption_schedule_update_available)return;
    if(!window.confirm("Atualizar a montagem com pausas dentro da narração? Os áudios e transcrições serão reutilizados, mas haverá uma nova chamada GPT que pode consumir créditos. Confira as imagens e legendas após a atualização."))return;
    busy=true;v("updateCaptionSchedule").disabled=true;error("timelineError","");
    try{
      const p=await api("video/projects/"+project.id+"/retry",{method:"POST",body:JSON.stringify({fresh_plan:true,confirm_usage:true})});
      draft=null;project=p;await open(p.id);
    }catch(e){error("timelineError",e);}finally{busy=false;v("updateCaptionSchedule").disabled=false;}
  });
  function updateRetryLabel(){
    if(project?.pending_assembly)v("retryPreparation").textContent=(v("retryScript").value.trim()!==(project.script||"").trim()||v("retryScriptFormat").value!==(project.script_format||"timestamped")||project.retry_needs_confirmation)?"Retomar preparação":project.edl_candidate?"Revalidar plano salvo (sem API)":"Retomar preparação";
  }
  v("retryScript").addEventListener("input",updateRetryLabel);
  v("retryScriptFormat").addEventListener("change",updateRetryLabel);
  async function retryPreparation(freshPlan=false){
    if(busy||!project||project.status!=="error")return;
    const editScript=project.automatic&&v("retryScript").dataset.project===project.id?v("retryScript").value.trim():null;
    const changedScript=editScript!==null&&editScript!==(project.script||"").trim();
    const formatChanged=editScript!==null&&v("retryScriptFormat").value!==(project.script_format||"timestamped");
    if(changedScript&&!editScript){error("videoFormError","Informe o roteiro antes de retomar.");return;}
    const needsConfirmation=!!project.retry_needs_confirmation||changedScript||formatChanged||freshPlan;
    if(needsConfirmation&&!window.confirm("O Studio reutilizará os áudios e transcrições salvos. Se ainda precisar gerar a EDL, fará uma nova chamada à OpenAI, que pode consumir créditos. Você confirma?"))return;
    busy=true;v("retryPreparation").disabled=true;v("freshPlan").disabled=true;error("videoFormError","");
    try{
      const p=await api("video/projects/"+project.id+"/retry",{method:"POST",body:JSON.stringify({confirm_usage:!!needsConfirmation,fresh_plan:freshPlan,script:changedScript?editScript:null,script_format:formatChanged?v("retryScriptFormat").value:null})});
      project=p;await open(p.id);
    }catch(e){error("videoFormError",e);}
    finally{busy=false;v("retryPreparation").disabled=false;v("freshPlan").disabled=false;}
  }
  v("retryPreparation").addEventListener("click",()=>retryPreparation(false));
  v("freshPlan").addEventListener("click",()=>retryPreparation(true));
  v("timingMode").addEventListener("change",changeMode);
  v("scriptFormat").addEventListener("change",changeMode);
  v("analysisMode").addEventListener("change",changeMode);v("narrationChoice").addEventListener("change",changeNarration);
  v("scriptFile").addEventListener("change",async()=>{const file=v("scriptFile").files[0];if(file){const t=await file.text();if(t.length>30000){error("inputWizardError","Roteiro excede 30.000 caracteres.");return;}v("videoScript").value=t;}});
  v("videoForm").addEventListener("submit",async e=>{
    e.preventDefault();
    if(busy)return;
    if(inputStep!==inputTitles.length-1){moveInputStep(inputStep+1);return;}
    error("inputWizardError","");
    if(!validateInputSteps(inputTitles.length-1)||!canReplaceProject())return;
    busy=true;v("prepareVideo").disabled=true;error("videoFormError","");
    try{
      const form=new FormData();
      if(sampleMode){form.append("video_type","sample");form.append("sample_metadata",JSON.stringify(sampleMetadata()));}
      for(const [key,id] of [["title","videoTitle"],["artist","videoArtist"],["script","videoScript"],["music_language","musicLang"]])form.append(key,v(id).value);
      form.append("automatic",String(v("analysisMode").value==="auto"));form.append("confirm_usage",String(v("videoConfirm").checked));
      form.append("script_format",v("scriptFormat").value);form.append("timing_mode",v("timingMode").value);form.append("allow_voice_speed",String(v("allowVoiceSpeed").checked && v("timingMode").value==="fixed"));
      form.append("use_music_clips",String(v("useMusicClips").checked));
      syncInputBackgroundPriority();
      form.append("background_priority",v("inputBackgroundPriority").value||"clip");
      form.append("framing_mode",v("inputFramingMode").value||"center");
      if(selectedMedia())form.append("music_library_id",selectedMedia().id);else form.append("music",v("musicFile").files[0]);
      for(const file of v("extraMusic").files)form.append("extra_music",file);
      if(v("narrationChoice").value)form.append("narration_job",v("narrationChoice").value);else form.append("narration",v("narrationFile").files[0]);
      if(v("backgroundFile").files[0])form.append("background",v("backgroundFile").files[0]);
      const p=await api("video/projects",{method:"POST",body:form});v("videoConfirm").checked=false;project=null;draft=null;
      const linked=assistedDraftId;assistedDraftId=null;await open(p.id);
      if(linked){try{await api("ai/drafts/"+linked+"/project",{method:"PUT",body:JSON.stringify({project_id:p.id})});window.refreshAiDrafts?.();}catch(e){error("videoFormError","Vídeo criado, mas não foi possível vincular ao Wizard: "+e.message);}}
    }catch(e){error("inputWizardError",e);}finally{busy=false;v("prepareVideo").disabled=false;}
  });
  let assistedDraftId=null;
  function resetVideoProject(check=true){
    if(check&&!canReplaceProject())return;
    assistedDraftId=null;
    tagRequest++;tagLoading=false;tagProject=null;tagChanged=false;stopSegmentPreview();stopPolling();requestedId=null;project=null;draft=null;savedEditorState=null;manualOrigins=null;sourceShiftDirty=false;editHistory=[];wizardStep=0;
    localStorage.removeItem("studioVideoProject");
    for(const id of ["videoWork","videoEdit","videoOutput"])v(id).classList.add("hidden");
    v("videoEmpty").classList.remove("hidden");
    for(const id of ["musicPreview","narrationPreview","pendingMusic","pendingVoice","outputVideo"])v(id).pause();
    showVideoTab("create");v("videoForm").reset();syncInputBackgroundPriority();changeMusicSource();changeMode();changeNarration();error("videoFormError","");error("inputWizardError","");setInputStep(0);v("videoTitle").focus();sampleControls();}
  v("newVideo").addEventListener("click",()=>resetVideoProject());
  v("checkVideoConnection").addEventListener("click",configuration);
  window.prefillAiVideo=async(p,media,voice)=>{
    if(!canReplaceProject())throw Error("Salve as alterações do editor antes de continuar.");
    const sample=p.kind==="sample";
    v(sample?"sampleType":"meaningType").click();
    if(sampleMode!==sample)throw Error("Não foi possível trocar de tipo de vídeo.");
    if(v("videoTitle").value.trim()&&!window.confirm("Substituir o formulário de montagem atual?"))return false;
    resetVideoProject(false);navigate("video");
    const a=p.tracks[0];v("videoTitle").value=a.title;v("videoArtist").value=a.artist;
    if(sample){const m=p.metadata;v("sampleYearA").value=m.a.year??"";v("sampleYearB").value=m.b.year??"";v("sampleTitleB").value=m.b.title;v("sampleArtistB").value=m.b.artist;v("sampleRelation").value=m.relationship;v("sampleConnection").value=m.connection;}
    v("analysisMode").value="auto";v("scriptFormat").value="detailed";v("videoScript").value=p.script;v("timingMode").value="adaptive";
    changeMode();if(!await loadMedia(media.A))throw Error("Faixa A indisponível na biblioteca.");await loadNarrations(voice);if(v("narrationChoice").value!==voice)throw Error("Narração indisponível.");
    if(sample&&media.B){const r=await fetch("/api/media/jobs/"+encodeURIComponent(media.B)+"/file");if(!r.ok)throw Error("Faixa B indisponível.");const items=await api("media/jobs"),m=items.find(x=>x.id===media.B);if(!m)throw Error("Faixa B indisponível.");const data=new DataTransfer();data.items.add(new File([await r.blob()],m.title+"."+m.format));v("extraMusic").files=data.files;updateTrackList();}
    assistedDraftId=p.id;v("videoConfirm").checked=false;setInputStep(3,true);return true;
  };
  window.openAiVideoProject=async(p)=>{
    if(!canReplaceProject())throw Error("Salve as alterações do editor antes de continuar.");
    v(p.kind==="sample"?"sampleType":"meaningType").click();
    navigate("video");showVideoTab("create");await open(p.project_id);
  };
  window.useNarrationForVideo=async id=>{navigate("video");showVideoTab("create");await loadNarrations(id);configuration();list();setInputStep(0);v("videoTitle").focus();};
  window.useMediaForVideo=async id=>{
    if(busy)return;
    navigate("video");showVideoTab("create");
    const selected=await loadMedia(id);
    if(selected){
      if(!v("videoTitle").value.trim())v("videoTitle").value=selectedMedia().title.slice(0,100);
      setInputStep(0);v("videoTitle").focus();
    }else error("inputWizardError","Arquivo da biblioteca indisponível.");
    configuration();loadNarrations();list();
  };
  document.querySelectorAll("[data-page]").forEach(btn=>{if(btn.getAttribute("data-page")!=="video")btn.addEventListener("click",()=>{stopSegmentPreview();stopCinemaPreview();});});
  document.querySelector('[data-page="video"]').addEventListener("click",()=>{configuration();loadNarrations();loadMedia();list();if(!project){const last=localStorage.getItem("studioVideoProject");if(last)open(last);}else if(wizardStep===4&&!tagChanged){const id=project.id;api("video/projects/"+id).then(p=>{if(project?.id===id&&!tagChanged){project.publication=p.publication;tagProject=null;loadReadyTags();}}).catch(()=>{});}});
  document.querySelector('[data-page="connection"]').addEventListener("click",configuration);
  changeMode();changeNarration();changeMusicSource();sampleControls();setInputStep(0);
})();
