"use strict";
const test=require("node:test"),assert=require("node:assert/strict");
const {state}=require("../static/cinematic.js");
test("HTML shares exact output clock and selects karaoke/translation without a second timeline",()=>{
  const m={fps:30,frames:120,duration:4,settings:{dim:40,dynamic:true},caption:{words_per_group:2},scenes:[{start:0,end:2,type:"narration"},{start:2,end:4,type:"music"}],
    cues:[{start:0,end:2,type:"narration",mode:"karaoke",words:[{start:0,end:.5},{start:.5,end:1},{start:1,end:2}]},{start:2,end:4,type:"music",mode:"classic",translation:"Português"}]};
  assert.equal(state(m,15).active,1);
  assert.equal(state(m,45).start,2);
  assert.equal(state(m,60).cue.translation,"Português");
  assert.equal(state(m,90).music,true);
  assert.ok(state(m,90).dim<state(m,30).dim);
  assert.ok(state(m,0).titleAlpha===0);
});

test("retention hook is fully present at frame zero and does not replace synchronized captions",()=>{
  const m={fps:30,frames:330,duration:11,settings:{dim:40,dynamic:true},caption:{words_per_group:2},
    scenes:[{start:0,end:3,type:"music"},{start:3,end:8,type:"narration"},{start:8,end:11,type:"music"}],
    cues:[{start:0,end:3,type:"music",mode:"classic",words:[],translation:"Tradução"},{start:3,end:6,type:"narration",mode:"classic",words:[]}],
    overlays:[{kind:"hook",start:0,end:3,text:"Você percebeu?"},{kind:"highlight",start:3,end:5.2,text:"muda de sentido"}]};
  assert.equal(state(m,0).overlay.text,"Você percebeu?");
  assert.equal(state(m,0).cue.translation,"Tradução");
  assert.equal(state(m,0).titleAlpha,0);
  assert.equal(state(m,90).overlay.kind,"highlight");
  assert.equal(state(m,160).overlay,undefined);
});
