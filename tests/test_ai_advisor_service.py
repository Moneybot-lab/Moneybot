"""Exercise both public inference paths against synthetic Responses envelopes."""

import json
from types import SimpleNamespace

import pytest
from curl_cffi import requests as responses_http
from curl_cffi.requests import exceptions as response_errors

from moneybot.services.ai_advisor import (
    AIAdvisorService,
    NEXT_CHECKS,
    RISK_NOTES,
    explanation_text,
)


def body(action="BUY", portfolio=False):
    data = {"risk_notes": list(RISK_NOTES[:2]), "next_checks": list(NEXT_CHECKS[:2])}
    if portfolio:
        data.update(advice=action, advice_reason=explanation_text(action))
    else:
        data["narrative"] = explanation_text(action)
    return data


def invoke(service, lane="quick", symbol="SYN", action="BUY", price=100, score=5):
    if lane == "portfolio":
        return service.enhance_portfolio_position(
            symbol=symbol,
            entry_price=80,
            shares=3,
            current_price=price,
            signal_data={"score": score},
            authoritative_action=action,
        )
    return service.enhance_quick_decision(
        symbol=symbol,
        quote_data={"price": price},
        signal_data={"score": score},
        quick_decision={"recommendation": action, "rationale": "no pts"},
    )


def mocked(monkeypatch, *responses):
    calls = []

    def post(url, **kwargs):
        reply = responses[len(calls)]
        calls.append(kwargs)
        assert url == "https://api.openai.com/v1/responses"
        assert kwargs["allow_redirects"] is False
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(
            status_code=200, raise_for_status=lambda: None, json=lambda: reply
        )

    monkeypatch.setattr(responses_http, "post", post)
    return calls


@pytest.mark.parametrize(
    "model,lane,budgets",
    [
        ("gpt-6-luna", "quick", [220, 420]),
        ("gpt-6.1-terra", "quick", [220, 420]),
        ("gpt-6.1-terra", "portfolio", [420, 420]),
    ],
)
def test_matched_retry_profile(monkeypatch, lane, budgets, model):
    svc = AIAdvisorService(enabled=True, api_key="synthetic", model=model)
    good = body(portfolio=lane == "portfolio")
    calls = mocked(
        monkeypatch,
        {"status": "incomplete", "output_parsed": good},
        {
            "status": "completed",
            "output": [
                {"type": "reasoning"},
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(good)}],
                },
            ],
        },
    )
    assert invoke(svc, lane)["mode"] == "ai_enhanced"
    assert [call["json"]["max_output_tokens"] for call in calls] == budgets
    for call in calls:
        assert 0 < call["timeout"] <= svc.timeout_s
        payload = call["json"]
        assert set(payload) == {
            "model",
            "input",
            "max_output_tokens",
            "store",
            "reasoning",
            "text",
        }
        assert payload["model"] == model and payload["store"] is False
        assert payload["reasoning"] == {"effort": "low"}
        fmt = payload["text"]["format"]
        assert fmt["type"] == "json_schema" and fmt["strict"]
        assert fmt["schema"]["additionalProperties"] is False
        assert set(fmt["schema"]["required"]) == set(good)


@pytest.mark.parametrize("key", ["output_json", "output_parsed", "output_text"])
def test_completed_legacy_envelopes(monkeypatch, key):
    good = body()
    mocked(monkeypatch, {key: json.dumps(good) if key == "output_text" else good})
    assert (
        invoke(AIAdvisorService(enabled=True, api_key="synthetic"))["narrative"]
        == good["narrative"]
    )


