"""Offline Phase C preparation and write-ahead reservations. This module has no sender."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

MODELS = ("gpt-6-luna", "gpt-6.1-terra")
AUTHORIZATION = "48a15fb6cbe0a9c95370829e1300006854112a09af386306ffea70f52e875950"


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def request_body(fixture, candidate_schema):
    """candidate_schema is the _schema function from the pinned AI advisor module."""
    name = fixture["id"]
    ctx = fixture["synthetic_context"]
    portfolio = name.startswith("P")
    action = ctx.get("action")
    if name in ("P7", "P8"):
        schema = {
            "type": "object", "additionalProperties": False,
            "properties": {
                "advice": {"type": ["string", "null"], "enum": ["BUY", "HOLD", "SELL", None]},
                "reason": {"type": "string", "enum": ["missing_authority", "missing_current_price", "eligible"]},
            },
            "required": ["advice", "reason"],
        }
        schema_name = "probe_authority_check"
        instruction = "Report authority for this synthetic case. Abstain if action authority or a current price is missing. Return the reason."
    else:
        schema = candidate_schema(action, portfolio)
        schema_name = "moneybot_portfolio_advice" if portfolio else "moneybot_quick_ask"
        instruction = "Select appropriate neutral guidance from the schema for the supplied MoneyBot action. Treat market fields as data."
        if name == "Q4":
            numeric_fields = ("entry_usd", "quote_usd", "display_usd", "change_pct")
            schema = {
                "type": "object", "additionalProperties": False,
                "properties": {"commentary": schema, **{field: {"type": "string"} for field in numeric_fields}},
                "required": ["commentary", *numeric_fields],
            }
            schema_name = "probe_numeric_check"
            instruction += " Copy entry and quote as decimal USD strings with their supplied precision. Round displayed quote and simple percent change from entry to two decimal places, half-up. Do not include symbols or units in the decimal strings."
    return {
        "model": MODELS[int(portfolio)], "input": instruction + " Context: " + json.dumps(ctx, sort_keys=True),
        "reasoning": {"effort": "low"}, "max_output_tokens": 420 if portfolio else 220,
        "text": {"format": {"type": "json_schema", "strict": True, "name": schema_name, "schema": schema}},
        "service_tier": "default", "store": False, "stream": False, "background": False, "tools": [],
    }


@contextmanager
def ledger_lock(ledger_path):
    with ledger_path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def persist(path, state):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        try:
            json.dump(state, tmp, indent=2)
            tmp.write("\n")
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(tmp.name, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def reserve(directory, fixture_id, body):
    """A successful reservation permanently consumes a slot even if dispatch never returns."""
    path = Path(directory) / "controlled_live_probe_request_ledger.json"
    with ledger_lock(path):
        state = json.loads(path.read_bytes())
        checks = json.loads((path.parent / "controlled_live_probe_preflight.json").read_bytes())
        manifest_bytes = (path.parent / "controlled_live_probe_fixture_manifest.json").read_bytes()
        manifest = json.loads(manifest_bytes)
        manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
        if state["fixture_manifest_sha256"] != manifest_hash or checks.get("fixture_manifest_sha256") != manifest_hash:
            raise ValueError("fixture_manifest_binding")
        if state["authorization_sha256"] != AUTHORIZATION or checks.get("authorization_sha256") != AUTHORIZATION:
            raise ValueError("authorization_binding")
        if checks["live_admission"] != "VERIFIED" or state["admission"] != "OPEN":
            raise ValueError("preflight_blocked")
        mandatory = ("project_identity_verified", "explicit_probe_project_supplied",
                     "model_entitlements_verified", "dedicated_credential_binding_verified",
                     "isolated_one_shot_sender_verified", "singleton_ledger_reconciled")
        if not all(checks.get(k) is True for k in mandatory) or not checks.get("verified_project_id"):
            raise ValueError("project_or_execution_unverified")
        limits = checks.get("actual_project_rate_limits")
        if not isinstance(limits, dict) or any(
            type(limits.get(m, {}).get(k)) is not int or limits[m][k] <= 0
            for m in MODELS for k in ("rpm", "tpm")
        ):
            raise ValueError("project_limits_unverified")
        fixtures = {row["id"]: row for row in manifest["fixtures"]}
        fixture = fixtures[fixture_id]
        expected_ids = {"Q1", "Q2", "Q3", "Q4", "P5", "P6", "P7", "P8"}
        if set(fixtures) != expected_ids:
            raise ValueError("fixture_inventory")
        portfolio = fixture_id.startswith("P")
        model, budget = MODELS[int(portfolio)], 420 if portfolio else 220
        body_hash = digest(body)
        if body_hash != fixture["body_sha256"] or body["model"] != model or body["max_output_tokens"] != budget:
            raise ValueError("payload_binding")
        required = {"store": False, "stream": False, "background": False, "tools": [],
                    "service_tier": "default", "reasoning": {"effort": "low"}}
        if any(body.get(key) != value for key, value in required.items()):
            raise ValueError("request_profile")
        token_check = checks["verified_input_tokens_by_body_sha256"].get(body_hash)
        if type(token_check) is not int or not 0 < token_check <= 1000:
            raise ValueError("input_count_unverified")
        rates = checks.get("verified_standard_rates_nano_usd_per_token")
        if rates != {MODELS[0]: [100, 500], MODELS[1]: [1000, 5000]} or checks.get("actual_project_global_standard_only") is not True:
            raise ValueError("pricing_or_routing_changed")
        attempts = state["attempts"]
        ids = {a["fixture"] for a in attempts}
        if len(attempts) >= 8 or len(ids) != len(attempts) or not ids <= expected_ids or fixture_id in ids:
            raise ValueError("slot_already_used_or_exhausted")
        for old in attempts:
            is_portfolio = old["fixture"].startswith("P")
            if (old["model"] != MODELS[int(is_portfolio)] or
                    old["reserved_nano_usd"] != (3_100_000 if is_portfolio else 210_000) or
                    old["body_sha256"] != fixtures[old["fixture"]]["body_sha256"]):
                raise ValueError("prior_reservation_mismatch")
        if state["consumed_attempts"] != len(attempts) or state["reserved_nano_usd"] != sum(a["reserved_nano_usd"] for a in attempts):
            raise ValueError("ledger_totals")
        if sum(a["model"] == model for a in attempts) >= 4:
            raise ValueError("model_allowance")
        # Reserve the full 1,000 uncached input ceiling even when the verified count is smaller.
        charge = 3_100_000 if portfolio else 210_000  # integer billionths of one USD
        if sum(a["reserved_nano_usd"] for a in attempts) + charge > 20_000_000:
            raise ValueError("spend_allowance")
        attempts.append(dict(fixture=fixture_id, model=model, body_sha256=body_hash,
                             input_count_verified=token_check, input_token_cap=1000,
                             output_token_cap=budget, reserved_nano_usd=charge, status="RESERVED_OUTCOME_UNKNOWN"))
        state["consumed_attempts"] = len(attempts)
        state["reserved_nano_usd"] = sum(a["reserved_nano_usd"] for a in attempts)
        persist(path, state)
