const test = require("node:test");
const assert = require("node:assert/strict");
const captions = require("../static/captions.js");
const timeline = {notes:"Exemplo",segments:[
  {type:"narration",start:4,end:9,music_start:1,captions:[{start:0,end:2.5,text:"Primeira frase"},{start:2.5,end:5,text:"Segunda frase"}]},
  {type:"music",start:42,end:45,music_start:42,captions:[{start:0,end:3,text:"Trecho cantado"}]},
  {type:"narration",start:10,end:13,music_start:45,captions:[{start:0,end:3,text:"Próxima frase"}]}
]};
const text = "0 | 2.5 | Primeira frase\n2.5 | 5 | Segunda frase\n5 | 8 | [MÚSICA] Trecho cantado\n8 | 11 | Próxima frase";
test("global cumulative timestamps independent of source offsets",()=>{
 const flat=captions.flatten(timeline);
 assert.equal(flat.duration,11);
 assert.deepEqual(flat.captions.map(({start,end,type})=>[start,end,type]),[[0,2.5,"narration"],[2.5,5,"narration"],[5,8,"music"],[8,11,"narration"]]);
 assert.equal(captions.format(flat.captions),text);
});
test("round-trip preserves source cuts and caption text without marker",()=>{
 assert.deepEqual(captions.apply(timeline,text),timeline);
 assert.equal(captions.apply(timeline,text).segments[1].captions[0].text,"Trecho cantado");
});
test("tags, alternate spelling and text with a pipe",()=>{
 const t=captions.apply(timeline,"0 | 2,5 | [NARRAÇÃO] Olá\n5 | 8 | [MUSICA] A | B");
 assert.equal(t.segments[1].captions[0].text,"A | B");
 assert.equal(t.segments[0].captions[0].text,"Olá");
});
test("reject planned timestamps beyond actual video",()=>{
 assert.throws(()=>captions.apply(timeline,"0 | 105 | Frase"),/ultrapassa o fim real/);
});
test("reject crossing different source cuts or mismatched tag",()=>{
 assert.throws(()=>captions.apply(timeline,"4 | 6 | Frase"),/mudança de trecho/);
 assert.throws(()=>captions.apply(timeline,"5 | 8 | Frase"),/MÚSICA/);
 assert.throws(()=>captions.apply(timeline,"0 | 3 | [MÚSICA] Frase"),/Remova/);
});
test("reject overlaps, invalid timestamps and empty labels",()=>{
 assert.throws(()=>captions.parse("0 | 2 | Frase\n1 | 3 | Outra"),/sobrepor/);
 assert.throws(()=>captions.parse("0 | 0 | Frase"),/início/);
 assert.throws(()=>captions.parse("0 | abc | Frase"),/início/);
 assert.throws(()=>captions.parse("0 | 1 | [MÚSICA]"),/caracteres/);
});
test("blank input intentionally removes captions while preserving cuts",()=>{
 const output=captions.apply(timeline,"");
 assert.equal(output.segments.length,3);
 assert.ok(output.segments.every(s=>!s.captions.length));
 assert.equal(timeline.segments[1].captions.length,1);
});
test("floating-point boundaries stay consistent",()=>{
 const t={notes:"",segments:[{type:"music",start:.1,end:.8,music_start:0,captions:[{start:0,end:.7,text:"A"}]},{type:"narration",start:.5,end:1.4,music_start:0,captions:[{start:0,end:.9,text:"B"}]}]};
 assert.equal(captions.format(captions.flatten(t).captions),"0 | 0.7 | [MÚSICA] A\n0.7 | 1.6 | B");
 assert.deepEqual(captions.apply(t,captions.format(captions.flatten(t).captions)),t);
});

test("EDL output timestamps, not source durations, determine caption offsets",()=>{
 const t={notes:"",segments:[{type:"narration",start:0,end:.6,output_start:0,output_end:1,music_start:0,captions:[{start:0,end:.6,text:"Fala"}]},{type:"music",start:42,end:43,output_start:1,output_end:2,music_start:42,captions:[{start:0,end:1,text:"Letra"}]}]};
 assert.equal(captions.format(captions.flatten(t).captions),"0 | 0.6 | Fala\n1 | 2 | [MÚSICA] Letra");
 assert.equal(captions.flatten(t).duration,2);
 assert.throws(()=>captions.apply(t,"0.8 | 0.9 | Fala"),/narração já termina/);
 assert.deepEqual(captions.apply(t,"0 | 0.6 | Fala\n1 | 2 | [MÚSICA] Letra"),t);
});

test("bilingual music captions survive TXT and JSON round-trip in one cue",()=>{
 const t=captions.apply(timeline,"5 | 8 | [MÚSICA] Original line || Verso traduzido");
 const c=t.segments[1].captions[0];
 assert.deepEqual(c,{start:0,end:3,text:"Original line",translation_pt:"Verso traduzido"});
 const flat=captions.flatten(t);
 assert.equal(flat.captions[0].translation_pt,"Verso traduzido");
 assert.equal(captions.format(flat.captions),"5 | 8 | [MÚSICA] Original line || Verso traduzido");
 assert.deepEqual(captions.apply(t,captions.format(flat.captions)),t);
 assert.throws(()=>captions.parse("5 | 8 | [MÚSICA] Original line || "+"a".repeat(251)),/tradução/);
});
