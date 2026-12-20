const {test} = require("node:test");
const assert = require("node:assert/strict");
const {moveIdea} = require("../static/kanban.js");

const columns = () => [
  {id:"ideas",cards:[{id:"a",notes:"Keep notes"},{id:"b"},{id:"c"}]},
  {id:"research",cards:[{id:"d"}]},
  {id:"done",cards:[]}
];

test("moves an idea to another column before a specific card",()=>{
  const board=columns();
  assert.equal(moveIdea(board,"a","research","d"),true);
  assert.deepEqual(board[0].cards.map(c=>c.id),["b","c"]);
  assert.deepEqual(board[1].cards.map(c=>c.id),["a","d"]);
  assert.equal(board[1].cards[0].notes,"Keep notes");
});
test("moves to an empty column and reorders within the same column",()=>{
  const board=columns();
  assert.equal(moveIdea(board,"c","ideas","a"),true);
  assert.deepEqual(board[0].cards.map(c=>c.id),["c","a","b"]);
  assert.equal(moveIdea(board,"a","done"),true);
  assert.deepEqual(board[2].cards.map(c=>c.id),["a"]);
  assert.equal(moveIdea(board,"c","ideas"),true);
  assert.deepEqual(board[0].cards.map(c=>c.id),["b","c"]);
});
test("invalid and self drops do not change data",()=>{
  const board=columns(), snapshot=JSON.stringify(board);
  for (const args of [["a","ideas","a"],["a","unknown"],["unknown","ideas"],["a","research","b"]])
    assert.equal(moveIdea(board,...args),false);
  assert.equal(JSON.stringify(board),snapshot);
});

test("board view creates and edits ideas and reloads persisted data",async()=>{
  const fs=require("node:fs"), vm=require("node:vm"), path=require("node:path");
  const html=fs.readFileSync(path.join(__dirname,"../static/index.html"),"utf8");
  const nodes=new Map();
  class Node {
    constructor(tag,attrs={}){
      this.tag=tag;this.id=attrs.id;this.children=[];this.listeners={};this.value="";this.open=false;
      this.classes=new Set((attrs.class||"").split(" "));
      this.classList={add:x=>this.classes.add(x),remove:x=>this.classes.delete(x),
        toggle:(x,on)=>on?this.classes.add(x):this.classes.delete(x)};
    }
    addEventListener(name,fn){(this.listeners[name]??=[]).push(fn);}
    async trigger(name,extra={}){for(const fn of this.listeners[name]||[])await fn({preventDefault(){},stopPropagation(){},...extra});}
    append(...nodes){this.children.push(...nodes);}
    replaceChildren(...nodes){this.children=nodes;}
    setAttribute(){}
    focus(){}
    showModal(){this.open=true;}
    close(){this.open=false;}
  }
  for(const [,tag,attrs] of html.matchAll(/<([a-z][a-z0-9-]*)([^>]*?)>/gi)){
    const fields=Object.fromEntries([...attrs.matchAll(/([\w-]+)="([^"]*)"/g)].map(m=>[m[1],m[2]]));
    if(fields.id)nodes.set(fields.id,new Node(tag,fields));
  }
  const nav=new Node("button");
  const n=id=>nodes.get(id);
  const all=(node,pred)=>[...(pred(node)?[node]:[]),...node.children.flatMap(c=>all(c,pred))];
  let stored={revision:0,columns:[{id:"first",name:"Ideias",cards:[]},{id:"second",name:"Pesquisa",cards:[]}]};
  const document={getElementById:n,querySelector:()=>nav};
  const ctx={document,crypto:require("node:crypto").webcrypto,
    Option:function(title,value){this.textContent=title;this.value=value;},
    el:(tag,css,text)=>{const node=new Node(tag,{class:css});node.textContent=text;return node;},
    api:async(path,options)=>{assert.equal(path,"kanban");if(options){stored=JSON.parse(options.body);stored.revision++;}return JSON.parse(JSON.stringify(stored));},
    window:{confirm:()=>true}
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../static/kanban.js"),"utf8"),ctx);
  const flush=()=>new Promise(resolve=>setImmediate(resolve));
  await nav.trigger("click");await flush();
  await n("kanbanAddColumn").trigger("click");
  n("kanbanTitle").value="Samples";
  await n("kanbanForm").trigger("submit");
  const newColumn=stored.columns[2];
  assert.equal(newColumn.name,"Samples");
  const add=all(n("kanbanBoard"),x=>x.textContent==="+ Adicionar ideia")[0];
  await add.trigger("click");
  n("kanbanTitle").value="Gotye";n("kanbanNotes").value="Luiz Bonfá";
  await n("kanbanForm").trigger("submit");
  assert.equal(stored.columns[0].cards[0].notes,"Luiz Bonfá");
  const idea=all(n("kanbanBoard"),x=>x.classes.has("kanban-title"))[0];
  await idea.trigger("click");
  n("kanbanColumn").value=newColumn.id;
  await n("kanbanForm").trigger("submit");
  assert.equal(stored.columns[0].cards.length,0);
  assert.equal(stored.columns[2].cards[0].title,"Gotye");
  n("kanbanSearch").value="nonexistent";await n("kanbanSearch").trigger("input");
  assert.equal(all(n("kanbanBoard"),x=>x.classes.has("kanban-item")).length,0);
  n("kanbanSearch").value="Bonfá";await n("kanbanSearch").trigger("input");
  assert.equal(all(n("kanbanBoard"),x=>x.classes.has("kanban-item")).length,1);
  await n("kanbanRefresh").trigger("click");await flush();
  assert.equal(all(n("kanbanBoard"),x=>x.classes.has("kanban-item")).length,1);
  await all(n("kanbanBoard"),x=>x.classes.has("kanban-title"))[0].trigger("click");
  await n("kanbanDelete").trigger("click");
  assert.equal(stored.columns[2].cards.length,0);
});
