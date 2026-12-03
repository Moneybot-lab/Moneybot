from __future__ import annotations

import json
import logging
import math
import os
import smtplib
from moneybot.services.ops_execution import execute_ops
from moneybot.services.ops_runtime import run_bounded
import subprocess
import sys
import time
import uuid
import hmac
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from collections import defaultdict, deque
from decimal import Decimal
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from functools import wraps
from typing import Any, Dict, Tuple

import yfinance as yf
from flask import Blueprint, Response, current_app, g, jsonify, request, session, stream_with_context, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from advice_engine import compute_user_advice

from .services.ai_advisor import (AI_FAILURE_REASONS, QUICK_ACTIONS, UNAVAILABLE,
                                  portfolio_rule, valid_commentary)
from .services.request_timing import call as timing_call, timed, mark
from .services.portfolio_enrichment import admit, ObsoletePortfolio, MAX_ENRICHMENT_SECONDS
from .extensions import db
from sqlalchemy import or_, text
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.orm.exc import StaleDataError

from .models import (
    FcmDeviceToken,
    InvestorProfile,
    InvestorProfileRevision,
    NotificationTriggerPreference,
    SoldTrade,
    User,
    WatchlistItem,
)
from .services.decision_log import read_decision_events, summarize_decision_events
from .services.decision_log_export import (
    ContinuityError,
    advance_checkpoint,
    analyze_decision_log,
    default_continuity_state_path,
    stream_exact_prefix,
)
from .services.investor_profile import (
    InvestorProfileValidationError,
    profile_payload,
    revision_payload,
    serialized_profile_values,
    stored_profile_values,
    update_completion_timestamp,
    validate_profile_updates,
)
from .services.model_metadata import load_artifact_history, load_artifact_metadata
from .services.production_servability import validate_certification
from .services.decision_snapshot import build_decision_snapshot
from .services.suitability_policy import UserDecisionContext
from .services.market_stream import STREAM_SCHEMA_VERSION, register_demand_safely
from .services.live_market import LiveQuoteResolver, sse_encode
from .services.market_data_providers import ExchangeCalendar, quote_freshness
from .services.outcome_tracking import (
    OutcomeHistoryCache,
    close_values,
    evaluate_decision_events,
    merge_recent_rows,
    rows_with_any_horizon_return,
    rows_with_horizon_accuracy_outcome,
    rows_with_horizon_return,
    select_recent_unique_rows,
    summarize_outcome_rows,
    summarize_paper_pnl_by_action,
)
from .services.runtime_paths import (
    day13_calibration_report_path,
    day13_recalibration_plan_path,
    decision_events_log_path,
    historical_validation_report_path,
    resolve_runtime_dir,
)


api_bp = Blueprint("api", __name__, url_prefix="/api")




def _experiment_metadata(*, cohort_id: str) -> dict[str, Any]:
    return {
        "experiment_id": str(current_app.config.get("EXPERIMENT_ID") or "default"),
        "cohort_id": str(cohort_id or current_app.config.get("EXPERIMENT_COHORT_DEFAULT") or "control"),
        "rollout_seed": str(current_app.config.get("DETERMINISTIC_ROLLOUT_SEED") or ""),
        "rollout_percentage": current_app.config.get("DETERMINISTIC_ROLLOUT_PERCENTAGE"),
        "portfolio_rollout_percentage": current_app.config.get("DETERMINISTIC_PORTFOLIO_ROLLOUT_PERCENTAGE"),
        "rollout_dry_run": bool(current_app.config.get("DETERMINISTIC_ROLLOUT_DRY_RUN")),
    }

def _runtime_data_path(filename: str) -> str:
    base_dir = os.getenv("MONEYBOT_PERSISTENT_DATA_DIR", "data")
    os.makedirs(base_dir, exist_ok=True)
    return os.path.join(base_dir, filename)


def _file_diagnostics(path: str | Path) -> dict[str, Any]:
    file_path = Path(path)
    exists = file_path.exists()
    diagnostics: dict[str, Any] = {
        "path": str(file_path),
        "exists": exists,
        "mtime_utc": None,
    }
    if not exists:
        return diagnostics
    stat = file_path.stat()
    diagnostics["size_bytes"] = stat.st_size
    diagnostics["mtime_utc"] = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    return diagnostics


def _load_materialized_outcomes_snapshot(
    path: str,
    *,
    max_age_seconds: int,
    allow_stale: bool = False,
) -> dict[str, Any] | None:
    file_path = Path(path)
    if not file_path.exists():
        return None
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    computed_at = payload.get("computed_at_utc")
    if not isinstance(data, dict) or not isinstance(computed_at, str):
        return None
    try:
        computed_dt = datetime.fromisoformat(computed_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    age_seconds = (datetime.now(timezone.utc) - computed_dt.astimezone(timezone.utc)).total_seconds()
    max_age = max(1, int(max_age_seconds))
    if age_seconds < 0:
        return None
    stale = age_seconds > max_age
    if stale and not allow_stale:
        return None
    return {
        "data": data,
        "computed_at_utc": computed_dt.astimezone(timezone.utc).isoformat(),
        "age_seconds": int(age_seconds),
        "stale": stale,
    }


def _load_fresh_json_payload(path: str, *, max_age_seconds: int) -> dict[str, Any] | None:
    file_path = Path(path)
    if not file_path.exists():
        return None
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except OSError:
        logging.exception("Failed to read JSON payload at path=%s", file_path)
        return None
    except json.JSONDecodeError:
        logging.exception("Failed to decode JSON payload at path=%s", file_path)
        return None
    if not isinstance(payload, dict):
        return None
    computed_at = payload.get("computed_at_utc")
    if not isinstance(computed_at, str):
        return None
    try:
        computed_dt = datetime.fromisoformat(computed_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    age_seconds = (datetime.now(timezone.utc) - computed_dt.astimezone(timezone.utc)).total_seconds()
    if age_seconds < 0 or age_seconds > max(1, int(max_age_seconds)):
        return None
    return {
        **payload,
        "computed_at_utc": computed_dt.astimezone(timezone.utc).isoformat(),
        "age_seconds": int(age_seconds),
    }


def _normalized_decision_logging_health(decision_logger) -> dict[str, Any]:
    health = decision_logger.health() if decision_logger is not None else {}
    if not isinstance(health, dict):
        health = {}
    return {
        "enabled": bool(health.get("enabled", False)),
        "output_path": str(health.get("output_path") or ""),
        "source_counts": health.get("source_counts") if isinstance(health.get("source_counts"), dict) else {},
        "endpoint_counts": health.get("endpoint_counts") if isinstance(health.get("endpoint_counts"), dict) else {},
    }


def _normalized_decision_summary(summary: dict[str, Any], *, logging_enabled: bool) -> dict[str, Any]:
    return {
        "schema_version": "decision_log_summary.v1",
        "path": str(summary.get("path") or ""),
        "events_considered": int(summary.get("events_considered") or 0),
        "source_counts": summary.get("source_counts") if isinstance(summary.get("source_counts"), dict) else {},
        "endpoint_counts": summary.get("endpoint_counts") if isinstance(summary.get("endpoint_counts"), dict) else {},
        "top_symbols": summary.get("top_symbols") if isinstance(summary.get("top_symbols"), list) else [],
        "latest_event": summary.get("latest_event") if isinstance(summary.get("latest_event"), dict) else None,
        "logging_enabled": bool(logging_enabled),
    }




def _password_reset_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="moneybot-password-reset")


def _build_password_reset_link(user: User) -> str:
    token = _password_reset_serializer().dumps({"user_id": user.id})
    base_url = (current_app.config.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if base_url:
        return f"{base_url}/reset-password?token={token}"
    return url_for("reset_password_page", token=token, _external=True)




def _password_reset_email_configured() -> bool:
    smtp_host = (current_app.config.get("SMTP_HOST") or "").strip()
    from_email = (current_app.config.get("PASSWORD_RESET_FROM_EMAIL") or current_app.config.get("SMTP_USER") or "").strip()
    return bool(smtp_host and from_email)

def _send_reset_email(email: str, reset_link: str) -> bool:
    smtp_host = (current_app.config.get("SMTP_HOST") or "").strip()
    smtp_port = int(current_app.config.get("SMTP_PORT") or 587)
    smtp_user = (current_app.config.get("SMTP_USER") or "").strip()
    smtp_password = current_app.config.get("SMTP_PASSWORD") or ""
    smtp_use_tls = bool(current_app.config.get("SMTP_USE_TLS", True))
    smtp_use_ssl = bool(current_app.config.get("SMTP_USE_SSL", False))
    from_email = (current_app.config.get("PASSWORD_RESET_FROM_EMAIL") or smtp_user or "").strip()
    from_name = (current_app.config.get("PASSWORD_RESET_FROM_NAME") or "Moneybot Labs").strip()

    if not _password_reset_email_configured():
        logging.warning("Password reset email not sent: SMTP_HOST or sender email is not configured.")
        return False

    msg = EmailMessage()
    msg["Subject"] = "Reset your Moneybot password"
    msg["From"] = f"{from_name} <{from_email}>" if from_name else from_email
    msg["Reply-To"] = from_email
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=(from_email.split("@", 1)[1] if "@" in from_email else None))
    msg["To"] = email
    msg.set_content(
        "We received a request to reset your Moneybot password.\n\n"
        f"Reset it here: {reset_link}\n\n"
        "If you did not request this, you can safely ignore this email."
    )

    try:
        if smtp_use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=20) as smtp:
                if smtp_user and smtp_password:
                    smtp.login(smtp_user, smtp_password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as smtp:
                if smtp_use_tls:
                    smtp.starttls()
                if smtp_user and smtp_password:
                    smtp.login(smtp_user, smtp_password)
                smtp.send_message(msg)
        return True
    except Exception:
        logging.exception("Failed to send password reset email.")
        return False


def _decode_password_reset_token(token: str) -> int | None:
    max_age = int(current_app.config.get("PASSWORD_RESET_TOKEN_MAX_AGE_SECONDS") or 3600)
    try:
        payload = _password_reset_serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    user_id = payload.get("user_id") if isinstance(payload, dict) else None
    return int(user_id) if isinstance(user_id, int) else None

def _to_decimal(v: Any) -> Decimal | None:
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v))
    except Exception:  # noqa: BLE001
        return None


def _normalize_symbol(raw_symbol: str) -> str:
    raw = (raw_symbol or "").strip()
    if not raw:
        return ""

    parsed = urlsplit(raw)
    if parsed.query:
        query = parse_qs(parsed.query, keep_blank_values=True)
        for key, values in query.items():
            if key.lower() == "symbol" and values:
                raw = str(values[0] or "")
                break

    lowered = raw.lower()
    if "symbol=" in lowered:
        idx = lowered.rfind("symbol=")
        raw = raw[idx + len("symbol="):].split("&", 1)[0]

    raw = raw.split("/", 1)[0] if "?" not in raw and "/" in raw else raw
    cleaned = "".join(ch for ch in raw.upper() if ch.isalnum() or ch in {"^", "-", ".", "="})
    return cleaned[:15]




INACTIVITY_TIMEOUT = timedelta(minutes=15)
TRUSTED_DEVICE_TIMEOUT = timedelta(days=30)


@timed("authentication")
def _session_expired() -> bool:
    now = datetime.utcnow()
    last_seen = session.get("last_activity_at")
    if isinstance(last_seen, str):
        try:
            last_seen_dt = datetime.fromisoformat(last_seen)
        except ValueError:
            last_seen_dt = None
    else:
        last_seen_dt = None

    is_trusted_device = bool(session.get("trusted_device"))
    timeout = TRUSTED_DEVICE_TIMEOUT if is_trusted_device else INACTIVITY_TIMEOUT

    if last_seen_dt and now - last_seen_dt > timeout:
        return True

    session["last_activity_at"] = now.isoformat()
    session.permanent = True
    return False

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify({"error": "authentication required"}), 401
        if _session_expired():
            session.clear()
            return jsonify({"error": "authentication required"}), 401
        if session.get("requires_tab_session"):
            tab_session_id = session.get("tab_session_id")
            request_tab_session_id = (request.headers.get("X-Tab-Session-Id") or "").strip()
            if request_tab_session_id and (not tab_session_id or tab_session_id != request_tab_session_id):
                return jsonify({"error": "authentication required"}), 401
        return view(*args, **kwargs)

    return wrapped


@api_bp.before_app_request
def _request_context_setup():
    g.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())


_RATE: dict[Tuple[str, str], deque] = defaultdict(deque)
DEFAULT_RATE_LIMIT_WINDOW_SECONDS = 60
DEFAULT_RATE_LIMIT_MAX_REQUESTS = 120


@api_bp.before_request
def _basic_rate_limit():
    load_test_token = str(current_app.config.get("LOAD_TEST_RATE_LIMIT_TOKEN") or "").strip()
    if load_test_token and request.headers.get("X-Load-Test-Token") == load_test_token:
        return None

    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(","
    )[0].strip()
    key = (ip, request.endpoint or "")
    now = time.time()
    dq = _RATE[key]
    window_seconds = max(1, int(current_app.config.get("API_RATE_LIMIT_WINDOW_SECONDS") or DEFAULT_RATE_LIMIT_WINDOW_SECONDS))
    max_requests = max(1, int(current_app.config.get("API_RATE_LIMIT_MAX_REQUESTS") or DEFAULT_RATE_LIMIT_MAX_REQUESTS))
    while dq and now - dq[0] > window_seconds:
        dq.popleft()
    if len(dq) >= max_requests:
        return jsonify({"error": "rate limit exceeded", "request_id": g.request_id}), 429
    dq.append(now)


@api_bp.after_request
def _attach_request_id(response):
    response.headers["X-Request-ID"] = g.request_id
    return response


def _user_payload(user: User) -> Dict[str, Any]:
    name = (user.name or "").strip()
    parts = [part for part in name.replace("-", " ").split() if part]
    initials = "".join(part[0] for part in parts[:2]).upper() or "U"
    return {
        "id": user.id,
        "name": user.name,
        "username": user.username,
        "initials": initials,
        "email": user.email,
        "profile_image_url": user.profile_image_url,
        "created_at": user.created_at.isoformat(),
        "updated_at": user.updated_at.isoformat(),
    }


@timed("profile")
def _ensure_investor_profile(user_id: int) -> InvestorProfile:
    profile = InvestorProfile.query.filter_by(user_id=user_id).first()
    if profile is None:
        profile = InvestorProfile(user_id=user_id)
        db.session.add(profile)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            profile = InvestorProfile.query.filter_by(user_id=user_id).one()
    return profile


def _decision_context_for_user(user_id: int) -> UserDecisionContext:
    return UserDecisionContext.from_profile(_ensure_investor_profile(user_id))


@timed("suitability")
def _personalize_action(
    *,
    user_id: int | None,
    context: UserDecisionContext,
    endpoint: str,
    symbol: str,
    base_action: str,
    forecast_horizon: str,
    **policy_inputs: Any,
):
    runtime = current_app.extensions.get("personalization_runtime")
    if runtime is None:
        from .services.suitability_policy import PersonalizationRuntime
        runtime = PersonalizationRuntime(profile_enabled=False, policy_enabled=False, mode="off")
    return runtime.evaluate(
        user_id=user_id, context=context, endpoint=endpoint, symbol=symbol,
        base_action=base_action, forecast_horizon=forecast_horizon, **policy_inputs,
    )


def _live_quote_resolver() -> LiveQuoteResolver | None:
    state = current_app.extensions.get("market_stream_state")
    svc = current_app.extensions.get("market_data_service")
    if state is None or svc is None:
        return None
    return LiveQuoteResolver(state=state, rest_quote=lambda symbol: svc.get_quote(symbol))


def _live_quote_payload(symbol: str) -> dict[str, Any] | None:
    resolver = _live_quote_resolver()
    if resolver is None:
        return None
    return resolver.resolve(symbol).payload()


def _trusted_quote_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            return None
        return stamp.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def _valid_quote_price(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value) and value > 0
    except OverflowError:
        return False


