"""Deterministic HTML storytelling layer on the existing synced audio/video montage."""
import math
import os
import subprocess
import wave
from array import array
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict
from . import video, quiz_motion, sample, retention
from .kinetic import CaptionSettings, align_for_render

PREVIEW_FILE="cinematic-preview.mp4"
ROOT=Path(__file__).resolve().parent.parent/"static"


class CinematicSettings(BaseModel):
    model_config=ConfigDict(extra="forbid")
    theme:Literal["cinematic","documentary","minimal","retro"]="cinematic"
    dim:int=Field(32,ge=0,le=100)
    blur:int=Field(0,ge=0,le=20)
    visualizer:int=Field(65,ge=0,le=100)
    dynamic:bool=True
    retention:bool=False
    hook_text:str=Field("",max_length=90)


def settings(project):
    value = project.get("cinematic_settings")
    if value is None:
        direction = sample.retention_direction(project) if project.get("video_type")=="sample" else retention.direction(project)
        value = {"retention": True, "hook_text": direction["hook"]} if direction else {}
    return CinematicSettings.model_validate(value)


def amplitude(path, count):
    """RMS of exactly the rendered mix, sampled once per picture frame."""
    levels=[]
    with wave.open(str(path),"rb") as audio:
        for _ in range(count):
            samples=array("h",audio.readframes(video.SAMPLE_RATE//30))
            level=math.sqrt(sum(x*x for x in samples[::8])/max(1,len(samples[::8])))/32768 if samples else 0
            levels.append(round(min(1,level*3.2),4))
    return levels


def manifest(directory,project,timeline,total,words=None,song_words=None):
    cap=CaptionSettings.model_validate(project.get("caption_settings") or {})
    cues=[];estimated=0
    for seg in timeline.segments:
        base=seg.output_start
        music=seg.type=="music"
        mode=cap.music_animation() if music else cap.mode
        for cue in seg.captions:
            aligned=[]
            if mode!="classic":
                aligned,approx=align_for_render(cue.text,cue.start,cue.end,seg.start,seg.end,
                    1 if music else video.voice_rate(seg),(song_words or {}).get(seg.music_track,[]) if music else words or [])
                estimated+=int(approx)
            cues.append({"start":base+cue.start,"end":base+cue.end,"type":seg.type,"text":cue.text,
                "translation":cue.translation_pt if music else None,"mode":mode,
                "words":[{"text":w,"start":base+a,"end":base+b} for w,a,b in aligned]})
    count=math.ceil(total*30-1e-7)
    scenes=video.visual_scenes(timeline,project.get("keep_narration_windows",False))
    metadata=sample.SampleMetadata.model_validate(project["sample_metadata"]).model_dump() if project.get("video_type")=="sample" else None
    if metadata: sample.scene_manifest(scenes,{i for i,seg in enumerate(timeline.segments) if seg.type=="music"})
    cfg=settings(project)
    sample_hook=(cfg.hook_text.strip() or (sample.retention_direction(project) or {}).get("hook","")) if metadata and cfg.retention else ""
    overlays=retention.overlays(project,cfg,scenes,cues,total)
    return {"overlays":overlays,"sample":metadata,"sample_hook":sample_hook,"title":project["title"],"artist":project["artist"],"fps":30,"duration":total,"frames":count,
        "settings":cfg.model_dump(),"caption":cap.model_dump(),"cues":cues,
        "scenes":scenes,
        "levels":amplitude(directory/"mixed.wav",count),"estimated":estimated}


def picture_source(directory,scratch,project,timeline,total,progress):
    # Existing FFmpeg montage uses music_source_runs/clip_scene_runs; do not
    # compute a separate clip clock or introduce additional timeline cuts.
    return video.render_scene_backgrounds(directory,scratch,project,timeline,total,progress)


def encoder_command(directory,source,model):
    count=model["frames"];blur=model["settings"]["blur"]
    filters="settb=1/30000,setpts=round(PTS/1000)*1000,setsar=1"
    if blur:filters+=f",gblur=sigma={blur}"
    graph=f"[0:v]{filters}[bg];[1:v]settb=1/30,setpts=N[html];[bg][html]overlay=shortest=1:format=auto,format=yuv420p[out]"
    cmd=[video.get_ffmpeg(),"-nostdin","-hide_banner","-loglevel","error","-y","-filter_complex_threads","2",
         *map(str,source),"-f","image2pipe","-framerate","30","-vcodec","png","-i","pipe:0",
         "-i",str(directory/"mixed.wav"),"-filter_complex",graph,"-map","[out]","-map","2:a:0",
         "-r","30","-fps_mode","cfr","-t",f"{count/30:.9f}",
         "-c:v","libx264","-preset","veryfast","-crf","21","-threads","4","-pix_fmt","yuv420p",
         "-c:a","aac","-b:a","192k","-movflags","+faststart","-progress","pipe:1",str(directory/"render.tmp.mp4")]
    return cmd


def export(directory,scratch,project,timeline,total,words,song_words,progress):
    try:
        from playwright.sync_api import sync_playwright,Error
    except ImportError as exc:
        raise ValueError("Instale Playwright e Chromium para o motor HTML ou selecione o motor clássico.") from exc
    model=manifest(directory,project,timeline,total,words,song_words)
    source=picture_source(directory,scratch,project,timeline,total,progress)
    count=model["frames"]
    cmd=encoder_command(directory,source,model)
    progress("Preparando o motor HTML cinematográfico…")
    try:
        with sync_playwright() as pw:
            options=quiz_motion.browser_options()
            if os.getenv("STUDIO_CHROMIUM") or os.getenv("PLAYWRIGHT_BROWSERS_PATH"):
                browser=pw.chromium.launch(headless=True,args=["--allow-file-access-from-files"],**options)
            else:
                try:browser=pw.chromium.launch(headless=True,args=["--allow-file-access-from-files"])
                except Error:
                    if not options:raise
                    browser=pw.chromium.launch(headless=True,args=["--allow-file-access-from-files"],**options)
            try:
                page=browser.new_page(viewport={"width":1080,"height":1920},device_scale_factor=1)
                page.goto((ROOT/"cinematic-render.html").as_uri())
                page.evaluate("async m => { window.cinema=await StudioCinema.mount(document.getElementById('stage'),m); }",model)
                with (scratch/"progress.log").open("wb") as report,(scratch/"encoder.log").open("wb") as log:
                    proc=subprocess.Popen(cmd,cwd=directory,stdin=subprocess.PIPE,stdout=report,stderr=log)
                    try:
                        progress(f"Renderizando HTML cinematográfico: 0/{count} quadros · 0%")
                        for frame in range(count):
                            page.evaluate("f=>window.cinema.seek(f)",frame)
                            proc.stdin.write(page.screenshot(type="png",omit_background=True))
                            if (frame+1)%30==0 or frame+1==count:
                                progress(f"Renderizando HTML cinematográfico: {frame+1}/{count} quadros · {(frame+1)/count:.0%}")
                        progress("Finalizando e verificando MP4 cinematográfico…")
                        proc.stdin.close()
                        if proc.wait(timeout=300):
                            raise ValueError("FFmpeg não conseguiu concluir o MP4 cinematográfico.")
                    except BrokenPipeError as exc:
                        raise ValueError("FFmpeg interrompeu a composição cinematográfica: "+(scratch/"encoder.log").read_text(errors="replace")[-500:]) from exc
                    finally:
                        if proc.poll() is None:proc.kill();proc.wait()
                        if not proc.stdin.closed:proc.stdin.close()
            finally:browser.close()
    except Error as exc:
        raise ValueError("Não foi possível renderizar o HTML cinematográfico. Confira o Chromium ou selecione o motor clássico. "+str(exc)[:240]) from exc
    video.verify_video_export(directory,total,count,(scratch/"progress.log").read_bytes())


def preview(directory,scratch,project,timeline,total,progress):
    """A real audio/visual clock for browser playback, without baking HTML text."""
    words,song_words,_=video.animation_word_times(directory,project,timeline,progress)
    video.mix_audio(directory,project,timeline,progress)
    model=manifest(directory,project,timeline,total,words,song_words)
    source=picture_source(directory,scratch,project,timeline,total,progress)
    target=scratch/"preview.mp4"
    count=model["frames"]
    blur=model["settings"]["blur"]
    transform="settb=1/30000,setpts=round(PTS/1000)*1000"+(f",gblur=sigma={blur}" if blur else "")+",scale=360:640,setsar=1"
    report=video.ffmpeg([*source,"-i",directory/"mixed.wav","-map","0:v:0","-map","1:a:0",
        "-vf",transform,
        "-r","30","-fps_mode","cfr","-t",f"{count/30:.9f}",
        "-c:v","libx264","-preset","ultrafast","-crf","24","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k",
        "-movflags","+faststart","-progress","pipe:1",target],directory,timeout=1800)
    video.verify_video_export(directory,total,count,report,target)
    target.replace(directory/PREVIEW_FILE)
    return model
