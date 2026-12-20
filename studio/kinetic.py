"""Word-level captions from the *narration* transcript, never the music track."""
import math
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CaptionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["classic", "karaoke", "highlight", "pop", "word"] = "classic"
    highlight: str = Field("#AA91FF", pattern=r"^#[0-9a-fA-F]{6}$")
    font: Literal["Arial", "Verdana", "Tahoma"] = "Arial"
    size: int = Field(56, ge=36, le=82)
    words_per_group: int = Field(5, ge=2, le=8)
    position: Literal["bottom", "middle", "top"] = "bottom"


def color_ass(hex_color):
    return "&H" + hex_color[5:7] + hex_color[3:5] + hex_color[1:3]


def normalized(word):
    decomposed = unicodedata.normalize("NFKD", word.casefold())
    return "".join(c for c in decomposed if c.isalnum())


def transcript_words(segments):
    result = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        for word in segment.get("words") or []:
            if not isinstance(word, (list, tuple)) or len(word) != 3:
                continue
            start, end, text = word
            if (not isinstance(start, (int, float)) or not isinstance(end, (int, float))
                    or not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start
                    or not isinstance(text, str) or not normalized(text)):
                continue
            result.append((start, end, normalized(text)))
    return sorted(result)


def align_cue(text, cue_start, cue_end, source_start, source_end, rate, words):
    """Exact normalized phrase match near its cue. Never fabricate word timings.

    Source timestamps are converted through the actual cut and atempo rate.
    Slight cue rounding is tolerated, but an edited/mismatched phrase falls back
    to the conventional caption rather than animating unrelated words.
    """
    tokens = re.sub(r"[{}\\\x00-\x1f]", " ", text).split()
    if not tokens:
        return None
    # Preserve punctuation with its adjacent word, rather than creating a timed token.
    joined = []
    for token in tokens:
        if not normalized(token):
            if joined:
                joined[-1] += " " + token
            continue
        joined.append(token)
    keys = [normalized(t) for t in joined]
    if not keys:
        return None
    start_src, end_src = source_start + cue_start * rate, source_start + cue_end * rate
    candidates = [(a,b,k) for a,b,k in words
                  if a >= source_start - .04 and b <= source_end + .04
                  and b > start_src - .18 and a < end_src + .18]
    matches = []
    for i in range(len(candidates) - len(keys) + 1):
        group = candidates[i:i+len(keys)]
        if [w[2] for w in group] != keys:
            continue
        intervals = [(max(cue_start, (a-source_start)/rate),
                      min(cue_end, (b-source_start)/rate)) for a,b,_ in group]
        if any(b-a < .01 for a,b in intervals):
            continue
        # Whisper may report small overlapping word boundaries. Give the next
        # word precedence, leaving genuine gaps (silence) intact.
        adjusted = [(a, min(b, intervals[j+1][0]) if j+1 < len(intervals) else b)
                    for j,(a,b) in enumerate(intervals)]
        if any(b-a < .01 for a,b in adjusted):
            continue
        distance = abs(group[0][0]-start_src) + abs(group[-1][1]-end_src)
        matches.append((distance, adjusted))
    if not matches:
        return None
    _, intervals = min(matches, key=lambda m:m[0])
    return [(token,a,b) for token,(a,b) in zip(joined,intervals)]


def dynamic_events(aligned, settings):
    """Produce non-overlapping ASS caption events in local output time."""
    color = color_ass(settings.highlight)
    primary = r"{\1c" + color + "&}"
    # Use an outline highlight (rather than a box covering other words).
    highlight = r"{\3c" + color + r"&\bord9\shad0}"
    pop = primary + r"{\fscx115\fscy115\t(0,100,\fscx100\fscy100)}"
    reset = r"{\rCaption}"
    if settings.mode == "word":
        return [(a,b,primary+word+reset) for word,a,b in aligned]
    # Keep a short, stable group of words on screen as the active word advances.
    events = []
    groups, current = [], []
    char_limit = max(12, int(34 * 56/settings.size))
    for item in aligned:
        if current and (len(current) >= settings.words_per_group or
                        len(" ".join(w[0] for w in current+[item])) > char_limit or
                        item[1] - current[-1][2] > .6):
            groups.append(current)
            current = []
        current.append(item)
    if current:
        groups.append(current)
    for group in groups:
        def styled(active, completed):
            parts = []
            for i,(word,_,_) in enumerate(group):
                tag = ""
                if settings.mode == "karaoke" and i <= completed:
                    tag = primary
                elif i == active and settings.mode == "highlight":
                    tag = highlight
                elif i == active and settings.mode == "pop":
                    tag = pop
                parts.append(tag + word + (reset if tag else ""))
            return " ".join(parts)
        for i,(_,start,end) in enumerate(group):
            events.append((start,end,styled(i,i)))
            if i+1 < len(group) and group[i+1][1] > end:
                events.append((end,group[i+1][1],styled(-1,i)))
    return events
