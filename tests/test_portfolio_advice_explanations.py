"""Portfolio inference can explain only an independently selected action."""

import pytest
from test_ai_advisor_service import body, invoke, mocked
from moneybot.services.ai_advisor import AIAdvisorService, portfolio_rule


@pytest.mark.parametrize("authority", ["BUY", "HOLD", "SELL"])
@pytest.mark.parametrize("provider", ["BUY", "HOLD", "SELL", None, "WAIT", 42, ["BUY"]])
def test_model_action_cannot_substitute_for_authority(monkeypatch, authority, provider):
    reply = {"output_parsed": body(authority, portfolio=True)}
    reply["output_parsed"]["advice"] = provider
    calls = mocked(monkeypatch, reply, reply)
    result = invoke(
        AIAdvisorService(enabled=True, api_key="synthetic"),
        "portfolio",
        action=authority,
    )
    if authority == provider:
        assert result["advice"] == authority and result["mode"] == "ai_enhanced"
        assert len(calls) == 1
    else:
        assert result["advice"] is None and result["mode"] == "unavailable"
        assert len(calls) == 2


@pytest.mark.parametrize(
    "entry,price,score,expected",
    [
        (100, 90, 1.5, "HOLD"),
        (100, 90, 8, "BUY"),
        (100, 118, 6, "SELL"),
        (100, 101, 4, "HOLD"),
        (0, 100, 8, "BUY"),
        (0, 100, None, None),
        (100, None, 8, None),
        (100, 0, 8, None),
        (None, float("nan"), 8, None),
        (None, 100, float("inf"), None),
    ],
)
def test_rule_action_survives_inference_disablement(
    entry, price, score, expected, monkeypatch
):
    calls = mocked(monkeypatch)
    assert portfolio_rule(entry, price, score)[0] == expected
    assert (
        invoke(
            AIAdvisorService(enabled=False), "portfolio", action=expected, price=price
        )["advice"]
        is None
    )
    assert not calls
