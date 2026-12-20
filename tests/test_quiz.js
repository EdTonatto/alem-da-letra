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
 let p={id:"q",title:"Teste",status:"ready",message:"Pronto",duration:5,quiz_assets:[],quiz_edits:{},quiz_gpt_configured:true,quiz_model:"test",quiz_roles:{},quiz_ticks:true,quiz_voice_gain:0,quiz_music_gain:0,quiz_schedule:[
  {id:"INTRO",kind:"voice",duration:2,image:"00_Abertura.png",text:"Olá"},
  ...[3,2,1].map(n=>({id:"T"+n,kind:"timer",duration:1,timer:n,image:"timer.png"}))]};
 let renderBody=null,planBody=null,imported=false,backgroundRequests=0;const timers=[];
 const ctx={document:{getElementById:v,querySelectorAll:()=>nodes.filter(n=>n.attrs["data-page"])},window:{confirm:()=>true},Option:function(t,value){this.textContent=t;this.value=value;},FormData:class{append(k,v){this[k]=v;}},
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
   if(route==="quiz/projects/q"){p={...p,quiz_edits:{INTRO:{asset:"a",start:0,length:2}},quiz_plan_notes:{INTRO:{status:"matched",note:"Teste"}}};return structuredClone(p);}
   if(route==="quiz/projects/q/render"){renderBody=JSON.parse(opt.body);p={...p,status:"rendering"};return structuredClone(p);}
   throw Error(route);
  }};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../static/quiz.js"),"utf8"),ctx);
 await v("quizType").trigger("click");
 assert(v("meaningWorkspace").classList.contains("hidden"));assert(!v("quizWorkspace").classList.contains("hidden"));
 v("quizKit").files=[{}];await v("quizImport").trigger("submit");assert(imported);
 assert.match(v("quizDuration").textContent,/pend/);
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
 await v("meaningType").trigger("click");assert(!v("meaningWorkspace").classList.contains("hidden"));
});
