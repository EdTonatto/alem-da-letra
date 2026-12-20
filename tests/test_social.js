"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
test("social publishing requires saved metadata, explicit consent and eligible platforms",async()=>{
  class Node{
    constructor(){this.checked=false;this.value="";this.children=[];this.listeners={};this.classList={toggle(){}};}
    replaceChildren(){this.children=[];}
    append(...nodes){this.children.push(...nodes);}
    addEventListener(name,fn){this.listeners[name]=fn;}
    async trigger(name){return this.listeners[name]?.({preventDefault(){}});}
  }
  const ids=new Map(),v=id=>{if(!ids.has(id))ids.set(id,new Node());return ids.get(id);};
  let posts=[],dirty=true;
  const ctx={document:{getElementById:v},window:{confirm:()=>true},el:(tag,cls,txt)=>Object.assign(new Node(),{textContent:txt}),clearTimeout,setTimeout,
    api:async(route,opts)=>{
      if(route==="social/status")return {youtube:{configured:true},instagram:{configured:true},tiktok:{configured:true}};
      if(opts?.method==="POST"){posts.push(JSON.parse(opts.body));return [];}
      return [];
    }};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../static/social.js"),"utf8"),ctx);
  ctx.window.socialPublication({id:"id",ready_at:"rev"},()=>dirty);
  await new Promise(r=>setImmediate(r));
  v("socialYoutube").checked=true;v("socialTiktok").checked=true;
  v("socialPrivacy").value="public";v("socialKids").value="false";v("socialAuthorized").checked=true;
  await v("socialForm").trigger("submit");
  assert.equal(posts.length,0);assert.match(v("socialError").textContent,/Salve/);
  dirty=false;v("socialAuthorized").checked=false;
  await v("socialForm").trigger("submit");assert.equal(posts.length,0);
  v("socialAuthorized").checked=true;
  await v("socialForm").trigger("submit");
  assert.deepEqual(posts,[{platforms:["youtube","tiktok"],confirm:true,privacy:"public",made_for_kids:false,ready_at:"rev"}]);
  assert.equal(v("socialAuthorized").checked,false);
});
