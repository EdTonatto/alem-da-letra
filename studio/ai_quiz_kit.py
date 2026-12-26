#!/usr/bin/env python3
"""Build a timed quiz editing kit with HTML visual states and clean narration."""
import argparse
import json
import math
import re
import struct
import sys
import wave
import zipfile
from pathlib import Path

W, H = 1080, 1920


def effect(path, notes):
    rate = 44100
    samples = []
    for freq, length, gain in notes:
        n = int(length*rate)
        for i in range(n):
            t = i/rate
            env = min(1.0, t/.008, (length-t)/.045)
            val = gain*max(0, env)*(math.sin(2*math.pi*freq*t)+.15*math.sin(4*math.pi*freq*t))
            samples.append(struct.pack("<h", max(-32767, min(32767, int(val*32767)))))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(samples))


def string(v, field):
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{field}: texto obrigatório")
    return " ".join(v.split())


def seconds(v, field, minimum=.1):
    if isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) or v < minimum:
        raise ValueError(f"{field}: duração/tempo inválido")
    return round(v, 3)


def voice_time(text):
    return round(max(2, len(text.split())*60/145+.35), 1)


def prepare(raw):
    profile = raw.get("retention_profile", "classic")
    if profile not in {"classic", "high"}:
        raise ValueError("retention_profile exige classic ou high")
    high = profile == "high"
    intro = "" if high else string(raw.get("intro", "Você consegue acertar todas? Vamos testar seus conhecimentos musicais!"), "intro")
    outro = string(raw.get("outro", "Quantas você acertou? Siga o Além da Letra e encaminhe esse desafio para seus amigos!"), "outro")
    # Content instructions still govern the exact CTA, and this catches omitted action.
    low = outro.lower()
    if not re.search(r"\b(segui\w*|siga|segue)\b", low) or not re.search(r"\b(encaminh\w*|compartilh\w*|envi\w*|mand\w*)\b", low):
        raise ValueError("Encerramento deve pedir para seguir e encaminhar/compartilhar o desafio")
    title = string(raw.get("title", "Você reconhece o som?"), "title")
    qs = raw.get("questions")
    if not isinstance(qs, list) or not qs:
        raise ValueError("Fornecer ao menos uma pergunta")
    tracks = {}
    track_urls = {}
    for i, q in enumerate(qs, 1):
        q["question"] = string(q.get("question"), f"Q{i} question")
        if not isinstance(q.get("options"), list) or len(q["options"]) not in (3, 4):
            raise ValueError(f"Q{i}: fornecer 3 ou 4 alternativas")
        q["options"] = [string(x, f"Q{i} opção") for x in q["options"]]
        if len({x.casefold() for x in q["options"]}) != len(q["options"]):
            raise ValueError(f"Q{i}: alternativas duplicadas")
        k = q.get("correct_index")
        if type(k) is not int or not 0 <= k < len(q["options"]):
            raise ValueError(f"Q{i}: correct_index inválido (zero-based)")
        q["question_voice"] = "" if high else string(q.get("question_voice", q["question"]), "question_voice")
        q["answer_voice"] = string(q.get("answer_voice", "A resposta é "+q["options"][k]+"!"), "answer_voice")
        q["question_seconds"] = 0 if high else seconds(q.get("question_seconds", voice_time(q["question_voice"])), "question_seconds")
        q["answer_seconds"] = seconds(q.get("answer_seconds", max(2.5, voice_time(q["answer_voice"])+.25)), "answer_seconds", .5)
        m = q.get("music")
        if not isinstance(m, dict):
            raise ValueError(f"Q{i}: informar música da pergunta")
        for key in ("title", "artist", "section"):
            m[key] = string(m.get(key), f"Q{i} music.{key}")
        m["version"] = string(m.get("version", "Gravação a confirmar"), "version")
        identity=tuple(m[key].casefold() for key in ("artist","title","version"))
        url = m.get("youtube_url")
        if url is not None and (not isinstance(url, str) or not re.fullmatch(r"https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}", url)):
            raise ValueError(f"Q{i}: music.youtube_url exige URL canônica de vídeo ou null")
        m["youtube_url"] = url
        if identity in track_urls and track_urls[identity] != url:
            raise ValueError(f"Q{i}: mantenha o mesmo link YouTube para a mesma gravação")
        track_urls[identity] = url
        if identity not in tracks:
            tracks[identity]=f"M{len(tracks)+1:02d}"
        m["track_id"]=tracks[identity]
        clean=lambda value: re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", value).strip(" .")[:80]
        m["expected_file"]=f"{m['track_id']} - {clean(m['artist'])} - {clean(m['title'])}"
        m["seconds"] = seconds(m.get("seconds", 5), f"Q{i} music.seconds",3 if high else .1)
        if m.get("source_start") is not None:
            m["source_start"] = seconds(m["source_start"], "source_start", 0)
            if m.get("source_status") != "VERIFIED" or not m.get("file"):
                raise ValueError(f"Q{i}: recorte numérico exige arquivo e status VERIFIED")
            m["source_end"] = round(m["source_start"]+m["seconds"], 3)
        else:
            m["source_start"] = m["source_end"] = None
            m["source_status"] = "A CONFIRMAR"
    return title, intro, outro, qs, (0 if high else seconds(raw.get("intro_seconds", voice_time(intro)), "intro_seconds")), seconds(raw.get("outro_seconds", voice_time(outro)), "outro_seconds")


