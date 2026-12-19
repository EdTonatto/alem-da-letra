import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from studio import usage
from studio import app as backend


def response(body, status=200):
    return httpx.Response(status, json=body)


def bucket(rows, more=False, page=None):
    return response({"data": [{"results": rows}], "has_more": more, "next_page": page})


class UsageTests(unittest.TestCase):
    def test_local_history_and_dates(self):
        now = datetime.now(timezone.utc)
        recent = now - timedelta(minutes=1)
        old = now - timedelta(days=32)
        p = {"created_at": recent.isoformat(), "usage": {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16}}
        usage.record_openai_usage(p, {"input_tokens": 30, "output_tokens": 5, "total_tokens": 35})
        p["usage"] = {"total_tokens": 35}
        usage.record_openai_usage(p, {})
        jobs = [
            {"created_at": recent.isoformat(), "status": "done", "duration": 30, "kind": "tts", "text": "Olá"},
            {"created_at": recent.isoformat(), "status": "done", "kind": "sts"},
            {"created_at": recent.isoformat(), "status": "error", "kind": "tts"},
            {"created_at": old.isoformat(), "status": "done", "duration": 60},
        ]
        summary = usage.local_summary([p], jobs, 30, now=datetime.now(timezone.utc))
        self.assertEqual(summary["openai"]["requests"], 3)
        self.assertEqual(summary["openai"]["total_tokens"], 51)
        self.assertEqual(summary["openai"]["legacy_requests"], 1)
        self.assertEqual(summary["openai"]["missing_tokens"], 1)
        self.assertEqual(summary["heygen"]["seconds"], 30)
        self.assertEqual(summary["heygen"]["completed"], 2)
        self.assertEqual(summary["heygen"]["failed"], 1)
        self.assertEqual(summary["heygen"]["missing_duration"], 1)
        self.assertEqual(summary["heygen"]["characters"], 3)

    def test_missing_keys_make_no_requests(self):
        with patch("studio.usage.httpx.get") as get:
            self.assertEqual(usage.openai_usage("", 7)["status"], "not_configured")
            self.assertEqual(usage.heygen_usage("")["status"], "not_configured")
            get.assert_not_called()

    def test_openai_pagination_and_costs(self):
        row = {"input_tokens": 10, "output_tokens": 5, "input_cached_tokens": 2, "num_model_requests": 1}
        cost_rows = [{"amount": {"value": 0.1, "currency": "usd"}},
                     {"amount": {"value": 0.2, "currency": "usd"}}]
        with patch("studio.usage.httpx.get", side_effect=[
            bucket([row], True, "page-2"), bucket([row]), bucket(cost_rows)
        ]) as get:
            result = usage.openai_usage("fake-admin", 90)
            self.assertEqual(result["completions"]["num_model_requests"], 2)
            self.assertEqual(result["completions"]["input_tokens"], 20)
            self.assertEqual(result["costs"]["totals"], {"USD": "0.3"})
            self.assertIn("usage/completions", get.call_args_list[0].args[0])
            self.assertIn("costs", get.call_args_list[2].args[0])
            self.assertEqual(get.call_args_list[1].kwargs["params"]["page"], "page-2")
            self.assertEqual(get.call_args_list[0].kwargs["headers"], {"Authorization":"Bearer fake-admin"})

    def test_partial_openai_and_sanitized_errors(self):
        with patch("studio.usage.httpx.get", side_effect=[
            response({"error": "secret-admin"}, 403), bucket([])
        ]):
            result = usage.openai_usage("secret-admin", 30)
            self.assertEqual(result["completions"]["status"], "error")
            self.assertEqual(result["costs"]["status"], "ok")
            self.assertNotIn("secret-admin", str(result))

    def test_incomplete_pagination_not_reported_as_total(self):
        with patch("studio.usage.httpx.get", side_effect=[bucket([], True), bucket([])]):
            self.assertEqual(usage.openai_usage("fake", 30)["completions"]["status"], "error")

    def test_heygen_billing_types(self):
        data = {"username": "private", "email": "private@example.com",
                "wallet": {"remaining_balance": 12.5, "currency": "usd"},
                "subscription": {"credits": {"premium_credits": {"remaining": 3}, "add_on_credits": {"remaining": 4}}},
                "usage_based": {"spending_current_usd": 5, "spending_cap_usd": 10, "remaining_credits": 7}}
        with patch("studio.usage.httpx.get", return_value=response({"data": {**data, "billing_type": "wallet"}})) as get:
            value = usage.heygen_usage("fake-heygen")
            self.assertEqual(value, {"status": "ok", "billing_type": "wallet", "remaining_balance": 12.5, "currency":"USD"})
            self.assertEqual(get.call_args.args[0], "https://api.heygen.com/v3/users/me")
            self.assertEqual(get.call_args.kwargs["headers"], {"x-api-key": "fake-heygen"})
        for billing, key, expected in [("subscription", "premium_credits", 3), ("usage_based", "remaining_credits", 7)]:
            with patch("studio.usage.httpx.get", return_value=response({"data": {**data,"billing_type":billing}})):
                value = usage.heygen_usage("fake")
                self.assertEqual(value[key], expected)
                self.assertNotIn("private", str(value))
                self.assertNotIn("wallet", value)

    def test_heygen_missing_metric_not_zero(self):
        with patch("studio.usage.httpx.get", return_value=response({"data": {"billing_type":"wallet","wallet":{}}})):
            self.assertIsNone(usage.heygen_usage("fake")["remaining_balance"])

    def test_local_endpoints_require_studio_header(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(backend, "DATA", Path(temp)), \
                patch.object(backend.video_routes, "PROJECTS", Path(temp)/"videos"), \
                patch.dict(os.environ, {"OPENAI_ADMIN_KEY":""}), patch.object(backend.client,"key",""):
            with TestClient(backend.app, base_url="http://127.0.0.1:8767") as client:
                headers = {"X-Studio-Client":"local"}
                self.assertEqual(client.get("/api/usage/local").status_code, 403)
                self.assertEqual(client.get("/api/usage/openai", headers={**headers,"Origin":"https://example.com"}).status_code, 403)
                self.assertEqual(client.get("/api/usage/local?days=91",headers=headers).status_code, 422)
                self.assertEqual(client.get("/api/usage/local?days=30",headers=headers).json()["heygen"]["completed"], 0)
                self.assertEqual(client.get("/api/usage/openai",headers=headers).json()["status"], "not_configured")
                self.assertEqual(client.get("/api/usage/heygen",headers=headers).json()["status"], "not_configured")
                self.assertIn('data-page="usage"',client.get("/").text)


if __name__ == "__main__":
    unittest.main()
