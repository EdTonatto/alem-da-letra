"""Deterministic quiz-kit importer and frame-aligned local renderer."""
import json
import math
import re
import wave
import zipfile
from pathlib import Path
from array import array
from . import video

FPS = 30
RATE = 48000
MAX_QUESTIONS = 30
MAX_DURATION = 900
MAX_KIT = 160 * 1024 * 1024
MAX_PNG = 12 * 1024 * 1024


def number(value, low=0, high=MAX_DURATION):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("Tempo ou volume inválido no quiz.")
    return float(value)


def frames(seconds):
    return round(number(seconds) * FPS)


def read_kit(archive, directory):
    """Accept the skill's exact ZIP format, never extract arbitrary paths."""
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        if len(infos) > 250 or sum(x.file_size for x in infos) > MAX_KIT:
            raise ValueError("Kit excede o limite de arquivos ou tamanho.")
        names = [x.filename for x in infos]
        if len(names) != len(set(names)):
            raise ValueError("Kit contém nomes de arquivo duplicados.")
        for x in infos:
            if "\\" in x.filename or ":" in x.filename or x.filename.startswith("/") or ".." in Path(x.filename).parts:
                raise ValueError("Caminho inválido no ZIP.")
        def read(name, limit):
            info = z.getinfo(name)
            if info.file_size > limit:
                raise ValueError("Arquivo do kit acima do limite: " + name)
            return z.read(info)
        timeline = json.loads(read("Quiz_Timeline.json", 1024 * 1024))
        phases = parse(timeline)
        for phase in phases:
            name = phase["image"]
            target = directory / name
            if not target.exists():
                data = read("imagens/" + name, MAX_PNG)
                # PNG signature and exact IHDR dimensions; no arbitrary media protocols.
                if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR" or int.from_bytes(data[16:20],"big") != 1080 or int.from_bytes(data[20:24],"big") != 1920:
                    raise ValueError("Card inválido (esperado PNG 1080×1920): " + name)
                target.write_bytes(data)
        for name in ("tick", "acerto"):
            source = directory / (name + ".upload")
            source.write_bytes(read("sfx/" + name + ".wav", 2 * 1024 * 1024))
            video.ffmpeg(["-f","wav","-i",source.name,"-t","2","-ac","2","-ar","48000","-c:a","pcm_s16le",name+".wav"],directory)
            source.unlink()
        return timeline["title"], phases, timeline["questions"]