def _quote_delivery_fingerprint(quote: dict[str, Any]) -> str:
    """One bounded signature per permitted symbol; age and receipt are not events."""
    serialized = json.dumps({
        key: quote.get(key)
        for key in (
            "price", "source", "source_mode", "is_stale", "is_degraded", "event_type",
            "market_session", "market_session_context", "price_source", "event_timestamp", "bid", "ask", "midpoint",
            "observed_source", "observed_source_mode", "observed_price", "observed_event_type",
        )
    } | {
        "unavailable": not _valid_quote_price(quote.get("price")),
        "quality_flags": sorted(set(str(flag) for flag in quote.get("quality_flags") or [])),
    }, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class _SSEQuoteDelivery:
    """Price ordering is private to one SSE connection, never a pricing cache.

    Equal-time changed prices have no trustworthy correction marker in the
    current contract. They remain last-known/stale until a newer observation.
    A current market-session boundary invalidates the comparison watermark,
    while preserving a numeric last-known value until a fresh replacement.
    """

    def __init__(self) -> None:
        self.previous: dict[str, dict[str, Any]] = {}
        self.contexts: dict[str, str] = {}
        self.fingerprints: dict[str, str] = {}

    @staticmethod
    def _retained(previous: dict[str, Any], incoming: dict[str, Any], reason: str, *, now: datetime) -> dict[str, Any]:
        outgoing = dict(incoming)
        prior_stamp = _trusted_quote_timestamp(previous.get("event_timestamp"))
        # Preserve incoming diagnostics separately from the displayed value's
        # provenance, including a null price that still changes its quality.
        outgoing.update({
            "observed_price": incoming.get("price") if _valid_quote_price(incoming.get("price")) else None,
            "observed_source": incoming.get("source"),
            "observed_source_mode": incoming.get("source_mode"),
            "observed_event_timestamp": incoming.get("event_timestamp"),
            "observed_event_type": incoming.get("event_type"),
            "observed_age_ms": incoming.get("age_ms"),
            "price": previous["price"],
            "event_timestamp": previous.get("event_timestamp"),
            "event_type": previous.get("event_type"),
            "age_ms": max(0, int((now - prior_stamp).total_seconds() * 1000)) if prior_stamp else None,
            "source": previous.get("source"),
            "source_mode": "last_known",
            "price_source": previous.get("price_source"),
            "bid": previous.get("bid"), "ask": previous.get("ask"),
            "midpoint": previous.get("midpoint"),
            "is_stale": True, "is_degraded": True,
            "quality_flags": list(dict.fromkeys([
                *(incoming.get("quality_flags") or []), "last_known_price", reason,
            ])),
        })
        return outgoing

    def apply(self, incoming: dict[str, Any], *, now: datetime, calendar: ExchangeCalendar) -> tuple[dict[str, Any], bool]:
        quote = dict(incoming)
        symbol = str(quote["symbol"])
        context = f"{now.astimezone(calendar.timezone).date().isoformat()}:{calendar.session_at(now)}"
        quote["market_session_context"] = context
        previous = self.previous.get(symbol)
        prior_context = self.contexts.get(symbol)
        boundary = previous is not None and prior_context != context
        stamp = _trusted_quote_timestamp(quote.get("event_timestamp"))
        valid = _valid_quote_price(quote.get("price"))
        trusted = stamp is not None and stamp <= now
        event_context = (
            f"{stamp.astimezone(calendar.timezone).date().isoformat()}:{calendar.session_at(stamp)}"
            if trusted else None
        )
        if not valid or not trusted:
            reason = "price_unavailable" if not valid else "untrusted_price_timestamp"
            if not valid:
                quote["price"] = None
            quote["is_stale"] = quote["is_degraded"] = True
            quote["quality_flags"] = list(dict.fromkeys([*(quote.get("quality_flags") or []), reason]))
            if previous is not None:
                quote = self._retained(previous, quote, reason, now=now)
            elif valid:
                quote["observed_event_timestamp"] = quote.get("event_timestamp")
                quote["event_timestamp"] = None
                quote["age_ms"] = None
                self.previous[symbol] = dict(quote)
                self.contexts[symbol] = context
            return quote, False
        if boundary:
            if quote.get("is_stale") or event_context != context:
                return self._retained(previous, quote, "session_ordering_reset", now=now), False
            # A fresh, timestamped observation in the new context may have a
            # split-adjusted price. Numeric direction is never an ordering rule.
            self.previous[symbol] = dict(quote)
            self.contexts[symbol] = context
            return quote, True
        prior_stamp = _trusted_quote_timestamp(previous.get("event_timestamp")) if previous else None
        if prior_stamp is not None and stamp < prior_stamp:
            return self._retained(previous, quote, "older_observation_retained", now=now), False
        if prior_stamp is not None and stamp == prior_stamp and quote["price"] != previous["price"]:
            return self._retained(previous, quote, "unresolved_equal_timestamp_correction", now=now), False
        market_change = previous is None or stamp != prior_stamp or quote["price"] != previous["price"]
        self.previous[symbol] = dict(quote)
        self.contexts[symbol] = context
        return quote, market_change

    def changed(self, quote: dict[str, Any]) -> bool:
        symbol = str(quote["symbol"])
        fingerprint = _quote_delivery_fingerprint(quote)
        if fingerprint == self.fingerprints.get(symbol):
            return False
        self.fingerprints[symbol] = fingerprint
        return True


def _verified_provider_stream_health(*, now: datetime, worker: dict[str, Any] | None = None) -> dict[str, Any]:
    """Verify only the existing timestamped worker health key, without INFO."""
    config = current_app.config.get("MASSIVE_STREAM_CONFIG")
    ttl = max(1, int(getattr(config, "health_ttl_seconds", 30)))
    health = _market_stream_health_payload() if worker is None else worker
    if not isinstance(health, dict):
        health = {}
    stamp = _trusted_quote_timestamp(health.get("updated_at"))
    age_ms = int((now - stamp).total_seconds() * 1000) if stamp is not None else None
    states = {"connected", "reconnecting", "disconnected", "authenticating", "stopped", "disabled"}
    verified = (
        health.get("schema_version") == STREAM_SCHEMA_VERSION
        and age_ms is not None and 0 <= age_ms < ttl * 1000
        and health.get("connection_state") in states
    )
    return {
        "schema_version": "provider-stream-health.v1", "provider": "massive",
        "connection_state": health["connection_state"] if verified else "unknown",
        "verified": verified, "observed_at_utc": stamp.isoformat() if stamp else None,
        "age_ms": age_ms, "ttl_seconds": ttl,
    }


def _observed_decision_price(quote, symbol):
    flags = quote.get("quality_flags") or []
    price = quote.get("price")
    if (quote.get("price_source") == "entry_price" or "entry_price_fallback" in flags
            or quote.get("symbol") and str(quote["symbol"]).upper() != symbol.upper()):
        return None
    return price if _valid_quote_price(price) else None


def _decision_quote_available(quote, symbol, metadata=None):
    """Legacy quotes can omit timestamps; reject explicit stale/substitute observations."""
    price = metadata["price"] if metadata is not None else _observed_decision_price(quote, symbol)
    if (price is None or quote.get("is_stale")
            or quote.get("live_data_available") is False):
        return False
    flags = quote.get("quality_flags") or []
    if any(f in flags for f in ("entry_price_fallback", "daily_close_not_realtime", "not_realtime", "stale")):
        return False
    if quote.get("event_timestamp") is not None:
        if metadata is not None:
            return not metadata["is_stale"]
        stamp = _trusted_quote_timestamp(quote["event_timestamp"])
        if stamp is None or quote_freshness(stamp, datetime.now(timezone.utc))[2]:
            return False
    return True


def _initial_live_quote_metadata(symbol: str, quote: dict[str, Any]) -> dict[str, Any]:
    """Reuse initial enrichment's existing quote; never fetch for a status label."""
    now = datetime.now(timezone.utc)
    stamp = _trusted_quote_timestamp(quote.get("event_timestamp"))
    age_ms, market_session, stale, flags = quote_freshness(stamp, now)
    price = _observed_decision_price(quote, symbol)
    quality_flags = list(dict.fromkeys([*(quote.get("quality_flags") or []), *flags]))
    if price is None:
        quality_flags.append("price_unavailable")
    stale = stale or price is None or bool(quote.get("is_stale")) or "daily_close_not_realtime" in quality_flags
    source = str(quote.get("source") or quote.get("quote_source") or "none")
    source_mode = str(quote.get("source_mode") or (quote.get("diagnostics") or {}).get("source_mode") or ("rest" if source != "none" else "fallback"))
    metadata = {
        "schema_version": "live-market.v1", "symbol": symbol, "price": price,
        "source": source, "source_mode": source_mode,
        "event_timestamp": stamp.isoformat() if stamp else None,
        "received_timestamp": quote.get("received_timestamp"), "age_ms": age_ms,
        "market_session": market_session, "is_stale": stale,
        "is_degraded": stale or bool(quote.get("is_degraded")),
        "price_source": quote.get("price_source"), "quality_flags": quality_flags,
    }
    return metadata


def _clear_stream_demand(source: str) -> None:
    state = current_app.extensions.get("market_stream_state")
    if state is not None and hasattr(state, "clear_demand"):
        try:
            state.clear_demand(source)
        except Exception:  # noqa: BLE001
            logging.exception("Unable to clear market-stream demand source=%s", source)


def _symbols_for_live_user(user_id: int) -> set[str]:
    portfolio = {
        str(symbol).upper()
        for (symbol,) in WatchlistItem.query.filter_by(user_id=user_id).with_entities(WatchlistItem.symbol).all()
        if symbol
    }
    prefs = NotificationTriggerPreference.query.filter_by(user_id=user_id).first()
    clearview = set(_parse_clearview_symbols(prefs.clearview_symbols_csv)) if prefs else set()
    return portfolio | clearview


@timed("stream_demand")
def _register_stream_demand(source: str, symbols) -> bool:
    config = current_app.config.get("MASSIVE_STREAM_CONFIG")
    ttl_seconds = int(getattr(config, "demand_ttl_seconds", 90))
    return register_demand_safely(current_app.extensions.get("market_stream_state"), source, symbols, ttl_seconds=ttl_seconds)


def _market_stream_health_payload() -> dict[str, Any]:
    state = current_app.extensions.get("market_stream_state")
    if state is None:
        return {}
    try:
        return state.get_health()
    except Exception:  # noqa: BLE001
        logging.exception("Unable to read market-stream health state")
        return {"connection_state": "redis_unavailable"}


@api_bp.get("/market-stream-health")
@login_required
def market_stream_health():
    worker = _market_stream_health_payload()
    worker_state = str(worker.get("connection_state") or "unknown")
    last_event = worker.get("last_event_at_utc") or worker.get("last_market_event_at_utc")
    diagnosis = (
        "no market event has arrived yet"
        if worker_state == "connected" and not last_event
        else "market stream health reported by the shadow worker"
    )
    config = current_app.config.get("MASSIVE_STREAM_CONFIG")
    return jsonify(
        {
            "data": {
                "shadow_mode": bool(getattr(config, "shadow_mode", True)),
                "worker_state": worker_state,
                "diagnosis": diagnosis,
                "worker": worker,
            },
            "request_id": g.request_id,
        }
    )


def _is_regular_market_hours(now_utc: datetime | None = None) -> bool:
    from zoneinfo import ZoneInfo
    now = (now_utc or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    return now.weekday() < 5 and (now.hour, now.minute) >= (9, 30) and (now.hour, now.minute) < (16, 0)


def _watchlist_item_payload(item: WatchlistItem) -> Dict[str, Any]:
    remaining = item.shares or Decimal("0")
    original = item.original_shares if item.original_shares is not None else remaining
    sold = original - remaining
    return {
        "id": item.id,
        "symbol": item.symbol,
        "company": item.company,
        "entry_price": float(item.buy_price) if item.buy_price is not None else None,
        "shares": float(remaining),
        "original_shares": float(original),
        "shares_sold": float(sold),
        "status": "CLOSED" if remaining == 0 else ("PARTIAL" if sold > 0 else "OPEN"),
        "remaining_cost_basis": float((item.buy_price or Decimal("0")) * remaining),
        "created_at": item.created_at.isoformat(),
    }




def _sold_trade_payload(item: SoldTrade) -> Dict[str, Any]:
    return {
        "id": item.id,
        "symbol": item.symbol,
        "source_lot_id": item.source_lot_id,
        "shares_sold": float(item.shares_sold),
        "sold_price": float(item.sold_price),
        "entry_price": float(item.entry_price),
        "realized_amount": float(item.realized_amount),
        "gross_proceeds": float(item.gross_proceeds if item.gross_proceeds is not None else item.sold_price * item.shares_sold),
        "assigned_cost_basis": float(item.assigned_cost_basis if item.assigned_cost_basis is not None else item.entry_price * item.shares_sold),
        "acquired_at": item.acquired_at.isoformat() if item.acquired_at else None,
        "sold_at": item.sold_at.isoformat(),
    }


def _fcm_token_payload(item: FcmDeviceToken) -> Dict[str, Any]:
    return {
        "id": item.id,
        "token": item.token,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def _notification_trigger_payload(item: NotificationTriggerPreference) -> Dict[str, Any]:
    return {
        "portfolio_sell_advice_change": bool(item.portfolio_sell_advice_change),
        "portfolio_buy_advice_change": bool(item.portfolio_buy_advice_change),
        "hot_momentum_score_crosses_8": bool(item.hot_momentum_score_crosses_8),
        "fresh_breakouts": bool(getattr(item, "fresh_breakouts", True)),
        "whale_top_investor_added": bool(item.whale_top_investor_added),
        "clearview_hold_off_to_buy": bool(item.clearview_hold_off_to_buy),
        "push_notifications_enabled": bool(item.push_notifications_enabled),
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


def _parse_clearview_symbols(raw: str | None) -> list[str]:
    values = [str(v or "").strip().upper() for v in str(raw or "").split(",")]
    return list(dict.fromkeys([v for v in values if v]))[:20]


def _ensure_notification_trigger_preferences(user_id: int) -> NotificationTriggerPreference:
    item = NotificationTriggerPreference.query.filter_by(user_id=user_id).first()
    if item is None:
        item = NotificationTriggerPreference(user_id=user_id)
        db.session.add(item)
        db.session.commit()
    return item




def _ensure_clearview_trigger_column() -> None:
    inspector = inspect(db.engine)
    try:
        columns = {col.get("name") for col in inspector.get_columns("notification_trigger_preferences")}
    except Exception:
        columns = set()
    statements: list[str] = []
    if "clearview_hold_off_to_buy" not in columns:
        statements.append(
            "ALTER TABLE notification_trigger_preferences ADD COLUMN clearview_hold_off_to_buy BOOLEAN NOT NULL DEFAULT TRUE"
        )
    if "fresh_breakouts" not in columns:
        statements.append(
            "ALTER TABLE notification_trigger_preferences ADD COLUMN fresh_breakouts BOOLEAN NOT NULL DEFAULT TRUE"
        )
    if "push_notifications_enabled" not in columns:
        statements.append(
            "ALTER TABLE notification_trigger_preferences ADD COLUMN push_notifications_enabled BOOLEAN NOT NULL DEFAULT FALSE"
        )
    if "clearview_symbols_csv" not in columns:
        statements.append(
            "ALTER TABLE notification_trigger_preferences ADD COLUMN clearview_symbols_csv TEXT NOT NULL DEFAULT ''"
        )
    if not statements:
        return
    try:
        for sql in statements:
            db.session.execute(text(sql))
        db.session.commit()
    except (OperationalError, ProgrammingError):
        db.session.rollback()

def _notification_trigger_state_path() -> str:
    return _runtime_data_path("notification_trigger_state.json")


def _load_notification_trigger_state() -> dict[str, Any]:
    path = Path(_notification_trigger_state_path())
    if not path.exists():
        return {"portfolio_advice": {}, "momentum_scores": {}, "breakout_symbols": [], "wells_snapshot": {}, "clearview_advice": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"portfolio_advice": {}, "momentum_scores": {}, "breakout_symbols": [], "wells_snapshot": {}, "clearview_advice": {}}
    if not isinstance(payload, dict):
        return {"portfolio_advice": {}, "momentum_scores": {}, "breakout_symbols": [], "wells_snapshot": {}, "clearview_advice": {}}
    return {
        "portfolio_advice": payload.get("portfolio_advice") if isinstance(payload.get("portfolio_advice"), dict) else {},
        "momentum_scores": payload.get("momentum_scores") if isinstance(payload.get("momentum_scores"), dict) else {},
        "breakout_symbols": payload.get("breakout_symbols") if isinstance(payload.get("breakout_symbols"), list) else [],
        "breakout_scores": payload.get("breakout_scores") if isinstance(payload.get("breakout_scores"), dict) else {},
        "wells_snapshot": payload.get("wells_snapshot") if isinstance(payload.get("wells_snapshot"), dict) else {},
        "clearview_advice": payload.get("clearview_advice") if isinstance(payload.get("clearview_advice"), dict) else {},
    }


def _recent_breakout_seed_scores(default_score: float = 8.0) -> dict[str, float]:
    state = _load_notification_trigger_state()
    saved_scores = state.get("breakout_scores") if isinstance(state.get("breakout_scores"), dict) else {}
    seeds: dict[str, float] = {}
    for symbol in state.get("breakout_symbols") or []:
        normalized_symbol = str(symbol or "").strip().upper()
        if not normalized_symbol:
            continue
        try:
            score = float(saved_scores.get(normalized_symbol, default_score))
        except (TypeError, ValueError):
            score = default_score
        seeds[normalized_symbol] = score
    return seeds


def _get_breakout_radar_items(svc: Any, seed_symbols: dict[str, float] | None = None) -> list[dict[str, Any]]:
    try:
        items = svc.get_breakout_radar(seed_symbols=seed_symbols or {})
    except TypeError:
        items = svc.get_breakout_radar()
    return [item for item in (items or []) if isinstance(item, dict)]


def _is_actionable_scanner_row(row: Any, *, require_breakout: bool = False) -> bool:
    """Defense in depth for dashboard and notification scanner consumers."""
    if not isinstance(row, dict):
        return False
    recommendation = str(row.get("recommendation") or "").strip().upper()
    try:
        price = float(row.get("price"))
    except (TypeError, ValueError):
        return False
    if recommendation not in {"BUY", "STRONG BUY"} or not 0.0 < price <= 100.0:
        return False
    if require_breakout:
        snapshot = row.get("intraday_breakout")
        return isinstance(snapshot, dict) and snapshot.get("status") == "ok" and snapshot.get("qualifies") is True
    return True


def _breakout_scores_from_rows(rows: list[dict[str, Any]]) -> dict[str, float]:
    scores: dict[str, float] = {}
    for row in rows:
        symbol = str(row.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        try:
            scores[symbol] = float(row.get("score") or 8.0)
        except (TypeError, ValueError):
            scores[symbol] = 8.0
    return scores


def _save_notification_trigger_state(state: dict[str, Any]) -> None:
    path = Path(_notification_trigger_state_path())
    try:
        path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    except OSError:
        logging.exception("Failed to save notification trigger state path=%s", path)


def _normalize_wells_snapshot(items: list[dict[str, Any]]) -> dict[str, list[str]]:
    snapshot: dict[str, list[str]] = {}
    for row in items:
        if not isinstance(row, dict):
            continue
        investor = str(row.get("investor") or "").strip()
        if not investor:
            continue
        stocks = row.get("stocks")
        out: list[str] = []
        if isinstance(stocks, list):
            for entry in stocks:
                if isinstance(entry, dict):
                    ticker = str(entry.get("ticker") or "").strip().upper()
                else:
                    ticker = str(entry or "").strip().upper()
                if ticker:
                    out.append(ticker)
        snapshot[investor] = sorted(set(out))
    return snapshot


def _firebase_admin_service_account_info() -> dict[str, str] | None:
    project_id = str(os.environ.get("FIREBASE_SERVICE_ACCOUNT_PROJECT_ID") or "").strip()
    client_email = str(os.environ.get("FIREBASE_SERVICE_ACCOUNT_CLIENT_EMAIL") or "").strip()
    private_key = str(os.environ.get("FIREBASE_SERVICE_ACCOUNT_PRIVATE_KEY") or "").strip()
    if not project_id or not client_email or not private_key:
        return None
    return {
        "type": "service_account",
        "project_id": project_id,
        "private_key": private_key.replace("\\n", "\n"),
        "client_email": client_email,
        "token_uri": "https://oauth2.googleapis.com/token",
    }


def _firebase_admin_app():
    cached = current_app.extensions.get("firebase_admin_app")
    if cached is not None:
        return cached

    import firebase_admin
    from firebase_admin import credentials

    app_name = "moneybot-firebase-admin"
    try:
        firebase_app = firebase_admin.get_app(app_name)
    except ValueError:
        info = _firebase_admin_service_account_info()
        if info:
            firebase_app = firebase_admin.initialize_app(credentials.Certificate(info), name=app_name)
        else:
            firebase_app = firebase_admin.initialize_app(name=app_name)

    current_app.extensions["firebase_admin_app"] = firebase_app
    return firebase_app


def _send_firebase_push_to_token(*, token: str, title: str, body: str, data: dict[str, str]) -> str:
    from firebase_admin import messaging

    firebase_app = _firebase_admin_app()
    message = messaging.Message(
        token=token,
        notification=messaging.Notification(title=title, body=body),
        data=data,
    )
    return messaging.send(message, app=firebase_app)


@timed("advice.alignment")
def _quick_decision(signal_data: Dict[str, Any], quote_data: Dict[str, Any]) -> Dict[str, Any]:
    action = (signal_data.get("action") or "HOLD").upper()
    technical = signal_data.get("technical") or {}
    sentiment = signal_data.get("sentiment") or {}

    rsi = technical.get("rsi")
    macd = technical.get("macd_histogram")
    sentiment_score = sentiment.get("score")
    sentiment_label = (sentiment.get("label") or "neutral").lower()

    strong_buy_signal = action == "STRONG BUY" or (
        isinstance(rsi, (int, float))
        and rsi <= 35
        and isinstance(sentiment_score, (int, float))
        and sentiment_score >= 0.7
    )
    buy_signal = action == "BUY" or (
        isinstance(rsi, (int, float))
        and rsi < 55
        and sentiment_label in {"positive", "bullish"}
        and (not isinstance(macd, (int, float)) or macd >= 0)
    )

    if strong_buy_signal:
        recommendation = "STRONG BUY"
    elif buy_signal:
        recommendation = "BUY"
    else:
        recommendation = "HOLD OFF FOR NOW"

    rationale = signal_data.get("reasons") or signal_data.get("rationale") or []
    short_reason = rationale[0] if rationale else "Derived from momentum and signal checks."
    return {
        "recommendation": recommendation,
        "rationale": short_reason,
        "current_price": quote_data.get("price"),
        "change_percent": quote_data.get("change_percent"),
        "quote_source": quote_data.get("quote_source"),
        "quote_diagnostics": quote_data.get("diagnostics"),
        "decision_source": "rule_based",
    }


def _safe_market_payload(label: str, symbol: str, fn, fallback):
    try:
        value = fn()
    except Exception:  # noqa: BLE001
        logging.exception("Quick Ask %s fetch failed for symbol=%s", label, symbol)
        return fallback
    return value if value is not None else fallback


def _quick_score_payload(signal_data: Dict[str, Any], decision: Dict[str, Any]) -> tuple[Any, Any, Any, str | None]:
    signal_score = signal_data.get("score")
    if signal_score is None:
        signal_score = signal_data.get("hybrid_score")
    probability_up = decision.get("probability_up")
    model_score = round(float(probability_up) * 10.0, 2) if isinstance(probability_up, (int, float)) else None
    if model_score is not None and str(decision.get("decision_source") or "") == "deterministic_model":
        return model_score, signal_score, model_score, "deterministic_model_probability"
    if signal_score is not None:
        return signal_score, signal_score, model_score, "signal_score"
    return model_score, signal_score, model_score, "probability_up" if model_score is not None else None


def _clearview_decision_for_symbol(
    *,
    svc: Any,
    deterministic_svc: Any,
    symbol: str,
) -> Dict[str, Any]:
    try:
        signal_data = svc.get_signal(symbol) or {}
    except Exception:  # noqa: BLE001
        signal_data = {}

    quote_data = signal_data.get("quote") if isinstance(signal_data.get("quote"), dict) else None
    if quote_data is None and hasattr(svc, "get_quote"):
        try:
            quote_data = svc.get_quote(symbol) or {}
        except Exception:  # noqa: BLE001
            quote_data = {}
    if quote_data is None:
        quote_data = {}

    decision = None
    if deterministic_svc is not None:
        try:
            decision = deterministic_svc.predict_quick_decision(
                signal_data=signal_data,
                quote_data=quote_data,
                symbol=symbol,
            )
        except Exception:  # noqa: BLE001
            decision = None
    if decision is None:
        decision = _quick_decision(signal_data, quote_data)

    score, signal_score, model_score, score_basis = _quick_score_payload(signal_data, decision)
    try:
        numeric_score = float(score)
    except (TypeError, ValueError):
        numeric_score = 0.0
    try:
        buy_threshold = float(decision.get("decision_threshold")) * 10.0
    except (TypeError, ValueError):
        buy_threshold = 6.0

    recommendation = str(decision.get("recommendation") or "HOLD OFF FOR NOW").upper()
    advice = "BUY" if recommendation in {"BUY", "STRONG BUY"} and numeric_score >= buy_threshold else "HOLD"
    return {
        "advice": advice,
        "recommendation": recommendation,
        "score": score,
        "signal_score": signal_score,
        "model_score": model_score,
        "score_basis": score_basis,
        "decision_threshold": decision.get("decision_threshold"),
    }


def _plain_english_recommendation(recommendation: str, reason: str) -> str:
    rec = (recommendation or "").strip().upper()
    if rec not in (*QUICK_ACTIONS, "HOLD OFF"):
        return UNAVAILABLE
    raw_reason = (reason or "Signals are mixed right now.").strip()

    reason_text = raw_reason
    normalized_replacements = [
        ("macd", "trend momentum"),
        ("rsi", "price pressure"),
        ("hist", "trend strength"),
        ("pts", "points"),
        ("bullish", "positive"),
        ("bearish", "negative"),
    ]
    lowered = reason_text.lower()
    for source, target in normalized_replacements:
        lowered = lowered.replace(source, target)
    reason_text = lowered

    if rec == "STRONG BUY":
        action = "This looks like a strong buying setup"
    elif rec == "BUY":
        action = "This looks reasonable to buy"
    elif rec == "SELL":
        action = "This looks like a good time to trim or sell"
    elif rec == "HOLD OFF FOR NOW":
        action = "It is better to wait instead of buying right now"
    else:
        action = "There is no clear edge right now, so holding is safer"

    return (
        f"{action}. Plain English: the system saw {reason_text}. "
        "This is guidance only, not financial advice."
    )


@api_bp.post("/auth/signup")
def signup():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    username = (data.get("username") or "").strip().lower()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    profile_image_url = (data.get("profile_image_url") or "").strip() or None
    tab_session_id = (data.get("tab_session_id") or "").strip()
    password_confirmation = data.get("password_confirmation")
    if not name or not username or not email or not password:
        return jsonify(
            {"error": "name, username, email, and password required", "request_id": g.request_id},
        ), 400
    if password_confirmation is not None and password != password_confirmation:
        return jsonify({"error": "passwords do not match", "request_id": g.request_id}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "email already exists", "request_id": g.request_id}), 409
    if User.query.filter_by(username=username).first():
        return jsonify({"error": "username already exists", "request_id": g.request_id}), 409

    user = User(
        name=name,
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        profile_image_url=profile_image_url,
    )
    db.session.add(user)
    db.session.commit()

    session["user_id"] = user.id
    session["tab_session_id"] = tab_session_id
    session["requires_tab_session"] = bool(tab_session_id)
    session["trusted_device"] = False
    session["last_activity_at"] = datetime.utcnow().isoformat()
    session.permanent = True
    return jsonify({"user": _user_payload(user), "request_id": g.request_id}), 201


@api_bp.post("/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    login_identifier = (data.get("email") or data.get("username") or "").strip().lower()
    password = data.get("password") or ""
    tab_session_id = (data.get("tab_session_id") or "").strip()
    trusted_device = bool(data.get("trusted_device"))

    user = User.query.filter(or_(User.email == login_identifier, User.username == login_identifier)).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"error": "invalid credentials", "request_id": g.request_id}), 401

    session["user_id"] = user.id
    session["tab_session_id"] = tab_session_id
    session["requires_tab_session"] = bool(tab_session_id)
    session["trusted_device"] = trusted_device
    session["last_activity_at"] = datetime.utcnow().isoformat()
    session.permanent = True
    return jsonify({"user": _user_payload(user), "request_id": g.request_id})




@api_bp.post("/auth/forgot-password")
def forgot_password():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "email required", "request_id": g.request_id}), 400

    user = User.query.filter_by(email=email).first()
    email_delivery_configured = _password_reset_email_configured()
    email_delivery_error = False

    if user:
        reset_link = _build_password_reset_link(user)
        email_sent = _send_reset_email(email, reset_link)
        email_delivery_error = email_delivery_configured and not email_sent

    # Avoid user-enumeration: always return the same response message.
    return jsonify({
        "ok": True,
        "message": "If an account exists for that email, password recovery instructions have been sent.",
        "email_delivery_configured": email_delivery_configured,
        "email_delivery_error": email_delivery_error,
        "request_id": g.request_id,
    })


@api_bp.post("/auth/reset-password")
def reset_password():
    data = request.get_json(silent=True) or {}
    token = (data.get("token") or "").strip()
    new_password = data.get("password") or ""

    if not token or not new_password:
        return jsonify({"error": "token and password required", "request_id": g.request_id}), 400

    user_id = _decode_password_reset_token(token)
    if user_id is None:
        return jsonify({"error": "invalid or expired token", "request_id": g.request_id}), 400

    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "invalid or expired token", "request_id": g.request_id}), 400

    user.password_hash = generate_password_hash(new_password)
    db.session.commit()

    return jsonify({"ok": True, "request_id": g.request_id})

