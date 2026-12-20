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