def parse(timeline):
    """Validate all skill events, then create phases without trusting arbitrary paths."""
    if not isinstance(timeline, dict) or timeline.get("resolution") != [1080, 1920]:
        raise ValueError("Importe o Quiz_Timeline.json de um kit vertical da skill.")
    title = timeline.get("title")
    if not isinstance(title,str) or not title.strip() or len(title)>200:
        raise ValueError("Título do quiz inválido.")
    qs, events = timeline["questions"], timeline["events"]
    if not isinstance(qs,list) or not 1 <= len(qs) <= MAX_QUESTIONS or not isinstance(events,list) or len(events)>400:
        raise ValueError("O quiz deve ter de 1 a 30 perguntas.")
    used = set()
    phases = []
    cursor = 0.0
    def match(kind, start, end=None, **kw):
        found = [(i,e) for i,e in enumerate(events) if i not in used and e.get("type")==kind and all(e.get(k)==v for k,v in kw.items()) and abs(number(e["start"])-start)<.002 and (end is None or abs(number(e["end"])-end)<.002)]
        if len(found)!=1:
            raise ValueError("Evento ausente ou duplicado: " + kind + " " + str(kw))
        i,e = found[0]
        used.add(i)
        if number(e["end"])<=number(e["start"]):
            raise ValueError("Evento sem duração.")
        return e
    def phase(id, kind, start, end, image, event=None, **kw):
        length = round(end-start,3)
        number(length,.1)
        out = dict(id=id,kind=kind,duration=length,image=image,**kw)
        if event:
            out.update(text=event.get("text",""),source_start=event.get("source_start"),source_end=event.get("source_end"),
                       source_status=event.get("source_status"),source_file=event.get("file"),section=event.get("section"),track=event.get("title"),artist=event.get("artist"))
            if kind=="voice" or kind=="answer":
                if not isinstance(out["text"],str) or not out["text"].strip():
                    raise ValueError("Narração sem texto.")
        phases.append(out)
    intro = match("narration",0,segment="INTRO")
    cursor = number(intro["end"])
    match("image",0,cursor,file="imagens/00_Abertura.png")
    phase("INTRO","voice",0,cursor,"00_Abertura.png",intro)
    for i,q in enumerate(qs,1):
        prefix=f"Q{i:02d}"
        opts=q["options"]; correct=q["correct_index"]
        if q["id"]!=prefix or not isinstance(opts,list) or len(opts) not in (3,4) or any(not isinstance(x,str) or not x.strip() for x in opts) or len({x.strip().casefold() for x in opts})!=len(opts) or type(correct)!=int or not 0<=correct<len(opts):
            raise ValueError("Gabarito ou alternativas inválidas: "+prefix)
        a,b,c,d,e=[number(q[k]) for k in ("question_start","music_start","timer_start","reveal_start","end")]
        if abs(a-cursor)>.002 or not a<b<c<d<e or abs(d-c-3)>.002 or e-d<.5:
            raise ValueError("Sequência ou timer inválidos: "+prefix)
        neutral=prefix+"_Pergunta.png"; answer=prefix+"_Resposta.png"
        match("image",a,c,file="imagens/"+neutral,question=prefix)
        voice=match("narration",a,b,segment=prefix+"_PERGUNTA")
        music=match("music",b,c,question=prefix)
        phase(prefix+"_PERGUNTA","voice",a,b,neutral,voice,question=prefix)
        phase(prefix+"_MUSICA","music",b,c,neutral,music,question=prefix)
        for n in (3,2,1):
            start=c+3-n; name=f"{prefix}_Timer_{n}.png"
            match("image",start,start+1,file="imagens/"+name,question=prefix,timer=n)
            match("sfx",start,start+.08,file="sfx/tick.wav",question=prefix)
            phase(f"{prefix}_T{n}","timer",start,start+1,name,question=prefix,timer=n)
        match("image",d,e,file="imagens/"+answer,question=prefix,correct_index=correct)
        match("sfx",d,min(e,d+.43),file="sfx/acerto.wav",question=prefix)
        response=match("narration",d+.25,e,segment=prefix+"_RESPOSTA")
        phase(prefix+"_RESPOSTA","answer",d,e,answer,response,question=prefix)
        cursor=e
    end=number(timeline["duration"])
    outro=match("narration",cursor,end,segment="OUTRO")
    match("image",cursor,end,file="imagens/99_Encerramento.png")
    phase("OUTRO","voice",cursor,end,"99_Encerramento.png",outro)
    if len(used)!=len(events):
        raise ValueError("O kit contém eventos não reconhecidos; gere novamente pela skill.")
    return phases


def schedule(project, require=False):
    """Recompute output timings from chosen source cuts, keeping 3×1 s timer fixed."""
    cursor=0
    result=[]
    assets={a["id"]:a for a in project["quiz_assets"]}
    for phase in project["quiz_phases"]:
        row=dict(phase,planned_duration=phase["duration"])
        edit=project["quiz_edits"].get(row["id"],{})
        if row["kind"]!="timer":
            asset=assets.get(edit.get("asset"))
            source=edit.get("start")
            length=edit.get("length")
            if asset and source is not None and length is not None:
                source=number(source,0,video.MAX_SECONDS)
                length=number(length,.1,MAX_DURATION)
                if source+length>asset["duration"]+.002:
                    raise ValueError(row["id"]+": recorte ultrapassa o áudio enviado.")
                row.update(asset=asset["id"],cut_start=source,cut_length=length)
                row["duration"]=length+(.25 if row["kind"]=="answer" else 0)
                if row["kind"] in {"voice","answer"}:
                    hold=edit.get("hold")
                    row["duration"]=max(row["duration"],number(phase["duration"] if hold is None else hold,.1))
            elif require:
                raise ValueError(row["id"]+": selecione um áudio e confirme início e duração.")
            else:
                row["missing"]=True
        # round to frames, guarantee enough room for the full source cut.
        count = math.ceil(row["duration"]*FPS-1e-7)
        row.update(start=cursor/FPS,end=(cursor+count)/FPS,frames=count)
        cursor+=count
        result.append(row)
    if cursor>MAX_DURATION*FPS:
        raise ValueError("Quiz acima de 15 minutos.")
    return result,cursor/FPS


def pcm(path, start, length):
    with wave.open(str(path),"rb") as w:
        if (w.getframerate(),w.getnchannels(),w.getsampwidth())!=(RATE,2,2):
            raise ValueError("Áudio normalizado inválido.")
        w.setpos(min(w.getnframes(),round(start*RATE)))
        return w.readframes(round(length*RATE))


