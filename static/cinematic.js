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
    const titleAlpha=ease(time/.35)*(1-ease((time-3.0)/.65));
    return {time,cue,active,start,groupSize,music,intensity,titleAlpha,dim:model.settings.dim/100*(model.settings.dynamic?1-.45*intensity:1)};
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
      wave.style.opacity=(model.settings.visualizer/100)*(.12+.88*s.intensity);
      bars.forEach((bar,i)=>{const f=clamp(frame+(i-12)*2,0,model.levels.length-1);const a=model.levels[f]||0;bar.style.transform="scaleY("+(.10+Math.min(1,a*(.55+.45*Math.abs(Math.sin(i*.73+frame*.13))))*.9)+")";});
      cap.style.visibility=c?"visible":"hidden";
      if(!c)return;
      const position=c.type==="music"?"bottom":model.caption.position==="middle"&&s.titleAlpha>.01?"bottom":model.caption.position;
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
