from getpass import getpass
from pathlib import Path
import re

path = Path(__file__).with_name(".env")
print("Crie uma chave em https://platform.openai.com/api-keys")
key = getpass("Chave OpenAI (nao aparece na tela): ").strip()
if not key or any(c.isspace() or c in "'\"" for c in key):
    raise SystemExit("Chave vazia ou invalida. Nenhum arquivo foi alterado.")
model = input("Modelo OpenAI [gpt-6.1-terra]: ").strip() or "gpt-6.1-terra"
if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", model):
    raise SystemExit("Modelo invalido. Nenhum arquivo foi alterado.")
lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
lines = [line for line in lines if not re.match(r"\s*(?:export\s+)?(?:OPENAI_API_KEY|OPENAI_MODEL)\s*=", line)]
lines += ["OPENAI_API_KEY=" + key, "OPENAI_MODEL=" + model]
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Configuracao salva, chave HeyGen preservada. Reinicie o Studio.")
