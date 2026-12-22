"""Editorial overlays for meaning videos; never create a second audio clock."""
import re
import unicodedata

PROFILE = re.compile(r"^PERFIL:\s*ALTA RETENÇÃO\s*$", re.M | re.I)
BLOCK = re.compile(r"^([NM]\d{2})\s*[—–-]\s*(NARRAÇÃO|SOMENTE MÚSICA)\s+([A-D])\s*$", re.M)


def tokens(value):
    value = unicodedata.normalize("NFKD", value.casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in value if not unicodedata.combining(c)))


def field(text, label):
    values = re.findall(r"^" + re.escape(label) + r":[ \t]*([^\r\n]+)", text, re.M)
    if len(values) > 1:
        raise ValueError(f"Alta retenção: campo {label} duplicado.")
    return values[0].strip() if values else ""


def direction(project):
    """Opt-in TXT contract; legacy, timestamped, quiz and sample projects unchanged."""
    if project.get("video_type", "meaning") != "meaning" or project.get("script_format") != "detailed":
        return None
    script = project.get("script", "").partition("[TIMELINE FINAL]")[0]
    blocks = list(BLOCK.finditer(script))
    header = script[:blocks[0].start()] if blocks else script
    if not PROFILE.search(header):
        return None
    hook = field(header, "GANCHO VISUAL")
    if not hook or len(hook) > 90 or len(hook.split()) > 12:
        raise ValueError("Alta retenção: GANCHO VISUAL deve ter 1–12 palavras e até 90 caracteres.")
    if not blocks or blocks[0].groups() != ("M01", "SOMENTE MÚSICA", "A"):
        raise ValueError("Alta retenção: comece com M01 — SOMENTE MÚSICA A.")
    highlights = []
    for i, block in enumerate(blocks):
        body = script[block.end():blocks[i+1].start() if i+1 < len(blocks) else len(script)]
        phrase = field(body, "DESTAQUE VISUAL")
        if not phrase:
            continue
        if block[1].startswith("M"):
            raise ValueError("Alta retenção: DESTAQUE VISUAL pertence a um bloco de narração.")
        needle = tokens(phrase)
        speech = tokens(field(body, "FALA"))
        if not 2 <= len(needle) <= 7 or len(phrase) > 55 or not any(
                speech[j:j+len(needle)] == needle for j in range(len(speech))):
            raise ValueError("Alta retenção: DESTAQUE VISUAL deve repetir 2–7 palavras consecutivas da FALA (até 55 caracteres).")
        if phrase not in highlights:
            highlights.append(phrase)
    return {"hook": hook, "highlights": highlights[:8]}


def overlays(project, config, scenes, cues, total):
    if project.get("video_type", "meaning") != "meaning" or not config.retention:
        return []
    editorial = direction(project) or {"hook": "", "highlights": []}
    hook = config.hook_text.strip() or editorial["hook"]
    output = []
    if hook and total > 0:
        end = min(3.5, total, scenes[0]["end"] if scenes and scenes[0]["type"] == "music" else total)
        output.append({"kind": "hook", "start": 0, "end": end, "text": hook})
    # Search actual captions after edits; if phrase is absent/ambiguous, omit it.
    # Do not guess timeline times from estimated script durations.
    groups = []
    for cue in cues:
        if cue["type"] != "narration":
            continue
        scene = next((s for s in scenes if s["type"] == "narration" and s["start"] <= cue["start"] < s["end"]), None)
        if scene is None:
            continue
        if not groups or groups[-1][0] != scene:
            groups.append((scene, []))
        groups[-1][1].extend((word, cue["start"]) for word in tokens(cue["text"]))
    for phrase in editorial["highlights"]:
        needle = tokens(phrase)
        matches = []
        for scene, group in groups:
            words = [word for word, _ in group]
            for i in range(len(words) - len(needle) + 1):
                if words[i:i+len(needle)] == needle:
                    matches.append((group[i][1], scene["end"]))
        if len(matches) != 1:
            continue
        start, limit = matches[0]
        end = min(start + 2.2, limit, total)
        if end-start >= .8 and not any(start < x["end"] and end > x["start"] for x in output):
            output.append({"kind": "highlight", "start": start, "end": end, "text": phrase})
    return sorted(output, key=lambda item: item["start"])
