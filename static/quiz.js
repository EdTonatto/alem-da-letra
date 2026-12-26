"use strict";
(()=>{
 const v=id=>document.getElementById(id);
 const backgroundInputs=["quizBackgroundEnabled","quizBackgroundDim","quizBackgroundBlur","quizBackgroundFit","quizBackgroundX","quizBackgroundY","quizBackgroundOffset","quizBackgroundLoop","quizBackgroundDynamic"];
 let p=null,busy=false,poll=null,dirty=false,quizMode=false,rows=[],roleFields={},preview=null,previewTimer=null,motion=null,motionRAF=null,renderStarting=false,selectedPhase=null;
 const active=()=>["rendering","analyzing"].includes(p?.status);
 const route=()=> "quiz/projects/"+p.id;
 const assetUrl=name=>"/api/"+route()+"/files/"+encodeURIComponent(name);
 const message=e=>v("quizError").textContent=e?.message||e||"";
 const fmt=x=>Number(x||0).toFixed(2)+" s";
 const sectionIds=["quizSectionAudio","quizSectionPlan","quizSectionCuts","quizSectionVisual","quizSectionRender"];
 function setSections(open){for(const id of sectionIds)v(id).open=open;}
 v("quizExpandAll").addEventListener("click",()=>setSections(true));
 v("quizCollapseAll").addEventListener("click",()=>setSections(false));
 function enabled(){
  v("quizAudio").disabled=busy||active();
  for(const id of ["quizImportButton","quizRefresh","quizUpload","quizSave","quizRender","quizReady","quizTicks","quizVoiceGain","quizMusicGain","quizAlign","quizAutoFiles","quizVoiceAsset","quizPlan","quizInstructions","quizRenderer","quizTheme","quizCaptions","quizKaraoke","quizCaptionAlign","quizImageSlot","quizImage","quizImageUpload","quizImageRemove","quizPreview"])v(id).disabled=busy||active();
  v("quizPlan").disabled=busy||active()||!p?.quiz_gpt_configured||!p?.quiz_assets?.length;
  v("quizPlanAvailability").textContent=busy||active()?"Aguarde a operação atual.":!p?.quiz_assets?.length?"Adicione os áudios de origem para liberar a montagem.":!p?.quiz_gpt_configured?"Configure a chave OpenAI em Conexões.":"Confira a identificação dos arquivos antes de gerar.";
  for(const select of Object.values(roleFields))select.disabled=busy||active();
  v("quizPreview").disabled=busy||active()||!p||v("quizRenderer").value!=="motion";
  v("quizKaraoke").disabled=busy||active()||!v("quizCaptions").checked||v("quizRenderer").value!=="motion";
  v("quizCaptionAlign").disabled=busy||active()||!p?.quiz_assets?.length||!v("quizCaptions").checked||!v("quizKaraoke").checked||v("quizRenderer").value!=="motion";
  v("quizImageRemove").disabled=busy||active()||!p?.quiz_images?.includes(v("quizImageSlot").value);
  const motionEnabled=v("quizRenderer").value==="motion",asset=p?.quiz_background,disabled=busy||active()||!motionEnabled;
  v("quizBackgroundFile").disabled=disabled;v("quizBackgroundUpload").disabled=disabled||!v("quizBackgroundFile").files?.length;v("quizBackgroundRemove").disabled=disabled||!asset;
  for(const id of backgroundInputs)v(id).disabled=disabled||!asset||(id!=="quizBackgroundEnabled"&&!v("quizBackgroundEnabled").checked);
  v("quizOutput").classList.toggle("hidden",p?.status!=="done"||dirty);
  v("quizRender").textContent=renderStarting||p?.status==="rendering"?"Renderizando…":"Renderizar quiz";
 }
 function clock(seconds){
  const n=Math.max(0,Math.floor(seconds)),h=Math.floor(n/3600),m=Math.floor(n%3600/60),s=n%60;
  return (h?h+":"+String(m).padStart(2,"0"):String(m).padStart(2,"0"))+":"+String(s).padStart(2,"0");
 }
 function renderStatus(override=null,reason=""){
  const info=p?.quiz_render_progress||{},finished=!override&&p?.status==="done"&&!dirty,
   failed=override==="error"||(!override&&p?.status==="error"&&p?.failure_phase==="render"),
   running=override==="starting"||(!override&&p?.status==="rendering"),
   panel=v("quizRenderProgressPanel"),bar=v("quizRenderProgress");
  panel.classList.toggle("hidden",!running&&!finished&&!failed);
  panel.classList.toggle("done",finished);panel.classList.toggle("failed",failed);
  v("quizRenderPollWarning").textContent="";
  if(!running&&!finished&&!failed)return;
  const stage=override==="starting"?"queued":info.stage,labels={queued:"Na fila de renderização",audio:"Mixando áudio",prepare:"Preparando animação",frames:"Renderizando quadros",encode:"Concluindo a codificação",mux:"Montando MP4",verify:"Verificando o vídeo"};
  const actual=running&&override!=="starting"&&Number.isFinite(info.completed)&&Number.isFinite(info.total)&&info.total>0;
  const percent=finished?100:actual?Math.floor(100*Math.min(info.total,Math.max(0,info.completed))/info.total):null;
  v("quizRenderStage").textContent=failed?"Renderização interrompida":finished?"Renderização concluída":labels[stage]||"Renderizando quiz";
  bar.classList.toggle("hidden",failed);
  if(percent===null||failed)bar.removeAttribute("value");else bar.setAttribute("value",String(percent));
  v("quizRenderPercent").textContent=failed?"":finished?"100%":actual?percent+"% da etapa":"";
  v("quizRenderDetail").textContent=failed?"Corrija o problema e tente novamente.":finished?"MP4 pronto para conferir e baixar.":actual?info.completed+" de "+info.total+" "+(info.unit||"unidades")+" processados":override==="starting"?"Enviando os ajustes para o renderizador…":p?.message||"Aguarde…";
  v("quizRenderError").textContent=failed?(reason||p?.message||"Não foi possível renderizar."):"";
  const elapsed=!override&&Number.isFinite(info.started_at)?Math.max(0,(running?Date.now()/1000:info.updated_at)-info.started_at):null;
  v("quizRenderElapsed").textContent=Number.isFinite(elapsed)?"Decorrido: "+clock(elapsed):"";
  const stageElapsed=info.updated_at-info.stage_started_at;
  const eta=actual&&stage==="frames"&&info.completed>=30&&info.completed<info.total&&stageElapsed>=3?stageElapsed/info.completed*(info.total-info.completed):null;
  v("quizRenderEta").textContent=Number.isFinite(eta)?"Restante da etapa: ~"+clock(eta):"";
 }
 function stopMotion(){if(motionRAF!==null){cancelAnimationFrame(motionRAF);motionRAF=null;}v("quizPreviewAudio").pause();motion?.pauseBackground();v("quizPreviewPlay").textContent="Reproduzir";}
 function discardMotion(){stopMotion();motion?.dispose();motion=null;v("quizMotionPreview").classList.add("hidden");v("quizCaptionStatus").textContent="A montagem GPT já gera timestamps de voz. Para cortes manuais, use o alinhamento local; sem timestamps, o destaque é aproximado.";}
 function stopPreview(){clearTimeout(previewTimer);previewTimer=null;if(preview){preview.pause();preview=null;}stopMotion();}
 function visualFields(){
  const visual=p.quiz_visual||{};v("quizRenderer").value=visual.renderer||"motion";v("quizTheme").value=visual.theme||"rock";v("quizCaptions").checked=visual.captions!==false;v("quizKaraoke").checked=visual.karaoke!==false;
  const select=v("quizImageSlot"),previous=select.value;
  const options=[new Option("Fundo geral","global")];
  for(const q of p.quiz_questions||[]){options.push(new Option(q.id+" · Fundo","background-"+q.id),new Option(q.id+" · Capa na resposta","cover-"+q.id));}
  select.replaceChildren(...options);select.value=options.some(x=>x.value===previous)?previous:"global";
  const cardsOption=v("quizRenderer").querySelector?.('option[value="cards"]');
  if(cardsOption)cardsOption.disabled=p.quiz_has_cards===false;
  if(p.quiz_has_cards===false&&v("quizRenderer").value==="cards")v("quizRenderer").value="motion";
  backgroundFields();
  v("quizBackgroundError").textContent="";
  imageStatus();
 }
 function backgroundFields(bg=p.quiz_visual?.background||{}){
  const asset=p.quiz_background;
  v("quizBackgroundEnabled").checked=bg.enabled!==false;
  for(const [key,id,def] of [["dim","Dim",70],["blur","Blur",3],["x","X",50],["y","Y",50],["offset","Offset",0],["fit","Fit","cover"]])v("quizBackground"+id).value=bg[key]??def;
  v("quizBackgroundLoop").checked=bg.loop!==false;v("quizBackgroundDynamic").checked=!!bg.dynamic;
  v("quizBackgroundOffset").max=asset?Math.max(0,asset.duration-1/30).toFixed(3):"720";
  v("quizBackgroundOffset").value=Math.min(+v("quizBackgroundOffset").value,+v("quizBackgroundOffset").max);
  v("quizBackgroundControls").classList.toggle("hidden",!asset);
  v("quizBackgroundStatus").textContent=asset?asset.name+" · "+fmt(asset.duration)+" · sem áudio":"Nenhum vídeo de fundo importado.";
  backgroundLabels();
 }
 function imageStatus(){v("quizImageStatus").textContent=p?.quiz_images?.includes(v("quizImageSlot").value)?"Imagem personalizada aplicada.":"Sem imagem personalizada neste destino.";enabled();}

 function switchType(quiz, sample=false){
  if(!quiz&&window.selectStudioVideoKind&&!window.selectStudioVideoKind(sample?"sample":"meaning"))return;
  quizMode=quiz;window.rankingHide?.();stopPreview();if(!quiz)v("quizVideo").pause();
  for(const [id,on] of [["meaningType",!quiz&&!sample],["sampleType",!quiz&&sample],["quizType",quiz]]){
   v(id).classList.toggle("active",on);v(id).setAttribute("aria-pressed",String(on));
  }
  v("meaningWorkspace").classList.toggle("hidden",quiz);v("quizWorkspace").classList.toggle("hidden",!quiz);v("newVideo").classList.toggle("hidden",quiz);
  if(quiz)list();
 }
 v("meaningType").addEventListener("click",()=>switchType(false));v("sampleType").addEventListener("click",()=>switchType(false,true));v("quizType").addEventListener("click",()=>switchType(true));
 window.addEventListener("ranking-open",()=>{quizMode=false;stopPreview();v("quizVideo").pause()});
 window.canOpenRanking=()=>!quizMode||canSwitch();
 function canSwitch(){return !busy&&(!dirty||window.confirm("Descartar alterações não salvas do quiz?"));}
 async function list(){
  try{
   const list=await api("quiz/projects"), root=v("quizProjects");root.replaceChildren();
   root.classList.toggle("empty-small",!list.length);
   if(!list.length){root.textContent="Nenhum quiz ainda.";return;}
   for(const item of list){const b=el("button","project-open");b.type="button";b.append(el("strong","",item.title),el("span","pill",item.status==="done"?"Concluído":item.status==="rendering"?"Renderizando":item.status==="analyzing"?"Analisando":"Em edição"));b.addEventListener("click",()=>{if(canSwitch())open(item.id);});root.append(b);}
  }catch(e){message(e);}
 }
 async function tags(){
  const select=v("quizTag"),id=p?.id;
  try{const ts=await api("kanban/tags");if(p?.id!==id)return;
   select.replaceChildren(new Option("Sem tag",""),...ts.map(t=>new Option(t.name,t.id)));select.value=ts.some(t=>t.id===p.publication?.tag_id)?p.publication.tag_id:"";
  }catch(e){message(e);}
 }
 function show(project){
  stopPreview();discardMotion();if(p?.id!==project.id){selectedPhase=null;v("quizAudio").value="";v("quizBackgroundFile").value="";v("quizAudioError").textContent="";v("quizAudioStatus").textContent="Os arquivos são importados automaticamente quando selecionados.";}p=project;dirty=false;
  v("quizEditor").classList.remove("hidden");v("quizEmpty").classList.add("hidden");
  v("quizTitle").textContent=p.title;v("quizRetentionHint").classList.toggle("hidden",!p.quiz_visual?.retention);v("quizStatus").textContent=p.message;v("quizDuration").textContent=fmt(p.duration);
  v("quizInstructions").value=p.quiz_instructions||"";v("quizScript").textContent=p.quiz_script||"O kit não inclui o roteiro TXT; o JSON de fases será usado.";
  v("quizGPTStatus").textContent=p.quiz_gpt_configured?"GPT disponível · "+p.quiz_model+" · a montagem consome créditos da API.":"Configure a API OpenAI em Conexões para usar a montagem automática.";
  v("quizPlanSummary").textContent=p.quiz_plan_summary||"";
  v("quizTicks").checked=p.quiz_ticks;v("quizVoiceGain").value=p.quiz_voice_gain;v("quizMusicGain").value=p.quiz_music_gain;
  visualFields();draw();renderStatus();
  if(p.status==="done"){v("quizVideo").src="/api/video/projects/"+p.id+"/files/video.mp4?v="+Date.now();v("quizDownload").href="/api/video/projects/"+p.id+"/files/video.mp4?download=true";tags();}
  enabled();
 }
 async function open(id){
  clearTimeout(poll);busy=true;enabled();message();
  try{
   const next=await api("quiz/projects/"+id);
   if(p?.id===id&&p.status==="rendering"&&next.status==="rendering"){
    // Polling only needs to update the render information, not rebuild all inputs.
    p=next;v("quizStatus").textContent=p.message;renderStatus();
   }else{
    const wasRendering=p?.id===id&&p.status==="rendering";
    show(next);if(wasRendering)list();
   }
   if(active())poll=setTimeout(()=>open(id),1500);
  }catch(e){
   if(p?.id===id&&p.status==="rendering"){
    v("quizRenderPollWarning").textContent="Não foi possível atualizar o progresso. Tentando novamente…";
    poll=setTimeout(()=>open(id),3000);
   }else message(e);
  }finally{busy=false;enabled();}
 }
 function changed(){dirty=true;stopPreview();discardMotion();renderStatus();enabled();recalculate();}
 function cutValid(r){
  if(!r.select)return true;
  const a=p.quiz_assets.find(a=>a.id===r.select.value);
  return !!a&&r.start.value!==""&&r.length.value!==""&&Number.isFinite(+r.start.value)&&+r.start.value>=0&&Number.isFinite(+r.length.value)&&+r.length.value>=(r.phase.timer_over_music?3:.1)&&+r.start.value+ +r.length.value<=a.duration+.002&&(!r.hold||(r.hold.value!==""&&Number.isFinite(+r.hold.value)&&+r.hold.value>=.1));
 }
 function selectPhase(r){
  selectedPhase=r.phase.id;
  for(const item of rows){
   const selected=item===r;item.panel.classList.toggle("selected",selected);
   item.block.setAttribute("aria-pressed",String(selected));
  }
  r.panel.scrollIntoView?.({behavior:"smooth",block:"nearest"});
  stopPreview();if(r.listen&&cutValid(r))r.playCut();
 }
 function recalculate(){
  let t=0,missing=0;
  for(const r of rows){
   let len=r.phase.planned_duration??r.phase.duration;
   const valid=cutValid(r);
   if(r.select){if(valid)len=Math.max(+r.length.value+(r.phase.kind==="answer"?.25:0),r.hold?+r.hold.value:0);else missing++;}
   const end=t+Math.ceil(len*30-1e-7)/30;
   r.time.textContent=fmt(t)+" – "+fmt(end); 
   r.block.textContent=r.label+" · "+fmt(end-t);
   r.block.setAttribute("title",r.phase.id+" | "+r.time.textContent+(valid?"":" | Recorte pendente ou inválido"));
   r.block.setAttribute("style","flex-basis:"+Math.max(104,(end-t)*24).toFixed(1)+"px;flex-grow:"+Math.max(1,(end-t)).toFixed(3));
   r.block.classList.toggle("pending",!valid);
   r.block.setAttribute("aria-pressed",String(selectedPhase===r.phase.id));
   r.panel.classList.toggle("selected",selectedPhase===r.phase.id);
   t=end;
  }
  v("quizTimelineTotal").textContent=rows.length+" segmentos · "+fmt(t)+(missing?" · "+missing+" pendentes":"");
  v("quizDuration").textContent=fmt(t)+(missing?" · "+missing+" pend.":"");
 }
 function draw(){
  const list=v("quizTimeline"),bar=v("quizTimelineBar");list.replaceChildren();bar.replaceChildren();rows=[];
  const assets=v("quizAssets");assets.replaceChildren();
  const voice=v("quizVoiceAsset"),prior=voice.value;voice.replaceChildren(new Option("Selecione a narração completa",""),...p.quiz_assets.map(a=>new Option(a.name,a.id)));voice.value=p.quiz_assets.some(a=>a.id===prior)?prior:"";
  const tracks=new Map(p.quiz_schedule.filter(r=>r.kind==="music"&&r.track_id).map(r=>[r.track_id,r]));
  const trackList=v("quizTracks");trackList.replaceChildren();
  for(const [id,r] of tracks)trackList.append(el("p","hint",id+" · "+r.track+" — "+(r.artist||"")));
  roleFields={};
  assets.append(el("p","hint",p.quiz_assets.length?p.quiz_assets.length+" áudio(s) importado(s) · identifique cada arquivo abaixo.":"Nenhum áudio importado. Selecione os arquivos acima."));
  for(const a of p.quiz_assets){
   const item=el("div","quiz-asset-role"),select=el("select");
   select.setAttribute("aria-label","Identificação de "+a.name);
   select.replaceChildren(new Option("Detectar automaticamente","auto"),new Option("Narração","voice"),...[...tracks].map(([id,r])=>new Option(id+" · "+r.track,id)));
   select.value=p.quiz_roles?.[a.id]||"auto";roleFields[a.id]=select;
   item.append(el("div","quiz-asset hint",a.name+" · "+fmt(a.duration)),select);assets.append(item);
  }
  const disabled=active();
  for(const phase of p.quiz_schedule){
   const panel=el("article","quiz-phase"),img=el("img");if(p.quiz_has_cards!==false)img.src=assetUrl(phase.image);else {img.hidden=true;panel.classList.add("no-card");}img.alt="Card "+phase.id;
   const body=el("div"),head=el("h4","",phase.id.replaceAll("_"," · ")),time=el("p","hint");
   body.append(head,time);
   if(phase.text)body.append(el("p","",phase.text));
   if(phase.track)body.append(el("p","",(phase.track_id?phase.track_id+" · ":"")+phase.track+" — "+(phase.artist||"")),el("p","hint",phase.section||""));
   const label=phase.kind==="timer"?"Timer "+phase.timer:phase.id==="INTRO"?"Intro":phase.id==="OUTRO"?"Outro":(phase.question||phase.id.split("_")[0])+" "+({voice:"Pergunta",music:"Música",answer:"Resposta"}[phase.kind]||"");
   const block=el("button","quiz-timeline-block "+phase.kind);block.type="button";
   const row={phase,time,panel,block,label};rows.push(row);bar.append(block);
   block.addEventListener("click",()=>selectPhase(row));
   const note=p.quiz_plan_notes?.[phase.id];if(note)body.append(el("p","quiz-plan-note",(note.status==="provisional"?"Provisório":note.status==="unresolved"?"Revisar":"Sugerido pelo GPT")+(note.note?" · "+note.note:"")));
   if(phase.kind==="timer"){body.append(el("p","hint","1 segundo · contagem "+phase.timer));}
   else{
    const edit=p.quiz_edits[phase.id];
    const select=el("select");select.setAttribute("aria-label","Áudio "+phase.id);
    select.replaceChildren(new Option("Selecione o áudio",""),...p.quiz_assets.map(a=>new Option(a.name+" · "+fmt(a.duration),a.id)));select.value=edit?.asset||"";
    const fields=el("div","quiz-cut-fields"),sl=el("label","","Início na origem (s)"),ll=el("label","","Duração do corte (s)");
    const start=el("input"),length=el("input");
    for(const n of [start,length]){n.type="number";n.min="0";n.step=".01";n.disabled=disabled;}
    length.min=phase.timer_over_music?"3":".1";start.value=edit?.start??"";length.value=edit?.length??Math.max(.1,phase.duration-(phase.kind==="answer"?.25:0)).toFixed(3);
    select.disabled=disabled;sl.append(start);ll.append(length);fields.append(sl,ll);
    const hint=el("p","hint",phase.kind==="music"?(phase.source_status==="VERIFIED"?"Origem indicada: "+phase.source_file+" · "+fmt(phase.source_start):"Origem a confirmar: encontre a pista no áudio enviado."):"Use a duração real da fala, sem acelerar.");
    if(phase.timer_over_music)body.append(el("p","hint","Alta retenção · contagem nos últimos 3 s da pista, sem corte nem silêncio extra."));
    const listen=el("button","secondary","Ouvir recorte");listen.type="button";
    const full=el("button","secondary","Usar até o fim do áudio");full.type="button";full.disabled=disabled;
    const audio=el("audio");audio.controls=true;audio.preload="metadata";
    function pick(){
     stopPreview();const a=p.quiz_assets.find(a=>a.id===select.value);
     if(a){audio.src=assetUrl(a.id+".wav");if(phase.kind==="music"&&phase.source_status==="VERIFIED"&&phase.source_file===a.name)start.value=phase.source_start;else start.value="";
     }else{audio.removeAttribute("src");audio.load();start.value="";}
     changed();
    }
    if(select.value)audio.src=assetUrl(select.value+".wav");
    select.addEventListener("change",pick);start.addEventListener("input",changed);length.addEventListener("input",changed);
    full.addEventListener("click",()=>{const a=p.quiz_assets.find(a=>a.id===select.value);if(a&&start.value!==""){length.value=Math.max(0,a.duration-Number(start.value)).toFixed(3);changed();}});
    row.playCut=()=>{stopPreview();if(!cutValid(row)){message("Selecione o áudio e um recorte válido dentro da duração de origem.");return;}
     const end=+start.value + +length.value;preview=audio;
     const play=()=>{if(preview!==audio)return;audio.currentTime=+start.value;audio.play().catch(message);const check=()=>{if(preview!==audio)return;if(audio.currentTime>=end||audio.ended){stopPreview();return;}previewTimer=setTimeout(check,30);};check();};
     if(audio.readyState>=1)play();else audio.addEventListener("loadedmetadata",play,{once:true});
    };
    listen.addEventListener("click",row.playCut);row.listen=listen;
    row.select=select;row.start=start;row.length=length;row.audio=audio;
    if(phase.kind==="voice"||phase.kind==="answer"){
     const holdLabel=el("label","","Tempo mínimo na tela (s)"),hold=el("input");hold.type="number";hold.min=".1";hold.step=".1";hold.value=edit?.hold??phase.planned_duration??phase.duration;hold.disabled=disabled;hold.addEventListener("input",changed);holdLabel.append(hold);fields.append(holdLabel);row.hold=hold;
    }
    const actions=el("div","item-actions");actions.append(listen,full);
    body.append(select,fields,hint,actions,audio);
   }
   panel.append(img,body);list.append(panel);
  }
  recalculate();
 }
 function assign(row,asset,start,length){
  row.select.value=asset.id;row.start.value=String(start);row.length.value=String(length);row.audio.src=assetUrl(asset.id+".wav");
 }
 v("quizAutoFiles").addEventListener("click",()=>{
  if(!p||busy)return;let count=0;
  for(const r of rows){
   if(!r.select||r.select.value)continue;
   const ph=r.phase;
   if(ph.kind==="music"){
    const a=p.quiz_assets.find(a=>a.name===ph.source_file);
    if(a&&ph.source_status==="VERIFIED"&&Number.isFinite(ph.source_start)&&ph.source_start+ph.duration<=a.duration+.002){assign(r,a,ph.source_start,ph.duration);count++;}
   }else{
    const a=p.quiz_assets.find(a=>a.name.replace(/\.[^.]+$/,"").toUpperCase()===ph.id.toUpperCase());
    if(a){assign(r,a,0,Math.floor(a.duration*1000)/1000);count++;}
   }
  }
  if(count)changed();message(count?count+" recortes vinculados. Confira antes de renderizar.":"Nenhum arquivo com nome correspondente disponível.");
 });
 v("quizAlign").addEventListener("click",async()=>{
  const asset=p?.quiz_assets.find(a=>a.id===v("quizVoiceAsset").value);
  if(!asset||busy){message("Selecione a narração completa.");return;}
  busy=true;enabled();message("Alinhando com Whisper local…");
  try{
   const result=await api(route()+"/align",{method:"POST",body:JSON.stringify({asset:asset.id})});
   let count=0;for(const r of rows){const cut=result.cuts[r.phase.id];if(cut&&r.select&&!r.select.value){assign(r,asset,cut.start,cut.length);count++;}}
   if(count)changed();
   message(count+" falas vinculadas. "+result.missing.length+" sem alinhamento confiável. Revise os recortes; os demais podem ser preenchidos manualmente.");
  }catch(e){message(e);}finally{busy=false;enabled();}
 });
 v("quizPlan").addEventListener("click",async()=>{
  if(!p||busy||active())return;
  if(dirty){message("Salve os cortes antes de solicitar uma nova montagem.");return;}
  if(!window.confirm("Transcrever os áudios localmente e solicitar a montagem ao GPT? Isso consome créditos da API. Os recortes identificados serão atualizados; os demais precisam de revisão."))return;
  busy=true;enabled();message();stopPreview();
  try{
   const roles=Object.fromEntries(Object.entries(roleFields).map(([id,select])=>[id,select.value]));
   const result=await api(route()+"/plan",{method:"POST",body:JSON.stringify({confirm_usage:true,roles,instructions:v("quizInstructions").value})});
   show(result);if(active())poll=setTimeout(()=>open(p.id),1500);list();
  }catch(e){message(e);}finally{busy=false;enabled();}
 });
 function payload(){
  const cuts={};
  for(const r of rows)if(r.select?.value&&r.start.value!==""&&r.length.value!=="")cuts[r.phase.id]={asset:r.select.value,start:+r.start.value,length:+r.length.value,...(r.hold?{hold:+r.hold.value}:{})};
  return {revision:p.revision??0,cuts,ticks:v("quizTicks").checked,voice_gain:+v("quizVoiceGain").value,music_gain:+v("quizMusicGain").value,renderer:v("quizRenderer").value||"motion",theme:v("quizTheme").value||"rock",captions:v("quizCaptions").checked,karaoke:v("quizKaraoke").checked,
   background:{enabled:v("quizBackgroundEnabled").checked,dim:+v("quizBackgroundDim").value,blur:+v("quizBackgroundBlur").value,
    fit:v("quizBackgroundFit").value||"cover",x:+v("quizBackgroundX").value,y:+v("quizBackgroundY").value,
    offset:Math.max(0,Math.min(+v("quizBackgroundOffset").value,+v("quizBackgroundOffset").max||0)),
    loop:v("quizBackgroundLoop").checked,dynamic:v("quizBackgroundDynamic").checked}};
 }
 async function edit(render=false){
  if(!p||busy||active())return;busy=true;renderStarting=render;if(render){v("quizSectionRender").open=true;renderStatus("starting");}enabled();message();stopPreview();
  try{const body=payload();if(render&&Object.keys(body.cuts).length!==rows.filter(r=>r.select).length)throw Error("Vincule e confirme todos os recortes antes de renderizar.");
   show(await api(route()+(render?"/render":""),{method:render?"POST":"PUT",body:JSON.stringify(body)}));
   if(render&&active())poll=setTimeout(()=>open(p.id),1500);list();
  }catch(e){if(render)renderStatus("error",e?.message||String(e));else message(e);}finally{renderStarting=false;busy=false;enabled();}
 }
 window.openAiQuiz=async id=>{if(!canSwitch())throw Error("Salve o quiz atual.");navigate("video");switchType(true);await open(id);};
 v("quizImport").addEventListener("submit",async e=>{
  e.preventDefault();if(!canSwitch())return;const file=v("quizKit").files[0];if(!file)return;busy=true;enabled();message();
  try{const form=new FormData();form.append("kit",file);show(await api("quiz/projects",{method:"POST",body:form}));v("quizKit").value="";list();}
  catch(e){message(e);}finally{busy=false;enabled();}
 });
 async function importAudio(e){
  e?.preventDefault();if(!p||busy||active())return;
  const input=v("quizAudio"),status=v("quizAudioStatus"),error=v("quizAudioError");
  const files=Array.from(input.files||[]);
  if(!files.length){status.textContent="Selecione um ou mais arquivos de áudio.";return;}
  error.textContent="";
  if(dirty){error.textContent="Salve os cortes antes de importar os arquivos selecionados. Depois clique em Adicionar arquivos selecionados.";return;}
  const priorRoles=Object.fromEntries(Object.entries(roleFields).map(([id,field])=>[id,field.value]));
  const instructions=v("quizInstructions").value;
  const url=route()+"/audio";
  let latest=p,success=0;const failed=[];
  busy=true;enabled();message();
  try{
   for(const [i,file] of files.entries()){
    status.textContent="Importando "+(i+1)+"/"+files.length+": "+file.name+"…";
    try{const form=new FormData();form.append("audio",file);latest=await api(url,{method:"POST",body:form});success++;}
    catch(err){failed.push(file.name+": "+(err.message||err));}
   }
   if(success){show(latest);for(const [id,role] of Object.entries(priorRoles))if(roleFields[id])roleFields[id].value=role;v("quizInstructions").value=instructions;}
   input.value="";
   status.textContent=success?success+" de "+files.length+" arquivo(s) importado(s). Confira os seletores de identificação abaixo.":"Nenhum arquivo foi importado.";
   error.textContent=failed.length?"Falha ao importar: "+failed.join(" | ")+". Selecione novamente apenas os arquivos que falharam.":"";
  }finally{busy=false;enabled();}
 }
 v("quizAudio").addEventListener("change",importAudio);
 v("quizAudioForm").addEventListener("submit",importAudio);
 function setMotionTime(t,playing=false){if(!motion)return;motion.seek(Math.floor(t*30),playing);v("quizPreviewSeek").value=t;v("quizPreviewTime").textContent=fmt(t);}
 function fitMotion(){if(motion)motion.root.style.transform="scale("+(v("quizMotionShell").clientWidth/1080)+")";}
 function runMotion(){if(!motion)return;const audio=v("quizPreviewAudio");setMotionTime(audio.currentTime,!audio.paused&&!audio.ended);if(!audio.paused&&!audio.ended)motionRAF=requestAnimationFrame(runMotion);else{motionRAF=null;v("quizPreviewPlay").textContent="Reproduzir";}}
 v("quizPreview").addEventListener("click",async()=>{
  if(!p||busy||active())return;discardMotion();stopPreview();busy=true;enabled();message("Preparando prévia com a mixagem real…");
  try{
   const model=await api(route()+"/preview",{method:"POST",body:JSON.stringify(payload())});
   motion=await QuizMotion.mount(v("quizMotionStage"),model);
   const timing=model.caption_summary||{}, approximate=(timing.partial||0)+(timing.estimated||0);
   v("quizCaptionStatus").textContent=model.captions&&model.karaoke
    ? (timing.aligned||0)+" fala(s) sincronizadas por palavra. "+(approximate?approximate+" fala(s) com tempo total ou parcialmente aproximado. Sincronize com Whisper e confira os cortes.":"Nenhuma fala com timing aproximado.")
    : "Destaque por palavra desativado.";
   const audio=v("quizPreviewAudio");audio.src=assetUrl("quiz-preview.wav")+"?v="+Date.now();
   v("quizPreviewSeek").max=model.duration;v("quizMotionPreview").classList.remove("hidden");fitMotion();setMotionTime(0);message();
  }catch(e){message(e);}finally{busy=false;enabled();}
 });
 v("quizPreviewPlay").addEventListener("click",async()=>{
  if(!motion)return;const audio=v("quizPreviewAudio");
  if(!audio.paused){stopMotion();return;}
  if(audio.ended)audio.currentTime=0;
  try{await audio.play();v("quizPreviewPlay").textContent="Pausar";runMotion();}catch(e){message(e);}
 });
 v("quizPreviewSeek").addEventListener("input",()=>{if(!motion)return;const t=+v("quizPreviewSeek").value;v("quizPreviewAudio").currentTime=t;setMotionTime(t);});
 if(typeof ResizeObserver!=="undefined")new ResizeObserver(fitMotion).observe(v("quizMotionShell"));
 function backgroundLabels(){
  for(const [id,suffix] of [["Dim","%"],["Blur"," px"],["X","%"],["Y","%"]])v("quizBackground"+id+"Value").textContent=v("quizBackground"+id).value+suffix;
 }
 for(const id of backgroundInputs)v(id).addEventListener("input",()=>{
  backgroundLabels();
  if(motion?.updateBackground(payload().background)){dirty=true;renderStatus();enabled();}else changed();
 });
 async function changeBackground(remove){
  if(!p||busy||active())return;
  const input=v("quizBackgroundFile"),file=input.files[0],status=v("quizBackgroundStatus"),error=v("quizBackgroundError"),progress=v("quizBackgroundProgress");
  error.textContent="";
  if(!remove&&!file){error.textContent="Selecione um vídeo de fundo.";enabled();return;}
  if(!remove&&file.size>300*1024*1024){error.textContent="O vídeo excede o limite de 300 MB.";enabled();return;}
  if(!remove&&file.size===0){error.textContent="O arquivo selecionado está vazio.";enabled();return;}
  busy=true;enabled();stopPreview();discardMotion();message();
  const prior=status.textContent;
  status.textContent=remove?"Removendo vídeo…":"Importando "+file.name+" e convertendo para o render, sem áudio. Aguarde…";
  progress.classList.remove("hidden");
  v("quizBackgroundUpload").textContent=remove?"Importar vídeo selecionado":"Importando…";
  try{
   const form=new FormData();if(!remove)form.append("clip",file);
   const result=await api(route()+"/background-video",{method:remove?"DELETE":"POST",...(!remove?{body:form}:{})});
   // This endpoint changes the background asset, not the quiz draft. Refresh
   // only its fields; do not redraw the timeline, discard partial cuts,
   // overwrite role selections, instructions, or implicitly save anything.
   const draft=dirty?payload().background:null;
   p=result;
   v("quizStatus").textContent=p.message;
   backgroundFields(draft?{...draft,...(!remove?{enabled:true,offset:0}:{})}:undefined);
   renderStatus();input.value="";
   if(remove)status.textContent="Vídeo removido. Os fundos estáticos foram preservados.";
   list();
  }catch(e){
   status.textContent=prior;error.textContent=(remove?"Não foi possível remover: ":"Não foi possível importar: ")+(e?.message||e);
  }finally{
   progress.classList.add("hidden");v("quizBackgroundUpload").textContent="Importar vídeo selecionado";busy=false;enabled();
  }
 }
 v("quizBackgroundFile").addEventListener("change",()=>changeBackground(false));
 v("quizBackgroundUpload").addEventListener("click",()=>changeBackground(false));
 v("quizBackgroundRemove").addEventListener("click",()=>changeBackground(true));
 v("quizImageSlot").addEventListener("change",imageStatus);
 async function changeImage(remove){
  if(!p||busy)return;if(dirty){message("Salve as alterações dos cortes e do visual antes de alterar a imagem.");return;}
  const slot=v("quizImageSlot").value,file=v("quizImage").files[0];if(!remove&&!file){message("Selecione uma imagem.");return;}
  busy=true;enabled();discardMotion();message();
  try{const form=new FormData();if(!remove)form.append("image",file);
   show(await api(route()+"/images/"+encodeURIComponent(slot),{method:remove?"DELETE":"POST",...(!remove?{body:form}:{})}));v("quizImage").value="";
  }catch(e){message(e);}finally{busy=false;enabled();}
 }
 v("quizImageUpload").addEventListener("click",()=>changeImage(false));
 v("quizImageRemove").addEventListener("click",()=>changeImage(true));
 v("quizCaptionAlign").addEventListener("click",async()=>{
  if(!p||busy||active())return;busy=true;enabled();discardMotion();message("Sincronizando palavras com Whisper local…");
  try{
   const body=payload();show(await api(route()+"/caption-align",{method:"POST",body:JSON.stringify(body)}));
   if(active())poll=setTimeout(()=>open(p.id),1500);list();
  }catch(e){message(e);}finally{busy=false;enabled();}
 });
 for(const id of ["quizTicks","quizVoiceGain","quizMusicGain","quizRenderer","quizTheme","quizCaptions","quizKaraoke"])v(id).addEventListener("change",changed);
 v("quizSave").addEventListener("click",()=>edit());v("quizRender").addEventListener("click",()=>edit(true));
 v("quizRefresh").addEventListener("click",list);
 v("quizReady").addEventListener("click",async()=>{if(!p||busy||dirty||p.status!=="done")return;
  busy=true;enabled();message();try{await api("video/projects/"+p.id+"/publication?tag_id="+encodeURIComponent(v("quizTag").value||"none"),{method:"POST"});await window.openReadyVideo(p.id);}catch(e){message(e);}finally{busy=false;enabled();}
 });
 document.querySelectorAll("[data-page]").forEach(b=>b.addEventListener("click",()=>{stopPreview();if(b.getAttribute("data-page")==="video"&&quizMode)list();}));
})();
