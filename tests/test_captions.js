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

test("remove middle cut shifts subsequent output and preserves source cuts",()=>{
 const result=captions.editSegment(timeline,1,{remove:true});
 assert.equal(captions.flatten(result.timeline).duration,8);
 assert.equal(result.timeline.segments[1].start,10);
 assert.equal(result.timeline.segments[1].output_start,5);
 assert.equal(captions.format(captions.flatten(result.timeline).captions),"0 | 2.5 | Primeira frase\n2.5 | 5 | Segunda frase\n5 | 8 | Próxima frase");
 assert.equal(timeline.segments.length,3);
});
test("trim music preserves track, clips subtitles and reflows video",()=>{
 const t=structuredClone(timeline);t.segments[1].music_track="B";
 t.segments[1].captions[0].translation_pt="Tradução";
 const result=captions.editSegment(t,1,{from:1,to:2.5},{A:100,B:50});
 assert.equal(result.timeline.segments[1].start,43);
 assert.equal(result.timeline.segments[1].end,44.5);
 assert.equal(result.timeline.segments[1].music_start,43);
 assert.equal(result.timeline.segments[1].music_track,"B");
 assert.deepEqual(result.timeline.segments[1].captions[0],{start:0,end:1.5,text:"Trecho cantado",translation_pt:"Tradução"});
 assert.equal(result.timeline.segments[2].output_start,6.5);
 assert.equal(result.partialCaptions,1);
});
test("trim accelerated and padded narration applies correct source rate",()=>{
 const t={notes:"",segments:[{type:"narration",start:2,end:4.5,output_start:0,output_end:2,music_start:5,captions:[{start:0,end:2,text:"Fala"}]}]};
 const result=captions.editSegment(t,0,{from:.4,to:1.6},{A:20}).timeline.segments[0];
 assert.equal(result.start,2.5);assert.equal(result.end,4);
 assert.equal(result.output_end,1.2);assert.equal(result.music_start,5.4);
 const padded={notes:"",segments:[{type:"narration",start:2,end:3,output_start:0,output_end:2,music_start:5,captions:[]}]};
 const tail=captions.editSegment(padded,0,{from:0,to:1}).timeline.segments[0];
 assert.equal(tail.end,3);assert.equal(tail.output_end,1);
 assert.throws(()=>captions.editSegment(padded,0,{from:1,to:2}),/preservar/);
 assert.throws(()=>captions.editSegment(padded,0,{remove:true}),/pelo menos/);
});


test("shift source preserves the output window, captions, and selected track",()=>{
 const t=structuredClone(timeline);
 Object.assign(t.segments[1],{music_track:"B",output_start:5,output_end:8});
 const shifted=captions.shiftSource(t,1,42.135,60);
 assert.deepEqual(shifted.segments[1],{...t.segments[1],start:42.135,end:45.135,music_start:42.135});
 assert.deepEqual(captions.ranges(shifted),captions.ranges(t));
 assert.equal(t.segments[1].start,42);
 assert.throws(()=>captions.shiftSource(t,1,58,60),/limites/);
 assert.throws(()=>captions.shiftSource(t,1,-.1,60),/limites/);
 const voice=captions.shiftSource(t,0,4.25,30);
 assert.equal(voice.segments[0].start,4.25);
 assert.equal(voice.segments[0].end,9.25);
 assert.equal(voice.segments[0].music_start,t.segments[0].music_start);
 assert.deepEqual(captions.flatten(voice),captions.flatten(t));
});
