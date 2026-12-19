from getpass import getpass
from pathlib import Path
import re

print("Abra https://platform.heygen.com/ e crie uma chave API no workspace da sua voz.")
key = getpass("Cole a chave API (ela nao aparece na tela): ").strip()
if not key or any(c.isspace() or c in "'\"" for c in key):
    raise SystemExit("Chave vazia ou invalida. O arquivo nao foi alterado.")
path = Path(__file__).with_name(".env")
lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
lines = [line for line in lines if not re.match(r"\s*(?:export\s+)?HEYGEN_API_KEY\s*=", line)]
path.write_text("\n".join(lines + ["HEYGEN_API_KEY=" + key]) + "\n", encoding="utf-8")
print("Chave salva localmente em .env. Reinicie o Studio.")
