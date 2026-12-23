"use strict";
const test=require("node:test"), assert=require("node:assert/strict"), fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
test("quiz type imports a kit, maps named audio and renders with fixed timer",async()=>{
 const html=fs.readFileSync(path.join(__dirname,"../static/index.html"),"utf8");
 class Node{
  constructor(attrs={}){this.attrs=attrs;this.open=Object.hasOwn(attrs,"open");this.children=[];this.listeners={};this.value="";this.files=[];this.classes=new Set((attrs.class||"").split(" "));this.classList={toggle:(k,on)=>on?this.classes.add(k):this.classes.delete(k),add:k=>this.classes.add(k),remove:k=>this.classes.delete(k),contains:k=>this.classes.has(k)};}
  get value(){return this._value;}
  set value(value){this._value=value;if(value===""&&this.attrs.type==="file")this.files=[];}
  setAttribute(k,v){this.attrs[k]=v;} getAttribute(k){return this.attrs[k];} removeAttribute(k){delete this.attrs[k];}
  append(...x){this.children.push(...x);} replaceChildren(...x){this.children=x;}
  addEventListener(k,fn){(this.listeners[k]??=[]).push(fn);}
  async trigger(k){for(const fn of this.listeners[k]||[])await fn({preventDefault(){}});}
  pause(){} load(){}
 }
 const nodes=[...html.matchAll(/<([a-z][a-z0-9-]*)([^>]*?)>/gi)].map(([,tag,a])=>new Node(Object.fromEntries([...a.matchAll(/([\w-]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]))));
 const v=id=>nodes.find(n=>n.attrs.id===id);
 let p={id:"q",title:"Teste",status:"ready",message:"Pronto",duration:5,quiz_has_cards:false,quiz_assets:[],quiz_edits:{},quiz_gpt_configured:true,quiz_model:"test",quiz_roles:{},quiz_ticks:true,quiz_voice_gain:0,quiz_music_gain:0,quiz_schedule:[
  {id:"INTRO",kind:"voice",duration:2,image:"00_Abertura.png",text:"Olá"},
  ...[3,2,1].map(n=>({id:"T"+n,kind:"timer",duration:1,timer:n,image:"timer.png"}))]};
 let renderBody=null,planBody=null,imported=false,backgroundRequests=0,renderPolls=0;const timers=[];
 const now=Date.now()/1000;
 const ctx={document:{getElementById:v,querySelectorAll:()=>nodes.filter(n=>n.attrs["data-page"])},window:Object.assign(new EventTarget(),{confirm:()=>true}),Option:function(t,value){this.textContent=t;this.value=value;},FormData:class{append(k,v){this[k]=v;}},
  el:(tag,css,text)=>{const n=new Node({class:css});n.textContent=text;return n;},setTimeout:fn=>{timers.push(fn);return timers.length;},clearTimeout(){},
  api:async(route,opt)=>{
   if(route==="quiz/projects"){if(opt){imported=true;return structuredClone(p);}return [];}
   if(route==="quiz/projects/q/audio"){const f=opt.body.audio;if(f.name==="invalid.mp3")throw Error("Formato inválido");const id=f.name==="INTRO.wav"?"a":"b";p.quiz_assets.push({id,name:f.name,duration:2});p.quiz_roles[id]=id==="a"?"voice":"auto";return structuredClone(p);}
   if(route==="quiz/projects/q/background-video"){
    backgroundRequests++;
    assert(!v("quizBackgroundProgress").classList.contains("hidden"),"progress visible during local conversion");
    if(opt.method==="DELETE"){delete p.quiz_background;return structuredClone(p);}
    if(opt.body.clip.name==="invalid.mp4")throw Error("FFmpeg: arquivo inválido");
    p.quiz_background={name:opt.body.clip.name,duration:3,frames:90};
    p.quiz_visual={background:{enabled:true,dim:70,blur:3,fit:"cover",x:50,y:50,offset:0,loop:true,dynamic:false}};
    return structuredClone(p);
   }
   if(route==="quiz/projects/q/plan"){planBody=JSON.parse(opt.body);return {...structuredClone(p),status:"analyzing"};}
   if(route==="kanban/tags")return [];
   if(route==="quiz/projects/q"&&renderBody){
    renderPolls++;
    if(renderPolls===1)throw Error("Servidor local indisponível");
    if(renderPolls===2)p={...p,message:"Animando quiz HTML: 75/300 quadros",quiz_render_progress:{stage:"frames",completed:75,total:300,unit:"quadros",started_at:now-20,stage_started_at:now-10,updated_at:now}};
    if(renderPolls===3)p={...p,message:"Montando MP4",quiz_render_progress:{stage:"mux",completed:null,total:null,started_at:now-20,stage_started_at:now,updated_at:now}};
    if(renderPolls===4)p={...p,status:"done",message:"Quiz pronto!",quiz_render_progress:{stage:"done",completed:1,total:1,started_at:now-20,stage_started_at:now,updated_at:now}};
    return structuredClone(p);
   }
   if(route==="quiz/projects/q"){p={...p,quiz_edits:{INTRO:{asset:"a",start:0,length:2}},quiz_plan_notes:{INTRO:{status:"matched",note:"Teste"}}};return structuredClone(p);}
   if(route==="quiz/projects/q/render"){renderBody=JSON.parse(opt.body);p={...p,status:"rendering",message:"Na fila",quiz_render_progress:{stage:"queued",started_at:now,updated_at:now}};return structuredClone(p);}
   throw Error(route);
  }};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../static/quiz.js"),"utf8"),ctx);
 await v("quizType").trigger("click");
 assert(v("meaningWorkspace").classList.contains("hidden"));assert(!v("quizWorkspace").classList.contains("hidden"));
 v("quizKit").files=[{}];await v("quizImport").trigger("submit");assert(imported);
 assert.match(v("quizDuration").textContent,/pend/);
 assert(v("quizTimeline").children[0].classList.contains("no-card"));
 const blocks=v("quizTimelineBar").children;
 assert.equal(blocks.length,4);
 assert(blocks[0].classList.contains("pending"));
 await blocks[0].trigger("click");
 assert.equal(blocks[0].getAttribute("aria-pressed"),"true");
 assert(v("quizTimeline").children[0].classList.contains("selected"));
 await blocks[1].trigger("click");
 assert.equal(blocks[0].getAttribute("aria-pressed"),"false");
 assert.equal(blocks[1].getAttribute("aria-pressed"),"true");
 assert.match(blocks[1].getAttribute("title"),/2.00 s – 3.00 s/);
 await v("quizRender").trigger("click");
 assert.match(v("quizRenderError").textContent,/Vincule e confirme/);
 assert(!v("quizRenderProgressPanel").classList.contains("hidden"));
 const sectionIds=["quizSectionAudio","quizSectionPlan","quizSectionCuts","quizSectionVisual","quizSectionRender"];
 assert(sectionIds.every(id=>v(id).open));
 v("quizInstructions").value="rascunho";
 await v("quizCollapseAll").trigger("click");assert(sectionIds.every(id=>!v(id).open));
 assert.equal(v("quizInstructions").value,"rascunho");
 await v("quizExpandAll").trigger("click");assert(sectionIds.every(id=>v(id).open));
 v("quizSectionVisual").open=false;
 assert(v("quizPlan").disabled);assert.match(v("quizPlanAvailability").textContent,/Adicione os áudios/);
 v("quizAudio").files=[{name:"INTRO.wav"},{name:"invalid.mp3"},{name:"Faixa.mp3"}];
 await v("quizAudio").trigger("change");
 assert.match(v("quizAudioStatus").textContent,/2 de 3/);
 assert.equal(v("quizSectionVisual").open,false,"re-rendering does not reset collapsed sections");
 assert.match(v("quizAudioError").textContent,/invalid.mp3.*Formato inválido/);
 assert.equal(v("quizAssets").children.length,3);assert(!v("quizPlan").disabled);
 v("quizInstructions").value="Use refrão";await v("quizPlan").trigger("click");
 assert.deepEqual(planBody,{confirm_usage:true,roles:{a:"voice",b:"auto"},instructions:"Use refrão"});assert(v("quizRender").disabled);
 timers.shift()();await new Promise(resolve=>setImmediate(resolve));assert.equal(v("quizDuration").textContent,"5.00 s");
 // Import a video with pending manual edits; never save or rebuild the drafts.
 const body=v("quizTimeline").children[0].children[1];
 const length=body.children.find(n=>n.classes.has("quiz-cut-fields")).children[1].children[0];
 length.value="1.5";await length.trigger("input");
 assert.match(v("quizTimelineBar").children[0].textContent,/2.00 s/,"hold preserves minimum screen time");
 assert(!v("quizTimelineBar").children[0].classList.contains("pending"));
 length.value="2.1";await length.trigger("input");
 assert(v("quizTimelineBar").children[0].classList.contains("pending"),"out-of-range source cut is flagged");
 length.value="1.5";await length.trigger("input");
 v("quizTheme").value="arcade";await v("quizTheme").trigger("change");
 v("quizInstructions").value="Rascunho de instruções";
 const role=v("quizAssets").children[1].children[1];role.value="auto";
 v("quizBackgroundFile").files=[{name:"huge.mp4",size:301*1024*1024}];
 await v("quizBackgroundFile").trigger("change");
 assert.match(v("quizBackgroundError").textContent,/300 MB/);assert.equal(backgroundRequests,0);
 v("quizBackgroundFile").files=[{name:"invalid.mp4",size:100}];
 await v("quizBackgroundFile").trigger("change");
 assert.match(v("quizBackgroundError").textContent,/FFmpeg: arquivo inválido/);
 assert(!v("quizBackgroundUpload").disabled,"failed import can be retried");
 assert(v("quizBackgroundProgress").classList.contains("hidden"));
 v("quizBackgroundFile").files=[{name:"test.mp4",size:100}];
 await v("quizBackgroundFile").trigger("change");
 assert.equal(backgroundRequests,2);
 assert.equal(v("quizBackgroundError").textContent,"");
 assert.match(v("quizBackgroundStatus").textContent,/test.mp4.*sem áudio/);
 assert(!v("quizBackgroundControls").classList.contains("hidden"));
 assert.equal(v("quizTimeline").children[0].children[1],body,"timeline draft preserved");
 assert.equal(length.value,"1.5");
 assert.equal(v("quizTheme").value,"arcade");
 assert.equal(v("quizInstructions").value,"Rascunho de instruções");
 assert.equal(role.value,"auto");
 assert(v("quizBackgroundUpload").disabled,"no file remains selected on success");
 assert(v("quizBackgroundProgress").classList.contains("hidden"));

 v("quizBackgroundDim").value="85";await v("quizBackgroundDim").trigger("input");
 v("quizBackgroundBlur").value="8";await v("quizBackgroundBlur").trigger("input");
 v("quizBackgroundDynamic").checked=true;await v("quizBackgroundDynamic").trigger("input");
 v("quizBackgroundFile").files=[{name:"replacement.mp4",size:100}];
 await v("quizBackgroundFile").trigger("change");
 assert.match(v("quizBackgroundStatus").textContent,/replacement.mp4/);
 assert.equal(v("quizBackgroundDim").value,85);
 assert.equal(v("quizBackgroundBlur").value,8);
 assert.equal(v("quizBackgroundDynamic").checked,true);
 await v("quizBackgroundRemove").trigger("click");
 assert.match(v("quizBackgroundStatus").textContent,/Vídeo removido/);
 assert(v("quizBackgroundControls").classList.contains("hidden"));
 assert.equal(length.value,"1.5");
 v("quizBackgroundFile").files=[{name:"last.mp4",size:100}];
 await v("quizBackgroundFile").trigger("change");
 await v("quizRender").trigger("click");
 assert.equal(renderBody.background.dim,85);assert.equal(renderBody.background.blur,8);assert.equal(renderBody.background.dynamic,true);
 assert.deepEqual(renderBody.cuts,{INTRO:{asset:"a",start:0,length:1.5,hold:2}});assert.equal(renderBody.ticks,true);assert.equal(renderBody.theme,"arcade");
 assert.equal(v("quizRenderStage").textContent,"Na fila de renderização");
 assert.equal(v("quizRenderProgress").getAttribute("value"),undefined);
 assert(v("quizRender").disabled);
 const pendingTimeline=v("quizTimeline").children[0];
 timers.shift()();await new Promise(resolve=>setImmediate(resolve));
 assert.match(v("quizRenderPollWarning").textContent,/Tentando novamente/);
 timers.shift()();await new Promise(resolve=>setImmediate(resolve));
 assert.equal(v("quizRenderPollWarning").textContent,"");
 assert.equal(v("quizRenderPercent").textContent,"25% da etapa");
 assert.equal(v("quizRenderProgress").getAttribute("value"),"25");
 assert.match(v("quizRenderDetail").textContent,/75 de 300 quadros/);
 assert.match(v("quizRenderEta").textContent,/Restante da etapa: ~00:30/);
 assert.equal(v("quizTimeline").children[0],pendingTimeline,"polling doesn't rebuild the cuts");
 timers.shift()();await new Promise(resolve=>setImmediate(resolve));
 assert.equal(v("quizRenderStage").textContent,"Montando MP4");
 assert.equal(v("quizRenderProgress").getAttribute("value"),undefined,"mux is indeterminate");
 timers.shift()();await new Promise(resolve=>setImmediate(resolve));
 assert.equal(v("quizRenderStage").textContent,"Renderização concluída");
 assert.equal(v("quizRenderProgress").getAttribute("value"),"100");
 assert(!v("quizRender").disabled);
 
 // The ranking tab dispatches a real window event; switching must pause the quiz.
 let rankingPauses=0, rankingHides=0;
 v("quizVideo").pause=()=>{rankingPauses++;};
 assert(ctx.window.canOpenRanking());
 ctx.window.dispatchEvent(new Event("ranking-open"));
 assert.equal(rankingPauses,1,"opening Ranking pauses the Quiz video");
 ctx.window.rankingHide=()=>{rankingHides++;};
 await v("meaningType").trigger("click");assert(!v("meaningWorkspace").classList.contains("hidden"));
 assert.equal(rankingHides,1,"switching back hides the Ranking workspace");
});
