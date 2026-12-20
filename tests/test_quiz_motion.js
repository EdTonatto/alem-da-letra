"use strict";
const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
test("HTML quiz is deterministic across boundaries and backwards seeking",async()=>{
 class Element{
  constructor(tag){this.tag=tag;this.children=[];this.style={};this.hidden=false;this.className="";this.textContent="";this.classList={toggle:(c,on)=>{const classes=new Set(this.className.split(" "));on?classes.add(c):classes.delete(c);this.className=[...classes].join(" ");}}}
  append(...children){for(const child of children){child.parent=this;this.children.push(child)}}
  replaceChildren(...children){this.children=[];this.append(...children)}
  querySelector(c){if(this.className.split(" ").includes(c.slice(1)))return this;for(const child of this.children){const found=child.querySelector(c);if(found)return found}return null}
  remove(){this.parent.children=this.parent.children.filter(c=>c!==this)}
 }
 const ctx={document:{createElement:tag=>new Element(tag)},Image:class{set src(v){this.onload()}}};
 vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(__dirname,"../static/quiz-motion.js"),"utf8")+"\nthis.Motion=QuizMotion;",ctx);
 const stage=new Element("div");
 const model={title:"Quiz",fps:30,duration:7,theme:"rock",captions:true,karaoke:true,images:{},questions:[{id:"Q01",question:"Que música?",options:["Uma","Duas","Três"],correct_index:1,start:1,end:6}],
 rows:[{id:"INTRO",kind:"voice",start:0,end:1,text:"Vamos jogar",caption_words:[{text:"Vamos",start:0,end:.3},{text:"jogar",start:.53,end:.91}]},
 {id:"M",question:"Q01",kind:"music",start:1,end:2,wave:[.8]},
 ...[3,2,1].map((timer,i)=>({id:"T"+timer,question:"Q01",kind:"timer",timer,start:2+i,end:3+i})),
 {id:"A",question:"Q01",kind:"answer",start:5,end:6,text:"Resposta certa",caption_words:[{text:"Resposta",start:.25,end:.4},{text:"certa",start:.5,end:.82}]},
 {id:"OUTRO",kind:"voice",start:6,end:7,text:"Comente"}]};
 const motion=await ctx.Motion.mount(stage,model),root=motion.root;
 assert.ok(root.querySelector(".qm-intro"));
 assert.equal(root.querySelector(".active").textContent,"Vamos");
 motion.seek(18);assert.equal(root.querySelector(".active").textContent,"jogar");
 motion.seek(12);assert.equal(root.querySelector(".active"),null,"pause between spoken words");
 motion.seek(30);assert.equal(root.querySelector(".qm-question").textContent,"Que música?");
 assert.equal(root.querySelector(".good"),null);
 motion.seek(60);assert.equal(root.querySelector(".qm-count").textContent,"3");
 motion.seek(120);assert.equal(root.querySelector(".qm-count").textContent,"1");
 motion.seek(150);assert.equal(root.querySelector(".good").children[1].textContent,"Duas");assert.equal(root.querySelector(".qm-caption").hidden,true);
 motion.seek(160);assert.equal(root.querySelector(".qm-caption").hidden,false);
 assert.equal(root.querySelector(".active").textContent,"Resposta");
 const cap=root.querySelector(".qm-caption"),main=root.querySelector(".qm-main");
 assert.equal(cap.parent,main);assert.equal(main.children[main.children.indexOf(cap)-1].className,"qm-timer");
 motion.seek(168);assert.equal(root.querySelector(".active").textContent,"certa");
 motion.seek(160);assert.equal(root.querySelector(".active").textContent,"Resposta");
 motion.seek(45);assert.equal(root.querySelector(".good"),null);
 motion.seek(180);assert.equal(root.querySelector(".qm-intro").children[1].textContent,"Qual é seu nível?");
});
