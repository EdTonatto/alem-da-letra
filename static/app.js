"use strict";
const $ = id => document.getElementById(id);
const FREE = "heygen-voice-1-turbo-free";
const STANDARD = "heygen-voice-1";
const STS = "heygen-voice-sts-0";
const MAX_UPLOAD = 100 * 1024 * 1024;
let generationMode="tts", sourceFile=null, sourceUrl=null, sourceLength=null, recorder=null, micStream=null, recording=false, micPending=false, recordTimer=null, recordingStarted=0;
const labels = {[FREE]:"Turbo Free", "heygen-voice-1-turbo":"Turbo", [STANDARD]:"Voice 1", [STS]:"Speech-to-Speech"};
let voices = [], records = [], busy = false, pending = false, configured = false, selectedJob = null, lastResultSignature = "", polling = null;

function el(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value !== undefined) node.textContent = value;
  return node;
}
async function api(path, options = {}) {
  const requestOptions = {...options, headers: {...(options.body instanceof FormData ? {} : {"Content-Type":"application/json"}),"X-Studio-Client":"local",...options.headers}};
  const res = options.body instanceof FormData && window.studioMobileUpload
    ? await window.studioMobileUpload("/api/" + path, requestOptions)
    : await fetch("/api/" + path, requestOptions);
  let json = null;
  try { json = await res.json(); } catch (_) {}
  if (!res.ok) {
    const message = typeof json?.detail === "string" ? json.detail : (res.status >= 500 ? "Servidor local temporariamente indisponível (HTTP "+res.status+")." : "Confira os dados enviados.");
    const err = new Error(message);err.status=res.status;throw err;
  }
  if (json === null) { const err=new Error("Resposta inválida do servidor local.");err.status=502;throw err; }
  return json;
}
// Release Windows file handles before deleting a local audio/video.
function releaseLocalMedia(prefix) {
  const released=[];
  for(const node of document.querySelectorAll("audio,video")){
    const src=node.getAttribute?.("src");
    if(src?.startsWith(prefix)){
      node.pause();node.removeAttribute("src");node.load();released.push([node,src]);
    }
  }
  return ()=>{for(const [node,src] of released)node.src=src;};
}
function navigate(page) {
  if(page==="history"){navigate("create");showNarrationTab("history");return;}
  document.querySelectorAll(".page").forEach(x => x.classList.toggle("hidden",x.id!==page));
  document.querySelectorAll("[data-page]").forEach(x=>x.classList.toggle("active",x.dataset.page===page));
}
document.querySelectorAll("[data-page]").forEach(x=>x.addEventListener("click",()=>navigate(x.dataset.page)));
function showNarrationTab(tab){
  const history=tab==="history";
  for(const [id,active] of [["narrationCreateTab",!history],["narrationHistoryTab",history]]){
    $(id).classList.toggle("active",active);
    $(id).setAttribute("aria-pressed",String(active));
  }
  $("narrationCreatePanel").classList.toggle("hidden",history);
  $("narrationHistoryPanel").classList.toggle("hidden",!history);
  if(history) return refreshHistory();
}
$("narrationCreateTab").addEventListener("click",()=>showNarrationTab("create"));
$("narrationHistoryTab").addEventListener("click",()=>showNarrationTab("history"));
function setConnection(ok, message) {
  const label = ok ? (voices.length ? "HeyGen · Disponível" : "HeyGen · Conectado (sem vozes)") : "HeyGen · Não conectado";
  $("narrationStatus").replaceChildren(el("span", "pill " + (ok ? "done" : "error"), label));
  $("connectionState").textContent = message;
}
function updateGenerate() {
  const sts = generationMode==="sts";
  const valid = sts ? !!sourceFile && !(sourceLength!==null && sourceLength>300) && !recording && !micPending : !!$("scriptInput").value.trim();
  $("generateBtn").disabled = busy || pending || !configured || !$("voiceSelect").value || !valid || !$("confirmUsage").checked;
  $("generateBtn").textContent = busy || pending ? "Processando…" : (sts ? "▶ Converter áudio" : "▶ Gerar narração");
  $("modeTts").disabled=recording || micPending || pending;
  $("modeSts").disabled=recording || micPending || pending;
  $("recordBtn").disabled=recording || micPending || pending;
  $("sourceAudio").disabled=recording || micPending || pending;
  $("removeSourceBtn").disabled=recording || micPending || pending;
}
function counts(){
  const s=$("scriptInput").value;
  $("charCount").textContent = s.length.toLocaleString("pt-BR")+" / 10.000 caracteres";
  $("wordCount").textContent = (s.trim() ? s.trim().split(/\s+/).length : 0)+" palavras";
  updateGenerate();
}
function selectMode(mode){
  if(recording || micPending || pending) return;
  generationMode=mode;
  const sts=mode==="sts";
  for(const [id,isActive] of [["modeTts",!sts],["modeSts",sts]]){
    $(id).classList.toggle("active",isActive);$(id).setAttribute("aria-pressed",String(isActive));
  }
  $("textEditor").classList.toggle("hidden",sts);
  $("audioEditor").classList.toggle("hidden",!sts);
  $("ttsSettings").classList.toggle("hidden",sts);
  $("stsSettings").classList.toggle("hidden",!sts);
  $("scriptInput").required=!sts;
  $("scriptInput").disabled=sts;
  $("editorTitle").textContent=sts?"Áudio de entrada":"Roteiro";
  $("editorSubtitle").textContent=sts?"Envie uma gravação ou grave sua interpretação.":"Escreva ou cole o texto que você quer narrar.";
  $("confirmLabel").textContent=sts?"Confirmo que tenho autorização para usar a gravação e a voz, e aceito o envio do áudio e a cobrança pelo HeyGen.":"Confirmo o envio deste roteiro ao HeyGen e eventual consumo de créditos conforme o modelo selecionado.";
  populateVoices($("voiceSelect").value);
  updateSettings();
}
function populateVoices(previous){
  const eligible=voices.filter(v=>generationMode!=="sts" || v.mode==="instant");
  $("voiceSelect").replaceChildren();
  if(!eligible.length){
    $("voiceSelect").append(new Option(generationMode==="sts"?"Nenhum clone instantâneo ativo":"Nenhuma voz ativa encontrada",""));
    return;
  }
  for(const voice of eligible) $("voiceSelect").append(new Option(voice.name || voice.voice_id,voice.voice_id));
  const preferred=eligible.find(v=>v.voice_id===previous) || eligible.find(v=>/eduardo.*além da letra/i.test(v.name||"")) || eligible[0];
  $("voiceSelect").value=preferred.voice_id;
}
function updateBilling(){
  if(generationMode==="sts"){
    const estimate=sourceLength && sourceLength<=300 ? " Estimativa: US$ "+(sourceLength*.12/60).toFixed(3).replace(".",",")+"." : "";
    $("billingNotice").textContent="Speech-to-Speech é pago. Referência publicada pelo HeyGen: US$ 0,12 por minuto de áudio, cobrado por segundo."+estimate+" Confira os preços e saldo no painel.";
  }else{
    $("billingNotice").textContent=$("modelSelect").value===FREE ? "Turbo gratuito: sujeito a cotas e disponibilidade. Não muda automaticamente para o modelo pago." : "Modelo pago: o HeyGen pode descontar créditos. Confira seu saldo e preços no painel antes de gerar.";
  }
}
function updateSettings() {
  const v=voices.find(x=>x.voice_id===$("voiceSelect").value);
  const professional=v?.mode==="professional";
  for(const option of $("modelSelect").options) option.disabled=professional && option.value!==STANDARD;
  if(professional) $("modelSelect").value=STANDARD;
  $("expressionControl").classList.toggle("hidden",!!professional);
  $("voiceHint").textContent=v ? (professional ? "Clone profissional · somente Voice 1" : "Clone instantâneo · voz ativa") : "Apenas vozes privadas e ativas do seu workspace.";
  if(generationMode==="sts" && !v) $("voiceHint").textContent="O Speech-to-Speech aceita apenas clones instantâneos e ativos.";
  updateBilling();
  $("confirmUsage").checked=false;
  updateGenerate();
}
async function connect() {
  $("narrationStatus").replaceChildren(el("span", "pill", "HeyGen · Verificando…"));
  $("connectionError").textContent="";
  $("voiceSelect").disabled=true;
  $("refreshVoices").disabled=true;
  const previous=$("voiceSelect").value;
  try {
    const status=await api("status");
    configured=status.configured;
    if(!configured) throw new Error("Chave não configurada. Execute configurar.bat e reinicie o Studio.");
    voices=await api("voices");
    populateVoices(previous);
    setConnection(true,voices.length?"HeyGen conectado":"Chave válida · sem vozes");
    $("voiceHint").textContent="";
    $("formError").textContent="";
  } catch(e) {
    configured=false; voices=[];
    $("voiceSelect").replaceChildren(new Option("Conecte sua conta HeyGen",""));
    setConnection(false,"HeyGen não conectado");
    $("connectionError").textContent=e.message;
    $("formError").textContent=e.message;
  } finally {
    $("voiceSelect").disabled=false;
    $("refreshVoices").disabled=false;
    updateSettings();
  }
}
function formatDuration(n) {
  if(typeof n!=="number"||!Number.isFinite(n)||n<0) return "";
  return Math.floor(n/60)+":"+String(Math.floor(n%60)).padStart(2,"0");
}
function renderJob(job, node, isHistory=false) {
  node.replaceChildren();
  node.classList.remove("empty-small");
  const top=el("div","item-top");
  top.append(el("div","result-title",job.title));
  top.append(el("span","pill "+job.status,({queued:"Na fila",running:"Gerando",done:"Concluído",error:"Falhou"})[job.status]||job.status));
  node.append(top);
  node.append(el("p","result-details",[job.voice_name,labels[job.model],formatDuration(job.duration),new Date(job.created_at).toLocaleString("pt-BR")].filter(Boolean).join(" · ")));
  if(job.status==="done") {
    const audio=el("audio"); audio.controls=true; audio.preload="none"; audio.src="/api/jobs/"+job.id+"/audio/mp3";
    node.append(audio);
    const actions=el("div","downloads");
    for(const fmt of ["mp3","wav"]) {
      const a=el("a","small-btn","↓ Baixar "+fmt.toUpperCase()); a.href="/api/jobs/"+job.id+"/audio/"+fmt+"?download=true"; actions.append(a);
    }
    const useVideo=el("button","small-btn","Usar no vídeo");useVideo.type="button";
    useVideo.addEventListener("click",()=>window.useNarrationForVideo(job.id));
    actions.append(useVideo);
    node.append(actions);
  } else if(job.status==="queued"||job.status==="running") {
    const progress=el("div","busy-indicator"); progress.append(el("i")); node.append(progress);
    node.append(el("p","job-message",job.message));
  } else {
    node.append(el("p","error",job.message));
    if(job.request_id) node.append(el("p","hint","ID da requisição: "+job.request_id));
  }
  if(isHistory && job.kind==="sts"){
    node.append(el("p","history-body","Áudio de origem: "+(job.source_name || "Gravação")+" · "+formatDuration(job.source_duration)));
  }
  if(isHistory && job.kind!=="sts") {
    const details=el("details","history-body"); details.append(el("summary","","Ver roteiro"),el("p","",job.text)); node.append(details);
    const reuse=el("button","small-btn","Reutilizar roteiro"); reuse.type="button";
    reuse.addEventListener("click",()=>{
      selectMode("tts");
      $("titleInput").value=job.title; $("scriptInput").value=job.text;
      if(voices.some(v=>v.voice_id===job.voice_id)) $("voiceSelect").value=job.voice_id;
      $("modelSelect").value=job.model; $("languageSelect").value=job.language; $("speed").value=job.speed; $("expression").value=job.expressiveness;
      updateRanges(); updateSettings(); counts(); navigate("create"); showNarrationTab("create");
    });
    const actions=el("div","item-actions"); actions.append(reuse); node.append(actions);
  }
  if(isHistory && ["done","error"].includes(job.status)){
    const remove=el("button","small-btn delete","Excluir narração");remove.type="button";
    remove.addEventListener("click",()=>deleteNarration(job,remove));
    const actions=el("div","item-actions");actions.append(remove);node.append(actions);
  }
}
async function deleteNarration(job, button) {
  if(!window.confirm("Excluir a narração \""+job.title+"\" e seus arquivos MP3/WAV? Os vídeos e projetos existentes não serão afetados."))return;
  button.disabled=true;
  const restore=releaseLocalMedia("/api/jobs/"+job.id+"/audio/");
  try{
    await api("jobs/"+job.id,{method:"DELETE"});
    await refreshHistory();
  }catch(e){
    restore();$("narrationHistoryError").textContent=e.message;
  }finally{button.disabled=false;}
}
function renderHistory() {
  const list=$("historyList");
  const search=$("search").value.toLowerCase();
  const filtered=records.filter(j=>[j.title,j.voice_name,j.text,j.source_name].some(s=>(s||"").toLowerCase().includes(search)));
  list.replaceChildren(); list.classList.toggle("empty-small",filtered.length===0);
  if(!filtered.length) {list.textContent=search?"Nenhum resultado.":"Nenhuma narração ainda.";return;}
  for(const job of filtered){const node=el("div","list-item"); renderJob(job,node,true);list.append(node);}
}
let historyRequest=0;
async function refreshHistory(){
  const request=++historyRequest;
  try{
    const next=await api("jobs");
    if(request!==historyRequest)return;
    $("narrationHistoryError").textContent="";
    const changed=JSON.stringify(next)!==JSON.stringify(records);
    records=next;
    $("historyCount").textContent=records.length;
    busy=records.some(x=>["queued","running"].includes(x.status));
    if(!records.some(j=>j.id===selectedJob) || busy) selectedJob=(records.find(x=>["queued","running"].includes(x.status))||records[0])?.id;
    const job=records.find(x=>x.id===selectedJob);
    const signature=job?JSON.stringify(job):"";
    if(job && signature!==lastResultSignature){renderJob(job,$("result"));lastResultSignature=signature;}
    if(!job){$("result").replaceChildren(el("span","wave-mark","▂▅▇▅▂"));$("result").append(el("span","","Seu áudio aparecerá aqui."));$("result").classList.add("empty-small");lastResultSignature="";}
    if(changed || !$("historyList").children.length) renderHistory();
  } catch(e){if(request===historyRequest)$("narrationHistoryError").textContent="Não foi possível consultar o histórico: "+e.message;}
  updateGenerate();
}
async function poll(){await refreshHistory(); polling=setTimeout(poll,busy?1500:7000);}
$("generationForm").addEventListener("submit",async event=>{
  event.preventDefault();
  if($("generateBtn").disabled) return;
  pending=true; updateGenerate(); $("formError").textContent="";
  const id=crypto.randomUUID();
  let body={id,title:$("titleInput").value,text:$("scriptInput").value,voice_id:$("voiceSelect").value,model:$("modelSelect").value,language:$("languageSelect").value,speed:Number($("speed").value),expressiveness:Number($("expression").value),confirm_usage:$("confirmUsage").checked};
  const sts=generationMode==="sts";
  if(sts) {
    body=new FormData();
    body.append("id",id);body.append("title",$("titleInput").value);
    body.append("voice_id",$("voiceSelect").value);
    body.append("remove_background_noise",String($("removeNoise").checked));
    body.append("confirm_usage",String($("confirmUsage").checked));
    body.append("audio",sourceFile,sourceFile.name);
  }
  $("confirmUsage").checked=false;
  try{
    const job=await api(sts?"sts":"jobs",{method:"POST",body:sts?body:JSON.stringify(body)});
    selectedJob=job.id; busy=["queued","running"].includes(job.status); lastResultSignature=""; await refreshHistory();
  }catch(e){$("formError").textContent=e.message; await refreshHistory();}
  finally{pending=false;updateGenerate();}
});
function setSource(file){
  if(sourceUrl) URL.revokeObjectURL(sourceUrl);
  sourceUrl=null;sourceFile=null;sourceLength=null;
  $("inputPlayer").pause();$("inputPlayer").removeAttribute("src");$("inputPlayer").load();
  $("sourcePreview").classList.add("hidden");$("removeSourceBtn").classList.add("hidden");
  $("sourceDuration").textContent="";$("confirmUsage").checked=false;
  if(file){
    if(file.size<=0 || file.size>MAX_UPLOAD){
      $("formError").textContent="Envie um áudio não vazio de até 100 MB.";
    }else{
      $("formError").textContent="";
      sourceFile=file;sourceUrl=URL.createObjectURL(file);$("inputPlayer").src=sourceUrl;
      $("audioName").textContent=file.name;
      $("sourcePreview").classList.remove("hidden");$("removeSourceBtn").classList.remove("hidden");
    }
  }
  updateBilling();updateGenerate();
}
$("inputPlayer").addEventListener("loadedmetadata",()=>{
  const d=$("inputPlayer").duration;
  sourceLength=Number.isFinite(d)?d:null;
  $("sourceDuration").textContent=sourceLength===null?"":formatDuration(sourceLength);
  if(sourceLength!==null && sourceLength>300) $("formError").textContent="O áudio supera 5 minutos. Divida-o antes de enviar.";
  updateBilling();updateGenerate();
});
$("inputPlayer").addEventListener("error",()=>{
  if(sourceFile) $("recordState").textContent="Prévia indisponível neste navegador. O backend verificará o formato ao enviar.";
});
$("sourceAudio").addEventListener("change",()=>{
  $("recordState").textContent="";setSource($("sourceAudio").files[0]||null);
});
$("removeSourceBtn").addEventListener("click",()=>{
  $("sourceAudio").value="";$("recordState").textContent="";$("formError").textContent="";setSource(null);
});
function releaseMic(){
  clearInterval(recordTimer);recordTimer=null;
  if(micStream) micStream.getTracks().forEach(t=>t.stop());
  micStream=null;recording=false;micPending=false;
  $("recordBtn").classList.remove("hidden");$("stopRecordBtn").classList.add("hidden");updateGenerate();
}
$("recordBtn").addEventListener("click",async()=>{
  if(recording || micPending) return;
  if(!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder){
    $("recordState").textContent="Seu navegador não oferece gravação por microfone. Envie um arquivo.";return;
  }
  micPending=true;updateGenerate();
  try{
    micStream=await navigator.mediaDevices.getUserMedia({audio:true});
    const chunks=[];
    recorder=new MediaRecorder(micStream);
    recorder.addEventListener("dataavailable",e=>{if(e.data.size)chunks.push(e.data);});
    recorder.addEventListener("stop",()=>{
      const mime=recorder.mimeType || chunks[0]?.type || "audio/webm";
      const ext=mime.includes("mp4")?"m4a":mime.includes("ogg")?"ogg":"webm";
      const file=new File(chunks,"gravacao-"+Date.now()+"."+ext,{type:mime});
      releaseMic();$("sourceAudio").value="";
      $("recordState").textContent="Gravação concluída. Ouça a prévia antes de converter.";setSource(file);
    },{once:true});
    recorder.addEventListener("error",()=>{releaseMic();$("recordState").textContent="Não foi possível gravar. Tente enviar um arquivo.";},{once:true});
    recorder.start(1000);recording=true;micPending=false;recordingStarted=Date.now();
    $("recordBtn").classList.add("hidden");$("stopRecordBtn").classList.remove("hidden");
    $("recordState").textContent="Gravando… 0:00 / 5:00";
    recordTimer=setInterval(()=>{
      const elapsed=(Date.now()-recordingStarted)/1000;
      $("recordState").textContent="Gravando… "+formatDuration(elapsed)+" / 5:00";
      if(elapsed>=298 && recorder.state!=="inactive") recorder.stop();
    },250);
  }catch(e){releaseMic();$("recordState").textContent="Não foi possível acessar o microfone. Confira a permissão ou envie um arquivo.";}
  updateGenerate();
});
$("stopRecordBtn").addEventListener("click",()=>{if(recorder && recorder.state!=="inactive")recorder.stop();});
$("modeTts").addEventListener("click",()=>selectMode("tts"));
$("modeSts").addEventListener("click",()=>selectMode("sts"));
$("removeNoise").addEventListener("change",()=>{$("confirmUsage").checked=false;updateGenerate();});
window.addEventListener("pagehide",()=>{if(micStream) micStream.getTracks().forEach(t=>t.stop());if(sourceUrl)URL.revokeObjectURL(sourceUrl);});
function updateRanges(){
  $("speedValue").textContent=Number($("speed").value).toFixed(2).replace(".",",")+"×";
  $("expressionValue").textContent=Math.round(Number($("expression").value)*100)+"%";
}
$("speed").addEventListener("input",updateRanges);
$("expression").addEventListener("input",updateRanges);
$("scriptInput").addEventListener("input",counts);
$("confirmUsage").addEventListener("change",updateGenerate);
$("voiceSelect").addEventListener("change",updateSettings);
$("modelSelect").addEventListener("change",updateSettings);
$("clearBtn").addEventListener("click",()=>{$("scriptInput").value="";counts();});
$("search").addEventListener("input",renderHistory);
$("refreshVoices").addEventListener("click",connect);
$("checkConnection").addEventListener("click",connect);
$("themeBtn").addEventListener("click",()=>{
  const light=document.documentElement.classList.toggle("light");
  localStorage.setItem("theme",light?"light":"dark");
});
if(localStorage.getItem("theme")==="light")document.documentElement.classList.add("light");
counts();updateRanges();connect();poll();
