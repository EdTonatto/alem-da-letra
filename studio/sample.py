"""Metadata contract for the reusable A/B music comparison renderer."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class Track(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    title:str=Field(min_length=1,max_length=100)
    artist:str=Field(min_length=1,max_length=100)
    year:int|None=Field(None,ge=1800,le=2100)

class SampleMetadata(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    a:Track
    b:Track
    relationship:Literal["sample","interpolation","comparison","cover"]="sample"
    connection:str=Field("",max_length=160)

def retention_direction(project):
    """Use the existing sample JSON v1; the optional header stays in script."""
    if project.get("video_type") != "sample" or project.get("script_format") != "detailed":
        return None
    script=project.get("script","").partition("[TIMELINE FINAL]")[0]
    blocks=list(re.finditer(r"^([NM]\d{2})\s*[—–-]\s*(NARRAÇÃO|SOMENTE MÚSICA)\s+([AB])(?:\s|$)",script,re.M))
    header=script[:blocks[0].start()] if blocks else script
    if not re.search(r"^PERFIL:[ \t]*ALTA RETENÇÃO[ \t]*$",header,re.M):
        return None
    hooks=re.findall(r"^GANCHO VISUAL:[ \t]*([^\r\n]+)",header,re.M)
    hook=hooks[0].strip() if len(hooks)==1 else ""
    if not hook or len(hook)>90 or len(hook.split())>12:
        raise ValueError("Samples: GANCHO VISUAL deve ter 1–12 palavras e até 90 caracteres.")
    if not blocks or blocks[0].groups()!=("M01","SOMENTE MÚSICA","A"):
        raise ValueError("Samples de alta retenção devem começar pelo trecho musical A (M01).")
    if not any(b.groups()[1:]==("SOMENTE MÚSICA","B") for b in blocks):
        raise ValueError("Samples de alta retenção precisam de audição exclusiva B.")
    return {"hook":hook}


def validate_retention_timeline(project, timeline, enabled=True):
    """Enforce opening and prevent an early B audio reveal; don't invent cuts."""
    if not enabled or not retention_direction(project):
        return
    segs=timeline.segments
    if not segs or segs[0].type!="music" or segs[0].music_track!="A":
        raise ValueError("Alta retenção em Samples precisa começar por música exclusiva A. Revise a timeline.")
    b=next((i for i,s in enumerate(segs) if s.type=="music" and s.music_track=="B"),None)
    if b is None:
        raise ValueError("Inclua uma audição exclusiva B para revelar a origem.")
    if any(s.music_track=="B" for s in segs[:b]):
        raise ValueError("Mantenha apenas A antes da primeira audição exclusiva B, para não antecipar a revelação.")
    notes=[]
    if segs[b].output_start>15:
        notes.append("Alta retenção: a audição B começa depois de 15 s; considere encurtar o contexto sem cortar a voz.")
    if not any(s.type=="music" and s.music_track=="A" for s in segs[b+1:]):
        notes.append("Alta retenção: considere retornar à faixa A depois da revelação B para comparar os motivos.")
    for note in notes:
        if note not in timeline.notes:
            timeline.notes=(timeline.notes+"\n"+note).strip()


def scene_manifest(scenes, explicit_music=None):
    """Derive visual beats from reviewed output, not proposed timestamps."""
    seen_b=False
    for scene in scenes:
        exclusive=scene["type"]=="music" and (explicit_music is None or scene["segment_index"] in explicit_music)
        scene["sample_exclusive"]=exclusive
        if exclusive:
            track=scene["music_track"]
            if track=="B" and not seen_b:
                beat="reveal";seen_b=True
            else:
                beat="compare" if seen_b else "hit"
        else:
            beat="story" if seen_b else "intro"
        scene.update(sample_beat=beat,sample_revealed=seen_b)
    return scenes