def mix(buffer, raw, offset, gain):
    i=round(offset*RATE)*2
    samples=array("h");samples.frombytes(raw)
    for j,v in enumerate(samples[:max(0,len(buffer)-i)]):
        buffer[i+j]=max(-32768,min(32767,round(buffer[i+j]+v*gain)))


def render(directory, project, progress):
    rows,total=schedule(project,True)
    # Use one static card per phase, with frame-aligned scene duration. Audio is
    # assembled in sample coordinates independently of image timestamps.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="quiz-",dir=directory) as tmp:
        scratch=Path(tmp)
        concat=scratch/"cards.h264"
        # Each card is rendered at exactly the requested number of frames.
        # Concatenate raw H.264 streams and assign a continuous 30 fps clock.
        names=[]
        with wave.open(str(scratch/"audio.wav"),"wb") as audio:
            audio.setnchannels(2);audio.setsampwidth(2);audio.setframerate(RATE)
            for i,row in enumerate(rows):
                progress(f"Montando quiz: {i+1}/{len(rows)} · {row['id']}")
                name=f"part-{i:03d}.h264"; names.append(name)
                video.ffmpeg(["-loop","1","-framerate",str(FPS),"-i",str(directory/row["image"]),"-an","-frames:v",row["frames"],"-vf","setsar=1,format=yuv420p","-c:v","libx264","-preset","ultrafast","-crf","20","-threads","2","-bf","0","-f","h264",name],scratch,timeout=180)
                buffer=array("h",[0])*(row["frames"]*(RATE//FPS)*2)
                kind=row["kind"]
                if kind=="timer" and project.get("quiz_ticks",True):
                    mix(buffer,pcm(directory/"tick.wav",0,.08),0,10**(-12/20))
                elif kind=="answer":
                    mix(buffer,pcm(directory/"acerto.wav",0,.43),0,10**(-6/20))
                if kind!="timer":
                    gain=project.get("quiz_music_gain",0) if kind=="music" else project.get("quiz_voice_gain",0)
                    mix(buffer,pcm(directory/(row["asset"]+".wav"),row["cut_start"],row["cut_length"]),.25 if kind=="answer" else 0,10**(gain/20))
                audio.writeframesraw(buffer.tobytes())
        with concat.open("wb") as out:
            for name in names:
                with (scratch/name).open("rb") as part:
                    import shutil
                    shutil.copyfileobj(part,out)
        # Copy validated fixed-frame video; encode the single continuous PCM mix.
        report=video.ffmpeg(["-fflags","+genpts","-r",str(FPS),"-f","h264","-i","cards.h264","-i","audio.wav","-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","aac","-b:a","192k","-movflags","+faststart","-t",f"{total:.6f}","-progress","pipe:1","render.tmp.mp4"],scratch,timeout=300)
        video.verify_video_export(scratch,total,sum(r["frames"] for r in rows),report)
        (scratch/"render.tmp.mp4").replace(directory/"video.mp4")
    return total


def suggest_voice_cuts(phases, transcription, duration):
    """Align the script to ordered Whisper word timestamps; skip uncertain lines."""
    import difflib
    import unicodedata
    def tokens(text):
        text="".join(c for c in unicodedata.normalize("NFKD",text.casefold()) if not unicodedata.combining(c))
        return re.findall(r"[^\W_]+",text,flags=re.UNICODE)
    words=[]
    for seg in transcription:
        for a,b,word in seg.get("words",[]):
            if not 0<=a<b<=duration+.05:continue
            for token in tokens(word):words.append((token,a,b))
    script=[];ranges=[]
    for row in phases:
        if row["kind"] not in {"voice","answer"}:continue
        begin=len(script);script.extend(tokens(row["text"]));ranges.append((row["id"],begin,len(script)))
    match=difflib.SequenceMatcher(None,script,[w[0] for w in words],autojunk=False)
    mapping={a+i:b+i for a,b,n in match.get_matching_blocks() for i in range(n)}
    cuts={};last_end=0
    for id,a,b in ranges:
        matched=[(j,mapping[j]) for j in range(a,b) if j in mapping]
        # Don't claim alignment of a phrase without anchored first and last words.
        if not matched or matched[0][0]!=a or matched[-1][0]!=b-1 or len(matched)<.7*(b-a):continue
        first,last=matched[0][1],matched[-1][1]
        if last-first+1>max(3,(b-a)*1.6):continue
        start=max(last_end,words[first][1]-.08,words[first-1][2] if first else 0)
        end=min(duration,words[last][2]+.08,words[last+1][1] if last+1<len(words) else duration)
        if end-start<.1:continue
        cuts[id]={"start":round(start,3),"length":round(end-start,3)}
        last_end=end
    return cuts