@api_bp.post("/auth/logout")
def logout():
    session.clear()
    return jsonify({"ok": True, "request_id": g.request_id})


@api_bp.get("/me")
@login_required
def me():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return jsonify({"error": "user not found", "request_id": g.request_id}), 404
    return jsonify({"user": _user_payload(user), "request_id": g.request_id})


@api_bp.put("/me/profile")
@login_required
def update_profile():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return jsonify({"error": "user not found", "request_id": g.request_id}), 404

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    username = (data.get("username") or "").strip().lower()
    profile_image_url = (data.get("profile_image_url") or "").strip() or None
    if not name or not username:
        return jsonify({"error": "name and username required", "request_id": g.request_id}), 400

    existing = User.query.filter(User.username == username, User.id != user.id).first()
    if existing:
        return jsonify({"error": "username already exists", "request_id": g.request_id}), 409

    user.name = name
    user.username = username
    user.profile_image_url = profile_image_url
    db.session.commit()
    return jsonify({"user": _user_payload(user), "request_id": g.request_id})


@api_bp.get("/me/investor-profile")
@login_required
def get_investor_profile():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return jsonify({"error": "user not found", "request_id": g.request_id}), 404

    profile = _ensure_investor_profile(user.id)
    return jsonify({"profile": profile_payload(profile), "request_id": g.request_id})


