"use strict";
(function(global){
  const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
  const ease=x=>{x=clamp(x);return x*x*(3-2*x);};
  function state(model,frame){
    const time=clamp(frame,0,model.frames-1)/model.fps;
    const cue=model.cues.find(c=>c.start<=time&&time<c.end);
    const scene=model.scenes.find(s=>s.start<=time&&time<s.end);
    const music=scene?.type==="music";
    let intensity=music?1:0;
    if(scene){const edge=.3;
      const i=model.scenes.indexOf(scene),prev=model.scenes[i-1],next=model.scenes[i+1];
      if(prev&&prev.type!==scene.type&&time-scene.start<edge)intensity=music?ease((time-scene.start)/edge):1-ease((time-scene.start)/edge);
      if(next&&next.type!==scene.type&&scene.end-time<edge)intensity=music?ease((scene.end-time)/edge):1-ease((scene.end-time)/edge);
    }
    const words=cue?.words||[],active=words.findIndex(w=>w.start<=time&&time<w.end);
    let index=active;
    if(index<0){index=words.findIndex(w=>w.start>time)-1;if(index<0||!words.length)index=0;if(words.length&&time>=words.at(-1).end)index=words.length-1;}
    const groupSize=cue?.mode==="word"?1:model.caption.words_per_group;
    const start=Math.floor(Math.max(0,index)/groupSize)*groupSize;
    const overlay=(model.overlays||[]).find(o=>o.start<=time&&time<o.end);
    const hasHook=(model.overlays||[]).some(o=>o.kind==="hook");
    const titleAlpha=hasHook?0:ease(time/.35)*(1-ease((time-3.0)/.65));
    return {time,scene,cue,active,start,groupSize,music,intensity,titleAlpha,overlay,dim:model.settings.dim/100*(model.settings.dynamic?1-.45*intensity:1)};
  }
  async function mount(container,model){
    const make=(tag,cls,parent,txt)=>{const n=document.createElement(tag);n.className=cls;if(txt!=null)n.textContent=txt;parent.appendChild(n);return n;};
    container.replaceChildren();
    const root=make("div","cinema-root cinema-"+model.settings.theme,container);
    root.style.setProperty("--highlight",model.caption.highlight);
    root.style.setProperty("--caption-size",model.caption.size+"px");
    root.style.setProperty("--speech-font",model.caption.font==="Arial"?"CinemaOutfit":model.caption.font);
    const shade=make("div","cinema-shade",root);
    const head=make("div","cinema-head",root);
    make("span","cinema-brand",head,"ALÉM DA LETRA");
    const track=make("span","cinema-track",head,model.title);
    const progress=make("div","cinema-progress",root),fill=make("i","",progress);
    const title=make("div","cinema-title",root);
    make("div","cinema-title-name",title,model.title);
    make("div","cinema-artist",title,model.artist);
    const editorial=make("div","cinema-editorial",root);
    const editorialText=make("div","cinema-editorial-text",editorial);
    const editorialArtist=make("div","cinema-editorial-artist",editorial,model.artist);
    let ab=null;
    if(model.sample){
      root.classList.add("cinema-sample");
      title.style.display="none";
      const layout=make("section","sample-layout",root);
      const kicker=make("div","sample-kicker",layout,"DE ONDE VEIO ESSE SOM?");
      const label=make("div","sample-beat",layout,"");
      function card(slot,meta){
        const panel=make("div","sample-record sample-"+slot.toLowerCase(),layout);
        const disc=make("div","sample-disc",panel);
        make("div","sample-disc-label",disc,slot);
        const copy=make("div","sample-copy",panel);
        const role=make("div","sample-role",copy,slot==="A"?"A · HIT / VERSÃO":"B · ORIGEM / COMPARAÇÃO");
        const name=make("div","sample-song",copy,meta.title);
        const artist=make("div","sample-artist",copy,meta.artist);
        const year=make("div","sample-year",copy,meta.year==null?"":String(meta.year));
        return {panel,disc,role,name,artist,year};
      }
      const a=card("A",model.sample.a), b=card("B",model.sample.b);
      const connector=make("div","sample-connection",layout,"");
      const relation={sample:"SAMPLE",interpolation:"INTERPOLAÇÃO",comparison:"COMPARAÇÃO",cover:"VERSÃO / COVER"}[model.sample.relationship];
      ab={layout,kicker,label,a,b,connector,relation};
    }
    const wave=make("div","cinema-wave",root);
    const bars=Array.from({length:25},()=>make("i","",wave));
    const cap=make("div","cinema-caption",root);
    const line=make("div","cinema-line",cap),translation=make("div","cinema-translation",cap);
    let key="",spans=[];
    if(document.fonts)await Promise.all([document.fonts.load("800 100px CinemaBarlow"),document.fonts.load("600 56px CinemaOutfit")]);
    function seek(frame){
      frame=clamp(Math.floor(frame),0,model.frames-1);
      const s=state(model,frame),c=s.cue;
      shade.style.opacity=s.dim;
      fill.style.transform="scaleX("+clamp(s.time/model.duration)+")";
      title.style.opacity=s.titleAlpha;title.style.transform="translate(-50%,-50%) translateY("+((1-s.titleAlpha)*22)+"px)";
      track.style.opacity=1-s.titleAlpha;
      editorial.style.display=s.overlay?"block":"none";
      if(s.overlay){
        editorial.dataset.kind=s.overlay.kind;
        editorialText.textContent=s.overlay.text;
        const local=s.time-s.overlay.start, left=s.overlay.end-s.time;
        // The hook is legible on frame zero; only later highlights animate in.
        const alpha=s.overlay.kind==="hook"?1:ease(local/.12)*(1-ease((.18-left)/.18));
        editorial.style.opacity=alpha;
        editorial.style.transform="translate(-50%,-50%) scale("+(s.overlay.kind==="hook"?1:0.96+.04*ease(local/.18))+")";
      }
      if(ab){
        const scene=s.scene,beat=scene?.sample_beat||"intro",revealed=!!scene?.sample_revealed;
        const active=s.music&&scene?.sample_exclusive!==false?scene.music_track:null;
        const local=scene?Math.max(0,s.time-scene.start):0;
        const opening=!!model.sample_hook&&s.time<Math.min(4,model.scenes[0]?.end??4);
        ab.kicker.textContent=opening?model.sample_hook:"DE ONDE VEIO ESSE SOM?";
        ab.layout.classList.toggle("sample-hook",opening);
        ab.label.textContent=({intro:"ESCUTE E DESCUBRA",hit:"OUÇA A FAIXA A",reveal:"A ORIGEM REVELADA",compare:active?"COMPARE · FAIXA "+active:"COMPARAÇÃO A / B",story:ab.relation})[beat];
        ab.a.panel.classList.toggle("sample-playing",active==="A");ab.b.panel.classList.toggle("sample-playing",active==="B");
        ab.b.panel.classList.toggle("sample-hidden",!revealed);
        ab.b.name.textContent=revealed?model.sample.b.title:"Qual é a origem?";
        ab.b.artist.textContent=revealed?model.sample.b.artist:"";
        ab.b.year.textContent=revealed&&model.sample.b.year!=null?String(model.sample.b.year):"";
        ab.b.role.textContent=revealed?"B · ORIGEM / COMPARAÇÃO":"B · MISTÉRIO";
        const entry=beat==="reveal"?ease(local/.5):1;
        ab.b.panel.style.transform="translateY("+((1-entry)*36)+"px) scale("+(0.95+.05*entry)+")";
        ab.b.panel.style.opacity=revealed?(.32+.68*entry):.72;
        ab.a.disc.style.transform="rotate("+(active==="A"?local*54:0)+"deg)";
        ab.b.disc.style.transform="rotate("+(active==="B"?local*54:0)+"deg)";
        const years=model.sample.a.year!=null&&model.sample.b.year!=null?Math.abs(model.sample.a.year-model.sample.b.year):null;
        ab.connector.textContent=revealed?((years===null?"":years+" ANOS · ")+ab.relation+(model.sample.connection?" · "+model.sample.connection:"")):(model.sample_hook?"IDENTIFIQUE O SOM ANTES DA REVELAÇÃO":"OUÇA O SOM EM COMUM");
        track.textContent=active?"TOCANDO "+active:"HISTÓRIA DA MÚSICA";track.style.opacity=1;
      }
      wave.style.opacity=(model.settings.visualizer/100)*(.12+.88*s.intensity);
      bars.forEach((bar,i)=>{const f=clamp(frame+(i-12)*2,0,model.levels.length-1);const a=model.levels[f]||0;bar.style.transform="scaleY("+(.10+Math.min(1,a*(.55+.45*Math.abs(Math.sin(i*.73+frame*.13))))*.9)+")";});
      cap.style.visibility=c?"visible":"hidden";
      if(!c)return;
      const position=ab||s.overlay||c.type==="music"?"bottom":model.caption.position==="middle"&&s.titleAlpha>.01?"bottom":model.caption.position;
      cap.dataset.position=position;cap.dataset.kind=c.type;cap.dataset.mode=c.mode;
      const nextKey=model.cues.indexOf(c)+":"+s.start;
      if(nextKey!==key){
        key=nextKey;line.replaceChildren();spans=[];
        if(c.mode==="classic"||!c.words.length)line.textContent=c.text;
        else c.words.slice(s.start,s.start+s.groupSize).forEach((w,i)=>{
          if(i)line.appendChild(document.createTextNode(" "));
          spans.push(make("span","cinema-word",line,w.text));
        });
        translation.textContent=c.translation||"";
      }
      spans.forEach((span,i)=>{
        const idx=i+s.start;
        span.classList.toggle("active",idx===s.active);
        span.classList.toggle("spoken",c.mode==="karaoke"&&s.time>=c.words[idx].end);
      });
    }
    seek(0);
    return {root,seek};
  }
  const api={mount,state};
  if(typeof module!=="undefined"&&module.exports)module.exports=api;else global.StudioCinema=api;
})(typeof window!=="undefined"?window:globalThis);