def ts(t):
    v = f"{t:.3f}".rstrip("0")
    return v+"0" if v.endswith(".") else v


def build(raw, out):
    title, intro, outro, qs, intro_sec, outro_sec = prepare(raw)
    high = raw.get("retention_profile") == "high"
    if out.exists() and any(out.iterdir()):
        raise ValueError("Diretório de saída deve estar vazio")
    out.mkdir(parents=True, exist_ok=True)
    snd = out / "sfx"
    snd.mkdir()
    effect(snd/"acerto.wav", [(659.25,.10,.40), (783.99,.10,.38), (1046.5,.23,.30)])
    effect(snd/"tick.wav", [(880,.08,.17)])
    time = 0.0
    events, voices, clean_voices, lines, questions = [], [], [], [], []
    lines += ["ALÉM DA LETRA — QUIZ MUSICAL", title, "Tempos do vídeo em segundos cumulativos (planejados até validar as gravações).",
              "Formato 1080×1920; voz à frente, pista musical em destaque sem locução. Timer de 3 segundos. Efeitos: usar acerto na revelação; ticks discretos.\n"]
    if high:lines += ["PERFIL: ALTA RETENÇÃO — primeira pista e alternativas no quadro zero; timer integrado aos últimos 3 s da música. Narração somente nas respostas e no encerramento."]
    def event(kind, start, end, **kw):
        events.append({"type":kind,"start":round(start,3),"end":round(end,3),**kw})
    def voice(start,end,text,segment):
        event("narration",start,end,text=text,segment=segment,track_id="NARRACAO",expected_file=segment)
        voices.append(f"{ts(start)} | {ts(end)} | {text}")
        clean_voices.append(text)
    def visual(start, end, state, **kw):
        event("image", start, end, file=None, render_mode="html", visual_state=state, **kw)
    def span(a,b):
        return f"{ts(a)}–{ts(b)} s"
    if not high:
        visual(time,intro_sec,"intro",title=title,text=intro)
        voice(time,intro_sec,intro,"INTRO")
        lines += [f"ABERTURA | {span(time,intro_sec)}", f"FALA: {intro}", "TELA HTML: abertura", ""]
        time = intro_sec
    for i, q in enumerate(qs,1):
        prefix=f"Q{i:02d}"
        m=q["music"]
        a=time
        b=round(a+q["question_seconds"],3)
        d=round(b+m["seconds"]+(0 if high else 3),3)
        c=round(d-3,3)
        e=round(d+q["answer_seconds"],3)
        visual(a,d if high else c,"question",question=prefix)
        if not high:voice(a,b,q["question_voice"],prefix+"_PERGUNTA")
        event("music",b,d if high else c,question=prefix,title=m["title"],artist=m["artist"],file=m.get("file"),version=m["version"],track_id=m["track_id"],expected_file=m["expected_file"],
              section=m["section"],source_start=m["source_start"],source_end=m["source_end"],source_status=m["source_status"],gain_db=0)
        for n in (3,2,1):
            begin=round(c+3-n,3)
            end=round(begin+1,3)
            visual(begin,end,"countdown",question=prefix,timer=n)
            event("sfx",begin,round(begin+.08,3),file="sfx/tick.wav",gain_db=-18 if high else -12,question=prefix)
        visual(d,e,"answer",question=prefix,correct_index=q["correct_index"])
        event("sfx",d,round(min(e,d+.43),3),file="sfx/acerto.wav",gain_db=-6,question=prefix)
        voice(round(d+.25,3),e,q["answer_voice"],prefix+"_RESPOSTA")
        questions.append({"id":prefix,"question":q["question"],"options":q["options"],"correct_index":q["correct_index"],
                          "track_id":m["track_id"],"difficulty":q.get("difficulty",""),"question_start":a,"music_start":b,"timer_start":c,"reveal_start":d,"end":e})
        options="\n".join(f"{chr(65+k)}) {v}" for k,v in enumerate(q["options"]))
        source = f"{span(m['source_start'],m['source_end'])} no arquivo {m['file']} (VERIFICADO)" if m["source_start"] is not None else "A CONFIRMAR após receber/verificar a gravação; localizar pela seção abaixo."
        lines += [f"{prefix} | {span(a,e)}", q["question"], options,
                  (f"PERGUNTA | {span(a,d)} | texto apenas na tela, sem fala" if high else f"PERGUNTA | {span(a,b)} | FALA: {q['question_voice']}"),
                  ("TELA HTML: pergunta e alternativas neutras até a revelação, inclusive durante o timer." if high else "TELA HTML: pergunta e alternativas neutras (manter até o início do timer)."),
                  f"PISTA MUSICAL | {span(b,d if high else c)} | {m['track_id']} | {m['title']} — {m['artist']} | {m['version']}",
                  f"ARQUIVO SUGERIDO: {m['expected_file']} (preservar extensão do áudio).",
                  f"YOUTUBE OFICIAL: {m['youtube_url'] or 'NÃO LOCALIZADO / NÃO VERIFICADO'}",
                  f"ORIGEM: {source}",
                  f"RECORTE: {m['section']}. Duração: {ts(m['seconds'])} s; música em destaque, sem voz.",
                  f"TIMER | {span(c,d)} | 3 s exatos; "+("sobre o fim da pista contínua, sem pausa nem reinício" if high else "música termina antes de iniciar o timer")+"; sem revelar resposta.",
                  *[f"  {span(c+3-n,c+4-n)} | {n} | timer HTML; sfx/tick.wav discreto." for n in (3,2,1)],
                  f"REVELAÇÃO | {span(d,e)} | correta: {chr(65+q['correct_index'])}) {q['options'][q['correct_index']]}",
                  f"TELA HTML: destaque da correta e sfx/acerto.wav no mesmo instante: {ts(d)} s.",
                  f"NARRAÇÃO DA RESPOSTA | {span(d+.25,e)} | {q['answer_voice']}",
                  "EDIÇÃO: corte limpo na revelação, destacar somente a correta; manter leitura até trocar para próxima pergunta/encerramento.\n"]
        time=e
    end=round(time+outro_sec,3)
    visual(time,end,"outro",text=outro)
    voice(time,end,outro,"OUTRO")
    lines += [f"ENCERRAMENTO | {span(time,end)}", f"FALA: {outro}", "TELA HTML: encerramento", f"DURAÇÃO TOTAL: {ts(end)} s."]
    (out/"Quiz_Roteiro_Detalhado.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
    (out/"Quiz_Narracao_Timestamps.txt").write_text("\n".join(voices)+"\n",encoding="utf-8")
    (out/"Quiz_Narracao_Limpa.txt").write_text("\n\n".join(clean_voices)+"\n",encoding="utf-8")
    audio_map=["MAPA DE ÁUDIOS — ALÉM DA LETRA QUIZ",
               "NARRACAO — exporte uma única gravação com todas as falas em ordem (ex.: NARRACAO.mp3), ou salve falas individuais com os IDs abaixo. Não inclua música ou SFX na locução.",
               "Falas: "+("" if high else "INTRO, ")+", ".join(f"Q{i:02d}_RESPOSTA" if high else f"Q{i:02d}_PERGUNTA e Q{i:02d}_RESPOSTA" for i in range(1,len(qs)+1))+", OUTRO.",
               "", "FAIXAS MUSICAIS — use o prefixo indicado no nome do áudio ou selecione a faixa no Studio. O arquivo de origem verificado não deve ser trocado por outra versão."]
    track_map={}
    track_urls={}
    for i,q in enumerate(qs,1):
        m=q["music"]; key=m["track_id"]
        track_urls[key]=m["youtube_url"]
        track_map.setdefault(key,dict(track_id=key,title=m["title"],artist=m["artist"],version=m["version"],expected_file=m["expected_file"],questions=[]))["questions"].append(f"Q{i:02d}")
    for m in track_map.values():
        audio_map.append(f"{m['track_id']} | {m['artist']} — {m['title']} | {m['version']} | perguntas {', '.join(m['questions'])} | nome sugerido: {m['expected_file']}")
        audio_map.append(f"YOUTUBE OFICIAL {m['track_id']}: {track_urls[m['track_id']] or 'NÃO LOCALIZADO / NÃO VERIFICADO'}")
    (out/"Quiz_Mapa_Audios.txt").write_text("\n".join(audio_map)+"\n",encoding="utf-8")
    timeline={"visual_render_mode":"html","retention_profile":"high" if high else "classic","music_tracks":list(track_map.values()),"title":title,"duration":end,"timing_status":"PLANEJADO","resolution":[W,H],"questions":questions,"events":sorted(events,key=lambda x:x["start"])}
    (out/"Quiz_Timeline.json").write_text(json.dumps(timeline,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (out/"Quiz_Planejamento.json").write_text(json.dumps(raw,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    zpath=out/"Quiz_Alem_da_Letra_Kit.zip"
    with zipfile.ZipFile(zpath,"w",zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.rglob("*")):
            if p.is_file() and p != zpath:
                z.write(p,p.relative_to(out))
    print(f"{len(qs)} perguntas, {ts(end)} s, kit: {zpath}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("--out-dir",type=Path,required=True)
    args=p.parse_args()
    try:
        build(json.loads(args.plan.read_text(encoding="utf-8")),args.out_dir)
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print(f"Erro: {exc}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
