"""Map the saved Whisper word timestamps onto edited quiz narration cuts."""
import difflib
import json
import math
import re
import unicodedata
from . import video


def read_cache(directory, asset):
    try:
        data=json.loads((directory/("transcript-"+asset+".json")).read_text(encoding="utf-8"))
        return data if isinstance(data,list) else []
    except (OSError,ValueError,TypeError):
        return []


def normalized(text):
    text=unicodedata.normalize("NFKD",text.casefold())
    return "".join(c for c in text if c.isalnum() and not unicodedata.combining(c))


def transcript_words(transcript):
    """Validate the real source timestamps; a malformed cache is not timing evidence."""
    words=[]
    for segment in transcript:
        if not isinstance(segment,dict):continue
        items=segment.get("words")
        if not isinstance(items,list):continue
        for item in items:
            if not isinstance(item,(list,tuple)) or len(item)!=3:continue
            start,end,text=item
            if not isinstance(text,str) or not all(isinstance(t,(int,float)) and math.isfinite(t) for t in (start,end)) or not 0<=start<end:continue
            tokens=[w for w in text.split() if normalized(w)]
            # A multi-word recognizer entry has no individual timing evidence.
            if len(tokens)==1:words.append((normalized(tokens[0]),start,end))
    return sorted(words,key=lambda w:(w[1],w[2]))


def word_timing(row, transcript):
    """Return displayed script words with row-relative times including the answer SFX delay."""
    tokens=re.findall(r"\S+",str(row.get("text") or ""))
    delay=.25 if row.get("kind")=="answer" else 0
    length=max(0,min(float(row.get("cut_length",row["end"]-row["start"]-delay)),row["end"]-row["start"]-delay))
    start=float(row.get("cut_start",0))
    if not tokens or not length:return [],"none"
    selected=[(word,max(0,a-start),min(length,b-start)) for word,a,b in transcript_words(transcript) if b>start and a<start+length]
    # Keep the script's wording/punctuation; use recognizer times only for individual
    # matched tokens within the user's source cut, never the original output clock.
    matches=difflib.SequenceMatcher(None,[normalized(t) for t in tokens],[w[0] for w in selected],autojunk=False)
    anchors={}
    for i,j,n in matches.get_matching_blocks():
        for offset in range(n):
            if normalized(tokens[i+offset]):
                _,a,b=selected[j+offset]
                if b>a:anchors[i+offset]=(a,b)
    times=dict(anchors)
    previous_index=-1
    previous_end=0.0
    for index,(a,b) in [*sorted(anchors.items()),(len(tokens),(length,length))]:
        missing=list(range(previous_index+1,index))
        if missing:
            gap_start=min(length,previous_end)
            gap_end=max(gap_start,min(length,a))
            weights=[max(1,len(normalized(tokens[k]))) for k in missing]
            cursor=gap_start
            for k,weight in zip(missing,weights):
                finish=cursor+(gap_end-gap_start)*weight/sum(weights)
                times[k]=(cursor,min(gap_end,finish))
                cursor=finish
        previous_index=index
        previous_end=max(previous_end,b)
    mode="aligned" if len(anchors)==len(tokens) else "partial" if anchors else "estimated"
    return [{"text":t,"start":round(times[i][0]+delay,4),"end":round(times[i][1]+delay,4),"matched":i in anchors}
            for i,t in enumerate(tokens)],mode


def sync_assets(directory, project, rows, progress):
    """Explicit local transcription of the assigned voice sources, not music."""
    selected=list(dict.fromkeys(r["asset"] for r in rows if r["kind"] in {"voice","answer"} and r.get("asset")))
    assets={a["id"]:a for a in project["quiz_assets"]}
    model=None
    for i,asset in enumerate(selected,1):
        progress(f"Sincronizando palavras: {i}/{len(selected)} · {assets[asset]['name']}")
        data=read_cache(directory,asset)
        if transcript_words(data):continue
        if model is None:model=video.load_whisper_model(progress)
        result=video.transcribe(directory,asset,"auto",model)
        video.write_transcript(directory/("transcript-"+asset+".json"),result)
    return len(selected)
