"""Read-only provider usage and usage recorded by this local Studio."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import math
import httpx


class UsageError(Exception):
    pass


def period(days, now=None):
    end = now or datetime.now(timezone.utc)
    start = end.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    return start, end


def within(value, start, end):
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return start <= dt <= end
    except (TypeError, ValueError):
        return False


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def usage_entries(project):
    if isinstance(project.get("usage_history"), list):
        return project["usage_history"]
    old = project.get("usage")
    if isinstance(old, dict) and old:
        return [{"created_at": project.get("created_at"), "usage": old, "legacy": True}]
    return []


def record_openai_usage(project, usage):
    project["usage_history"] = [*usage_entries(project), {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model": project.get("model"),
        "usage": usage,
    }]


def local_summary(projects, jobs, days, now=None):
    start, end = period(days, now)
    gpt = {"requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
           "missing_tokens": 0, "legacy_requests": 0}
    for project in projects:
        for entry in usage_entries(project):
            if not within(entry.get("created_at"), start, end):
                continue
            gpt["requests"] += 1
            gpt["legacy_requests"] += bool(entry.get("legacy"))
            usage = entry.get("usage") or {}
            inp, out, total = (number(usage.get(k)) for k in ("input_tokens", "output_tokens", "total_tokens"))
            gpt["input_tokens"] += inp or 0
            gpt["output_tokens"] += out or 0
            if total is not None:
                gpt["total_tokens"] += total
            elif inp is not None and out is not None:
                gpt["total_tokens"] += inp + out
            else:
                gpt["missing_tokens"] += 1
    heygen = {"completed": 0, "failed": 0, "tts": 0, "sts": 0, "seconds": 0.0,
              "missing_duration": 0, "characters": 0, "phrase_requests": 0}
    for job in jobs:
        if not within(job.get("created_at"), start, end):
            continue
        if job.get("voice_direction"):
            heygen["phrase_requests"] += len(job.get("request_ids") or [])
        if job.get("status") == "error":
            heygen["failed"] += 1
        if job.get("status") != "done":
            continue
        heygen["completed"] += 1
        if job.get("kind") == "sts":
            heygen["sts"] += 1
        else:
            heygen["tts"] += 1
            heygen["characters"] += len(job.get("text") or "")
        seconds = number(job.get("duration"))
        if seconds is None:
            heygen["missing_duration"] += 1
        else:
            heygen["seconds"] += seconds
    return {"start": start.isoformat(), "end": end.isoformat(), "openai": gpt, "heygen": heygen}


def read_json(url, headers, params=None):
    try:
        response = httpx.get(url, headers=headers, params=params, timeout=10, follow_redirects=False)
    except httpx.RequestError:
        raise UsageError("Não foi possível conectar à API. Tente atualizar.") from None
    if response.status_code in (401, 403):
        raise UsageError("Chave inválida ou sem permissão para consultar o uso.")
    if response.status_code == 429:
        raise UsageError("Limite de consultas atingido. Aguarde e tente novamente.")
    if response.status_code != 200:
        raise UsageError(f"Consulta indisponível (HTTP {response.status_code}).")
    try:
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError()
        return body
    except ValueError:
        raise UsageError("Resposta inválida da API.") from None


def organization_results(endpoint, key, start, end):
    params = {"start_time": int(start.timestamp()), "end_time": int(end.timestamp()),
              "bucket_width": "1d", "limit": 30}
    headers = {"Authorization": f"Bearer {key}"}
    seen = set()
    for _ in range(10):
        body = read_json("https://api.openai.com/v1/organization/" + endpoint, headers, params)
        buckets = body.get("data")
        if not isinstance(buckets, list):
            raise UsageError("Resposta de uso inválida.")
        for bucket in buckets:
            if not isinstance(bucket, dict) or not isinstance(bucket.get("results"), list):
                raise UsageError("Resposta de uso inválida.")
            for result in bucket["results"]:
                if not isinstance(result, dict):
                    raise UsageError("Resposta de uso inválida.")
                yield result
        if body.get("has_more") is False:
            return
        page = body.get("next_page")
        if body.get("has_more") is not True or not isinstance(page, str) or not page or page in seen:
            raise UsageError("A API não retornou todos os dados do período.")
        seen.add(page)
        params["page"] = page
    raise UsageError("Consulta incompleta. Selecione um período menor.")


def openai_usage(key, days):
    if not key:
        return {"status": "not_configured", "message": "Configure a chave administrativa opcional para ver os totais oficiais."}
    start, end = period(days)
    result = {"status": "ok", "start": start.isoformat(), "end": end.isoformat()}
    try:
        counts = dict(input_tokens=0, output_tokens=0, input_cached_tokens=0, num_model_requests=0)
        for row in organization_results("usage/completions", key, start, end):
            for field in counts:
                value = number(row.get(field))
                if value is None:
                    raise UsageError("A API não retornou todas as métricas de uso.")
                counts[field] += value
        result["completions"] = {"status": "ok", **counts}
    except UsageError as exc:
        result["completions"] = {"status": "error", "message": str(exc)}
    try:
        totals = {}
        for row in organization_results("costs", key, start, end):
            amount = row.get("amount")
            if not isinstance(amount, dict):
                raise UsageError("A API não retornou o valor do custo.")
            currency = amount.get("currency")
            if not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha():
                raise UsageError("Moeda do custo inválida.")
            try:
                value = Decimal(str(amount.get("value")))
                if not value.is_finite():
                    raise InvalidOperation()
            except InvalidOperation:
                raise UsageError("Valor do custo inválido.") from None
            currency = currency.upper()
            totals[currency] = totals.get(currency, Decimal(0)) + value
        result["costs"] = {"status": "ok", "totals": {k: str(v) for k, v in sorted(totals.items())}}
    except UsageError as exc:
        result["costs"] = {"status": "error", "message": str(exc)}
    return result


def heygen_usage(key):
    if not key:
        return {"status": "not_configured", "message": "Configure a chave HeyGen em configurar.bat."}
    try:
        payload = read_json("https://api.heygen.com/v3/users/me", {"x-api-key": key})
        data = payload.get("data")
        if not isinstance(data, dict):
            raise UsageError("Resposta de conta inválida.")
        billing = data.get("billing_type")
        if billing not in ("wallet", "subscription", "usage_based"):
            raise UsageError("Tipo de cobrança não reconhecido. Consulte o painel do HeyGen.")
        details = data.get(billing)
        if not isinstance(details, dict):
            raise UsageError("A API não retornou os dados de cobrança.")
        result = {"status": "ok", "billing_type": billing}
        if billing == "wallet":
            result["remaining_balance"] = number(details.get("remaining_balance"))
            currency = details.get("currency")
            result["currency"] = currency.upper() if isinstance(currency, str) and len(currency) == 3 and currency.isalpha() else None
        elif billing == "usage_based":
            for field in ("spending_current_usd", "spending_cap_usd", "included_credits", "remaining_credits"):
                result[field] = number(details.get(field))
        else:
            credits = details.get("credits") or {}
            if not isinstance(credits, dict):
                raise UsageError("A API não retornou os créditos da assinatura.")
            for field in ("premium_credits", "add_on_credits"):
                bucket = credits.get(field) or {}
                result[field] = number(bucket.get("remaining")) if isinstance(bucket, dict) else None
        return result
    except UsageError as exc:
        return {"status": "error", "message": str(exc)}
