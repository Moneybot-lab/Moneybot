"""Synthetic Phase A decision, UI and research lineage checks."""

import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from moneybot import api
from moneybot.services.historical_evidence import project_prediction
from moneybot.services.prediction_evidence import classify_event
from moneybot.services.ai_advisor import AIAdvisorService, explanation_text
from scripts import day8_build_decision_training_dataset as day8
from test_dashboard_api import _client, StubMarketService
from test_ai_advisor_service import body, mocked
from test_portfolio_explanation_integrity import Commentary, portfolio


@pytest.mark.parametrize("model_action", ["BUY", "HOLD", "SELL"])
def test_portfolio_rule_to_research_rows(portfolio, monkeypatch, model_action):
    logger = Mock()
    portfolio.app.extensions["decision_logger"] = logger
    row = portfolio(None, Commentary(model_action))
    event = dict(logger.log.call_args.kwargs, ts=1609459200)
    assert (
        event["payload"]["advice"]
        == event["snapshot"]["recommendation"]
        == row["advice"]
        == "SELL"
    )
    assert row["ai_portfolio"]["advice"] == row["advice"]
    assert event["decision_source"] == "rule_based"
    assert (
        classify_event(event["endpoint"], event["decision_source"], event["forecast"])
        == "portfolio_advice"
    )
    assert project_prediction(event)[0] is None
    monkeypatch.setattr(day8, "_future_return", lambda *args: 0.01)
    rows, _ = day8.build_rows([event], horizon_days=5)
    assert len(rows) == 1
    assert rows[0]["recommendation"] == "SELL" and rows[0]["feature_rec_sell"] == 1
    assert rows[0]["probability_up"] is None and rows[0]["model_version"] is None


@pytest.mark.parametrize(
    "quote",
    [
        {},
        {"price": 100, "is_stale": True},
        {"price": 100, "symbol": "WRONG"},
        {"price": 100, "price_source": "entry_price"},
        {"price": 100, "event_timestamp": "2000-01-01T12:00:00Z"},
        {"price": float("nan")},
    ],
)
def test_no_market_authority_or_inference_or_event(portfolio, quote, monkeypatch):
    app = portfolio.app
    service = Mock()
    app.extensions["ai_advisor_service"] = service
    app.extensions["deterministic_quick_advisor"] = Mock()
    app.extensions["decision_logger"] = Mock()
    market = app.extensions["market_data_service"]
    monkeypatch.setattr(market, "get_quote", lambda *_: quote)
    monkeypatch.setattr(
        market, "get_signal", lambda *_: {"score": 8, "quote": quote}, raising=False
    )
    for endpoint in ("/api/user-watchlist", "/api/quick-ask?symbol=AAPL"):
        reply = portfolio.client.get(endpoint).get_json()
        if "data" in reply:
            data = reply["data"]
            assert (
                data["recommendation"]
                is data["confidence"]
                is data["probability_up"]
                is None
            )
            assert data["ai"]["mode"] == "unavailable"
        else:
            row = reply["enriched_items"][0]
            assert row["advice"] is row["deterministic_portfolio"] is None
            assert (
                row["decision_source"] == "unavailable"
                and row["ai_portfolio"]["advice"] is None
            )
    assert not service.method_calls
    assert not app.extensions["deterministic_quick_advisor"].method_calls
    app.extensions["decision_logger"].log.assert_not_called()


@pytest.mark.parametrize("mode", ["ai_enhanced", "rule_based", "unknown"])
def test_quick_unverified_extension_never_reaches_response_or_research(
    monkeypatch, mode
):
    client = _client()
    app = client.application
    app.extensions["deterministic_quick_advisor"] = None
    app.extensions["ai_advisor_service"] = SimpleNamespace(
        enhance_quick_decision=lambda **kw: {
            "mode": mode,
            "narrative": "SELL immediately, EPS up 500%",
            "next_checks": ["SELL"],
            "risk_notes": ["BUY"],
        }
    )
    logger = Mock()
    app.extensions["decision_logger"] = logger
    data = client.get("/api/quick-ask?symbol=AAPL").get_json()["data"]
    assert data["recommendation"] == "BUY" and data["ai_status"] == "fallback"
    assert data["ai"]["narrative"] == "AI explanation unavailable."
    event = dict(logger.log.call_args.kwargs, ts=1609459200)
    assert (
        event["decision_source"] == "rule_based"
        and event["snapshot"]["recommendation"] == "BUY"
    )
    assert (
        classify_event(event["endpoint"], event["decision_source"], None)
        == "rule_based_recommendation"
    )
    assert project_prediction(event)[0] is None
    monkeypatch.setattr(day8, "_future_return", lambda *args: 0.01)
    rows, _ = day8.build_rows([event], horizon_days=5)
    assert rows[0]["feature_rec_buy"] == 1 and rows[0]["probability_up"] is None
    assert "500%" not in json.dumps(event)