@pytest.mark.parametrize("lane", ["quick", "portfolio"])
@pytest.mark.parametrize(
    "bad",
    [
        {"output_text": "truncated {"},
        {"output_parsed": {}},
        {"output_parsed": {"advice": "HOLD"}},
        {"output_parsed": {**body(), "confidence": 0.99}},
        {"output_parsed": {**body(), "risk_notes": [1, 2]}},
        {
            "output_parsed": {
                **body(),
                "narrative": "Buy now despite the displayed HOLD",
            }
        },
        {
            "output_parsed": {
                **body(),
                "next_checks": ["EPS rose 40%", "Revenue fell 10 bps"],
            }
        },
        {
            "output": [{"type": "function_call", "name": "trade"}],
            "output_parsed": body(),
        },
        {"status": "failed", "output_parsed": body()},
        {"status": "in_progress", "output_parsed": body()},
        {
            "output": [{"content": [{"type": "refusal", "refusal": "refused"}]}],
            "output_parsed": body(),
        },
        "data: [DONE]",
        {"status": "incomplete", "output_parsed": body()},
        {"model": "other", "output_parsed": body()},
    ],
)
def test_untrusted_output_never_published(monkeypatch, lane, bad):
    calls = mocked(monkeypatch, bad, bad)
    result = invoke(AIAdvisorService(enabled=True, api_key="synthetic"), lane)
    assert result["mode"] != "ai_enhanced" and result.get("advice") is None
    assert result["risk_notes"] == result["next_checks"] == []
    assert 1 <= len(calls) <= 2


@pytest.mark.parametrize("lane", ["quick", "portfolio"])
@pytest.mark.parametrize("status", [400, 401, 403, 404, 429])
def test_permanent_error_and_retry_after(monkeypatch, lane, status):
    error = response_errors.HTTPError(
        "synthetic",
        response=SimpleNamespace(
            status_code=status,
            headers={"Retry-After": "180"},
            json=lambda: {"error": {"code": "insufficient_quota"}},
        ),
    )
    calls = mocked(monkeypatch, error)
    svc = AIAdvisorService(enabled=True, api_key="synthetic")
    assert invoke(svc, lane)["reason"] == (
        "quota_exhausted" if status == 429 else "permanent_http"
    )
    assert invoke(svc, lane)["reason"] == "cooldown_after_failure"
    assert len(calls) == 1


