import argparse, json, math, re, zipfile
from pathlib import Path

def normalize(raw):
    if not isinstance(raw,dict) or raw.get("format")!="alem-da-letra-ranking" or raw.get("version")!=1:
        raise ValueError("Formato Ranking v1 esperado.")
    def string(x,limit,required=True):
        if not isinstance(x,str) or len(x)>limit or (required and not x.strip()): raise ValueError("Texto inválido.")
        return x.strip()
    def number(x,lo,hi):
        if isinstance(x,bool) or not isinstance(x,(float,int)) or not math.isfinite(x) or not lo<=x<=hi: raise ValueError("Tempo ou número fora dos limites.")
        return round(float(x),3)
    rows=raw.get("tracks")
    if not isinstance(rows,list) or not 1<=len(rows)<=30: raise ValueError("Use 1–30 faixas.")
    result=dict(format="alem-da-letra-ranking",version=1,title=string(raw.get("title"),140),subtitle=string(raw.get("subtitle","POP"),90),ranking_basis=string(raw.get("ranking_basis","editorial"),400),intro_seconds=number(raw.get("intro_seconds",1.2),0,3),outro_seconds=number(raw.get("outro_seconds",2),0,5),cta=string(raw.get("cta","Qual música faltou?"),100),tracks=[])
    for i,r in enumerate(rows):
        if not isinstance(r,dict) or r.get("rank")!=len(rows)-i or r.get("track_id")!=f"M{i+1:02d}": raise ValueError("Ranks/IDs fora da ordem esperada.")
        url=r.get("youtube_url")
        if url is not None and (not isinstance(url,str) or not re.fullmatch(r"https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}",url)): raise ValueError("URL YouTube inválida.")
        colors=r.get("colors",["#FF4FBA","#5337F7","#C8F8FF"])
        if not isinstance(colors,list) or len(colors)!=3 or not all(isinstance(c,str) and re.fullmatch(r"#[0-9A-Fa-f]{6}",c) for c in colors): raise ValueError("Paleta inválida.")
        year=r.get("year")
        if type(year)!=int or not 1900<=year<=2100: raise ValueError("Ano inválido.")
        has=r.get("has_music_video")
        if has is not None and type(has)!=bool:raise ValueError("has_music_video inválido.")
        result["tracks"].append(dict(rank=r["rank"],track_id=r["track_id"],title=string(r.get("title"),120),artist=string(r.get("artist"),120),year=year,album=string(r.get("album",""),120,False),duration=number(r.get("duration"),3,20),anchor=string(r.get("anchor"),500),source_start=None if r.get("source_start") is None else number(r["source_start"],0,720),clip_start=None if r.get("clip_start") is None else number(r["clip_start"],0,720),youtube_url=url,has_music_video=has,colors=colors))
    total=result["intro_seconds"]+result["outro_seconds"]+sum(r["duration"] for r in result["tracks"])
    if total>720:raise ValueError("Duração excede 720 s.")
    return result

