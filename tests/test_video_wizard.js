"use strict";
const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const captions=require("../static/captions.js");

test("video project tabs and wizard keep draft settings, save and reopen",async()=>{
  const html=fs.readFileSync(path.join(__dirname,"../static/index.html"),"utf8");
  class Node{
    constructor(tag="div",attrs={}){
      this.tag=tag;this.attrs=attrs;this.children=[];this.value=attrs.value||"";this.files=[];this.dataset={};this.style={};this.listeners={};
      this.readyState=1;this.paused=true;this.currentTime=0;this.duration=30;this.playbackRate=1;
      this.classes=new Set((attrs.class||"").split(" ").filter(Boolean));
      this.classList={add:x=>this.classes.add(x),remove:x=>this.classes.delete(x),contains:x=>this.classes.has(x),toggle:(x,force)=>{const on=force??!this.classes.has(x);on?this.classes.add(x):this.classes.delete(x);return on;}};
      if(attrs["data-source-nudge"]!==undefined)this.dataset.sourceNudge=attrs["data-source-nudge"];
      if(attrs["data-video-step"]!==undefined)this.dataset.videoStep=attrs["data-video-step"];
      if(attrs["data-wizard-panel"]!==undefined)this.dataset.wizardPanel=attrs["data-wizard-panel"];
      if(attrs["data-input-step"]!==undefined)this.dataset.inputStep=attrs["data-input-step"];
      if(attrs["data-input-panel"]!==undefined)this.dataset.inputPanel=attrs["data-input-panel"];
    }
    addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
    async trigger(name,event={}){for(const fn of this.listeners[name]||[])await fn(event);}
    async click(){await this.trigger("click");}
    get willValidate(){return ["input","select","textarea"].includes(this.tag)&&!this.disabled;}
    checkValidity(){
      if(!this.willValidate)return true;
      return !this.customError&&(!this.required||(this.attrs.type==="file"?!!this.files.length:this.attrs.type==="checkbox"?!!this.checked:!!this.value));
    }
    reportValidity(){this.reported=true;return this.checkValidity();}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;if(this.tag==="select"&&nodes[0])this.value=nodes[0].value;}
    get options(){return this.children;}
    setAttribute(key,value){this.attrs[key]=value;}
    getAttribute(key){return this.attrs[key]??null;}
    removeAttribute(key){delete this.attrs[key];}
    querySelectorAll(){return [];}
    setCustomValidity(message){this.customError=message;}
    focus(){}
    play(){this.paused=false;return Promise.resolve();}
    pause(){this.paused=true;}
    reset(){}
  }
  const nodes=[...html.matchAll(/<([a-z][a-z0-9-]*)([^>]*?)>/gi)].map(([,tag,attrs])=>new Node(tag,Object.fromEntries([...attrs.matchAll(/([\w-]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]))));
  const ids=new Map(nodes.filter(n=>n.attrs.id).map(n=>[n.attrs.id,n]));
  assert.equal(ids.size,nodes.filter(n=>n.attrs.id).length,"all ids unique");
  const v=id=>ids.get(id);
  const all=attr=>nodes.filter(n=>n.attrs[attr]!==undefined);
  const document={getElementById:v,querySelectorAll:sel=>all(sel.slice(1,-1)),querySelector:sel=>nodes.find(n=>n.attrs["data-page"]===sel.match(/"([^"]+)"/)?.[1])};
  const segments=[{type:"narration",start:0,end:3,output_start:0,output_end:3,music_start:0,music_track:"A",captions:[{start:0,end:3,text:"Fala"}]},{type:"music",start:10,end:15,output_start:3,output_end:8,music_start:10,music_track:"B",captions:[{start:0,end:5,text:"Original",translation_pt:"Tradução"}]}];
  const ready={id:"a",title:"Teste",artist:"Artista",status:"ready",message:"Pronto",duration:8,durations:{music:30,music_b:30,narration:3},timeline:{segments,notes:""},music_volume:.025,scene_images:{},background:"background.jpg",background_priority:"clip",use_music_clips:true,music_tracks:[{id:"A",name:"Clip",clip:"music.clip.mp4"},{id:"B",name:"Faixa B"}],visual_scenes:[{key:"narration:0.000000:3.000000",type:"narration",start:0,end:3,music_track:"A"}],keep_narration_windows:true};
  const projects={a:ready,b:{...structuredClone(ready),id:"b",status:"done"}};
  const posts=[], creations=[], confirmed=[], marked=[], published=[];
  const api=async(url,options)=>{
    if(url==="video/projects"&&options?.method==="POST"){creations.push(options.body);return ready;}
    if(url==="kanban/tags")return [{id:"tag1",name:"Curiosidades"}];
    if(url==="video/projects")return Object.values(projects);
    if(url==="video/status")return {model:"test",configured:true,whisper:true,ffmpeg:true};
    if(url==="jobs")return [];
    if(url==="media/jobs")return [{id:"library-id",title:"Downloaded clip",format:"mp4",status:"done"}];
    const [, ,id,action]=url.split("/");
    if(action==="publication?tag_id=tag1"){marked.push(id);return {id};}
    if(action==="timeline"){
      const data=JSON.parse(options.body);posts.push(data);Object.assign(projects[id],data,{status:"ready"});
    }
    return structuredClone(projects[id]);
  };
  const storage=new Map();
  class FormDataMock{
    constructor(){this.entries=[];}
    append(key,val){this.entries.push([key,val]);}
    get(key){return this.entries.find(([k])=>k===key)?.[1];}
    getAll(key){return this.entries.filter(([k])=>k===key).map(([,val])=>val);}
  }
  const ctx={navigate:()=>{},FormData:FormDataMock,document,window:{StudioCaptions:captions,openReadyVideo:async id=>published.push(id),confirm:msg=>{confirmed.push(msg);return true;}},localStorage:{getItem:k=>storage.get(k),setItem:(k,val)=>storage.set(k,val),removeItem:k=>storage.delete(k)},api,el:(tag,cls,text)=>{const n=new Node(tag,{class:cls});n.textContent=text;return n;},Option:function(text,value){return new Node("option",{value});},structuredClone,setTimeout,clearTimeout};
  for(const id of ["videoTitle","videoArtist","musicFile"])v(id).required=true;
  v("analysisMode").value="auto";
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../static/video.js"),"utf8"),ctx);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  const hidden=id=>v(id).classList.contains("hidden");
  const panel=i=>all("data-wizard-panel")[i];
  // Creation wizard: a direct jump cannot bypass earlier required fields.
  assert.equal(v("inputWizardProgress").textContent,"Etapa 1 de 4");
  await all("data-input-step")[3].click();
  assert(v("videoTitle").reported);assert(!hidden("inputWizardNext"));
  v("videoTitle").value="Nova música";v("videoArtist").value="Novo artista";
  await v("inputWizardNext").click();
  assert.equal(v("inputWizardProgress").textContent,"Etapa 2 de 4");
  await v("inputWizardNext").click();assert(v("videoScript").reported);
  v("videoScript").value="Roteiro de teste";
  // Enter on an intermediate stage advances but never creates a paid project.
  await v("videoForm").trigger("submit",{preventDefault(){}});
  assert.equal(creations.length,0);
  assert.equal(v("inputWizardTitle").textContent,"Arquivos de áudio e fundo");
  await v("inputWizardNext").click();assert(v("musicFile").reported);
  const music={name:"music.mp4"},voice={name:"voice.wav"},extra={name:"music-b.wav"};
  v("useMusicClips").checked=true;
  v("musicFile").files=[music];v("narrationFile").files=[voice];v("extraMusic").files=[extra];
  await v("musicFile").trigger("change");assert(!hidden("useMusicClipsRow"));
  await v("inputWizardBack").click();assert.equal(v("videoScript").value,"Roteiro de teste");
  await v("inputWizardNext").click();assert.equal(v("musicFile").files[0],music);
  await v("inputWizardNext").click();assert.equal(v("inputWizardProgress").textContent,"Etapa 4 de 4");
  assert.equal(v("inputReviewMusic").textContent,"music.mp4 · music-b.wav");
  assert.match(v("inputReviewBackground").textContent,/Videoclipe sincronizado/);
  v("backgroundFile").files=[{name:"cover.jpg"}];
  await v("backgroundFile").trigger("change");
  assert.equal(v("inputBackgroundPriority").value,"background");
  assert(v("inputBackgroundPriority").disabled);
  assert(!hidden("prepareVideo"));assert(hidden("inputWizardNext"));
  await v("videoForm").trigger("submit",{preventDefault(){}});assert(v("videoConfirm").reported);
  assert.equal(creations.length,0);
  v("videoConfirm").checked=true;
  await v("videoForm").trigger("submit",{preventDefault(){}});await flush();
  assert.equal(creations.length,1);assert.equal(creations[0].get("music"),music);
  assert.equal(creations[0].get("narration"),voice);assert.deepEqual(creations[0].getAll("extra_music"),[extra]);
  assert.equal(creations[0].get("confirm_usage"),"true");
  assert.equal(creations[0].get("use_music_clips"),"true");
  assert.equal(creations[0].get("background_priority"),"background");
  v("backgroundFile").files=[];await v("backgroundFile").trigger("change");
  // Manual mode keeps script and API confirmation optional; saved narration
  // does not require a fresh upload.
  await v("newVideo").click();
  v("analysisMode").value="manual";await v("analysisMode").trigger("change");
  v("videoScript").value="";v("videoConfirm").checked=false;
  v("narrationFile").files=[];v("narrationChoice").value="saved-narration";
  await v("narrationChoice").trigger("change");
  await all("data-input-step")[3].click();
  assert.equal(v("inputWizardProgress").textContent,"Etapa 4 de 4");
  await v("videoForm").trigger("submit",{preventDefault(){}});await flush();
  assert.equal(creations.length,2);assert.equal(creations[1].get("automatic"),"false");
  assert.equal(creations[1].get("narration_job"),"saved-narration");
  assert.equal(creations[1].get("confirm_usage"),"false");
  await v("newVideo").click();
  await ctx.window.useMediaForVideo("library-id");
  assert.equal(v("libraryMusic").value,"library-id");
  assert(hidden("musicUpload"));assert(!v("musicFile").required);
  v("musicFile").files=[];v("narrationFile").files=[voice];
  v("analysisMode").value="manual";await v("analysisMode").trigger("change");
  await all("data-input-step")[3].click();
  assert.match(v("inputReviewMusic").textContent,/Downloaded clip.mp4/);
  await v("videoForm").trigger("submit",{preventDefault(){}});await flush();
  assert.equal(creations.length,3);assert.equal(creations[2].get("music_library_id"),"library-id");
  assert.equal(creations[2].get("music"),undefined);
  await v("newVideo").click();
  assert.equal(v("inputWizardProgress").textContent,"Etapa 1 de 4");
  await v("videoProjectsTab").click();await flush();
  assert(hidden("videoWorkspace"));assert(!hidden("videoProjectList"));
  await v("projectList").children[0].click();await flush();
  assert(!hidden("videoWorkspace"));assert(hidden("videoProjectList"));
  assert.equal(v("wizardTitle").textContent,"Timeline e cortes");
  assert(!panel(0).classList.contains("hidden"));assert(panel(1).classList.contains("hidden"));
  // Segment previews stop at source endpoints, not at the end of the file.
  const musicPlayer=v("musicPreview"), voicePlayer=v("narrationPreview");
  const clickBlock=i=>v("timelineVisual").children[i].click();
  await clickBlock(1);assert.equal(musicPlayer.currentTime,10);assert(!musicPlayer.paused);
  assert.equal(v("musicPreviewTrack").value,"B");assert.match(musicPlayer.src,/music_b\.wav$/);
  assert(!hidden("sampleSourceEdit"));
  assert.equal(Number(v("sampleSourceStart").value),10);
  await all("data-source-nudge")[3].click();
  assert.equal(Number(v("sampleSourceStart").value),10.1);
  await v("sampleListenCut").click();assert.equal(musicPlayer.currentTime,10.1);
  assert.equal(JSON.parse(v("timelineJson").value).segments[1].start,10);
  await v("sampleMoveCut").click();
  let shifted=JSON.parse(v("timelineJson").value);
  assert.equal(shifted.segments[1].start,10.1);
  assert.equal(shifted.segments[1].end,15.1);
  assert.equal(shifted.segments[1].output_start,3);
  assert.equal(shifted.segments[1].output_end,8);
  assert.equal(shifted.segments[1].captions[0].translation_pt,"Tradução");
  assert(!hidden("manualEditNotice"));
  await v("undoSegmentEdit").click();
  assert.equal(JSON.parse(v("timelineJson").value).segments[1].start,10);
  await clickBlock(1);

  musicPlayer.currentTime=14.9;await musicPlayer.trigger("timeupdate");assert(!musicPlayer.paused);
  musicPlayer.currentTime=15.02;await musicPlayer.trigger("timeupdate");assert(musicPlayer.paused);assert.equal(musicPlayer.currentTime,15);
  await clickBlock(0);assert.equal(voicePlayer.currentTime,0);assert(!voicePlayer.paused);
  voicePlayer.currentTime=3.01;await voicePlayer.trigger("timeupdate");assert(voicePlayer.paused);assert.equal(voicePlayer.currentTime,3);
  // Changing selection while metadata is loading must not restart old audio.
  musicPlayer.readyState=0;await clickBlock(1);await clickBlock(0);
  musicPlayer.readyState=1;await musicPlayer.trigger("loadedmetadata");
  assert(musicPlayer.paused);assert(!voicePlayer.paused);
  await clickBlock(1);assert(voicePlayer.paused);assert(!musicPlayer.paused);
  musicPlayer.currentTime=15.01;await new Promise(resolve=>setTimeout(resolve,60));
  assert(musicPlayer.paused);assert.equal(musicPlayer.currentTime,15);
  await clickBlock(1);assert(!musicPlayer.paused);
  await v("wizardNext").click();assert(musicPlayer.paused);v("sceneZoom").value="4";
  v("framingMode").value="manual";await v("framingMode").trigger("change");
  const find=(node,text)=>node.textContent===text?node:node.children.map(x=>find(x,text)).find(Boolean);
  assert(v("backgroundPriority").disabled);
  v("backgroundPriority").value="background";await v("backgroundPriority").trigger("change");
  assert(find(v("sceneImages"),"Imagem geral"));
  v("backgroundPriority").value="clip";await v("backgroundPriority").trigger("change");
  assert(find(v("sceneImages"),"Imagem geral"));
  assert.equal(v("backgroundPriority").value,"background");
  await v("wizardNext").click();v("captionText").value="0 | 3 | Fala revisada\n3 | 8 | [MÚSICA] Original || Tradução";
  v("captionMode").value="karaoke";await v("captionMode").trigger("change");v("captionMusicMode").value="pop";await v("captionMusicMode").trigger("change");v("captionColor").value="#ffcc00";v("captionWords").value="4";
  await v("wizardNext").click();v("videoVolume").value="7";
  await v("wizardBack").click();assert.match(v("captionText").value,/Fala revisada/);
  await all("data-video-step")[1].click();assert.equal(v("sceneZoom").value,"4");
  await v("videoProjectsTab").click();await v("videoCreateTab").click();assert.equal(v("sceneZoom").value,"4");
  await all("data-video-step")[4].click();assert(hidden("wizardNext"));assert.equal(v("reviewCaptions").textContent,2);
  await v("saveTimeline").click();await flush();
  assert.equal(posts.length,1);assert.equal(posts[0].caption_settings.mode,"karaoke");assert.equal(posts[0].caption_settings.music_mode,"pop");assert.equal(posts[0].caption_settings.highlight,"#ffcc00");assert.equal(posts[0].caption_settings.words_per_group,4);assert.equal(posts[0].music_volume,.07);assert.equal(posts[0].scene_zoom_percent,4);assert.equal(posts[0].framing_mode,"manual");assert.equal(posts[0].background_priority,"background");
  assert.equal(v("wizardTitle").textContent,"Revisão e renderização");
  await v("videoProjectsTab").click();await flush();
  await v("projectList").children[1].click();await flush();
  assert.equal(confirmed.length,0);assert(!hidden("videoOutput"));
  assert(!v("markReadyVideo").disabled);
  const oldVolume=v("videoVolume").value;
  v("videoVolume").value="25";await v("videoVolume").trigger("input");
  assert(v("markReadyVideo").disabled);await v("markReadyVideo").click();assert.equal(marked.length,0);
  v("videoVolume").value=oldVolume;await v("videoVolume").trigger("input");
  v("markReadyTag").value="tag1";await v("markReadyTag").trigger("change");await v("markReadyVideo").click();assert.deepEqual(marked,["b"]);assert.deepEqual(published,["b"]);
  await v("wizardBack").click();assert(hidden("videoOutput"));
  await v("newVideo").click();assert(hidden("videoWork"));assert(!hidden("videoEmpty"));
});
