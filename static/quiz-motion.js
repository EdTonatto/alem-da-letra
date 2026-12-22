"use strict";
const QuizMotion = (() => {
 const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
 const ease=x=>1-Math.pow(1-clamp(x),3);
 const make=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
 const level=(q,i,n)=>{const s=String(q.difficulty||"").toLowerCase();return /fácil|facil|easy/.test(s)?"easy":/difícil|dificil|hard/.test(s)?"hard":/médio|medio|medium/.test(s)?"medium":i===0?"easy":i===n-1?"hard":"medium"};
 const font=(node,text,normal,min,limit)=>{node.style.fontSize=Math.max(min,Math.min(normal,normal*limit/Math.max(limit,text.length)))+"px"};
 function captionGroups(words){
  const groups=[];let part=[],chars=0;
  for(const w of words){let len=String(w.text).length;if(part.length&&(part.length>=6||chars+len+1>43)){groups.push(part);part=[];chars=0;}part.push(w);chars+=len+1;}
  if(part.length)groups.push(part);return groups;
 }
 async function mount(host,model,{composite=false}={}){
  const root=make("div","qmotion "+(["rock","arcade","minimal"].includes(model.theme)?model.theme:"rock"));
  if(model.retention)root.classList.toggle("retention",true);
  const bg=make("div","qm-bg"),shade=make("div","qm-shade"),glow=make("div","qm-glow"),main=make("div","qm-main"),cap=make("div","qm-caption");
  root.append(bg,shade,glow,main);host.replaceChildren(root);
  const background=model.background;
  let bgVideo=null,disposed=false,lastFrame=0,lastPlaying=false;
  if(background){
   root.classList.toggle("video-background",true);bg.hidden=true;
   if(!composite){
    bgVideo=make("video","qm-video");
    bgVideo.muted=true;bgVideo.playsInline=true;bgVideo.loop=background.loop;bgVideo.preload="auto";
    styleVideo();
    // Inserting it before the shade keeps the same stacking order as export.
    root.insertBefore(bgVideo,shade);
    await new Promise((resolve,reject)=>{
     const cleanup=()=>{clearTimeout(timeout);bgVideo.removeEventListener("loadeddata",ready);bgVideo.removeEventListener("error",failed);};
     const ready=()=>{cleanup();resolve();},failed=()=>{cleanup();reject(Error("Não foi possível carregar o vídeo de fundo."));};
     const timeout=setTimeout(failed,30000);
     bgVideo.addEventListener("loadeddata",ready);bgVideo.addEventListener("error",failed);
     bgVideo.src=background.src;
    });
   }
  }
  function styleVideo(){
   if(!bgVideo)return;
   bgVideo.loop=background.loop;bgVideo.style.objectFit=background.fit;
   bgVideo.style.objectPosition=background.x+"% "+background.y+"%";
   bgVideo.style.filter="blur("+background.blur+"px)";
  }
  function updateBackground(options){
   if(!bgVideo||!options.enabled)return false;
   const offset=Math.min(background.frames-1,Math.max(0,Math.round(options.offset*model.fps)))/model.fps;
   const jump=offset!==background.offset||options.loop!==background.loop;
   Object.assign(background,options,{offset});
   styleVideo();seek(lastFrame,jump?false:lastPlaying);return true;
  }
  function syncBackground(t,playing=false){
   if(!bgVideo||disposed)return;
   const last=(background.frames-1)/model.fps,elapsed=background.offset+t;
   const target=background.loop?elapsed%background.duration:Math.min(last,elapsed);
   // Native video playback during preview avoids per-frame decoding overhead.
   // On pause, scrubbing or drift, reset to the audio timeline.
   const running=playing&&(background.loop||elapsed<last);
   if(!running)bgVideo.pause();
   if(Math.abs(bgVideo.currentTime-target)>(running?.14:.008))bgVideo.currentTime=target;
   if(running&&bgVideo.paused)bgVideo.play().catch(()=>{});
  }
  function pauseBackground(){lastPlaying=false;if(bgVideo)bgVideo.pause();}
  function dispose(){disposed=true;if(bgVideo){bgVideo.pause();bgVideo.removeAttribute("src");bgVideo.load();}}
  // Wait before the first frame rather than capturing the browser fallback font.
  if(document.fonts&&document.fonts.load){
   const loaded=await Promise.all([document.fonts.load("800 60px QuizOutfit","Qual é seu nível?"),document.fonts.load("800 60px QuizBarlow","Qual é seu nível?")]);
   if(loaded.some(list=>!list.length))throw Error("Não foi possível carregar as fontes locais do quiz.");
  }
  const imgs=model.images||{};
  await Promise.all(Object.values(imgs).map(src=>new Promise((ok,fail)=>{const im=new Image();im.onload=ok;im.onerror=()=>fail(Error("Imagem indisponível"));im.src=src})));
  const rows=model.rows,questions=model.questions, fps=model.fps, totalFrames=Math.round(model.duration*fps);
  let key=null,nodes={},rowIndex=0,captionKey=null,captionNodes=[];
  function renderScene(row,q,idx){
   main.replaceChildren();nodes={};captionKey=null;
   const header=make("div","qm-brand");header.append(make("span","","ALÉM DA LETRA ♫"),make("span","",q?String(idx+1).padStart(2,"0")+" / "+String(questions.length).padStart(2,"0"):"QUIZ MUSICAL"));
   if(!q){
    main.className="qm-intro";main.append(header);
    const isIntro=row.id==="INTRO",title=make("h1","",isIntro?model.title:"Qual é seu nível?");
    font(title,title.textContent,108,56,68);main.append(title);
    if(isIntro)main.append(make("p","",questions.length+" músicas. Teste seus conhecimentos!"));
    else{
     if(model.retention){
      const n=questions.length,tiers=[];
      for(let score=0;score<=n;score++){
       const label=score===n?"Fã de carteirinha":score/n>=.8?"Fã de verdade":score/n>=.5?"Ouvinte fiel":"O próximo desafio é seu";
       const last=tiers.at(-1);
       if(last?.label===label)last.end=score;else tiers.push({start:score,end:score,label});
      }
      tiers.reverse().forEach((tier,i)=>{const rank=make("div","qm-rank tier-"+Math.min(i,2));rank.append(make("strong","",tier.start===tier.end?tier.start+"/"+n:tier.start+"–"+tier.end+"/"+n),make("span","",tier.label));main.append(rank);});
     }else{
     const labels=questions.length===3?["Ouvinte casual","Fã de verdade","Fã hardcore"]:["Iniciante","Fã de música","Fã de verdade"];
     const scores=questions.length===3?[1,2,3]:[1,Math.max(1,Math.ceil(questions.length/2)),questions.length];
     scores.forEach((score,i)=>{if(i>0&&score===scores[i-1])return;const rank=make("div","qm-rank tier-"+i);rank.append(make("strong","",score+"/"+questions.length),make("span","",labels[i]));main.append(rank);});
     }
     main.append(make("p","","Comente sua pontuação e desafie seus amigos!"));
    }
    main.append(cap);nodes.intro=title;
   }else{
    main.className="qm-main";main.append(header);
    const progress=make("div","qm-progress");
    questions.forEach((_,i)=>progress.append(make("i",i<idx?"done":i===idx?"current":"")));
    const l=level(q,idx,questions.length),badge=make("div","qm-level "+l,({easy:"NÍVEL FÁCIL",medium:"NÍVEL MÉDIO",hard:"NÍVEL DIFÍCIL"})[l]);
    const title=make("div","qm-question",q.question);font(title,q.question,64,36,74);
    const count=make("div","qm-count"),waves=make("div","qm-wave");
    const bars=Array.from({length:30},()=>make("i"));waves.append(...bars);
    const options=make("div","qm-options"),cards=q.options.map((text,i)=>{
     const card=make("div","qm-option"),label=make("span","",text);font(label,text,41,26,44);
     card.append(make("span","qm-letter","ABCD"[i]),label);options.append(card);return card
    });
    const status=make("div","qm-status"),timer=make("div","qm-timer"),fill=make("i");timer.append(fill);
    main.append(progress,badge);if(model.retention&&idx===0)main.append(make("div","qm-challenge","ACERTE "+questions.length+" DE "+questions.length));main.append(title,waves,options,status,timer,cap,count);
    const coverSrc=imgs["cover-"+q.id];let cover=null;
    if(coverSrc){cover=make("img","qm-cover");cover.src=coverSrc;cover.hidden=true;waves.append(cover)}
    nodes={title,count,bars,cards,status,timer,fill,cover,waves};
   }
  }
  function updateCaption(row,local,duration){
   const delay=row.kind==="answer"?.25:0;
   cap.hidden=!model.captions||!row.text||!["voice","answer"].includes(row.kind)||local<delay||local>(row.cut_length??Math.max(0,duration-delay))+delay;
   if(cap.hidden)return;
   const words=model.karaoke!==false&&Array.isArray(row.caption_words)?row.caption_words:[];
   if(!words.length){
    if(captionKey!==row.id+"-plain"){cap.replaceChildren(make("span","",row.text||""));font(cap,row.text||"",43,30,66);captionKey=row.id+"-plain";}
    return;
   }
   // All decisions derive from the seek position; backwards seeking and export
   // must highlight the exact same word as the audio-clock preview.
   const groups=captionGroups(words);let groupIndex=0;
   for(let i=0;i<groups.length;i++)if(groups[i][0].start<=local+1e-7)groupIndex=i;
   const group=groups[groupIndex],nextKey=row.id+"-"+groupIndex;
   if(captionKey!==nextKey){
    captionNodes=group.map(w=>make("span","qm-caption-word",w.text));cap.replaceChildren(...captionNodes);
    font(cap,group.map(w=>w.text).join(" "),45,35,43);captionKey=nextKey;
   }
   let active=-1;
   group.forEach((w,i)=>{if(local+1e-7>=w.start&&local<w.end)active=i;});
   captionNodes.forEach((node,i)=>node.classList.toggle("active",i===active));
  }
  function seek(frame,playing=false){
   lastFrame=frame;lastPlaying=playing;
   const t=clamp(Math.floor(frame),0,totalFrames-1)/fps;
   if(!(rows[rowIndex].start<=t&&t<rows[rowIndex].end)){rowIndex=rows.findIndex(r=>r.start<=t&&t<r.end);if(rowIndex<0)rowIndex=rows.length-1}
   const row=rows[rowIndex],idx=questions.findIndex(q=>q.id===row.question),q=questions[idx],sceneKey=q?.id||row.id;
   if(sceneKey!==key){renderScene(row,q,idx);key=sceneKey;}
   if(!background){
    const src=imgs[q?"background-"+q.id:"global"]||imgs.global;
    bg.style.backgroundImage=src?"url("+JSON.stringify(src)+")":"none";
    bg.style.transform="scale("+(1+.035*(t%8)/8)+")";
   }else syncBackground(t,playing);
   glow.style.transform="translate("+Math.sin(t*.6)*70+"px,"+Math.cos(t*.4)*45+"px)";
   const local=t-row.start,duration=row.end-row.start;
   if(background){
    const mix=background.dynamic&&row.kind==="music"?Math.min(ease(local/.3),ease((duration-local)/.3)):0;
    const alpha=clamp((background.dim-20*mix)/100);
    shade.style.background="rgba(0,0,0,"+alpha+")";
   }
   updateCaption(row,local,duration);
   if(!q){nodes.intro.style.transform="translateY("+(1-ease(local/.55))*44+"px)";nodes.intro.style.opacity=String(ease(local/.4));return}
   const age=t-q.start,revealed=row.kind==="answer",overlayTimer=row.kind==="music"&&!!row.timer_over_music&&t+1e-7>=row.end-row.timer_over_music,timer=row.kind==="timer"||overlayTimer;
   const remaining=overlayTimer?Math.max(1,Math.min(3,Math.ceil(row.end-t-1e-7))):row.timer;
   nodes.title.style.opacity=String(model.retention?1:ease(age/.35));
   nodes.cards.forEach((card,i)=>{
    const entry=model.retention?1:ease((age-.1-i*.15)/.45),correct=i===q.correct_index,pulse=revealed&&correct?1+.045*Math.sin(Math.PI*clamp(local/.45)):1;
    card.classList.toggle("good",revealed&&correct);card.classList.toggle("bad",revealed&&!correct);
    card.style.opacity=String(entry*(revealed&&!correct?.32:1));
    card.style.transform="translateX("+(-65*(1-entry))+"px) scale("+pulse+")"
   });
   nodes.count.hidden=!timer;nodes.count.textContent=timer?String(remaining):"";
   nodes.count.style.transform="scale("+(1+.16*(1-ease(local/.35)))+")";
   nodes.status.textContent=revealed?"✓ RESPOSTA CORRETA":timer?(overlayTimer?"OUÇA E RESPONDA":"TEMPO PARA RESPONDER"):row.kind==="music"?"OUÇA E ESCOLHA":"PREPARE-SE";
   nodes.status.style.color=revealed?"#55f19b":"var(--secondary)";
   nodes.fill.style.transform="scaleX("+(timer?clamp(overlayTimer?(row.end-t)/3:(row.timer-local)/3):row.kind==="music"?clamp(1-local/duration):revealed?1:0)+")";
   if(nodes.cover){nodes.cover.hidden=!revealed;nodes.cover.style.opacity=String(ease(local/.4));nodes.waves.classList.toggle("show-cover",revealed)}
   const samples=row.wave||[],amplitude=samples[Math.min(samples.length-1,Math.floor(local*fps))]||0;
   nodes.bars.forEach((bar,i)=>{const amp=row.kind==="music"?clamp(amplitude*(.42+.58*Math.abs(Math.sin(i*.58+t*7))),.07,1):.12+.06*Math.abs(Math.sin(i*.4+t*2));bar.style.transform="scaleY("+amp+")"});
  }
  seek(0);return {seek,root,totalFrames,pauseBackground,dispose,updateBackground};
 }
 return {mount};
})();
