"""Word-level captions aligned to the corresponding source transcript."""
import math
from difflib import SequenceMatcher
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CaptionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["classic", "karaoke", "highlight", "pop", "word"] = "classic"
    music_mode: Literal["follow", "classic", "karaoke", "highlight", "pop", "word"] = "follow"
    highlight: str = Field("#AA91FF", pattern=r"^#[0-9a-fA-F]{6}$")
    font: Literal["Arial", "Verdana", "Tahoma"] = "Arial"
    size: int = Field(56, ge=36, le=82)
    words_per_group: int = Field(5, ge=2, le=8)
    position: Literal["bottom", "middle", "top"] = "bottom"

    def music_animation(self):
        return self.mode if self.music_mode == "follow" else self.music_mode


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


def caption_tokens(text):
    """Keep the edited display text, including standalone punctuation."""
    tokens = re.sub(r"[{}\\\x00-\x1f]", " ", text).split()
    joined, leading = [], []
    for token in tokens:
        if normalized(token):
            joined.append(" ".join(leading + [token]))
            leading = []
        elif joined:
            joined[-1] += " " + token
        else:
            leading.append(token)
    return joined or ([" ".join(leading)] if leading else [])


def align_cue(text, cue_start, cue_end, source_start, source_end, rate, words):
    """Exact normalized phrase match near its cue, using original word times."""
    joined = caption_tokens(text)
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



def _distribute(tokens, start, end):
    """Allocate approximate times by word length within a known interval."""
    if not tokens:
        return []
    weights = [max(2, min(12, len(normalized(token)))) for token in tokens]
    total = sum(weights)
    # Reserve a small minimum so short words are not lost at 30 fps.
    minimum = min(.04, (end-start)/len(tokens))
    free = max(0., end-start-minimum*len(tokens))
    result, cursor = [], start
    for i, (token, weight) in enumerate(zip(tokens, weights)):
        stop = end if i == len(tokens)-1 else cursor + minimum + free*weight/total
        result.append((token, cursor, stop))
        cursor = stop
    return result


def align_for_render(text, cue_start, cue_end, source_start, source_end, rate, words):
    """Keep animation even if Whisper and the edited caption disagree.

    Verified words keep their actual timestamps. Changed words reuse the
    corresponding spoken interval when available; missing words are estimated
    between neighboring anchors. The boolean explicitly identifies estimates.
    """
    exact = align_cue(text, cue_start, cue_end, source_start, source_end, rate, words)
    if exact:
        return exact, False
    tokens = caption_tokens(text)
    if not tokens:
        return [], True
    # Work exclusively in the actual narration cut and cue. This also supports
    # captions ending/starting midway through a rounded Whisper word boundary.
    candidates = []
    for start,end,key in words:
        a = max(cue_start, (max(start,source_start)-source_start)/rate)
        b = min(cue_end, (min(end,source_end)-source_start)/rate)
        if b-a >= .01 and (b-a)*rate >= min(.04, (end-start)*.4):
            candidates.append((a,b,key))
    candidates.sort()
    # Trim overlaps instead of dropping an entire phrase.
    candidates = [(a, min(b,candidates[i+1][0]) if i+1<len(candidates) else b, key)
                  for i,(a,b,key) in enumerate(candidates)]
    candidates = [item for item in candidates if item[1]-item[0] >= .01]
    if not candidates:
        return _distribute(tokens,cue_start,cue_end), True
    keys = [normalized(token) for token in tokens]
    other = [key for _,_,key in candidates]
    matcher = SequenceMatcher(None,keys,other,autojunk=False)
    aligned = [None]*len(tokens)
    estimated = False
    for tag,i,j,k,l in matcher.get_opcodes():
        if tag == "equal":
            aligned[i:j] = [(tokens[n], candidates[m][0], candidates[m][1])
                            for n,m in zip(range(i,j),range(k,l))]
        elif tag == "replace":
            estimated = True
            if j-i == l-k:
                aligned[i:j] = [(tokens[n], candidates[m][0], candidates[m][1])
                                for n,m in zip(range(i,j),range(k,l))]
            elif k<l:
                aligned[i:j] = _distribute(tokens[i:j],candidates[k][0],candidates[l-1][1])
        elif tag == "delete":
            estimated = True
        elif tag == "insert":
            # Extra transcribed words are ignored; never change the user's text.
            continue
    # Fill missing words between confirmed anchors. When they touch, borrow
    # only the end of the previous word or beginning of the next one.
    i=0
    while i<len(aligned):
        if aligned[i] is not None:
            i+=1
            continue
        j=i+1
        while j<len(aligned) and aligned[j] is None:
            j+=1
        start=aligned[i-1][2] if i else cue_start
        end=aligned[j][1] if j<len(aligned) else cue_end
        need=max(0., min(.07*(j-i),(cue_end-cue_start)/len(tokens)*(j-i))- (end-start))
        if need>0 and i:
            word,a,b=aligned[i-1]
            amount=min(need,max(0.,b-a-.04)*.65)
            aligned[i-1]=(word,a,b-amount)
            start-=amount
            need-=amount
        if need>0 and j<len(aligned):
            word,a,b=aligned[j]
            amount=min(need,max(0.,b-a-.04)*.65)
            aligned[j]=(word,a+amount,b)
            end+=amount
        if end-start < .01*(j-i):
            return _distribute(tokens,cue_start,cue_end), True
        aligned[i:j]=_distribute(tokens[i:j],start,end)
        estimated=True
        i=j
    if any(b<=a for _,a,b in aligned) or any(aligned[n-1][2]>aligned[n][1]+1e-8 for n in range(1,len(aligned))):
        return _distribute(tokens,cue_start,cue_end), True
    return aligned, estimated

def dynamic_events(aligned, settings):
    """Produce non-overlapping ASS caption events in local output time."""
    color = color_ass(settings.highlight)
    primary = r"{\1c" + color + "&}"
    # Use an outline highlight (rather than a box covering other words).
    highlight = r"{\3c" + color + r"&\bord9\shad0}"
    pop = primary + r"{\fscx115\fscy115\t(0,100,\fscx100\fscy100)}"
    reset = r"{\r}"
    if settings.mode == "word":
        return [(a, aligned[i+1][1] if i+1<len(aligned) and 0 < aligned[i+1][1]-b <= .18 else b, primary+word+reset)
                for i,(word,a,b) in enumerate(aligned)]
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
    for group_index,group in enumerate(groups):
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
            following = (group[i+1][1] if i+1<len(group) else
                         groups[group_index+1][0][1] if group_index+1<len(groups) and
                         groups[group_index+1][0][1]-end <= .18 else end)
            hold = following if 0 < following-end <= .18 else end
            events.append((start,hold,styled(i,i)))
            if following > hold:
                events.append((hold,following,styled(-1,i)))
    return events
