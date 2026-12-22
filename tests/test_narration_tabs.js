"use strict";
const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");

test("narration history is a subtab, preserves drafts and supports reuse",async()=>{
  const html=fs.readFileSync(path.join(__dirname,"../static/index.html"),"utf8");
  const nodes=[];
  class Node {
    constructor(tag,attrs={}){
      this.tag=tag;this.attrs=attrs;this.id=attrs.id;this.dataset={page:attrs["data-page"]};
      this.value=attrs.value||"";this.children=[];this.listeners={};
      this.classes=new Set((attrs.class||"").split(" "));
      this.classList={add:x=>this.classes.add(x),remove:x=>this.classes.delete(x),
        contains:x=>this.classes.has(x),toggle:(x,force)=>{const on=force??!this.classes.has(x);on?this.classes.add(x):this.classes.delete(x);return on;}};
    }
    addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
    async trigger(name){for(const fn of this.listeners[name]||[])await fn();}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    setAttribute(key,value){this.attrs[key]=value;}
    get options(){return this.children;}
  }
  for(const [,tag,attrs] of html.matchAll(/<([a-z][a-z0-9-]*)([^>]*?)>/gi)){
    nodes.push(new Node(tag,Object.fromEntries([...attrs.matchAll(/([\w-]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]))));
  }
  const ids=new Map(nodes.filter(n=>n.id).map(n=>[n.id,n]));
  assert.equal(ids.size,nodes.filter(n=>n.id).length);
  assert(!nodes.some(n=>n.dataset.page==="history"));
  assert(!ids.has("history"));
  const n=id=>ids.get(id);
  const document={getElementById:n,createElement:tag=>new Node(tag),
    querySelectorAll:sel=>nodes.filter(x=>sel===".page"?x.classList.contains("page"):x.dataset.page!==undefined)};
  const job={id:"1",kind:"tts",status:"done",title:"Saved narration",text:"Saved script",
    voice_id:"voice",voice_name:"Voice",model:"heygen-voice-1",language:"pt",speed:1,expressiveness:1,created_at:"2026-12-19"};
  let fail=false, deleted=false, confirmDelete=false;
  const ctx={document,window:{confirm:()=>confirmDelete,addEventListener(){},useNarrationForVideo:id=>{used=id;}},FormData,
    Option:function(text,value){return new Node("option",{value});},localStorage:{getItem:()=>null},
    fetch:async(path,options)=>{if(fail)throw new Error("offline");if(options?.method==="DELETE"){assert.equal(path,"/api/jobs/1");deleted=true;return {ok:true,json:async()=>({ok:true})};}return {ok:true,json:async()=>deleted?[]:[job]};}};
  let used;
  const source=fs.readFileSync(path.join(__dirname,"../static/app.js"),"utf8");
  const startup="counts();updateRanges();connect();poll();";
  assert(source.endsWith(startup+"\n"));
  vm.runInNewContext(source.replace(startup,""),ctx);
  const hidden=id=>n(id).classList.contains("hidden");
  const click=id=>n(id).trigger("click");
  const find=(node,text)=>node.textContent===text?node:node.children.map(c=>find(c,text)).find(Boolean);
  n("scriptInput").value="Unfinished draft";
  assert(!hidden("narrationCreatePanel"));
  assert(hidden("narrationHistoryPanel"));
  await click("narrationHistoryTab");
  assert(!hidden("narrationHistoryPanel"));
  assert(hidden("narrationCreatePanel"));
  assert.equal(n("narrationHistoryTab").attrs["aria-pressed"],"true");
  assert.equal(n("historyCount").textContent,1);
  assert.equal(n("scriptInput").value,"Unfinished draft");
  vm.runInContext('navigate("video");navigate("create")',ctx);
  assert(!hidden("narrationHistoryPanel"));
  await click("narrationCreateTab");
  assert.equal(n("scriptInput").value,"Unfinished draft");
  await click("narrationHistoryTab");
  await find(n("historyList"),"Usar no vídeo").trigger("click");
  assert.equal(used,"1");
  n("search").value="no match";await n("search").trigger("input");
  assert.equal(n("historyList").textContent,"Nenhum resultado.");
  n("search").value="saved";await n("search").trigger("input");
  await find(n("historyList"),"Reutilizar roteiro").trigger("click");
  assert(!hidden("narrationCreatePanel"));
  assert(hidden("narrationHistoryPanel"));
  assert.equal(n("scriptInput").value,job.text);
  fail=true;await click("narrationHistoryTab");
  assert.match(n("narrationHistoryError").textContent,/offline/);
  fail=false;await click("narrationHistoryTab");
  assert.equal(n("narrationHistoryError").textContent,"");
  await find(n("historyList"),"Excluir narração").trigger("click");
  assert(!deleted);
  confirmDelete=true;
  await find(n("historyList"),"Excluir narração").trigger("click");
  assert(deleted);
  assert.equal(n("historyCount").textContent,0);
  assert.equal(n("historyList").textContent,"Nenhum resultado.");
});
