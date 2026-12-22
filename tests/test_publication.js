"use strict";
const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const path=require("node:path");

test("publication page lists ready videos, saves metadata, downloads and removes entries",async()=>{
  const html=fs.readFileSync(path.join(__dirname,"../static/index.html"),"utf8");
  class Node{
    constructor(attrs={}){this.attrs=attrs;this.value="";this.children=[];this.files=[];this.listeners={};this.classes=new Set((attrs.class||"").split(" "));this.classList={toggle:(x,on)=>on?this.classes.add(x):this.classes.delete(x),contains:x=>this.classes.has(x)};}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    setAttribute(k,v){this.attrs[k]=v;}
    removeAttribute(k){delete this[k];}
    pause(){}
    load(){}
    addEventListener(k,fn){(this.listeners[k]??=[]).push(fn);}
    async trigger(k){for(const fn of this.listeners[k]||[])await fn({preventDefault(){}});}
  }
  const ids=new Map([...html.matchAll(/<([a-z][a-z0-9-]*)([^>]*?)>/gi)].map(([,tag,a])=>Object.fromEntries([...a.matchAll(/([\w-]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]))).filter(a=>a.id).map(a=>[a.id,new Node(a)]));
  const v=id=>ids.get(id), sidebar=new Node();
  let item={id:"abc",title:"Song",artist:"Artist",ready_at:"now",description:"",hashtags:"",cover:null};
  let copied="",page="",saved=0,deleted=false;
  const ctx={releaseLocalMedia:()=>()=>{},document:{getElementById:v,querySelector:()=>sidebar},window:{confirm:()=>true},navigate:p=>page=p,
    Option:function(text,value){this.textContent=text;this.value=value;},navigator:{clipboard:{writeText:async t=>copied=t}},FormData,
    el:(tag,cls,text)=>{const n=new Node({class:cls});n.textContent=text;return n;},
    api:async(path,options)=>{
      if(path==="kanban/tags")return [{id:"tag1",name:"Curiosidades"}];
      if(path==="video/ready")return item?[{...item}]:[];
      if(path==="video/projects/abc/output?ready_at=now"){assert.equal(options.method,"DELETE");deleted=true;item=null;return {ok:true};}
      assert.equal(path,"video/projects/abc/publication");
      if(options.method==="DELETE"){item=null;return {ok:true};}
      assert.equal(options.method,"PUT");saved++;
      item={...item,description:options.body.get("description"),hashtags:options.body.get("hashtags"),cover:"cover-a.jpg",tag_id:options.body.get("tag_id"),tag_name:"Curiosidades"};return {...item};
    }};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../static/publication.js"),"utf8"),ctx);
  await ctx.window.openReadyVideo("abc");
  assert.equal(page,"readyVideos");
  assert.equal(v("readyVideoTitle").textContent,"Song");
  assert.match(v("readyDownloadVideo").href,/abc\/files\/video.mp4\?download=true/);
  v("readyDescription").value="Descrição";v("readyHashtags").value="#song";v("readyTag").value="tag1";
  await v("copyReadyText").trigger("click");assert.equal(copied,"Descrição\n\n#song");
  await v("readyVideoForm").trigger("submit");
  assert.equal(saved,1);assert.equal(item.tag_id,"tag1");assert.equal(v("readySaveMessage").textContent,"Publicação salva.");
  assert(!v("readyCoverPreview").classList.contains("hidden"));
  assert.match(v("readyDownloadCover").href,/cover-a.jpg\?download=true/);
  await v("unmarkReadyVideo").trigger("click");
  assert(v("readyVideoDetails").classList.contains("hidden"));
  assert.equal(v("readyVideoList").textContent,"Nenhum vídeo marcado como pronto.");
  item={id:"abc",title:"Song",artist:"Artist",ready_at:"now",description:"",hashtags:"",cover:null};
  await ctx.window.openReadyVideo("abc");
  await v("deleteReadyVideo").trigger("click");
  assert(deleted);
  assert(v("readyVideoDetails").classList.contains("hidden"));
});
