"""Optional version-one, provider-neutral phrase direction. Legacy plans omit it."""
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict

class VoicePhrase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=10000)
    emotion: str = Field(max_length=120)
    speed: float = Field(ge=.75, le=1.25)
    expressiveness: float = Field(ge=0, le=1)
    pitch_shift: float = Field(ge=-4, le=4)
    pitch_variance: float = Field(ge=.5, le=2)
    pause_after_ms: int = Field(ge=0, le=1000)
    tag: Literal["excited","sad","whispers"] | None = None

def canonical(text):
    return " ".join(text.split())

def validate_direction(rows, narration):
    if rows is None:
        return []
    if not isinstance(rows, list) or len(rows)>60:
        raise ValueError("Direção vocal: máximo de 60 frases.")
    result=[VoicePhrase.model_validate(row).model_dump() for row in rows]
    if canonical(" ".join(row["text"] for row in result)) != canonical(narration):
        raise ValueError("Direção vocal não corresponde à narração limpa. Reanalise o roteiro.")
    if any(not row["text"].strip() for row in result):
        raise ValueError("Frase vazia na direção vocal.")
    return result

INSTRUCTIONS = """Planeje a direção vocal junto com a redação, sem reescrever as falas. voice_direction é uma lista ordenada de frases completas (1–60), com texto exatamente igual à narração quando unido por espaços, ignorando apenas espaços em branco. Para quiz, use answer_voice de cada pergunta e outro nessa ordem; ranking sem locução usa []. Campos por frase: text, emotion (intenção editorial curta), speed (0.75–1.25), expressiveness (0–1), pitch_shift (-4 a 4 semitons), pitch_variance (0.5–2), pause_after_ms (0–1000), tag (null ou excited, sad, whispers). Use tags com parcimônia: elas podem desativar expressiveness e só se aplicam a clones Instant. Não inclua tags na narração limpa; varie por significado e mantenha a identidade da voz. Não crie frases nos blocos musicais. Prefira pausas curtas e ajustes sutis. Não altere duração prevista para forçar interpretação."""