@api_bp.put("/me/investor-profile")
@login_required
def update_investor_profile():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return jsonify({"error": "user not found", "request_id": g.request_id}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON object required", "request_id": g.request_id}), 400

    submitted_version = data.get("profile_version")
    if isinstance(submitted_version, bool) or not isinstance(submitted_version, int):
        return jsonify({
            "error": "profile_version must be an integer",
            "request_id": g.request_id,
        }), 400

    change_reason_raw = data.get("change_reason")
    if change_reason_raw is not None and not isinstance(change_reason_raw, str):
        return jsonify({
            "error": "change_reason must be a string or null",
            "request_id": g.request_id,
        }), 400
    change_reason = str(change_reason_raw or "").strip() or None
    if change_reason and len(change_reason) > 255:
        return jsonify({
            "error": "change_reason must be 255 characters or fewer",
            "request_id": g.request_id,
        }), 400

    try:
        updates = validate_profile_updates(data)
    except InvestorProfileValidationError as exc:
        return jsonify({
            "error": "invalid investor profile",
            "fields": exc.errors,
            "request_id": g.request_id,
        }), 400
    if not updates:
        return jsonify({
            "error": "at least one investor profile field is required",
            "request_id": g.request_id,
        }), 400

    profile = _ensure_investor_profile(user.id)
    if submitted_version != profile.profile_version:
        return jsonify({
            "error": "investor profile version conflict",
            "current_profile": profile_payload(profile),
            "request_id": g.request_id,
        }), 409

    previous_values = stored_profile_values(profile)
    for field, value in updates.items():
        setattr(profile, field, value)
    update_completion_timestamp(profile)
    new_values = stored_profile_values(profile)

    if new_values == previous_values:
        db.session.rollback()
        profile = InvestorProfile.query.filter_by(user_id=user.id).one()
        return jsonify({"profile": profile_payload(profile), "request_id": g.request_id})

    next_version = profile.profile_version + 1
    revision = InvestorProfileRevision(
        user_id=user.id,
        profile_version=next_version,
        previous_profile_json=serialized_profile_values(previous_values),
        new_profile_json=serialized_profile_values(new_values),
        change_reason=change_reason,
        source="settings",
    )
    db.session.add(revision)
    try:
        db.session.commit()
    except StaleDataError:
        db.session.rollback()
        current_profile = InvestorProfile.query.filter_by(user_id=user.id).one()
        return jsonify({
            "error": "investor profile version conflict",
            "current_profile": profile_payload(current_profile),
            "request_id": g.request_id,
        }), 409
    return jsonify({"profile": profile_payload(profile), "request_id": g.request_id})


def _prune_investor_profile_revisions(*, user_id: int) -> int:
    retention_days = max(1, int(current_app.config.get("INVESTOR_PROFILE_REVISION_RETENTION_DAYS") or 2555))
    cutoff = datetime.utcnow() - timedelta(days=retention_days)
    deleted = (
        InvestorProfileRevision.query
        .filter(
            InvestorProfileRevision.user_id == user_id,
            InvestorProfileRevision.created_at < cutoff,
        )
        .delete(synchronize_session=False)
    )
    if deleted:
        db.session.commit()
    return int(deleted or 0)


@api_bp.get("/me/investor-profile/revisions")
@login_required
def get_investor_profile_revisions():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return jsonify({"error": "user not found", "request_id": g.request_id}), 404

    pruned_count = _prune_investor_profile_revisions(user_id=user.id)
    revisions = (
        InvestorProfileRevision.query
        .filter_by(user_id=user.id)
        .order_by(InvestorProfileRevision.profile_version.desc())
        .limit(100)
        .all()
    )
    return jsonify({
        "items": [revision_payload(item) for item in revisions],
        "retention_days": max(1, int(current_app.config.get("INVESTOR_PROFILE_REVISION_RETENTION_DAYS") or 2555)),
        "pruned_count": pruned_count,
        "request_id": g.request_id,
    })


@api_bp.put("/me/security")
@login_required
def update_security():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return jsonify({"error": "user not found", "request_id": g.request_id}), 404

    data = request.get_json(silent=True) or {}
    new_email = (data.get("email") or "").strip().lower()
    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    confirm_password = data.get("confirm_new_password") or ""

    wants_email_change = bool(new_email) and new_email != user.email
    wants_password_change = bool(new_password or confirm_password)
    if not wants_email_change and not wants_password_change:
        return jsonify({"error": "no security changes provided", "request_id": g.request_id}), 400

    if not current_password or not check_password_hash(user.password_hash, current_password):
        return jsonify({"error": "current password is incorrect", "request_id": g.request_id}), 401

    if wants_email_change:
        existing = User.query.filter(User.email == new_email, User.id != user.id).first()
        if existing:
            return jsonify({"error": "email already exists", "request_id": g.request_id}), 409
        user.email = new_email

    if wants_password_change:
        if new_password != confirm_password:
            return jsonify({"error": "new passwords do not match", "request_id": g.request_id}), 400
        if not new_password:
            return jsonify({"error": "new password required", "request_id": g.request_id}), 400
        user.password_hash = generate_password_hash(new_password)

    db.session.commit()
    return jsonify({"ok": True, "user": _user_payload(user), "request_id": g.request_id})


@api_bp.get("/notifications/fcm-tokens")
@login_required
def list_fcm_tokens():
    items = (
        FcmDeviceToken.query.filter_by(user_id=session["user_id"])
        .order_by(FcmDeviceToken.updated_at.desc())
        .all()
    )
    return jsonify({"items": [_fcm_token_payload(item) for item in items], "request_id": g.request_id})


@api_bp.get("/notifications/triggers")
@login_required
def get_notification_triggers():
    _ensure_clearview_trigger_column()
    item = _ensure_notification_trigger_preferences(session["user_id"])
    return jsonify({"item": _notification_trigger_payload(item), "request_id": g.request_id})


@api_bp.put("/notifications/triggers")
@login_required
def update_notification_triggers():
    _ensure_clearview_trigger_column()
    data = request.get_json(silent=True) or {}
    updates: dict[str, bool] = {}
    allowed_fields = (
        "portfolio_sell_advice_change",
        "portfolio_buy_advice_change",
        "hot_momentum_score_crosses_8",
        "fresh_breakouts",
        "whale_top_investor_added",
        "clearview_hold_off_to_buy",
        "push_notifications_enabled",
    )
    for field in allowed_fields:
        if field in data:
            value = data.get(field)
            if not isinstance(value, bool):
                return jsonify({"error": f"{field} must be a boolean", "request_id": g.request_id}), 400
            updates[field] = value
    item = _ensure_notification_trigger_preferences(session["user_id"])
    if not updates:
        return jsonify({"item": _notification_trigger_payload(item), "request_id": g.request_id})

    for key, value in updates.items():
        setattr(item, key, value)
    db.session.commit()
    return jsonify({"item": _notification_trigger_payload(item), "request_id": g.request_id})


@api_bp.get("/clearview-symbols")
@login_required
def get_clearview_symbols():
    item = _ensure_notification_trigger_preferences(session["user_id"])
    symbols = _parse_clearview_symbols(item.clearview_symbols_csv)
    _register_stream_demand(f"clearview:{session['user_id']}", symbols)
    return jsonify({"symbols": symbols, "request_id": g.request_id})


@api_bp.put("/clearview-symbols")
@login_required
def update_clearview_symbols():
    data = request.get_json(silent=True) or {}
    symbols = data.get("symbols")
    if not isinstance(symbols, list):
        return jsonify({"error": "symbols must be an array", "request_id": g.request_id}), 400
    parsed = []
    for symbol in symbols:
        value = str(symbol or "").strip().upper()
        if value and value not in parsed:
            parsed.append(value)
    parsed = parsed[:20]
    item = _ensure_notification_trigger_preferences(session["user_id"])
    item.clearview_symbols_csv = ",".join(parsed)
    db.session.commit()
    _register_stream_demand(f"clearview:{session['user_id']}", parsed)
    return jsonify({"symbols": parsed, "request_id": g.request_id})


@api_bp.post("/notifications/fcm-token")
@login_required
def register_fcm_token():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    user_agent = str(data.get("user_agent") or request.headers.get("User-Agent") or "").strip()[:512] or None
    if len(token) < 20:
        return jsonify({"error": "valid token required", "request_id": g.request_id}), 400

    item = FcmDeviceToken.query.filter_by(token=token).first()
    if item is None:
        item = FcmDeviceToken(user_id=session["user_id"], token=token, user_agent=user_agent)
        db.session.add(item)
    else:
        item.user_id = session["user_id"]
        item.user_agent = user_agent
    db.session.commit()
    return jsonify({"item": _fcm_token_payload(item), "request_id": g.request_id}), 201


@api_bp.delete("/notifications/fcm-token")
@login_required
def unregister_fcm_token():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token") or "").strip()
    if not token:
        return jsonify({"error": "token required", "request_id": g.request_id}), 400
    item = FcmDeviceToken.query.filter_by(user_id=session["user_id"], token=token).first()
    if not item:
        return jsonify({"ok": True, "removed": False, "request_id": g.request_id})
    db.session.delete(item)
    db.session.commit()
    return jsonify({"ok": True, "removed": True, "request_id": g.request_id})


@api_bp.post("/notifications/test-push")
@login_required
def send_test_push_notification():
    user = db.session.get(User, session["user_id"])
    if not user:
        session.clear()
        return jsonify({"error": "user not found", "request_id": g.request_id}), 404

    tokens = (
        FcmDeviceToken.query.filter_by(user_id=user.id)
        .order_by(FcmDeviceToken.updated_at.desc())
        .all()
    )
    if not tokens:
        return jsonify({"error": "no fcm tokens registered", "request_id": g.request_id}), 400

    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title") or "Moneybot Labs Test").strip()[:120] or "Moneybot Labs Test"
    body = str(payload.get("body") or "Push notifications are connected.").strip()[:240] or "Push notifications are connected."
    data_in = payload.get("data")
    data = {str(k): str(v) for k, v in data_in.items()} if isinstance(data_in, dict) else {}
    data.setdefault("kind", "test_push")
    data.setdefault("request_id", str(g.request_id))

    sent = []
    failed = []
    for item in tokens:
        try:
            message_id = _send_firebase_push_to_token(
                token=item.token,
                title=title,
                body=body,
                data=data,
            )
            sent.append({"token": item.token, "message_id": message_id})
        except Exception as exc:  # noqa: BLE001
            logging.exception("Failed to send test push notification token_id=%s", item.id)
            failed.append({"token": item.token, "error": str(exc)})

    status = 200 if sent and not failed else (207 if sent else 502)
    return jsonify({
        "ok": bool(sent),
        "sent_count": len(sent),
        "failed_count": len(failed),
        "sent": sent,
        "failed": failed,
        "request_id": g.request_id,
    }), status


@api_bp.get("/user-watchlist")
@login_required
@timed("view.watchlist")
def user_watchlist():
    deferred = request.args.get("defer_ai") == "1"
    events = _watchlist_events(progressive=deferred)
    try:
        payload = next(events)
    finally:
        events.close()
    if deferred:
        for row in payload.get("enriched_items", []):
            if row.get("enrichment_state") == "pending":
                row["enrichment_state"] = "fallback"
    return timing_call("serialization", jsonify, payload)


def _portfolio_revision():
    """Private equality check of all lots/profile; never log/return its contents."""
    user_id = session["user_id"]
    lots = WatchlistItem.query.filter(WatchlistItem.user_id == user_id, WatchlistItem.shares > 0).order_by(WatchlistItem.id).all()
    profile = InvestorProfile.query.filter_by(user_id=user_id).one_or_none()
    return (
        tuple(tuple(getattr(lot, col.name) for col in WatchlistItem.__table__.columns) for lot in lots),
        tuple(getattr(profile, col.name) for col in InvestorProfile.__table__.columns) if profile else None,
    )


@api_bp.get("/user-watchlist/stream")
@login_required
def user_watchlist_stream():
    release = admit(session["user_id"])
    if release is None:
        return jsonify({"error": "Portfolio enrichment is busy. Please retry shortly."}), 429, {"Retry-After": "5"}

    @stream_with_context
    def generate():
        try:
            for event in _watchlist_events(progressive=True):
                yield timing_call("serialization", json.dumps, event, separators=(",", ":")) + "\n"
        except ObsoletePortfolio:
            yield '{"type":"expired"}\n'
        except Exception:
            # No exception text: it can contain holdings or provider payloads.
            yield '{"type":"failed"}\n'
        finally:
            try:
                db.session.rollback()
            finally:
                release()

    response = Response(generate(), mimetype="application/x-ndjson",
                        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    response.call_on_close(release)
    return response


def _watchlist_events(*, progressive=False):
    items = (
        WatchlistItem.query.filter(WatchlistItem.user_id == session["user_id"], WatchlistItem.shares > 0)
        .order_by(WatchlistItem.created_at.desc())
        .all()
    )
    base_items = [_watchlist_item_payload(i) for i in items]
    lot_revision = tuple(tuple(getattr(lot, col.name) for col in WatchlistItem.__table__.columns)
                         for lot in sorted(items, key=lambda lot: lot.id)) if progressive else None
    skip_market_data = str(request.args.get("skip_market_data") or "").strip().lower() in {"1", "true", "yes", "on"}
    if skip_market_data:
        yield {"items": base_items, "enriched_items": [], "request_id": g.request_id}
        return

    _register_stream_demand(f"portfolio:{session['user_id']}", {str(item.get("symbol") or "") for item in base_items})

    svc = current_app.extensions.get("market_data_service")
    ai_svc = current_app.extensions.get("ai_advisor_service")
    deterministic_svc = current_app.extensions.get("deterministic_quick_advisor")
    decision_logger = current_app.extensions.get("decision_logger")
    investor_profile = _ensure_investor_profile(session["user_id"])
    decision_context = _decision_context_for_user(session["user_id"])
    enriched_items: list[Dict[str, Any]] = []
    revision = (lot_revision, tuple(getattr(investor_profile, col.name) for col in InvestorProfile.__table__.columns)) if progressive else None
    view_id = uuid.uuid4().hex if progressive else None
    observation_indices = {item["id"]: index for index, item in enumerate(base_items)}
    advice_as_of = datetime.now(timezone.utc).isoformat()
    enrichment_started = None

    def check_current():
        # End the previous read transaction so changes made by other requests
        # are visible and no DB connection stays checked out during inference.
        db.session.rollback()
        current = _portfolio_revision()
        db.session.rollback()
        if current != revision or (enrichment_started is not None and time.monotonic() - enrichment_started > MAX_ENRICHMENT_SECONDS):
            raise ObsoletePortfolio()


    def _safe_market_call(fn, fallback):
        try:
            result = fn()
            return result if result is not None else fallback
        except Exception:  # noqa: BLE001
            return fallback

    def _portfolio_signal_from_quote(symbol: str, quote: dict[str, Any]) -> dict[str, Any]:
        change_percent = quote.get("change_percent")
        action = "HOLD"
        score = None
        reason = "Portfolio row generated from live quote data; deeper signal enrichment is deferred to Quick Ask."
        if type(change_percent) in (int, float) and math.isfinite(change_percent):
            score = round(max(0.0, min(10.0, 5.0 + (float(change_percent) / 2.0))), 2)
            if change_percent >= 5.0:
                action = "BUY"
                reason = "Live quote shows strong positive momentum today."
            elif change_percent <= -5.0:
                action = "SELL"
                reason = "Live quote shows elevated downside pressure today."
            else:
                reason = "Live quote shows mixed or moderate momentum today."
        return {
            "symbol": symbol,
            "action": action,
            "verdict": action,
            "hybrid_score": score,
            "score": score,
            "technical": {"rsi": None, "macd_histogram": None, "trend": "quote_only"},
            "rsi": None,
            "macd_hist": None,
            "volume_today": None,
            "volume_ratio": None,
            "sentiment": {"score": None, "label": "neutral", "headlines": []},
            "rationale": [reason],
            "reasons": [reason],
            "quote": quote,
            "quote_data_available": bool(quote.get("live_data_available")),
            "diagnostics": {"provider": "portfolio_quote_only", "error": None},
        }

    def _load_market_inputs(symbol: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        if svc is None:
            quote: dict[str, Any] = {}
            history_payload: dict[str, Any] = {}
        else:
            quote = _safe_market_call(lambda: svc.get_quote(symbol), {})
            if hasattr(svc, "get_price_history_data"):
                history_payload = _safe_market_call(lambda: svc.get_price_history_data(symbol, days=30), {})
            else:
                history_values = _safe_market_call(lambda: svc.get_price_history(symbol, days=30), [])
                history_payload = {"closes": history_values if isinstance(history_values, list) else [], "bars": []}
        if not isinstance(history_payload, dict):
            history_payload = {}
        return _portfolio_signal_from_quote(symbol, quote), quote, history_payload

    market_inputs_by_id: dict[int, tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = {}
    position_values_by_id: dict[int, float] = {}
    sector_by_id: dict[int, str | None] = {}
    sector_market_values: dict[str, float] = defaultdict(float)
    portfolio_market_value = 0.0
    for item in base_items:
        market_inputs = _load_market_inputs(item["symbol"])
        market_inputs_by_id[item["id"]] = market_inputs
        quote = market_inputs[1]
        price = quote.get("price")
        if not isinstance(price, (int, float)):
            price = item.get("entry_price")
        shares = item.get("shares")
        shares_value = float(shares) if isinstance(shares, (int, float)) and shares > 0 else 1.0
        position_value = max(0.0, float(price) * shares_value) if isinstance(price, (int, float)) else 0.0
        position_values_by_id[item["id"]] = position_value
        portfolio_market_value += position_value
        sector = None
        if svc is not None and hasattr(svc, "get_sector"):
            sector_value = _safe_market_call(lambda: svc.get_sector(item["symbol"]), None)
            if isinstance(sector_value, str) and sector_value.strip() and sector_value.lower() != "unknown":
                sector = sector_value.strip()
                sector_market_values[sector.lower()] += position_value
        sector_by_id[item["id"]] = sector

    mark("market_inputs_complete")

    def build_row(item, *, run_ai=True, cached_deterministic=None, initial=True):
        signal, quote, history_payload = market_inputs_by_id[item["id"]]
        history30 = list(history_payload.get("closes") or [])
        history30_bars = list(history_payload.get("bars") or [])

        sentiment_label = str((signal.get("sentiment") or {}).get("label") or "neutral").lower()
        if sentiment_label in {"positive", "bullish"}:
            sentiment = "Bullish"
        elif sentiment_label in {"negative", "bearish"}:
            sentiment = "Bearish"
        else:
            sentiment = "Neutral"

        metadata = _initial_live_quote_metadata(item["symbol"], quote)
        current_price = metadata["price"]
        evidence_available = _decision_quote_available(quote, item["symbol"], metadata)

        entry_price = item.get("entry_price")
        shares = item.get("shares")
        shares_value = float(shares) if isinstance(shares, (int, float)) and shares > 0 else 1.0
        performance_percent = None
        performance_amount = None
        if isinstance(current_price, (int, float)) and isinstance(entry_price, (int, float)) and entry_price > 0:
            performance_percent = ((current_price - entry_price) / entry_price) * 100
            performance_amount = (current_price - entry_price) * shares_value

        today_change_percent = quote.get("change_percent")
        today_change_amount = None
        if isinstance(current_price, (int, float)) and isinstance(today_change_percent, (int, float)):
            denominator = 1 + (today_change_percent / 100)
            if denominator != 0:
                previous_close = current_price / denominator
                today_change_amount = (current_price - previous_close) * shares_value

        rsi = (signal.get("technical") or {}).get("rsi")
        sentiment_score = (signal.get("sentiment") or {}).get("score")
        advice = "HOLD"
        if isinstance(rsi, (int, float)) and rsi < 30:
            advice = "BUY"
        elif isinstance(sentiment_score, (int, float)) and sentiment_score > 0.7:
            advice = "BUY"
        elif isinstance(rsi, (int, float)) and rsi > 70:
            advice = "SELL"
        elif isinstance(sentiment_score, (int, float)) and sentiment_score < -0.5:
            advice = "SELL"

        reasons = signal.get("reasons")
        rationale = signal.get("rationale")
        advice_reason = "Rule-based recommendation from technical momentum and sentiment checks."
        if isinstance(reasons, list) and reasons:
            advice_reason = str(reasons[0])
        elif isinstance(rationale, list) and rationale:
            advice_reason = str(rationale[0])
        elif isinstance(rationale, str) and rationale.strip():
            advice_reason = rationale.strip()

        deterministic_portfolio = cached_deterministic
        deterministic_locked = False
        if initial and evidence_available and deterministic_svc is not None:
            try:
                deterministic_portfolio = timing_call("advice.deterministic", deterministic_svc.predict_portfolio_position,
                    symbol=item["symbol"],
                    entry_price=entry_price if isinstance(entry_price, (int, float)) else None,
                    current_price=current_price if isinstance(current_price, (int, float)) else None,
                    shares=shares_value,
                    signal_data=signal,
                    quote_data=quote,
                )
                deterministic_advice = str((deterministic_portfolio or {}).get("advice") or "").upper()
                if deterministic_advice in {"BUY", "HOLD", "SELL"}:
                    advice = deterministic_advice
                    deterministic_locked = True
                    # A reason belongs to the decision that supplied the action.
                    deterministic_reason = str((deterministic_portfolio or {}).get("advice_reason") or "").strip()
                    advice_reason = deterministic_reason or f"{advice}: Selected by the existing deterministic portfolio rules."
            except Exception:  # noqa: BLE001
                deterministic_portfolio = None

        if not initial:
            deterministic_advice = str((deterministic_portfolio or {}).get("advice") or "").upper()
            if deterministic_advice in {"BUY", "HOLD", "SELL"}:
                advice = deterministic_advice
                deterministic_locked = True
                advice_reason = str((deterministic_portfolio or {}).get("advice_reason") or "").strip() or f"{advice}: Selected by the existing deterministic portfolio rules."

        if not deterministic_locked:
            deterministic_portfolio = None
            if evidence_available:
                rule_action, rule_reason = portfolio_rule(entry_price, current_price, signal.get("score"))
                if rule_action:
                    advice, advice_reason = rule_action, rule_reason
                elif rsi is None and sentiment_score is None:
                    advice, advice_reason = None, UNAVAILABLE
            else:
                advice, advice_reason = None, UNAVAILABLE

        quick_alignment_recommendation = None
        quick_alignment_source = "rule_based_quick_scale"
        try:
            quick_alignment_payload = _quick_decision(signal, quote) if evidence_available and advice else {}
            quick_alignment_recommendation = str(
                (quick_alignment_payload or {}).get("recommendation") or "",
            ).upper() or None
        except Exception:  # noqa: BLE001
            quick_alignment_recommendation = None

        if quick_alignment_recommendation in {"BUY", "STRONG BUY"} and advice == "SELL":
            advice = "HOLD"
            advice_reason = (
                "HOLD. Consistency adjustment: Quick Ask currently reads "
                f"{quick_alignment_recommendation}, so SELL was softened to HOLD."
            )
        elif quick_alignment_recommendation == "HOLD OFF FOR NOW" and advice == "BUY":
            advice = "HOLD"
            advice_reason = (
                "HOLD. Consistency adjustment: Quick Ask currently reads HOLD OFF FOR NOW, "
                "so BUY was softened to HOLD."
            )

        base_advice = advice
        position_value = position_values_by_id.get(item["id"], 0.0)
        position_weight_percent = (position_value / portfolio_market_value * 100.0) if portfolio_market_value > 0 else None
        sector = sector_by_id.get(item["id"])
        sector_value = sector_market_values.get(str(sector or "").lower(), 0.0)
        sector_weight_percent = (sector_value / portfolio_market_value * 100.0) if sector and portfolio_market_value > 0 else None
        suitability = None
        if advice is not None:
            personalized_decision = _personalize_action(
                user_id=session["user_id"],
                context=decision_context,
                endpoint="user_watchlist",
                symbol=item["symbol"],
                base_action=base_advice,
                forecast_horizon="portfolio_position",
                current_price=current_price if isinstance(current_price, (int, float)) else None,
                probability_up=(deterministic_portfolio or {}).get("probability_up"),
                confidence=(deterministic_portfolio or {}).get("confidence"),
                position_weight_percent=position_weight_percent,
                sector=sector,
                sector_weight_percent=sector_weight_percent,
            )
            suitability = personalized_decision.payload()
            advice = personalized_decision.action
            if suitability["changed"]:
                policy_messages = " ".join(rule["message"] for rule in suitability["applied_rules"])
                # The final policy outcome supersedes the earlier action's reason.
                advice_reason = f"{advice}. Profile adjustment: {policy_messages}"

        decision_source = "rule_based" if advice else "unavailable"
        if deterministic_locked:
            decision_source = deterministic_portfolio.get("decision_source") or "deterministic_model"
        ai_portfolio = None
        if run_ai and ai_svc is not None:
            reply = None
            if advice:
                try:
                    reply = ai_svc.enhance_portfolio_position(
                        symbol=item["symbol"], entry_price=entry_price, current_price=current_price,
                        shares=shares_value, signal_data=signal, authoritative_action=advice)
                except Exception:
                    logging.warning("Portfolio commentary unavailable")
            if not isinstance(reply, dict):
                reply = {}
            # Expose only fields bound to the final action, even for older extensions.
            body = {k: (reply or {}).get(k) for k in ("advice", "advice_reason", "risk_notes", "next_checks")}
            enhanced = (reply.get("mode") == "ai_enhanced" and valid_commentary(body, advice, True)
                        and _decision_quote_available(quote, item["symbol"]))
            ai_portfolio = {
                "mode": "ai_enhanced" if enhanced else decision_source,
                "decision_source": decision_source,
                "commentary_status": "validated" if enhanced else "unavailable",
                "advice": advice, "advice_reason": advice_reason,
                "provider": reply.get("provider", "none") if enhanced else "none",
                "model": reply.get("model", "none") if enhanced else "none",
                **({"reason": reply["reason"]} if isinstance(reply.get("reason"), str) and reply["reason"] in AI_FAILURE_REASONS else {}),
                "risk_notes": body["risk_notes"] if enhanced else [],
                "next_checks": body["next_checks"] if enhanced else [],
            }
        if progressive and not initial:
            check_current()

        row = {
                **item,
                "score": signal.get("score") if signal.get("score") is not None else signal.get("hybrid_score"),
                "sentiment": sentiment,
                "current_price": current_price,
                "live_market": metadata,
                "today_change_percent": round(today_change_percent, 2) if isinstance(today_change_percent, (int, float)) else None,
                "today_change_amount": round(today_change_amount, 2) if today_change_amount is not None else None,
                "performance_percent": round(performance_percent, 2) if performance_percent is not None else None,
                "performance_amount": round(performance_amount, 2) if performance_amount is not None else None,
                "decision_source": decision_source,
                "base_advice": base_advice,
                "advice": advice,
                "advice_reason": advice_reason,
                "suitability": suitability,
                "profile_version": decision_context.profile_version,
                "profile_complete": decision_context.profile_complete,
                "position_weight_percent": round(position_weight_percent, 2) if position_weight_percent is not None else None,
                "sector": sector,
                "sector_weight_percent": round(sector_weight_percent, 2) if sector_weight_percent is not None else None,
                "weight_basis": "invested_positions_only_cash_excluded",
                "deterministic_portfolio": deterministic_portfolio,
                "ai_portfolio": ai_portfolio,
                "history30": history30,
                "history30_bars": history30_bars,
                "history30_source": history_payload.get("source"),
                "quote_source": quote.get("quote_source"),
                "quote_diagnostics": quote.get("diagnostics"),
                "quick_alignment_recommendation": quick_alignment_recommendation,
                "quick_alignment_source": quick_alignment_source,
            }
        if progressive:
            row.update(enrichment_state=("unavailable" if advice is None else "pending" if not run_ai else
                       "completed" if (ai_portfolio or {}).get("mode") == "ai_enhanced" else "fallback"),
                       advice_as_of=advice_as_of, portfolio_view_id=view_id)
        # Progressive commentary updates the same observation; Day 8 consumes actions.
        if initial and decision_logger is not None and advice is not None:
            watchlist_source = decision_source
            decision_logger.log(
                endpoint="user_watchlist",
                symbol=item.get("symbol"),
                decision_source=watchlist_source,
                forecast=(deterministic_portfolio or {}).get("forecast"),
                payload={
                    **({"portfolio_view_id": view_id, "portfolio_observation_index": observation_indices[item["id"]],
                        "advice_phase": "initial" if initial else "enriched"} if progressive else {}),
                    "ai_narrative_mode": (ai_portfolio or {}).get("mode"),
                    "base_advice": base_advice,
                    "advice": advice,
                    "model_version": (deterministic_portfolio or {}).get("model_version"),
                    "probability_up": (deterministic_portfolio or {}).get("probability_up"),
                    "forecast_horizon": (deterministic_portfolio or {}).get("forecast_horizon"),
                    "confidence": (deterministic_portfolio or {}).get("confidence"),
                    "profile_version": decision_context.profile_version,
                    "profile_complete": decision_context.profile_complete,
                    "suitability_changed": suitability["changed"],
                    "suitability_rules": [rule["code"] for rule in suitability["applied_rules"]],
                },
                snapshot=build_decision_snapshot(
                    symbol=str(item.get("symbol") or ""),
                    endpoint="user_watchlist",
                    decision_source=str(watchlist_source),
                    recommendation=str(advice),
                    probability_up=(deterministic_portfolio or {}).get("probability_up"),
                    model_version=(deterministic_portfolio or {}).get("model_version"),
                    forecast_horizon=(deterministic_portfolio or {}).get("forecast_horizon"),
                    quote=quote,
                    market_data={
                        "quote_source": quote.get("source") or quote.get("quote_source"),
                        "quote_source_mode": quote.get("source_mode") or (quote.get("diagnostics") or {}).get("source_mode"),
                        "quote_schema_version": quote.get("schema_version") or (quote.get("diagnostics") or {}).get("schema_version"),
                        "quote_is_stale": quote.get("is_stale"),
                    },
                    features=signal.get("features") if isinstance(signal.get("features"), dict) else {},
                    signals=signal,
                    explanation={"rationale": advice_reason},
                    personalization={
                        "profile_version": decision_context.profile_version,
                        "profile_complete": decision_context.profile_complete,
                        "decision": suitability,
                    },
                ),
                experiment=_experiment_metadata(cohort_id="treatment" if str(watchlist_source) == "deterministic_model" else "control"),
            )

        return row

    pending = progressive and bool(getattr(ai_svc, "enabled", False)) and getattr(ai_svc, "portfolio_enabled", True)
    if progressive:
        check_current()
    for item in base_items:
        enriched_items.append(build_row(item, run_ai=not pending))
    snapshot = {"items": base_items, "enriched_items": enriched_items, "request_id": g.request_id}
    if not progressive:
        mark("advice_complete")
        yield snapshot
        return
    check_current()
    enrichment_started = time.monotonic()
    mark("initial_portfolio_ready")
    yield {"type": "snapshot", "view_id": view_id, **snapshot}
    if pending:
        for item, initial_row in zip(base_items, enriched_items):
            if initial_row["advice"] is None:
                continue
            try:
                check_current()
                row = build_row(item, initial=False, cached_deterministic=initial_row["deterministic_portfolio"])
            except ObsoletePortfolio:
                yield {"type": "expired", "view_id": view_id}
                return
            db.session.rollback()
            # Only advice may update after first paint. Never overwrite a newer
            # live quote, quantities, prices, charts or valuation with this snapshot.
            fields = ("id", "symbol", "advice", "decision_source", "base_advice", "advice_reason", "suitability",
                      "profile_version", "profile_complete", "ai_portfolio", "enrichment_state",
                      "advice_as_of", "portfolio_view_id")
            yield {"type": "advice", "view_id": view_id, "item": {key: row[key] for key in fields}}
    mark("advice_complete")
    yield {"type": "complete", "view_id": view_id}


@api_bp.post("/user-watchlist")
@login_required
def add_watchlist_item():
    data = request.get_json(silent=True) or {}
    symbol = _normalize_symbol(data.get("symbol") or "")
    company = (data.get("company") or "").strip() or None
    buy_price = _to_decimal(data.get("buy_price"))
    shares = _to_decimal(data.get("shares"))

    if not symbol:
        return jsonify({"error": "symbol required", "request_id": g.request_id}), 400
    if buy_price is not None and buy_price <= 0:
        return jsonify({"error": "buy_price must be > 0", "request_id": g.request_id}), 400
    if shares is not None and shares <= 0:
        return jsonify({"error": "shares must be > 0", "request_id": g.request_id}), 400

    item = WatchlistItem(
        user_id=session["user_id"], symbol=symbol, company=company, buy_price=buy_price,
        shares=shares, original_shares=shares,
    )
    if data.get("acquired_date"):
        try:
            item.created_at = datetime.strptime(str(data["acquired_date"]), "%Y-%m-%d")
        except ValueError:
            return jsonify({"error": "acquired_date must be YYYY-MM-DD", "request_id": g.request_id}), 400
    db.session.add(item)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        logging.exception("Unable to create portfolio acquisition lot")
        return jsonify({
            "error": "Unable to save this purchase lot. Please retry; if it continues, contact support.",
            "request_id": g.request_id,
        }), 409
    return jsonify({"item": _watchlist_item_payload(item), "request_id": g.request_id}), 201


@api_bp.patch("/user-watchlist/<int:item_id>")
@login_required
def update_watchlist_item(item_id: int):
    data = request.get_json(silent=True) or {}
    item = (WatchlistItem.query.filter_by(id=item_id, user_id=session["user_id"])
            .with_for_update().first())
    if not item:
        return jsonify({"error": "item not found", "request_id": g.request_id}), 404

    if "buy_price" in data:
        buy_price = _to_decimal(data.get("buy_price"))
        if buy_price is not None and buy_price <= 0:
            return jsonify({"error": "buy_price must be > 0", "request_id": g.request_id}), 400
        item.buy_price = buy_price

    if "shares" in data:
        shares = _to_decimal(data.get("shares"))
        if shares is not None and shares <= 0:
            return jsonify({"error": "shares must be > 0", "request_id": g.request_id}), 400
        item.shares = shares
        sold_quantity = sum((sale.shares_sold for sale in item.sales), Decimal("0"))
        item.original_shares = (shares or Decimal("0")) + sold_quantity

    if "company" in data:
        item.company = (data.get("company") or "").strip() or None

    if "acquired_date" in data:
        acquired_date = (data.get("acquired_date") or "").strip()
        if acquired_date:
            try:
                parsed = datetime.strptime(acquired_date, "%Y-%m-%d")
                item.created_at = parsed.replace(hour=0, minute=0, second=0, microsecond=0)
            except ValueError:
                return jsonify({"error": "acquired_date must be YYYY-MM-DD", "request_id": g.request_id}), 400

    db.session.commit()
    return jsonify({"item": _watchlist_item_payload(item), "request_id": g.request_id})


@api_bp.delete("/user-watchlist/<int:item_id>")
@login_required
def delete_watchlist_item(item_id: int):
    item = WatchlistItem.query.filter_by(id=item_id, user_id=session["user_id"]).first()
    if not item:
        return jsonify({"error": "item not found", "request_id": g.request_id}), 404
    if item.sales:
        return jsonify({"error": "lots with sale history cannot be deleted", "request_id": g.request_id}), 409
    db.session.delete(item)
    db.session.commit()
    return jsonify({"ok": True, "request_id": g.request_id})


@api_bp.post("/user-watchlist/<int:item_id>/sell")
@login_required
def sell_watchlist_item(item_id: int):
    data = request.get_json(silent=True) or {}
    item = (WatchlistItem.query.filter_by(id=item_id, user_id=session["user_id"])
            .with_for_update().first())
    if not item:
        return jsonify({"error": "item not found", "request_id": g.request_id}), 404

    sold_price = _to_decimal(data.get("sold_price"))
    shares_sold = _to_decimal(data.get("shares_sold"))

    if sold_price is None or sold_price <= 0:
        return jsonify({"error": "sold_price must be > 0", "request_id": g.request_id}), 400
    if shares_sold is None or shares_sold <= 0:
        return jsonify({"error": "shares_sold must be > 0", "request_id": g.request_id}), 400
    if item.buy_price is None:
        return jsonify({"error": "entry price is required to calculate gains/losses", "request_id": g.request_id}), 400
    if item.shares is None or item.shares <= 0:
        return jsonify({"error": "shares are required to record a sale", "request_id": g.request_id}), 400
    if shares_sold > item.shares:
        return jsonify({"error": "shares_sold cannot exceed current shares", "request_id": g.request_id}), 400

    sold_at = datetime.utcnow()
    raw_sold_at = data.get("sold_at") or data.get("sale_date")
    if raw_sold_at:
        try:
            sold_at = datetime.fromisoformat(str(raw_sold_at).replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return jsonify({"error": "sold_at must be an ISO-8601 date/time", "request_id": g.request_id}), 400
    if sold_at.date() < item.created_at.date():
        return jsonify({"error": "sold_at cannot precede the lot acquisition date", "request_id": g.request_id}), 400

    cost_basis = item.buy_price * shares_sold
    proceeds = sold_price * shares_sold
    realized_amount = proceeds - cost_basis
    sold_trade = SoldTrade(
        user_id=session["user_id"],
        source_lot_id=item.id,
        symbol=item.symbol,
        shares_sold=shares_sold,
        sold_price=sold_price,
        entry_price=item.buy_price,
        realized_amount=realized_amount,
        gross_proceeds=proceeds,
        assigned_cost_basis=cost_basis,
        acquired_at=item.created_at,
        sold_at=sold_at,
    )
    db.session.add(sold_trade)

    remaining_shares = item.shares - shares_sold
    item.shares = remaining_shares
    remaining_item = _watchlist_item_payload(item) if remaining_shares > 0 else None

    db.session.commit()
    return jsonify(
        {
            "sold_trade": _sold_trade_payload(sold_trade),
            "remaining_item": remaining_item,
            "removed": remaining_item is None,
            "request_id": g.request_id,
        }
    )


@api_bp.post("/user-watchlist/<int:item_id>/buy")
@login_required
def buy_watchlist_item(item_id: int):
    data = request.get_json(silent=True) or {}
    item = WatchlistItem.query.filter_by(id=item_id, user_id=session["user_id"]).first()
    if not item:
        return jsonify({"error": "item not found", "request_id": g.request_id}), 404

    bought_price = _to_decimal(data.get("bought_price"))
    shares_bought = _to_decimal(data.get("shares_bought"))

    if bought_price is None or bought_price <= 0:
        return jsonify({"error": "bought_price must be > 0", "request_id": g.request_id}), 400
    if shares_bought is None or shares_bought <= 0:
        return jsonify({"error": "shares_bought must be > 0", "request_id": g.request_id}), 400

    # A purchase is a new acquisition lot; averaging would destroy the user's
    # ability to select the shares and basis used by a later sale.
    new_lot = WatchlistItem(user_id=session["user_id"], symbol=item.symbol, company=item.company,
                            buy_price=bought_price, shares=shares_bought, original_shares=shares_bought)
    db.session.add(new_lot)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        logging.exception("Unable to create additional portfolio acquisition lot")
        return jsonify({
            "error": "Unable to save this purchase lot. Please retry; if it continues, contact support.",
            "request_id": g.request_id,
        }), 409

    return jsonify(
        {
            "item": _watchlist_item_payload(new_lot),
            "added": {
                "shares_bought": float(shares_bought),
                "bought_price": float(bought_price),
                "new_entry_price": float(bought_price),
            },
            "request_id": g.request_id,
        }
    )


@api_bp.get("/sold-trades")
@login_required
def sold_trades():
    items = (
        SoldTrade.query.filter_by(user_id=session["user_id"])
        .order_by(SoldTrade.sold_at.desc())
        .all()
    )
    payload = [_sold_trade_payload(i) for i in items]
    total_realized = sum((i.realized_amount for i in items), Decimal("0"))
    by_ticker: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for item in items:
        by_ticker[item.symbol] += item.realized_amount
    return jsonify({"items": payload, "total_realized": float(total_realized),
                    "realized_by_ticker": {symbol: float(value) for symbol, value in by_ticker.items()},
                    "request_id": g.request_id})


@api_bp.get("/portfolio-lots")
@login_required
def portfolio_lots():
    """Return every acquisition lot, including lots with no shares remaining."""
    items = (WatchlistItem.query.filter_by(user_id=session["user_id"])
             .order_by(WatchlistItem.created_at.desc()).all())
    return jsonify({"items": [_watchlist_item_payload(item) for item in items], "request_id": g.request_id})


@api_bp.patch("/sold-trades/<int:trade_id>")
@login_required
def update_sold_trade(trade_id: int):
    data = request.get_json(silent=True) or {}
    sold_trade = SoldTrade.query.filter_by(id=trade_id, user_id=session["user_id"]).first()
    if not sold_trade:
        return jsonify({"error": "sold trade not found", "request_id": g.request_id}), 404

    sold_price = _to_decimal(data.get("sold_price"))
    shares_sold = _to_decimal(data.get("shares_sold"))

    if sold_price is None or sold_price <= 0:
        return jsonify({"error": "sold_price must be > 0", "request_id": g.request_id}), 400
    if shares_sold is None or shares_sold <= 0:
        return jsonify({"error": "shares_sold must be > 0", "request_id": g.request_id}), 400

    shares_delta = sold_trade.shares_sold - shares_sold
    portfolio_item = WatchlistItem.query.filter_by(
        id=sold_trade.source_lot_id, user_id=session["user_id"],
    ).first() if sold_trade.source_lot_id else None
    portfolio_adjustment_skipped = False
    portfolio_adjustment_note = None

    if shares_delta != 0:
        if portfolio_item:
            current_shares = portfolio_item.shares or Decimal("0")
            corrected_shares = current_shares + shares_delta
            if corrected_shares < 0:
                portfolio_adjustment_skipped = True
                portfolio_adjustment_note = "Portfolio shares were left unchanged because they appear to have already been corrected."
            else:
                original = portfolio_item.original_shares or portfolio_item.shares or Decimal("0")
                other_sold = sum((trade.shares_sold for trade in portfolio_item.sales if trade.id != sold_trade.id), Decimal("0"))
                if shares_sold + other_sold > original:
                    return jsonify({"error": "shares_sold cannot exceed lot quantity", "request_id": g.request_id}), 400
                portfolio_item.shares = corrected_shares
        else:
            portfolio_adjustment_skipped = True
            portfolio_adjustment_note = "Sold trade was updated without changing portfolio shares because there is no open position to reduce."

    sold_trade.sold_price = sold_price
    sold_trade.shares_sold = shares_sold
    sold_trade.gross_proceeds = sold_price * shares_sold
    sold_trade.assigned_cost_basis = sold_trade.entry_price * shares_sold
    sold_trade.realized_amount = sold_trade.gross_proceeds - sold_trade.assigned_cost_basis
    db.session.commit()

    payload = [_sold_trade_payload(i) for i in SoldTrade.query.filter_by(user_id=session["user_id"]).all()]
    total_realized = round(sum(i["realized_amount"] for i in payload), 2)
    return jsonify(
        {
            "sold_trade": _sold_trade_payload(sold_trade),
            "remaining_item": _watchlist_item_payload(portfolio_item) if portfolio_item else None,
            "portfolio_adjustment_skipped": portfolio_adjustment_skipped,
            "portfolio_adjustment_note": portfolio_adjustment_note,
            "total_realized": total_realized,
            "request_id": g.request_id,
        }
    )


@api_bp.get("/portfolio-summary")
@login_required
@timed("view.summary")
def portfolio_summary():
    items = (
        WatchlistItem.query.filter(WatchlistItem.user_id == session["user_id"], WatchlistItem.shares > 0)
        .order_by(WatchlistItem.created_at.desc())
        .all()
    )

    skip_market_data = str(request.args.get("skip_market_data") or "").strip().lower() in {"1", "true", "yes", "on"}
    svc = None if skip_market_data else current_app.extensions.get("market_data_service")
    total_value = 0.0
    score_values: list[float] = []
    sector_totals: Dict[str, float] = defaultdict(float)
    quote_sources: set[str] = set()
    remaining_cost_basis = Decimal("0")
    unrealized = Decimal("0")
    ticker_totals: dict[str, dict[str, Decimal]] = defaultdict(lambda: {
        "shares": Decimal("0"), "market_value": Decimal("0"),
        "remaining_cost_basis": Decimal("0"), "unrealized_gain_loss": Decimal("0"),
    })

    for item in items:
        symbol = item.symbol
        shares = float(item.shares) if item.shares is not None else 1.0

        quote_price = None
        signal_score = None
        sector = "Unknown"

        if svc is not None:
            try:
                quote = svc.get_quote(symbol) or {}
                quote_price = quote.get("price")
                quote_source = quote.get("quote_source")
                if isinstance(quote_source, str) and quote_source:
                    quote_sources.add(quote_source)
            except Exception:  # noqa: BLE001
                quote_price = None

            try:
                signal = svc.get_signal(symbol) or {}
                signal_score = signal.get("score") if signal.get("score") is not None else signal.get("hybrid_score")
            except Exception:  # noqa: BLE001
                signal_score = None

            try:
                sector = svc.get_sector(symbol)
            except Exception:  # noqa: BLE001
                sector = "Unknown"

        if not isinstance(quote_price, (int, float)):
            quote_price = float(item.buy_price) if item.buy_price is not None else 0.0

        position_value = float(quote_price) * shares
        total_value += position_value
        lot_basis = (item.buy_price or Decimal("0")) * (item.shares or Decimal("0"))
        lot_value = Decimal(str(quote_price)) * (item.shares or Decimal("0"))
        remaining_cost_basis += lot_basis
        unrealized += lot_value - lot_basis
        ticker = ticker_totals[symbol]
        ticker["shares"] += item.shares or Decimal("0")
        ticker["market_value"] += lot_value
        ticker["remaining_cost_basis"] += lot_basis
        ticker["unrealized_gain_loss"] += lot_value - lot_basis
        sector_totals[sector or "Unknown"] += position_value

        if isinstance(signal_score, (int, float)):
            score_values.append(float(signal_score))

    avg_score = round(sum(score_values) / len(score_values), 2) if score_values else None
    sector_breakdown = [
        {"sector": sector, "value": round(value, 2)}
        for sector, value in sorted(sector_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]
    sales = SoldTrade.query.filter_by(user_id=session["user_id"]).all()
    realized = sum((sale.realized_amount for sale in sales), Decimal("0"))
    realized_by_ticker: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for sale in sales:
        realized_by_ticker[sale.symbol] += sale.realized_amount
    symbols = set(ticker_totals) | set(realized_by_ticker)
    position_totals = []
    for symbol in sorted(symbols):
        current = ticker_totals[symbol]
        ticker_realized = realized_by_ticker[symbol]
        position_totals.append({
            "symbol": symbol,
            "open_shares": float(current["shares"]),
            "current_market_value": float(current["market_value"]),
            "remaining_cost_basis": float(current["remaining_cost_basis"]),
            "unrealized_gain_loss": float(current["unrealized_gain_loss"]),
            "realized_gain_loss": float(ticker_realized),
            "lifetime_gain_loss": float(ticker_realized + current["unrealized_gain_loss"]),
            "active": current["shares"] > 0,
        })

    return timing_call("serialization", jsonify,
        {
            "total_value": round(total_value, 2),
            "current_market_value": round(total_value, 2),
            "remaining_cost_basis": float(remaining_cost_basis),
            "unrealized_gain_loss": float(unrealized),
            "realized_gain_loss": float(realized),
            "lifetime_gain_loss": float(realized + unrealized),
            "position_totals": position_totals,
            "avg_score": avg_score,
            "sector_breakdown": sector_breakdown,
            "positions": len(ticker_totals),
            "quote_sources": sorted(quote_sources),
            "request_id": g.request_id,
        }
    )


@api_bp.get("/company-details")
def company_details():
    symbol = _normalize_symbol(request.args.get("symbol") or "")
    if not symbol:
        return jsonify({"error": "symbol required", "request_id": g.request_id}), 400

    svc = current_app.extensions.get("market_data_service")
    if svc is None:
        return jsonify({"error": "market data unavailable", "request_id": g.request_id}), 503

    return jsonify({"data": svc.get_company_snapshot(symbol), "request_id": g.request_id})


@api_bp.get("/live-market-stream")
@login_required
def live_market_stream():
    requested = [
        _normalize_symbol(part)
        for part in str(request.args.get("symbols") or "").replace(";", ",").split(",")
        if _normalize_symbol(part)
    ]
    scope = str(request.args.get("scope") or "portfolio").strip().lower()
    cap = max(1, int(current_app.config.get("LIVE_SSE_SYMBOL_CAP") or 25))
    permitted = _symbols_for_live_user(int(session["user_id"]))
    if scope == "quick" and requested:
        permitted.add(requested[0])
    symbols = requested or sorted(permitted)
    symbols = [symbol for symbol in symbols if symbol in permitted][:cap]
    if not symbols:
        return jsonify({"error": "no permitted symbols", "request_id": g.request_id}), 400

    demand_source = f"sse:{session['user_id']}:{g.request_id}"
    interval = max(0.25, float(current_app.config.get("LIVE_SSE_INTERVAL_SECONDS") or 1.0))
    heartbeat_seconds = max(2.0, float(current_app.config.get("LIVE_SSE_HEARTBEAT_SECONDS") or 15.0))
    max_iterations = 1 if request.args.get("once") == "1" and current_app.testing else None
    resolver = _live_quote_resolver()
    trigger_engine = current_app.extensions.get("live_trigger_engine")
    user_id = int(session["user_id"])
    live_context = _decision_context_for_user(user_id)

    _register_stream_demand(demand_source, symbols)

    @stream_with_context
    def generate():
        delivery = _SSEQuoteDelivery()
        last_minute_bar_ids: dict[str, str] = {}
        last_heartbeat = 0.0
        worker_health: dict[str, Any] = {}
        iterations = 0
        try:
            yield sse_encode(event="ready", event_id=f"ready:{g.request_id}", retry_ms=3000, data={"schema_version": "live-market.v1", "symbols": symbols, "resume_from": request.headers.get("Last-Event-ID")})
            while True:
                updates = []
                calendar = resolver.calendar if resolver is not None else ExchangeCalendar()
                if resolver is not None:
                    for symbol in symbols:
                        resolved_quote = resolver.resolve(symbol).payload()
                        quote, market_change = delivery.apply(resolved_quote, now=resolver.clock(), calendar=calendar)
                        if delivery.changed(quote):
                            updates.append(quote)
                        # Quality/status changes are delivery events, not new
                        # market observations or advice-refresh triggers.
                        if market_change and trigger_engine is not None:
                            minute_bar = current_app.extensions["market_stream_state"].get_latest(symbol, "AM")
                            minute_bar_id = None
                            if minute_bar:
                                minute_bar_id = str(minute_bar.get("sequence_number") or minute_bar.get("provider_event_id") or minute_bar.get("event_timestamp"))
                            trigger_event_type = quote.get("event_type")
                            if minute_bar_id and minute_bar_id != last_minute_bar_ids.get(symbol):
                                last_minute_bar_ids[symbol] = minute_bar_id
                                trigger_event_type = "AM"
                            trigger = trigger_engine.evaluate(
                                user_id=user_id, symbol=symbol, event_type=trigger_event_type, price=quote.get("price"),
                                market_session=quote.get("market_session"), after_hours_allowed=live_context.after_hours_alerts,
                                recommendation_state=None, price_threshold=None,
                                spread_bps=(abs((quote.get("ask") or 0) - (quote.get("bid") or 0)) / quote["price"] * 10000 if quote.get("price") and quote.get("bid") and quote.get("ask") else None),
                                profile_version=live_context.profile_version,
                                market_data_version=quote.get("schema_version") or "live-market.v1",
                            )
                            if trigger.get("fire"):
                                yield sse_encode(event="recommendation_refresh", event_id=f"trigger:{symbol}:{trigger['reason']}:{int(time.time()*1000)}", data=trigger)
                quote_now = resolver.clock() if resolver is not None else datetime.now(timezone.utc)
                now = time.time()
                heartbeat_due = now - last_heartbeat >= heartbeat_seconds
                if heartbeat_due:
                    worker_health = _market_stream_health_payload()
                provider_health = _verified_provider_stream_health(now=quote_now, worker=worker_health) if updates or heartbeat_due else None
                if updates:
                    yield sse_encode(event="quotes", event_id=updates[-1]["event_id"], data={"schema_version": "live-market.v1", "quotes": updates, "provider_health": provider_health})
                if heartbeat_due:
                    _register_stream_demand(demand_source, symbols)
                    last_heartbeat = now
                    yield sse_encode(event="heartbeat", event_id=f"heartbeat:{int(now * 1000)}", data={"symbols": symbols, "ts": quote_now.isoformat(), "provider_health": provider_health})
                iterations += 1
                if max_iterations is not None and iterations >= max_iterations:
                    break
                time.sleep(interval)
        finally:
            _clear_stream_demand(demand_source)

    return Response(generate(), mimetype="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@api_bp.get("/quote")
def api_quote():
    symbol = _normalize_symbol(request.args.get("symbol") or "")
    if not symbol:
        return jsonify({"error": "symbol required", "request_id": g.request_id}), 400

    live_quote = _live_quote_payload(symbol)
    if live_quote is not None:
        return jsonify({"data": live_quote, "request_id": g.request_id})
    svc = current_app.extensions["market_data_service"]
    return jsonify({"data": svc.get_quote(symbol), "request_id": g.request_id})


@api_bp.get("/signal")
def api_signal():
    symbol = _normalize_symbol(request.args.get("symbol") or "")
    if not symbol:
        return jsonify({"error": "symbol required", "request_id": g.request_id}), 400

    svc = current_app.extensions["market_data_service"]
    return jsonify({"data": svc.get_signal(symbol), "request_id": g.request_id})


@api_bp.get("/quick-ask")
def quick_ask():
    symbol = _normalize_symbol(request.args.get("symbol") or "")
    if not symbol:
        return jsonify({"error": "symbol required", "request_id": g.request_id}), 400

    svc = current_app.extensions["market_data_service"]
    ai_svc = current_app.extensions.get("ai_advisor_service")
    deterministic_svc = current_app.extensions.get("deterministic_quick_advisor")
    decision_logger = current_app.extensions.get("decision_logger")

    signal_data = _safe_market_payload("signal", symbol, lambda: svc.get_signal(symbol), {})
    if not isinstance(signal_data, dict):
        signal_data = {}
    signal_data.setdefault("symbol", symbol)

    quote_data = signal_data.get("quote") if isinstance(signal_data.get("quote"), dict) else None
    if quote_data is None:
        quote_data = _safe_market_payload("quote", symbol, lambda: svc.get_quote(symbol), {})
    if not isinstance(quote_data, dict):
        quote_data = {}

    history_payload = _safe_market_payload("history", symbol, lambda: svc.get_price_history_data(symbol, days=30), {})
    if not isinstance(history_payload, dict):
        history_payload = {}
    history30 = list(history_payload.get("closes") or [])
    market_data_provenance = {
        "quote_source": quote_data.get("source") or quote_data.get("quote_source"),
        "quote_source_mode": quote_data.get("source_mode") or (quote_data.get("diagnostics") or {}).get("source_mode"),
        "quote_schema_version": quote_data.get("schema_version") or (quote_data.get("diagnostics") or {}).get("schema_version"),
        "quote_is_stale": quote_data.get("is_stale"),
        "history_source": history_payload.get("source"),
        "history_source_mode": history_payload.get("source_mode"),
        "history_schema_version": history_payload.get("schema_version"),
        "mixed_sources": bool(history_payload.get("mixed_sources") or ((quote_data.get("source") or quote_data.get("quote_source")) != history_payload.get("source"))),
    }
    quote_available = (_decision_quote_available(quote_data, symbol)
                       and signal_data.get("symbol") == symbol)
    decision = None
    if quote_available and deterministic_svc is not None:
        try:
            decision = deterministic_svc.predict_quick_decision(
                signal_data=signal_data,
                quote_data=quote_data,
                symbol=symbol,
            )
            if decision is None and getattr(deterministic_svc, "rollout_dry_run", False):
                shadow = deterministic_svc.predict_shadow_decision(
                    signal_data=signal_data,
                    quote_data=quote_data,
                    symbol=symbol,
                )
                if shadow is not None and decision_logger is not None:
                    decision_logger.log(
                        endpoint="quick_ask_shadow",
                        symbol=symbol,
                        decision_source=shadow.get("decision_source"),
                        forecast=shadow.get("forecast"),
                        payload={
                            "shadow_only": True,
                            "recommendation": shadow.get("recommendation"),
                            "model_version": shadow.get("model_version"),
                            "forecast_horizon": shadow.get("forecast_horizon"),
                            "probability_up": shadow.get("probability_up"),
                            "confidence": shadow.get("confidence"),
                        },
                        snapshot=build_decision_snapshot(
                            symbol=symbol,
                            endpoint="quick_ask_shadow",
                            decision_source=str(shadow.get("decision_source") or "unknown"),
                            recommendation=str(shadow.get("recommendation") or "HOLD"),
                            probability_up=shadow.get("probability_up"),
                            model_version=shadow.get("model_version"),
                            forecast_horizon=shadow.get("forecast_horizon"),
                            quote=quote_data,
                            market_data=market_data_provenance,
                            features=signal_data.get("features") if isinstance(signal_data.get("features"), dict) else {},
                            signals=signal_data,
                            explanation={"rationale": (shadow.get("advice_reason") or shadow.get("rationale"))},
                        ),
                        experiment=_experiment_metadata(cohort_id="shadow"),
                    )
        except Exception:  # noqa: BLE001
            logging.exception("Deterministic Quick Ask prediction failed for symbol=%s", symbol)
            decision = None
    if not decision or decision.get("recommendation") not in QUICK_ACTIONS:
        technical = signal_data.get("technical") if isinstance(signal_data.get("technical"), dict) else {}
        sentiment = signal_data.get("sentiment") if isinstance(signal_data.get("sentiment"), dict) else {}
        has_signal = any(type(value) in (int, float) and math.isfinite(value) for value in
                         (signal_data.get("score"), signal_data.get("hybrid_score"), technical.get("rsi"),
                          technical.get("macd_histogram"), sentiment.get("score")))
        if quote_available and (has_signal or signal_data.get("action") in ("BUY", "STRONG BUY")):
            decision = _quick_decision(signal_data, quote_data)
        else:
            decision = {"recommendation": None, "rationale": UNAVAILABLE, "decision_source": "unavailable",
                        "probability_up": None, "confidence": None, "current_price": _observed_decision_price(quote_data, symbol)}

    personalization = None
    user_id = session.get("user_id")
    if user_id and decision["recommendation"]:
        context = _decision_context_for_user(int(user_id))
        quick_base = "BUY" if str(decision.get("recommendation") or "").upper() in {"BUY", "STRONG BUY"} else ("SELL" if str(decision.get("recommendation") or "").upper() == "SELL" else "HOLD")
        personalized = _personalize_action(
            user_id=int(user_id), context=context, endpoint="quick_ask", symbol=symbol,
            base_action=quick_base, forecast_horizon="short_term",
            current_price=quote_data.get("price"), probability_up=decision.get("probability_up"), confidence=decision.get("confidence"),
        )
        personalization = personalized.payload()

    final_action = (personalization or {}).get("action") or decision["recommendation"]
    ai_payload = None
    if ai_svc is not None and final_action:
        if user_id:
            cache_scope = f"user:{user_id}"
        else:
            if "ai_cache_scope" not in session:
                session["ai_cache_scope"] = uuid.uuid4().hex
            cache_scope = session["ai_cache_scope"]
        displayed = dict(decision, recommendation=final_action, cache_scope=cache_scope)
        if final_action != decision["recommendation"]:
            displayed["rationale"] = f"Profile suitability selected {final_action}."
        try:
            ai_payload = ai_svc.enhance_quick_decision(
                symbol=symbol, quick_decision=displayed, signal_data=signal_data, quote_data=quote_data)
        except Exception:
            logging.warning("Quick Ask commentary unavailable")
    reply = ai_payload if isinstance(ai_payload, dict) else {}
    body = {k: reply.get(k) for k in ("narrative", "risk_notes", "next_checks")}
    if (reply.get("mode") == "ai_enhanced" and valid_commentary(body, final_action, False)
            and _decision_quote_available(quote_data, symbol)):
        ai_payload = dict(body, mode="ai_enhanced", provider=reply.get("provider"), model=reply.get("model"))
    else:
        mode = reply.get("mode")
        reason = reply.get("reason")
        ai_payload = {
            "mode": mode if mode in ("skipped_low_signal", "rule_based") and final_action else "unavailable",
            "reason": reason if isinstance(reason, str) and reason in AI_FAILURE_REASONS else "unverified_commentary" if final_action else "missing_authority",
            "narrative": "AI explanation unavailable.", "risk_notes": [], "next_checks": [],
            "provider": "none", "model": "none",
        }
    ai_mode = (ai_payload or {}).get("mode")
    if decision_logger is not None and decision["recommendation"]:
        decision_logger.log(
            endpoint="quick_ask",
            symbol=symbol,
            decision_source=decision.get("decision_source"),
            forecast=decision.get("forecast"),
            payload={
                "recommendation": decision.get("recommendation"),
                "model_version": decision.get("model_version"),
                "forecast_horizon": decision.get("forecast_horizon"),
                "probability_up": decision.get("probability_up"),
                "confidence": decision.get("confidence"),
                "ai_mode": ai_mode,
                "personalized_action": (personalization or {}).get("action"),
                "policy_schema_version": (personalization or {}).get("policy_schema_version"),
                "market_data_provenance": market_data_provenance,
            },
            snapshot=build_decision_snapshot(
                symbol=symbol,
                endpoint="quick_ask",
                decision_source=str(decision.get("decision_source") or "unknown"),
                recommendation=str(decision.get("recommendation") or "HOLD"),
                probability_up=decision.get("probability_up"),
                model_version=decision.get("model_version"),
                forecast_horizon=decision.get("forecast_horizon"),
                quote=quote_data,
                market_data=market_data_provenance,
                features=signal_data.get("features") if isinstance(signal_data.get("features"), dict) else {},
                signals=signal_data,
                explanation={"rationale": (decision.get("advice_reason") or decision.get("rationale"))},
                personalization=personalization,
            ),
            experiment=_experiment_metadata(cohort_id="treatment" if str(decision.get("decision_source") or "") == "deterministic_model" else "control"),
        )

    quick_score, signal_score, model_score, score_basis = _quick_score_payload(signal_data, decision)

    if not final_action:
        quick_score, signal_score, model_score, score_basis = None, None, None, None

    return jsonify(
        {
            "data": {
                "symbol": symbol,
                "history30": history30,
                **decision,
                "score": quick_score,
                "score_basis": score_basis,
                "signal_score": signal_score,
                "model_score": model_score,
                "ai": ai_payload,
                **({"base_rationale": decision.get("rationale"),
                    "rationale": f"Profile suitability selected {final_action}."}
                   if final_action and final_action != decision.get("recommendation") else {}),
                "ai_status": "working" if ai_mode == "ai_enhanced" else "fallback",
                "ai_mode": ai_mode,
                "personalization": personalization,
                "personalized_recommendation": (personalization or {}).get("action"),
                "market_data_provenance": market_data_provenance,
            },
            "request_id": g.request_id,
        }
    )


@api_bp.post("/explain-recommendation")
def explain_recommendation():
    data = request.get_json(silent=True) or {}
    recommendation = str(data.get("recommendation") or "").strip()
    reason = str(data.get("reason") or "").strip()
    if not recommendation:
        return jsonify({"error": "recommendation required", "request_id": g.request_id}), 400

    explanation = _plain_english_recommendation(recommendation, reason)
    return jsonify({"data": {"explanation": explanation}, "request_id": g.request_id})


def _run_protected_ops(*, weekly=False):
    expected_token = str(current_app.config.get("DAILY_OPS_TOKEN") or "").strip()
    provided_token = str(request.headers.get("X-Daily-Ops-Token") or "").strip()
    if not expected_token or not provided_token or not hmac.compare_digest(provided_token, expected_token):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401
    key = str(request.headers.get("Idempotency-Key") or "").strip()
    if not key or len(key) > 200:
        return jsonify({"error": "Idempotency-Key required (maximum 200 characters)", "request_id": g.request_id}), 400
    command = ["python3", "scripts/run_weekly_model_refresh.py"] if weekly else [
        "python3", "scripts/run_daily_ops.py", "--input-log", str(decision_events_log_path())]
    try:
        data, code = execute_ops(command, workflow="weekly_refresh" if weekly else "daily_ops",
                                 runtime_dir=resolve_runtime_dir(), cwd=str(Path(__file__).resolve().parents[1]),
                                 timeout=1020 if weekly else 660, idempotency_key=key, runner=run_bounded)
    except Exception as exc:  # Storage/lock startup failures must also be structured.
        logging.error("OPS_EXECUTION startup_failure=%s", type(exc).__name__)
        data, code = {"success": False, "status": "failure", "failed_stage": "execution_storage", "returncode": -1}, 500
    data.update(command=command, runtime_dir=str(resolve_runtime_dir()))
    for label, path in (("calibration_report", day13_calibration_report_path()),
                        ("recalibration_plan", day13_recalibration_plan_path())):
        data[label + "_path"] = str(path)
        data[label + "_exists"] = path.exists()
        # Existence never asserts this execution refreshed an artifact.
        stages = data.get("stages") or []
        if weekly:
            stages = next((stage.get("daily_stages", []) for stage in stages if stage["stage"] == "run_daily_ops.py"), [])
        script = "day13_calibration_report.py" if label == "calibration_report" else "day13_recalibrate.py"
        data[label + "_fresh"] = not data.get("replayed", False) and any(stage["stage"] == script and stage.get("artifact_status") == "fresh" for stage in stages)
    data["day13_stderr"] = ""
    logging.log(logging.INFO if code == 200 else logging.ERROR, "OPS_EXECUTION workflow=%s status=%s failed_stage=%s returncode=%s",
                 "weekly_refresh" if weekly else "daily_ops", data.get("status"), data.get("failed_stage"), data.get("returncode"))
    return jsonify({"data": data, "request_id": g.request_id}), code


@api_bp.post("/run-daily-ops")
def run_daily_ops():
    return _run_protected_ops()


@api_bp.post("/run-notification-triggers")
def run_notification_triggers():
    _ensure_clearview_trigger_column()
    expected_token = str(current_app.config.get("DAILY_OPS_TOKEN") or "").strip()
    provided_token = str(request.headers.get("X-Daily-Ops-Token") or "").strip()
    if not expected_token or not provided_token or not hmac.compare_digest(provided_token, expected_token):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401

    svc = current_app.extensions.get("market_data_service")
    if svc is None:
        return jsonify({"error": "market data service unavailable", "request_id": g.request_id}), 503
    deterministic_svc = current_app.extensions.get("deterministic_quick_advisor")

    state = _load_notification_trigger_state()
    portfolio_state: dict[str, str] = {
        str(k): str(v).upper() for k, v in (state.get("portfolio_advice") or {}).items() if str(k)
    }
    momentum_scores: dict[str, float] = {}
    for key, value in (state.get("momentum_scores") or {}).items():
        try:
            momentum_scores[str(key).upper()] = float(value)
        except (TypeError, ValueError):
            continue
    clearview_state: dict[str, str] = {str(k): str(v).upper() for k, v in (state.get("clearview_advice") or {}).items() if str(k)}
    previous_breakouts: set[str] = {str(symbol).strip().upper() for symbol in (state.get("breakout_symbols") or []) if str(symbol).strip()}

    wells_prev = {
        str(k): [str(t).upper() for t in v if str(t).strip()]
        for k, v in (state.get("wells_snapshot") or {}).items()
        if isinstance(v, list)
    }

    users = User.query.order_by(User.id.asc()).all()
    pref_cache: dict[int, NotificationTriggerPreference] = {}
    events_queued = 0
    sent_count = 0
    failed_count = 0
    suppressed_after_hours = 0
    per_user_events: dict[int, list[dict[str, str]]] = {}

    def queue_user_event(user_id: int, *, title: str, body: str, kind: str, symbol: str = "") -> None:
        nonlocal events_queued
        per_user_events.setdefault(user_id, []).append({
            "title": title[:120],
            "body": body[:240],
            "kind": kind,
            "symbol": symbol.upper()[:12],
        })
        events_queued += 1

    for user in users:
        prefs = _ensure_notification_trigger_preferences(user.id)
        pref_cache[user.id] = prefs
        decision_context = _decision_context_for_user(user.id)
        if not prefs.push_notifications_enabled:
            continue
        watchlist_items = (
            WatchlistItem.query.filter_by(user_id=user.id)
            .order_by(WatchlistItem.symbol.asc())
            .all()
        )
        for item in watchlist_items:
            symbol = str(item.symbol or "").strip().upper()
            if not symbol:
                continue
            advice = "HOLD"
            deterministic_portfolio: dict[str, Any] | None = None
            quote: dict[str, Any] = {}
            try:
                signal = svc.get_signal(symbol) or {}
            except Exception:  # noqa: BLE001
                signal = {}
            if isinstance(signal.get("quote"), dict):
                quote = signal.get("quote") or {}
            elif hasattr(svc, "get_quote"):
                try:
                    quote = svc.get_quote(symbol) or {}
                except Exception:  # noqa: BLE001
                    quote = {}

            action = str(signal.get("action") or "").upper()
            if action in {"STRONG BUY", "BUY"}:
                advice = "BUY"
            elif action == "SELL":
                advice = "SELL"

            current_price = quote.get("price")
            if not isinstance(current_price, (int, float)):
                current_price = item.buy_price
            shares_value = float(item.shares) if isinstance(item.shares, (int, float, Decimal)) and float(item.shares) > 0 else 1.0
            has_portfolio_market_context = isinstance(quote.get("price"), (int, float, Decimal))
            if deterministic_svc is not None and has_portfolio_market_context:
                try:
                    deterministic_portfolio = deterministic_svc.predict_portfolio_position(
                        symbol=symbol,
                        entry_price=float(item.buy_price) if isinstance(item.buy_price, (int, float, Decimal)) else None,
                        current_price=float(current_price) if isinstance(current_price, (int, float, Decimal)) else None,
                        shares=shares_value,
                        signal_data=signal,
                        quote_data=quote,
                    )
                    deterministic_advice = str((deterministic_portfolio or {}).get("advice") or "").upper()
                    if deterministic_advice in {"BUY", "HOLD", "SELL"}:
                        advice = deterministic_advice
                except Exception:  # noqa: BLE001
                    deterministic_portfolio = None

            try:
                quick_alignment = str((_quick_decision(signal, quote) or {}).get("recommendation") or "").upper()
            except Exception:  # noqa: BLE001
                quick_alignment = ""
            if quick_alignment in {"BUY", "STRONG BUY"} and advice == "SELL":
                advice = "HOLD"
            elif quick_alignment == "HOLD OFF FOR NOW" and advice == "BUY":
                advice = "HOLD"

            personalized = _personalize_action(
                user_id=user.id, context=decision_context, endpoint="notification_portfolio",
                symbol=symbol, base_action=advice, forecast_horizon="portfolio_position",
                current_price=float(current_price) if isinstance(current_price, (int, float, Decimal)) else None,
                probability_up=(deterministic_portfolio or {}).get("probability_up"),
                confidence=(deterministic_portfolio or {}).get("confidence"),
            )
            advice = personalized.action

            state_key = f"{user.id}:{symbol}"
            previous = portfolio_state.get(state_key, "")
            portfolio_state[state_key] = advice
            if advice == previous:
                continue
            if advice == "SELL" and prefs.portfolio_sell_advice_change:
                queue_user_event(
                    user.id,
                    title=f"{symbol}: Advice changed to SELL",
                    body=f"Portfolio advice for {symbol} changed from {previous or 'N/A'} to SELL.",
                    kind="portfolio_sell_advice_change",
                    symbol=symbol,
                )
            if advice == "BUY" and prefs.portfolio_buy_advice_change:
                queue_user_event(
                    user.id,
                    title=f"{symbol}: Advice changed to BUY",
                    body=f"Portfolio advice for {symbol} changed from {previous or 'N/A'} to BUY.",
                    kind="portfolio_buy_advice_change",
                    symbol=symbol,
                )


        clearview_symbols = _parse_clearview_symbols(prefs.clearview_symbols_csv)
        if prefs.clearview_hold_off_to_buy and clearview_symbols:
            for symbol in clearview_symbols:
                state_key = f"{user.id}:{symbol}"
                clearview_decision = _clearview_decision_for_symbol(
                    svc=svc,
                    deterministic_svc=deterministic_svc,
                    symbol=symbol,
                )
                advice = str(clearview_decision.get("advice") or "HOLD").upper()
                personalized = _personalize_action(
                    user_id=user.id, context=decision_context, endpoint="clearview", symbol=symbol,
                    base_action=advice, forecast_horizon="short_term",
                    current_price=clearview_decision.get("current_price"),
                )
                advice = personalized.action
                clearview_decision["personalization"] = personalized.payload()
                previous_clearview = clearview_state.get(state_key, "")
                clearview_state[state_key] = advice
                if advice == "BUY" and previous_clearview != "BUY":
                    score = clearview_decision.get("score")
                    score_text = f" Score: {float(score):.1f}." if isinstance(score, (int, float)) else ""
                    previous_text = "changed from HOLD OFF to BUY" if previous_clearview else "is BUY now"
                    queue_user_event(
                        user.id,
                        title=f"{symbol}: ClearView changed to BUY",
                        body=f"ClearView signal for {symbol} {previous_text}.{score_text}",
                        kind="clearview_hold_off_to_buy",
                        symbol=symbol,
                    )

    momentum_items = []
    try:
        momentum_items = svc.get_hot_momentum_buys() or []
    except Exception:  # noqa: BLE001
        momentum_items = []
    for row in momentum_items:
        if not _is_actionable_scanner_row(row):
            continue
        symbol = str(row.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        try:
            score = float(row.get("score") or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        previous = momentum_scores.get(symbol, 0.0)
        momentum_scores[symbol] = score
        if previous <= 8.0 < score:
            for user in users:
                prefs = pref_cache.get(user.id) or _ensure_notification_trigger_preferences(user.id)
                if not prefs.push_notifications_enabled:
                    continue
                if not prefs.hot_momentum_score_crosses_8:
                    continue
                queue_user_event(
                    user.id,
                    title=f"{symbol}: Hot Momentum > 8",
                    body=f"{symbol} momentum score crossed above 8 (now {score:.2f}).",
                    kind="hot_momentum_score_crosses_8",
                    symbol=symbol,
                )

    breakout_items = []
    if hasattr(svc, "get_breakout_radar"):
        try:
            breakout_items = _get_breakout_radar_items(svc, seed_symbols=_recent_breakout_seed_scores())
        except Exception:  # noqa: BLE001
            breakout_items = []
    current_breakouts: set[str] = set()
    fresh_breakout_rows: list[dict[str, Any]] = []
    for row in breakout_items:
        if not _is_actionable_scanner_row(row, require_breakout=True):
            continue
        symbol = str(row.get("symbol") or "").strip().upper()
        if not symbol:
            continue
        current_breakouts.add(symbol)
        if symbol not in previous_breakouts:
            fresh_breakout_rows.append(row)
    for row in fresh_breakout_rows:
        symbol = str(row.get("symbol") or "").strip().upper()
        score = row.get("score")
        score_text = f" Score: {float(score):.2f}." if isinstance(score, (int, float)) else ""
        for user in users:
            prefs = pref_cache.get(user.id) or _ensure_notification_trigger_preferences(user.id)
            if not prefs.push_notifications_enabled:
                continue
            if not getattr(prefs, "fresh_breakouts", True):
                continue
            queue_user_event(
                user.id,
                title=f"{symbol}: Fresh breakout",
                body=f"{symbol} just appeared on Breakout Radar.{score_text}",
                kind="fresh_breakout",
                symbol=symbol,
            )

    wells_items = []
    try:
        wells_items = svc.get_wells_picks() or []
    except Exception:  # noqa: BLE001
        wells_items = []
    wells_now = _normalize_wells_snapshot(wells_items)
    holding_changes: list[tuple[str, str, str]] = []
    list_changed = False
    for investor, current_stocks in wells_now.items():
        previous_stocks = set(wells_prev.get(investor) or [])
        current_set = set(current_stocks)
        if current_set != previous_stocks:
            list_changed = True
        for ticker in sorted(current_set - previous_stocks):
            holding_changes.append((investor, ticker, "added"))
        for ticker in sorted(previous_stocks - current_set):
            holding_changes.append((investor, ticker, "removed"))
    if holding_changes:
        for user in users:
            prefs = pref_cache.get(user.id) or _ensure_notification_trigger_preferences(user.id)
            if not prefs.push_notifications_enabled:
                continue
            if not prefs.whale_top_investor_added:
                continue
            investor, ticker, action = holding_changes[0]
            action_verb = "added" if action == "added" else "removed"
            body_action = "to" if action == "added" else "from"
            queue_user_event(
                user.id,
                title=f"{investor} {action_verb} {ticker}",
                body=f"Whale/top investor {action_verb} {ticker} {body_action} Whales of Wall Street.",
                kind="whale_top_investor_added",
                symbol=ticker,
            )

    for user in users:
        user_events = per_user_events.get(user.id) or []
        if not user_events:
            continue
        context = _decision_context_for_user(user.id)
        if not _is_regular_market_hours() and not context.after_hours_alerts:
            suppressed_after_hours += len(user_events)
            continue
        tokens = (
            FcmDeviceToken.query.filter_by(user_id=user.id)
            .order_by(FcmDeviceToken.updated_at.desc())
            .all()
        )
        if not tokens:
            continue
        for event in user_events:
            for token_item in tokens:
                try:
                    _send_firebase_push_to_token(
                        token=token_item.token,
                        title=event["title"],
                        body=event["body"],
                        data={
                            "kind": event["kind"],
                            "symbol": event["symbol"],
                            "request_id": str(g.request_id),
                        },
                    )
                    sent_count += 1
                except Exception:  # noqa: BLE001
                    failed_count += 1
                    err_msg = str(sys.exc_info()[1] or "").lower()
                    if (
                        "unregistered" in err_msg
                        or "registration-token-not-registered" in err_msg
                        or "invalid registration token" in err_msg
                    ):
                        try:
                            db.session.delete(token_item)
                            db.session.commit()
                        except Exception:  # noqa: BLE001
                            db.session.rollback()
                    logging.exception(
                        "Failed to send trigger notification user_id=%s token_id=%s kind=%s",
                        user.id,
                        token_item.id,
                        event["kind"],
                    )

    _save_notification_trigger_state(
        {
            "portfolio_advice": portfolio_state,
            "momentum_scores": momentum_scores,
            "breakout_symbols": sorted(current_breakouts),
            "breakout_scores": _breakout_scores_from_rows(breakout_items),
            "wells_snapshot": wells_now,
            "clearview_advice": clearview_state,
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        }
    )

    return jsonify(
        {
            "data": {
                "success": True,
                "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                "sent_count": sent_count,
                "failed_count": failed_count,
                "events_queued": events_queued,
                "suppressed_after_hours": suppressed_after_hours,
                "users_checked": len(users),
                "message": "Notification trigger cron check completed.",
            },
            "request_id": g.request_id,
        }
    )


@api_bp.post("/run-weekly-model-refresh")
def run_weekly_model_refresh():
    return _run_protected_ops(weekly=True)


@api_bp.get("/market-overview")
def market_overview():
    svc = current_app.extensions["market_data_service"]
    return jsonify({"items": svc.get_market_indices(), "request_id": g.request_id})


@api_bp.get("/stable-watchlist")
@timed("view.stable")
def stable_watchlist():
    svc = current_app.extensions["market_data_service"]
    return timing_call("serialization", jsonify, {"items": svc.get_stable_watchlist(), "request_id": g.request_id})


@api_bp.get("/hot-momentum-buys")
def hot_momentum_buys():
    svc = current_app.extensions["market_data_service"]
    decision_logger = current_app.extensions.get("decision_logger")
    items = [item for item in svc.get_hot_momentum_buys() if _is_actionable_scanner_row(item)]
    if decision_logger is not None:
        for item in items:
            decision_logger.log(
                endpoint="hot_momentum_buys",
                symbol=item.get("symbol"),
                decision_source=item.get("decision_source") or "rule_based",
                forecast=item.get("forecast"),
                payload={
                    "score": item.get("score"),
                    "model_version": item.get("model_version"),
                    "forecast_horizon": item.get("forecast_horizon"),
                    "probability_up": item.get("probability_up"),
                    "confidence": item.get("confidence"),
                },
            )
    return jsonify({"items": items, "request_id": g.request_id})



@api_bp.get("/breakout-radar")
def breakout_radar():
    svc = current_app.extensions["market_data_service"]
    seed_scores = _recent_breakout_seed_scores()
    items = [item for item in _get_breakout_radar_items(svc, seed_symbols=seed_scores) if _is_actionable_scanner_row(item, require_breakout=True)]
    decision_logger = current_app.extensions.get("decision_logger")
    if decision_logger is not None:
        for item in items:
            decision_logger.log(
                endpoint="breakout_radar",
                symbol=item.get("symbol"),
                decision_source=item.get("decision_source") or item.get("candidate_source") or "scanner",
                forecast=item.get("forecast"),
                payload={
                    "score": item.get("score"),
                    "score_basis": item.get("score_basis"),
                    "model_version": item.get("model_version"),
                    "probability_up": item.get("probability_up"),
                    "forecast_horizon": item.get("forecast_horizon"),
                },
            )
    return jsonify({"items": items, "request_id": g.request_id})


@api_bp.post("/promote-track-b-candidate")
def promote_track_b_candidate():
    expected_token = str(
        current_app.config.get("TRACK_B_PROMOTION_TOKEN") or current_app.config.get("DAILY_OPS_TOKEN") or ""
    ).strip()
    provided_token = str(
        request.headers.get("X-Track-B-Promotion-Token") or request.headers.get("X-Daily-Ops-Token") or ""
    ).strip()
    if not expected_token or not provided_token or not hmac.compare_digest(provided_token, expected_token):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401

    comparison_file = request.files.get("comparison_report")
    candidate_file = request.files.get("candidate_model")
    certification_file = request.files.get("servability_certification")
    if comparison_file is None or candidate_file is None or certification_file is None:
        return jsonify({"error": "comparison_report, candidate_model, and servability_certification files are required", "request_id": g.request_id}), 400

    try:
        comparison_bytes = comparison_file.read()
        candidate_bytes = candidate_file.read()
        certification_bytes = certification_file.read()
        comparison_report = json.loads(comparison_bytes.decode("utf-8"))
        candidate_model = json.loads(candidate_bytes.decode("utf-8"))
        certification = json.loads(certification_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return jsonify({"error": "uploaded files must be valid JSON", "request_id": g.request_id}), 400

    if not isinstance(comparison_report, dict):
        return jsonify({"error": "comparison_report must be a JSON object", "request_id": g.request_id}), 400
    if not isinstance(candidate_model, dict):
        return jsonify({"error": "candidate_model must be a JSON object", "request_id": g.request_id}), 400
    if not isinstance(certification, dict):
        return jsonify({"error": "servability_certification must be a JSON object", "request_id": g.request_id}), 400

    force_raw = str(request.form.get("force") or request.args.get("force") or "").strip().lower()
    force = force_raw in {"1", "true", "yes", "y"}
    candidate_win = bool(comparison_report.get("candidate_win"))
    candidate_version = str(candidate_model.get("version") or candidate_model.get("model_version") or "").strip()
    if candidate_model.get("promotion_ready") is False or candidate_version == "no-promotable-challenger":
        return jsonify(
            {
                "data": {
                    "success": False,
                    "promoted": False,
                    "candidate_win": candidate_win,
                    "candidate_model_version": candidate_version,
                    "reasons": comparison_report.get("reasons") or [],
                    "message": "candidate_model is an explicit no-promotion placeholder and cannot be promoted, even with force",
                },
                "request_id": g.request_id,
            }
        ), 409
    if not candidate_win and not force:
        return jsonify(
            {
                "data": {
                    "success": False,
                    "promoted": False,
                    "candidate_win": False,
                    "reasons": comparison_report.get("reasons") or [],
                    "message": "comparison report does not approve promotion",
                },
                "request_id": g.request_id,
            }
        ), 409

    project_root = Path(__file__).resolve().parents[1]
    track_b_dir = resolve_runtime_dir() / "track_b"
    track_b_dir.mkdir(parents=True, exist_ok=True)
    validation_candidate_path = track_b_dir / f".candidate-upload-{uuid.uuid4().hex}.json"
    try:
        validation_candidate_path.write_bytes(candidate_bytes)
        certification_failures = validate_certification(
            validation_candidate_path, certification
        )
    finally:
        validation_candidate_path.unlink(missing_ok=True)
    if certification_failures:
        return jsonify(
            {
                "data": {
                    "success": False,
                    "promoted": False,
                    "candidate_win": candidate_win,
                    "candidate_model_version": candidate_version,
                    "certification_failures": certification_failures,
                    "message": "servability certification validation failed and cannot be overridden",
                },
                "request_id": g.request_id,
            }
        ), 409
    comparison_path = track_b_dir / "model_comparison_track_b.json"
    candidate_path = track_b_dir / "candidate_model_track_b.json"
    certification_path = track_b_dir / "production_servability_certification.json"
    comparison_path.write_bytes(comparison_bytes)
    candidate_path.write_bytes(candidate_bytes)
    certification_path.write_bytes(certification_bytes)

    production_model_path = Path(
        str(current_app.config.get("DETERMINISTIC_MODEL_PATH") or (resolve_runtime_dir() / "day1_baseline_model.json"))
    )
    command = [
        "python3",
        "scripts/day14_promote_candidate.py",
        "--comparison-report",
        str(comparison_path),
        "--candidate-model",
        str(candidate_path),
        "--production-model",
        str(production_model_path),
        "--servability-certification",
        str(certification_path),
    ]
    if force:
        command.append("--force")

    logging.info("Running Track B candidate promotion via protected API endpoint.")
    try:
        completed = subprocess.run(
            command,
            cwd=str(project_root),
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        logging.exception("promote-track-b-candidate failed to execute.")
        return jsonify(
            {
                "data": {
                    "success": False,
                    "promoted": False,
                    "returncode": -1,
                    "stdout": "",
                    "stderr": str(exc),
                    "comparison_report_path": str(comparison_path),
                    "candidate_model_path": str(candidate_path),
                    "production_model_path": str(production_model_path),
                },
                "request_id": g.request_id,
            }
        ), 500

    promoted = completed.returncode == 0 and "promoted candidate" in (completed.stdout or "")
    status = 200 if completed.returncode == 0 else 500
    return jsonify(
        {
            "data": {
                "success": completed.returncode == 0,
                "promoted": promoted,
                "candidate_win": candidate_win,
                "reasons": comparison_report.get("reasons") or [],
                "command": command,
                "returncode": completed.returncode,
                "exit_code": completed.returncode,
                "stdout": completed.stdout,
                "stderr": completed.stderr,
                "comparison_report_path": str(comparison_path),
                "candidate_model_path": str(candidate_path),
                "servability_certification_path": str(certification_path),
                "production_model_path": str(production_model_path),
            },
            "request_id": g.request_id,
        }
    ), status



def _historical_validation_status() -> dict[str, Any]:
    """Return optional historical-validation diagnostics without breaking model health."""
    raw_path = str(
        current_app.config.get("HISTORICAL_VALIDATION_REPORT_PATH")
        or current_app.config.get("DETERMINISTIC_HISTORICAL_VALIDATION_REPORT_PATH")
        or historical_validation_report_path()
    ).strip()
    if not raw_path:
        return {
            "available": False,
            "configured": False,
            "path": None,
            "exists": False,
            "mtime_utc": None,
            "summary": None,
            "error": None,
        }

    diag = _file_diagnostics(raw_path)
    status: dict[str, Any] = {
        "available": False,
        "configured": True,
        "path": diag["path"],
        "exists": diag["exists"],
        "mtime_utc": diag["mtime_utc"],
        "summary": None,
        "error": None,
        "fresh": False,
        "promotion_ready": False,
        "evaluated_rows": 0,
        "rollout_recommendation": "hold_shadow",
    }
    if not diag["exists"]:
        return status

    try:
        payload = json.loads(Path(raw_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        status["error"] = str(exc)
        return status

    if isinstance(payload, dict):
        metrics = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {}
        gates = payload.get("promotion_gates") if isinstance(payload.get("promotion_gates"), dict) else {}
        timestamp_raw = payload.get("computed_at_utc") or payload.get("generated_at_utc")
        fresh = False
        if isinstance(timestamp_raw, str):
            try:
                timestamp = datetime.fromisoformat(timestamp_raw.replace("Z", "+00:00")).astimezone(timezone.utc)
                age_seconds = (datetime.now(timezone.utc) - timestamp).total_seconds()
                fresh = 0 <= age_seconds <= int(
                    current_app.config.get("HISTORICAL_VALIDATION_REPORT_MAX_AGE_SECONDS")
                    or 604800
                )
            except ValueError:
                fresh = False
        status["available"] = True
        status["fresh"] = fresh
        status["promotion_ready"] = gates.get("promotion_ready") is True
        status["evaluated_rows"] = int(metrics.get("evaluated_rows") or 0)
        status["rollout_recommendation"] = str(
            payload.get("rollout_recommendation") or "hold_shadow"
        )
        status["summary"] = {
            key: payload.get(key)
            for key in (
                "generated_at_utc",
                "rows",
                "accuracy",
                "brier_score",
                "avg_return",
                "candidate_win",
                "status",
            )
            if key in payload
        }
    return status


@api_bp.get("/historical-validation")
def historical_validation_report():
    expected_token = str(current_app.config.get("DAILY_OPS_TOKEN") or "").strip()
    provided_token = str(request.headers.get("X-Daily-Ops-Token") or "").strip()
    if not expected_token or not provided_token or not hmac.compare_digest(
        provided_token, expected_token
    ):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401

    status = _historical_validation_status()
    if not status.get("available"):
        return jsonify({"status": status, "request_id": g.request_id}), 404
    payload = json.loads(Path(str(status["path"])).read_text(encoding="utf-8"))
    return jsonify({"data": payload, "status": status, "request_id": g.request_id})


@api_bp.get("/model-health")
def model_health():
    deterministic_svc = current_app.extensions.get("deterministic_quick_advisor")
    decision_logger = current_app.extensions.get("decision_logger")
    personalization_runtime = current_app.extensions.get("personalization_runtime")
    model_path = current_app.config.get("DETERMINISTIC_MODEL_PATH")

    calibration_report_path = str(day13_calibration_report_path())
    recalibration_plan_path = str(day13_recalibration_plan_path())
    calibration_report_diag = _file_diagnostics(calibration_report_path)
    recalibration_plan_diag = _file_diagnostics(recalibration_plan_path)
    logging.info(
        "Model health calibration diagnostics path=%s exists=%s mtime_utc=%s",
        calibration_report_diag["path"],
        calibration_report_diag["exists"],
        calibration_report_diag["mtime_utc"],
    )
    logging.info(
        "Model health recalibration diagnostics path=%s exists=%s mtime_utc=%s",
        recalibration_plan_diag["path"],
        recalibration_plan_diag["exists"],
        recalibration_plan_diag["mtime_utc"],
    )
    calibration_report = _load_fresh_json_payload(
        str(calibration_report_path),
        max_age_seconds=int(current_app.config.get("DETERMINISTIC_CALIBRATION_REPORT_MAX_AGE_SECONDS") or 43200),
    ) if calibration_report_path else None
    if calibration_report_diag["exists"] and calibration_report is None:
        logging.warning("Failed to load calibration report JSON from path=%s", calibration_report_path)

    artifact_metadata = load_artifact_metadata(str(model_path)) if model_path else None
    artifact_history = load_artifact_history(str(model_path)) if model_path else []
    training_max_age_hours = max(
        1,
        int(current_app.config.get("DETERMINISTIC_TRAINING_MAX_AGE_HOURS") or 36),
    )
    training_recorded_at_utc = None
    training_age_hours = None
    training_fresh = None
    if isinstance(artifact_metadata, dict):
        recorded_at_raw = artifact_metadata.get("recorded_at_utc")
        if isinstance(recorded_at_raw, str) and recorded_at_raw.strip():
            training_recorded_at_utc = recorded_at_raw
            try:
                recorded_at = datetime.fromisoformat(recorded_at_raw.replace("Z", "+00:00")).astimezone(timezone.utc)
                age_hours = (datetime.now(timezone.utc) - recorded_at).total_seconds() / 3600.0
                if age_hours >= 0:
                    training_age_hours = round(age_hours, 2)
                    training_fresh = age_hours <= training_max_age_hours
            except ValueError:
                training_fresh = False

    return jsonify(
        {
            "data": {
                "schema_version": "model_health.v1",
                "deterministic_quick_enabled": bool(current_app.config.get("DETERMINISTIC_QUICK_ENABLED")),
                "investor_profile_enabled": bool(current_app.config.get("INVESTOR_PROFILE_ENABLED")),
                "suitability_policy_enabled": bool(current_app.config.get("SUITABILITY_POLICY_ENABLED")),
                "suitability_policy_mode": current_app.config.get("SUITABILITY_POLICY_MODE"),
                "suitability_rollout_percentage": current_app.config.get("SUITABILITY_ROLLOUT_PERCENTAGE"),
                "personalization_metrics": personalization_runtime.metrics.snapshot() if personalization_runtime else {},
                "market_stream_health": _market_stream_health_payload(),
                "live_trigger_metrics": (current_app.extensions.get("live_trigger_engine").snapshot() if current_app.extensions.get("live_trigger_engine") else {}),
                "historical_validation": _historical_validation_status(),
                "market_data_provider_health": (
                    current_app.extensions["market_data_service"].get_provider_health()
                    if current_app.extensions.get("market_data_service") is not None
                    and hasattr(current_app.extensions["market_data_service"], "get_provider_health")
                    else {}
                ),
                "profile_counts": {
                    "total": User.query.count(),
                    "complete": InvestorProfile.query.filter(InvestorProfile.questionnaire_completed_at.isnot(None)).count(),
                    "incomplete": User.query.count() - InvestorProfile.query.filter(InvestorProfile.questionnaire_completed_at.isnot(None)).count(),
                },
                "deterministic_momentum_enabled": bool(current_app.config.get("DETERMINISTIC_MOMENTUM_ENABLED")),
                "deterministic_model_path": model_path,
                "model_loaded": bool(getattr(deterministic_svc, "artifact", None) is not None),
                "model_version": getattr(getattr(deterministic_svc, "artifact", None), "version", None),
                "model_load_error": getattr(deterministic_svc, "load_error", None),
                "rollout_percentage": getattr(deterministic_svc, "rollout_percentage", None),
                "portfolio_rollout_percentage": getattr(deterministic_svc, "portfolio_rollout_percentage", None),
                "rollout_allowlist_size": len(getattr(deterministic_svc, "rollout_allowlist", set()) or set()),
                "rollout_blocklist_size": len(getattr(deterministic_svc, "rollout_blocklist", set()) or set()),
                "rollout_dry_run": bool(getattr(deterministic_svc, "rollout_dry_run", False)),
                "calibration_enabled": bool(getattr(deterministic_svc, "calibration_enabled", False)),
                "calibration_slope": getattr(deterministic_svc, "calibration_slope", None),
                "calibration_intercept": getattr(deterministic_svc, "calibration_intercept", None),
                "calibration_report_path": calibration_report_path,
                "calibration_report_exists": calibration_report_diag["exists"],
                "calibration_report_mtime_utc": calibration_report_diag["mtime_utc"],
                "recalibration_plan_path": recalibration_plan_path,
                "recalibration_plan_exists": recalibration_plan_diag["exists"],
                "recalibration_plan_mtime_utc": recalibration_plan_diag["mtime_utc"],
                "calibration_report": calibration_report,
                "artifact_metadata": artifact_metadata,
                "artifact_history": artifact_history,
                "training_recorded_at_utc": training_recorded_at_utc,
                "training_age_hours": training_age_hours,
                "training_max_age_hours": training_max_age_hours,
                "training_fresh": training_fresh,
                "decision_logging": _normalized_decision_logging_health(decision_logger),
                "historical_validation": _historical_validation_status(),
            },
            "request_id": g.request_id,
        }
    )




@api_bp.get("/export-decision-log")
def export_decision_log():
    expected_token = str(current_app.config.get("DAILY_OPS_TOKEN") or "").strip()
    provided_token = str(request.headers.get("X-Daily-Ops-Token") or "").strip()
    if not expected_token or not provided_token or not hmac.compare_digest(provided_token, expected_token):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401

    input_path = current_app.config.get("DECISION_LOG_PATH") or str(decision_events_log_path())
    path = Path(input_path)
    if request.args.get("limit") is not None:
        return jsonify({"error": "bounded export is forbidden", "request_id": g.request_id}), 400
    try:
        state_path = Path(current_app.config.get("DECISION_EXPORT_CONTINUITY_STATE_PATH") or default_continuity_state_path(path))
        bootstrap = (
            str(current_app.config.get("DECISION_EXPORT_CONTINUITY_BOOTSTRAP") or "").lower()
            == "verified_seed_v1"
            or str(request.headers.get("X-Decision-Continuity-Bootstrap") or "").lower()
            == "verified_seed_v1"
        )
        manifest = analyze_decision_log(path, state_path=state_path, bootstrap=bootstrap)
    except ContinuityError as exc:
        return jsonify({"error": exc.status, "request_id": g.request_id}), 409
    except (OSError, ValueError):
        logging.exception("Decision-log completeness analysis failed")
        return jsonify({"error": "decision log integrity failure", "request_id": g.request_id}), 500
    headers = {
        "Content-Type": "application/x-ndjson; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Decision-Log-Path": str(input_path),
        "Content-Length": str(manifest["content_bytes"]),
        "X-Decision-Log-Lines": str(manifest["exported_records"]),
        "X-Decision-Log-Total": str(manifest["source_total_records"]),
        "X-Decision-Log-SHA256": manifest["content_sha256"],
        "X-Decision-Log-Complete": "true",
        "X-Decision-Log-Truncated": "false",
        "X-Decision-Source-Identity": manifest["source_identity"],
        "X-Decision-Ordering-Version": manifest["ordering_version"],
        "X-Decision-Continuity-Status": manifest["continuity"]["status"],
        "X-Decision-Previous-Lines": str(manifest["continuity"]["previous_records"]),
        "X-Decision-Previous-Bytes": str(manifest["continuity"]["previous_bytes"]),
        "X-Decision-Previous-SHA256": manifest["continuity"]["previous_sha256"],
        "X-Decision-Current-Prefix-SHA256": manifest["continuity"]["current_prefix_sha256"],
        "X-Decision-Checkpoint-Advanced": "false",
    }
    return Response(stream_exact_prefix(path, manifest["content_bytes"]), status=200, headers=headers)


@api_bp.get("/export-decision-log-manifest")
def export_decision_log_manifest():
    expected_token = str(current_app.config.get("DAILY_OPS_TOKEN") or "").strip()
    provided_token = str(request.headers.get("X-Daily-Ops-Token") or "").strip()
    if not expected_token or not provided_token or not hmac.compare_digest(provided_token, expected_token):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401
    path = Path(current_app.config.get("DECISION_LOG_PATH") or str(decision_events_log_path()))
    try:
        state_path = Path(current_app.config.get("DECISION_EXPORT_CONTINUITY_STATE_PATH") or default_continuity_state_path(path))
        bootstrap = (
            str(current_app.config.get("DECISION_EXPORT_CONTINUITY_BOOTSTRAP") or "").lower()
            == "verified_seed_v1"
            or str(request.headers.get("X-Decision-Continuity-Bootstrap") or "").lower()
            == "verified_seed_v1"
        )
        return jsonify(analyze_decision_log(path, state_path=state_path, bootstrap=bootstrap))
    except ContinuityError as exc:
        return jsonify({"error": exc.status, "request_id": g.request_id}), 409
    except (OSError, ValueError):
        logging.exception("Decision-log manifest analysis failed")
        return jsonify({"error": "decision log integrity failure", "request_id": g.request_id}), 500


@api_bp.post("/export-decision-log-commit")
def commit_decision_log_export():
    expected_token = str(current_app.config.get("DAILY_OPS_TOKEN") or "").strip()
    provided_token = str(request.headers.get("X-Daily-Ops-Token") or "").strip()
    if not expected_token or not provided_token or not hmac.compare_digest(provided_token, expected_token):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401
    manifest = request.get_json(silent=True)
    if not isinstance(manifest, dict) or manifest.get("pagination_complete") is not True or manifest.get("truncated") is not False or manifest.get("integrity_failures"):
        return jsonify({"error": "incomplete export cannot advance checkpoint", "request_id": g.request_id}), 400
    path = Path(current_app.config.get("DECISION_LOG_PATH") or str(decision_events_log_path()))
    state_path = Path(current_app.config.get("DECISION_EXPORT_CONTINUITY_STATE_PATH") or default_continuity_state_path(path))
    bootstrap = (
        str(current_app.config.get("DECISION_EXPORT_CONTINUITY_BOOTSTRAP") or "").lower()
        == "verified_seed_v1"
        or str(request.headers.get("X-Decision-Continuity-Bootstrap") or "").lower()
        == "verified_seed_v1"
    )
    try:
        continuity = advance_checkpoint(path, manifest, state_path=state_path, bootstrap=bootstrap)
        return jsonify({"continuity": continuity})
    except ContinuityError as exc:
        return jsonify({"error": exc.status, "request_id": g.request_id}), 409

@api_bp.get("/export-production-model")
def export_production_model():
    expected_token = str(current_app.config.get("DAILY_OPS_TOKEN") or "").strip()
    provided_token = str(request.headers.get("X-Daily-Ops-Token") or "").strip()
    if not expected_token or not provided_token or not hmac.compare_digest(provided_token, expected_token):
        return jsonify({"error": "unauthorized", "request_id": g.request_id}), 401

    model_path = Path(
        str(current_app.config.get("DETERMINISTIC_MODEL_PATH") or (resolve_runtime_dir() / "day1_baseline_model.json"))
    )
    if not model_path.exists() or not model_path.is_file():
        return jsonify({"error": "production model not found", "path": str(model_path), "request_id": g.request_id}), 404

    try:
        body = model_path.read_text(encoding="utf-8")
        parsed = json.loads(body)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        logging.exception("Failed to export production model artifact from %s", model_path)
        return jsonify({"error": "production model is not readable JSON", "path": str(model_path), "request_id": g.request_id}), 500

    if not isinstance(parsed, dict):
        return jsonify({"error": "production model must be a JSON object", "path": str(model_path), "request_id": g.request_id}), 500

    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Production-Model-Path": str(model_path),
        "X-Production-Model-Version": str(parsed.get("version") or parsed.get("model_version") or ""),
    }
    return Response(body if body.endswith("\n") else body + "\n", status=200, headers=headers)

@api_bp.get("/decision-log-summary")
def decision_log_summary():
    decision_logger = current_app.extensions.get("decision_logger")
    raw_limit = request.args.get("limit") or "200"
    try:
        limit = max(1, min(int(raw_limit), 1000))
    except ValueError:
        return jsonify({"error": "limit must be an integer", "request_id": g.request_id}), 400

    output_path = (
        getattr(decision_logger, "output_path", None)
        or current_app.config.get("DECISION_LOG_PATH")
        or _runtime_data_path("decision_events.jsonl")
    )
    summary = summarize_decision_events(str(output_path), limit=limit)
    normalized_summary = _normalized_decision_summary(
        summary,
        logging_enabled=bool(getattr(decision_logger, "enabled", False)),
    )

    return jsonify({"data": normalized_summary, "request_id": g.request_id})


@api_bp.get("/decision-outcomes")
def decision_outcomes():
    decision_logger = current_app.extensions.get("decision_logger")
    raw_limit = request.args.get("limit") or "20"
    include_skipped = (request.args.get("include_skipped") or "").strip().lower() == "true"
    decision_source_filter = (request.args.get("decision_source") or "").strip()
    force_live = (request.args.get("force_live") or "").strip().lower() == "true"
    allow_stale_snapshot = (request.args.get("allow_stale_snapshot") or "").strip().lower() == "true"
    if decision_source_filter:
        # Snapshot payload is pre-aggregated and may not match source filtering.
        force_live = True
    try:
        limit = max(1, min(int(raw_limit), 100))
    except ValueError:
        return jsonify({"error": "limit must be an integer", "request_id": g.request_id}), 400

    snapshot_path = current_app.config.get("DECISION_OUTCOMES_SNAPSHOT_PATH") or _runtime_data_path("decision_outcomes_snapshot.json")
    snapshot_max_age_seconds = int(current_app.config.get("DECISION_OUTCOMES_SNAPSHOT_MAX_AGE_SECONDS") or 129600)
    if not force_live:
        snapshot = _load_materialized_outcomes_snapshot(
            str(snapshot_path),
            max_age_seconds=snapshot_max_age_seconds,
            allow_stale=allow_stale_snapshot,
        )
        if snapshot is not None:
            snapshot_data = dict(snapshot["data"] or {})
            if "paper_pnl_by_recommendation" not in snapshot_data:
                snapshot_data["paper_pnl_by_recommendation"] = summarize_paper_pnl_by_action(
                    snapshot_data.get("rows") or []
                )
            if "visible_paper_pnl_by_recommendation" not in snapshot_data:
                snapshot_data["visible_paper_pnl_by_recommendation"] = summarize_paper_pnl_by_action(
                    snapshot_data.get("rows") or []
                )
            return jsonify(
                {
                    "data": {
                        "schema_version": "decision_outcomes.v1",
                        **snapshot_data,
                        "snapshot_source": "materialized_stale" if snapshot["stale"] else "materialized",
                        "snapshot_stale": bool(snapshot["stale"]),
                        "snapshot_computed_at_utc": snapshot["computed_at_utc"],
                        "snapshot_age_seconds": snapshot["age_seconds"],
                    },
                    "request_id": g.request_id,
                }
            )

    output_path = (
        getattr(decision_logger, "output_path", None)
        or current_app.config.get("DECISION_LOG_PATH")
        or _runtime_data_path("decision_events.jsonl")
    )
    raw_read_cap = (
        current_app.config.get("DECISION_OUTCOMES_READ_CAP")
        or os.environ.get("DECISION_OUTCOMES_READ_CAP")
        or 50000
    )
    try:
        read_cap = max(1, int(raw_read_cap))
    except (TypeError, ValueError):
        read_cap = 50000
    history_cache = OutcomeHistoryCache(download=yf.download)
    legacy_lookup_cache: dict[tuple[str, int, int], float | None] = {}
    legacy_lookup_hits = 0
    legacy_lookup_misses = 0

    # Read progressively wider windows so the endpoint can still find older evaluated rows
    # when very recent logs are mostly too fresh for 1D / 5D outcomes.
    read_limit = min(max(limit * 10, 200), read_cap)
    events_read = 0
    all_available_events_read = False
    scan_cap_reached = False
    aggregate_events_available = None
    try:
        with open(output_path, "rb") as event_file:
            aggregate_events_available = sum(1 for _ in event_file)
    except OSError:
        aggregate_events_available = None
    oldest_event_ts_scanned = None
    newest_event_ts_scanned = None
    rows: list[dict[str, Any]] = []
    evaluated_rows: list[dict[str, Any]] = []
    evaluated_rows_1d: list[dict[str, Any]] = []
    evaluated_rows_5d: list[dict[str, Any]] = []
    while True:
        events = read_decision_events(str(output_path), limit=read_limit)
        events_read = len(events)
        all_available_events_read = events_read < read_limit
        event_ts_values = [
            int(event["ts"])
            for event in events
            if isinstance(event, dict) and isinstance(event.get("ts"), int)
        ]
        oldest_event_ts_scanned = min(event_ts_values) if event_ts_values else None
        newest_event_ts_scanned = max(event_ts_values) if event_ts_values else None
        def future_return_lookup(symbol: str, ts: int, days: int) -> float | None:
            nonlocal legacy_lookup_hits, legacy_lookup_misses
            key = (str(symbol).upper(), int(ts), int(days))
            if key in legacy_lookup_cache:
                legacy_lookup_hits += 1
                return legacy_lookup_cache[key]
            legacy_lookup_misses += 1
            try:
                value = _future_return_for_outcomes(symbol, ts, days, history_cache)
            except TypeError:
                value = _future_return_for_outcomes(symbol, ts, days)
            legacy_lookup_cache[key] = value
            return value

        def price_path_lookup(symbol: str, ts: int, days: int) -> list[float]:
            try:
                return _price_path_for_outcomes(symbol, ts, days, history_cache)
            except TypeError:
                return _price_path_for_outcomes(symbol, ts, days)

        def benchmark_return_lookup(ts: int, days: int) -> float | None:
            return future_return_lookup("SPY", ts, days)

        use_history_preload = (
            getattr(_future_return_for_outcomes, "__name__", "") == "_future_return_for_outcomes"
            and getattr(_price_path_for_outcomes, "__name__", "") == "_price_path_for_outcomes"
        )
        if use_history_preload:
            history_cache.preload_events(events)
        rows = evaluate_decision_events(
            events,
            future_return_lookup=future_return_lookup,
            price_path_lookup=price_path_lookup,
            benchmark_return_lookup=benchmark_return_lookup,
        )
        evaluated_rows_1d = rows_with_horizon_return(rows, "1d")
        evaluated_rows_5d = rows_with_horizon_return(rows, "5d")
        evaluated_rows = rows_with_any_horizon_return(rows)
        if decision_source_filter:
            rows = [row for row in rows if str(row.get("decision_source") or "").strip() == decision_source_filter]
            evaluated_rows_1d = rows_with_horizon_return(rows, "1d")
            evaluated_rows_5d = rows_with_horizon_return(rows, "5d")
            evaluated_rows = rows_with_any_horizon_return(rows)
        # Keep widening until we either have enough 5D-evaluable rows or hit the cap.
        # Do not stop early just because 1D rows are available; that can hide older 5D rows.
        scan_cap_reached = read_limit >= read_cap
        if include_skipped or scan_cap_reached or all_available_events_read:
            break
        read_limit = min(read_limit * 2, read_cap)
    used_unevaluated_fallback = False
    actionable_rows_1d = rows_with_horizon_accuracy_outcome(rows, "1d")
    actionable_rows_5d = rows_with_horizon_accuracy_outcome(rows, "5d")
    if include_skipped:
        visible_rows = select_recent_unique_rows(rows, limit=limit)
        visible_rows_1d = select_recent_unique_rows(actionable_rows_1d or rows_with_horizon_return(rows, "1d"), limit=limit, horizon="1d")
        visible_rows_5d = select_recent_unique_rows(actionable_rows_5d or rows_with_horizon_return(rows, "5d"), limit=limit, horizon="5d")
    else:
        visible_rows_1d = select_recent_unique_rows(actionable_rows_1d or evaluated_rows_1d, limit=limit, horizon="1d")
        visible_rows_5d = select_recent_unique_rows(actionable_rows_5d or evaluated_rows_5d, limit=limit, horizon="5d")
        visible_rows = merge_recent_rows(visible_rows_1d, visible_rows_5d, limit=limit)
    if not include_skipped and not visible_rows and rows:
        # If nothing is evaluable yet, return the most recent rows so the UI still shows
        # live decision activity instead of an empty panel.
        visible_rows = select_recent_unique_rows(rows, limit=limit)
        used_unevaluated_fallback = True

    visible_pnl_rows = merge_recent_rows(
        visible_rows_1d,
        visible_rows_5d,
        limit=max(1, len(visible_rows_1d) + len(visible_rows_5d)),
    )
    if not visible_pnl_rows:
        visible_pnl_rows = visible_rows
    aggregate_complete = (
        events_read >= aggregate_events_available
        if aggregate_events_available is not None
        else all_available_events_read
    )
    summary_1d = summarize_outcome_rows(visible_rows_1d)
    summary_5d = summarize_outcome_rows([{**row, "return_1d": row.get("return_5d")} for row in visible_rows_5d])

    return jsonify(
        {
            "data": {
                "schema_version": "decision_outcomes.v1",
                "rows": visible_rows,
                "rows_1d": visible_rows_1d,
                "rows_5d": visible_rows_5d,
                "summary_1d": summary_1d,
                "summary_5d": summary_5d,
                "paper_pnl_by_recommendation": summarize_paper_pnl_by_action(rows),
                "visible_paper_pnl_by_recommendation": summarize_paper_pnl_by_action(
                    visible_pnl_rows
                ),
                "include_skipped": include_skipped,
                "decision_source_filter": decision_source_filter or None,
                "events_read": events_read,
                "rows_scanned": len(rows),
                "aggregate_complete": aggregate_complete,
                "aggregate_events_available": aggregate_events_available,
                "aggregate_events_scanned": events_read,
                "aggregate_scan_cap_reached": scan_cap_reached,
                "aggregate_oldest_event_ts": oldest_event_ts_scanned,
                "evaluated_rows_available": len(evaluated_rows),
                "evaluated_rows_1d_available": len(evaluated_rows_1d),
                "evaluated_rows_5d_available": len(evaluated_rows_5d),
                "used_unevaluated_fallback": used_unevaluated_fallback,
                "oldest_event_ts_scanned": oldest_event_ts_scanned,
                "newest_event_ts_scanned": newest_event_ts_scanned,
                "read_cap": read_cap,
                "scan_cap_reached": scan_cap_reached,
                "all_available_events_read": all_available_events_read,
                **history_cache.diagnostics_payload(),
                "lookup_cache_hits": history_cache.diagnostics.history_cache_hits + legacy_lookup_hits,
                "lookup_cache_misses": history_cache.diagnostics.history_cache_misses + legacy_lookup_misses,
                "lookup_cache_size": history_cache.cache_size + len(legacy_lookup_cache),
                "lookup_errors": history_cache.diagnostics.history_download_errors,
                "snapshot_source": "live",
                "snapshot_computed_at_utc": None,
                "snapshot_age_seconds": None,
            },
            "request_id": g.request_id,
        }
    )


@api_bp.get("/wells-picks")
def wells_picks():
    svc = current_app.extensions["market_data_service"]
    return jsonify({"items": svc.get_wells_picks(), "request_id": g.request_id})


def _price_path_for_outcomes(
    symbol: str,
    start_ts: int,
    days: int,
    history_cache: OutcomeHistoryCache | None = None,
) -> list[float]:
    if history_cache is not None:
        return history_cache.price_path(symbol, start_ts, days)
    start_dt = datetime.fromtimestamp(int(start_ts), tz=timezone.utc)
    now_utc = datetime.now(timezone.utc)
    if start_dt >= now_utc:
        return []
    if start_dt + timedelta(days=days) > now_utc:
        return []

    end_dt = start_dt + timedelta(days=max(days + 3, 7))
    safe_end_dt = min(end_dt, now_utc + timedelta(days=1))
    try:
        history = yf.download(
            symbol,
            start=start_dt.strftime("%Y-%m-%d"),
            end=safe_end_dt.strftime("%Y-%m-%d"),
            interval="1d",
            progress=False,
            auto_adjust=False,
        )
    except Exception:  # noqa: BLE001
        return []
    return close_values(history)


def _future_return_for_outcomes(
    symbol: str,
    start_ts: int,
    days: int,
    history_cache: OutcomeHistoryCache | None = None,
) -> float | None:
    if history_cache is not None:
        return history_cache.future_return(symbol, start_ts, days)
    start_dt = datetime.fromtimestamp(int(start_ts), tz=timezone.utc)
    now_utc = datetime.now(timezone.utc)
    # Skip network calls when event time is too recent (or future) to have realized horizon returns.
    if start_dt >= now_utc:
        return None
    if start_dt + timedelta(days=days) > now_utc:
        return None

    end_dt = start_dt + timedelta(days=max(days + 3, 7))
    safe_end_dt = min(end_dt, now_utc + timedelta(days=1))
    try:
        history = yf.download(
            symbol,
            start=start_dt.strftime("%Y-%m-%d"),
            end=safe_end_dt.strftime("%Y-%m-%d"),
            interval="1d",
            progress=False,
            auto_adjust=False,
        )
    except Exception:  # noqa: BLE001
        return None
    closes = close_values(history)
    if len(closes) <= days:
        return None
    start_price = float(closes[0])
    end_price = float(closes[days])
    if start_price == 0:
        return None
    return round((end_price - start_price) / start_price, 4)
