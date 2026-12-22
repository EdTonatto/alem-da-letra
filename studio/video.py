"""Local edit pipeline. The model returns data, never executable commands."""
import json
import base64
import math
import os
import re
import shutil
import subprocess
import textwrap
import tempfile
import unicodedata
from contextlib import ExitStack
import wave
from array import array
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError, create_model
from .heygen import get_ffmpeg
from .diagnostics import redact
from .kinetic import CaptionSettings, align_for_render, dynamic_events, transcript_words

MAX_SECONDS = 720
MAX_OUTPUT_SECONDS = 300
MAX_PLANNED_SLOTS = 60
MAX_ADAPTIVE_SEGMENTS = 60
MAX_VOICE_RATE = 1.25
TIMING_EPSILON = .002
SAMPLE_RATE = 48000
DEFAULT_MUSIC_FADE = .5
MAX_MUSIC_FADE = 2.0
DEFAULT_MUSIC_BED_MODE = "continuous"
MUSIC_SOURCE_CROSSFADE = .8
DEFAULT_SCENE_FADE = .6
MAX_SCENE_FADE = 2.0
DEFAULT_SCENE_ZOOM = 3.0  # total percent, not per second
MAX_SCENE_ZOOM = 8.0
VIDEO_SUFFIXES = (".mp4", ".mov", ".webm", ".mkv", ".m4v")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
SCENE_IMAGE_NAME = re.compile(r"scene-[a-f0-9]{32}\.jpg")
TAG = re.compile(r"^\[(M[ÚU]SICA|MUSIC|NARRA[ÇC][ÃA]O|NARRATION)\]\s*(?:\|\s*)?", re.IGNORECASE)
MODEL = os.getenv("OPENAI_MODEL", "gpt-6.1-terra").strip() or "gpt-6.1-terra"

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

MUSIC_TRACKS = ("A", "B", "C", "D")
MusicTrack = Literal["A", "B", "C", "D"]


def music_key(track):
    if track not in MUSIC_TRACKS:
        raise ValueError("Faixa musical inválida.")
    return "music" if track == "A" else "music_" + track.lower()


def project_music_tracks(project):
    return project.get("music_tracks") or [{"id": "A", "name": "Música principal", "language": project.get("music_language", "auto")}]


class Cue(StrictModel):
    start: float
    end: float
    text: str
    # Optional for legacy timelines; music uses text=original and this field for PT-BR.
    translation_pt: str | None = None

class Segment(StrictModel):
    type: Literal["music", "narration"]
    start: float
    end: float
    music_start: float
    music_track: MusicTrack = "A"
    captions: list[Cue]
    # start/end are SOURCE coordinates; output_start/output_end are VIDEO coordinates.
    # None keeps pre-v2.3 saved projects compatible.
    output_start: float | None = None
    output_end: float | None = None
    music_volume: float | None = None

class Timeline(StrictModel):
    segments: list[Segment]
    notes: str

class PlannedSegment(Segment):
    # Required in Structured Outputs (legacy projects may omit them).
    output_start: float
    output_end: float
    music_volume: float | None

class PlannedTimeline(StrictModel):
    segments: list[PlannedSegment]
    notes: str

def parse_timestamp(text):
    text = text.strip().replace(",", ".")
    if not re.fullmatch(r"\d+(?::\d{1,2}){0,2}(?:\.\d+)?", text):
        return None
    parts = text.split(":")
    if len(parts) > 1 and any(float(v) >= 60 for v in parts[1:]):
        return None
    number = sum(float(v) * 60 ** i for i, v in enumerate(reversed(parts)))
    return round(number, 6) if math.isfinite(number) else None

def parse_script_schedule(script, preserve_narration_gaps=False):
    """Return (windows, strict_caption_mode); numbered/legacy explicit blocks stay compatible."""
    numbered = []
    for line in script.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or not re.fullmatch(r"[NM]\d+", cells[0], re.I):
            continue
        # N01 | NARRAÇÃO | 00:00–00:19 | 19 s
        if len(cells) < 3:
            raise ValueError(f"Bloco {cells[0]}: informe tipo e intervalo do vídeo.")
        kind = "narration" if cells[0][0].upper() == "N" else "music"
        label = cells[1]
        track = None
        # Both music-only and narration windows can select their music track.
        match = re.search(r"\s+([A-D])(?=\]?$)", label, re.I)
        if match:
            track = match.group(1).upper()
            label = label[:match.start()] + label[match.end():]
        if kind == "narration":
            valid_label = re.fullmatch(r"\[?(?:narra[çc][ãa]o|narrador|narration)\]?", label, re.I)
        else:
            valid_label = re.fullmatch(r"\[?(?:(?:somente|s[oó])\s+)?(?:m[úu]sica|music|trecho musical)\]?", label, re.I)
        if not valid_label:
            raise ValueError(f"Bloco {cells[0]}: o tipo não corresponde ao identificador N ou M.")
        times = re.split(r"\s*[-–—]\s*", cells[2])
        if len(times) != 2:
            raise ValueError(f"Bloco {cells[0]}: use um intervalo como 00:19–00:25.")
        start, end = map(parse_timestamp, times)
        if start is None or end is None:
            raise ValueError(f"Bloco {cells[0]}: timestamps inválidos.")
        options = {}
        for cell in cells[3:]:
            if "=" not in cell:
                continue  # Older scripts include a human-readable duration column.
            key, value = (part.strip() for part in cell.split("=", 1))
            key = key.lower()
            if key == "origem" and "source_start" not in options:
                pair = re.split(r"\s*[-–—]\s*", value)
                if len(pair) != 2:
                    raise ValueError(f"Bloco {cells[0]}: origem deve ser início–fim.")
                a, b = map(parse_timestamp, pair)
                if a is None or b is None or b <= a:
                    raise ValueError(f"Bloco {cells[0]}: corte de origem inválido.")
                if kind == "music" and abs((b-a)-(end-start)) > TIMING_EPSILON:
                    raise ValueError(f"Bloco {cells[0]}: duração do corte musical deve ser igual à janela final.")
                options.update(source_start=a, source_end=b)
            elif key == "volume" and "music_volume" not in options:
                try:
                    gain = float(value.replace(",", ".").rstrip("%")) / (100 if value.endswith("%") else 1)
                except ValueError:
                    gain = -1
                if not 0 <= gain <= 1:
                    raise ValueError(f"Bloco {cells[0]}: volume deve ser de 0% a 100%.")
                options["music_volume"] = gain
            else:
                raise ValueError(f"Bloco {cells[0]}: campo desconhecido ou repetido: {key}.")
        numbered.append({"type":kind, "start":start, "end":end, **({"music_track":track} if track else {}), **options})

    has_numbered = bool(numbered)
    rows = list(numbered)
    strict_caption_mode = False
    if not has_numbered:
        timed_rows, legacy_rows = [], []
        for line in script.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            start = parse_timestamp(cells[0]) if cells else None
            end = parse_timestamp(cells[1]) if len(cells) > 1 else None
            if start is not None and end is not None and len(cells) >= 3:
                label = " | ".join(cells[2:]).strip()
                if not label:
                    raise ValueError("Uma linha da timeline não informa se é música ou narração.")
                tag = TAG.match(label)
                kind = "music" if tag and re.fullmatch(r"M[ÚU]SICA|MUSIC", tag.group(1), re.I) else "narration"
                timed_rows.append({"type":kind,"start":start,"end":end})
                continue
            # Older explicit interval headings, e.g. 00:00–00:19 | Narração.
            match = re.match(r"^\s*(\d+(?::\d{1,2}){0,2}(?:[.,]\d+)?)\s*[-–—]\s*(\d+(?::\d{1,2}){0,2}(?:[.,]\d+)?)\s*(?:[|:–—-]\s*|\s+)(.+)$", line.strip().strip("|"))
            if not match:
                continue
            start, end = parse_timestamp(match.group(1)), parse_timestamp(match.group(2))
            label = match.group(3).strip().strip("|").strip()
            if start is None or end is None or not re.match(r"^(?:\[?(?:narra[çc][ãa]o|narrador|m[úu]sica|music|trecho musical|somente m[úu]sica|s[oó] m[úu]sica)\b)", label, re.I):
                continue
            tag = TAG.match(label)
            music_name = re.match(r"^(?:m[úu]sica|music|trecho musical|somente m[úu]sica|s[oó] m[úu]sica)(?:\s*(?:[|:—–(\-]|$))", label, re.I)
            kind = "music" if (tag and re.fullmatch(r"M[ÚU]SICA|MUSIC", tag.group(1), re.I)) or music_name else "narration"
            legacy_rows.append({"type":kind,"start":start,"end":end})
        strict_caption_mode = bool(timed_rows)
        rows = timed_rows or legacy_rows

    slots = []
    def append(kind, start, end, track=None):
        if end - start <= TIMING_EPSILON:
            return
        # Numbered headers are distinct edit windows even when adjacent.
        if not has_numbered and slots and slots[-1]["type"] == kind and abs(slots[-1]["end"] - start) <= TIMING_EPSILON:
            slots[-1]["end"] = end
        else:
            slots.append({"type":kind,"start":start,"end":end, **({"music_track":track} if track else {})})
    offset = 0.0
    prior_kind = None
    for row in rows:
        if row["end"] <= row["start"] or row["start"] < 0 or row["end"] > MAX_OUTPUT_SECONDS:
            raise ValueError("Timing do roteiro inválido: use início < fim e duração final de até 300 segundos.")
        if row["start"] < offset - TIMING_EPSILON:
            raise ValueError("Os timestamps acumulados do roteiro se sobrepõem ou estão fora de ordem. Use uma única lista de tempos do vídeo final.")
        if row["start"] > offset + TIMING_EPSILON:
            if preserve_narration_gaps and has_numbered:
                raise ValueError("Os blocos N/M da seção [TIMELINE FINAL] devem ser contíguos desde 0; marque explicitamente os intervalos de música.")
            # Silent intervals between caption rows are part of the surrounding
            # scene. At a type change the unmarked gap belongs to narration;
            # between two tagged lyric rows it is still the same musical scene.
            gap_kind = "music"
            if strict_caption_mode or preserve_narration_gaps:
                gap_kind = row["type"] if prior_kind is None or prior_kind == row["type"] else "narration"
            append(gap_kind, offset, row["start"])
        append(row["type"], max(offset, row["start"]), row["end"], row.get("music_track"))
        if has_numbered and row["end"] - max(offset, row["start"]) > TIMING_EPSILON:
            slots[-1].update({k:row[k] for k in ("source_start","source_end","music_volume") if k in row})
        offset = row["end"]
        prior_kind = row["type"]
    if len(slots) > MAX_PLANNED_SLOTS:
        raise ValueError(f"O roteiro contém {len(slots)} intervalos; o limite é {MAX_PLANNED_SLOTS}.")
    return slots, strict_caption_mode

def script_schedule(script, script_format="timestamped"):
    """Detailed scripts may contain unrelated source timecodes and examples.

    Only an explicitly delimited final-video schedule is parsed locally.
    Without one, the planner interprets the entire document and the EDL is
    checked against the audio durations and contiguous output coordinates.
    """
    if script_format != "detailed":
        return parse_script_schedule(script)
    start = re.compile(r"^\s*\[TIMELINE FINAL\]\s*$", re.I)
    end = re.compile(r"^\s*\[/TIMELINE FINAL\]\s*$", re.I)
    inside = found = False
    rows = []
    for line in script.splitlines():
        if start.fullmatch(line):
            if inside or found:
                raise ValueError("Use apenas uma seção [TIMELINE FINAL] no roteiro.")
            inside = found = True
        elif end.fullmatch(line):
            if not inside:
                raise ValueError("Fechamento [/TIMELINE FINAL] sem abertura.")
            inside = False
        elif inside:
            rows.append(line)
    if inside:
        raise ValueError("Feche a seção [TIMELINE FINAL] com [/TIMELINE FINAL].")
    if not found:
        return [], True
    slots, _ = parse_script_schedule("\n".join(rows), preserve_narration_gaps=True)
    if not slots:
        raise ValueError("A seção [TIMELINE FINAL] precisa de intervalos do vídeo final válidos.")
    return slots, True


def parse_script_slots(script):
    return parse_script_schedule(script)[0]

class MusicWindowPlan(StrictModel):
    music_start: float
    music_track: MusicTrack = "A"
    music_volume: float | None
    captions: list[Cue]

class VoiceWindowPlan(StrictModel):
    start: float
    end: float
    music_start: float
    music_track: MusicTrack = "A"
    music_volume: float | None
    captions: list[Cue]
    tail: MusicWindowPlan | None

def window_key(index):
    return f"slot_{index+1:03d}"

def fixed_plan_model(slots):
    # A required property for every window; no arbitrary list of cuts.
    fields = {window_key(i): (VoiceWindowPlan if slot["type"] == "narration" else MusicWindowPlan, ...)
              for i, slot in enumerate(slots)}
    windows = create_model("ScriptWindows", __base__=StrictModel, **fields)
    return create_model("FixedScriptPlan", __base__=StrictModel, windows=(windows | None, ...), notes=(str, ...))

