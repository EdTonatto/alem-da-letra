"use strict";
const QuizMotion = (() => {
 const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
 const ease=x=>1-Math.pow(1-clamp(x),3);
 const make=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
 const level=(q,i,n)=>{const s=String(q.difficulty||"").toLowerCase();return /fácil|facil|easy/.test(s)?"easy":/difícil|dificil|hard/.test(s)?"hard":/médio|medio|medium/.test(s)?"medium":i===0?"easy":i===n-1?"hard":"medium"};
 const font=(node,text,normal,min,limit)=>{node.style.fontSize=Math.max(min,Math.min(normal,normal*limit/Math.max(limit,text.length)))+"px"};
 async function mount(host,model){
  const root=make("div","qmotion "+(["rock","arcade","minimal"].includes(model.theme)?model.theme:"rock"));
  const bg=make("div","qm-bg"),shade=make("div","qm-shade"),glow=make("div","qm-glow"),main=make("div","qm-main"),cap=make("div","qm-caption");
  root.append(bg,shade,glow,main,cap);host.replaceChildren(root);
  const imgs=model.images||{};
  await Promise.all(Object.values(imgs).map(src=>new Promise((ok,fail)=>{const im=new Image();im.onload=ok;im.onerror=()=>fail(Error("Imagem indisponível"));im.src=src})));
  const rows=model.rows,questions=model.questions, fps=model.fps, totalFrames=Math.round(model.duration*fps);
  let key=null,nodes={},rowIndex=0;
  function renderScene(row,q,idx){
   main.replaceChildren();root.querySelector(".qm-cover")?.remove();nodes={};
   const header=make("div","qm-brand");header.append(make("span","","ALÉM DA LETRA ♫"),make("span","",q?String(idx+1).padStart(2,"0")+" / "+String(questions.length).padStart(2,"0"):"QUIZ MUSICAL"));
   if(!q){
    main.className="qm-intro";main.append(header);
    const isIntro=row.id==="INTRO",title=make("h1","",isIntro?model.title:"Qual é seu nível?");
    font(title,title.textContent,83,45,65);main.append(title);
    if(isIntro)main.append(make("p","",questions.length+" músicas. Teste seus conhecimentos!"));
    else{
     const labels=questions.length===3?["Ouvinte casual","Fã de verdade","Fã hardcore"]:["Iniciante","Fã de música","Fã de verdade"];
     const scores=questions.length===3?[1,2,3]:[1,Math.max(1,Math.ceil(questions.length/2)),questions.length];
     scores.forEach((score,i)=>{if(i>0&&score===scores[i-1])return;const rank=make("div","qm-rank");rank.append(make("strong","",score+"/"+questions.length),make("span","",labels[i]));main.append(rank);});
     main.append(make("p","","Comente sua pontuação e desafie seus amigos!"));
    }
    nodes.intro=title;
   }else{
    main.className="qm-main";main.append(header);
    const progress=make("div","qm-progress");
    questions.forEach((_,i)=>progress.append(make("i",i<idx?"done":i===idx?"current":"")));
    const l=level(q,idx,questions.length),badge=make("div","qm-level "+l,({easy:"NÍVEL FÁCIL",medium:"NÍVEL MÉDIO",hard:"NÍVEL DIFÍCIL"})[l]);
    const title=make("div","qm-question",q.question);font(title,q.question,61,33,80);
    const count=make("div","qm-count"),waves=make("div","qm-wave");
    const bars=Array.from({length:30},()=>make("i"));waves.append(...bars);
    const options=make("div","qm-options"),cards=q.options.map((text,i)=>{
     const card=make("div","qm-option"),label=make("span","",text);font(label,text,39,25,45);
     card.append(make("span","qm-letter","ABCD"[i]),label);options.append(card);return card
    });
    const status=make("div","qm-status"),timer=make("div","qm-timer"),fill=make("i");timer.append(fill);
    main.append(progress,badge,title,waves,options,status,timer,count);
    const coverSrc=imgs["cover-"+q.id];let cover=null;
    if(coverSrc){cover=make("img","qm-cover");cover.src=coverSrc;cover.hidden=true;root.append(cover)}
    nodes={title,count,bars,cards,status,timer,fill,cover};
   }
  }
  function seek(frame){
   const t=clamp(Math.floor(frame),0,totalFrames-1)/fps;
   if(!(rows[rowIndex].start<=t&&t<rows[rowIndex].end)){rowIndex=rows.findIndex(r=>r.start<=t&&t<r.end);if(rowIndex<0)rowIndex=rows.length-1}
   const row=rows[rowIndex],idx=questions.findIndex(q=>q.id===row.question),q=questions[idx],sceneKey=q?.id||row.id;
   if(sceneKey!==key){renderScene(row,q,idx);key=sceneKey;}
   const src=imgs[q?"background-"+q.id:"global"]||imgs.global;
   bg.style.backgroundImage=src?"url("+JSON.stringify(src)+")":"none";
   bg.style.transform="scale("+(1+.035*(t%8)/8)+")";
   glow.style.transform="translate("+Math.sin(t*.6)*70+"px,"+Math.cos(t*.4)*45+"px)";
   const local=t-row.start,duration=row.end-row.start;
   cap.hidden=!model.captions||!row.text||!["voice","answer"].includes(row.kind)||local<(row.kind==="answer"?.25:0)||local>(row.cut_length??duration)+(row.kind==="answer"?.25:0);
   cap.textContent=row.text||"";font(cap,cap.textContent,32,23,90);
   if(!q){nodes.intro.style.transform="translateY("+(1-ease(local/.55))*44+"px)";nodes.intro.style.opacity=String(ease(local/.4));return}
   const age=t-q.start,revealed=row.kind==="answer",timer=row.kind==="timer";
   nodes.title.style.opacity=String(ease(age/.35));
   nodes.cards.forEach((card,i)=>{
    const entry=ease((age-.1-i*.15)/.45),correct=i===q.correct_index,pulse=revealed&&correct?1+.045*Math.sin(Math.PI*clamp(local/.45)):1;
    card.classList.toggle("good",revealed&&correct);card.classList.toggle("bad",revealed&&!correct);
    card.style.opacity=String(entry*(revealed&&!correct?.32:1));
    card.style.transform="translateX("+(-65*(1-entry))+"px) scale("+pulse+")"
   });
   nodes.count.hidden=!timer;nodes.count.textContent=timer?String(row.timer):"";
   nodes.count.style.transform="scale("+(1+.16*(1-ease(local/.35)))+")";
   nodes.status.textContent=revealed?"✓ RESPOSTA CORRETA":timer?"TEMPO PARA RESPONDER":row.kind==="music"?"OUÇA E ESCOLHA":"PREPARE-SE";
   nodes.status.style.color=revealed?"#55f19b":"var(--secondary)";
   nodes.fill.style.transform="scaleX("+(timer?clamp((row.timer-local)/3):row.kind==="music"?clamp(1-local/duration):revealed?1:0)+")";
   if(nodes.cover){nodes.cover.hidden=!revealed;nodes.cover.style.opacity=String(ease(local/.4))}
   const samples=row.wave||[],amplitude=samples[Math.min(samples.length-1,Math.floor(local*fps))]||0;
   nodes.bars.forEach((bar,i)=>{const amp=row.kind==="music"?clamp(amplitude*(.42+.58*Math.abs(Math.sin(i*.58+t*7))),.07,1):.12+.06*Math.abs(Math.sin(i*.4+t*2));bar.style.transform="scaleY("+amp+")"});
  }
  seek(0);return {seek,root,totalFrames};
 }
 return {mount};
})();
