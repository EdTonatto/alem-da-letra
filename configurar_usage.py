from getpass import getpass
from pathlib import Path
import re

path = Path(__file__).with_name(".env")
print("Chave administrativa opcional da OpenAI (Usage).")
print("Crie em https://platform.openai.com/settings/organization/admin-keys")
print("A chave permite operacoes administrativas. Mantenha-a apenas neste PC.")
key = getpass("Chave administrativa (nao aparece na tela; Enter cancela): ").strip()
if not key:
    raise SystemExit("Nenhum arquivo foi alterado.")
if not key.startswith("sk-admin-") or any(c.isspace() or c in "'\"" for c in key):
    raise SystemExit("Informe uma chave administrativa valida. Nenhum arquivo alterado.")
lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
lines = [line for line in lines if not re.match(r"\s*(?:export\s+)?OPENAI_ADMIN_KEY\s*=", line)]
lines.append("OPENAI_ADMIN_KEY=" + key)
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Configuracao salva. Chaves de geracao preservadas. Reinicie o Studio.")