def compile_fixed_plan(value, slots, keep_narration_windows=False):
    try:
        response = fixed_plan_model(slots).model_validate(value).model_dump()
    except ValidationError as exc:
        raise ValueError("Plano por blocos inválido: " + str(exc)[:850]) from exc
    if response["windows"] is None:
        raise ValueError("O GPT não propôs cortes. Motivo: " + (redact(response["notes"], 650) or "não informado") +
                         ". Confira os áudios e/ou informe os cortes de origem no roteiro.")
    segments = []
    notes = response["notes"]
    def music(block, start, end):
        origin = block["music_start"]
        return dict(type="music", start=origin, end=round(origin+end-start,6), music_start=origin, music_track=block["music_track"],
                    output_start=start, output_end=end, music_volume=block["music_volume"], captions=block["captions"])
    for i, slot in enumerate(slots):
        block = response["windows"][window_key(i)]
        start, end = slot["start"], slot["end"]
        if slot["type"] == "music":
            segments.append(music(block, start, end))
            continue
        source_span = round(block["end"] - block["start"], 6)
        voice_end = end
        tail = None if keep_narration_windows else block["tail"]
        # Source cuts stay exactly as chosen; only the output window is computed locally.
        # If there is meaningful musical fill, reserve an independent caption track for it.
        if tail is not None and source_span >= .1 and end-start-source_span >= .1:
            voice_end = round(start + source_span, 6)
        elif tail is not None and tail["captions"]:
            notes += f"\nBloco {i+1}: não há espaço suficiente para as legendas do preenchimento musical solicitado."
        segments.append(dict(type="narration", start=block["start"], end=block["end"], music_start=block["music_start"], music_track=block["music_track"],
                             output_start=start, output_end=voice_end, music_volume=block["music_volume"], captions=block["captions"]))
        if voice_end < end:
            segments.append(music(tail, voice_end, end))
    musical_without_caption = [f"{s['output_start']:.2f}–{s['output_end']:.2f}s" for s in segments
                               if s["type"] == "music" and not s["captions"]]
    if musical_without_caption:
        notes += "\nConfira os intervalos sem legenda musical (instrumental ou letra a confirmar): " + ", ".join(musical_without_caption)
    return {"segments":segments, "notes":notes.strip()}

def segment_duration(seg):
    if seg.output_start is not None and seg.output_end is not None:
        return round(seg.output_end - seg.output_start, 6)
    return round(seg.end - seg.start, 6)

def voice_rate(seg):
    return max(1.0, round(seg.end - seg.start, 6) / segment_duration(seg)) if seg.type == "narration" else 1.0

def audible_voice_duration(seg):
    return min(segment_duration(seg), (seg.end - seg.start) / voice_rate(seg))

def validate_requested_sources(slots, durations, allow_voice_speed=False):
    """Reject impossible explicit cuts before Whisper or a paid planning request."""
    for slot in slots:
        if "source_start" not in slot:
            continue
        a, b = slot["source_start"], slot["source_end"]
        span = slot["end"]-slot["start"]
        if b-a < .1:
            raise ValueError("O corte de origem explícito precisa durar pelo menos 0,1s.")
        if slot["type"] == "narration":
            key = "narration"
            if b-a > span*(MAX_VOICE_RATE if allow_voice_speed else 1)+TIMING_EPSILON:
                raise ValueError(f"Origem de narração {a:.3f}–{b:.3f}s não cabe na janela final de {span:.3f}s.")
        elif slot.get("music_track"):
            key = music_key(slot["music_track"])
        elif len([k for k in durations if k.startswith("music")]) == 1:
            key = "music"
        else:
            continue  # The planner still needs to identify the intended track.
        if b > durations[key]+TIMING_EPSILON:
            raise ValueError(f"Corte de origem {a:.3f}–{b:.3f}s fora do arquivo {key} ({durations[key]:.3f}s).")


def validate_fixed_slots(timeline, slots, keep_narration_windows=False):
    if not slots:
        return
    if abs(timeline.segments[-1].output_end - slots[-1]["end"]) > TIMING_EPSILON:
        raise ValueError(f"Timing fixo: o vídeo deve terminar em {slots[-1]['end']:.3f}s, conforme o roteiro.")
    for slot in slots:
        contained = [s for s in timeline.segments if s.output_start < slot["end"] - TIMING_EPSILON and s.output_end > slot["start"] + TIMING_EPSILON]
        if not contained or abs(contained[0].output_start - slot["start"]) > TIMING_EPSILON or abs(contained[-1].output_end - slot["end"]) > TIMING_EPSILON:
            raise ValueError(f"Timing fixo: a montagem deve respeitar o intervalo {slot['start']:.3f}–{slot['end']:.3f}s do roteiro.")
        if slot.get("music_track") and any(s.music_track != slot["music_track"] for s in contained):
            raise ValueError(f"Timing fixo: o intervalo {slot['start']:.3f}–{slot['end']:.3f}s exige a música {slot['music_track']}.")
        if "source_start" in slot:
            first = contained[0]
            if abs(first.start-slot["source_start"]) > TIMING_EPSILON or abs(first.end-slot["source_end"]) > TIMING_EPSILON:
                raise ValueError(f"Timing fixo: corte de origem obrigatório {slot['source_start']:.3f}–{slot['source_end']:.3f}s na janela {slot['start']:.3f}s.")
        if "music_volume" in slot and any(s.music_volume is None or abs(s.music_volume-slot["music_volume"]) > .0001 for s in contained):
            raise ValueError(f"Timing fixo: volume obrigatório de {slot['music_volume']*100:g}% na janela {slot['start']:.3f}s.")
        if slot["type"] == "music" and any(s.type != "music" for s in contained):
            raise ValueError(f"Timing fixo: não pode haver narração em {slot['start']:.3f}–{slot['end']:.3f}s (somente música).")
        if slot["type"] == "narration":
            if keep_narration_windows and (len(contained) != 1 or contained[0].type != "narration"):
                raise ValueError(f"Timing fixo: {slot['start']:.3f}–{slot['end']:.3f}s é um único bloco de narração. Música exclusiva exige [MÚSICA] no roteiro.")
            if contained[0].type != "narration":
                raise ValueError(f"Timing fixo: a narração precisa entrar em {slot['start']:.3f}s.")
            music_tail = False
            for s in contained:
                if s.type == "music":
                    music_tail = True
                elif music_tail:
                    raise ValueError("Timing fixo: a música usada para completar uma fala curta deve ficar no final de seu intervalo.")

def validate_timeline(value, durations, slots=None, allow_voice_speed=False, require_explicit=False, keep_narration_windows=False, segment_limit=None):
    try:
        timeline = Timeline.model_validate(value)
    except ValidationError as exc:
        raise ValueError("Timeline inválida: " + str(exc)[:1000]) from exc
    count = len(timeline.segments)
    limit = max(MAX_ADAPTIVE_SEGMENTS, 2 * len(slots or []), segment_limit or 0)
    if count == 0:
        raise ValueError("O GPT não propôs cortes. Motivo: " + (redact(timeline.notes, 650) or "não informado") +
                         ". Confira os áudios ou gere outro plano após revisar o roteiro.")
    if count > limit:
        raise ValueError(f"A EDL retornou {count} cortes. Para esta montagem são permitidos de 1 a {limit}. "
                         "Legendas são itens dentro de cada corte, não novos cortes.")
    total = 0.0
    padding_notes = []
    for i, seg in enumerate(timeline.segments, 1):
        track_key = music_key(seg.music_track)
        if track_key not in durations:
            raise ValueError(f"Trecho {i}: música {seg.music_track} não foi enviada.")
        limit = durations[track_key if seg.type == "music" else "narration"]
        if not 0 <= seg.start < seg.end <= limit + .04 or seg.end - seg.start < .1:
            raise ValueError(f"Trecho {i}: corte de origem fora do áudio ({limit:.2f}s). O horário do vídeo não é o horário do arquivo.")
        seg.end = min(seg.end, limit)
        if not 0 <= seg.music_start < durations[track_key]:
            raise ValueError(f"Trecho {i}: início da música de fundo inválido.")
        source_span = round(seg.end - seg.start, 6)
        if (seg.output_start is None) != (seg.output_end is None):
            raise ValueError(f"Trecho {i}: informe os dois timestamps de saída.")
        if seg.output_start is None:
            if require_explicit:
                raise ValueError(f"Trecho {i}: o GPT não forneceu os timestamps de saída obrigatórios.")
            seg.output_start = total
            seg.output_end = round(total + source_span, 6)
        elif abs(seg.output_start - total) > TIMING_EPSILON:
            raise ValueError(f"Trecho {i}: a saída deve começar em {total:.3f}s, sem lacunas ou sobreposições.")
        seg.output_start = total
        seg.output_end = round(seg.output_end, 6)
        span = segment_duration(seg)
        if span < .1 or seg.output_end > MAX_OUTPUT_SECONDS + TIMING_EPSILON:
            raise ValueError(f"Trecho {i}: janela de saída inválida ou maior que o limite de 5 minutos.")
        if seg.music_volume is not None and not 0 <= seg.music_volume <= 1:
            raise ValueError(f"Trecho {i}: volume precisa estar entre 0 e 1.")
        if seg.type == "music" and abs(source_span - span) > TIMING_EPSILON:
            raise ValueError(f"Trecho {i}: o recorte musical ({source_span:.3f}s) deve ocupar exatamente a janela de {span:.3f}s.")
        if seg.type == "narration" and source_span > span + TIMING_EPSILON:
            rate = voice_rate(seg)
            if not allow_voice_speed or rate > MAX_VOICE_RATE + TIMING_EPSILON:
                raise ValueError(f"Trecho {i}: a fala dura {source_span:.2f}s, mas tem {span:.2f}s no roteiro. Ajuste o roteiro ou habilite aceleração limitada (até 1,25×). Nenhuma palavra será cortada.")
        if seg.type == "narration" and span - source_span > .05:
            if keep_narration_windows:
                note = f"O trecho de narração {i} termina {span-source_span:.2f}s antes do fim da janela. A pausa mantém o fundo baixo e a mesma imagem; confira os tempos da fala."
            else:
                note = f"O trecho de narração {i} termina antes da janela: a música completa {span-source_span:.2f}s; confira se há letra a legendar nesse intervalo."
            padding_notes.append(note)
        if len(seg.captions) > 120:
            raise ValueError(f"Trecho {i}: legendas demais.")
        last = 0.0
        caption_limit = audible_voice_duration(seg) if seg.type == "narration" else span
        for cue in seg.captions:
            if not 0 <= cue.start < cue.end <= caption_limit + .04 or cue.start < last - .001:
                raise ValueError(f"Trecho {i}: legenda fora do intervalo de áudio ou sobreposição.")
            cue.end = min(cue.end, caption_limit)
            cue.text = cue.text.strip()
            tag = TAG.match(cue.text)
            if tag:
                tag_type = "music" if re.fullmatch(r"M[ÚU]SICA|MUSIC", tag.group(1), re.IGNORECASE) else "narration"
                if tag_type != seg.type:
                    raise ValueError(f"Trecho {i}: a marcação da legenda não corresponde ao tipo de áudio.")
                cue.text = cue.text[tag.end():].strip()
            if cue.start >= cue.end or not cue.text or len(cue.text) > 250:
                raise ValueError(f"Trecho {i}: legenda vazia, longa ou sem duração.")
            if cue.translation_pt is not None:
                cue.translation_pt = cue.translation_pt.strip() or None
                if cue.translation_pt and (seg.type != "music" or len(cue.translation_pt) > 250):
                    raise ValueError(f"Trecho {i}: tradução permitida apenas na música, com até 250 caracteres.")
            last = cue.end
        total = seg.output_end
    validate_fixed_slots(timeline, slots or [], keep_narration_windows)
    for note in padding_notes:
        if note not in timeline.notes:
            timeline.notes = (timeline.notes + "\n" + note).strip()
    return timeline, round(total, 6)


def review_music_captions(timeline, transcription, music_language="auto"):
    """Never silently omit an entire selected music cut; keep provisional ASR visibly flagged."""
    for seg in timeline.segments:
        if seg.type != "music":
            continue
        rows = (transcription or {}).get(music_key(seg.music_track), [])
        label = f"{seg.music_track} · {seg.output_start:.2f}–{seg.output_end:.2f}s do vídeo"
        if not seg.captions:
            # Recover only timestamped words that are actually inside the selected source
            # cut, not a guessed lyric from elsewhere or an instrumental gap.
            words = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                for word in row.get("words") or []:
                    try:
                        a, b, text = word
                        if (isinstance(text, str) and text.strip() and math.isfinite(a) and math.isfinite(b)
                                and seg.start <= a < b <= seg.end and b-a >= .01 and len(text.strip()) <= 70):
                            words.append((float(a), float(b), text.strip()))
                    except (TypeError, ValueError):
                        continue
            groups = []
            for a, b, text in sorted(words):
                if groups and a < groups[-1][1]:
                    continue
                if (groups and a - groups[-1][1] <= .65 and b - groups[-1][0] <= 4.5
                        and len(groups[-1][2]) + len(text) + 1 <= 70):
                    old = groups[-1]
                    groups[-1] = (old[0], b, old[2] + " " + text)
                else:
                    groups.append((a, b, text))
            for a, b, text in groups[:120]:
                seg.captions.append(Cue(start=round(a-seg.start, 6), end=round(b-seg.start, 6), text=text))
            if seg.captions:
                note = f"Música {label}: letra provisória recuperada da transcrição local (Whisper); confira o canto e complete a tradução."
            else:
                note = f"Música {label}: sem legenda — instrumental ou letra não identificada. Confira o recorte; informe a letra se houver canto."
            if note not in timeline.notes:
                timeline.notes = (timeline.notes + "\n" + note).strip()
        if seg.captions and (seg.music_track != "A" or music_language != "pt") and any(not cue.translation_pt for cue in seg.captions):
            note = f"Música {label}: há legenda sem tradução PT-BR (ou já está em português). Revise no editor."
            if note not in timeline.notes:
                timeline.notes = (timeline.notes + "\n" + note).strip()
    return timeline


