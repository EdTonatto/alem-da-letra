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
      this.classes=new Set((attrs.class||"").split(" ").filter(Boolean));
      this.classList={add:x=>this.classes.add(x),remove:x=>this.classes.delete(x),contains:x=>this.classes.has(x),toggle:(x,force)=>{const on=force??!this.classes.has(x);on?this.classes.add(x):this.classes.delete(x);return on;}};
      if(attrs["data-video-step"]!==undefined)this.dataset.videoStep=attrs["data-video-step"];
      if(attrs["data-wizard-panel"]!==undefined)this.dataset.wizardPanel=attrs["data-wizard-panel"];
    }
    addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
    async click(){for(const fn of this.listeners.click||[])await fn();}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;if(this.tag==="select"&&nodes[0])this.value=nodes[0].value;}
    get options(){return this.children;}
    setAttribute(key,value){this.attrs[key]=value;}
    getAttribute(key){return this.attrs[key]??null;}
    removeAttribute(key){delete this.attrs[key];}
    querySelectorAll(){return [];}
    setCustomValidity(){}
    focus(){}
    pause(){}
    reset(){}
  }
  const nodes=[...html.matchAll(/<([a-z][a-z0-9-]*)([^>]*?)>/gi)].map(([,tag,attrs])=>new Node(tag,Object.fromEntries([...attrs.matchAll(/([\w-]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]))));
  const ids=new Map(nodes.filter(n=>n.attrs.id).map(n=>[n.attrs.id,n]));
  assert.equal(ids.size,nodes.filter(n=>n.attrs.id).length,"all ids unique");
  const v=id=>ids.get(id);
  const all=attr=>nodes.filter(n=>n.attrs[attr]!==undefined);
  const document={getElementById:v,querySelectorAll:sel=>all(sel.slice(1,-1)),querySelector:sel=>nodes.find(n=>n.attrs["data-page"]===sel.match(/"([^"]+)"/)?.[1])};
  const segments=[{type:"narration",start:0,end:3,output_start:0,output_end:3,music_start:0,music_track:"A",captions:[{start:0,end:3,text:"Fala"}]},{type:"music",start:10,end:15,output_start:3,output_end:8,music_start:10,music_track:"A",captions:[{start:0,end:5,text:"Original",translation_pt:"Tradução"}]}];
  const ready={id:"a",title:"Teste",artist:"Artista",status:"ready",message:"Pronto",duration:8,durations:{music:30,narration:3},timeline:{segments,notes:""},music_volume:.025,scene_images:{},visual_scenes:[],keep_narration_windows:true};
  const projects={a:ready,b:{...structuredClone(ready),id:"b",status:"done"}};
  const posts=[], confirmed=[];
  const api=async(url,options)=>{
    if(url==="video/projects")return Object.values(projects);
    if(url==="video/status")return {model:"test",configured:true,whisper:true,ffmpeg:true};
    if(url==="jobs")return [];
    const [, ,id,action]=url.split("/");
    if(action==="timeline"){
      const data=JSON.parse(options.body);posts.push(data);Object.assign(projects[id],data,{status:"ready"});
    }
    return structuredClone(projects[id]);
  };
  const storage=new Map();
  const ctx={document,window:{StudioCaptions:captions,confirm:msg=>{confirmed.push(msg);return true;}},localStorage:{getItem:k=>storage.get(k),setItem:(k,val)=>storage.set(k,val),removeItem:k=>storage.delete(k)},api,el:(tag,cls,text)=>{const n=new Node(tag,{class:cls});n.textContent=text;return n;},Option:function(text,value){return new Node("option",{value});},structuredClone,setTimeout,clearTimeout};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../static/video.js"),"utf8"),ctx);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  const hidden=id=>v(id).classList.contains("hidden");
  const panel=i=>all("data-wizard-panel")[i];
  await v("videoProjectsTab").click();await flush();
  assert(hidden("videoWorkspace"));assert(!hidden("videoProjectList"));
  await v("projectList").children[0].click();await flush();
  assert(!hidden("videoWorkspace"));assert(hidden("videoProjectList"));
  assert.equal(v("wizardTitle").textContent,"Timeline e cortes");
  assert(!panel(0).classList.contains("hidden"));assert(panel(1).classList.contains("hidden"));
  await v("wizardNext").click();v("sceneZoom").value="4";
  await v("wizardNext").click();v("captionText").value="0 | 3 | Fala revisada\n3 | 8 | [MÚSICA] Original || Tradução";
  await v("wizardNext").click();v("videoVolume").value="7";
  await v("wizardBack").click();assert.match(v("captionText").value,/Fala revisada/);
  await all("data-video-step")[1].click();assert.equal(v("sceneZoom").value,"4");
  await v("videoProjectsTab").click();await v("videoCreateTab").click();assert.equal(v("sceneZoom").value,"4");
  await all("data-video-step")[4].click();assert(hidden("wizardNext"));assert.equal(v("reviewCaptions").textContent,2);
  await v("saveTimeline").click();await flush();
  assert.equal(posts.length,1);assert.equal(posts[0].music_volume,.07);assert.equal(posts[0].scene_zoom_percent,4);
  assert.equal(v("wizardTitle").textContent,"Revisão e renderização");
  await v("videoProjectsTab").click();await flush();
  await v("projectList").children[1].click();await flush();
  assert.equal(confirmed.length,0);assert(!hidden("videoOutput"));
  await v("wizardBack").click();assert(hidden("videoOutput"));
  await v("newVideo").click();assert(hidden("videoWork"));assert(!hidden("videoEmpty"));
});
