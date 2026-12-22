/* Captions in cumulative output time. Source cuts stay in the internal timeline. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.StudioCaptions = api;
})(typeof window === "object" ? window : this, function () {
  "use strict";
  const EPS = .000001;
  const round = n => Math.round(n * 1000000) / 1000000;
  const tagPattern = /^\[(M[ÚU]SICA|MUSIC|NARRA[ÇC][ÃA]O|NARRATION)\]\s*(?:\|\s*)?/i;
  const cleanText = t => String(t).trim().replace(tagPattern, "").trim();
  const typeLabel = type => type === "music" ? "música" : "narração";
  const display = n => String(round(n));
  function ranges(timeline) {
    if (!timeline || !Array.isArray(timeline.segments) || !timeline.segments.length) throw Error("A montagem ainda não possui cortes válidos.");
    let offset = 0;
    return timeline.segments.map((segment, index) => {
      const sourceDuration = round(segment.end - segment.start);
      const hasStart=segment.output_start!=null,hasEnd=segment.output_end!=null;
      if(hasStart!==hasEnd)throw Error("Informe os dois tempos de saída no JSON avançado.");
      const start=hasStart?segment.output_start:offset;
      const end=hasEnd?segment.output_end:round(start+sourceDuration);
      const duration=round(end-start);
      if (!["music", "narration"].includes(segment.type) || !Number.isFinite(sourceDuration)||sourceDuration<=0||!Number.isFinite(start)||!Number.isFinite(end)||duration<=0||Math.abs(start-offset)>.002) throw Error("Há um corte ou horário de saída inválido na montagem. Confira o JSON avançado.");
      const range = {index, type: segment.type, start:round(start), end:round(end), voiceEnd:segment.type==="narration"?round(start+Math.min(sourceDuration,duration)):null};
      offset = range.end;
      return range;
    });
  }
  function flatten(timeline) {
    const bounds=ranges(timeline);
    const captions=[];
    for (const range of bounds) {
      for (const cue of timeline.segments[range.index].captions || []) {
        const text = cleanText(cue.text).replace(/\r?\n/g, " ");
        if (!text) continue;
        const caption={start:round(range.start + cue.start),end:round(range.start + cue.end),type:range.type,text};
        if(range.type==="music" && typeof cue.translation_pt==="string" && cue.translation_pt.trim())caption.translation_pt=cue.translation_pt.trim().replace(/\r?\n/g," ");
        captions.push(caption);
      }
    }
    return {duration: bounds[bounds.length-1].end, captions};
  }
  function format(captions) {
    return captions.map(c=>display(c.start)+" | "+display(c.end)+" | "+(c.type==="music"?"[MÚSICA] ":"")+cleanText(c.text).replace(/\r?\n/g," ")+(c.type==="music"&&c.translation_pt?" || "+c.translation_pt.trim().replace(/\r?\n/g," "):"")).join("\n");
  }
  function parse(text) {
    const result=[];
    let previousEnd = 0;
    for (const [i,line] of String(text).split(/\r?\n/).entries()) {
      if (!line.trim()) continue;
      const [a,b,...rest]=line.split("|");
      const position = value => /^\d+(?:[.,]\d+)?$/.test(value?.trim() || "") ? round(Number(value.trim().replace(",","."))) : NaN;
      const start=position(a), end=position(b);
      if (!Number.isFinite(start)||!Number.isFinite(end)||start>=end||!rest.length) throw Error("Linha "+(i+1)+": use início | fim | texto, com os timestamps em segundos.");
      if (start<previousEnd-EPS) throw Error("Linha "+(i+1)+": os tempos devem estar em ordem e não podem se sobrepor.");
      const raw=rest.join("|").trim();
      const tag=raw.match(tagPattern);
      const type=tag && /^(M[ÚU]SICA|MUSIC)$/i.test(tag[1]) ? "music" : "narration";
      // Double pipe separates original from translation only for a music cue.
      const content=cleanText(raw);
      const separator=type==="music"?content.indexOf(" || "):-1;
      const caption=separator<0?content:content.slice(0,separator).trim();
      const translation=separator<0?null:content.slice(separator+4).trim();
      if(separator>=0&&(!translation||translation.length>250))throw Error("Linha "+(i+1)+": a tradução precisa ter de 1 a 250 caracteres.");
      if (!caption||caption.length>250) throw Error("Linha "+(i+1)+": a legenda precisa ter de 1 a 250 caracteres.");
      result.push({start,end,type,text:caption,line:i+1,...(translation?{translation_pt:translation}:{})});
      previousEnd=end;
    }
    return result;
  }
  function apply(timeline,text) {
    const bounds=ranges(timeline), total=bounds[bounds.length-1].end;
    const captions=parse(text);
    const segments=timeline.segments.map(s=>({...s,captions:[]}));
    for (const c of captions) {
      if (c.end>total+EPS) throw Error("Linha "+c.line+": "+display(c.end)+"s ultrapassa o fim real do vídeo ("+display(total)+"s). Use os tempos da montagem, não os tempos estimados do roteiro.");
      const match=bounds.find(r=>c.start>=r.start-EPS&&c.end<=r.end+EPS&&c.start<r.end-EPS&&c.end>r.start+EPS);
      if (!match) throw Error("Linha "+c.line+": a legenda passa por uma mudança de trecho. Separe a legenda no ponto de corte do áudio.");
      if (match.type!==c.type) throw Error("Linha "+c.line+": neste intervalo ("+display(match.start)+"–"+display(match.end)+"s) há "+typeLabel(match.type)+". "+(match.type==="music"?"Use a marcação [MÚSICA] antes do texto cantado.":"Remova a marcação [MÚSICA] da fala."));
      if(match.type==="narration"&&c.end>match.voiceEnd+.002)throw Error("Linha "+c.line+": a narração já termina em "+display(match.voiceEnd)+"s; confira o tempo real do áudio da fala.");
      const start=round(Math.max(0,c.start-match.start));
      const end=round(Math.min(match.end-match.start,c.end-match.start));
      if (end<=start) throw Error("Linha "+c.line+": não há duração suficiente para esta legenda.");
      const list=segments[match.index].captions;
      if(list.length>=120) throw Error("Linha "+c.line+": há mais de 120 legendas no mesmo trecho de áudio.");
      list.push({start,end,text:c.text,...(c.translation_pt?{translation_pt:c.translation_pt}:{})});
    }
    return {...timeline,segments};
  }
  // Keep source and output timebases distinct, including accelerated and padded voice.
  function editSegment(timeline,index,{remove=false,from=0,to=null}={}, musicDurations={}) {
    const bounds=ranges(timeline), original=timeline.segments[index], range=bounds[index];
    if(!original||!range)throw Error("Selecione um trecho válido.");
    const duration=round(range.end-range.start);
    const segments=timeline.segments.map(s=>({...s,captions:(s.captions||[]).map(c=>({...c}))}));
    let partialCaptions=0;
    if(remove){
      if(segments.length===1)throw Error("O vídeo precisa manter pelo menos um trecho.");
      segments.splice(index,1);
    }else{
      const left=round(Number(from)),right=to==null?duration:round(Number(to));
      if(!Number.isFinite(left)||!Number.isFinite(right)||left<0||right>duration+EPS||right-left<.1-EPS)
        throw Error("Mantenha um intervalo válido de pelo menos 0,1 s dentro do trecho.");
      const sourceSpan=round(original.end-original.start);
      const rate=original.type==="narration"?Math.max(1,sourceSpan/duration):1;
      const audible=Math.min(duration,sourceSpan/rate);
      const a=round(original.start+Math.min(left,audible)*rate);
      const b=round(Math.min(original.end,original.start+Math.min(right,audible)*rate));
      if(b-a<.1-EPS)throw Error("O corte precisa preservar pelo menos 0,1 s de áudio de origem. Para excluir todo o trecho, use Remover.");
      const s=segments[index];
      s.start=a;s.end=b;
      if(s.type==="music")s.music_start=a;
      else {
        const length=musicDurations[s.music_track||"A"];
        if(Number.isFinite(length)&&length>0)s.music_start=round((s.music_start+left)%length);
      }
      s.captions=s.captions.flatMap(c=>{
        const start=Math.max(left,c.start),end=Math.min(right,audible,c.end);
        if(end-start<=EPS)return [];
        if(start>c.start+EPS||end<c.end-EPS)partialCaptions++;
        return [{...c,start:round(start-left),end:round(end-left)}];
      });
      s.output_start=0;s.output_end=round(right-left);
    }
    let offset=0;
    const oldIndices=timeline.segments.map((_,i)=>i).filter(i=>!remove||i!==index);
    for(let i=0;i<segments.length;i++){
      const s=segments[i],oldIndex=oldIndices[i];
      const span=(!remove&&oldIndex===index)?round(s.output_end-s.output_start):round(bounds[oldIndex].end-bounds[oldIndex].start);
      s.output_start=offset;s.output_end=round(offset+span);offset=s.output_end;
    }
    return {timeline:{...timeline,segments},partialCaptions};
  }
  // Slip the source window without changing its length or output coordinates.
  function shiftSource(timeline,index,from,sourceLength) {
    const seg=timeline.segments[index];
    if(!seg||!Number.isFinite(from)||!Number.isFinite(sourceLength))throw Error("Informe um início de origem válido.");
    const start=round(from),duration=round(seg.end-seg.start),end=round(start+duration);
    if(from<0||end>sourceLength+EPS||duration<=0)throw Error("O recorte ultrapassa os limites do áudio de origem.");
    const segments=timeline.segments.map((s,i)=>i===index?{...s,start,end,...(s.type==="music"?{music_start:start}:{})}:s);
    return {...timeline,segments};
  }
  return {flatten,format,parse,apply,ranges,editSegment,shiftSource};
});