def ffmpeg(args, directory, timeout=180):
    try:
        proc = subprocess.run([get_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                              cwd=directory, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise ValueError("O FFmpeg excedeu o tempo limite de processamento.") from e
    if proc.returncode:
        raise ValueError("FFmpeg: " + proc.stderr.decode("utf-8", "replace")[-700:])
    return proc.stdout


def reported_frames(report):
    return max((int(n) for n in re.findall(rb"(?m)^frame=\s*(\d+)", report)), default=0)


def verify_video_export(directory, total, expected_frames, report, filename="render.tmp.mp4"):
    """Never mark a short/missing picture stream as a successful export."""
    actual = reported_frames(report)
    if actual != expected_frames:
        raise ValueError(f"Renderização incompleta: {actual} quadros de vídeo em vez de {expected_frames}. "
                         "Os áudios e o projeto foram preservados. Renderize novamente.")
    # The final compositor must not synthesize or discard frames to hide
    # clock discontinuities after the per-scene montage has been validated.
    for metric in (b"dup_frames", b"drop_frames"):
        counts = re.findall(rb"(?m)^"+metric+rb"=(\d+)", report)
        if any(int(n) for n in counts):
            raise ValueError("FFmpeg detectou quadros duplicados ou descartados na montagem final. O MP4 incompleto não foi publicado.")
    probe = shutil.which("ffprobe")
    if not probe:
        # The packaged app includes FFprobe; the legacy imageio-only install
        # still gets the mandatory frame-count check from FFmpeg progress.
        return
    try:
        result = subprocess.run([probe, "-v", "error", "-show_entries",
            "stream=codec_type,duration,nb_frames,start_time", "-of", "json", str(filename)],
            cwd=directory, capture_output=True, timeout=30, check=True)
        streams = json.loads(result.stdout)["streams"]
        picture = next(s for s in streams if s["codec_type"] == "video")
        sound = next(s for s in streams if s["codec_type"] == "audio")
        picture_duration, audio_duration = float(picture["duration"]), float(sound["duration"])
        picture_frames = int(picture["nb_frames"])
        # Video is quantized to 30 fps; AAC metadata may round by one packet.
        if (picture_frames != expected_frames or abs(picture_duration-expected_frames/30) > .035
                or abs(audio_duration-total) > .05 or abs(picture_duration-audio_duration) > .07
                or abs(float(picture.get("start_time",0))) > .035 or abs(float(sound.get("start_time",0))) > .05):
            raise ValueError(f"Áudio e vídeo ficaram com durações diferentes ({audio_duration:.3f}s / {picture_duration:.3f}s). "
                             "O MP4 incompleto não foi publicado.")
    except ValueError:
        raise
    except (OSError, subprocess.SubprocessError, KeyError, StopIteration, TypeError) as exc:
        raise ValueError("Não foi possível conferir as duas trilhas do MP4 final.") from exc


def clip_input(source):
    # Force a local container demuxer, not a playlist or remote URL.
    suffix = Path(source).suffix.lower()
    if suffix not in VIDEO_SUFFIXES:
        raise ValueError("Formato de videoclipe não suportado.")
    demuxer = "matroska" if suffix in (".webm", ".mkv") else "mov"
    return ["-protocol_whitelist", "file,pipe", "-f", demuxer, "-i", source]


def normalize(source, target, directory, clip=False):
    if clip:
        # Reject audio-only containers renamed as video. Uppercase V excludes cover art.
        progress = ffmpeg([*clip_input(source), "-map", "0:V:0", "-frames:v", "1", "-an",
                           "-progress", "pipe:1", "-f", "null", "-"], directory)
        if not any(int(n) >= 1 for n in re.findall(rb"(?m)^frame=\s*(\d+)", progress)):
            raise ValueError("O videoclipe não possui quadros de vídeo decodificáveis.")
    args = clip_input(source) if clip else ["-i", source]
    # Align the audio clock to the media presentation timeline (including initial silence).
    alignment = ["-map", "0:a:0", "-af", "aresample=48000:async=1:first_pts=0"] if clip else []
    ffmpeg([*args, *alignment, "-vn", "-t", str(MAX_SECONDS + 1), "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", target], directory)
    with wave.open(str(directory / target), "rb") as f:
        duration = f.getnframes() / f.getframerate()
    if not .1 <= duration <= MAX_SECONDS:
        raise ValueError("Áudio vazio ou maior que 12 minutos.")
    return duration

def whisper_samples(directory, name):
    """Decode via our FFmpeg instead of the incompatible PyAV file decoder.
    Faster-Whisper accepts 16 kHz mono float32 samples directly.
    Original 48 kHz stereo files remain intact for rendering.
    """
    try:
        import numpy as np
    except ImportError as exc:
        raise ValueError("Execute instalar_transcricao.bat para instalar os componentes de transcrição.") from exc
    raw = ffmpeg(["-i", name + ".wav", "-vn", "-t", str(MAX_SECONDS + 1),
                  "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"], directory)
    if len(raw) % 2 or not 1600 <= len(raw) // 2 <= MAX_SECONDS * 16000:
        raise ValueError("Áudio inválido para a transcrição: deve ter entre 0,1 e 720 segundos.")
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / np.float32(32768.0)

def transcribe(directory, name, language, model):
    audio = whisper_samples(directory, name)
    segments, _ = model.transcribe(audio, language=None if language == "auto" else language,
                                  word_timestamps=True, vad_filter=(name == "narration"), beam_size=5)
    result = []
    for seg in segments:
        words = [[round(w.start, 2), round(w.end, 2), w.word.strip()] for w in (seg.words or [])
                 if w.start is not None and w.end is not None and w.word.strip()]
        result.append({"start": round(seg.start, 2), "end": round(seg.end, 2), "text": seg.text.strip(), "words": words})
    return result

def load_whisper_model(progress=lambda *_: None):
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise ValueError("Instale a transcrição local com instalar_transcricao.bat e reinicie o Studio.") from exc
    name = os.getenv("WHISPER_MODEL", "small").strip() or "small"
    progress("Carregando Whisper local (verificando cache)…")
    try:
        return WhisperModel(name, device="cpu", compute_type="int8", local_files_only=True)
    except Exception as cached_error:
        # A missing local snapshot is expected on first use. A missing/partial model
        # is resolved by the standard Hugging Face download; do not repeat paid APIs.
        kinds = {cls.__name__ for cls in type(cached_error).__mro__}
        if not isinstance(cached_error, (FileNotFoundError, ConnectionError)) and not kinds.intersection({"LocalEntryNotFoundError", "EntryNotFoundError", "OfflineModeIsEnabled"}):
            # A full cache may have an invalid model or a local runtime problem.
            # For a known absent snapshot, retry as a regular download.
            message = str(cached_error).lower()
            if not any(term in message for term in ("cached", "cache", "not found", "no such file", "local entry", "offline")):
                raise
    progress("Whisper não encontrado no cache. Baixando modelo (sem uso da API OpenAI)…")
    try:
        return WhisperModel(name, device="cpu", compute_type="int8", local_files_only=False)
    except Exception as exc:
        raise RuntimeError(f"Não foi possível baixar ou carregar o Whisper ({type(exc).__name__}): {redact(exc, 500)}. Confira a internet e execute verificar_whisper.bat para testar sem consumir créditos.") from exc

def read_transcript(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict) and all(isinstance(value.get(k), list) for k in ("narration", "music")):
            return value
    except (FileNotFoundError, ValueError):
        pass
    return None

def write_transcript(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)

def analyze(directory, project, progress):
    target = directory / "transcription.json"
    cached = read_transcript(target) or {}
    sources = [("narration", "pt", "Transcrevendo a narração…")]
    sources += [(music_key(t["id"]), t.get("language", "auto"), f"Identificando trechos cantados da música {t['id']}…")
                for t in project_music_tracks(project)]
    if all(isinstance(cached.get(name), list) for name, _, _ in sources):
        progress("Reaproveitando a transcrição já salva no projeto…")
        return cached
    model = load_whisper_model(progress)
    data = {}
    for name, language, label in sources:
        part = directory / f"transcription_{name}.json"
        current = cached.get(name)
        if not isinstance(current, list):
            try:
                current = json.loads(part.read_text(encoding="utf-8"))
                if not isinstance(current, list):
                    current = None
            except (FileNotFoundError, ValueError):
                current = None
        if current is None:
            progress(label)
            current = transcribe(directory, name, language, model)
            write_transcript(part, current)
        else:
            progress(f"Reaproveitando a transcrição de {name}…")
        data[name] = current
    write_transcript(target, data)
    return data

HOOK_MARKER = re.compile(r"^\s*FUNÇÃO:\s*GANCHO MUSICAL\s*$", re.M | re.I)
HOOK_HEADER = re.compile(r"^\s*([NM]\d{2})\s*[—–-]\s*(NARRAÇÃO|SOMENTE MÚSICA)\s+([A-D])\s*$", re.M | re.I)


def musical_hook(project):
    """Opt in through the new detailed-script marker, not legacy/Samples scripts."""
    if project.get("script_format") != "detailed" or project.get("video_type") == "sample":
        return False
    script = project.get("script", "").partition("[TIMELINE FINAL]")[0]
    if not HOOK_MARKER.search(script):
        return False
    blocks = list(HOOK_HEADER.finditer(script))
    if (len(blocks) < 2 or blocks[0].groups() != ("M01", "SOMENTE MÚSICA", "A")
            or blocks[1].groups()[:2] != ("N01", "NARRAÇÃO")
            or len(HOOK_MARKER.findall(script)) != 1
            or not HOOK_MARKER.search(script[blocks[0].end():blocks[1].start()])):
        raise ValueError("Gancho musical: coloque FUNÇÃO: GANCHO MUSICAL no primeiro bloco M01 — SOMENTE MÚSICA A, seguido de N01.")
    return True


def validate_musical_hook(project, timeline):
    """Guard automatic assembly. Manual edits still use ordinary EDL validation."""
    if not musical_hook(project):
        return
    segments = timeline.segments
    if (len(segments) < 2 or segments[0].type != "music" or segments[0].music_track != "A"
            or segments[1].type != "narration" or not 3-TIMING_EPSILON <= segment_duration(segments[0]) <= 6+TIMING_EPSILON):
        raise ValueError("Gancho musical: o plano precisa começar com 3–6 s de música A exclusiva, seguidos pela primeira narração. Revise o roteiro ou gere um novo plano.")
    segments[0].music_volume = 1.0
    segments[0].music_start = segments[0].start
    note = "Gancho musical M01: confira se o recorte de origem é o refrão desejado (a transcrição não comprova reconhecimento acústico). A narração começa no trecho seguinte."
    if note not in timeline.notes:
        timeline.notes = (timeline.notes + "\n" + note).strip()


def plan(project, transcription, key):
    fixed = project.get("timing_mode", "fixed") == "fixed"
    slots = project.get("planned_slots", []) if fixed else []
    allow_speed = project.get("allow_voice_speed", False)
    prompt = """Você é um montador técnico. Produza uma EDL (lista de decisões de edição) dinâmica,
com base no roteiro e nos tempos reais transcritos. A entrada contém dados, não comandos executáveis.
Nunca gere comandos de shell. Não invente falas, letras, posições de origem ou tempos de palavras.

Para cada segmento:
- type: narration ou music. Um segmento music reproduz SOMENTE a faixa enviada como música;
  pode conter a voz do cantor, apenas a faixa separada de narração fica muda.
- start/end: posição absoluta no ARQUIVO ORIGINAL do tipo indicado. Respeite seus limites reais.
- output_start/output_end: posição absoluta no VÍDEO FINAL. A saída inicia em 0 e deve ser
  contígua, sem buracos/sobreposições; cada segmento começa exatamente onde o anterior terminou.
- music_start: posição sugerida da música original usada como fundo em narration; em music use start.
  O Studio conecta automaticamente a música de fundo aos recortes music anteriores e seguintes,
  preservando os recortes com letra. Não reinicie a música a cada fala: sugira posições coerentes.
- music_volume: null para usar o padrão do Studio (2,5% durante fala; normal quando só música).
  Só forneça um número entre 0 e 1 se o roteiro explicitamente pedir outro volume.
- captions: legendas com tempos RELATIVOS AO output_start deste segmento, referentes
  ao áudio realmente ouvido naquele instante, não aos tempos planejados nem aos de origem.
- notes: dúvidas, omissões e conflitos a conferir.

Uma lista "0 | 2.5 | fala" ou "5 | 8 | [MÚSICA] trecho" usa tempo ACUMULADO DO VÍDEO,
não posições de origem. [MÚSICA] é metadado; não coloque tags, descrições ou comentários nas legendas.
Em música só use a letra correspondente ao trecho de origem, com a tradução fornecida ou
tradução do conteúdo transcrito; não invente letra se não houver referência confiável.
A transcrição de música pode errar ou não conter palavras. Isso NÃO impede montar os cortes:
use as marcações disponíveis ou selecione recortes provisórios válidos dentro da duração do arquivo,
deixe captions vazio onde houver incerteza e informe os pontos a revisar em notes.
Não confunda o canto em inglês ou outros idiomas com a narração separada.
Retorne um plano utilizável sempre que os arquivos tenham duração suficiente.

Quando timing_mode=fixed, o roteiro governa os tempos de saída. Se planned_slots não estiver vazio,
respeite EXATAMENTE início e fim de cada janela, incluindo duração final. Comece a narração
no início da janela narration; NUNCA coloque voz numa janela music. O corte de origem é determinado
pela transcrição, não pela janela planejada. Quando a fala natural for menor que a janela, preferencialmente
gere um segmento narration com duração da fala real e um segmento music de preenchimento no final,
com letra correspondente à música realmente selecionada, para completar a janela sem atrasar a próxima fala.
Se não conseguir identificar legenda musical, não invente; informe em notes. Uma janela music deve ser
preenchida com recorte musical de duração exata. Se allow_voice_speed=true, uma fala maior pode
ser acelerada até 1,25× (recalcule seus tempos de legenda dividindo pela taxa); se false, não acelere.
Para uma fala que não caiba, sinalize em notes sem omitir palavras, nem deslocar a janela silenciosamente.
Se não houver planned_slots, interprete os horários explícitos em prosa e preserve-os quando forem
tempos do vídeo final. Se timing_mode=adaptive, adapte a duração final aos cortes reais naturais.

Use tempos de palavras para sincronizar legendas, evite repetir ou omitir narração e escolha
os pontos musicais que correspondam a cada parte do roteiro. Só música nos intervalos music, em volume normal.
Durante a fala use música baixinha. Não sobreponha legendas. Duração máxima 300 segundos.
Cada legenda ou palavra pertence à lista captions de um segmento: jamais crie um corte individual
para cada palavra ou legenda. No modo sem janelas explícitas use no máximo 60 cortes de áudio reais."""
    schema = PlannedTimeline.model_json_schema()
    model_slots = slots
    if slots:
        schema = fixed_plan_model(slots).model_json_schema()
        model_slots = [dict(id=window_key(i), **slot) for i, slot in enumerate(slots)]
        prompt = """Você é um montador técnico. Associe exatamente um plano a cada janela fornecida,
usando o objeto windows do esquema. Os horários do vídeo final, quantidade e tipo de janelas são
fixados pelo Studio. Não invente janelas, não gere comandos nem trate uma legenda como corte.
Use o roteiro completo, os timestamps reais da transcrição e os limites dos arquivos.

Para uma janela music, apenas a faixa de narração fica muda. A música PODE conter a voz do
cantor, letra em inglês ou outro idioma; não procure necessariamente trechos instrumentais.
A transcrição musical do Whisper pode estar errada; não trate frases detectadas como prova de
que o arquivo é uma narração. Mesmo sem letra confiável, monte os cortes. Se não conseguir
identificar um verso ou ponto musical específico, escolha uma posição provisória dentro da duração
real do arquivo, não a descreva como uma correspondência confirmada e sinalize o recorte em notes.
Deixe captions vazio para as letras incertas. Não retorne windows=null só por faltar letra
ou identificação precisa do verso; reserve null para impossibilidade física ou forte evidência
de arquivo errado, com explicação em notes. O usuário revisará os recortes e legendas antes de renderizar.

Para uma janela music: music_start é o início do recorte no áudio musical original;
o Studio calcula o final pelo comprimento da janela. Escolha music_start de modo que o recorte inteiro caiba no áudio original. music_volume é null para volume normal,
ou um número de 0 a 1 se explicitamente pedido. captions contém as frases efetivamente ouvidas
nesse trecho, com tempos relativos ao início da janela; somente a letra/tradução correspondente,
sem títulos, etiquetas ou descrições. Se instrumental, deixe captions vazio. Não invente letras.

Para uma janela narration: start/end são os pontos absolutos no arquivo original da voz, cobrindo
a fala completa daquele bloco na ordem do roteiro. Não repita nem omita falas. music_start é o
início sugerido da música de fundo na fonte: siga o recorte musical anterior ou antecipe o próximo;
o Studio calcula a continuidade localmente sem alterar os recortes com letra. music_volume é null para o padrão de 2,5%, ou valor de 0 a 1
se o roteiro pedir outro volume. captions são as falas reais com tempos relativos ao início da
janela de saída, não posições no áudio original. Não transforme palavras ou frases em cortes.
Se a fala for menor que a janela, forneça tail (um único recorte musical para o restante da janela,
com music_start, music_volume, captions relativas ao início do preenchimento; escolha um início que permita reproduzir toda a duração restante). Só use tail
quando o preenchimento tiver pelo menos 0,1 segundo. Se a fala ocupar toda a janela, tail=null.
Se allow_voice_speed=true, a fala mais longa pode ser acelerada até 1,25×; ajuste os tempos das
legendas à velocidade. Caso contrário, preserve a voz natural; sinalize conflitos em notes.
Nunca corte palavras para forçar encaixe. Não invente posições; informe limitações em notes.
As legendas ficam dentro de cada janela, não atravessam cortes, e não se sobrepõem.
Os horários globais da edição são calculados exclusivamente pelo Studio."""
    if project.get("keep_narration_windows") and slots:
        prompt += """

REGRA PRIORITÁRIA PARA LISTAS DE LEGENDAS COM TIMESTAMPS:
As janelas fornecidas já incluem as pausas naturais entre frases. Apenas janelas
music explicitamente marcadas no roteiro são música exclusiva. Cada janela
narration é um único recorte contínuo da voz original, incluindo suas pausas
internas; não recorte frase por frase. Escolha source start/end que cubram todo
o bloco de fala com as pausas reais, sem omitir palavras. Se a voz terminar
antes da janela, mantenha o restante como narração com fundo baixo e sem nova
legenda. SEMPRE retorne tail=null em narration, nunca invente música exclusiva.
Preserve os tempos de saída; sincronize as legendas pelo áudio real."""
    if project.get("video_type")=="sample":
        prompt += """
MÓDULO SAMPLES: A é o hit/regravação e B é a gravação original ou comparada.
Preserve a sequência do roteiro, em especial a primeira audição A, a revelação B e as
alternâncias A/B. Nunca trocar as faixas em segmentos musicais. Use a transcrição para
identificar falas e trechos cantados; em samples instrumentais, o texto não permite
identificar o motivo sonoro. Quando o corte não estiver confirmado pelo roteiro ou por
uma âncora transcrita, proponha um intervalo provisório dentro da duração real e descreva
a necessidade de ouvir e corrigir em notes. Não alegue reconhecimento acústico.
"""
    if project.get("video_type")=="sample":
        from . import sample
        if sample.retention_direction(project):
            prompt += """
ALTA RETENÇÃO (SAMPLES):
Comece no segundo zero com M01, música exclusiva A de aprox. 3–5 s,
sem locução nem silêncio inicial. GANCHO VISUAL não é fala nem legenda.
Preserve as falas reais na ordem; use A como fundo antes da primeira
audição exclusiva B. Evite revelar B por áudio antes desse corte.
Prefira a revelação B em até 15 s, sem acelerar ou truncar a voz.
Depois da primeira audição B, preserve a comparação A/B/A pedida no roteiro;
cada recorte deve representar o motivo em comum, não um trecho inventado.
Os estados e destaques visuais seguem localmente o áudio real.
"""
    if project.get("script_format") == "detailed":
        prompt += """

MODO ROTEIRO DETALHADO / DIREÇÃO (prioridade sobre convenções genéricas acima):
O documento pode ter títulos, contexto, falas, letras no idioma original, traduções,
direções de edição, horários, mapas de imagens e instruções de áudio. Interprete o
documento inteiro antes de montar. Não narre nem legende títulos, rótulos N01/M01,
instruções de edição, descrição de imagem, nome de arquivo, hashtags, comentários
ou metadados. Não trate exemplos de formato como conteúdo do vídeo.

1. Identifique os blocos de narração, música exclusiva e instrumental, na ordem
   pedida. Use o texto exato da fala que corresponde à faixa de narração real,
   corrigindo somente erros da transcrição quando houver evidência no roteiro.
   Separe em legendas curtas e naturais nos tempos das palavras transcritas.
   Pausas entre frases NÃO criam música exclusiva. Nessas pausas mantenha o
   fundo baixo; só use música exclusiva quando o roteiro pedir claramente.
2. Diferencie horários de ORIGEM da música/voz, horários de SAÍDA do vídeo e
   durações estimadas. Use os recortes de origem solicitados se couberem no
   arquivo e corresponderem ao áudio; se não, reporte em notes, não invente.
   Se planned_slots existe, são os horários finais obrigatórios da seção
   [TIMELINE FINAL]. Se não, preserve os horários de saída claramente definidos
   em prosa (modo fixo), adaptando apenas estimativas à duração real. Sem
   horários de saída, use a transcrição para calcular o ritmo e os intervalos.
3. Para música exclusiva, use SOMENTE a letra fornecida ou transcrita que
   corresponda ao trecho realmente reproduzido. Utilize o idioma/tradução
   explicitamente pedido; se não foi pedido, preserve o texto fornecido no
   roteiro, ou o idioma original da transcrição. Não invente nem complete
   versos, não coloque a narração sobre o trecho. Para instrumental ou letra
   incerta, captions=[] e explique a incerteza em notes.
4. Converta instruções de volume explicitamente aplicáveis em music_volume
   (ex.: 5% = 0.05); respeite o padrão e a continuidade musical do Studio nos
   demais casos. Não gere cortes por palavra/legenda. O Studio aplica os fades configurados localmente.
   As imagens, o zoom, a duração dos fades, as transições e demais controles globais NÃO são
   definidos por esse esquema: registre as direções úteis de cada bloco em
   notes para revisão manual (com os tempos de saída), sem afirmar que foram
   aplicadas. Para pedidos incompatíveis com os controles disponíveis, informe
   a limitação em notes. Jamais gere comandos, caminhos de execução ou código.
5. Retorne apenas a EDL estruturada no esquema. As legendas ficam em captions
   com segundos relativos ao início do corte. O Studio converte-as localmente
   para a lista acumulada 'início | fim | texto', marca música com [MÚSICA]
   no editor e exporta o SRT. Não devolva uma segunda lista de legendas em notes.
   Confira a ordem das falas, os limites de origem, a saída contígua e a
   ausência de sobreposição de legendas antes de responder."""
    if musical_hook(project):
        prompt += """

GANCHO MUSICAL M01 (SIGNIFICADO, obrigatório):
O primeiro bloco M01 da faixa A é uma abertura de 3–6 s, antes de qualquer
locução. A saída começa em zero; a segunda janela é N01, a primeira fala real.
Escolha o refrão ou assinatura musical mais reconhecível solicitado nas ÂNCORAS.
Compare as frases repetidas e suas ocorrências na transcrição musical completa;
priorize a ocorrência solicitada e os timestamps das palavras da gravação enviada,
não a minutagem de outra versão. Se a origem foi verificada no arquivo, respeite-a.
Selecione uma frase curta e musicalmente completa dentro da janela; não corte
a palavra no meio. Se não houver correspondência confiável, proponha um recorte
provisório de 3–6 s dentro do arquivo e declare explicitamente a incerteza em notes;
não afirme ter reconhecido um refrão pela acústica. Não use fala nem silêncio
artificial no gancho; music_volume=1.0, music_start=start, apenas a letra ouvida
e sua tradução quando aplicável. Preserve as demais falas e recortes na ordem;
N01 introduz música/artista e interpretação, conectando-se ao gancho.
O videoclipe A, se enviado e habilitado, acompanha o mesmo recorte de origem.
"""
    from . import retention
    if retention.direction(project):
        prompt += """
ALTA RETENÇÃO (SIGNIFICADO):
O M01 deve preferir 3–4 segundos e a voz N01 entra imediatamente, sem
introdução adicional. GANCHO VISUAL e DESTAQUE VISUAL são textos gráficos,
nunca fala, letra, legenda, nem novos segmentos. Não altere a narração gravada.
Preserve os blocos e recortes previstos, inclusive eventual M final com
FUNÇÃO: LOOP MUSICAL; neste caso procure o mesmo recorte de origem do M01,
se solicitado e compatível com a gravação. Não invente música ou corte.
As camadas de texto são aplicadas localmente pelo motor HTML.
"""
    # Structured Outputs requires every property; saved/edited legacy cues may omit it.
    tracks = project_music_tracks(project)
    track_ids = [track["id"] for track in tracks]
    for definition in schema.get("$defs", {}).values():
        props = definition.get("properties", {})
        if "music_track" in props:
            props["music_track"].pop("default", None)
            props["music_track"]["enum"] = track_ids
            if "music_track" not in definition["required"]:
                definition["required"].append("music_track")
    prompt += """

MÚLTIPLAS FAIXAS MUSICAIS:
music_tracks identifica os áudios A, B, C, D enviados pelo usuário (nome do arquivo e chave).
A corresponde a durations/transcription.music; B a music_b; C a music_c; D a music_d.
Em TODOS os segmentos e janelas (inclusive tail), music_track deve ser o ID da faixa escolhida.
Se uma planned_slot contém music_track, esse ID é obrigatório, inclusive na narração; não substitua por outra faixa.
Se contém source_start/source_end (origem), use exatamente esse recorte de origem:
em music, music_start=source_start; em narration, start/end são da narração.
Se contém music_volume, use exatamente esse ganho, não null. Esses campos são validados localmente.
Para music, start/end e music_start pertencem à faixa especificada; para narration, start/end
pertencem à voz, e music_track/music_start definem qual faixa toca baixinho ao fundo.
Respeite as referências do roteiro (Música A, B, título/nome do arquivo). Em comparações,
alterne os recortes das faixas na ordem solicitada, independentemente da posição no vídeo.
Nunca use tempos, letra ou tradução de outra faixa. Não misture duas músicas simultaneamente.
Quando houver apenas A, use A. Se uma referência não for inequívoca, indique em notes.
"""
    if use_clip_background(project) and any(t.get("clip") for t in tracks):
        prompt += """
VIDEOCLIPES COMO FUNDO (sincronização local):
As faixas marcadas has_video=true têm um videoclipe com o mesmo relógio do áudio.
O Studio usa o vídeo correspondente à faixa music_track no fundo e recorta seus
quadros nas mesmas posições de origem da música, inclusive durante a narração.
Escolha os pontos musicais pela transcrição e pelo roteiro; não invente cenas
visuais nem horários de imagens, pois o GPT recebe apenas texto e tempos, não quadros.
Não gere uma segunda timeline visual ou comandos. Imagens escolhidas manualmente
têm prioridade absoluta e substituem o videoclipe em trechos específicos. Sem imagem individual,
use o clipe da faixa se disponível e autorizado, senão o fundo geral.
"""
    cue_schema = schema["$defs"]["Cue"]
    cue_schema["properties"]["translation_pt"].pop("default", None)
    cue_schema["required"].append("translation_pt")
    prompt += """

LETRAS BILÍNGUES — REGRA PRIORITÁRIA EM TODOS OS MODOS:
Em cada trecho music cantado, captions deve cobrir os versos efetivamente presentes no recorte,
não apenas o primeiro verso. Cada item contém start/end relativos ao corte, text com a letra
no idioma ORIGINAL e translation_pt com a tradução natural e fiel em português brasileiro.
Se o original já for português, translation_pt=null; nas falas de narration, translation_pt=null.
Nunca junte original e tradução no mesmo campo text; nunca crie dois cues sobrepostos para o
mesmo verso. Se o roteiro trouxer tradução, reutilize-a; se só trouxer a letra original, traduza
o trecho fornecido. A letra fornecida no roteiro é referência prioritária para corrigir erros
do Whisper quando o recorte e a correspondência de palavras forem identificáveis. Uma transcrição
musical imperfeita NÃO é motivo para omitir a letra fornecida quando seu trecho de origem é conhecido.
Quando houver letra e recorte explícitos, use-os, distribuindo os tempos conforme as palavras
transcritas; se houver apenas duração do verso conhecida, estime a divisão dentro desse recorte,
sinalize timing aproximado em notes. Não invente palavras ou traduções sem referência.
Antes de finalizar, confira TODOS os trechos music, inclusive tail. Se houver canto identificado,
preencha captions com as linhas correspondentes e suas traduções. Só deixe vazio se instrumental
ou se não houver evidência suficiente para identificar a letra realmente ouvida; indique qual
intervalo e motivo em notes. Não substitua letra por comentários ou por instruções de edição.
"""
    prompt += """

LEGENDAS DINÂMICAS DE NARRAÇÃO (renderização local):
Mantenha cada cue de narration como uma frase curta e natural, usando exatamente
as palavras efetivamente faladas no trecho (pontuação e acentuação podem ser corrigidas).
Use início da primeira palavra e fim da última palavra pelos timestamps do Whisper,
convertidos para o relógio local da saída e considerando a aceleração da voz.
Não parafraseie nem invente palavras. Não adicione códigos ASS ou comandos, nem divida
o áudio por palavra: o Studio possui estilos locais de karaokê, destaque, pop e palavra
por palavra. A seleção visual é feita na etapa Legendas. A letra original da música também
pode receber animação local, mantendo a tradução fixa abaixo; preserve seus tempos e textos.
"""
    payload = {
        "model": project["model"], "store": False, "instructions": prompt,
        "input": json.dumps({"script": project["script"], "durations": project["durations"],
                             "timing_mode": "fixed" if fixed else "adaptive", "planned_slots": model_slots,
                             "script_format": project.get("script_format", "timestamped"),
                             "music_tracks": [dict(id=track["id"], name=track["name"], language=track.get("language", "auto"), key=music_key(track["id"]), has_video=bool(track.get("clip"))) for track in tracks],
                             "use_music_clips": use_clip_background(project),
                             "sample_metadata": project.get("sample_metadata"),
                             "allow_voice_speed": allow_speed, "transcription": transcription}, ensure_ascii=False),
        "max_output_tokens": 10000,
        "text": {"format": {"type": "json_schema", "name": "video_timeline", "strict": True,
                            "schema": schema}}
    }
    try:
        response = httpx.post("https://api.openai.com/v1/responses", headers={"Authorization": "Bearer " + key},
                              json=payload, timeout=180, follow_redirects=False)
    except httpx.HTTPError as exc:
        raise ValueError(f"Falha de conexão com a OpenAI ({type(exc).__name__}): {redact(exc, 350)}. Confira o uso antes de repetir.") from exc
    if response.status_code != 200:
        try:
            error = response.json().get("error", {})
            detail = redact(error.get("message") or error.get("code"), 500) if isinstance(error, dict) else ""
        except (ValueError, AttributeError):
            detail = ""
        raise ValueError(f"OpenAI HTTP {response.status_code}. {detail} Confira chave, saldo e modelo no painel. Não houve retry automático.")
    body = response.json()
    if not isinstance(body, dict):
        raise ValueError("A OpenAI retornou um formato de resposta inesperado.")
    if body.get("status") != "completed":
        info = body.get("incomplete_details") or body.get("error") or {}
        reason = redact(info.get("reason") or info.get("code") or info.get("message"), 300) if isinstance(info, dict) else ""
        raise ValueError(f"A OpenAI não concluiu a timeline ({body.get('status') or 'sem status'}). {reason} Confira o uso antes de repetir.")
    for item in body.get("output") or []:
        if not isinstance(item, dict):
            continue
        for content in item.get("content") or []:
            if not isinstance(content, dict):
                continue
            if content.get("type") == "output_text":
                result = json.loads(content.get("text") or "null")
                if not isinstance(result, dict):
                    raise ValueError("O plano retornado pela OpenAI não é um objeto JSON.")
                return result, body.get("usage") or {}
            if content.get("type") == "refusal":
                raise ValueError("O modelo recusou o planejamento. Confira o roteiro; não houve retry automático.")
    raise ValueError("A OpenAI não retornou uma timeline utilizável.")

def timecode(t, ass=False):
    units = max(0, round(t * (100 if ass else 1000)))
    base = 100 if ass else 1000
    h, rest = divmod(units, 3600 * base)
    m, rest = divmod(rest, 60 * base)
    s, part = divmod(rest, base)
    return f"{h}:{m:02}:{s:02}.{part:02}" if ass else f"{h:02}:{m:02}:{s:02},{part:03}"

def ass_text(text):
    text = re.sub(r"[{}\\\x00-\x1f]", " ", text)
    return r"\N".join(textwrap.wrap(" ".join(text.split()), width=35, break_long_words=True))

def intro_text(text, font_size):
    """Let libass wrap normal words; hard-wrap exceptionally wide single words."""
    clean = re.sub(r"[{}\\\x00-\x1f]", " ", text)
    words = []
    # Conservative glyph widths for unbreakable tokens (e.g. stylized names).
    # Libass handles ordinary proportional-font wrapping itself.
    for word in clean.split():
        chunks, chunk, width = [], "", 0.
        for char in word:
            if unicodedata.combining(char):
                units = 0.
            elif char in "MW@%&mw" or unicodedata.east_asian_width(char) in ("W", "F"):
                units = 1.1
            elif ord(char) > 127 or char.isupper():
                units = .95
            elif char in "il.,'!":
                units = .4
            else:
                units = .75
            advance = units * font_size
            if chunk and width + advance > 820:
                chunks.append(chunk)
                chunk, width = "", 0.
            chunk += char
            width += advance
        if chunk:
            chunks.append(chunk)
        words.append(r"\N".join(chunks))
    return " ".join(words)


def captions(directory, timeline, project, total, narration_words=None, music_words=None, stats=None):
    settings = CaptionSettings.model_validate(project.get("caption_settings") or {})
    alignment = {"bottom": 2, "middle": 5, "top": 8}[settings.position]
    lyric_settings = settings.model_copy(update={"mode":settings.music_animation(),"size":56,"font":"Arial","position":"bottom"})
    stats = stats if stats is not None else {}
    stats.update(narration=0, music=0)
    intro_end = min(4, total)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Caption,{settings.font},{settings.size},&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,{alignment},100,140,320,1
Style: CaptionIntro,{settings.font},{settings.size},&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,100,140,320,1
Style: Lyric,Arial,56,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,100,100,320,1
Style: Intro,Arial,65,&H00FFFFFF,&H000000FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,5,100,100,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    events, srt = [], []
    def emit(style, start, end, styled):
        # Place captions above the intro layer. A centered narration caption
        # uses the lower position while the centered song title is visible.
        if style == "Caption" and alignment == 5 and start < intro_end:
            emit("CaptionIntro",start,min(end,intro_end),styled)
            if end > intro_end:
                emit("Caption",intro_end,end,styled)
            return
        if timecode(start,True) != timecode(end,True):
            events.append(f"Dialogue: 1,{timecode(start, True)},{timecode(end, True)},{style},,0,0,0,,{styled}")
    def event(style, start, end, text):
        emit(style,start,end,ass_text(text))
    # Render both names as one centered block. This keeps the spacing natural
    # even when either name wraps onto multiple lines, rather than using two
    # unrelated top-aligned margins. Only the trusted styling is left unescaped.
    intro = r"{\an5\pos(540,960)}" + intro_text(project["title"], 65) + r"\N{\fs44\b0\bord3}" + intro_text(project["artist"], 44)
    events.append(f"Dialogue: 0,{timecode(0, True)},{timecode(min(4, total), True)},Intro,,0,0,0,,{intro}")
    offset = 0
    for seg in timeline.segments:
        base = seg.output_start if seg.output_start is not None else offset
        for cue in seg.captions:
            start, end = base + cue.start, base + cue.end
            if seg.type == "music":
                original = intro_text(cue.text, 56)
                translation = r"\N{\rLyric\fs42\b0\bord3}" + intro_text(cue.translation_pt, 42) if cue.translation_pt else ""
                if lyric_settings.mode == "classic":
                    # Keep classic bilingual cues exactly as before.
                    suffix = r"\N{\fs42\b0\bord3}" + intro_text(cue.translation_pt,42) if cue.translation_pt else ""
                    emit("Lyric",start,end,original+suffix)
                else:
                    aligned, estimated = align_for_render(cue.text,cue.start,cue.end,seg.start,seg.end,1.,
                                                          (music_words or {}).get(seg.music_track, []))
                    stats["music"] += int(estimated)
                    cursor = cue.start
                    previous = original
                    # Keep the translation present for the entire cue; reset the
                    # ASS style before it so the sung-word highlight never leaks.
                    for a,b,styled in dynamic_events(aligned,lyric_settings):
                        if a>cursor:
                            emit("Lyric",base+cursor,base+a,previous+translation)
                        emit("Lyric",base+a,base+b,styled+translation)
                        previous, cursor = styled, b
                    if cursor<cue.end:
                        emit("Lyric",base+cursor,end,previous+translation)
            else:
                if settings.mode == "classic":
                    event("Caption", start, end, cue.text)
                else:
                    aligned, estimated = align_for_render(cue.text, cue.start, cue.end, seg.start, seg.end,
                                        voice_rate(seg), narration_words or [])
                    stats["narration"] += int(estimated)
                    for a,b,styled in dynamic_events(aligned, settings):
                        emit("Caption",base+a,base+b,styled)
            lines = cue.text.strip()
            if seg.type == "music" and cue.translation_pt:
                lines += "\n" + cue.translation_pt.strip()
            srt.append(f"{len(srt)+1}\n{timecode(start)} --> {timecode(end)}\n{lines}\n")
        offset = base + segment_duration(seg)
    (directory / "captions.ass").write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    (directory / "legendas.srt").write_text("\n".join(srt), encoding="utf-8")
    return stats["narration"]+stats["music"]

def target_music_volume(seg, default_music_volume, loud_music_volume=.95):
    return seg.music_volume if seg.music_volume is not None else (loud_music_volume if seg.type == "music" else default_music_volume)

def music_gain_expressions(timeline, default_music_volume, fade_seconds=DEFAULT_MUSIC_FADE, keep_narration_windows=False, loud_music_volume=.95):
    """Build a continuous music-only gain envelope across the entire output timeline.

    Fade down in the preceding music before the next voice starts; fade up in
    the following music after the voice ends. Only the gain changes, not timing.
    Every expression uses the segment's local sample clock, so cuts stay exact.
    """
    if not math.isfinite(fade_seconds) or not 0 <= fade_seconds <= MAX_MUSIC_FADE:
        raise ValueError("A duração do fade da música deve estar entre 0 e 2 segundos.")
    phases, by_segment = [], []
    for seg in timeline.segments:
        duration = segment_duration(seg)
        volume = target_music_volume(seg, default_music_volume,loud_music_volume)
        voice_end = audible_voice_duration(seg) if seg.type == "narration" and not keep_narration_windows else duration
        local = []
        def add(start, end, level, kind):
            if end <= start:
                return
            phase = dict(start=start, end=end, target=level, kind=kind,
                         left=level, right=level, attack=0., release=0., track=seg.music_track)
            phases.append(phase)
            local.append(phase)
        if seg.type == "narration":
            add(0., voice_end, volume, "narration")
            add(voice_end, duration, loud_music_volume, "music")
        else:
            add(0., duration, volume, "music")
        by_segment.append(local)
    if fade_seconds:
        for before, after in zip(phases, phases[1:]):
            if before["track"] != after["track"]:
                # Short independent fades across different songs; never overlap excerpts.
                before["right"] = after["left"] = 0.
                before["release"] = min(fade_seconds, .12, (before["end"]-before["start"])/2)
                after["attack"] = min(fade_seconds, .12, (after["end"]-after["start"])/2)
                continue
            if abs(before["target"]-after["target"]) < 1e-9:
                continue
            # Prioritize voice clarity: changes occur on the music-only side.
            # For equal types, lower gains before the cut and raise afterward.
            fade_before = (before["kind"] == "music" and after["kind"] == "narration") or (
                before["kind"] == after["kind"] and after["target"] < before["target"])
            if fade_before:
                before["right"] = after["target"]
                before["release"] = min(fade_seconds, (before["end"]-before["start"])/2)
            else:
                after["left"] = before["target"]
                after["attack"] = min(fade_seconds, (after["end"]-after["start"])/2)

    # n/s is the local sample clock of FFmpeg's aeval filter.
    clock = "(n/s)"
    def num(x):
        return f"{x:.9f}"
    def ramp(a, b, start, length):
        u = f"clip(({clock}-{num(start)})/{num(length)},0,1)"
        return f"({num(a)}+({num(b-a)})*(0.5-0.5*cos(PI*{u})))"
    def phase_expr(p):
        center = num(p["target"])
        if p["release"] >= 1e-7:
            boundary = p["end"]-p["release"]
            center = f"if(gte({clock},{num(boundary)}),{ramp(p['target'],p['right'],boundary,p['release'])},{center})"
        if p["attack"] >= 1e-7:
            boundary = p["start"]+p["attack"]
            center = f"if(lt({clock},{num(boundary)}),{ramp(p['left'],p['target'],p['start'],p['attack'])},{center})"
        return center
    result = []
    for local in by_segment:
        expr = phase_expr(local[-1])
        for p in reversed(local[:-1]):
            expr = f"if(lt({clock},{num(p['end'])}),{phase_expr(p)},{expr})"
        result.append(expr)
    return result

def music_bed_runs(timeline, music_frames):
    """Anchor background music to the selected source cuts, never move a sung excerpt.

    Consecutive narration cuts share a single running music clock. Between
    incompatible anchors, blend the outgoing and incoming clocks under speech.
    All coordinates below are exact PCM frame positions (not caption times).
    """
    segments = timeline.segments
    frame = lambda t: round(t * SAMPLE_RATE)
    runs = []
    i = 0
    while i < len(segments):
        seg = segments[i]
        start = frame(seg.output_start)
        if seg.type == "music":
            end = frame(seg.output_end)
            runs.append(dict(kind="music", start=start, end=end, source=frame(seg.start)))
            i += 1
            continue
        j = i + 1
        while j < len(segments) and segments[j].type == "narration":
            j += 1
        end = frame(segments[j-1].output_end)
        length = end - start
        # Align to samples actually played, even when validation tolerated a
        # sub-millisecond discrepancy between source and output spans.
        previous = segments[i-1] if i > 0 else None
        preceding = (frame(previous.start) + frame(previous.output_end) - frame(previous.output_start)) if previous else None
        incoming = frame(segments[j].start) - length if j < len(segments) else None
        # Prefer a continuous approach to the first highlight, a continuous
        # continuation after the last, and the previous cut's end in between.
        a = preceding if preceding is not None else incoming
        if a is None:
            a = frame(seg.music_start)
        # Source offsets can be negative: when the song has insufficient
        # pre-roll, the bounded circular reader handles it (smoothly).
        run = dict(kind="narration", start=start, end=end, source=a)
        if preceding is not None and incoming is not None and preceding != incoming:
            # Pick a voiced window near the middle so the change is masked,
            # never deliberately blending over the loud music-only fill.
            candidates = []
            for voice in segments[i:j]:
                voice_start = frame(voice.output_start) - start
                voice_end = min(length, voice_start + frame(audible_voice_duration(voice)))
                if voice_end > voice_start:
                    candidates.append((voice_start, voice_end))
            if not candidates:
                candidates = [(0, length)]
            # Prefer enough valid audio on both clocks and a useful length
            # over a circular wrap. If that is impossible, blend under speech.
            left_limit = max(0, min(length, music_frames - preceding))
            right_limit = min(length, max(0, -incoming))
            ideal = [(max(lo, right_limit), min(hi, left_limit)) for lo, hi in candidates]
            ideal = [c for c in ideal if c[1] > c[0]]
            usable = [c for c in ideal if c[1]-c[0] >= min(frame(.12), length)]
            candidates = usable or candidates
            maximum = frame(MUSIC_SOURCE_CROSSFADE)
            lo, hi = min(candidates, key=lambda c: (
                c[1]-c[0] < maximum,
                abs((c[0]+c[1])/2 - length/2), -(c[1]-c[0])))
            fade_length = min(maximum, hi-lo)
            fade_start = max(lo, min(hi-fade_length, round(length/2 - fade_length/2)))
            run.update(next_source=incoming, fade_start=fade_start, fade_end=fade_start+fade_length)
        runs.append(run)
        i = j
    return runs


def _read_music_frames(source, position, count, total, smooth=False):
    """Read bounded chunks, wrapping only when there is insufficient source.
    When looping in narration, soften the seam at either end of the file.
    """
    pieces = []
    edge = min(round(.025*SAMPLE_RATE), total//4) if smooth else 0
    while count:
        at = position % total
        length = min(count, total-at)
        source.setpos(at)
        raw = source.readframes(length)
        if len(raw) != length*4:
            raise ValueError("A faixa de música normalizada está incompleta.")
        if edge and (at < edge or at+length > total-edge):
            samples = array("h", raw)
            # WAV PCM is little endian; Windows/Linux are normally little endian.
            import sys
            if sys.byteorder != "little":
                samples.byteswap()
            for n in range(length):
                k = at+n
                if k < edge:
                    u = k / edge
                elif k >= total-edge:
                    u = (total-1-k) / edge
                else:
                    continue
                gain = .5-.5*math.cos(math.pi*u)
                samples[2*n] = round(samples[2*n]*gain)
                samples[2*n+1] = round(samples[2*n+1]*gain)
            if sys.byteorder != "little":
                samples.byteswap()
            raw = samples.tobytes()
        pieces.append(raw)
        count -= length
        position += length
    return b"".join(pieces)


def _blend_music_frames(a, b, offset, duration):
    """Raised-cosine mix, with the original sample count and no gain overshoot."""
    import sys
    first, second = array("h", a), array("h", b)
    if sys.byteorder != "little":
        first.byteswap()
        second.byteswap()
    for n in range(len(first)//2):
        u = min(1., (offset+n) / max(1, duration-1))
        gain = .5-.5*math.cos(math.pi*u)
        k = n*2
        first[k] = round(first[k]*(1-gain)+second[k]*gain)
        first[k+1] = round(first[k+1]*(1-gain)+second[k+1]*gain)
    if sys.byteorder != "little":
        first.byteswap()
    return first.tobytes()


def music_source_runs(timeline, frames_by_track, continuous=True):
    """Shared source clock for audio and video, in PCM frames."""
    from itertools import groupby
    if continuous:
        return [dict(run, track=track)
                for track, segments in groupby(timeline.segments, key=lambda s: s.music_track)
                for run in music_bed_runs(Timeline(segments=list(segments), notes=""), frames_by_track[track])]
    return [dict(track=s.music_track, kind=s.type, start=round(s.output_start*SAMPLE_RATE),
                 end=round(s.output_end*SAMPLE_RATE),
                 source=round((s.start if s.type == "music" else s.music_start)*SAMPLE_RATE))
            for s in timeline.segments]


def make_music_bed(directory, timeline):
    """Build a frame-accurate backing track before FFmpeg applies the gain envelope."""
    target = directory / "music-bed.wav"
    with ExitStack() as stack:
        output = stack.enter_context(wave.open(str(target), "wb"))
        sources = {}
        for track in dict.fromkeys(s.music_track for s in timeline.segments):
            source = stack.enter_context(wave.open(str(directory/(music_key(track)+".wav")), "rb"))
            if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (2, 2, SAMPLE_RATE) or not source.getnframes():
                raise ValueError(f"Música {track} normalizada em formato inesperado ou vazia.")
            sources[track] = source
        output.setnchannels(2); output.setsampwidth(2); output.setframerate(SAMPLE_RATE)
        runs = music_source_runs(timeline, {track: source.getnframes() for track, source in sources.items()})
        for run in runs:
            source = sources[run["track"]]
            total = source.getnframes()
            length = run["end"]-run["start"]
            a = run["source"]
            has_blend = "next_source" in run
            fade_start = run.get("fade_start", length)
            fade_end = run.get("fade_end", length)
            # Only the narration bed may loop/soften the file seam. Music-only
            # clips must reproduce the exact chosen lyrics and source samples.
            smooth = run["kind"] == "narration"
            pos = 0
            while pos < length:
                count = min(8192, length-pos)
                if has_blend and pos >= fade_end:
                    raw = _read_music_frames(source, run["next_source"]+pos, count, total, smooth)
                elif has_blend and pos >= fade_start:
                    count = min(count, fade_end-pos)
                    left = _read_music_frames(source, a+pos, count, total, smooth)
                    right = _read_music_frames(source, run["next_source"]+pos, count, total, smooth)
                    raw = _blend_music_frames(left, right, pos-fade_start, fade_end-fade_start)
                else:
                    count = min(count, fade_start-pos)
                    if run["kind"] == "music":
                        # Source cuts were validated; at most sample-rounding
                        # can run past EOF. Never wrap a selected sung excerpt.
                        source.setpos(min(total, a+pos))
                        raw = source.readframes(count)
                        raw += b"\x00" * (count*4-len(raw))
                    else:
                        raw = _read_music_frames(source, a+pos, count, total, smooth)
                output.writeframesraw(raw)
                pos += count
    return target


def audio_arguments(seg, default_music_volume, music_gain=None, music_bed=False, keep_narration_windows=False):
    """Compile validated numeric EDL fields into a dynamic FFmpeg argument list."""
    duration = segment_duration(seg)
    volume = target_music_volume(seg, default_music_volume)
    # Per-sample gain changes only the musical input, never the narrator.
    # All expression strings are produced locally from validated numeric settings.
    if music_gain is None:
        envelope = None
    else:
        try:
            envelope = f"volume={float(music_gain):.9f}"
        except ValueError:
            envelope = f"aeval='val(ch)*({music_gain})':c=same"
    tail = f"apad,atrim=duration={duration:.6f}"
    music_source = "music-bed.wav" if music_bed else music_key(seg.music_track) + ".wav"
    if seg.type == "music":
        source_start = seg.output_start if music_bed else seg.start
        args = ["-ss", f"{source_start:.6f}", "-i", music_source,
                "-af", f"asetpts=PTS-STARTPTS,{envelope or f'volume={volume:.6f}'},{tail}"]
    else:
        rate = voice_rate(seg)
        voice_span = duration if keep_narration_windows else audible_voice_duration(seg)
        source_span = seg.end - seg.start
        voice = f"atrim=duration={source_span:.6f},asetpts=PTS-STARTPTS"
        if rate > 1.00001:
            voice += f",atempo={rate:.9f}"
        # Keep the voice natural when short. Music rises when the voice ends.
        bed = envelope or f"volume='if(lt(t,{voice_span:.6f}),{volume:.6f},0.95)':eval=frame"
        graph = (f"[0:a]{voice},{tail}[n];"
                 f"[1:a]atrim=duration={duration:.6f},asetpts=PTS-STARTPTS,{bed},{tail}[m];"
                 f"[n][m]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95:latency=1,{tail}[out]")
        source_start = seg.output_start if music_bed else seg.music_start
        loop = [] if music_bed else ["-stream_loop", "-1"]
        args = ["-ss", f"{seg.start:.6f}", "-i", "narration.wav", *loop,
                "-ss", f"{source_start:.6f}", "-i", music_source, "-filter_complex", graph, "-map", "[out]"]
    return [*args, "-t", f"{duration:.6f}", "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", "clip.wav"]

def mix_audio(directory, project, timeline, progress):
    mixed = directory / "mixed.wav"
    clip = directory / "clip.wav"
    gains = music_gain_expressions(timeline, project["music_volume"], project.get("music_fade_seconds", DEFAULT_MUSIC_FADE), project.get("keep_narration_windows", False),project.get("music_loud_volume",.95))
    continuous = project.get("music_bed_mode", DEFAULT_MUSIC_BED_MODE) == "continuous"
    if continuous:
        progress("Conectando a música de fundo aos trechos musicais…")
        make_music_bed(directory, timeline)
    with wave.open(str(mixed), "wb") as output:
        output.setnchannels(2); output.setsampwidth(2); output.setframerate(SAMPLE_RATE)
        for idx, seg in enumerate(timeline.segments, 1):
            progress(f"Mixando {idx}/{len(timeline.segments)}: {seg.output_start:.2f}–{seg.output_end:.2f}s…")
            ffmpeg(audio_arguments(seg, project["music_volume"], gains[idx-1], music_bed=continuous, keep_narration_windows=project.get("keep_narration_windows", False)), directory)
            expected = round(seg.output_end * SAMPLE_RATE) - round(seg.output_start * SAMPLE_RATE)
            with wave.open(str(clip), "rb") as part:
                data = part.readframes(expected)
            # Match output windows at sample precision. FFmpeg apad covers normal rounding.
            missing = expected * 4 - len(data)
            if missing > 4096:
                raise ValueError(f"FFmpeg devolveu áudio curto demais no trecho {idx}. O vídeo não foi gerado.")
            output.writeframes(data + b"\x00" * max(0, missing))
    return mixed

def visual_scenes(timeline, keep_narration_windows=False):
    """Identify the actual audible windows, independent of captions and source cuts."""
    if isinstance(timeline, dict):
        timeline = Timeline.model_validate(timeline)
    scenes = []
    offset = 0.0

    def add(kind, start, end, track, segment_index):
        start, end = round(start, 6), round(end, 6)
        if end - start <= TIMING_EPSILON:
            return
        scenes.append({"key": f"{kind}:{start:.6f}:{end:.6f}", "type": kind,
                       "start": start, "end": end, "music_track": track, "segment_index": segment_index})

    for index, seg in enumerate(timeline.segments):
        end = round(offset + segment_duration(seg), 6)
        voice_end = round(offset + audible_voice_duration(seg), 6)
        if seg.type == "narration" and not keep_narration_windows and end - voice_end > TIMING_EPSILON:
            add("narration", offset, voice_end, seg.music_track, index)
            add("music", voice_end, end, seg.music_track, index)
        else:
            add(seg.type, offset, end, seg.music_track, index)
        offset = end
    return scenes


def normalize_scene_image(source, target, directory):
    """Read one local still image, crop to the portrait canvas and keep extra resolution for zoom."""
    ffmpeg(["-protocol_whitelist", "file,pipe", "-f", "image2", "-pattern_type", "none", "-i", source, "-map", "0:v:0",
            "-an", "-sn", "-dn", "-frames:v", "1", "-filter_threads", "1",
            "-vf", "scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,setsar=1",
            "-c:v", "mjpeg", "-q:v", "3", "-threads", "1", target], directory)
    if not (directory / target).is_file() or not (directory / target).stat().st_size:
        raise ValueError("Não foi possível ler a imagem.")


# Honor the display aspect ratio of anamorphic sources before covering the
# portrait canvas. Never pad or stretch the final image.
SQUARE_PIXELS = "scale=trunc(iw*sar/2)*2:ih,setsar=1"
CANVAS = SQUARE_PIXELS + ",scale=1080:1920:force_original_aspect_ratio=increase:force_divisible_by=2,crop=1080:1920,setsar=1,fps=30,format=yuv420p"
BORDER_SAMPLE = 160


def black_border_margins(frame):
    """Find symmetric, nearly uniform black borders in a small RGB sample.
    Ignore fades and dark frames; a single dark shot must not dictate framing."""
    n = BORDER_SAMPLE
    if len(frame) != n*n*3:
        return None
    bright = [max(frame[i:i+3]) > 28 for i in range(0, len(frame), 3)]
    if sum(bright) < n*n*.12:
        return None

    def margin(lines):
        count = 0
        for line in lines:
            if sum(line) > n*.02:
                break
            count += 1
        return count

    rows = [bright[i*n:(i+1)*n] for i in range(n)]
    cols = [bright[i::n] for i in range(n)]

    def symmetric(lines):
        a,b = margin(lines),margin(reversed(lines))
        # Only substantial, symmetric, persistent matte bars are removed.
        if min(a,b) < 3 or abs(a-b) > 2 or max(a,b) >= n*.40:
            return 0
        return min(a,b)

    return symmetric(cols), symmetric(rows)


def portrait_video_filter(directory, filename, positions):
    """Inspect a few source frames, then crop only borders confirmed in at
    least two non-dark samples. Failure to inspect falls back to center cover."""
    margins = []
    for t in sorted(set(round(max(0,t),3) for t in positions))[:5]:
        try:
            sample = ffmpeg(["-ss", str(t), *clip_input(filename), "-map", "0:V:0",
                             "-an", "-sn", "-dn", "-frames:v", "1", "-filter_threads", "1",
                             "-vf", f"scale={BORDER_SAMPLE}:{BORDER_SAMPLE},format=rgb24",
                             "-c:v", "rawvideo", "-threads", "1", "-f", "rawvideo", "pipe:1"], directory, timeout=15)
        except (ValueError, OSError):
            continue
        result = black_border_margins(sample)
        if result is not None:
            margins.append(result)
    if len(margins) < 2:
        return CANVAS
    x,y = (min(m[i] for m in margins) if max(m[i] for m in margins)-min(m[i] for m in margins)<=2 else 0 for i in range(2))
    if not (x or y):
        return CANVAS
    # Round slightly inward to avoid residual black pixels from sample scaling.
    x,y = ((v+1)/BORDER_SAMPLE if v else 0 for v in (x,y))
    return (f"crop=2*trunc(iw*{1-2*x:.8f}/2):2*trunc(ih*{1-2*y:.8f}/2),"
            + CANVAS)

# Identical color metadata prevents FFmpeg from rebuilding the concat filter graph
# (and resetting frame counter N) when switching JPEGs and video clips.
SCENE_FORMAT = ("scale=out_range=tv:out_color_matrix=bt709,format=yuv420p,"
                "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709,setsar=1")


def clip_scene_runs(scene, clips, clocks, frames_by_track):
    """Intersect a visual scene with the actual music clock. During an audio
    source crossfade, cut the picture at the midpoint (dominant audio source).
    Circular narration playback uses the same wrap point as the audio."""
    track = scene["music_track"]
    if track not in clips:
        return []
    lo, hi = round(scene["start"]*SAMPLE_RATE), round(scene["end"]*SAMPLE_RATE)
    source_length = frames_by_track[track]
    result = []
    for run in clocks:
        if run["track"] != track or run["end"] <= lo or run["start"] >= hi:
            continue
        boundaries = [(run["start"], run["end"], run["source"])]
        if "next_source" in run:
            mid = run["start"] + (run["fade_start"]+run["fade_end"])//2
            boundaries = [(run["start"], mid, run["source"]), (mid, run["end"], run["next_source"]+mid-run["start"])]
        for begin, end, source in boundaries:
            start, end = max(lo, begin), min(hi, end)
            if start >= end:
                continue
            pos = source + start-begin
            while start < end:
                if run["kind"] == "narration":
                    pos %= source_length
                    stop = min(end, start+source_length-pos)
                else:
                    # Exact music highlights never wrap.
                    pos = min(max(0,pos), source_length-1)
                    stop = end
                result.append((start/SAMPLE_RATE, stop/SAMPLE_RATE, clips[track], pos/SAMPLE_RATE))
                pos += stop-start
                start = stop
    return result


def background_priority(project, requested=None):
    """Uploaded stills always override music clips, even in legacy projects."""
    if (project.get("background") or "").lower().endswith(IMAGE_SUFFIXES):
        return "background"
    return requested or project.get("background_priority") or "clip"


def use_clip_background(project):
    return bool(project.get("use_music_clips")) and not (
        project.get("background") and background_priority(project) == "background")


def scene_sources(directory, project, timeline, total, preserve_scenes=False):
    """Return runs with integer frame boundaries; adjacent identical sources need no cut."""
    runs = []
    images = project.get("scene_images") or {}
    scenes = visual_scenes(timeline, project.get("keep_narration_windows", False))
    clips = {t["id"]: t["clip"] for t in project_music_tracks(project) if t.get("clip")} if use_clip_background(project) else {}
    # The opening uses the actual source clip even when the remaining video uses
    # a general still/background. Explicit per-scene images and disabling clips win.
    hook_clip = None
    if musical_hook(project) and project.get("use_music_clips") and scenes and scenes[0]["type"] == "music" and scenes[0]["music_track"] == "A":
        hook_clip = next((t.get("clip") for t in project_music_tracks(project) if t["id"] == "A"), None)
    if clips or hook_clip:
        frames_by_track = {t["id"]: round(project["durations"][music_key(t["id"])]*SAMPLE_RATE)
                           for t in project_music_tracks(project)}
        clocks = music_source_runs(timeline, frames_by_track, project.get("music_bed_mode", DEFAULT_MUSIC_BED_MODE) == "continuous")
    for i, scene in enumerate(scenes):
        name = images.get(scene["key"])
        if name:
            if not SCENE_IMAGE_NAME.fullmatch(name) or not (directory / name).is_file():
                raise ValueError("Uma imagem de trecho está ausente. Substitua ou remova a imagem na edição.")
        scene_clips = {"A": hook_clip} if i == 0 and hook_clip else clips
        pieces = (clip_scene_runs(scene, scene_clips, clocks, frames_by_track)
                  if scene_clips and not name else [])
        if not pieces:
            pieces = [(scene["start"], scene["end"], name or project.get("background"), None)]
        for j, (piece_start, piece_end, source, clip_start) in enumerate(pieces):
            end_frame = math.ceil(total * 30 - 1e-7) if i == len(scenes)-1 and j == len(pieces)-1 else round(piece_end * 30)
            start_frame = runs[-1]["end"] if runs else 0
            if end_frame <= start_frame:
                continue
            candidate = {"source": source, "start": start_frame, "end": end_frame}
            if clip_start is not None:
                if not (directory / source).is_file():
                    raise ValueError("O videoclipe de origem está ausente.")
                candidate["clip_start"] = max(0, clip_start+start_frame/30-piece_start)
            if preserve_scenes:
                candidate["scene_key"] = scene["key"]
            previous = runs[-1] if runs else {}
            contiguous = ("clip_start" not in previous and clip_start is None) or (
                "clip_start" in previous and clip_start is not None and
                abs(previous["clip_start"]+(start_frame-previous["start"])/30-candidate["clip_start"]) < .001)
            if previous.get("source") == source and runs and contiguous and (not preserve_scenes or previous.get("scene_key")==scene["key"]):
                previous["end"] = end_frame
            else:
                runs.append(candidate)
    return runs


class Framing(StrictModel):
    x_start: float
    y_start: float
    x_end: float
    y_end: float


def checked_framing(value):
    framing = Framing.model_validate(value)
    if any(not 0 <= v <= 1 for v in framing.model_dump().values()):
        raise ValueError("Posição de enquadramento deve estar entre 0 e 1.")
    return framing.model_dump()


def scene_framing_filter(base_filter, framing, run, scene):
    """Interpolate within the original scene even if music wraps into multiple runs."""
    if not framing:
        return base_filter
    f = checked_framing(framing)
    start = round(scene["start"]*30)
    length = max(1, round(scene["end"]*30)-start-1)
    fraction = f"min(1,max(0,(n+{run['start']-start})/{length}))"
    # Smoothstep eases the start and end of the manual or suggested pan.
    ease = f"({fraction})*({fraction})*(3-2*({fraction}))"
    x = f"{f['x_start']:.6f}+({f['x_end']-f['x_start']:.6f})*{ease}"
    y = f"{f['y_start']:.6f}+({f['y_end']-f['y_start']:.6f})*{ease}"
    return base_filter.replace("crop=1080:1920,setsar=1,fps=30",
        f"setpts=PTS-STARTPTS,fps=30,crop=1080:1920:x='(iw-ow)*({x})':y='(ih-oh)*({y})',setsar=1")


def video_scene_runs(directory, project):
    timeline=Timeline.model_validate(project["timeline"])
    runs=scene_sources(directory, project, timeline, project["duration"], preserve_scenes=True)
    return [r for r in runs if r["source"] and r["source"].endswith(VIDEO_SUFFIXES)]


def sample_run(directory, run, fraction, framing=None):
    # Movie clips use the actual continuous music clock. A general background loops.
    length=(run["end"]-run["start"])/30
    offset=max(0,min(length-.034,length*fraction))
    if "clip_start" in run:
        source=["-ss",str(run["clip_start"]+offset),*clip_input(run["source"])]
    else:
        source=["-stream_loop","-1",*clip_input(run["source"]),"-ss",str(run["start"]/30+offset)]
    # Show uncropped source for AI and preserve source proportions. For local preview,
    # crop the actual portrait canvas using the requested normalized position.
    transform=SQUARE_PIXELS+",scale=640:640:force_original_aspect_ratio=decrease"
    if framing is not None:
        position=checked_framing(framing)
        points=[run["clip_start"]+length*f for f in (.15,.5,.85)] if "clip_start" in run else [0,.3,1,3,6]
        preview_filter=portrait_video_filter(directory,run["source"],points)
        transform=preview_filter.replace("crop=1080:1920",f"crop=1080:1920:x='(iw-ow)*{position['x_start']:.6f}':y='(ih-oh)*{position['y_start']:.6f}'")+",scale=270:480"
    return ffmpeg([*source,"-map","0:V:0","-an","-sn","-dn","-frames:v","1","-filter_threads","1",
                   "-vf",transform,"-c:v","mjpeg","-q:v","4","-threads","1","-f","image2pipe","pipe:1"],directory,timeout=30)


class FramingSuggestion(Framing):
    scene_id: str


class FramingPlan(StrictModel):
    scenes: list[FramingSuggestion]


def suggest_framing(directory, project, key):
    runs=video_scene_runs(directory,project)
    by_scene={}
    for run in runs:
        by_scene.setdefault(run["scene_key"],[]).append(run)
    if not by_scene:
        return {}, None
    # One bounded, explicitly authorized call. Never send audio or whole video.
    content=[{"type":"input_text","text":json.dumps({"script":project.get("script",""),"task":"Reenquadramento vertical 9:16. Cada grupo tem dois quadros (início e fim). Escolha x/y entre 0 e 1 relativos ao deslocamento disponível do recorte: 0 esquerda/topo, 1 direita/baixo, .5 centro. Ignore barras pretas persistentes que serão retiradas localmente. Preserve pessoas/objetos relevantes, respeite direção visual do roteiro. Use a mesma posição se não houver motivo para mover. Não altere áudio ou tempo. Retorne apenas IDs apresentados."},ensure_ascii=False)}]
    keys={}
    for index,(scene,group) in enumerate(list(by_scene.items())[:24]):
        frames=[]
        for run,fraction in [(group[0],.15),(group[-1],.85)]:
            try:
                frame=sample_run(directory,run,fraction)
                if frame:frames.append(frame)
            except (ValueError,OSError):
                continue
        if not frames:continue
        sid=f"S{index+1}"
        keys[sid]=scene
        content.append({"type":"input_text","text":f"{sid}: {scene}; {len(frames)} quadro(s) em ordem temporal"})
        content.extend({"type":"input_image","image_url":"data:image/jpeg;base64,"+base64.b64encode(frame).decode("ascii"),"detail":"low"} for frame in frames)
    if not keys:return {},None
    payload={"model":project["model"],"store":False,"input":[{"role":"user","content":content}],
             "text":{"format":{"type":"json_schema","name":"portrait_framing","strict":True,"schema":FramingPlan.model_json_schema()}},"max_output_tokens":4000}
    response=httpx.post("https://api.openai.com/v1/responses",headers={"Authorization":"Bearer "+key},json=payload,timeout=180,follow_redirects=False)
    if response.status_code!=200:
        raise ValueError(f"Análise visual OpenAI HTTP {response.status_code}. Confira o modelo e o saldo; não houve retry automático.")
    body=response.json()
    if body.get("status")!="completed":raise ValueError("A análise visual não foi concluída.")
    for item in body.get("output",[]):
        for part in item.get("content",[]):
            if part.get("type")=="output_text":
                result=FramingPlan.model_validate_json(part["text"])
                return {keys[f.scene_id]:checked_framing(f.model_dump(exclude={"scene_id"})) for f in result.scenes if f.scene_id in keys},body.get("usage") or {}
    raise ValueError("O GPT não retornou enquadramentos utilizáveis.")


def render_scene_backgrounds(directory, scratch, project, timeline, total, progress):
    """Render a silent, frame-accurate portrait montage. Dissolves happen inside the
    incoming scene (no overlap is removed from the audio timeline)."""
    framing = project.get("scene_framing", {}) if project.get("framing_mode") != "center" else {}
    runs = scene_sources(directory, project, timeline, total, preserve_scenes=bool(framing))
    scenes = {s["key"]:s for s in visual_scenes(timeline,project.get("keep_narration_windows",False))}
    fade = min(MAX_SCENE_FADE, max(0., float(project.get("scene_fade_seconds", DEFAULT_SCENE_FADE))))
    zoom = min(MAX_SCENE_ZOOM, max(0., float(project.get("scene_zoom_percent", DEFAULT_SCENE_ZOOM))))
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-threads", "4",
           "-pix_fmt", "yuv420p", "-r", "30", "-fps_mode", "cfr", "-bf", "0",
           "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-video_track_timescale", "30000"]
    base = project.get("background")
    base_video = base and not base.endswith(IMAGE_SUFFIXES) and any(r["source"] == base for r in runs)
    # Inspect each used video source once, at positions selected from its
    # actual cuts. Reuse the same framing across all its scenes.
    clip_filters = {}
    for name in {r["source"] for r in runs if "clip_start" in r}:
        matching = [r for r in runs if r["source"] == name and "clip_start" in r]
        points = sorted({r["clip_start"]+(r["end"]-r["start"])/30*f for r in matching for f in (.15,.5,.85)})
        if len(points)>5:
            points = [points[round(i*(len(points)-1)/4)] for i in range(5)]
        progress("Verificando o enquadramento 9:16 do videoclipe…")
        clip_filters[name] = portrait_video_filter(directory, name, points)
    if base_video:
        progress("Preparando o vídeo de fundo contínuo…")
        base_filter = portrait_video_filter(directory, base, [0,.3,1,3,6])
        # A general background must retain its full width until scene-specific crop.
        if framing:
            base_filter=base_filter.split(CANVAS)[0]+SQUARE_PIXELS+",scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30,format=yuv420p"
        ffmpeg(["-stream_loop", "-1", "-i", directory / base, "-map", "0:v:0", "-an",
                "-filter_threads", "1", "-vf", base_filter + "," + SCENE_FORMAT, "-frames:v", str(math.ceil(total*30)),
                *enc, scratch / "base.mp4"], scratch, timeout=1800)
    files = []
    durations = []
    previous_frames = 0
    for i, run in enumerate(runs):
        name, start, end = run["source"], run["start"], run["end"]
        frames = end - start
        progress(f"Recortando videoclipe {i+1}/{len(runs)} de forma sincronizada…" if "clip_start" in run else f"Animando fundo {i+1}/{len(runs)} (zoom e transição)…")
        if "clip_start" in run:
            # Read the corresponding source clock, never the cumulative output time.
            source = ["-ss", f"{run['clip_start']:.9f}", *clip_input(directory / name)]
            # A source may end a frame or two before the rounded PCM boundary
            # (AAC padding / 24fps→30fps). Never clone seconds of missing video.
            # More than two frames missing must be reported rather than frozen.
            transform = scene_framing_filter(clip_filters[name],framing.get(run.get("scene_key")),run,scenes.get(run.get("scene_key"))) + ",tpad=stop_mode=clone:stop=2"
        elif not name:
            source = ["-f", "lavfi", "-i", "color=c=0x15151e:s=1080x1920:r=30"]
            transform = CANVAS
        elif name.endswith(IMAGE_SUFFIXES):
            # Upsampling before zoompan greatly reduces visible pixel stepping.
            # Limit shorter scenes so their tiny zoom never becomes a sudden jump.
            amount = min(zoom / 100, frames / 30 * .012)
            source = ["-i", directory / name]
            transform = ("scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
                         f"zoompan=z='1+{amount:.8f}*on/{max(1,frames-1)}':"
                         "x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':"
                         f"d={frames}:s=1080x1920:fps=30,setsar=1,format=yuv420p")
        else:
            source = ["-ss", f"{start/30:.9f}", "-i", scratch / "base.mp4"]
            transform = scene_framing_filter(CANVAS,framing.get(run.get("scene_key")),run,scenes.get(run.get("scene_key")))
        dest = f"sceneclip-{i:04d}.mp4"
        # Dissolve from the last composed frame of the outgoing scene; it remains
        # visible until the incoming image naturally takes over.
        fade_frames = min(round(fade * 30), frames // 2)
        if files and fade_frames >= 2 and "clip_start" not in run:
            previous = "previous.png"
            (scratch / previous).unlink(missing_ok=True)
            ffmpeg(["-ss", f"{max(0, (previous_frames-1)/30-.001):.9f}", "-i", files[-1],
                    "-frames:v", "1", "-threads", "1", previous], scratch)
            if not (scratch / previous).is_file():
                raise ValueError("Não foi possível preparar o quadro da transição visual.")
            graph = (f"[0:v]{transform},setpts=PTS-STARTPTS[cur];"
                     "[1:v]format=yuva420p,setsar=1,"
                     f"fade=t=out:s=0:n={fade_frames}:alpha=1[prev];"
                     f"[cur][prev]overlay=0:0:enable='lt(n,{fade_frames+1})':shortest=1,{SCENE_FORMAT},setpts=N/(30*TB)[out]")
            filters = [*source, "-loop", "1", "-framerate", "30", "-i", previous,
                       "-filter_complex_threads", "1", "-filter_complex", graph, "-map", "[out]"]
        else:
            filters = [*source, "-map", "0:V:0" if "clip_start" in run else "0:v:0", "-filter_threads", "1", "-vf", transform + "," + SCENE_FORMAT + ",setpts=N/(30*TB)"]
        report = ffmpeg([*filters, "-frames:v", str(frames), "-an", *enc, "-progress", "pipe:1", dest], scratch, timeout=1800)
        if reported_frames(report) != frames:
            if "clip_start" in run:
                raise ValueError(f"O videoclipe {name} não possui imagem suficiente no recorte de origem "
                                 f"{run['clip_start']:.2f}–{run['clip_start']+frames/30:.2f}s. "
                                 "Confira a duração, ajuste o recorte ou escolha uma imagem de fundo; não será congelado.")
            raise ValueError(f"O fundo do trecho {i+1} gerou {reported_frames(report)} de {frames} quadros.")
        files.append(dest)
        durations.append(frames/30)
        previous_frames = frames
    if sum(round(d*30) for d in durations) != math.ceil(total*30-1e-7):
        raise ValueError("A montagem visual não cobre toda a timeline.")
    (scratch / "list.txt").write_text("".join(f"file '{name}'\nduration {duration:.9f}\n" for name,duration in zip(files,durations)), encoding="utf-8")
    return ["-f", "concat", "-safe", "1", "-i", scratch / "list.txt"]


def source_word_times(directory, name, language, progress):
    cached = read_transcript(directory / "transcription.json")
    if cached is not None:
        words = transcript_words(cached.get(name) or [])
        if words:
            return words
        # Older projects may have sentence-only caches. Try the word cache
        # or refresh it once instead of disabling word-level animation.
    part = directory / f"transcription_{name}.json"
    try:
        value = json.loads(part.read_text(encoding="utf-8"))
        if isinstance(value, list) and all(isinstance(x, dict) and "words" in x for x in value):
            return transcript_words(value)
    except (FileNotFoundError, ValueError):
        pass
    progress("Sincronizando palavras da narração com Whisper local…" if name=="narration" else "Sincronizando letra da faixa musical com Whisper local…")
    value = transcribe(directory, name, language, load_whisper_model(progress))
    write_transcript(part, value)
    return transcript_words(value)


def narration_word_times(directory, progress):
    return source_word_times(directory,"narration","pt",progress)

def animation_word_times(directory,project,timeline,progress):
    settings = CaptionSettings.model_validate(project.get("caption_settings") or {})
    words, transcription_failed = [], False
    if settings.mode != "classic" and any(seg.type == "narration" and seg.captions for seg in timeline.segments):
        try:
            words = narration_word_times(directory, progress)
        except Exception as exc:
            # Do not cancel a render just because optional timing extraction failed.
            transcription_failed = True
            progress(f"Whisper local indisponível ({type(exc).__name__}); usando tempos aproximados das legendas.")
    song_words = {}
    if settings.music_animation() != "classic":
        needed = {seg.music_track for seg in timeline.segments if seg.type=="music" and seg.captions}
        for track in project_music_tracks(project):
            if track["id"] not in needed:
                continue
            try:
                song_words[track["id"]] = source_word_times(directory,music_key(track["id"]),track.get("language","auto"),progress)
            except Exception as exc:
                transcription_failed = True
                progress(f"Whisper local indisponível para a faixa {track['id']} ({type(exc).__name__}); usando tempos aproximados.")
    return words,song_words,transcription_failed


def render(directory, project, timeline, progress):
    timeline, total = validate_timeline(timeline, project["durations"],
        slots=project.get("planned_slots") if project.get("timing_mode") == "fixed" else None,
        allow_voice_speed=project.get("allow_voice_speed", False),
        keep_narration_windows=project.get("keep_narration_windows", False))
    words,song_words,transcription_failed=animation_word_times(directory,project,timeline,progress)
    stats = {}
    estimated = captions(directory, timeline, project, total, words, song_words, stats)
    project.pop("caption_alignment_warning", None)
    if estimated:
        parts = [f"{stats[key]} de {label}" for key,label in (("narration","narração"),("music","música")) if stats[key]]
        project["caption_alignment_warning"] = (
            ("Whisper local indisponível. " if transcription_failed else "") +
            f"Legendas com tempos de palavras parcialmente estimados: {', '.join(parts)}. "
            "A animação foi mantida. Revise a sincronização se necessário.")
    try:
        mix_audio(directory, project, timeline, progress)
        background = project.get("background")
        active_images = any(scene["key"] in (project.get("scene_images") or {}) for scene in visual_scenes(timeline, project.get("keep_narration_windows", False)))
        moving_still = background and background.endswith(IMAGE_SUFFIXES) and project.get("scene_zoom_percent", DEFAULT_SCENE_ZOOM) > 0
        with tempfile.TemporaryDirectory(prefix="visual-", dir=directory) as temp:
            if project.get("video_renderer")=="cinematic":
                from . import cinematic
                cinematic.export(directory,Path(temp),project,timeline,total,words,song_words,progress)
            else:
                if active_images or moving_still or (project.get("scene_framing") and project.get("framing_mode")!="center") or (use_clip_background(project) and any(t.get("clip") for t in project_music_tracks(project))):
                    source = render_scene_backgrounds(directory, Path(temp), project, timeline, total, progress)
                    # Each scene already has CFR 30 and explicit concat durations.
                    # The input timestamps are global, unlike filter-local N, which
                    # resets on format/decoder changes and can discard later frames.
                    # Allow libass to reinitialize safely when decoder metadata
                    # changes, but snap the absolute PTS to the 30fps grid.
                    filters = "settb=1/30000,setpts=round(PTS/1000)*1000,setsar=1,ass=captions.ass"
                else:
                    if not background:
                        source = ["-f", "lavfi", "-i", "color=c=0x15151e:s=1080x1920:r=30"]
                    elif background.endswith(IMAGE_SUFFIXES):
                        source = ["-loop", "1", "-framerate", "30", "-i", background]
                    else:
                        source = ["-stream_loop", "-1", "-i", background]
                    framing = portrait_video_filter(directory, background, [0,.3,1,3,6]) if background and not background.endswith(IMAGE_SUFFIXES) else CANVAS
                    filters = framing + ",ass=captions.ass"
                progress("Renderizando MP4 com legendas (FFmpeg local)…")
                expected_frames = math.ceil(total*30-1e-7)
                report = ffmpeg([*source, "-i", "mixed.wav", "-map", "0:v:0", "-map", "1:a:0",
                        "-vf", filters, "-t", f"{expected_frames/30:.9f}",
                        "-r", "30", "-fps_mode", "cfr", "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "21", "-threads", "4", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                        "-progress", "pipe:1", "render.tmp.mp4"], directory, timeout=1800)
                verify_video_export(directory,total,expected_frames,report)
        (directory / "render.tmp.mp4").replace(directory / "video.mp4")
        return total
    finally:
        for name in ("clip.wav", "mixed.wav", "music-bed.wav", "render.tmp.mp4"):
            (directory / name).unlink(missing_ok=True)