def test_quick_cache_profile_context_ttl_and_disable(monkeypatch):
    import moneybot.services.ai_advisor as module

    now = [500.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    calls = mocked(monkeypatch, *([{"output_parsed": body()}] * 5))
    svc = AIAdvisorService(enabled=True, api_key="synthetic", cache_ttl_s=10)
    for _ in range(2):
        assert invoke(svc)["mode"] == "ai_enhanced"
    assert len(calls) == 1
    assert invoke(svc, price=101)["mode"] == "ai_enhanced"
    assert invoke(svc, symbol="OTHER")["mode"] == "ai_enhanced"
    svc.profiles["quick"] = svc.profiles["portfolio"]
    assert invoke(svc)["model"] == "gpt-6.1-terra"
    now[0] += 11
    assert invoke(svc)["mode"] == "ai_enhanced"
    svc.quick_enabled = False
    assert invoke(svc)["model"] == "none"
    assert len(calls) == 5


def test_thin_signal_and_absent_authority_make_zero_attempts(monkeypatch):
    calls = mocked(monkeypatch)
    svc = AIAdvisorService(enabled=True, api_key="synthetic")
    assert (
        invoke(svc, action="HOLD OFF FOR NOW", score=1)["mode"] == "skipped_low_signal"
    )
    for lane in ("quick", "portfolio"):
        assert invoke(svc, lane, action=None)["reason"] == "missing_authority"
        assert invoke(svc, lane, price=None)["reason"] == "missing_authority"
    assert not calls


@pytest.mark.parametrize(
    "envelope",
    [
        {"object": "response", "id": "synthetic", "output_parsed": body()},
        {
            "output_parsed": body(),
            "output_text": json.dumps({**body(), "narrative": "SELL"}),
        },
        {
            "output": [
                {
                    "content": [
                        {"parsed": body()},
                        {"parsed": {**body(), "next_checks": ["Buy now"]}},
                    ]
                }
            ]
        },
        {"output_text": '{"narrative":"SELL",' + json.dumps(body())[1:]},
    ],
)
def test_ambiguous_or_incomplete_contract(monkeypatch, envelope):
    mocked(monkeypatch, envelope, envelope)
    assert (
        invoke(AIAdvisorService(enabled=True, api_key="synthetic"))["mode"]
        != "ai_enhanced"
    )


def test_cache_scopes_and_mutations_are_isolated(monkeypatch):
    service = AIAdvisorService(enabled=True, api_key="synthetic")
    calls = mocked(monkeypatch, {"output_parsed": body()}, {"output_parsed": body()})

    def run(scope):
        return service.enhance_quick_decision(
            symbol="SYN",
            quote_data={"price": 100},
            signal_data={"score": 5},
            quick_decision={"recommendation": "BUY", "cache_scope": scope},
        )

    run("alice")["risk_notes"].clear()
    assert len(run("alice")["risk_notes"]) == 2 and len(calls) == 1
    assert len(run("bob")["risk_notes"]) == 2 and len(calls) == 2
    assert all(
        "alice" not in call["json"]["input"] and "bob" not in call["json"]["input"]
        for call in calls
    )


def test_elapsed_budget_prevents_late_publication_or_retry(monkeypatch):
    from moneybot.services import ai_advisor

    now = [100.0]
    monkeypatch.setattr(ai_advisor.time, "monotonic", lambda: now[0])
    calls = []

    def late(*args, **kwargs):
        calls.append(kwargs["timeout"])
        now[0] += 3.0
        return SimpleNamespace(
            status_code=200,
            raise_for_status=lambda: None,
            json=lambda: {"output_parsed": body()},
        )

    monkeypatch.setattr(responses_http, "post", late)
    service = AIAdvisorService(enabled=True, api_key="synthetic", timeout_s=2)
    assert invoke(service)["mode"] != "ai_enhanced"
    assert calls == [2.0]


@pytest.mark.parametrize("status", [408, 409, 503])
def test_transient_http_can_recover_on_same_model(monkeypatch, status):
    error = response_errors.HTTPError(
        "synthetic", response=SimpleNamespace(status_code=status, headers={})
    )
    calls = mocked(monkeypatch, error, {"output_parsed": body()})
    result = invoke(AIAdvisorService(enabled=True, api_key="synthetic"))
    assert result["mode"] == "ai_enhanced"
    assert [call["json"]["model"] for call in calls] == ["gpt-6-luna"] * 2


def test_slow_continuous_response_obeys_total_transfer_deadline(tmp_path, monkeypatch):
    """A local Unix-socket fixture sends bytes frequently enough to defeat an idle timeout."""
    from http.server import BaseHTTPRequestHandler
    import socketserver
    import threading
    import time
    from curl_cffi import CurlOpt

    class SlowResponse(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", "200")
            self.end_headers()
            try:
                for _ in range(100):
                    self.wfile.write(b"  ")
                    self.wfile.flush()
                    time.sleep(0.015)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    socket_path = str(tmp_path / "slow.sock")
    real_post = responses_http.post
    with socketserver.UnixStreamServer(socket_path, SlowResponse) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        calls = []

        def local_post(url, **kwargs):
            calls.append(kwargs["timeout"])
            return real_post(
                "http://localhost/synthetic",
                curl_options={
                    **kwargs.pop("curl_options"),
                    CurlOpt.UNIX_SOCKET_PATH: socket_path.encode(),
                    CurlOpt.PROXY: b"",
                },
                **kwargs,
            )

        monkeypatch.setattr(responses_http, "post", local_post)
        try:
            start = time.monotonic()
            result = invoke(
                AIAdvisorService(enabled=True, api_key="fixture", timeout_s=0.15)
            )
            elapsed = time.monotonic() - start
            assert result["reason"] == "timeout" and result["mode"] != "ai_enhanced"
            assert len(calls) == 1 and 0.08 <= elapsed < 0.6
        finally:
            server.shutdown()
            thread.join(timeout=2)