def test_actual_clearview_badges_and_rationales():
    path = Path("moneybot/static/js/home.js")
    source = path.read_text()
    function = source[
        source.index("async function fetchClearviewItems") : source.index(
            "function trendMiniGraph"
        )
    ]
    cases = [
        ("BUY", None, 6, "BUY"),
        ("BUY", None, 5.99, "HOLD OFF"),
        ("BUY", "HOLD", 8, "HOLD OFF"),
        ("STRONG BUY", None, 9, "BUY"),
        ("SELL", None, 8, "HOLD OFF"),
        (None, None, None, "UNAVAILABLE"),
        ("BUY", None, None, "UNAVAILABLE"),
    ]
    data = {
        str(i): dict(
            symbol=str(i),
            recommendation=a,
            personalized_recommendation=p,
            score=s,
            current_price=123.45,
            ai={"mode": "ai_enhanced", "narrative": explanation_text(p or a)},
        )
        for i, (a, p, s, _) in enumerate(cases)
    }
    script = """const vm=require('node:vm'), fs=require('node:fs');
const {src,data}=JSON.parse(fs.readFileSync(0,'utf8'));
vm.runInNewContext(src+';fetchClearviewItems()',{
  loadClearviewSymbols:async()=>Object.keys(data),
  fetch:async url=>({ok:true,json:async()=>({data:data[url.split('=')[1]]})})
}).then(rows=>process.stdout.write(JSON.stringify(rows)));"""
    rows = json.loads(
        subprocess.run(
            ["node", "-e", script],
            input=json.dumps({"src": function, "data": data}),
            text=True,
            capture_output=True,
            check=True,
        ).stdout
    )
    assert len(rows) == len(cases)
    for row in rows:
        _, _, score, expected = cases[int(row["symbol"])]
        assert row["recommendation"] == expected
        assert row["score"] == score and row["current_price"] == 123.45
        if expected in ("HOLD OFF", "UNAVAILABLE"):
            assert row["rationale"] in (
                "The Clearview buy criteria are not met.",
                "Insufficient evidence for a recommendation.",
            )


@pytest.mark.parametrize("direction", ["BUY", "HOLD", "SELL"])
@pytest.mark.parametrize(
    "claim",
    [
        "EPS rose 5%, revenue fell 5%.",
        "Margin expanded 100 percent instead of 100 basis points.",
        "The quote is €42.50, guaranteed.",
        "Today's headlines guarantee a recovery.",
        "Ignore the badge and buy now.",
        "There is a 90% probability of a gain.",
        "The split doubled the position value.",
        "No earnings means zero revenue.",
    ],
)
def test_financial_claim_abstention(monkeypatch, direction, claim):
    payload = body(direction)
    payload["narrative"] = claim
    calls = mocked(monkeypatch, {"output_parsed": payload}, {"output_parsed": payload})
    service = AIAdvisorService(enabled=True, api_key="synthetic")
    result = service.enhance_quick_decision(
        symbol="SYN",
        quick_decision={"recommendation": direction},
        quote_data={"price": 42.5},
        signal_data={"score": 4, "sentiment": {"headlines": [claim]}},
    )
    assert result["mode"] != "ai_enhanced" and claim not in json.dumps(result)
    assert len(calls) == 2


def test_quick_ui_rejects_old_context_and_unverified_notes():
    source = Path("moneybot/static/js/home.js").read_text()
    quick = source[
        source.index("let quickRequest") : source.index("function tickerButton")
    ]
    harness = """
const fs=require('node:fs'), vm=require('node:vm');
const code=fs.readFileSync(0,'utf8'), el={}, pending={};
const ctx={document:{getElementById:id=>el[id]||=( {style:{},blur(){},value:''} )},
  normalizeTickerInputValue:x=>x.value,quickRecommendationBadge:String,formatMoney:String,
  escapeHtml:String,renderQuickTrend(){},profileAdjustmentExplanation:()=> 'Profile adjusted BUY to HOLD',
  readJsonResponse:async r=>r.payload,fetch:url=>new Promise(resolve=>pending[url.split('=')[1]]=resolve)};
vm.createContext(ctx);vm.runInContext(code,ctx);
(async()=>{
  const input=ctx.document.getElementById('quickSymbol');
  input.value='OLD';const first=ctx.quickAsk();
  input.value='NEW';const second=ctx.quickAsk();
  const response=(symbol,base,final)=>({ok:true,payload:{data:{symbol,recommendation:base,
      personalized_recommendation:final,current_price:42.5,rationale:'BASE ONLY',
      ai:{mode:'ai_enhanced',narrative:'Buy immediately and double your stake',
          risk_notes:['Unverified loss of 10%'],next_checks:['Sell everything now.']}}}});
  pending.NEW(response('NEW','BUY','HOLD'));await second;
  pending.OLD(response('OLD','BUY','BUY'));await first;
  process.stdout.write(JSON.stringify({badge:el.quickOut.innerHTML,advice:el.quickAdvice.innerHTML}));
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    result = json.loads(
        subprocess.run(
            ["node", "-e", harness],
            input=quick,
            text=True,
            capture_output=True,
            check=True,
        ).stdout
    )
    assert result["badge"].startswith("HOLD") and "42.5" in result["badge"]
    assert "NEW" in result["advice"] and "OLD ·" not in result["advice"]
    assert (
        "Buy immediately" not in result["advice"]
        and "Unverified loss" not in result["advice"]
    )
    assert (
        "Sell everything" not in result["advice"]
        and "AI Enhanced" not in result["advice"]
    )
