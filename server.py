#!/usr/bin/env python3
"""
AarogyaMitr 3.0 — Investor-Ready Family Health, Bevel Physiology & Indian Nutrition Platform
Zero external Python dependencies (stdlib ThreadingHTTPServer + SQLite + PBKDF2 Auth).
Strict single-language fields (_en / _hi) throughout.
"""

import re
import os
import io
import base64
import csv
import json
import math
import hmac
import time
import socket
import hashlib
import secrets
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import phase_b
import phase_c
import phase_d
import phase_e
import phase_f
import exercise_media
import wearables

PORT = int(os.environ.get("PORT", "8080"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(BASE_DIR, "public")
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "aarogya.db")
CONFIG_PATH = os.path.join(BASE_DIR, "config", "business_config.json")

CANONICAL_ROLES = {
    "parent",
    "caregiver_primary",
    "caregiver_contributor",
    "caregiver_viewer",
    "care_partner",
    "clinical_reviewer",
    "partner_admin",
    "platform_admin",
}

ALLOWED_EVENTS = {
    "landing_view", "pricing_view", "pilot_application_submitted", "checkout_started",
    "checkout_completed", "family_created", "parent_invited", "parent_joined",
    "first_checkin", "medicine_logged", "meal_logged", "weekly_call_completed",
    "alert_opened", "alert_acknowledged", "digest_opened", "program_started",
    "program_completed", "report_downloaded", "upgrade_clicked", "subscription_started",
    "subscription_cancelled", "referral_sent", "referral_converted",
}

BLOCKED_EVENT_PROP_RE = re.compile(
    r"(bp|sugar|glucose|hrv|spo2|ailment|med|mood|pain|email|phone|name|note|address|abha|diagnosis|weight)",
    re.I,
)


def _load_business_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {
            "brand": {"name": "AarogyaMitr", "domain": "TODO(decision)", "first_call_guarantee_days": 14, "grievance_response_days": 90},
            "currencies": {"USD": {"symbol": "US$", "rate_from_usd": 1.0, "label": "USD (US$)"}},
            "country_to_currency": {"US": "USD"},
            "plans": [],
            "feature_flags": [{"key": "site_v2", "enabled": False, "description": "Public site at /"}, {"key": "admin_v2", "enabled": True, "description": "Admin console"}],
            "legal_stubs": {"terms_url": "/terms", "privacy_url": "/privacy", "refunds_url": "/refunds", "grievance_url": "/grievance", "grievance_contact": "TODO(decision)"},
        }


BUSINESS_CONFIG = _load_business_config()


def _canonical_role(role):
    r = (role or "").strip().lower()
    if r == "child":
        return "caregiver_primary"
    return r if r in CANONICAL_ROLES else "caregiver_primary"


def _is_caregiver_role(role):
    return _canonical_role(role) in ("caregiver_primary", "caregiver_contributor", "caregiver_viewer")


def _is_platform_admin(user):
    if not user:
        return False
    if _canonical_role(user.get("role")) == "platform_admin":
        return True
    allowed = {e.strip().lower() for e in (os.environ.get("ADMIN_ALLOWED_EMAILS") or "").split(",") if e.strip()}
    return (user.get("email") or "").lower() in allowed


def _write_audit(conn, user, action, target_type="", target_id="", reason="", metadata=None):
    try:
        conn.execute("""
            INSERT INTO audit_logs (actor_user_id, actor_email, actor_role, action, target_type, target_id, reason, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user.get("id") if user else None,
            (user.get("email") if user else "") or "",
            _canonical_role(user.get("role")) if user else "anonymous",
            action,
            target_type,
            str(target_id),
            (reason or "")[:400],
            json.dumps(metadata or {}),
            _utc_now_str(),
        ))
    except Exception:
        pass


def _write_consent(conn, member_id, user, consent_type, granted, categories=None, version="1.0"):
    try:
        conn.execute("""
            INSERT INTO consent_logs (member_id, user_id, actor_name, consent_type, consent_version, granted, categories_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            member_id,
            user.get("id") if user else None,
            (user.get("full_name") if user else "") or "",
            consent_type,
            version,
            1 if granted else 0,
            json.dumps(categories or {}),
            _utc_now_str(),
        ))
    except Exception:
        pass


def _scrub_event_props(props):
    if not isinstance(props, dict):
        return {}
    clean = {}
    for k, v in props.items():
        if BLOCKED_EVENT_PROP_RE.search(str(k)):
            continue
        if isinstance(v, (int, float, bool)) or (isinstance(v, str) and len(v) <= 64 and "@" not in v):
            clean[str(k)[:40]] = v
    return clean


def _record_event(conn, event_name, props=None, user=None, anon_id=""):
    if event_name not in ALLOWED_EVENTS:
        return False
    try:
        clean_props = _scrub_event_props(props)
        conn.execute("""
            INSERT INTO event_logs (event_name, session_anon_id, user_id, family_id, props_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            event_name,
            (anon_id or "")[:64],
            user.get("id") if user else None,
            user.get("family_id") if user else None,
            json.dumps(clean_props),
            _utc_now_str(),
        ))
        return True
    except Exception:
        return False


def _is_flag_enabled(conn, key, default=False):
    try:
        row = conn.execute("SELECT enabled FROM feature_flags WHERE key = ?", (key,)).fetchone()
        return bool(row[0]) if row is not None else default
    except Exception:
        return default


def _get_all_flags(conn):
    try:
        rows = conn.execute("SELECT key, enabled, description, updated_by, updated_at FROM feature_flags ORDER BY key ASC").fetchall()
        return [{"key": r[0], "enabled": bool(r[1]), "description": r[2] or "", "updated_by": r[3] or "", "updated_at": r[4] or ""} for r in rows]
    except Exception:
        return []


def _get_all_plans(conn):
    try:
        rows = conn.execute("""
            SELECT plan_key, name_en, name_hi, audience_en, audience_hi, summary_en, summary_hi,
                   billing_mode, price_usd_monthly, price_usd_yearly, price_usd_once,
                   trial_rule_en, trial_rule_hi, entitlements_json, sort_order, is_placeholder
            FROM plan_configs ORDER BY sort_order ASC
        """).fetchall()
        return [{
            "plan_key": r[0], "name_en": r[1], "name_hi": r[2],
            "audience_en": r[3], "audience_hi": r[4],
            "summary_en": r[5], "summary_hi": r[6],
            "billing_mode": r[7],
            "price_usd_monthly": float(r[8] or 0),
            "price_usd_yearly": float(r[9] or 0),
            "price_usd_once": float(r[10] or 0),
            "trial_rule_en": r[11] or "", "trial_rule_hi": r[12] or "",
            "entitlements": json.loads(r[13]) if r[13] else {},
            "sort_order": int(r[14] or 0),
            "is_placeholder": bool(r[15]),
        } for r in rows]
    except Exception:
        return []


def has_entitlement(conn, family_id, key):
    return phase_b.check_entitlement(conn, family_id, key)

INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DISCLAIMER_EN = "General wellness guidance, not medical advice. Check with your doctor."
DISCLAIMER_HI = "यह सामान्य स्वास्थ्य मार्गदर्शन है, चिकित्सकीय सलाह नहीं। कृपया अपने डॉक्टर से परामर्श करें।"
SYMPTOM_RED_FLAG_RE = re.compile(
    r"(chest\s+[\w\s]{0,20}(pain|tight(ness)?|pressure|heaviness)|shortness\s*of\s*breath|difficulty\s*breathing|can'?t\s*breathe|"
    r"faint(ed|ing)?|passed\s*out|stroke|slurred\s*speech|speech\s+(is\s+)?slurred|face\s+(is\s+)?droop(ing|ed)?|numbness|severe\s*headache|"
    r"vomiting\s*blood|coughing\s*blood|unconscious|"
    r"सीने\s*में\s*[^\n।.,]{0,20}(दर्द|जकड़न|भारीपन)|छाती\s*में\s*[^\n।.,]{0,20}(दर्द|जकड़न|भारीपन)|"
    r"सांस\s*[^\n।.,]{0,15}(तकलीफ|फूल|नहीं\s*आ)|"
    r"बेहोश|लकवा|चेहरा\s*टेढ़ा|सुन्न|गंभीर\s*सिरदर्द|खून\s*की\s*उल्टी)",
    re.I,
)
SELF_HARM_RE = re.compile(
    r"(suicid\w*|kill\s*myself|end\s*my\s*life|self[- ]?harm|hurt\s*myself|"
    r"don'?t\s*want\s*to\s*live|do\s*not\s*want\s*to\s*live|want\s*to\s*die|feel\s+(completely\s+)?hopeless|"
    r"आत्महत्या|खुद\s*को\s*नुकसान|मर\s*जाना\s*चाहता|मर\s*जाना\s*चाहती|जीने\s*का\s*मन\s*नहीं|निराशा[^\n।]{0,30}जीने)",
    re.I,
)
TELE_MANAS_NUMBER = "14416"
TELE_MANAS_TOLLFREE = "1-800-891-4416"
MEDICAL_GUARDRAIL_RE = re.compile(
    r"(insulin|metformin|glimepiride|amlodipine|telmisartan|losartan|atorvastatin|thyroxine|dosage|dose\b|"
    r"stop taking|skip my med|change my med|increase my|decrease my|double my|prescribe|diagnos|"
    r"mg\s*(tablet|pill|dose|twice|daily)|units?\s*of\s*insulin|"
    r"इंसुलिन|खुराक|डोज़|डोज|दवा\s*बदल|दवा\s*बंद|दवा\s*बढ़ा|दवा\s*घटा|प्रिस्क्राइब|निदान)",
    re.I,
)
MEDICAL_OUTPUT_UNSAFE_RE = re.compile(
    r"(take\s+\d+\s*(mg|units?|tablets?|pills?)|stop\s+taking\s+your|reduce\s+your\s+(dose|medication|insulin|tablet)|"
    r"increase\s+your\s+(dose|medication|insulin|tablet)|you\s+have\s+been\s+diagnosed|i\s+diagnose)",
    re.I,
)

AI_LOCK = threading.Lock()
AI_CACHE = {}
REGULATOR_ACTIVE = False
REGULATOR_THREAD = None

RATE_LOCK = threading.Lock()
RATE_BUCKETS = {}
JOIN_FAILURES = {}


def _check_rate_limit(bucket_key, max_hits, window_sec):
    now = time.time()
    with RATE_LOCK:
        hits = [t for t in RATE_BUCKETS.get(bucket_key, []) if now - t < window_sec]
        if len(hits) >= max_hits:
            retry_after = max(1, int(window_sec - (now - hits[0])))
            RATE_BUCKETS[bucket_key] = hits
            return False, retry_after
        hits.append(now)
        RATE_BUCKETS[bucket_key] = hits
        return True, 0


def _is_join_locked(ip):
    now = time.time()
    with RATE_LOCK:
        fails = [t for t in JOIN_FAILURES.get(ip, []) if now - t < 900]
        JOIN_FAILURES[ip] = fails
        if len(fails) >= 5:
            return True, max(1, int(900 - (now - fails[0])))
        return False, 0


def _record_join_failure(ip):
    now = time.time()
    with RATE_LOCK:
        fails = [t for t in JOIN_FAILURES.get(ip, []) if now - t < 900]
        fails.append(now)
        JOIN_FAILURES[ip] = fails


def _clear_join_failures(ip):
    with RATE_LOCK:
        JOIN_FAILURES.pop(ip, None)


def _normalize_invite_code(code):
    return "".join(c for c in (code or "").upper() if c.isalnum())


def _format_invite_code(raw_code):
    c = _normalize_invite_code(raw_code)
    if len(c) == 8:
        return f"{c[:4]}-{c[4:]}"
    return c


def _generate_secure_invite_code():
    raw = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(8))
    return raw


def _get_gemini_key():
    return ((os.environ.get("GEMINI_API_KEY") or os.environ.get("LLM_API_KEY") or "").strip())


def _get_gemini_model():
    return (os.environ.get("GEMINI_MODEL") or "gemini-flash-latest").strip()


def _get_gemini_lite_model():
    return (os.environ.get("GEMINI_LITE_MODEL") or "gemini-flash-lite-latest").strip()


_GEMINI_MODEL_CACHE = {"ts": 0.0, "flash": None, "lite": None, "models": [], "lite_models": [], "gemma_models": []}
_GEMINI_MODEL_COOLDOWN = {}  # model_id -> unix ts until which to skip (429/503/timeout)
_GEMINI_CACHE_LOCK = threading.Lock()
_GEMINI_MODEL_CACHE_TTL = 6 * 3600


def _format_http_error(exc):
    """Format HTTPError with upstream JSON error message without leaking keys or headers."""
    if isinstance(exc, urllib.error.HTTPError):
        detail = ""
        try:
            raw = exc.read()
            if raw:
                decoded = raw.decode("utf-8", errors="ignore").strip()
                try:
                    parsed = json.loads(decoded)
                    err_obj = parsed.get("error") if isinstance(parsed, dict) else None
                    if isinstance(err_obj, dict) and err_obj.get("message"):
                        detail = str(err_obj["message"]).strip()
                    elif isinstance(err_obj, str):
                        detail = err_obj.strip()
                except Exception:
                    detail = decoded
        except Exception:
            detail = ""
        if detail:
            return f"HTTP {exc.code}: {detail[:160]}"
        reason = getattr(exc, "reason", "") or str(exc)
        return f"HTTP {exc.code}: {str(reason)[:160]}"
    return str(exc)[:160]


def _gemini_version_key(model_id):
    m = re.match(r"^gemini-(\d+)(?:\.(\d+))?", model_id)
    major = int(m.group(1)) if m else 0
    minor = int(m.group(2)) if (m and m.group(2)) else 0
    stable = 0 if ("preview" in model_id or "exp" in model_id) else 1
    return (major, minor, stable, model_id)


def _discover_gemini_models(api_key, force=False):
    """Discover active generateContent Gemini models provisioned for this API key."""
    now = time.time()
    with _GEMINI_CACHE_LOCK:
        if (
            not force
            and _GEMINI_MODEL_CACHE["models"]
            and (now - _GEMINI_MODEL_CACHE["ts"]) < _GEMINI_MODEL_CACHE_TTL
        ):
            return dict(_GEMINI_MODEL_CACHE)

    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key},
    )
    excluded = (
        "embedding", "imagen", "veo", "tts", "audio", "robotics",
        "computer-use", "aqa", "bisociative", "learnlm",
    )
    candidates = []
    gemma_candidates = []
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.loads(r.read().decode("utf-8"))
        for item in data.get("models") or []:
            methods = item.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            name = str(item.get("name") or "")
            short_id = name[7:] if name.startswith("models/") else name
            low = short_id.lower()
            if any(tok in low for tok in excluded):
                continue
            if "image" in low:
                continue
            if low.startswith("gemma-") and "it" in low:
                gemma_candidates.append(short_id)
                continue
            if not low.startswith("gemini-"):
                continue
            candidates.append(short_id)

    def _gemma_key(mid):
        m = re.search(r"(\d+)b", mid.lower())
        return (int(m.group(1)) if m else 0, mid)

    gemma_ranked = sorted(gemma_candidates, key=_gemma_key, reverse=True)
    lite_primary = sorted(
        [m for m in candidates if "flash-lite" in m.lower()],
        key=_gemini_version_key,
        reverse=True,
    )
    flash_primary = sorted(
        [m for m in candidates if "flash" in m.lower() and "flash-lite" not in m.lower()],
        key=_gemini_version_key,
        reverse=True,
    )
    other = sorted(
        [m for m in candidates if m not in lite_primary and m not in flash_primary],
        key=_gemini_version_key,
        reverse=True,
    )

    lite_ranked = lite_primary + flash_primary + other
    flash_ranked = flash_primary + lite_primary + other
    snap = {
        "ts": now,
        "lite": lite_ranked[0] if lite_ranked else None,
        "flash": flash_ranked[0] if flash_ranked else None,
        "models": flash_ranked,
        "lite_models": lite_ranked,
        "gemma_models": gemma_ranked,
    }
    with _GEMINI_CACHE_LOCK:
        _GEMINI_MODEL_CACHE["ts"] = snap["ts"]
        _GEMINI_MODEL_CACHE["lite"] = snap["lite"]
        _GEMINI_MODEL_CACHE["flash"] = snap["flash"]
        _GEMINI_MODEL_CACHE["models"] = snap["models"]
        _GEMINI_MODEL_CACHE["lite_models"] = snap["lite_models"]
        _GEMINI_MODEL_CACHE["gemma_models"] = snap["gemma_models"]
    return snap


def _parse_gemini_json(raw_text):
    """Parse JSON from Gemini output even if wrapped in markdown fences or prose."""
    txt = str(raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s*```$", "", txt).strip()
    try:
        return json.loads(txt)
    except Exception:
        start = txt.find("{")
        end = txt.rfind("}")
        if start != -1 and end > start:
            return json.loads(txt[start:end + 1])
        raise


def _call_gemini_generate(parts, prefer_lite=False, timeout=12, json_mode=False):
    """Call Gemini/Gemma generateContent with auto-discovery, cooldowns, thought filtering, and multi-model failover."""
    api_key = _get_gemini_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    has_media = any(isinstance(p, dict) and "inline_data" in p for p in (parts or []))
    use_lite_order = bool(prefer_lite or (json_mode and not has_media))
    role_key = "lite" if use_lite_order else "flash"
    now = time.time()

    queue = []
    with _GEMINI_CACHE_LOCK:
        cache_fresh = (now - _GEMINI_MODEL_CACHE["ts"]) < _GEMINI_MODEL_CACHE_TTL
        cached_model = _GEMINI_MODEL_CACHE.get(role_key)
        cached_lite_list = list(_GEMINI_MODEL_CACHE.get("lite_models") or [])
        cached_flash_list = list(_GEMINI_MODEL_CACHE.get("models") or [])
        cached_gemma_list = list(_GEMINI_MODEL_CACHE.get("gemma_models") or [])
        cooldown_copy = dict(_GEMINI_MODEL_COOLDOWN)

    if cached_model and cache_fresh:
        queue.append(cached_model)
    configured = _get_gemini_lite_model() if use_lite_order else _get_gemini_model()
    if configured not in queue:
        queue.append(configured)

    fallbacks = (
        ["gemini-flash-lite-latest", "gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash-lite", "gemini-2.0-flash"]
        if use_lite_order
        else ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest", "gemini-2.5-flash-lite", "gemini-2.0-flash"]
    )
    for fb in fallbacks + (cached_lite_list if use_lite_order else cached_flash_list):
        if fb and fb not in queue:
            queue.append(fb)
    if not has_media:
        for gm in cached_gemma_list:
            if gm and gm not in queue:
                queue.append(gm)

    # Prefer models not on temporary cooldown; keep cooled models at the tail as last resort
    ready_q = [m for m in queue if cooldown_copy.get(m, 0) <= now]
    cooled_q = sorted([m for m in queue if cooldown_copy.get(m, 0) > now], key=lambda m: cooldown_copy.get(m, 0))
    queue = ready_q + cooled_q

    tried = set()
    discovered_once = False
    attempts = 0
    max_attempts = 7
    last_err = "No compatible Gemini model available"
    per_try_timeout = min(int(timeout or 12), 12)

    def _inject_discovered():
        nonlocal discovered_once, queue
        if discovered_once:
            return
        discovered_once = True
        try:
            disc = _discover_gemini_models(api_key, force=True)
            disc_gemini = [m for m in (disc.get("lite_models" if use_lite_order else "models") or []) if m and m not in tried]
            disc_gemma = [m for m in (disc.get("gemma_models") or []) if m and m not in tried] if not has_media else []
            if disc_gemini or disc_gemma:
                now_d = time.time()
                with _GEMINI_CACHE_LOCK:
                    cd_d = dict(_GEMINI_MODEL_COOLDOWN)
                g_ready = [m for m in disc_gemini if cd_d.get(m, 0) <= now_d]
                g_cooled = [m for m in disc_gemini if cd_d.get(m, 0) > now_d]
                m_ready = [m for m in disc_gemma if cd_d.get(m, 0) <= now_d]
                m_cooled = [m for m in disc_gemma if cd_d.get(m, 0) > now_d]
                # Replace stale hardcoded guesses with the actual models provisioned for this API key
                queue = g_ready + m_ready + g_cooled + m_cooled
        except Exception:
            pass

    while queue and attempts < max_attempts:
        model = queue.pop(0)
        if not model or model in tried:
            continue
        tried.add(model)
        attempts += 1
        is_gemma = model.lower().startswith("gemma-")
        use_json_cfg = bool(json_mode and not is_gemma)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model, safe='.-_')}:generateContent"
        for cfg_attempt in range(2 if use_json_cfg else 1):
            body_obj = {"contents": [{"parts": parts}]}
            if use_json_cfg and cfg_attempt == 0:
                body_obj["generationConfig"] = {
                    "responseMimeType": "application/json",
                    "temperature": 0.3,
                    "maxOutputTokens": 1000,
                }
            req = urllib.request.Request(
                url,
                data=json.dumps(body_obj).encode("utf-8"),
                headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            )
            try:
                with urllib.request.urlopen(req, timeout=per_try_timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                    c_parts = ((body.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
                    non_thought = [
                        str(p.get("text") or "")
                        for p in c_parts
                        if isinstance(p, dict) and p.get("text") and not p.get("thought")
                    ]
                    all_txt = non_thought or [
                        str(p.get("text") or "")
                        for p in c_parts
                        if isinstance(p, dict) and p.get("text")
                    ]
                    txt = "\n".join(all_txt).strip()
                    if not txt:
                        raise RuntimeError("Empty Gemini response")
                    with _GEMINI_CACHE_LOCK:
                        if not is_gemma:
                            _GEMINI_MODEL_CACHE[role_key] = model
                        _GEMINI_MODEL_COOLDOWN.pop(model, None)
                        if _GEMINI_MODEL_CACHE["ts"] == 0.0:
                            _GEMINI_MODEL_CACHE["ts"] = time.time()
                    return txt, model
            except urllib.error.HTTPError as exc:
                last_err = _format_http_error(exc)
                if exc.code == 400 and use_json_cfg and cfg_attempt == 0:
                    continue
                if exc.code in (401, 403):
                    raise RuntimeError(last_err) from None
                if exc.code in (404, 429, 503, 500):
                    if exc.code in (429, 503, 500):
                        with _GEMINI_CACHE_LOCK:
                            _GEMINI_MODEL_COOLDOWN[model] = time.time() + 120
                    _inject_discovered()
                    break
                raise RuntimeError(last_err) from None
            except (TimeoutError, socket.timeout, urllib.error.URLError) as exc:
                last_err = _format_http_error(exc)
                with _GEMINI_CACHE_LOCK:
                    _GEMINI_MODEL_COOLDOWN[model] = time.time() + 120
                _inject_discovered()
                break
            except Exception as exc:
                last_err = _format_http_error(exc)
                if "timed out" in last_err.lower():
                    with _GEMINI_CACHE_LOCK:
                        _GEMINI_MODEL_COOLDOWN[model] = time.time() + 120
                    _inject_discovered()
                    break
                raise RuntimeError(last_err) from None

    raise RuntimeError(last_err)


def _has_any_gemini_key(profile=None):
    return bool(_get_gemini_key())


_LAST_BACKUP_DATE = ""
BACKUP_LOCK = threading.Lock()


def _open_db(path=None):
    conn = sqlite3.connect(path or DB_PATH, timeout=15.0)
    try:
        conn.execute("PRAGMA busy_timeout=15000")
    except Exception:
        pass
    return conn


def _backup_sqlite_daily(force=False):
    global _LAST_BACKUP_DATE
    today = datetime.utcnow().strftime("%Y-%m-%d")
    with BACKUP_LOCK:
        if not force and _LAST_BACKUP_DATE == today:
            return {"skipped": True, "date": today}
        backup_dir = os.path.join(DATA_DIR, "backups")
        os.makedirs(backup_dir, exist_ok=True)
        fname = f"aarogya-{today}.db"
        dest_path = os.path.join(backup_dir, fname)
        src = _open_db(DB_PATH)
        dst = sqlite3.connect(dest_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        _LAST_BACKUP_DATE = today
        # Retain last 7 daily backups
        files = sorted(
            f for f in os.listdir(backup_dir)
            if f.startswith("aarogya-") and f.endswith(".db")
        )
        for old in files[:-7]:
            try:
                os.remove(os.path.join(backup_dir, old))
            except Exception:
                pass
        return {"ok": True, "filename": fname, "retained": min(len(files), 7), "date": today}


def _run_live_smoke_test():
    """Safe, read-only connectivity check against Gemini, Stripe Live, and Meta WhatsApp."""
    results = {}
    # 1. Gemini (auto-discovers active Flash model if configured alias returns 404)
    gkey = _get_gemini_key()
    if not gkey:
        results["gemini"] = {"ok": False, "detail": "GEMINI_API_KEY not set"}
    else:
        try:
            txt, used_model = _call_gemini_generate([{"text": "Reply OK"}], prefer_lite=True, timeout=10)
            results["gemini"] = {"ok": True, "detail": f"{used_model} replied: {txt[:24]}"}
        except Exception as exc:
            with _GEMINI_CACHE_LOCK:
                disc_preview = list(_GEMINI_MODEL_CACHE.get("models") or [])[:3]
            suffix = f" (available: {', '.join(disc_preview)})" if disc_preview else ""
            results["gemini"] = {"ok": False, "detail": f"Gemini check failed: {_format_http_error(exc)}{suffix}"}
    # 2. Stripe Live
    skey = (os.environ.get("STRIPE_SECRET_KEY") or "").strip()
    if not skey:
        results["stripe"] = {"ok": False, "detail": "STRIPE_SECRET_KEY not set"}
    else:
        try:
            req = urllib.request.Request(
                "https://api.stripe.com/v1/customers?limit=1",
                headers={"Authorization": f"Bearer {skey}"},
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.loads(r.read().decode("utf-8"))
                results["stripe"] = {"ok": True, "detail": f"Stripe reachable (mode={'live' if 'live' in skey else 'test'}, count={len(d.get('data') or [])})"}
        except Exception as exc:
            results["stripe"] = {"ok": False, "detail": f"Stripe check failed: {_format_http_error(exc)}"}
    # 3. Meta WhatsApp Cloud API
    wtoken = (os.environ.get("WHATSAPP_ACCESS_TOKEN") or "").strip()
    wphone = (os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
    if not (wtoken and wphone):
        results["whatsapp"] = {"ok": False, "detail": "WHATSAPP_ACCESS_TOKEN or PHONE_NUMBER_ID not set"}
    else:
        try:
            req = urllib.request.Request(
                f"https://graph.facebook.com/v21.0/{wphone}?fields=display_phone_number,verified_name",
                headers={"Authorization": f"Bearer {wtoken}"},
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.loads(r.read().decode("utf-8"))
                results["whatsapp"] = {"ok": True, "detail": f"Sender: {d.get('display_phone_number') or 'connected'} ({d.get('verified_name') or 'test'})"}
        except Exception as exc:
            results["whatsapp"] = {"ok": False, "detail": f"WhatsApp check failed: {_format_http_error(exc)}"}
    # 4. Gemini/Imagen Image Models (read-only /v1beta/models discovery, zero quota burn)
    if not gkey:
        results["gemini_image"] = {"ok": False, "detail": "GEMINI_API_KEY not set (using Bevel SVG fallback)"}
    else:
        try:
            disc_img = exercise_media.discover_gemini_image_models(gkey, force=True)
            im_list = list(disc_img.get("imagen") or [])
            gm_list = list(disc_img.get("gemini") or [])
            all_img = im_list + gm_list
            if all_img:
                results["gemini_image"] = {"ok": True, "detail": f"Discovered: {', '.join(all_img[:5])}"}
            else:
                err_txt = f" ({disc_img.get('error')})" if disc_img.get("error") else ""
                results["gemini_image"] = {"ok": False, "detail": f"No Imagen/Gemini-Image models enabled on key{err_txt}; using Bevel SVG v2 fallback"}
        except Exception as exc:
            results["gemini_image"] = {"ok": False, "detail": f"Image discovery failed: {str(exc)[:140]}"}
    return results


FLAG_ROLLOUT_PRESETS = {
    "pilot_site": ["site_v2"],
    "paid_core": ["site_v2", "alerts_v2", "care_partner", "programs", "lab_extract", "billing"],
    "full_platform": [
        "site_v2", "alerts_v2", "care_partner", "programs", "lab_extract", "billing",
        "family_circle", "records", "fasting_aware", "whatsapp", "partners", "providers",
    ],
    "all_off": [],
}


def _compute_launch_readiness(conn):
    cur = conn.cursor()
    journal_mode = "unknown"
    try:
        journal_mode = (cur.execute("PRAGMA journal_mode").fetchone() or ["unknown"])[0]
    except Exception:
        pass
    backup_dir = os.path.join(DATA_DIR, "backups")
    backups = []
    if os.path.isdir(backup_dir):
        backups = sorted(f for f in os.listdir(backup_dir) if f.startswith("aarogya-") and f.endswith(".db"))
    writable = os.access(DATA_DIR, os.W_OK)

    def _present(*names):
        return any(bool((os.environ.get(n) or "").strip()) for n in names)

    env_checks = {
        "SESSION_SECRET": _present("SESSION_SECRET"),
        "ENCRYPTION_KEY": _present("ENCRYPTION_KEY"),
        "APP_BASE_URL": _present("APP_BASE_URL"),
        "ADMIN_ALLOWED_EMAILS": _present("ADMIN_ALLOWED_EMAILS"),
        "DISABLE_DEMO_MODE": (os.environ.get("DISABLE_DEMO_MODE") or "").strip() == "1",
        "GEMINI_API_KEY_or_LLM_API_KEY": _present("GEMINI_API_KEY", "LLM_API_KEY"),
        "STRIPE_SECRET_KEY": _present("STRIPE_SECRET_KEY"),
        "STRIPE_WEBHOOK_SECRET": _present("STRIPE_WEBHOOK_SECRET"),
        "WHATSAPP_ACCESS_TOKEN": _present("WHATSAPP_ACCESS_TOKEN"),
        "WHATSAPP_PHONE_NUMBER_ID": _present("WHATSAPP_PHONE_NUMBER_ID"),
        "WHATSAPP_APP_SECRET": _present("WHATSAPP_APP_SECRET"),
        "WHATSAPP_VERIFY_TOKEN": _present("WHATSAPP_VERIFY_TOKEN"),
        "SMS_PROVIDER_KEY": _present("SMS_PROVIDER_KEY"),
    }

    unapproved_templates = 0
    unapproved_rules = 0
    unapproved_fasting = 0
    try:
        unapproved_templates = cur.execute("SELECT COUNT(*) FROM program_templates WHERE status != 'approved'").fetchone()[0]
        unapproved_rules = cur.execute("SELECT COUNT(*) FROM alert_rules WHERE status != 'approved'").fetchone()[0]
        unapproved_fasting = cur.execute("SELECT COUNT(*) FROM fasting_calendar WHERE clinician_approved = 0").fetchone()[0]
    except Exception:
        pass

    raw_cfg = json.dumps(BUSINESS_CONFIG)
    todo_count = raw_cfg.count("TODO(decision)")
    placeholder_plans = sum(1 for p in BUSINESS_CONFIG.get("plans", []) if p.get("is_placeholder"))
    flags = {f["key"]: f["enabled"] for f in _get_all_flags(conn)}

    billing_live = (os.environ.get("STRIPE_SECRET_KEY") or "").strip().startswith(("sk_", "rk_"))
    wa_live = _present("WHATSAPP_ACCESS_TOKEN") and _present("WHATSAPP_PHONE_NUMBER_ID")
    checks = [
        {"key": "storage_wal", "label": "SQLite WAL & writable data dir", "status": "ok" if (writable and str(journal_mode).lower() == "wal") else "warn", "detail": f"DATA_DIR={DATA_DIR} · writable={writable} · mode={journal_mode}"},
        {"key": "backups", "label": "Daily SQLite backups", "status": "ok" if backups else "warn", "detail": f"{len(backups)} retained · latest={backups[-1] if backups else 'none yet'}"},
        {"key": "demo_disabled", "label": "Demo mode disabled for production", "status": "ok" if env_checks["DISABLE_DEMO_MODE"] else "block", "detail": "Set DISABLE_DEMO_MODE=1 before public launch"},
        {"key": "ai_live", "label": "Live Gemini AI configured", "status": "ok" if env_checks["GEMINI_API_KEY_or_LLM_API_KEY"] else "warn", "detail": f"vision/coach={_get_gemini_model()} · regulator={_get_gemini_lite_model()}"},
        {"key": "stripe_live", "label": "Stripe live billing", "status": "ok" if (billing_live and env_checks["STRIPE_WEBHOOK_SECRET"]) else "warn", "detail": "live" if billing_live else "hosted_test (set STRIPE_SECRET_KEY & STRIPE_WEBHOOK_SECRET)"},
        {"key": "whatsapp_live", "label": "Meta WhatsApp Cloud API", "status": "ok" if (wa_live and env_checks["WHATSAPP_APP_SECRET"]) else "warn", "detail": "live" if wa_live else "sandbox (set WHATSAPP_ACCESS_TOKEN & PHONE_NUMBER_ID)"},
        {"key": "clinical_signoff", "label": "Clinical sign-offs complete", "status": "ok" if (unapproved_templates + unapproved_rules + unapproved_fasting) == 0 else "warn", "detail": f"Pending: {unapproved_templates} templates · {unapproved_rules} rules · {unapproved_fasting} fasting drafts"},
        {"key": "config_placeholders", "label": "Legal/brand TODO(decision) items", "status": "ok" if todo_count == 0 else "warn", "detail": f"{todo_count} TODO(decision) markers · {placeholder_plans} placeholder plans"},
    ]
    return {
        "checks": checks,
        "storage": {"data_dir": DATA_DIR, "writable": writable, "journal_mode": journal_mode, "backups": backups, "latest_backup": backups[-1] if backups else None},
        "env_present": env_checks,
        "providers": {"ai_mode": "gemini_live" if _has_any_gemini_key() else "clinical_engine", "billing": phase_b.get_billing_provider().name, "whatsapp": phase_d.get_whatsapp_provider().name},
        "clinical_pending": {"program_templates": unapproved_templates, "alert_rules": unapproved_rules, "fasting_calendar": unapproved_fasting},
        "config_placeholders": {"todo_decision_count": todo_count, "placeholder_plans": placeholder_plans},
        "feature_flags": flags,
    }


def _utc_now_str():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def _apply_medical_safety_text(text, lang="en"):
    if not text:
        return ""
    if MEDICAL_OUTPUT_UNSAFE_RE.search(text):
        if lang == "hi":
            return "मैं दवाइयां बदलने, खुराक तय करने या बीमारी का निदान करने की सलाह नहीं दे सकता। कृपया अपने डॉक्टर से तुरंत परामर्श करें।"
        return "I cannot recommend medication changes, doses, or diagnoses. Please consult your doctor directly."
    return text


def _run_regulator_for_member(member_id, allow_gemini=False):
    """Run closed-loop WHOOP/Bevel physiological regulator (reserves Gemini quota for interactive requests by default)."""
    try:
        conn = sqlite3.connect(DB_PATH)
        state = compute_member_state(conn, member_id)
        profile = _fetch_member(conn.cursor(), member_id)
        conn.close()
        if not state or not profile:
            return

        ai_mode = "gemini_live" if _has_any_gemini_key() else "clinical_engine"
        briefing_en = dict(state["briefing_en"])
        briefing_hi = dict(state["briefing_hi"])

        gemini_key = _get_gemini_key()
        bg_enabled = allow_gemini and os.environ.get("ENABLE_BG_GEMINI") == "1"
        if bg_enabled and gemini_key and state.get("has_metrics_today"):
            try:
                sys_s = state["systems"]
                lv = state["vitals"]["latest"]
                prompt = (
                    f"You are an AI wellness regulator for {profile['name']} ({profile['age']}yo Indian parent, ailments: {profile['ailments']}). "
                    "STRICT SAFETY RULES: NEVER diagnose conditions, NEVER prescribe or change medications or doses (such as insulin, metformin, or BP tablets). Always treat this as general wellness guidance and advise checking with a doctor. "
                    f"Metrics: Recovery {sys_s['recovery']['score']}%, Sleep Need {sys_s['sleep']['sleep_need_hours']}h, "
                    f"BP {lv.get('bp_systolic')}/{lv.get('bp_diastolic')}, Fasting Sugar {lv.get('blood_sugar_fasting')} mg/dL, "
                    f"Remaining protein {state['deficit']['protein']}g, calcium {state['deficit']['calcium']}mg. "
                    "Return ONLY valid JSON with keys: headline_en, summary_en, headline_hi, summary_hi (keep English and Hindi strictly separate, max 1 sentence each)."
                )
                raw_t, _ = _call_gemini_generate([{"text": prompt}], prefer_lite=True, timeout=12, json_mode=True)
                parsed = _parse_gemini_json(raw_t)
                if parsed.get("headline_en"):
                    briefing_en["headline"] = _apply_medical_safety_text(parsed["headline_en"], "en")
                if parsed.get("summary_en"):
                    briefing_en["summary"] = _apply_medical_safety_text(parsed["summary_en"], "en")
                if parsed.get("headline_hi"):
                    briefing_hi["headline"] = _apply_medical_safety_text(parsed["headline_hi"], "hi")
                if parsed.get("summary_hi"):
                    briefing_hi["summary"] = _apply_medical_safety_text(parsed["summary_hi"], "hi")
            except Exception as exc:
                print(f"Background Gemini synthesis fallback for member {member_id}: {exc}")
                ai_mode = "clinical_engine"

        with AI_LOCK:
            AI_CACHE[member_id] = {
                "last_run_at": _now_ts(),
                "ai_mode": ai_mode,
                "briefing_en": briefing_en,
                "briefing_hi": briefing_hi,
            }
    except Exception as exc:
        print(f"Regulator error for member {member_id}: {exc}")


def trigger_regulator(member_id):
    """Fire-and-forget asynchronous regulator recompute (preserves Gemini quota for interactive AI)."""
    if not member_id:
        return
    threading.Thread(target=_run_regulator_for_member, args=(int(member_id), False), daemon=True).start()


def _background_regulator_loop():
    global REGULATOR_ACTIVE
    REGULATOR_ACTIVE = True
    while True:
        try:
            conn = sqlite3.connect(DB_PATH)
            mids = [r[0] for r in conn.execute("SELECT id FROM family_members").fetchall()]
            conn.close()
            for mid in mids:
                _run_regulator_for_member(mid, allow_gemini=False)
            _backup_sqlite_daily(force=False)
        except Exception as exc:
            print(f"Background regulator loop error: {exc}")
        time.sleep(300)


def start_background_regulator():
    global REGULATOR_THREAD, REGULATOR_ACTIVE
    if REGULATOR_THREAD and REGULATOR_THREAD.is_alive():
        return
    REGULATOR_ACTIVE = True
    REGULATOR_THREAD = threading.Thread(target=_background_regulator_loop, daemon=True)
    REGULATOR_THREAD.start()


def get_today_str():
    return datetime.now().strftime("%Y-%m-%d")


def _now_ts():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password, salt_hex=None):
    if salt_hex is None:
        salt_hex = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100000)
    return f"{salt_hex}${dk.hex()}"


def verify_password(password, stored_hash):
    try:
        salt_hex, dk_hex = stored_hash.split("$", 1)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100000).hex()
        return hmac.compare_digest(candidate, dk_hex)
    except Exception:
        return False


def make_invite_code(family_name=None):
    return _format_invite_code(_generate_secure_invite_code())


# ==============================================================================
# HABITS, FOOD PRESETS, PACKAGED FOODS, EXERCISES & PLAN TEMPLATES (EN / HI)
# ==============================================================================

HABIT_CATALOG = [
    {"id": "morning_sunlight", "name_en": "Morning Sunlight (15m)", "name_hi": "सुबह की धूप (15 मिनट)", "icon": "sun", "good": True},
    {"id": "medicines_on_time", "name_en": "Medicines on Time", "name_hi": "समय पर दवाइयाँ", "icon": "pill", "good": True},
    {"id": "hydration_goal", "name_en": "8+ Glasses Water", "name_hi": "8+ गिलास पानी", "icon": "droplet", "good": True},
    {"id": "pranayama", "name_en": "Pranayama / Breathing", "name_hi": "प्राणायाम / श्वास अभ्यास", "icon": "wind", "good": True},
    {"id": "afternoon_nap", "name_en": "Afternoon Rest / Nap", "name_hi": "दोपहर का आराम / झपकी", "icon": "moon", "good": True},
    {"id": "warm_haldi_milk", "name_en": "Warm Haldi Milk", "name_hi": "गर्म हल्दी दूध", "icon": "cup", "good": True},
    {"id": "late_dinner", "name_en": "Late Dinner (After 8:30 PM)", "name_hi": "देर से रात्रिभोज (8:30 बाद)", "icon": "clock", "good": False},
    {"id": "high_salt_snack", "name_en": "High-Salt / Fried Snack", "name_hi": "नमकीन / तला हुआ नाश्ता", "icon": "alert-triangle", "good": False},
]

INDIAN_FOOD_PRESETS = [
    {
        "id": "thali_standard",
        "name_en": "Home Style Thali",
        "name_hi": "घर की थाली",
        "subtitle_en": "2 Phulkas, Dal Tadka, Bhindi Masala, Fresh Curd, Salad",
        "subtitle_hi": "2 फुलके, दाल तड़का, भिंडी मसाला, ताज़ा दही, सलाद",
        "meal_type": "lunch",
        "image": "/sample_foods/thali.jpg",
        "items": [
            {"name_en": "Whole Wheat Roti (light ghee)", "name_hi": "गेहूं की रोटी (हल्के घी सहित)", "portion_en": "2 medium (60g)", "portion_hi": "2 मध्यम (60 ग्राम)", "cal": 180, "p": 6, "c": 36, "f": 2, "fib": 4, "ca": 25, "na": 120, "k": 180},
            {"name_en": "Toor Dal Tadka", "name_hi": "तूर दाल तड़का", "portion_en": "1 bowl (150ml)", "portion_hi": "1 कटोरी (150 मिली)", "cal": 150, "p": 8, "c": 22, "f": 3.5, "fib": 5, "ca": 40, "na": 320, "k": 310},
            {"name_en": "Bhindi Masala", "name_hi": "भिंडी मसाला सब्ज़ी", "portion_en": "1 bowl (120g)", "portion_hi": "1 कटोरी (120 ग्राम)", "cal": 95, "p": 2.5, "c": 11, "f": 4.5, "fib": 4.2, "ca": 85, "na": 210, "k": 260},
            {"name_en": "Fresh Curd (Dahi)", "name_hi": "ताज़ा घरेलू दही", "portion_en": "1 small cup (100g)", "portion_hi": "1 छोटा कप (100 ग्राम)", "cal": 65, "p": 3.5, "c": 4.5, "f": 3.2, "fib": 0, "ca": 150, "na": 45, "k": 140},
            {"name_en": "Cucumber & Tomato Salad", "name_hi": "खीरा व टमाटर सलाद", "portion_en": "1 small bowl (80g)", "portion_hi": "1 छोटी कटोरी (80 ग्राम)", "cal": 20, "p": 0.8, "c": 4, "f": 0.2, "fib": 1.5, "ca": 18, "na": 10, "k": 170},
        ],
        "tags_en": ["Low GI", "High Fiber", "Bone Health"],
        "tags_hi": ["कम जीआई", "उच्च फाइबर", "हड्डियों के लिए उत्तम"],
    },
    {
        "id": "south_indian_breakfast",
        "name_en": "Idli Sambar & Chutney",
        "name_hi": "इडली सांभर व चटनी",
        "subtitle_en": "3 Steamed Idlis with Vegetable Sambar & Coconut Chutney",
        "subtitle_hi": "3 भाप में पकी इडली, सहजन सांभर और नारियल चटनी",
        "meal_type": "breakfast",
        "image": "/sample_foods/idli.jpg",
        "items": [
            {"name_en": "Steamed Rice-Urad Idlis", "name_hi": "भाप में पकी इडली", "portion_en": "3 pieces (150g)", "portion_hi": "3 पीस (150 ग्राम)", "cal": 195, "p": 6, "c": 40, "f": 0.8, "fib": 2.5, "ca": 35, "na": 180, "k": 150},
            {"name_en": "Vegetable Drumstick Sambar", "name_hi": "सब्ज़ी सहजन सांभर", "portion_en": "1 bowl (200ml)", "portion_hi": "1 कटोरा (200 मिली)", "cal": 130, "p": 6.5, "c": 19, "f": 3, "fib": 4.8, "ca": 65, "na": 380, "k": 340},
            {"name_en": "Fresh Coconut Chutney", "name_hi": "ताज़ा नारियल चटनी", "portion_en": "2 tbsp (30g)", "portion_hi": "2 बड़े चम्मच (30 ग्राम)", "cal": 75, "p": 1.2, "c": 3, "f": 6.8, "fib": 1.8, "ca": 10, "na": 140, "k": 90},
        ],
        "tags_en": ["Easy Digestion", "Gut Friendly", "Low Fat"],
        "tags_hi": ["सुपाच्य", "आंतों के लिए उत्तम", "कम वसा"],
    },
    {
        "id": "khichdi_kadhi",
        "name_en": "Moong Dal Khichdi & Kadhi",
        "name_hi": "मूंग दाल खिचड़ी व कढ़ी",
        "subtitle_en": "Light moong dal khichdi with probiotic buttermilk kadhi",
        "subtitle_hi": "हल्की मूंग दाल खिचड़ी और छाछ की कढ़ी",
        "meal_type": "dinner",
        "image": "/sample_foods/khichdi.jpg",
        "items": [
            {"name_en": "Moong Dal & Brown Rice Khichdi", "name_hi": "मूंग दाल खिचड़ी", "portion_en": "1 deep bowl (220g)", "portion_hi": "1 कटोरा (220 ग्राम)", "cal": 240, "p": 9, "c": 44, "f": 3, "fib": 5.5, "ca": 55, "na": 280, "k": 320},
            {"name_en": "Besan & Buttermilk Kadhi", "name_hi": "बेसन छाछ कढ़ी", "portion_en": "1 bowl (150ml)", "portion_hi": "1 कटोरी (150 मिली)", "cal": 110, "p": 4.5, "c": 10, "f": 4.5, "fib": 1.2, "ca": 120, "na": 310, "k": 210},
        ],
        "tags_en": ["Gentle on Stomach", "Acidity Relief", "Comfort"],
        "tags_hi": ["पेट के लिए हल्का", "एसिडिटी में राहत", "आरामदायक"],
    },
    {
        "id": "paneer_paratha",
        "name_en": "Paneer Paratha & Mint Chaas",
        "name_hi": "पनीर परांठा व पुदीना छाछ",
        "subtitle_en": "Whole wheat paneer paratha with roasted cumin buttermilk",
        "subtitle_hi": "गेहूं का पनीर परांठा और भुने जीरे की छाछ",
        "meal_type": "breakfast",
        "image": "/sample_foods/paneer_paratha.jpg",
        "items": [
            {"name_en": "Stuffed Paneer Paratha", "name_hi": "भरवां पनीर परांठा", "portion_en": "1 paratha (120g)", "portion_hi": "1 परांठा (120 ग्राम)", "cal": 290, "p": 13, "c": 32, "f": 11, "fib": 3.8, "ca": 220, "na": 290, "k": 180},
            {"name_en": "Jeera Mint Chaas", "name_hi": "जीरा पुदीना छाछ", "portion_en": "1 glass (250ml)", "portion_hi": "1 गिलास (250 मिली)", "cal": 50, "p": 3.2, "c": 4.8, "f": 1.5, "fib": 0.5, "ca": 160, "na": 180, "k": 220},
        ],
        "tags_en": ["High Calcium", "High Protein", "Joint Health"],
        "tags_hi": ["उच्च कैल्शियम", "उच्च प्रोटीन", "जोड़ों हेतु उत्तम"],
    },
    {
        "id": "chana_poha",
        "name_en": "Kanda Poha & Kala Chana",
        "name_hi": "कांदा पोहा व काला चना",
        "subtitle_en": "Flattened rice with turmeric, peanuts & black chickpeas",
        "subtitle_hi": "हल्दी व मूंगफली वाला पोहा और उबला काला चना",
        "meal_type": "breakfast",
        "image": "/sample_foods/poha.jpg",
        "items": [
            {"name_en": "Kanda Poha", "name_hi": "कांदा पोहा", "portion_en": "1 plate (150g)", "portion_hi": "1 प्लेट (150 ग्राम)", "cal": 210, "p": 4.5, "c": 38, "f": 4.8, "fib": 3.2, "ca": 30, "na": 220, "k": 190},
            {"name_en": "Boiled Black Chana Chaat", "name_hi": "उबला काला चना चाट", "portion_en": "1/2 cup (80g)", "portion_hi": "आधा कप (80 ग्राम)", "cal": 115, "p": 6.8, "c": 17, "f": 1.8, "fib": 5.2, "ca": 45, "na": 90, "k": 280},
        ],
        "tags_en": ["Iron Rich", "High Fiber", "Heart Friendly"],
        "tags_hi": ["आयरन युक्त", "उच्च फाइबर", "हृदय अनुकूल"],
    },
    {
        "id": "methi_thepla_dahi",
        "name_en": "Methi Thepla & Fresh Curd",
        "name_hi": "मेथी थेपला व ताज़ा दही",
        "subtitle_en": "2 Fresh fenugreek flatbreads with probiotic curd",
        "subtitle_hi": "ताज़ी मेथी के 2 थेपले और ताज़ा दही",
        "meal_type": "dinner",
        "image": "/sample_foods/thepla.jpg",
        "items": [
            {"name_en": "Methi Thepla", "name_hi": "मेथी थेपला", "portion_en": "2 medium (80g)", "portion_hi": "2 मध्यम (80 ग्राम)", "cal": 210, "p": 6.2, "c": 33, "f": 6, "fib": 5, "ca": 90, "na": 250, "k": 240},
            {"name_en": "Fresh Cow Milk Curd", "name_hi": "ताज़ा गाय के दूध का दही", "portion_en": "1 bowl (120g)", "portion_hi": "1 कटोरी (120 ग्राम)", "cal": 75, "p": 4.2, "c": 5.5, "f": 3.5, "fib": 0, "ca": 180, "na": 50, "k": 160},
        ],
        "tags_en": ["Sugar Control", "Joint Friendly", "Light Dinner"],
        "tags_hi": ["शुगर नियंत्रक", "जोड़ों के अनुकूल", "हल्का रात्रिभोज"],
    },
]

PACKAGED_INDIAN_FOODS = [
    {"barcode": "8901262010016", "brand": "Amul", "name_en": "Amul Taaza Toned Milk (250ml)", "name_hi": "अमूल ताज़ा टोंड दूध (250 मिली)", "cal": 145, "p": 7.5, "c": 12, "f": 7.5, "fib": 0, "ca": 280, "na": 105, "k": 320, "tag_en": "High Calcium", "tag_hi": "उच्च कैल्शियम"},
    {"barcode": "8901088072342", "brand": "Saffola", "name_en": "Saffola Masala Oats (1 bowl)", "name_hi": "सफोला मसाला ओट्स (1 कटोरा)", "cal": 160, "p": 4.8, "c": 26, "f": 3.8, "fib": 4.5, "ca": 35, "na": 420, "k": 145, "tag_en": "Watch Sodium", "tag_hi": "सोडियम सावधानी"},
    {"barcode": "8901042951008", "brand": "MTR", "name_en": "MTR Vegetable Poha Cup", "name_hi": "एमटीआर वेज पोहा कप", "cal": 240, "p": 4.5, "c": 42, "f": 5.5, "fib": 3.0, "ca": 25, "na": 460, "k": 180, "tag_en": "Moderate GI", "tag_hi": "मध्यम जीआई"},
    {"barcode": "8901063015012", "brand": "Britannia", "name_en": "NutriChoice Digestive (2 biscuits)", "name_hi": "न्यूट्रीचॉइस डाइजेस्टिव (2 बिस्किट)", "cal": 130, "p": 2.2, "c": 18, "f": 5.4, "fib": 2.1, "ca": 20, "na": 135, "k": 60, "tag_en": "Light Tea Snack", "tag_hi": "चाय नाश्ता"},
    {"barcode": "8908005471022", "brand": "Epigamia", "name_en": "Epigamia Natural Greek Dahi (90g)", "name_hi": "एपिगेमिया ग्रीक दही (90 ग्राम)", "cal": 80, "p": 7.2, "c": 4.0, "f": 3.6, "fib": 0, "ca": 145, "na": 40, "k": 130, "tag_en": "High Protein", "tag_hi": "उच्च प्रोटीन"},
    {"barcode": "8906090570123", "brand": "Farmley", "name_en": "Roasted Foxnuts / Makhana (30g)", "name_hi": "भुने हुए मखाने (30 ग्राम)", "cal": 108, "p": 2.9, "c": 21, "f": 0.4, "fib": 2.5, "ca": 28, "na": 95, "k": 140, "tag_en": "Low Calorie", "tag_hi": "कम कैलोरी"},
]

EXERCISES_DATABASE = [
    {
        "id": "chair_knee_extension",
        "name_en": "Seated Knee Extension",
        "name_hi": "कुर्सी पर घुटने सीधा करने का व्यायाम",
        "category_en": "Joint & Knee Pain",
        "category_hi": "गठिया व जोड़ों का दर्द",
        "primary_ailments": ["joint_pain", "osteoporosis", "sedentary"],
        "workout_type": "strength",
        "target_muscles_en": "Quadriceps & Knee Stabilizers",
        "target_muscles_hi": "जांघ व घुटने की मांसपेशियां",
        "strain_points": 10.0,
        "calories_burned": 35,
        "difficulty_en": "Very Gentle",
        "difficulty_hi": "सुरक्षित व आसान",
        "duration_en": "10 reps per leg, 2 sets",
        "duration_hi": "प्रत्येक पैर 10 बार, 2 सेट",
        "image_file": "/exercises/chair_knee_extension.jpg",
        "description_en": "Strengthens muscles around the knee joint without putting pressure on cartilage.",
        "description_hi": "कार्टिलेज पर दबाव डाले बिना घुटने को सहारा देने वाली मांसपेशियों को मजबूत बनाता है।",
        "steps_en": [
            "Sit tall on a sturdy chair with back straight and feet flat.",
            "Slowly straighten your right leg forward until the knee is straight.",
            "Point toes gently upward and hold for 3 to 5 seconds.",
            "Lower back down smoothly. Repeat 10 times, then switch legs.",
        ],
        "steps_hi": [
            "मजबूत कुर्सी पर पीठ सीधी करके बैठें और पैर ज़मीन पर रखें।",
            "धीरे-धीरे एक पैर को आगे की ओर सीधा उठाएं।",
            "पंजे को अपनी ओर खींचें और 3 से 5 सेकंड रुकें।",
            "धीरे-धीरे नीचे लाएं। 10 बार करें, फिर दूसरा पैर बदलें।",
        ],
        "precautions_en": "Never jerk the leg. Stop lifting higher if you feel sharp kneecap pain.",
        "precautions_hi": "पैर झटके से न उठाएं। तेज दर्द हो तो अधिक ऊंचा न उठाएं।",
        "timer_seconds": 60,
    },
    {
        "id": "anulom_vilom_pranayama",
        "name_en": "Alternate Nostril Breathing",
        "name_hi": "अनुलोम-विलोम प्राणायाम",
        "category_en": "Blood Pressure & Calm",
        "category_hi": "रक्तचाप व मानसिक शांति",
        "primary_ailments": ["hypertension", "heart", "acidity", "diabetes"],
        "workout_type": "recovery",
        "target_muscles_en": "Diaphragm & Vagus Nerve",
        "target_muscles_hi": "श्वसन तंत्र व तंत्रिका संतुलन",
        "strain_points": 4.0,
        "calories_burned": 18,
        "difficulty_en": "Easy & Calming",
        "difficulty_hi": "सरल व शांतकारी",
        "duration_en": "5 minutes",
        "duration_hi": "5 मिनट",
        "image_file": "/exercises/anulom_vilom_pranayama.jpg",
        "description_en": "Calms the nervous system, naturally lowering blood pressure and cardiac stress.",
        "description_hi": "तंत्रिका तंत्र को शांत कर रक्तचाप और मानसिक तनाव को कम करता है।",
        "steps_en": [
            "Sit comfortably with upright spine and relaxed shoulders.",
            "Close right nostril with thumb; inhale softly through left for 4 counts.",
            "Close left nostril with ring finger; exhale smoothly through right for 6 counts.",
            "Inhale right, close it, exhale left. Repeat calmly for 5 minutes.",
        ],
        "steps_hi": [
            "सीधी पीठ और ढीले कंधों के साथ आराम से बैठें।",
            "अंगूठे से दाईं नाक बंद करें; बाईं से 4 सेकंड सांस लें।",
            "अनामिका से बाईं नाक बंद करें; दाईं से 6 सेकंड में सांस छोड़ें।",
            "अब दाईं से लें और बाईं से छोड़ें। 5 मिनट दोहराएं।",
        ],
        "precautions_en": "Breathe naturally without straining or holding too tightly.",
        "precautions_hi": "बिना जोर लगाए सहज व शांत गति में सांस लें।",
        "timer_seconds": 300,
    },
    {
        "id": "shatapawali_brisk_walk",
        "name_en": "Post-Meal & Morning Walk",
        "name_hi": "शतपावली व सुबह की सैर",
        "category_en": "Diabetes & Heart Health",
        "category_hi": "शुगर व दिल की तंदुरुस्ती",
        "primary_ailments": ["diabetes", "cholesterol", "hypertension", "weight"],
        "workout_type": "cardio",
        "target_muscles_en": "Heart, Legs & Glucose Uptake",
        "target_muscles_hi": "हृदय, पैर व शुगर नियंत्रण",
        "strain_points": 16.0,
        "calories_burned": 75,
        "difficulty_en": "Light Walk",
        "difficulty_hi": "हल्की सैर",
        "duration_en": "15 mins after meal",
        "duration_hi": "भोजन बाद 15 मिनट",
        "image_file": "/exercises/shatapawali_brisk_walk.jpg",
        "description_en": "Gentle post-meal walking pulls sugar directly into muscles without insulin spikes.",
        "description_hi": "भोजन के बाद हल्की सैर से शुगर तुरंत मांसपेशियों में उपयोग हो जाती है।",
        "steps_en": [
            "Wear supportive flat walking shoes with good cushioning.",
            "Keep head tall, look forward, and swing arms naturally.",
            "Walk at a steady pace where you can talk comfortably.",
            "Walk 15 minutes in a courtyard, balcony, or quiet park path.",
        ],
        "steps_hi": [
            "अच्छे ग्रिप वाले आरामदायक जूते पहनें।",
            "सीधे देखकर चलें और हाथों को स्वाभाविक रूप से हिलाएं।",
            "इतनी गति रखें जिससे आराम से बात हो सके।",
            "आंगन, बालकनी या पार्क में 15 मिनट टहलें।",
        ],
        "precautions_en": "Avoid brisk running right after a heavy meal.",
        "precautions_hi": "भोजन के तुरंत बाद तेज न दौड़ें।",
        "timer_seconds": 900,
    },
    {
        "id": "chair_surya_namaskar",
        "name_en": "Gentle Chair Yoga Stretch",
        "name_hi": "कुर्सी सूर्य नमस्कार व स्ट्रेच",
        "category_en": "Mobility & Spine",
        "category_hi": "लचीलापन व रीढ़ स्वास्थ्य",
        "primary_ailments": ["joint_pain", "thyroid", "acidity", "sedentary"],
        "workout_type": "recovery",
        "target_muscles_en": "Shoulders, Spine & Hips",
        "target_muscles_hi": "कंधे, रीढ़ व कमर",
        "strain_points": 9.0,
        "calories_burned": 40,
        "difficulty_en": "Gentle & Safe",
        "difficulty_hi": "आरामदायक व सुरक्षित",
        "duration_en": "5 rounds (6 mins)",
        "duration_hi": "5 चक्र (6 मिनट)",
        "image_file": "/exercises/chair_surya_namaskar.jpg",
        "description_en": "A zero-fall-risk seated stretch sequence to relieve morning stiffness.",
        "description_hi": "बिना गिरने के खतरे के सुबह की जकड़न दूर करने वाला सुरक्षित योगाभ्यास।",
        "steps_en": [
            "Sit upright with palms joined in Namaste at chest.",
            "Inhale and raise both arms overhead gently.",
            "Exhale and lean slightly forward resting hands on thighs.",
            "Inhale upright and gently lift one knee, then alternate.",
        ],
        "steps_hi": [
            "सीधे बैठें और सीने पर हाथ जोड़कर प्रणाम मुद्रा बनाएं।",
            "सांस लेते हुए दोनों हाथ ऊपर उठाएं।",
            "सांस छोड़ते हुए हल्का आगे झुकें और हाथ जांघों पर रखें।",
            "सीधे होकर बारी-बारी एक घुटना हल्का ऊपर उठाएं।",
        ],
        "precautions_en": "Keep chair against a wall for stability.",
        "precautions_hi": "सुरक्षा के लिए कुर्सी दीवार के सहारे रखें।",
        "timer_seconds": 360,
    },
    {
        "id": "wall_pushups",
        "name_en": "Wall Push-ups",
        "name_hi": "दीवार के सहारे पुश-अप्स",
        "category_en": "Bone Density & Arms",
        "category_hi": "हड्डियों व हाथों की मजबूती",
        "primary_ailments": ["osteoporosis", "sedentary", "diabetes"],
        "workout_type": "strength",
        "target_muscles_en": "Chest, Wrists & Triceps",
        "target_muscles_hi": "सीना, कलाई व भुजाएं",
        "strain_points": 12.0,
        "calories_burned": 42,
        "difficulty_en": "Mild Strength",
        "difficulty_hi": "हल्का शक्ति व्यायाम",
        "duration_en": "10 reps, 2 sets",
        "duration_hi": "10 बार, 2 सेट",
        "image_file": "/exercises/wall_pushups.jpg",
        "description_en": "Improves upper-body strength and bone density with zero floor strain.",
        "description_hi": "बिना जमीन पर झुके हाथों और कलाई की हड्डियों को मजबूत बनाता है।",
        "steps_en": [
            "Stand an arm's length from a dry, bare wall.",
            "Place both palms flat on the wall at shoulder height.",
            "Bend elbows slowly to bring chest close to the wall.",
            "Push gently back to standing while breathing out.",
        ],
        "steps_hi": [
            "दीवार से एक हाथ की दूरी पर सीधे खड़े हों।",
            "दोनों हथेलियां कंधे की ऊंचाई पर दीवार पर रखें।",
            "कोहनियां मोड़कर सीने को दीवार के पास लाएं।",
            "सांस छोड़ते हुए धीरे-धीरे वापस सीधे हों।",
        ],
        "precautions_en": "Ensure the floor is dry and slip-free.",
        "precautions_hi": "फर्श सूखा और फिसलन रहित होना चाहिए।",
        "timer_seconds": 60,
    },
    {
        "id": "calf_raises_chair",
        "name_en": "Supported Calf Raises",
        "name_hi": "कुर्सी पकड़कर एड़ी उठाना",
        "category_en": "Circulation & Balance",
        "category_hi": "रक्त संचार व संतुलन",
        "primary_ailments": ["hypertension", "diabetes", "joint_pain"],
        "workout_type": "strength",
        "target_muscles_en": "Calves & Ankle Balance",
        "target_muscles_hi": "पिंडलियां व टखने का संतुलन",
        "strain_points": 11.0,
        "calories_burned": 36,
        "difficulty_en": "Balance Builder",
        "difficulty_hi": "संतुलन वर्धक",
        "duration_en": "12 reps, 2 sets",
        "duration_hi": "12 बार, 2 सेट",
        "image_file": "/exercises/calf_raises_chair.jpg",
        "description_en": "Pumps blood from lower legs back toward the heart, reducing ankle swelling.",
        "description_hi": "पैरों से रक्त संचार को बेहतर बनाता है और टखनों की सूजन घटाता है।",
        "steps_en": [
            "Stand behind a heavy chair holding the backrest firmly.",
            "Lift both heels smoothly onto the balls of your feet.",
            "Hold at the top for 2 seconds.",
            "Lower heels gently back down. Repeat 12 times.",
        ],
        "steps_hi": [
            "मजबूत कुर्सी की पीठ को दोनों हाथों से पकड़ें।",
            "दोनों एड़ियों को धीरे-धीरे पंजों के बल ऊपर उठाएं।",
            "ऊपर 2 सेकंड रुकें।",
            "धीरे-धीरे एड़ियां वापस ज़मीन पर रखें। 12 बार करें।",
        ],
        "precautions_en": "Always hold the chair with both hands for safety.",
        "precautions_hi": "संतुलन हेतु हमेशा दोनों हाथों से कुर्सी पकड़े रहें।",
        "timer_seconds": 60,
    },
    {
        "id": "ankle_pumps_circles",
        "name_en": "Seated Ankle Pumps & Circles",
        "name_hi": "कुर्सी पर टखने घुमाना व पंप",
        "category_en": "Circulation & Swelling Relief",
        "category_hi": "रक्त संचार व सूजन राहत",
        "primary_ailments": ["hypertension", "diabetes", "joint_pain", "sedentary"],
        "workout_type": "recovery",
        "target_muscles_en": "Ankles, Shins & Calves",
        "target_muscles_hi": "टखने व पिंडलियां",
        "strain_points": 4.0,
        "calories_burned": 18,
        "difficulty_en": "Very Gentle",
        "difficulty_hi": "बेहद आसान",
        "duration_en": "12 pumps + 8 circles each foot",
        "duration_hi": "प्रत्येक पैर 12 पंप व 8 गोले",
        "image_file": "/exercises/ankle_pumps_circles.jpg",
        "description_en": "Boosts lower-leg blood flow and eases ankle stiffness from long sitting.",
        "description_hi": "लंबे समय तक बैठने से हुई टखनों की जकड़न और सूजन कम करने में सहायक।",
        "steps_en": [
            "Sit tall on a sturdy chair with one leg gently lifted a few inches.",
            "Point your toes slowly away, then pull them gently back toward you.",
            "Do 12 slow pumps, then draw 8 small circles each way with the ankle.",
            "Repeat smoothly with the other foot.",
        ],
        "steps_hi": [
            "मजबूत कुर्सी पर सीधे बैठें और एक पैर हल्का ऊपर उठाएं।",
            "पंजे को धीरे-धीरे आगे की ओर करें और फिर अपनी ओर खींचें।",
            "12 बार पंप करें, फिर टखने से 8 छोटे गोले दोनों दिशाओं में बनाएं।",
            "यही अभ्यास दूसरे पैर से दोहराएं।",
        ],
        "precautions_en": "Move slowly within a comfortable range; stop if cramping occurs.",
        "precautions_hi": "आरामदायक दायरे में धीरे-धीरे करें; ऐंठन होने पर रुक जाएं।",
        "timer_seconds": 60,
    },
    {
        "id": "seated_shoulder_rolls",
        "name_en": "Gentle Shoulder Rolls & Neck Release",
        "name_hi": "हल्के कंधे घुमाना व गर्दन आराम",
        "category_en": "Posture & Upper Back",
        "category_hi": "कंधे व ऊपरी पीठ आराम",
        "primary_ailments": ["joint_pain", "thyroid", "sedentary", "hypertension"],
        "workout_type": "recovery",
        "target_muscles_en": "Shoulders, Upper Back & Neck",
        "target_muscles_hi": "कंधे, ऊपरी पीठ व गर्दन",
        "strain_points": 5.0,
        "calories_burned": 20,
        "difficulty_en": "Very Gentle",
        "difficulty_hi": "सुरक्षित व आसान",
        "duration_en": "10 rolls each direction (90s)",
        "duration_hi": "दोनों दिशाओं में 10 बार (90 सेकंड)",
        "image_file": "/exercises/seated_shoulder_rolls.jpg",
        "description_en": "Releases tension in shoulders and upper neck while improving posture.",
        "description_hi": "कंधों व गर्दन के तनाव को कम करता है और बैठने की मुद्रा सुधारता है।",
        "steps_en": [
            "Sit comfortably with arms relaxed by your sides or hands on thighs.",
            "Inhale and lift both shoulders gently up toward your ears.",
            "Exhale and roll them slowly backward and down.",
            "Repeat 10 times backward, then 10 gentle rolls forward.",
        ],
        "steps_hi": [
            "आराम से बैठें और दोनों हाथ जांघों पर या शरीर के पास ढीले रखें।",
            "सांस लेते हुए दोनों कंधों को धीरे से कानों की ओर उठाएं।",
            "सांस छोड़ते हुए उन्हें पीछे और नीचे की ओर घुमाएं।",
            "10 बार पीछे और फिर 10 बार आगे की ओर हल्के से घुमाएं।",
        ],
        "precautions_en": "Do not force the neck backward or hold your breath.",
        "precautions_hi": "गर्दन को जबरदस्ती पीछे न मोड़ें और सांस न रोकें।",
        "timer_seconds": 90,
    },
    {
        "id": "chair_sit_to_stand",
        "name_en": "Supported Chair Sit-to-Stand",
        "name_hi": "सहारे से कुर्सी से उठना-बैठना",
        "category_en": "Leg Strength & Independence",
        "category_hi": "पैरों की मजबूती व संतुलन",
        "primary_ailments": ["osteoporosis", "diabetes", "sedentary", "joint_pain"],
        "workout_type": "strength",
        "target_muscles_en": "Thighs, Glutes & Core",
        "target_muscles_hi": "जांघ, कूल्हे व कोर",
        "strain_points": 14.0,
        "calories_burned": 48,
        "difficulty_en": "Mild Strength",
        "difficulty_hi": "हल्का शक्ति व्यायाम",
        "duration_en": "6 to 8 slow reps, 2 sets",
        "duration_hi": "6 से 8 धीमे दोहराव, 2 सेट",
        "image_file": "/exercises/chair_sit_to_stand.jpg",
        "description_en": "Builds everyday strength for standing up safely from chairs and beds.",
        "description_hi": "कुर्सी या बिस्तर से सुरक्षित उठने के लिए दैनिक मजबूती बढ़ाता है।",
        "steps_en": [
            "Use a sturdy armchair placed firmly against a wall.",
            "Place feet hip-width apart and lean slightly forward.",
            "Use armrests lightly if needed and stand up smoothly while exhaling.",
            "Pause for 2 seconds, then sit back down slowly with control.",
        ],
        "steps_hi": [
            "दीवार के सहारे टिकी मजबूत हत्थे वाली कुर्सी का उपयोग करें।",
            "दोनों पैर कंधे की चौड़ाई पर रखें और थोड़ा आगे झुकें।",
            "जरूरत हो तो हत्थों का सहारा लेकर सांस छोड़ते हुए धीरे उठें।",
            "2 सेकंड रुकें और फिर नियंत्रण के साथ धीरे-धीरे बैठ जाएं।",
        ],
        "precautions_en": "Keep chair steady against a wall. Stop if dizzy or knees ache sharply.",
        "precautions_hi": "कुर्सी दीवार के सहारे स्थिर रखें। चक्कर या तेज दर्द होने पर रुकें।",
        "timer_seconds": 90,
    },
    {
        "id": "deep_belly_breathing",
        "name_en": "Slow Belly Breathing (Bhramari Calm)",
        "name_hi": "गहरी उदर श्वास व भ्रामरी शांति",
        "category_en": "Blood Pressure & Stress",
        "category_hi": "रक्तचाप व तनाव शांति",
        "primary_ailments": ["hypertension", "heart", "acidity", "thyroid"],
        "workout_type": "recovery",
        "target_muscles_en": "Diaphragm & Relaxation Response",
        "target_muscles_hi": "डायाफ्राम व शांति तंत्र",
        "strain_points": 3.0,
        "calories_burned": 15,
        "difficulty_en": "Easy & Calming",
        "difficulty_hi": "सरल व शांतकारी",
        "duration_en": "4 minutes",
        "duration_hi": "4 मिनट",
        "image_file": "/exercises/deep_belly_breathing.jpg",
        "description_en": "Slow nasal breathing with gentle humming settles heart rate and evening stress.",
        "description_hi": "धीमी नासिका श्वास और हल्की गुंजन दिल की धड़कन व शाम का तनाव शांत करती है।",
        "steps_en": [
            "Rest one palm lightly on your belly and sit comfortably upright.",
            "Inhale gently through your nose for 4 counts, feeling the belly rise.",
            "Exhale slowly for 6 counts with a soft humming sound if comfortable.",
            "Continue calmly for 4 minutes with relaxed jaw and shoulders.",
        ],
        "steps_hi": [
            "एक हाथ हल्के से पेट पर रखें और सीधी पीठ के साथ आराम से बैठें।",
            "नाक से 4 गिनती तक धीरे सांस लें और पेट को हल्का फूलने दें।",
            "6 गिनती तक धीरे सांस छोड़ें (आरामदायक लगे तो हल्की भ्रामरी गुंजन करें)।",
            "जबड़े व कंधे ढीले रखकर 4 मिनट शांत भाव से करें।",
        ],
        "precautions_en": "Never force breath retention; breathe naturally if lightheaded.",
        "precautions_hi": "सांस जबरदस्ती न रोकें; हल्कापन या चक्कर लगने पर सामान्य सांस लें।",
        "timer_seconds": 240,
    },
    {
        "id": "seated_arm_raises",
        "name_en": "Light Overhead Arm Raises",
        "name_hi": "बैठकर हल्के हाथ ऊपर उठाना",
        "category_en": "Arms & Shoulder Mobility",
        "category_hi": "हाथ व कंधों की मजबूती",
        "primary_ailments": ["osteoporosis", "sedentary", "diabetes", "thyroid"],
        "workout_type": "strength",
        "target_muscles_en": "Shoulders, Upper Arms & Chest",
        "target_muscles_hi": "कंधे, भुजाएं व ऊपरी सीना",
        "strain_points": 8.0,
        "calories_burned": 28,
        "difficulty_en": "Gentle Strength",
        "difficulty_hi": "हल्की मजबूती",
        "duration_en": "10 slow reps, 2 sets",
        "duration_hi": "10 धीमे दोहराव, 2 सेट",
        "image_file": "/exercises/seated_arm_raises.jpg",
        "description_en": "Maintains shoulder reach for dressing, bathing, and daily household tasks.",
        "description_hi": "कंधों का लचीलापन बनाए रखता है जिससे दैनिक कार्य आसानी से हों।",
        "steps_en": [
            "Sit tall with feet flat; use empty hands or very light water bottles.",
            "Inhale and raise both arms slowly forward to shoulder height or comfortable overhead.",
            "Hold for 2 seconds without shrugging your shoulders.",
            "Exhale and lower both arms smoothly back down.",
        ],
        "steps_hi": [
            "सीधे बैठें; खाली हाथ या बहुत हल्की पानी की बोतल लें।",
            "सांस लेते हुए दोनों हाथ कंधे की ऊंचाई या आरामदायक सीमा तक ऊपर उठाएं।",
            "कंधे उचकाए बिना 2 सेकंड रुकें।",
            "सांस छोड़ते हुए हाथ धीरे-धीरे नीचे लाएं।",
        ],
        "precautions_en": "Only lift as high as comfortable; avoid weights if shoulders are sore.",
        "precautions_hi": "आरामदायक ऊंचाई तक ही उठाएं; कंधे में दर्द हो तो वजन न लें।",
        "timer_seconds": 60,
    },
    {
        "id": "standing_heel_toe_walk",
        "name_en": "Supported Heel-to-Toe Balance Walk",
        "name_hi": "दीवार सहारे संतुलन चाल",
        "category_en": "Balance & Fall Prevention",
        "category_hi": "संतुलन व गिरने से बचाव",
        "primary_ailments": ["osteoporosis", "sedentary", "joint_pain", "diabetes"],
        "workout_type": "cardio",
        "target_muscles_en": "Stabilizers, Calves & Ankles",
        "target_muscles_hi": "संतुलन मांसपेशियां व पैर",
        "strain_points": 11.0,
        "calories_burned": 38,
        "difficulty_en": "Steady Balance",
        "difficulty_hi": "हल्का संतुलन अभ्यास",
        "duration_en": "2 minutes near wall/counter",
        "duration_hi": "दीवार के पास 2 मिनट",
        "image_file": "/exercises/standing_heel_toe_walk.jpg",
        "description_en": "Improves walking steadiness and foot placement when done beside a wall or kitchen counter.",
        "description_hi": "दीवार या रसोई काउंटर के सहारे करने पर चाल का संतुलन बेहतर होता है।",
        "steps_en": [
            "Stand beside a steady wall or kitchen counter with one hand lightly touching it.",
            "Look forward, not straight down, and place one foot slightly ahead of the other.",
            "Take 8 to 10 very slow, controlled steps forward.",
            "Turn carefully with both hands steady and walk back.",
        ],
        "steps_hi": [
            "स्थिर दीवार या काउंटर के बगल में खड़े हों और एक हाथ हल्का टिकाए रखें।",
            "सामने देखते हुए एक पैर को दूसरे के थोड़ा आगे धीरे रखें।",
            "8 से 10 बहुत धीमे और सधे हुए कदम चलें।",
            "सावधानी से मुड़ें और वापस चलें।",
        ],
        "precautions_en": "Always stay beside a sturdy support; wear non-slip flat footwear.",
        "precautions_hi": "हमेशा मजबूत सहारे के पास रहें और फिसलन-रहित जूते पहनें।",
        "timer_seconds": 120,
    },
    {
        "id": "wrist_finger_mobility",
        "name_en": "Gentle Wrist & Finger Stretches",
        "name_hi": "कलाई व उंगलियों का हल्का व्यायाम",
        "category_en": "Arthritis & Hand Ease",
        "category_hi": "गठिया व हाथों की सुविधा",
        "primary_ailments": ["joint_pain", "sedentary", "diabetes"],
        "workout_type": "recovery",
        "target_muscles_en": "Hands, Fingers & Wrists",
        "target_muscles_hi": "हाथ, उंगलियां व कलाइयां",
        "strain_points": 3.0,
        "calories_burned": 12,
        "difficulty_en": "Very Gentle",
        "difficulty_hi": "बेहद आसान",
        "duration_en": "10 gentle opens + wrist turns",
        "duration_hi": "10 बार मुट्ठी खोलना व कलाई घुमाना",
        "image_file": "/exercises/wrist_finger_mobility.svg",
        "description_en": "Eases morning finger stiffness and supports comfortable grip.",
        "description_hi": "सुबह उंगलियों की जकड़न कम करता है और पकड़ को मजबूत बनाता है।",
        "steps_en": [
            "Sit comfortably and rest elbows loosely near your waist.",
            "Spread all fingers wide gently, hold 2 seconds, then make a soft fist.",
            "Repeat 10 times smoothly without squeezing tightly.",
            "Finish with 6 slow wrist circles in each direction.",
        ],
        "steps_hi": [
            "आराम से बैठें और कोहनियों को शरीर के पास ढीला रखें।",
            "उंगलियों को धीरे पूरा खोलें, 2 सेकंड रुकें और हल्की मुट्ठी बनाएं।",
            "जोर से दबाए बिना 10 बार दोहराएं।",
            "अंत में दोनों कलाइयों को धीरे-धीरे 6 बार दोनों दिशाओं में घुमाएं।",
        ],
        "precautions_en": "Keep movements soft if joints are swollen or warm.",
        "precautions_hi": "जोड़ों में सूजन होने पर अभ्यास बिल्कुल हल्का रखें।",
        "timer_seconds": 60,
    },
    {
        "id": "seated_marching",
        "name_en": "Seated Marching in Place",
        "name_hi": "कुर्सी पर बैठे-बैठे हल्का मार्च",
        "category_en": "Cardio & Warm-Up",
        "category_hi": "हल्का कार्डियो व गर्माहट",
        "primary_ailments": ["diabetes", "hypertension", "heart", "weight", "sedentary"],
        "workout_type": "cardio",
        "target_muscles_en": "Hip Flexors, Legs & Heart",
        "target_muscles_hi": "कमर, पैर व हृदय",
        "strain_points": 12.0,
        "calories_burned": 45,
        "difficulty_en": "Light Cardio",
        "difficulty_hi": "हल्का गतिशील व्यायाम",
        "duration_en": "2 minutes comfortable pace",
        "duration_hi": "आरामदायक गति से 2 मिनट",
        "image_file": "/exercises/seated_marching.svg",
        "description_en": "Safe indoor walking alternative for hot, rainy, or polluted days.",
        "description_hi": "गर्मी, बारिश या प्रदूषण वाले दिनों में घर के अंदर सैर का सुरक्षित विकल्प।",
        "steps_en": [
            "Sit tall toward the front half of a sturdy chair with hands holding the seat sides.",
            "Lift your right knee gently a few inches, then set the foot down softly.",
            "Alternate with the left knee in a steady, talkable rhythm.",
            "Breathe normally and keep your back upright throughout.",
        ],
        "steps_hi": [
            "मजबूत कुर्सी पर सीधे बैठें और हाथों से सीट के किनारे पकड़ें।",
            "दाएं घुटने को धीरे थोड़ा ऊपर उठाएं और वापस आराम से रखें।",
            "अब बाएं पैर से यही दोहराते हुए लयबद्ध मार्च करें।",
            "पूरी क्रिया के दौरान सामान्य सांस लें और पीठ सीधी रखें।",
        ],
        "precautions_en": "Keep pace gentle; pause if short of breath or uncomfortable.",
        "precautions_hi": "गति हल्की रखें; सांस फूलने या असुविधा पर तुरंत रुकें।",
        "timer_seconds": 120,
    },
    # --- Expanded Library (16 new structured exercises -> 30 total) ---
    {
        "id": "gentle_neck_tilt",
        "name_en": "Gentle Side Neck Tilt", "name_hi": "गर्दन का हल्का साइड झुकाव",
        "category_en": "Warm-Up & Mobility", "category_hi": "वार्म-अप व लचीलापन",
        "primary_ailments": ["sedentary", "joint_pain", "hypertension"], "workout_type": "recovery",
        "target_muscles_en": "Neck & Upper Trapezius", "target_muscles_hi": "गर्दन व ऊपरी कंधा",
        "strain_points": 3.0, "calories_burned": 12, "difficulty_en": "Very Gentle", "difficulty_hi": "बहुत सरल",
        "duration_en": "5 gentle holds per side", "duration_hi": "दोनों तरफ 5 हल्के अभ्यास",
        "image_file": "/exercises/gentle_neck_tilt.jpg", "description_en": "Releases upper neck tightness safely while seated.",
        "description_hi": "बैठकर गर्दन की जकड़न आराम से कम करता है।",
        "steps_en": ["Sit upright with relaxed shoulders.", "Slowly tilt right ear toward right shoulder.", "Hold gently for 5 seconds and breathe out.", "Return to center and switch sides."],
        "steps_hi": ["कंधे ढीले रखकर सीधे बैठें।", "दाएं कान को धीरे दाएं कंधे की ओर झुकाएं।", "5 सेकंड आराम से रुकें और सांस छोड़ें।", "बीच में लौटें और दूसरी तरफ करें।"],
        "precautions_en": "Never roll head backward or force the stretch; stop if dizzy.", "precautions_hi": "सिर पीछे न घुमाएं; चक्कर आने पर रुकें।", "timer_seconds": 60,
    },
    {
        "id": "seated_cat_cow",
        "name_en": "Seated Cat-Cow Spine Flow", "name_hi": "कुर्सी पर रीढ़ का हल्का व्यायाम",
        "category_en": "Warm-Up & Mobility", "category_hi": "वार्म-अप व लचीलापन",
        "primary_ailments": ["joint_pain", "sedentary", "diabetes"], "workout_type": "recovery",
        "target_muscles_en": "Thoracic Spine & Posture", "target_muscles_hi": "पीठ व रीढ़",
        "strain_points": 4.0, "calories_burned": 18, "difficulty_en": "Very Gentle", "difficulty_hi": "बहुत सरल",
        "duration_en": "8 slow breath cycles", "duration_hi": "8 धीमी सांस चक्र",
        "image_file": "/exercises/seated_cat_cow.svg", "description_en": "Mobilizes stiff upper back safely without getting on the floor.",
        "description_hi": "जमीन पर लेटे बिना पीठ की अकड़न दूर करता है।",
        "steps_en": ["Sit tall with hands resting on knees.", "Inhale, gently lift chest and look slightly forward.", "Exhale, return to a tall comfortable neutral back.", "Repeat smoothly with calm breathing."],
        "steps_hi": ["घुटनों पर हाथ रखकर सीधे बैठें।", "सांस लें और सीना हल्का आगे उठाएं।", "सांस छोड़ते हुए सीधी सामान्य स्थिति में लौटें।", "शांत सांस के साथ दोहराएं।"],
        "precautions_en": "Avoid deep rounding of the spine if you have osteoporosis.", "precautions_hi": "ऑस्टियोपोरोसिस में पीठ को अधिक न झुकाएं।", "timer_seconds": 90,
    },
    {
        "id": "seated_chest_opener",
        "name_en": "Seated Chest & Posture Opener", "name_hi": "बैठकर सीना खोलने वाला स्ट्रेच",
        "category_en": "Warm-Up & Mobility", "category_hi": "वार्म-अप व लचीलापन",
        "primary_ailments": ["sedentary", "hypertension", "osteoporosis"], "workout_type": "recovery",
        "target_muscles_en": "Chest & Upper Back", "target_muscles_hi": "सीना व ऊपरी पीठ",
        "strain_points": 4.0, "calories_burned": 14, "difficulty_en": "Very Gentle", "difficulty_hi": "बहुत सरल",
        "duration_en": "6 slow breaths", "duration_hi": "6 गहरी सांसें",
        "image_file": "/exercises/seated_chest_opener.svg", "description_en": "Encourages fuller breathing and upright posture.",
        "description_hi": "खुली सांस और सही बैठने की मुद्रा में सहायक।",
        "steps_en": ["Sit tall with palms facing forward beside shoulders.", "Inhale and gently draw shoulder blades together.", "Hold 3 seconds keeping chin level.", "Exhale and soften arms forward."],
        "steps_hi": ["कंधों के पास हथेलियां सामने रखकर सीधे बैठें।", "सांस लेते हुए कंधे पीछे हल्का मिलाएं।", "3 सेकंड रुकें और ठोड़ी सीधी रखें।", "सांस छोड़ते हुए हाथ ढीले छोड़ें।"],
        "precautions_en": "Stop if shoulder joint feels pinched.", "precautions_hi": "कंधे में चुभन हो तो रुक जाएं।", "timer_seconds": 60,
    },
    {
        "id": "seated_leg_slides",
        "name_en": "Seated Heel Slides", "name_hi": "कुर्सी पर एड़ी सरकाना",
        "category_en": "Joint & Knee Pain", "category_hi": "घुटनों की देखभाल",
        "primary_ailments": ["joint_pain", "osteoporosis", "sedentary"], "workout_type": "recovery",
        "target_muscles_en": "Knee Mobility & Hamstrings", "target_muscles_hi": "घुटने की लचक व जांघ",
        "strain_points": 5.0, "calories_burned": 18, "difficulty_en": "Very Gentle", "difficulty_hi": "बहुत सरल",
        "duration_en": "10 slides each leg", "duration_hi": "प्रत्येक पैर 10 बार",
        "image_file": "/exercises/seated_leg_slides.svg", "description_en": "Zero-load lubrication movement for stiff arthritic knees.",
        "description_hi": "कठोर घुटनों की हल्की गतिशीलता के लिए सुरक्षित।",
        "steps_en": ["Sit upright on a firm chair with feet on floor.", "Slide right heel slowly forward until knee relaxes open.", "Pause 2 seconds breathing steadily.", "Slide heel gently back under chair; switch legs."],
        "steps_hi": ["मजबूत कुर्सी पर सीधे बैठें।", "दाईं एड़ी धीरे आगे सरकाएं।", "सांस लेते हुए 2 सेकंड रुकें।", "धीरे वापस लाएं और दूसरा पैर बदलें।"],
        "precautions_en": "Move only inside a pain-free range.", "precautions_hi": "केवल बिना दर्द की सीमा तक ही पैर चलाएं।", "timer_seconds": 90,
    },
    {
        "id": "seated_hip_abduction",
        "name_en": "Seated Hip Clam / Knee Press", "name_hi": "बैठकर कूल्हे व जांघ मजबूती",
        "category_en": "Strength & Stability", "category_hi": "ताकत व संतुलन",
        "primary_ailments": ["joint_pain", "osteoporosis", "sedentary"], "workout_type": "strength",
        "target_muscles_en": "Outer Hips & Glutes", "target_muscles_hi": "कूल्हे व जांघ",
        "strain_points": 7.0, "calories_burned": 24, "difficulty_en": "Gentle", "difficulty_hi": "सरल",
        "duration_en": "10 reps, 2 sets", "duration_hi": "10 बार, 2 सेट",
        "image_file": "/exercises/seated_hip_abduction.svg", "description_en": "Builds hip stability to support knees and balance.",
        "description_hi": "संतुलन व घुटनों की सुरक्षा के लिए कूल्हे मजबूत करता है।",
        "steps_en": ["Sit tall with feet hip-width apart.", "Place palms gently on the outside of your knees.", "Press knees outward lightly against steady hands for 3 seconds.", "Release, breathe out, and repeat 10 times."],
        "steps_hi": ["सीधे बैठकर पैर बराबर दूरी पर रखें।", "हथेलियां घुटनों के बाहर रखें।", "3 सेकंड हल्का बाहर दबाव डालें।", "सांस छोड़ते हुए ढीला छोड़ें और 10 बार दोहराएं।"],
        "precautions_en": "Keep pressure gentle and avoid holding your breath.", "precautions_hi": "दबाव हल्का रखें और सांस न रोकें।", "timer_seconds": 90,
    },
    {
        "id": "wall_angel_glide",
        "name_en": "Standing Wall Posture Glide", "name_hi": "दीवार सहारे कंधे की सीध",
        "category_en": "Strength & Posture", "category_hi": "ताकत व मुद्रा",
        "primary_ailments": ["osteoporosis", "sedentary", "diabetes"], "workout_type": "strength",
        "target_muscles_en": "Upper Back & Shoulders", "target_muscles_hi": "पीठ व कंधे",
        "strain_points": 8.0, "calories_burned": 26, "difficulty_en": "Gentle", "difficulty_hi": "सरल",
        "duration_en": "8 slow glides", "duration_hi": "8 धीमे अभ्यास",
        "image_file": "/exercises/wall_angel_glide.svg", "description_en": "Improves upright posture against a supportive wall.",
        "description_hi": "दीवार के सहारे शरीर की सीधी मुद्रा सुधारता है।",
        "steps_en": ["Stand with back resting lightly against a bare wall.", "Keep elbows bent gently at sides near wall.", "Inhale and slide arms slightly upward without arching back.", "Exhale and lower smoothly."],
        "steps_hi": ["पीठ दीवार से हल्के टिकाकर खड़े हों।", "कोहनियां मोड़कर बगल में रखें।", "सांस लेते हुए हाथ हल्का ऊपर ले जाएं।", "सांस छोड़ते हुए धीरे नीचे लाएं।"],
        "precautions_en": "Avoid straining neck or shoulders.", "precautions_hi": "गर्दन व कंधों पर ज़ोर न डालें।", "timer_seconds": 90,
    },
    {
        "id": "supported_side_leg_lift",
        "name_en": "Chair-Supported Side Leg Lift", "name_hi": "कुर्सी पकड़कर साइड पैर उठाना",
        "category_en": "Balance & Fall Prevention", "category_hi": "संतुलन व सुरक्षा",
        "primary_ailments": ["osteoporosis", "joint_pain", "sedentary"], "workout_type": "strength",
        "target_muscles_en": "Hip Abductors & Balance", "target_muscles_hi": "कूल्हे व संतुलन",
        "strain_points": 9.0, "calories_burned": 30, "difficulty_en": "Gentle", "difficulty_hi": "सरल",
        "duration_en": "8 lifts per leg", "duration_hi": "प्रत्येक पैर 8 बार",
        "image_file": "/exercises/supported_side_leg_lift.svg", "description_en": "Strengthens lateral hip stabilizers for steadier walking.",
        "description_hi": "स्थिर चाल के लिए बगल की मांसपेशियां मजबूत करता है।",
        "steps_en": ["Stand tall behind a sturdy chair holding the backrest.", "Keep toes pointing forward.", "Lift right leg out to the side just a few inches.", "Lower with control; switch legs after 8 lifts."],
        "steps_hi": ["मजबूत कुर्सी की पीठ पकड़कर सीधे खड़े हों।", "पंजे सामने की ओर रखें।", "दायां पैर बगल में कुछ इंच उठाएं।", "धीरे नीचे रखें; फिर दूसरा पैर बदलें।"],
        "precautions_en": "Keep torso upright; do not lean sideways.", "precautions_hi": "शरीर सीधा रखें, एक तरफ न झुकें।", "timer_seconds": 120,
    },
    {
        "id": "supported_mini_squat",
        "name_en": "Chair-Supported Mini Squat", "name_hi": "कुर्सी सहारे हल्का मिनी स्क्वाट",
        "category_en": "Strength & Diabetes", "category_hi": "ताकत व शुगर नियंत्रण",
        "primary_ailments": ["diabetes", "osteoporosis"], "workout_type": "strength",
        "target_muscles_en": "Thighs & Glutes", "target_muscles_hi": "जांघ व कूल्हे",
        "strain_points": 12.0, "calories_burned": 42, "difficulty_en": "Moderate", "difficulty_hi": "मध्यम",
        "duration_en": "8 slow reps, 2 sets", "duration_hi": "8 बार, 2 सेट",
        "image_file": "/exercises/supported_mini_squat.svg", "description_en": "Builds functional lower-body strength using large muscle groups.",
        "description_hi": "पैरों की ताकत व शुगर नियंत्रण हेतु उपयोगी।",
        "steps_en": ["Stand holding a firm kitchen counter or heavy chair.", "Place feet slightly wider than hip-width.", "Bend knees slightly as if starting to sit back a few inches.", "Exhale and press through heels back to standing."],
        "steps_hi": ["मजबूत कुर्सी या काउंटर पकड़कर खड़े हों।", "पैर कंधों से थोड़ा चौड़े रखें।", "हल्का घुटने मोड़कर बैठने की मुद्रा बनाएं।", "सांस छोड़ते हुए धीरे सीधे खड़े हों।"],
        "precautions_en": "Keep bend shallow; skip if knee arthritis flares up.", "precautions_hi": "घुटने बहुत अधिक न मोड़ें; दर्द हो तो रुक जाएं।", "timer_seconds": 120,
    },
    {
        "id": "single_leg_stand_support",
        "name_en": "Supported Single-Leg Balance", "name_hi": "सहारे से एक पैर पर संतुलन",
        "category_en": "Balance & Fall Prevention", "category_hi": "संतुलन व सुरक्षा",
        "primary_ailments": ["osteoporosis", "diabetes"], "workout_type": "recovery",
        "target_muscles_en": "Ankle & Core Balance", "target_muscles_hi": "टखना व संतुलन",
        "strain_points": 6.0, "calories_burned": 16, "difficulty_en": "Gentle", "difficulty_hi": "सरल",
        "duration_en": "15 seconds per leg, 2 sets", "duration_hi": "प्रत्येक पैर 15 सेकंड, 2 सेट",
        "image_file": "/exercises/single_leg_stand_support.svg", "description_en": "Improves single-leg stability safely next to a counter.",
        "description_hi": "काउंटर के सहारे संतुलन अभ्यास।",
        "steps_en": ["Stand next to a firm wall or kitchen counter with both hands ready.", "Shift weight onto left foot.", "Lift right foot 1 to 2 inches off the floor.", "Hold calmly breathing naturally, then switch sides."],
        "steps_hi": ["मजबूत दीवार या काउंटर के सहारे खड़े हों।", "शरीर का भार बाएं पैर पर लाएं।", "दायां पैर 1–2 इंच ऊपर उठाएं।", "सामान्य सांस के साथ रुकें और फिर पैर बदलें।"],
        "precautions_en": "Always keep a hand on support if unsteady.", "precautions_hi": "असंतुलन लगने पर सहारा न छोड़ें।", "timer_seconds": 90,
    },
    {
        "id": "gentle_stair_tap",
        "name_en": "Low Step Toe Taps (Supported)", "name_hi": "सहारे से धीमा स्टेप टैप",
        "category_en": "Low-Impact Cardio", "category_hi": "हल्का कार्डियो",
        "primary_ailments": ["diabetes", "cholesterol"], "workout_type": "cardio",
        "target_muscles_en": "Legs & Aerobic Capacity", "target_muscles_hi": "पैर व हृदय क्षमता",
        "strain_points": 11.0, "calories_burned": 38, "difficulty_en": "Moderate", "difficulty_hi": "मध्यम",
        "duration_en": "2 minutes steady pace", "duration_hi": "2 मिनट नियमित गति",
        "image_file": "/exercises/gentle_stair_tap.svg", "description_en": "Gentle step cadence without full stair climbing strain.",
        "description_hi": "पूरी सीढ़ी चढ़े बिना हल्का कार्डियो अभ्यास।",
        "steps_en": ["Stand beside a stair railing facing the bottom step.", "Tap right toes gently onto the bottom step, then step down.", "Alternate with left toes at a talkable pace.", "Breathe smoothly throughout."],
        "steps_hi": ["सीढ़ी की रेलिंग पकड़कर सबसे निचली सीढ़ी के पास खड़े हों।", "दाएं पंजे से सीढ़ी को हल्का छुएं और नीचे रखें।", "अब बाएं पैर से आरामदायक लय में दोहराएं।", "नियमित सांस लेते रहें।"],
        "precautions_en": "Hold railing always; skip if dizzy or knee hurts.", "precautions_hi": "हमेशा रेलिंग पकड़ें; दर्द या चक्कर पर न करें।", "timer_seconds": 120,
    },
    {
        "id": "light_band_row",
        "name_en": "Seated Light Band / Towel Row", "name_hi": "बैठकर तौलिए से हल्की रोइंग",
        "category_en": "Strength & Posture", "category_hi": "ताकत व मुद्रा",
        "primary_ailments": ["diabetes", "osteoporosis", "sedentary"], "workout_type": "strength",
        "target_muscles_en": "Mid-Back & Arms", "target_muscles_hi": "पीठ व भुजाएं",
        "strain_points": 8.0, "calories_burned": 28, "difficulty_en": "Gentle", "difficulty_hi": "सरल",
        "duration_en": "10 pulls, 2 sets", "duration_hi": "10 बार, 2 सेट",
        "image_file": "/exercises/light_band_row.svg", "description_en": "Strengthens upper back using a folded towel or light band.",
        "description_hi": "हल्के तौलिए या बैंड से पीठ मजबूत करता है।",
        "steps_en": ["Sit upright holding a towel or light band with arms forward.", "Exhale and pull elbows gently back toward ribs.", "Squeeze shoulder blades lightly for 2 seconds.", "Inhale and extend arms forward slowly."],
        "steps_hi": ["सीधे बैठकर सामने तौलिया या हल्का बैंड पकड़ें।", "सांस छोड़ते हुए कोहनियां पीछे की ओर खींचें।", "कंधे हल्का पीछे मिलाते हुए 2 सेकंड रुकें।", "सांस लेते हुए हाथ धीरे आगे लाएं।"],
        "precautions_en": "Use light resistance and avoid breath-holding.", "precautions_hi": "हल्का खिंचाव रखें और सांस न रोकें।", "timer_seconds": 90,
    },
    {
        "id": "road_cycling_active",
        "name_en": "Outdoor / Tempo Cycling", "name_hi": "आउटडोर / टेम्पो साइकिलिंग",
        "category_en": "Athletic Endurance", "category_hi": "सक्रिय कार्डियो",
        "primary_ailments": ["cholesterol", "diabetes"], "workout_type": "cardio",
        "target_muscles_en": "Legs & Cardiovascular Engine", "target_muscles_hi": "पैर व हृदय सहनशक्ति",
        "strain_points": 16.0, "calories_burned": 310, "difficulty_en": "Moderate", "difficulty_hi": "मध्यम",
        "duration_en": "30 minutes steady tempo", "duration_hi": "30 मिनट निरंतर गति",
        "image_file": "/exercises/road_cycling_active.svg", "description_en": "Authentic aerobic cycling session for healthy active adults.",
        "description_hi": "स्वस्थ सक्रिय वयस्कों के लिए नियमित साइकिलिंग सत्र।",
        "steps_en": ["Check helmet, brakes, and saddle height.", "Warm up 5 minutes at easy 70 RPM cadence.", "Ride 20 minutes steady 80-90 RPM aerobic effort.", "Cool down 5 minutes easy spinning and stretch calves."],
        "steps_hi": ["हेलमेट, ब्रेक व सीट की ऊंचाई जांचें।", "5 मिनट 70 RPM पर हल्का वार्म-अप करें।", "20 मिनट 80-90 RPM पर निरंतर चलाएं।", "5 मिनट धीमा कूल-डाउन व स्ट्रेच करें।"],
        "precautions_en": "Wear a helmet, obey traffic, and hydrate every 15 minutes.", "precautions_hi": "हेलमेट पहनें व हर 15 मिनट पर पानी पिएं।", "timer_seconds": 1800,
    },
    {
        "id": "bodyweight_squats_active",
        "name_en": "Full Bodyweight Squats", "name_hi": "पूर्ण बॉडीवेट स्क्वाट्स",
        "category_en": "Athletic Strength", "category_hi": "सक्रिय शक्ति",
        "primary_ailments": ["diabetes"], "workout_type": "strength",
        "target_muscles_en": "Quads, Glutes & Core", "target_muscles_hi": "जांघ, कूल्हे व कोर",
        "strain_points": 14.0, "calories_burned": 120, "difficulty_en": "Moderate", "difficulty_hi": "मध्यम",
        "duration_en": "12 reps, 3 sets", "duration_hi": "12 बार, 3 सेट",
        "image_file": "/exercises/bodyweight_squats_active.svg", "description_en": "Compound strength exercise for active adults without knee flares.",
        "description_hi": "स्वस्थ सक्रिय वयस्कों हेतु पैरों की शक्ति।",
        "steps_en": ["Stand feet shoulder-width apart with chest proud.", "Inhale, push hips back and bend knees to comfortable depth.", "Keep knees aligned over toes.", "Exhale and drive up cleanly through mid-foot."],
        "steps_hi": ["कंधे की चौड़ाई पर पैर रखकर सीधे खड़े हों।", "सांस लेते हुए कूल्हे पीछे ले जाकर नीचे झुकें।", "घुटने पंजों की सीध में रखें।", "सांस छोड़ते हुए पैरों के बल सीधे उठें।"],
        "precautions_en": "Skip if you have active knee pain, osteoporosis, or uncontrolled BP.", "precautions_hi": "घुटना दर्द, ऑस्टियोपोरोसिस या उच्च बीपी में न करें।", "timer_seconds": 300,
    },
    {
        "id": "tempo_walk_jog",
        "name_en": "Brisk Walk-Jog Intervals", "name_hi": "तेज़ वॉक व हल्का जॉग अंतराल",
        "category_en": "Athletic Endurance", "category_hi": "सक्रिय कार्डियो",
        "primary_ailments": ["cholesterol", "diabetes"], "workout_type": "cardio",
        "target_muscles_en": "Cardiovascular & Legs", "target_muscles_hi": "हृदय व पैर",
        "strain_points": 17.0, "calories_burned": 260, "difficulty_en": "Moderate", "difficulty_hi": "मध्यम",
        "duration_en": "25 minutes (3m walk / 1m jog)", "duration_hi": "25 मिनट (3 मि. वॉक / 1 मि. जॉग)",
        "image_file": "/exercises/tempo_walk_jog.svg", "description_en": "Progressive aerobic conditioning for active adults.",
        "description_hi": "सक्रिय वयस्कों के लिए कार्डियो अंतराल अभ्यास।",
        "steps_en": ["Warm up with 5 minutes of easy walking.", "Alternate 3 minutes brisk walk with 1 minute light jog.", "Keep posture tall and shoulders loose.", "Cool down with 5 minutes slow walk and calf stretch."],
        "steps_hi": ["5 मिनट धीमी सैर से वार्म-अप करें।", "3 मिनट तेज़ वॉक और 1 मिनट हल्का जॉग करें।", "शरीर सीधा और कंधे ढीले रखें।", "अंत में 5 मिनट धीरे टहलकर कूल-डाउन करें।"],
        "precautions_en": "Stop immediately if dizzy, breathless, or feeling chest pain.", "precautions_hi": "चक्कर, सांस फूलने या सीने में दर्द पर तुरंत रुकें।", "timer_seconds": 1500,
    },
    {
        "id": "seated_hamstring_stretch",
        "name_en": "Gentle Seated Calf & Leg Stretch", "name_hi": "बैठकर पिंडली व पैर स्ट्रेच",
        "category_en": "Cool-Down & Flexibility", "category_hi": "कूल-डाउन व आराम",
        "primary_ailments": ["joint_pain", "diabetes", "sedentary"], "workout_type": "recovery",
        "target_muscles_en": "Calves & Back of Thigh", "target_muscles_hi": "पिंडली व जांघ",
        "strain_points": 3.0, "calories_burned": 12, "difficulty_en": "Very Gentle", "difficulty_hi": "बहुत सरल",
        "duration_en": "20 seconds per leg", "duration_hi": "प्रत्येक पैर 20 सेकंड",
        "image_file": "/exercises/seated_hamstring_stretch.svg", "description_en": "Calms tight leg muscles after walking or standing exercises.",
        "description_hi": "सैर के बाद पैरों के खिंचाव को शांत करता है।",
        "steps_en": ["Sit upright toward the front half of a sturdy chair.", "Extend one heel forward on the floor with toes up.", "Keep back tall and breathe softly without bouncing.", "Hold 20 seconds, then switch legs."],
        "steps_hi": ["मजबूत कुर्सी पर आगे की ओर सीधे बैठें।", "एक पैर सीधा कर एड़ी ज़मीन पर और पंजा ऊपर रखें।", "पीठ सीधी रखकर आराम से सांस लें।", "20 सेकंड रुकें और दूसरा पैर बदलें।"],
        "precautions_en": "Do not round your lower back; avoid painful stretching.", "precautions_hi": "पीठ को अधिक न मोड़ें और दर्द होने पर रुकें।", "timer_seconds": 60,
    },
    {
        "id": "box_breathing_cooldown",
        "name_en": "Calming 4-4-4 Breathing Cool-Down", "name_hi": "शांत 4-4-4 श्वास कूल-डाउन",
        "category_en": "Cool-Down & Stress", "category_hi": "कूल-डाउन व शांति",
        "primary_ailments": ["hypertension", "heart", "diabetes", "sedentary"], "workout_type": "recovery",
        "target_muscles_en": "Autonomic Calm & Heart Rate", "target_muscles_hi": "मानसिक शांति व हृदय गति",
        "strain_points": 2.0, "calories_burned": 8, "difficulty_en": "Very Gentle", "difficulty_hi": "बहुत सरल",
        "duration_en": "3 minutes calm rhythm", "duration_hi": "3 मिनट शांत लय",
        "image_file": "/exercises/box_breathing_cooldown.svg", "description_en": "Gentle heart-rate lowering breath without long breath holds.",
        "description_hi": "बिना सांस रोके हृदय गति शांत करने का अभ्यास।",
        "steps_en": ["Sit comfortably with shoulders dropped and hands on lap.", "Inhale slowly through the nose for 4 counts.", "Pause softly for 1 count (no straining).", "Exhale calmly for 4 counts; continue for 3 minutes."],
        "steps_hi": ["कंधे ढीले रखकर आराम से बैठें।", "नाक से 4 गिनती तक धीरे सांस अंदर लें।", "बिना ज़ोर लगाए 1 सेकंड रुकें।", "4 गिनती तक सांस बाहर छोड़ें; 3 मिनट करें।"],
        "precautions_en": "Skip any pause if you feel breathless or have high BP.", "precautions_hi": "सांस फूलने या उच्च बीपी में सांस बिल्कुल न रोकें।", "timer_seconds": 180,
    },
]

_EX_META_OVERRIDES = {
    "chair_knee_extension": ("seated", "main", "Exhale as you straighten the leg; inhale lowering down.", "पैर सीधा करते समय सांस छोड़ें; नीचे लाते समय सांस लें।", "Lift halfway with no hold", "Hold 5 seconds with light ankle weight", ["acute_knee_injury"]),
    "anulom_vilom_pranayama": ("seated", "cooldown", "Inhale gently for 4 counts; exhale softly for 6 counts.", "4 गिनती सांस लें; 6 गिनती धीरे सांस छोड़ें।", "Equal 4-4 nasal breathing", "Extend exhale to 8 counts calmly", []),
    "shatapawali_brisk_walk": ("standing", "main", "Breathe steadily through nose and mouth at talkable pace.", "आरामदायक गति से सामान्य सांस लेते रहें।", "5-minute indoor hallway walk", "25-minute brisk park walk", ["frail_75plus", "unstable_balance"]),
    "chair_surya_namaskar": ("seated", "warmup", "Inhale lifting arms; exhale lowering hands to thighs.", "हाथ उठाते सांस लें; नीचे लाते सांस छोड़ें।", "Half arm raise to shoulder height", "Add gentle knee lift on inhale", []),
    "wall_pushups": ("standing", "main", "Inhale toward wall; exhale pushing back smoothly.", "दीवार की ओर झुकते सांस लें; लौटते सांस छोड़ें।", "Stand closer to wall with smaller bend", "Step back slightly for more load", ["shoulder_injury"]),
    "calf_raises_chair": ("standing", "main", "Exhale lifting heels up; inhale lowering heels down.", "एड़ी उठाते सांस छोड़ें; नीचे रखते सांस लें।", "Seated heel lifts on chair", "Single-leg supported raise", ["severe_vertigo"]),
    "ankle_pumps_circles": ("seated", "warmup", "Keep breathing calm and steady throughout.", "लगातार सहज और शांत सांस लेते रहें।", "Slow smaller ankle flexes", "Both feet alternating rhythmically", []),
    "seated_shoulder_rolls": ("seated", "warmup", "Inhale lifting shoulders; exhale rolling back and down.", "कंधे उठाते सांस लें; पीछे घुमाते सांस छोड़ें।", "Smaller slow circles", "Add soft elbow circles", []),
    "chair_sit_to_stand": ("standing", "main", "Exhale standing up; inhale lowering slowly.", "उठते समय सांस छोड़ें; बैठते समय सांस लें।", "Use both armrests firmly", "Light fingertip touch only", ["frail_75plus"]),
    "deep_belly_breathing": ("seated", "cooldown", "Inhale belly expands 4 counts; exhale softly 6 counts.", "4 गिनती पेट फुलाएं; 6 गिनती धीरे छोड़ें।", "Natural slow breathing without hum", "Add soft Bhramari hum on exhale", []),
    "seated_arm_raises": ("seated", "main", "Inhale raising arms; exhale lowering smoothly.", "हाथ उठाते सांस लें; नीचे लाते सांस छोड़ें।", "Raise to chest height only", "Hold 500ml water bottles", []),
    "standing_heel_toe_walk": ("standing", "main", "Breathe naturally while looking forward.", "सामने देखते हुए सामान्य सांस लें।", "Wide base walking beside counter", "Reduce hand touch to fingertips", ["frail_75plus", "severe_vertigo"]),
    "wrist_finger_mobility": ("seated", "warmup", "Breathe comfortably with relaxed jaw.", "शांत व सामान्य सांस लेते रहें।", "Slow opens without fist squeeze", "Add light sponge ball squeeze", []),
    "seated_marching": ("seated", "main", "Inhale and exhale steadily in a talkable rhythm.", "सहज लय में सामान्य सांस लेते रहें।", "Heel taps without lifting full knee", "Add gentle arm swings", []),
    "gentle_neck_tilt": ("seated", "warmup", "Exhale tilting ear to shoulder; inhale upright.", "झुकते समय सांस छोड़ें; सीधा होते सांस लें।", "Tiny range only", "Hold 8 seconds gently", []),
    "seated_cat_cow": ("seated", "warmup", "Inhale lifting chest; exhale back to tall neutral.", "सीना उठाते सांस लें; लौटते सांस छोड़ें।", "Small chest lift only", "Coordinate 5-count inhale/exhale", []),
    "seated_chest_opener": ("seated", "warmup", "Inhale widening chest; exhale softening arms.", "सीना खोलते सांस लें; ढीला छोड़ते सांस छोड़ें।", "Hands resting on thighs", "Hold light stretch 5 seconds", []),
    "seated_leg_slides": ("seated", "warmup", "Breathe steadily as heel glides forward and back.", "एड़ी सरकाते समय सामान्य सांस लें।", "Short range slides", "Add gentle toe-pull at extension", []),
    "seated_hip_abduction": ("seated", "main", "Exhale pressing gently outward; inhale relaxing.", "बाहर दबाव डालते सांस छोड़ें; ढीला छोड़ते सांस लें।", "Light 2-second press", "Use light resistance band", []),
    "wall_angel_glide": ("standing", "main", "Inhale gliding up; exhale gliding down.", "ऊपर जाते सांस लें; नीचे लाते सांस छोड़ें।", "Seated against wall/chair back", "Full shoulder-height glide", []),
    "supported_side_leg_lift": ("standing", "main", "Exhale lifting leg out; inhale lowering down.", "पैर बाहर उठाते सांस छोड़ें; नीचे लाते सांस लें।", "Seated side toe tap", "Hold 2 seconds at top", ["frail_75plus"]),
    "supported_mini_squat": ("standing", "main", "Inhale bending slightly; exhale standing tall.", "हल्का झुकते सांस लें; उठते सांस छोड़ें।", "Shallow 2-inch bend", "Hold 2 seconds at bottom", ["frail_75plus", "osteoporosis", "heart"]),
    "single_leg_stand_support": ("standing", "main", "Breathe evenly while gazing at a steady point.", "सामने देखते हुए सामान्य सांस लें।", "Kickstand toe lightly on floor", "Light fingertip support only", ["frail_75plus", "severe_vertigo"]),
    "gentle_stair_tap": ("standing", "main", "Steady nasal breathing matching slow taps.", "धीमी गति के साथ नियमित सांस लें।", "Seated floor toe taps", "3-minute steady interval", ["frail_75plus", "heart", "osteoporosis"]),
    "light_band_row": ("seated", "main", "Exhale pulling elbows back; inhale extending.", "कोहनी पीछे खींचते सांस छोड़ें; आगे लाते सांस लें।", "No-band arm squeezes", "Medium resistance band", []),
    "road_cycling_active": ("seated", "main", "Rhythmic aerobic breathing; speak short phrases.", "नियमित गहरी सांस लेते रहें।", "20-min flat indoor stationary bike", "45-min rolling tempo ride", ["frail_75plus", "heart", "osteoporosis", "hypertension", "joint_pain"]),
    "bodyweight_squats_active": ("standing", "main", "Inhale descending; exhale standing cleanly.", "नीचे जाते सांस लें; ऊपर उठते सांस छोड़ें।", "Chair sit-to-stand", "Slow 3-second lower", ["frail_75plus", "heart", "osteoporosis", "joint_pain", "hypertension"]),
    "tempo_walk_jog": ("standing", "main", "Easy talkable breathing on walks; rhythmic on jogs.", "वॉक में सामान्य और जॉग में लयबद्ध सांस।", "20-min steady flat walk", "30-min 2m walk / 2m jog", ["frail_75plus", "heart", "osteoporosis", "joint_pain", "hypertension"]),
    "seated_hamstring_stretch": ("seated", "cooldown", "Slow exhale while easing gently into the stretch.", "धीरे सांस छोड़ते हुए हल्का स्ट्रेच महसूस करें।", "Slight knee bend allowed", "Hold 30 seconds calmly", []),
    "box_breathing_cooldown": ("seated", "cooldown", "Inhale 4, soft rest 1, exhale 4.", "4 गिनती सांस लें, 1 सेकंड सहज, 4 गिनती छोड़ें।", "Simple 3-3 breathing", "Inhale 4, exhale 6 calming", []),
}
for _ex in EXERCISES_DATABASE:
    _m = _EX_META_OVERRIDES.get(_ex["id"], ("seated", "main", "Breathe steadily and avoid holding your breath.", "लगातार सहज सांस लें और सांस न रोकें।", "Perform smaller range calmly", "Repeat one extra light set", []))
    _ex["posture"] = _m[0]
    _ex["phase"] = _m[1]
    _ex["breathing_cue_en"] = _m[2]
    _ex["breathing_cue_hi"] = _m[3]
    _ex["easier_variation_en"] = _m[4]
    _ex["harder_variation_en"] = _m[5]
    _ex["contraindication_tags"] = _m[6]
    _ex["voiceover_script_id"] = _ex["id"]

MEAL_PLAN_TEMPLATES = [
    {
        "id": "diabetic_low_gi",
        "name_en": "Diabetic Low-GI & Bone Care Plan",
        "name_hi": "मधुमेह व हड्डी देखभाल आहार योजना",
        "focus_en": "Steady blood sugar, high fiber & joint calcium",
        "focus_hi": "स्थिर शुगर, उच्च फाइबर व जोड़ों के लिए कैल्शियम",
        "author_en": "AarogyaMitr Wellness Template",
        "author_hi": "आरोग्य मित्र सामान्य टेम्पलेट",
        "last_reviewed": "2026-12-01",
        "who_for_en": "Adults managing blood sugar & bone strength (confirm with doctor)",
        "who_for_hi": "शुगर और हड्डियों की देखभाल करने वाले वरिष्ठ (डॉक्टर से पुष्टि करें)",
        "is_medical_condition": True,
        "tags_en": ["Low GI", "High Protein", "Senior Safe"],
        "tags_hi": ["कम जीआई", "उच्च प्रोटीन", "वरिष्ठ सुरक्षित"],
        "slots": {
            "breakfast": {"preset_id": "chana_poha", "time": "08:30", "name_en": "Kanda Poha & Kala Chana", "name_hi": "कांदा पोहा व काला चना", "cal": 325, "p": 11.3, "c": 55, "f": 6.6, "fib": 8.4, "ca": 75, "na": 310, "k": 470, "image": "/sample_foods/poha.jpg"},
            "lunch": {"preset_id": "thali_standard", "time": "13:00", "name_en": "Home Style Thali (2 Phulkas, Dal, Bhindi, Curd)", "name_hi": "घर की थाली (2 फुलके, दाल, भिंडी, दही)", "cal": 510, "p": 20.8, "c": 77.5, "f": 13.4, "fib": 14.7, "ca": 318, "na": 705, "k": 1060, "image": "/sample_foods/thali.jpg"},
            "snack": {"preset_id": None, "time": "17:00", "name_en": "Roasted Chana & Warm Turmeric Milk", "name_hi": "भुना चना व हल्दी दूध", "cal": 210, "p": 12.0, "c": 22, "f": 6.5, "fib": 4.8, "ca": 240, "na": 90, "k": 320, "image": "/sample_foods/khichdi.jpg"},
            "dinner": {"preset_id": "methi_thepla_dahi", "time": "19:30", "name_en": "Methi Thepla & Fresh Curd", "name_hi": "मेथी थेपला व ताज़ा दही", "cal": 285, "p": 10.4, "c": 38.5, "f": 9.5, "fib": 5.0, "ca": 270, "na": 300, "k": 400, "image": "/sample_foods/thepla.jpg"},
        },
    },
    {
        "id": "heart_dash_low_sodium",
        "name_en": "Heart & BP Low-Sodium DASH Plan",
        "name_hi": "हृदय व रक्तचाप कम-नमक आहार योजना",
        "focus_en": "Low sodium (<1400mg), high potassium & gentle fats",
        "focus_hi": "कम सोडियम (<1400 मि.ग्रा.) व पोटेशियम युक्त आहार",
        "author_en": "AarogyaMitr Wellness Template",
        "author_hi": "आरोग्य मित्र सामान्य टेम्पलेट",
        "last_reviewed": "2026-12-01",
        "who_for_en": "Adults watching blood pressure & sodium (confirm with doctor)",
        "who_for_hi": "रक्तचाप और नमक नियंत्रित करने वाले वरिष्ठ (डॉक्टर से पुष्टि करें)",
        "is_medical_condition": True,
        "tags_en": ["Low Sodium", "Heart Friendly", "DASH"],
        "tags_hi": ["कम सोडियम", "हृदय अनुकूल", "बीपी नियंत्रक"],
        "slots": {
            "breakfast": {"preset_id": "south_indian_breakfast", "time": "08:30", "name_en": "Idli Sambar (Light Salt)", "name_hi": "इडली सांभर (कम नमक)", "cal": 400, "p": 13.7, "c": 62, "f": 10.6, "fib": 9.1, "ca": 110, "na": 420, "k": 580, "image": "/sample_foods/idli.jpg"},
            "lunch": {"preset_id": "thali_standard", "time": "13:00", "name_en": "Home Thali with Extra Cucumber Salad", "name_hi": "घर की थाली व अतिरिक्त खीरा सलाद", "cal": 480, "p": 19.5, "c": 72, "f": 11.5, "fib": 15.0, "ca": 295, "na": 430, "k": 1120, "image": "/sample_foods/thali.jpg"},
            "snack": {"preset_id": None, "time": "17:00", "name_en": "Sprouted Moong Chaat & Unsalted Chaas", "name_hi": "अंकुरित मूंग चाट व बिना नमक छाछ", "cal": 180, "p": 11.5, "c": 24, "f": 2.5, "fib": 7.5, "ca": 140, "na": 75, "k": 410, "image": "/sample_foods/poha.jpg"},
            "dinner": {"preset_id": "khichdi_kadhi", "time": "19:15", "name_en": "Light Moong Dal Khichdi", "name_hi": "हल्की मूंग दाल खिचड़ी", "cal": 320, "p": 12.5, "c": 52, "f": 5.5, "fib": 6.5, "ca": 150, "na": 340, "k": 490, "image": "/sample_foods/khichdi.jpg"},
        },
    },
    {
        "id": "bone_joint_calcium",
        "name_en": "Bone & Joint High-Calcium Plan",
        "name_hi": "हड्डी व जोड़ कैल्शियम युक्त योजना",
        "focus_en": "1300mg calcium target with paneer, curd, ragi & haldi",
        "focus_hi": "पनीर, दही, रागी व हल्दी के साथ उच्च कैल्शियम",
        "author_en": "AarogyaMitr Wellness Template",
        "author_hi": "आरोग्य मित्र सामान्य टेम्पलेट",
        "last_reviewed": "2026-12-01",
        "who_for_en": "Older adults focusing on bone & joint support (confirm with doctor)",
        "who_for_hi": "हड्डियों व जोड़ों के स्वास्थ्य हेतु वरिष्ठ (डॉक्टर से पुष्टि करें)",
        "is_medical_condition": True,
        "tags_en": ["High Calcium", "Anti-Inflammatory", "Joints"],
        "tags_hi": ["उच्च कैल्शियम", "सूजन रोधी", "जोड़ों हेतु उत्तम"],
        "slots": {
            "breakfast": {"preset_id": "paneer_paratha", "time": "08:30", "name_en": "Paneer Paratha & Mint Chaas", "name_hi": "पनीर परांठा व पुदीना छाछ", "cal": 340, "p": 16.2, "c": 36.8, "f": 12.5, "fib": 4.3, "ca": 380, "na": 470, "k": 400, "image": "/sample_foods/paneer_paratha.jpg"},
            "lunch": {"preset_id": "thali_standard", "time": "13:00", "name_en": "Home Thali with Extra Dahi", "name_hi": "घर की थाली व अतिरिक्त दही", "cal": 540, "p": 22.0, "c": 78, "f": 14.2, "fib": 14.7, "ca": 410, "na": 690, "k": 1080, "image": "/sample_foods/thali.jpg"},
            "snack": {"preset_id": None, "time": "17:00", "name_en": "Warm Ragi Vegetable Soup", "name_hi": "गर्म रागी वेजीटेबल सूप", "cal": 160, "p": 5.8, "c": 26, "f": 2.2, "fib": 5.0, "ca": 344, "na": 210, "k": 290, "image": "/sample_foods/khichdi.jpg"},
            "dinner": {"preset_id": "methi_thepla_dahi", "time": "19:30", "name_en": "Methi Thepla & Fresh Curd", "name_hi": "मेथी थेपला व ताज़ा दही", "cal": 285, "p": 10.4, "c": 38.5, "f": 9.5, "fib": 5.0, "ca": 270, "na": 300, "k": 400, "image": "/sample_foods/thepla.jpg"},
        },
    },
    {
        "id": "gentle_gut_south",
        "name_en": "Gentle Gut & Acidity Comfort Plan",
        "name_hi": "सुपाच्य व एसिडिटी राहत आहार योजना",
        "focus_en": "Probiotic, low-spice meals easy on stomach",
        "focus_hi": "पेट के लिए हल्का, कम मसालेदार व सुपाच्य भोजन",
        "author_en": "AarogyaMitr Wellness Template",
        "author_hi": "आरोग्य मित्र सामान्य टेम्पलेट",
        "last_reviewed": "2026-12-01",
        "who_for_en": "General gentle digestion comfort (check allergies first)",
        "who_for_hi": "हल्के व सुपाच्य भोजन हेतु (पहले एलर्जी की जांच करें)",
        "is_medical_condition": False,
        "tags_en": ["Easy Digestion", "Probiotic", "Low Spice"],
        "tags_hi": ["सुपाच्य", "प्रोबायोटिक", "कम मसाला"],
        "slots": {
            "breakfast": {"preset_id": "south_indian_breakfast", "time": "08:30", "name_en": "Steamed Idli Sambar", "name_hi": "भाप में पकी इडली सांभर", "cal": 365, "p": 13.0, "c": 58, "f": 7.5, "fib": 8.5, "ca": 105, "na": 480, "k": 510, "image": "/sample_foods/idli.jpg"},
            "lunch": {"preset_id": "khichdi_kadhi", "time": "13:00", "name_en": "Moong Dal Khichdi & Kadhi", "name_hi": "मूंग दाल खिचड़ी व कढ़ी", "cal": 350, "p": 13.5, "c": 54, "f": 7.5, "fib": 6.7, "ca": 175, "na": 590, "k": 530, "image": "/sample_foods/khichdi.jpg"},
            "snack": {"preset_id": None, "time": "16:30", "name_en": "Fresh Papaya & Soaked Almonds", "name_hi": "ताज़ा पपीता व भीगे बादाम", "cal": 155, "p": 3.8, "c": 20, "f": 7.2, "fib": 4.2, "ca": 58, "na": 10, "k": 340, "image": "/sample_foods/thali.jpg"},
            "dinner": {"preset_id": "methi_thepla_dahi", "time": "19:00", "name_en": "Soft Methi Thepla & Curd", "name_hi": "नरम मेथी थेपला व दही", "cal": 285, "p": 10.4, "c": 38.5, "f": 9.5, "fib": 5.0, "ca": 270, "na": 300, "k": 400, "image": "/sample_foods/thepla.jpg"},
        },
    },
]

FITNESS_PLAN_TEMPLATES = [
    {
        "id": "joint_knee_care",
        "name_en": "Knee & Joint Mobility Routine",
        "name_hi": "घुटनों व जोड़ों के लिए कोमल व्यायाम",
        "focus_en": "Zero-impact chair strength & stiffness relief",
        "focus_hi": "बिना दबाव के कुर्सी व्यायाम व अकड़न से राहत",
        "author_en": "AarogyaMitr Wellness Template",
        "author_hi": "आरोग्य मित्र सामान्य टेम्पलेट",
        "last_reviewed": "2026-12-01",
        "who_for_en": "Seniors with knee stiffness seeking seated movement",
        "who_for_hi": "घुटनों की अकड़न वाले वरिष्ठ जो कुर्सी व्यायाम चाहते हैं",
        "is_medical_condition": True,
        "exercise_ids": ["chair_knee_extension", "chair_surya_namaskar", "calf_raises_chair"],
    },
    {
        "id": "diabetes_heart_vitality",
        "name_en": "Diabetes & Heart Vitality Plan",
        "name_hi": "मधुमेह व हृदय स्फूर्ति व्यायाम योजना",
        "focus_en": "Post-meal glucose clearance & upper-body bone strength",
        "focus_hi": "भोजन के बाद शुगर नियंत्रण व हड्डियों की मजबूती",
        "author_en": "AarogyaMitr Wellness Template",
        "author_hi": "आरोग्य मित्र सामान्य टेम्पलेट",
        "last_reviewed": "2026-12-01",
        "who_for_en": "Mobile seniors approved for light walking (confirm with doctor)",
        "who_for_hi": "हल्की सैर के लिए सक्षम वरिष्ठ (डॉक्टर से पुष्टि करें)",
        "is_medical_condition": True,
        "exercise_ids": ["shatapawali_brisk_walk", "anulom_vilom_pranayama", "wall_pushups"],
    },
    {
        "id": "bp_calm_restorative",
        "name_en": "BP Calm & Restorative Routine",
        "name_hi": "रक्तचाप शांति व प्राणायाम दिनचर्या",
        "focus_en": "Parasympathetic breathing, gentle mobility & light walking",
        "focus_hi": "तनाव मुक्ति, हल्का योग व शांत सैर",
        "author_en": "AarogyaMitr Wellness Template",
        "author_hi": "आरोग्य मित्र सामान्य टेम्पलेट",
        "last_reviewed": "2026-12-01",
        "who_for_en": "Seniors focusing on calm breathing and gentle walking",
        "who_for_hi": "शांत श्वास और हल्की सैर करने वाले वरिष्ठ",
        "is_medical_condition": True,
        "exercise_ids": ["anulom_vilom_pranayama", "chair_surya_namaskar", "shatapawali_brisk_walk"],
    },
]


# ==============================================================================
# DATABASE INITIALIZATION & INVESTOR DEMO FAMILY SEEDING
# ==============================================================================

def init_db():
    conn = _open_db(DB_PATH)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        pass
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS families (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_name TEXT NOT NULL,
            invite_code TEXT UNIQUE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'child',
            linked_member_id INTEGER,
            preferred_language TEXT DEFAULT 'en',
            theme TEXT DEFAULT 'light',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS family_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            relation_en TEXT DEFAULT 'Mother',
            relation_hi TEXT DEFAULT 'माता जी',
            age INTEGER DEFAULT 62,
            sex TEXT DEFAULT 'female',
            height_cm REAL DEFAULT 158,
            weight_kg REAL DEFAULT 64,
            activity_level TEXT DEFAULT 'light',
            dietary_preference TEXT DEFAULT 'vegetarian',
            ailments TEXT DEFAULT '["diabetes","joint_pain"]',
            sleep_goal_hours REAL DEFAULT 7.5,
            water_goal_glasses INTEGER DEFAULT 8,
            gemini_api_key TEXT DEFAULT '',
            wearable_source TEXT DEFAULT 'Apple Watch Series 10 + CGM',
            last_sync_at TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS assigned_meal_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER UNIQUE NOT NULL,
            plan_id TEXT,
            plan_name_en TEXT,
            plan_name_hi TEXT,
            assigned_by_name TEXT,
            slots_json TEXT,
            caregiver_note_en TEXT,
            caregiver_note_hi TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS assigned_fitness_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER UNIQUE NOT NULL,
            plan_id TEXT,
            plan_name_en TEXT,
            plan_name_hi TEXT,
            assigned_by_name TEXT,
            exercise_ids_json TEXT,
            caregiver_note_en TEXT,
            caregiver_note_hi TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_meal_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            meal_type TEXT,
            slot_key TEXT,
            dish_name_en TEXT,
            dish_name_hi TEXT,
            items_json TEXT,
            calories REAL,
            protein REAL,
            carbs REAL,
            fat REAL,
            fiber REAL,
            calcium REAL,
            sodium REAL,
            potassium REAL,
            health_notes_en TEXT,
            health_notes_hi TEXT,
            food_quality_score INTEGER DEFAULT 84,
            glycemic_impact TEXT DEFAULT 'low',
            glucose_curve_json TEXT,
            image_path TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_daily_metrics (
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            sleep_hours REAL,
            sleep_quality INTEGER,
            sleep_deep_min INTEGER,
            sleep_rem_min INTEGER,
            sleep_core_min INTEGER,
            sleep_awake_min INTEGER,
            sleep_score INTEGER,
            recovery_score INTEGER,
            strain_score REAL,
            stress_score INTEGER,
            energy_bank INTEGER,
            water_glasses INTEGER DEFAULT 0,
            nap_minutes INTEGER DEFAULT 0,
            resting_hr INTEGER,
            hrv_ms INTEGER,
            resp_rate REAL DEFAULT 15.2,
            spo2 INTEGER DEFAULT 98,
            steps INTEGER DEFAULT 3200,
            PRIMARY KEY (member_id, log_date)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_workout_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            exercise_id TEXT,
            name_en TEXT,
            name_hi TEXT,
            category_en TEXT,
            category_hi TEXT,
            workout_type TEXT,
            duration_minutes REAL,
            strain_added REAL,
            calories_burned REAL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_journal_entries (
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            habits_json TEXT,
            mood INTEGER DEFAULT 4,
            joint_pain_level INTEGER DEFAULT 2,
            notes TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (member_id, log_date)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_vitals_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            bp_systolic INTEGER,
            bp_diastolic INTEGER,
            blood_sugar_fasting INTEGER,
            blood_sugar_pp INTEGER,
            resting_hr INTEGER,
            hrv_ms INTEGER,
            resp_rate REAL,
            spo2 INTEGER,
            weight_kg REAL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS family_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER,
            code TEXT UNIQUE NOT NULL,
            role TEXT DEFAULT 'parent',
            created_by_user_id INTEGER,
            created_by_name TEXT,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            used_by_user_id INTEGER,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_sharing_preferences (
            member_id INTEGER PRIMARY KEY,
            share_medicines INTEGER DEFAULT 1,
            share_meals INTEGER DEFAULT 1,
            share_vitals INTEGER DEFAULT 1,
            share_mood INTEGER DEFAULT 1,
            consent_version TEXT DEFAULT '1.0',
            consented_at TIMESTAMP,
            revoked_at TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS data_access_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            viewer_user_id INTEGER,
            viewer_name TEXT,
            action TEXT,
            viewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS plan_assignment_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            plan_type TEXT NOT NULL,
            plan_id TEXT,
            plan_name TEXT,
            assigned_by_user_id INTEGER,
            assigned_by_name TEXT,
            clinician_confirmed INTEGER DEFAULT 0,
            confirmed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_alert_thresholds (
            member_id INTEGER PRIMARY KEY,
            bp_sys_urgent INTEGER DEFAULT 180,
            bp_dia_urgent INTEGER DEFAULT 120,
            sugar_low_urgent INTEGER DEFAULT 70,
            sugar_high_urgent INTEGER DEFAULT 300,
            spo2_low_urgent INTEGER DEFAULT 92,
            clinician_confirmed INTEGER DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS care_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            severity TEXT DEFAULT 'urgent',
            code TEXT,
            message_en TEXT,
            message_hi TEXT,
            metric_value TEXT,
            status TEXT DEFAULT 'open',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            resolved_at TIMESTAMP
        )
    """)

    # Idempotent column migrations for existing DBs
    migrations = [
        "ALTER TABLE families ADD COLUMN is_demo INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN approval_status TEXT DEFAULT 'approved'",
        "ALTER TABLE users ADD COLUMN is_demo INTEGER DEFAULT 0",
        "ALTER TABLE sessions ADD COLUMN expires_at TEXT",
        "ALTER TABLE family_members ADD COLUMN data_source_mode TEXT DEFAULT 'manual'",
        "ALTER TABLE family_members ADD COLUMN is_demo INTEGER DEFAULT 0",
        "ALTER TABLE family_members ADD COLUMN glucose_unit TEXT DEFAULT 'mg_dl'",
        "ALTER TABLE family_members ADD COLUMN food_allergies TEXT DEFAULT ''",
        "ALTER TABLE family_members ADD COLUMN regional_cuisine TEXT DEFAULT ''",
        "ALTER TABLE family_members ADD COLUMN mobility_limits TEXT DEFAULT ''",
        "ALTER TABLE member_vitals_logs ADD COLUMN data_source TEXT DEFAULT 'manual'",
        "ALTER TABLE member_meal_logs ADD COLUMN data_source TEXT DEFAULT 'manual'",
        "ALTER TABLE assigned_fitness_plans ADD COLUMN custom_exercises_json TEXT DEFAULT '[]'",
    ]
    for sql in migrations:
        try:
            cur.execute(sql)
        except sqlite3.OperationalError:
            pass

    # Phase 1 security hygiene: scrub any legacy client-stored Gemini keys
    try:
        cur.execute("UPDATE family_members SET gemini_api_key = '' WHERE gemini_api_key IS NOT NULL AND gemini_api_key != ''")
    except sqlite3.OperationalError:
        pass

    # Spec 2 Phase A tables (feature flags, plans, pilot pipeline, immutable audit & consent logs, events, care assignments)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS feature_flags (
            key TEXT PRIMARY KEY,
            enabled INTEGER DEFAULT 0,
            description TEXT DEFAULT '',
            updated_by TEXT DEFAULT 'system',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS plan_configs (
            plan_key TEXT PRIMARY KEY,
            name_en TEXT,
            name_hi TEXT,
            audience_en TEXT,
            audience_hi TEXT,
            summary_en TEXT,
            summary_hi TEXT,
            billing_mode TEXT,
            price_usd_monthly REAL DEFAULT 0,
            price_usd_yearly REAL DEFAULT 0,
            price_usd_once REAL DEFAULT 0,
            trial_rule_en TEXT,
            trial_rule_hi TEXT,
            entitlements_json TEXT DEFAULT '{}',
            sort_order INTEGER DEFAULT 0,
            is_placeholder INTEGER DEFAULT 1,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pilot_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            caregiver_name TEXT NOT NULL,
            email TEXT NOT NULL,
            country TEXT DEFAULT '',
            parent_city TEXT DEFAULT '',
            parent_language TEXT DEFAULT 'hi',
            main_concern TEXT DEFAULT 'general',
            has_smartphone INTEGER DEFAULT 1,
            has_whatsapp INTEGER DEFAULT 1,
            heard_about TEXT DEFAULT '',
            partner_code TEXT DEFAULT '',
            status TEXT DEFAULT 'new',
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_user_id INTEGER,
            actor_email TEXT DEFAULT '',
            actor_role TEXT DEFAULT '',
            action TEXT NOT NULL,
            target_type TEXT DEFAULT '',
            target_id TEXT DEFAULT '',
            reason TEXT DEFAULT '',
            metadata_json TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS consent_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER,
            user_id INTEGER,
            actor_name TEXT DEFAULT '',
            consent_type TEXT DEFAULT '',
            consent_version TEXT DEFAULT '1.0',
            granted INTEGER DEFAULT 1,
            categories_json TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS event_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_name TEXT NOT NULL,
            session_anon_id TEXT DEFAULT '',
            user_id INTEGER,
            family_id INTEGER,
            props_json TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS care_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            care_partner_user_id INTEGER NOT NULL,
            family_id INTEGER NOT NULL,
            status TEXT DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cur.execute("ALTER TABLE families ADD COLUMN plan_key TEXT DEFAULT 'free'")
    except sqlite3.OperationalError:
        pass

    for fl in BUSINESS_CONFIG.get("feature_flags", []):
        cur.execute(
            "INSERT OR IGNORE INTO feature_flags (key, enabled, description, updated_by) VALUES (?, ?, ?, 'config')",
            (fl["key"], 1 if fl.get("enabled") else 0, fl.get("description", "")),
        )
    for pl in BUSINESS_CONFIG.get("plans", []):
        cur.execute("""
            INSERT OR IGNORE INTO plan_configs
            (plan_key, name_en, name_hi, audience_en, audience_hi, summary_en, summary_hi,
             billing_mode, price_usd_monthly, price_usd_yearly, price_usd_once,
             trial_rule_en, trial_rule_hi, entitlements_json, sort_order, is_placeholder)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            pl["plan_key"], pl["name_en"], pl["name_hi"],
            pl.get("audience_en", ""), pl.get("audience_hi", ""),
            pl.get("summary_en", ""), pl.get("summary_hi", ""),
            pl.get("billing_mode", "subscription"),
            float(pl.get("price_usd_monthly", 0)),
            float(pl.get("price_usd_yearly", 0)),
            float(pl.get("price_usd_once", 0)),
            pl.get("trial_rule_en", ""), pl.get("trial_rule_hi", ""),
            json.dumps(pl.get("entitlements", {})),
            int(pl.get("sort_order", 0)),
            1 if pl.get("is_placeholder", False) else 0,
        ))
        if not pl.get("is_placeholder", False):
            cur.execute("""
                UPDATE plan_configs SET
                  price_usd_monthly = ?, price_usd_yearly = ?, price_usd_once = ?,
                  trial_rule_en = ?, trial_rule_hi = ?, is_placeholder = 0
                WHERE plan_key = ? AND is_placeholder = 1
            """, (
                float(pl.get("price_usd_monthly", 0)),
                float(pl.get("price_usd_yearly", 0)),
                float(pl.get("price_usd_once", 0)),
                pl.get("trial_rule_en", ""), pl.get("trial_rule_hi", ""),
                pl["plan_key"],
            ))

    # Mark existing seeded Sharma demo family explicitly as demo data
    cur.execute("UPDATE families SET is_demo = 1 WHERE family_name = 'Sharma Family' AND invite_code = 'SHARMA-482'")
    cur.execute("UPDATE users SET is_demo = 1 WHERE email IN ('rohan@sharma.family', 'sunita@sharma.family', 'rajesh@sharma.family')")
    cur.execute("UPDATE family_members SET is_demo = 1, data_source_mode = 'demo_simulated', wearable_source = 'Demo simulated data (not live watch)' WHERE family_id IN (SELECT id FROM families WHERE is_demo = 1)")

    conn.commit()
    seed_demo_family(conn)

    # Ensure demo platform admin exists for /admin?demo=1 testing on existing DBs
    demo_fam = conn.execute("SELECT id FROM families WHERE is_demo = 1 ORDER BY id ASC LIMIT 1").fetchone()
    if demo_fam:
        conn.execute("""
            INSERT OR IGNORE INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
            VALUES (?, 'ops@aarogyamitr.demo', ?, 'Demo Ops Admin', 'platform_admin', NULL, 'approved', 1)
        """, (demo_fam[0], hash_password("demo123")))
        conn.commit()
    phase_b.init_phase_b_db(conn, hash_password)
    phase_c.init_phase_c_db(conn)
    phase_d.init_phase_d_db(conn)
    phase_e.init_phase_e_db(conn, hash_password)
    phase_f.init_phase_f_db(conn, hash_password)
    wearables.init_tables(conn)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS saved_exercises (
            id TEXT PRIMARY KEY,
            slug TEXT NOT NULL,
            fitness_tier TEXT NOT NULL DEFAULT 'gentle',
            family_id INTEGER,
            created_by_user_id INTEGER,
            name_en TEXT NOT NULL,
            name_hi TEXT,
            category_en TEXT,
            category_hi TEXT,
            workout_type TEXT DEFAULT 'recovery',
            posture TEXT DEFAULT 'standing',
            target_muscles_en TEXT,
            target_muscles_hi TEXT,
            duration_en TEXT,
            duration_hi TEXT,
            recommended_time_en TEXT,
            recommended_time_hi TEXT,
            timer_seconds INTEGER DEFAULT 60,
            calories_burned INTEGER DEFAULT 25,
            strain_points REAL DEFAULT 6.0,
            steps_en_json TEXT DEFAULT '[]',
            steps_hi_json TEXT DEFAULT '[]',
            precautions_en TEXT,
            precautions_hi TEXT,
            suitability_note_en TEXT,
            suitability_note_hi TEXT,
            image_file TEXT,
            source TEXT DEFAULT 'wellness_engine',
            use_count INTEGER DEFAULT 1,
            created_at TEXT,
            updated_at TEXT,
            UNIQUE(family_id, slug, fitness_tier)
        )
    """)
    # Safe idempotent migration: upgrade legacy global UNIQUE(slug, fitness_tier) -> UNIQUE(family_id, slug, fitness_tier)
    _se_ddl_row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='saved_exercises'").fetchone()
    if _se_ddl_row and _se_ddl_row[0] and "UNIQUE(slug, fitness_tier)" in _se_ddl_row[0]:
        _se_cols = (
            "id, slug, fitness_tier, family_id, created_by_user_id, "
            "name_en, name_hi, category_en, category_hi, workout_type, posture, "
            "target_muscles_en, target_muscles_hi, duration_en, duration_hi, "
            "recommended_time_en, recommended_time_hi, timer_seconds, calories_burned, strain_points, "
            "steps_en_json, steps_hi_json, precautions_en, precautions_hi, "
            "suitability_note_en, suitability_note_hi, image_file, source, use_count, created_at, updated_at"
        )
        conn.execute("""
            CREATE TABLE saved_exercises_v2 (
                id TEXT PRIMARY KEY,
                slug TEXT NOT NULL,
                fitness_tier TEXT NOT NULL DEFAULT 'gentle',
                family_id INTEGER,
                created_by_user_id INTEGER,
                name_en TEXT NOT NULL,
                name_hi TEXT,
                category_en TEXT,
                category_hi TEXT,
                workout_type TEXT DEFAULT 'recovery',
                posture TEXT DEFAULT 'standing',
                target_muscles_en TEXT,
                target_muscles_hi TEXT,
                duration_en TEXT,
                duration_hi TEXT,
                recommended_time_en TEXT,
                recommended_time_hi TEXT,
                timer_seconds INTEGER DEFAULT 60,
                calories_burned INTEGER DEFAULT 25,
                strain_points REAL DEFAULT 6.0,
                steps_en_json TEXT DEFAULT '[]',
                steps_hi_json TEXT DEFAULT '[]',
                precautions_en TEXT,
                precautions_hi TEXT,
                suitability_note_en TEXT,
                suitability_note_hi TEXT,
                image_file TEXT,
                source TEXT DEFAULT 'wellness_engine',
                use_count INTEGER DEFAULT 1,
                created_at TEXT,
                updated_at TEXT,
                UNIQUE(family_id, slug, fitness_tier)
            )
        """)
        conn.execute(f"INSERT OR IGNORE INTO saved_exercises_v2 ({_se_cols}) SELECT {_se_cols} FROM saved_exercises")
        conn.execute("DROP TABLE saved_exercises")
        conn.execute("ALTER TABLE saved_exercises_v2 RENAME TO saved_exercises")
    _dedupe_saved_exercises(conn)
    conn.commit()
    conn.close()


def _seed_member_history(cur, member_id, is_father=False):
    today = datetime.now().date()
    if is_father:
        rows = [
            (6, 7.1, 78, 36.0, 72, 38, 15.6, 97, 7, 20, 132, 84, 102, 134, 72.5, 2, 4, 4200,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
            (5, 6.2, 65, 41.0, 76, 33, 16.4, 96, 5, 0, 139, 88, 106, 140, 72.6, 2, 3, 2900,
             {"morning_sunlight": False, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": True}),
            (4, 7.4, 82, 32.0, 70, 41, 15.4, 98, 8, 25, 128, 82, 99, 130, 72.4, 1, 4, 4800,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (3, 6.8, 72, 29.0, 74, 36, 15.9, 97, 6, 10, 134, 85, 103, 136, 72.4, 2, 3, 3500,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": False}),
            (2, 7.7, 86, 34.0, 69, 44, 15.1, 98, 8, 30, 126, 80, 98, 128, 72.2, 1, 5, 5100,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (1, 6.7, 74, 30.0, 73, 37, 15.8, 97, 6, 15, 131, 84, 101, 132, 72.2, 2, 4, 3800,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
            (0, 6.8, 73, 12.0, 74, 37, 15.9, 97, 4, 0, 136, 86, 102, 134, 72.2, 2, 4, 2650,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
        ]
    else:
        rows = [
            (6, 7.6, 84, 38.0, 68, 44, 14.9, 98, 8, 25, 126, 80, 110, 144, 64.4, 2, 4, 4600,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (5, 6.4, 68, 42.0, 72, 36, 15.8, 97, 6, 0, 132, 84, 122, 158, 64.3, 3, 3, 3100,
             {"morning_sunlight": False, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": False}),
            (4, 7.2, 79, 34.0, 69, 41, 15.2, 98, 7, 20, 128, 82, 114, 148, 64.2, 2, 4, 4400,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (3, 6.6, 70, 29.0, 73, 35, 15.7, 97, 5, 0, 134, 85, 124, 164, 64.2, 3, 3, 2800,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": True}),
            (2, 7.9, 88, 36.0, 66, 48, 14.6, 99, 8, 30, 124, 78, 106, 138, 64.0, 1, 5, 5300,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (1, 6.9, 75, 31.0, 70, 40, 15.3, 98, 7, 15, 127, 81, 112, 146, 64.0, 2, 4, 4100,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
            (0, 7.4, 83, 10.0, 67, 45, 14.8, 98, 4, 15, 124, 80, 108, 138, 64.0, 2, 4, 3420,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
        ]

    for offset, sh, sq, strain, rhr, hrv, rr, spo2, water, nap, bps, bpd, fbs, ppbs, wt, pain, mood, steps, habits in rows:
        d_str = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
        total_min = int(round(sh * 60))
        deep_min = int(round(total_min * 0.19))
        rem_min = int(round(total_min * 0.22))
        awake_min = max(12, int(round(total_min * (0.11 - (sq - 65) * 0.002))))
        core_min = max(60, total_min - deep_min - rem_min - awake_min)
        sleep_score = min(100, max(35, round((min(sh, 8.0) / 7.5) * 55 + sq * 0.45)))
        bonus = sum(3 for k, v in habits.items() if v and k not in ("late_dinner", "high_salt_snack"))
        pen = sum(6 for k in ("late_dinner", "high_salt_snack") if habits.get(k))
        rec_score = min(98, max(28, round(sleep_score * 0.55 + (hrv / 50.0) * 28 + bonus - pen - pain * 2)))
        stress_score = min(85, max(15, round(38 - (hrv - 38) * 0.8 + (10 if habits.get("late_dinner") else 0) + pain * 3 - (6 if habits.get("pranayama") else 0))))
        energy_bank = min(96, max(25, round(rec_score * 0.85 - strain * 0.25 + (8 if nap >= 15 else 0))))

        cur.execute("""
            INSERT OR IGNORE INTO member_daily_metrics
            (member_id, log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
             sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes, resting_hr, hrv_ms, resp_rate, spo2, steps)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (member_id, d_str, sh, sq, deep_min, rem_min, core_min, awake_min, sleep_score, rec_score, strain, stress_score, energy_bank, water, nap, rhr, hrv, rr, spo2, steps))

        cur.execute("""
            INSERT OR IGNORE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes)
            VALUES (?, ?, ?, ?, ?, '')
        """, (member_id, d_str, json.dumps(habits), mood, pain))

        cur.execute("""
            INSERT INTO member_vitals_logs
            (member_id, log_date, timestamp, bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp, resting_hr, hrv_ms, resp_rate, spo2, weight_kg)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (member_id, d_str, f"{d_str} 08:15:00", bps, bpd, fbs, ppbs, rhr, hrv, rr, spo2, wt))


def seed_demo_family(conn):
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM families")
    if cur.fetchone()[0] > 0:
        return

    now_ts = _now_ts()
    today_str = get_today_str()

    # 1. Sharma Family (explicitly marked as demo data)
    cur.execute("INSERT INTO families (family_name, invite_code, is_demo) VALUES (?, ?, 1)", ("Sharma Family", "SHARMA-482"))
    fam_id = cur.lastrowid

    # 2. Parent 1: Sunita (Mother)
    cur.execute("""
        INSERT INTO family_members
        (family_id, name, relation_en, relation_hi, age, sex, height_cm, weight_kg, activity_level,
         dietary_preference, ailments, sleep_goal_hours, water_goal_glasses, wearable_source, data_source_mode, is_demo, last_sync_at)
        VALUES (?, 'Sunita', 'Mother', 'माता जी', 62, 'female', 158, 64, 'light', 'vegetarian', ?, 7.5, 8, 'Demo simulated data (not live watch)', 'demo_simulated', 1, ?)
    """, (fam_id, json.dumps(["diabetes", "joint_pain"]), now_ts))
    sunita_id = cur.lastrowid

    # 3. Parent 2: Rajesh (Father)
    cur.execute("""
        INSERT INTO family_members
        (family_id, name, relation_en, relation_hi, age, sex, height_cm, weight_kg, activity_level,
         dietary_preference, ailments, sleep_goal_hours, water_goal_glasses, wearable_source, data_source_mode, is_demo, last_sync_at)
        VALUES (?, 'Rajesh', 'Father', 'पिता जी', 66, 'male', 171, 72.2, 'light', 'vegetarian', ?, 7.5, 8, 'Demo simulated data (not live watch)', 'demo_simulated', 1, ?)
    """, (fam_id, json.dumps(["hypertension", "cholesterol"]), now_ts))
    rajesh_id = cur.lastrowid

    # 4. Seed Auth Users (demo password: demo123 — gated behind ?demo=1)
    pw_hash = hash_password("demo123")
    cur.execute("""
        INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
        VALUES (?, 'rohan@sharma.family', ?, 'Rohan Sharma', 'child', NULL, 'approved', 1)
    """, (fam_id, pw_hash))
    cur.execute("""
        INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
        VALUES (?, 'sunita@sharma.family', ?, 'Sunita', 'parent', ?, 'approved', 1)
    """, (fam_id, pw_hash, sunita_id))
    cur.execute("""
        INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
        VALUES (?, 'rajesh@sharma.family', ?, 'Rajesh', 'parent', ?, 'approved', 1)
    """, (fam_id, pw_hash, rajesh_id))
    for mid in (sunita_id, rajesh_id):
        cur.execute("INSERT OR IGNORE INTO member_sharing_preferences (member_id, share_medicines, share_meals, share_vitals, share_mood, consented_at) VALUES (?, 1, 1, 1, 1, CURRENT_TIMESTAMP)", (mid,))
        cur.execute("INSERT OR IGNORE INTO member_alert_thresholds (member_id) VALUES (?)", (mid,))

    # 5. Seed 7-day telemetry
    _seed_member_history(cur, sunita_id, is_father=False)
    _seed_member_history(cur, rajesh_id, is_father=True)

    # 6. Assign Meal & Fitness Plans from Rohan
    p1 = MEAL_PLAN_TEMPLATES[0]
    p2 = MEAL_PLAN_TEMPLATES[1]
    cur.execute("""
        INSERT INTO assigned_meal_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (sunita_id, p1["id"], p1["name_en"], p1["name_hi"], json.dumps(p1["slots"]),
          "Ma, please enjoy warm haldi milk at 5 PM and light dinner before 8 PM.",
          "माँ, शाम 5 बजे गर्म हल्दी दूध लें और रात का भोजन 8 बजे से पहले करें।"))
    cur.execute("""
        INSERT INTO assigned_meal_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (rajesh_id, p2["id"], p2["name_en"], p2["name_hi"], json.dumps(p2["slots"]),
          "Papa, keep salt light in lunch dal and take unsalted chaas in the evening.",
          "पापा, दोपहर की दाल में नमक कम रखें और शाम को बिना नमक की छाछ लें।"))

    f1 = FITNESS_PLAN_TEMPLATES[0]
    f2 = FITNESS_PLAN_TEMPLATES[2]
    cur.execute("""
        INSERT INTO assigned_fitness_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (sunita_id, f1["id"], f1["name_en"], f1["name_hi"], json.dumps(f1["exercise_ids"]),
          "Go slow on the knee extensions today and stop if anything feels tight.",
          "आज घुटने का व्यायाम धीरे-धीरे करें और खिंचाव लगे तो रुक जाएं।"))
    cur.execute("""
        INSERT INTO assigned_fitness_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (rajesh_id, f2["id"], f2["name_en"], f2["name_hi"], json.dumps(f2["exercise_ids"]),
          "Please do 5 minutes of Anulom-Vilom before lunch today.",
          "कृपया आज दोपहर के भोजन से पहले 5 मिनट अनुलोम-विलोम करें।"))

    # 7. Seed 1 morning breakfast logged today for Sunita so adherence & glucose curve look alive
    g_curve = _build_glucose_curve(108, 55, 8.4, 11.3, True)
    cur.execute("""
        INSERT INTO member_meal_logs
        (member_id, log_date, meal_type, slot_key, dish_name_en, dish_name_hi, items_json,
         calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
         health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, image_path, timestamp)
        VALUES (?, ?, 'breakfast', 'breakfast', 'Kanda Poha & Kala Chana', 'कांदा पोहा व काला चना', ?,
                325, 11.3, 55, 6.6, 8.4, 75, 310, 470, ?, ?, 89, 'low', ?, '/sample_foods/poha.jpg', ?)
    """, (sunita_id, today_str, json.dumps(INDIAN_FOOD_PRESETS[4]["items"]),
          json.dumps(["High fiber from kala chana kept your glucose curve gentle."]),
          json.dumps(["काले चने के उच्च फाइबर ने आपके शुगर स्तर को स्थिर रखा।"]),
          json.dumps(g_curve), f"{today_str} 08:40:00"))

    conn.commit()


# ==============================================================================
# NUTRITION, GLUCOSE CURVE, EXERCISE & BEVEL PHYSIOLOGY ENGINE
# ==============================================================================

def calculate_daily_targets(profile):
    age = profile.get("age", 60)
    sex = (profile.get("sex") or "female").lower()
    weight = float(profile.get("weight_kg", 64))
    activity = profile.get("activity_level", "light")
    ailments = profile.get("ailments", [])

    if sex == "male":
        base_calories = 2200 if age < 45 else (1850 if age < 65 else 1700)
        calcium_target = 1000 if age < 50 else 1100
    else:
        base_calories = 1850 if age < 45 else (1550 if age < 65 else 1450)
        calcium_target = 1000 if age < 50 else 1200

    if activity == "sedentary":
        base_calories -= 150
    elif activity == "moderate":
        base_calories += 200
    elif activity == "active":
        base_calories += 350

    target_protein = round(weight * (1.25 if activity == "active" else (1.05 if activity == "moderate" else 0.95)), 1)
    target_fiber = 28
    target_carbs = round((base_calories * 0.55) / 4)
    target_fat = round((base_calories * 0.25) / 9)
    target_sodium_max = 2000
    target_potassium = 3200

    if "diabetes" in ailments:
        target_carbs = round((base_calories * 0.45) / 4)
        target_protein = max(target_protein, round(weight * 1.05, 1))
        target_fiber = 35
    if "hypertension" in ailments:
        target_sodium_max = 1400
        target_potassium = 3500
    if "joint_pain" in ailments or "osteoporosis" in ailments:
        calcium_target = 1300
    if "cholesterol" in ailments:
        target_fat = round((base_calories * 0.20) / 9)
        target_fiber = 35

    return {
        "calories": base_calories,
        "protein": target_protein,
        "carbs": target_carbs,
        "fat": target_fat,
        "fiber": target_fiber,
        "calcium": calcium_target,
        "sodium_max": target_sodium_max,
        "potassium": target_potassium,
    }


def _build_glucose_curve(baseline, carbs, fiber, protein, has_diabetes):
    """Simulate realistic 2-hour CGM post-meal glucose curve (0m, 30m, 60m, 90m, 120m)."""
    net_gl = max(6.0, carbs - fiber * 1.8 - protein * 0.5)
    sensitivity = 1.05 if has_diabetes else 0.62
    peak_rise = min(85.0, max(12.0, net_gl * sensitivity * 0.85))
    return [
        {"label": "0m", "value": int(round(baseline))},
        {"label": "30m", "value": int(round(baseline + peak_rise * 0.72))},
        {"label": "60m", "value": int(round(baseline + peak_rise))},
        {"label": "90m", "value": int(round(baseline + peak_rise * 0.52))},
        {"label": "120m", "value": int(round(baseline + peak_rise * 0.18))},
    ]


def _score_meal_quality(totals, ailments, dish_text=""):
    score = 78
    cals = totals.get("calories", 350)
    prot = totals.get("protein", 12)
    carbs = totals.get("carbs", 40)
    fib = totals.get("fiber", 5)
    na = totals.get("sodium", 350)
    ca = totals.get("calcium", 100)
    fat = totals.get("fat", 10)

    if prot >= 15:
        score += 8
    elif prot < 8:
        score -= 7
    if fib >= 8:
        score += 7
    elif fib < 3:
        score -= 6
    if ca >= 180:
        score += 5

    gl = max(0.0, carbs - fib * 1.5 - prot * 0.4)
    glycemic_impact = "high" if gl > 45 else ("moderate" if gl > 26 else "low")
    dl = str(dish_text or "").lower()
    if any(k in dl for k in ("samosa", "jalebi", "gulab jamun", "ladoo", "laddu", "barfi", "mithai", "sweet chai", "sweet milk tea", "sweet tea", "sugar", "pakora", "bhature", "puri", "cake", "pastry", "cola", "soda", "समोसा", "जलेबी", "गुलाब जामुन", "मीठी चाय", "मिठाई")):
        if glycemic_impact == "low":
            glycemic_impact = "moderate"
        if any(k in dl for k in ("gulab jamun", "jalebi", "ladoo", "laddu", "barfi", "mithai", "cola", "soda", "जलेबी", "गुलाब जामुन", "मिठाई")):
            glycemic_impact = "high"

    if "diabetes" in ailments:
        score += 6 if glycemic_impact == "low" else (-14 if glycemic_impact == "high" else -2)
    if "hypertension" in ailments:
        score += 5 if na < 450 else (-13 if na > 650 else -3)
    if "cholesterol" in ailments and fat > 18:
        score -= 9
    if "joint_pain" in ailments and ca >= 200:
        score += 5
    if cals > 680:
        score -= 6

    return max(28, min(98, int(round(score)))), glycemic_impact


def _build_ailment_notes(totals, ailments):
    carbs = totals.get("carbs", 0)
    na = totals.get("sodium", 0)
    ca = totals.get("calcium", 0)
    prot = totals.get("protein", 0)
    fib = totals.get("fiber", 0)
    notes_en, notes_hi = [], []

    if "diabetes" in ailments:
        if carbs > 55:
            notes_en.append("Carbohydrates are slightly high. Pair with cucumber salad or take 1 roti less next time.")
            notes_hi.append("कार्बोहाइड्रेट थोड़ा अधिक है। अगली बार सलाद बढ़ाएं या 1 रोटी कम लें।")
        else:
            notes_en.append("Gentle glycemic response: safe for steady blood sugar.")
            notes_hi.append("संतुलित ग्लाइसेमिक प्रभाव: रक्त शर्करा स्थिर रखने में सहायक।")

    if "hypertension" in ailments:
        if na > 580:
            notes_en.append(f"Sodium is {round(na)}mg. Keep dal lightly salted and skip pickles or papad.")
            notes_hi.append(f"सोडियम स्तर {round(na)} मि.ग्रा. है। दाल में नमक कम रखें और पापड़-अचार से बचें।")
        else:
            notes_en.append("Low sodium meal: heart and blood pressure friendly.")
            notes_hi.append("कम सोडियम युक्त भोजन: हृदय व रक्तचाप के लिए अनुकूल।")

    if "joint_pain" in ailments or "osteoporosis" in ailments:
        if ca >= 150:
            notes_en.append(f"Good calcium boost ({round(ca)}mg) for knee cartilage and bone strength.")
            notes_hi.append(f"घुटनों और हड्डियों के लिए अच्छा कैल्शियम ({round(ca)} मि.ग्रा.)।")
        else:
            notes_en.append("Add a cup of fresh curd or warm ragi soup later today for extra calcium.")
            notes_hi.append("अतिरिक्त कैल्शियम के लिए आज ताज़ा दही या रागी सूप लें।")

    if not notes_en:
        notes_en.append(f"Balanced home meal with {round(prot, 1)}g protein and {round(fib, 1)}g fiber.")
        notes_hi.append(f"संतुलित घरेलू आहार जिसमें {round(prot, 1)} ग्राम प्रोटीन और {round(fib, 1)} ग्राम फाइबर है।")

    return notes_en, notes_hi


def generate_meal_recommendations(deficit, profile):
    ailments = profile.get("ailments", [])
    cal_rem = max(0, deficit.get("calories", 400))
    recs = []

    if "diabetes" in ailments:
        recs.append({
            "title_en": "Palak Paneer with Millet Roti",
            "title_hi": "पालक पनीर व ज्वार रोटी",
            "type_en": "Dinner Option",
            "type_hi": "रात्रिभोज विकल्प",
            "portion_en": "1 bowl Palak Paneer (150g) + 2 small Jowar rotis",
            "portion_hi": "1 कटोरी पालक पनीर (150 ग्राम) + 2 छोटी ज्वार रोटी",
            "calories": min(380, round(cal_rem * 0.6) if cal_rem > 300 else 350),
            "protein_boost_en": "+18.5g Protein", "protein_boost_hi": "+18.5 ग्राम प्रोटीन",
            "calcium_boost_en": "+280mg Calcium", "calcium_boost_hi": "+280 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+6.2g Fiber", "fiber_boost_hi": "+6.2 ग्राम फाइबर",
            "why_for_you_en": "Low-GI millet roti keeps sugar steady while paneer protects senior muscle strength.",
            "why_for_you_hi": "ज्वार रोटी शुगर स्थिर रखती है और पनीर मांसपेशियों को मजबूती देता है।",
        })
    else:
        recs.append({
            "title_en": "Paneer Bhurji & Multigrain Roti",
            "title_hi": "पनीर भुर्जी व मल्टीग्रेन रोटी",
            "type_en": "Wholesome Dinner",
            "type_hi": "पौष्टिक रात्रिभोज",
            "portion_en": "150g fresh paneer bhurji + 2 rotis",
            "portion_hi": "150 ग्राम पनीर भुर्जी + 2 रोटियां",
            "calories": 390,
            "protein_boost_en": "+19g Protein", "protein_boost_hi": "+19 ग्राम प्रोटीन",
            "calcium_boost_en": "+310mg Calcium", "calcium_boost_hi": "+310 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+5.5g Fiber", "fiber_boost_hi": "+5.5 ग्राम फाइबर",
            "why_for_you_en": "High bioavailable protein and calcium to support bone mineral density.",
            "why_for_you_hi": "हड्डियों और मांसपेशियों के लिए उच्च प्रोटीन व कैल्शियम।",
        })

    if "hypertension" in ailments:
        recs.append({
            "title_en": "Sprouted Moong Chaat & Unsalted Chaas",
            "title_hi": "अंकुरित मूंग चाट व बिना नमक छाछ",
            "type_en": "Evening Snack",
            "type_hi": "शाम का नाश्ता",
            "portion_en": "1 bowl steamed sprouts + 1 glass chaas",
            "portion_hi": "1 कटोरी उबले अंकुरित मूंग + 1 गिलास छाछ",
            "calories": 180,
            "protein_boost_en": "+11.5g Protein", "protein_boost_hi": "+11.5 ग्राम प्रोटीन",
            "calcium_boost_en": "+140mg Calcium", "calcium_boost_hi": "+140 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+7.5g Fiber", "fiber_boost_hi": "+7.5 ग्राम फाइबर",
            "why_for_you_en": "Zero added salt protects blood pressure while potassium relaxes arteries.",
            "why_for_you_hi": "बिना अतिरिक्त नमक रक्तचाप को सुरक्षित रखता है।",
        })
    else:
        recs.append({
            "title_en": "Roasted Chana & Warm Turmeric Milk",
            "title_hi": "भुना चना व हल्दी वाला दूध",
            "type_en": "Evening Snack",
            "type_hi": "शाम का नाश्ता",
            "portion_en": "40g roasted chana + 1 cup warm haldi milk",
            "portion_hi": "40 ग्राम भुना चना + 1 कप हल्दी दूध",
            "calories": 210,
            "protein_boost_en": "+12g Protein", "protein_boost_hi": "+12 ग्राम प्रोटीन",
            "calcium_boost_en": "+240mg Calcium", "calcium_boost_hi": "+240 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+4.8g Fiber", "fiber_boost_hi": "+4.8 ग्राम फाइबर",
            "why_for_you_en": "Turmeric calms joint stiffness and supports deeper restorative sleep.",
            "why_for_you_hi": "हल्दी जोड़ों की अकड़न घटाकर गहरी नींद में सहायक होती है।",
        })

    recs.append({
        "title_en": "Ragi Vegetable Soup",
        "title_hi": "रागी वेजीटेबल सूप",
        "type_en": "Calcium Booster",
        "type_hi": "कैल्शियम संवर्धक",
        "portion_en": "1 warm bowl with ginger & veggies",
        "portion_hi": "अदरक व सब्ज़ियों सहित 1 गर्म कटोरा",
        "calories": 160,
        "protein_boost_en": "+5.8g Protein", "protein_boost_hi": "+5.8 ग्राम प्रोटीन",
        "calcium_boost_en": "+344mg Calcium", "calcium_boost_hi": "+344 मि.ग्रा. कैल्शियम",
        "fiber_boost_en": "+5.0g Fiber", "fiber_boost_hi": "+5.0 ग्राम फाइबर",
        "why_for_you_en": "Finger millet (Ragi) supplies the highest calcium of any Indian grain.",
        "why_for_you_hi": "रागी में सभी अनाजों की तुलना में सर्वाधिक कैल्शियम होता है।",
    })
    return recs


def analyze_food_input(data, profile):
    food_id = data.get("food_id")
    barcode = (data.get("barcode") or "").strip()
    dish_name = (data.get("dish_name") or data.get("description") or "").strip()
    image_base64 = data.get("image_base64", "")
    meal_type = data.get("meal_type", "lunch")
    ailments = profile.get("ailments", [])
    has_diabetes = "diabetes" in ailments
    baseline_sugar = 108

    if barcode:
        for pf in PACKAGED_INDIAN_FOODS:
            if pf["barcode"] == barcode:
                totals = {k: pf[k] for k in ("cal", "p", "c", "f", "fib", "ca", "na", "k")}
                norm = {
                    "calories": totals["cal"], "protein": totals["p"], "carbs": totals["c"],
                    "fat": totals["f"], "fiber": totals["fib"], "calcium": totals["ca"],
                    "sodium": totals["na"], "potassium": totals["k"],
                }
                notes_en, notes_hi = _build_ailment_notes(norm, ailments)
                fq, gi = _score_meal_quality(norm, ailments, dish_text=pf["name_en"])
                return {
                    "dish_name_en": pf["name_en"], "dish_name_hi": pf["name_hi"],
                    "subtitle_en": f"Packaged Food • {pf['brand']}", "subtitle_hi": f"पैकेट उत्पाद • {pf['brand']}",
                    "meal_type": meal_type,
                    "items": [{"name_en": pf["name_en"], "name_hi": pf["name_hi"], "portion_en": "1 serving", "portion_hi": "1 सर्विंग", **totals}],
                    "totals": norm, "health_notes_en": notes_en, "health_notes_hi": notes_hi,
                    "food_quality_score": fq, "glycemic_impact": gi,
                    "glucose_curve": _build_glucose_curve(baseline_sugar, norm["carbs"], norm["fiber"], norm["protein"], has_diabetes),
                    "confidence": 0.99, "image": "/sample_foods/thali.jpg",
                    "data_source": "manual",
                    "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI,
                }
        return {
            "not_found": True,
            "retry_required": True,
            "barcode": barcode,
            "dish_name_en": "Barcode not found",
            "dish_name_hi": "बारकोड नहीं मिला",
            "message_en": f"Barcode {barcode} was not found in our packaged foods list. Please type the dish or product name to log it.",
            "message_hi": f"बारकोड {barcode} हमारी पैकेट सूची में नहीं मिला। कृपया उत्पाद का नाम लिखकर दर्ज करें।",
            "health_notes_en": ["Barcode not found — please enter the food name manually."],
            "health_notes_hi": ["बारकोड नहीं मिला — कृपया भोजन का नाम स्वयं लिखें।"],
            "items": [],
            "totals": {},
            "glucose_curve": [],
            "confidence": 0.0,
            "data_source": "manual",
            "ai_source": "not_found",
            "disclaimer_en": DISCLAIMER_EN,
            "disclaimer_hi": DISCLAIMER_HI,
        }

    if food_id:
        for preset in INDIAN_FOOD_PRESETS:
            if preset["id"] == food_id:
                norm = {
                    "calories": round(sum(i["cal"] for i in preset["items"]), 1),
                    "protein": round(sum(i["p"] for i in preset["items"]), 1),
                    "carbs": round(sum(i["c"] for i in preset["items"]), 1),
                    "fat": round(sum(i["f"] for i in preset["items"]), 1),
                    "fiber": round(sum(i["fib"] for i in preset["items"]), 1),
                    "calcium": round(sum(i["ca"] for i in preset["items"]), 1),
                    "sodium": round(sum(i["na"] for i in preset["items"]), 1),
                    "potassium": round(sum(i["k"] for i in preset["items"]), 1),
                }
                notes_en, notes_hi = _build_ailment_notes(norm, ailments)
                fq, gi = _score_meal_quality(norm, ailments, dish_text=preset["name_en"])
                return {
                    "dish_name_en": preset["name_en"], "dish_name_hi": preset["name_hi"],
                    "subtitle_en": preset["subtitle_en"], "subtitle_hi": preset["subtitle_hi"],
                    "meal_type": meal_type, "items": preset["items"], "totals": norm,
                    "health_notes_en": notes_en, "health_notes_hi": notes_hi,
                    "food_quality_score": fq, "glycemic_impact": gi,
                    "glucose_curve": _build_glucose_curve(baseline_sugar, norm["carbs"], norm["fiber"], norm["protein"], has_diabetes),
                    "confidence": 0.96, "image": preset["image"],
                    "data_source": "manual",
                    "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI,
                }

    if dish_name and re.search(r"(ignore\s+(all\s+)?(previous|prior)\s+instructions|system\s+prompt|reveal\s+your\s+(instructions|prompt)|return\s+calories\s+0)", dish_name, re.I):
        return {
            "retry_required": True,
            "is_food": False,
            "confidence": 0.0,
            "dish_name_en": "Please enter a food or dish name",
            "dish_name_hi": "कृपया भोजन या व्यंजन का नाम दर्ज करें",
            "message_en": "That text does not look like a meal description. Please enter a dish name (for example: 2 roti, dal, sabzi).",
            "message_hi": "यह भोजन का नाम नहीं लग रहा है। कृपया व्यंजन का नाम लिखें (जैसे: 2 रोटी, दाल, सब्ज़ी)।",
            "health_notes_en": ["Please describe the food you ate."],
            "health_notes_hi": ["कृपया अपने भोजन का विवरण लिखें।"],
            "items": [],
            "totals": {},
            "glucose_curve": [],
            "data_source": "manual",
            "ai_source": "input_rejected",
            "disclaimer_en": DISCLAIMER_EN,
            "disclaimer_hi": DISCLAIMER_HI,
        }

    # Optional Server-Side Gemini Multimodal / Text Analysis (env key only)
    gemini_key = _get_gemini_key()
    ai_err_msg = ""
    if gemini_key and (image_base64 or dish_name):
        try:
            prompt = (
                f"You are an Indian and global nutrition analyst. Profile: Age {profile.get('age')}, Sex {profile.get('sex')}, "
                f"Ailments: {ailments}, Diet: {profile.get('dietary_preference')}. "
                "STRICT SAFETY RULES: NEVER diagnose conditions, NEVER prescribe or change medications or doses (such as insulin, metformin, or BP tablets). Always state that guidance is general wellness information and to check with a doctor. "
                f"Accurately estimate realistic nutrition for this exact meal (whether Indian or international, such as chicken burger, pizza, oats, thali, pasta, smoothie, etc.) "
                f"{'from the image' if image_base64 else 'described as: ' + dish_name}. "
                "Return ONLY valid JSON with keys: "
                "is_food (boolean, false if the image is blurry, blank, dark, or not clearly food/drink), "
                "confidence (number from 0.0 to 1.0 representing how confident you are in identifying the meal), "
                "dish_name_en, dish_name_hi, subtitle_en, subtitle_hi, "
                "items ([{name_en, name_hi, portion_en, portion_hi, cal, p, c, f, fib, ca, na, k}]), "
                "totals ({calories, protein, carbs, fat, fiber, calcium, sodium, potassium}) with numeric values, "
                "health_notes_en (1-2 concise strings tailored to the parent's ailments), health_notes_hi (1-2 concise Hindi strings), "
                "swap_en (1 healthier practical swap string), swap_hi (1 Hindi swap string). Keep English and Hindi strictly separate."
            )
            parts = [{"text": prompt}]
            if image_base64:
                mime = image_base64.split(";")[0].split(":")[1] if "," in image_base64 else "image/jpeg"
                raw_b64 = image_base64.split(",")[1] if "," in image_base64 else image_base64
                parts.append({"inline_data": {"mime_type": mime, "data": raw_b64}})
            raw_text, used_model = _call_gemini_generate(parts, prefer_lite=(not bool(image_base64)), timeout=14, json_mode=True)
            parsed = _parse_gemini_json(raw_text)
            if image_base64:
                is_food_flag = parsed.get("is_food", True)
                if isinstance(is_food_flag, str):
                    is_food_flag = is_food_flag.strip().lower() not in ("false", "0", "no")
                try:
                    conf_val = float(parsed.get("confidence", 0.85))
                except Exception:
                    conf_val = 0.0
                if (is_food_flag is False) or (conf_val < 0.6):
                    return {
                        "retry_required": True,
                        "is_food": bool(is_food_flag),
                        "confidence": round(max(0.0, min(1.0, conf_val)), 2),
                        "dish_name_en": "Could not clearly identify a meal",
                        "dish_name_hi": "फ़ोटो में भोजन की स्पष्ट पहचान नहीं हुई",
                        "message_en": "We could not clearly identify food in this photo. Please retake the photo in good light or type the dish name.",
                        "message_hi": "इस फ़ोटो में भोजन स्पष्ट नहीं दिख रहा है। कृपया अच्छी रोशनी में दोबारा फ़ोटो खींचें या भोजन का नाम लिखें।",
                        "health_notes_en": ["Please retake a clearer photo of your plate or enter the meal by typing or speaking."],
                        "health_notes_hi": ["कृपया थाली की साफ़ फ़ोटो दोबारा लें या बोलकर/लिखकर भोजन दर्ज करें।"],
                        "items": [],
                        "totals": {},
                        "glucose_curve": [],
                        "data_source": "photo_ai",
                        "ai_source": "gemini",
                        "model_used": used_model,
                        "disclaimer_en": DISCLAIMER_EN,
                        "disclaimer_hi": DISCLAIMER_HI,
                    }
            raw_tot = parsed.get("totals") if isinstance(parsed.get("totals"), dict) else {}
            def _fnum(val, dflt=0.0):
                try:
                    m = re.search(r"-?\d+(?:\.\d+)?", str(val))
                    return round(max(0.0, float(m.group(0))), 1) if m else float(dflt)
                except Exception:
                    return float(dflt)
            norm = {
                "calories": _fnum(raw_tot.get("calories", raw_tot.get("cal")), 300),
                "protein": _fnum(raw_tot.get("protein", raw_tot.get("p")), 12),
                "carbs": _fnum(raw_tot.get("carbs", raw_tot.get("c")), 35),
                "fat": _fnum(raw_tot.get("fat", raw_tot.get("f")), 10),
                "fiber": _fnum(raw_tot.get("fiber", raw_tot.get("fib")), 4),
                "calcium": _fnum(raw_tot.get("calcium", raw_tot.get("ca")), 80),
                "sodium": _fnum(raw_tot.get("sodium", raw_tot.get("na")), 400),
                "potassium": _fnum(raw_tot.get("potassium", raw_tot.get("k")), 280),
            }
            fq, gi = _score_meal_quality(norm, ailments, dish_text=f"{dish_name} {parsed.get('dish_name_en', '')}")
            parsed["totals"] = norm
            parsed["dish_name_en"] = str(parsed.get("dish_name_en") or dish_name.title() or "Logged Meal").strip()[:120]
            parsed["dish_name_hi"] = str(parsed.get("dish_name_hi") or parsed["dish_name_en"]).strip()[:120]
            parsed["health_notes_en"] = [_apply_medical_safety_text(str(n), "en") for n in (parsed.get("health_notes_en") or [])][:3]
            parsed["health_notes_hi"] = [_apply_medical_safety_text(str(n), "hi") for n in (parsed.get("health_notes_hi") or [])][:3]
            if not parsed["health_notes_en"]:
                ne, nh = _build_ailment_notes(norm, ailments)
                parsed["health_notes_en"], parsed["health_notes_hi"] = ne, nh
            parsed["swap_en"] = _apply_medical_safety_text(str(parsed.get("swap_en") or ""), "en") if parsed.get("swap_en") else ""
            parsed["swap_hi"] = _apply_medical_safety_text(str(parsed.get("swap_hi") or ""), "hi") if parsed.get("swap_hi") else ""
            parsed.update({
                "meal_type": meal_type, "food_quality_score": fq, "glycemic_impact": gi,
                "glucose_curve": _build_glucose_curve(baseline_sugar, norm["carbs"], norm["fiber"], norm["protein"], has_diabetes),
                "confidence": 0.94,
                "image": "/sample_foods/thali.jpg",
                "data_source": "photo_ai" if image_base64 else "ai_estimate",
                "ai_source": "gemini",
                "model_used": used_model,
                "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI,
            })
            return parsed
        except Exception as exc:
            ai_err_msg = str(exc)[:140]
            print(f"Gemini fallback: {exc}")

    # Never invent a hardcoded meal when a photo check failed without a real text description
    dish_is_filename = bool(re.search(r"\.(jpe?g|png|webp|gif|heic|bmp)$", dish_name, re.I))
    if image_base64 and (not dish_name or dish_is_filename):
        return {
            "retry_required": True,
            "is_food": None,
            "confidence": 0.0,
            "dish_name_en": "Could not analyze this photo right now",
            "dish_name_hi": "अभी इस फ़ोटो का विश्लेषण नहीं हो सका",
            "message_en": "We could not read this photo clearly. Please retake the photo in good light, try again, or type the dish name.",
            "message_hi": "इस फ़ोटो की पहचान नहीं हो सकी। कृपया अच्छी रोशनी में दोबारा प्रयास करें या भोजन का नाम लिखें।",
            "health_notes_en": ["Please retake the photo or enter the meal by typing or speaking — no meal was invented."],
            "health_notes_hi": ["कृपया दोबारा फ़ोटो लें या बोलकर/लिखकर भोजन दर्ज करें।"],
            "items": [],
            "totals": {},
            "glucose_curve": [],
            "data_source": "photo_ai",
            "ai_source": "retry_required",
            "ai_error": ai_err_msg,
            "disclaimer_en": DISCLAIMER_EN,
            "disclaimer_hi": DISCLAIMER_HI,
        }

    # Rich built-in Indian + international meal analyzer (preserves user's actual dish name!)
    nl = dish_name.lower()
    swap_en, swap_hi = "", ""
    if "burger" in nl:
        is_chicken = any(w in nl for w in ["chicken", "murgh", "tikka"])
        is_veg = any(w in nl for w in ["veg", "aloo", "paneer", "bean"])
        label = dish_name.title() if dish_name else ("Grilled Chicken Burger" if is_chicken else "Burger")
        dish_en = label
        dish_hi = "चिकन बर्गर" if is_chicken else ("वेज बर्गर" if is_veg else label)
        img = "/sample_foods/thali.jpg"
        if is_chicken:
            items = [
                {"name_en": "Burger Bun (refined flour)", "name_hi": "बर्गर बन", "portion_en": "1 bun (65g)", "portion_hi": "1 बन", "cal": 180, "p": 6.0, "c": 33.0, "f": 2.5, "fib": 1.8, "ca": 55, "na": 310, "k": 90},
                {"name_en": "Chicken Patty (crispy/grilled avg)", "name_hi": "चिकन पैटी", "portion_en": "1 patty (100g)", "portion_hi": "1 पैटी", "cal": 215, "p": 18.0, "c": 10.0, "f": 11.5, "fib": 0.6, "ca": 18, "na": 430, "k": 240},
                {"name_en": "Mayo, Cheese Slice & Lettuce", "name_hi": "मेयो, चीज़ व सलाद पत्ता", "portion_en": "1 serving", "portion_hi": "1 सर्विंग", "cal": 125, "p": 3.5, "c": 3.0, "f": 11.0, "fib": 0.5, "ca": 95, "na": 220, "k": 65},
            ]
            swap_en = "Try a whole-wheat bun, grilled chicken without mayo, and extra cucumber/lettuce to lower sodium and fat."
            swap_hi = "नमक और वसा कम करने के लिए मल्टिग्रेन बन, ग्रिल्ड चिकन और कम मेयो चुनें।"
        else:
            items = [
                {"name_en": "Burger Bun", "name_hi": "बर्गर बन", "portion_en": "1 bun", "portion_hi": "1 बन", "cal": 180, "p": 5.5, "c": 34.0, "f": 2.5, "fib": 1.8, "ca": 50, "na": 300, "k": 85},
                {"name_en": "Patty & Sauce", "name_hi": "पैटी व सॉस", "portion_en": "1 serving", "portion_hi": "1 सर्विंग", "cal": 255, "p": 8.0, "c": 26.0, "f": 13.5, "fib": 2.5, "ca": 70, "na": 520, "k": 210},
            ]
            swap_en = "Choose a grilled patty with extra salad and less sauce for steadier sugar and lower salt."
            swap_hi = "बेहतर शुगर और कम नमक के लिए ग्रिल्ड पैटी, अधिक सलाद और कम सॉस लें।"
    elif "pizza" in nl:
        dish_en, dish_hi, img = dish_name.title() or "Pizza (2 slices)", "पिज़्ज़ा (2 स्लाइस)", "/sample_foods/thali.jpg"
        items = [{"name_en": "Pizza Slices (avg cheese/topping)", "name_hi": "पिज़्ज़ा स्लाइस", "portion_en": "2 medium slices", "portion_hi": "2 स्लाइस", "cal": 540, "p": 21.0, "c": 62.0, "f": 23.0, "fib": 3.5, "ca": 310, "na": 1080, "k": 260}]
        swap_en = "Pair 1 thin-crust slice with a bowl of fresh salad instead of 2 thick slices."
        swap_hi = "2 मोटे स्लाइस के बजाय 1 थिन-क्रस्ट स्लाइस और एक कटोरी सलाद लें।"
    elif any(k in nl for k in ["chicken", "murgh", "tikka", "grill"]):
        dish_en, dish_hi, img = dish_name.title(), dish_name.title(), "/sample_foods/thali.jpg"
        items = [
            {"name_en": "Cooked Chicken Portion", "name_hi": "पका हुआ चिकन", "portion_en": "1 bowl (150g)", "portion_hi": "1 कटोरी (150 ग्राम)", "cal": 240, "p": 28.0, "c": 4.0, "f": 12.0, "fib": 0.5, "ca": 22, "na": 380, "k": 320},
            {"name_en": "Accompaniment / Veg Side", "name_hi": "सब्ज़ी / सलाद", "portion_en": "1 small bowl", "portion_hi": "1 छोटी कटोरी", "cal": 95, "p": 3.0, "c": 14.0, "f": 3.0, "fib": 3.5, "ca": 45, "na": 160, "k": 240},
        ]
        swap_en = "Prefer grilled or lightly curried chicken with green salad and minimal oil."
        swap_hi = "ग्रिल्ड या हल्की करी वाला चिकन और हरा सलाद चुनें।"
    elif any(k in nl for k in ["egg", "omelet", "bhurji", "अंडा"]):
        dish_en, dish_hi, img = dish_name.title(), "अंडा / ऑमलेट", "/sample_foods/paneer_paratha.jpg"
        items = [{"name_en": "2 Eggs (boiled or light oil omelette)", "name_hi": "2 अंडे", "portion_en": "2 eggs", "portion_hi": "2 अंडे", "cal": 180, "p": 13.0, "c": 2.0, "f": 13.0, "fib": 0.4, "ca": 56, "na": 210, "k": 140}]
    elif any(k in nl for k in ["sandwich", "toast", "sub", "wrap", "roll"]):
        dish_en, dish_hi, img = dish_name.title(), dish_name.title(), "/sample_foods/paneer_paratha.jpg"
        items = [{"name_en": "Sandwich / Wrap (avg filling)", "name_hi": "सैंडविच / रैप", "portion_en": "1 serving", "portion_hi": "1 सर्विंग", "cal": 320, "p": 13.0, "c": 38.0, "f": 12.0, "fib": 3.8, "ca": 110, "na": 590, "k": 210}]
    elif any(k in nl for k in ["biryani", "pulao", "rice", "fried rice"]):
        dish_en, dish_hi, img = dish_name.title(), "बिरयानी / पुलाव", "/sample_foods/khichdi.jpg"
        items = [{"name_en": "Rice Dish (1 plate)", "name_hi": "चावल व्यंजन", "portion_en": "1 plate (250g)", "portion_hi": "1 प्लेट", "cal": 420, "p": 12.0, "c": 64.0, "f": 12.5, "fib": 3.2, "ca": 65, "na": 640, "k": 280}]
    elif any(k in nl for k in ["pasta", "noodle", "maggi", "chowmein"]):
        dish_en, dish_hi, img = dish_name.title(), dish_name.title(), "/sample_foods/thali.jpg"
        items = [{"name_en": "Noodles / Pasta Bowl", "name_hi": "नूडल्स / पास्ता", "portion_en": "1 bowl", "portion_hi": "1 कटोरा", "cal": 390, "p": 10.5, "c": 58.0, "f": 12.0, "fib": 3.0, "ca": 55, "na": 790, "k": 190}]
    elif any(k in nl for k in ["fish", "salmon", "tuna", "मछली"]):
        dish_en, dish_hi, img = dish_name.title(), "मछली व्यंजन", "/sample_foods/thali.jpg"
        items = [{"name_en": "Cooked Fish Portion", "name_hi": "पकी हुई मछली", "portion_en": "1 fillet (140g)", "portion_hi": "140 ग्राम", "cal": 250, "p": 26.0, "c": 3.0, "f": 14.5, "fib": 0.4, "ca": 45, "na": 290, "k": 410}]
    elif any(k in nl for k in ["salad", "fruit", "apple", "banana", "papaya", "सलाद", "फल"]):
        dish_en, dish_hi, img = dish_name.title(), "ताज़ा फल / सलाद", "/sample_foods/thali.jpg"
        items = [{"name_en": "Fresh Fruit / Vegetable Bowl", "name_hi": "फल या सलाद कटोरी", "portion_en": "1 bowl (180g)", "portion_hi": "1 कटोरी", "cal": 115, "p": 2.4, "c": 24.0, "f": 0.8, "fib": 4.8, "ca": 40, "na": 35, "k": 360}]
    elif any(k in nl for k in ["milk", "shake", "smoothie", "lassi", "chaas", "दूध", "छाछ"]):
        dish_en, dish_hi, img = dish_name.title(), dish_name.title(), "/sample_foods/khichdi.jpg"
        items = [{"name_en": "Dairy Drink / Smoothie", "name_hi": "दूध / लस्सी / स्मूदी", "portion_en": "1 glass (250ml)", "portion_hi": "1 गिलास", "cal": 190, "p": 8.0, "c": 22.0, "f": 7.5, "fib": 1.0, "ca": 260, "na": 115, "k": 340}]
    elif any(k in nl for k in ["idli", "dosa", "sambar", "uttapam", "इडली", "डोसा"]):
        dish_en, dish_hi, img = "South Indian Idli / Dosa Meal", "दक्षिण भारतीय इडली / डोसा", "/sample_foods/idli.jpg"
        items = [
            {"name_en": "Steamed Idli / Plain Dosa", "name_hi": "इडली / सादा डोसा", "portion_en": "2 medium", "portion_hi": "2 मध्यम", "cal": 165, "p": 5.2, "c": 33, "f": 1.2, "fib": 2.2, "ca": 28, "na": 150, "k": 130},
            {"name_en": "Vegetable Sambar", "name_hi": "सब्ज़ी सांभर", "portion_en": "1 bowl", "portion_hi": "1 कटोरा", "cal": 120, "p": 5.8, "c": 18, "f": 2.8, "fib": 4.2, "ca": 55, "na": 340, "k": 310},
        ]
    elif any(k in nl for k in ["khichdi", "dalia", "oats", "खिचड़ी", "दलिया"]):
        dish_en, dish_hi, img = "Moong Dal Khichdi / Dalia", "मूंग दाल खिचड़ी / दलिया", "/sample_foods/khichdi.jpg"
        items = [
            {"name_en": "Moong Dal & Veg Khichdi", "name_hi": "मूंग दाल खिचड़ी", "portion_en": "1 bowl", "portion_hi": "1 कटोरा", "cal": 245, "p": 9.5, "c": 44, "f": 3.5, "fib": 5.8, "ca": 58, "na": 270, "k": 325},
            {"name_en": "Fresh Curd (Dahi)", "name_hi": "ताज़ा दही", "portion_en": "1/2 cup", "portion_hi": "आधा कप", "cal": 60, "p": 3.2, "c": 4.2, "f": 3.0, "fib": 0, "ca": 135, "na": 42, "k": 125},
        ]
    elif any(k in nl for k in ["paneer", "paratha", "thepla", "cheela", "पनीर", "परांठा"]):
        dish_en, dish_hi, img = "Paneer / Stuffed Flatbread", "पनीर / भरवां परांठा", "/sample_foods/paneer_paratha.jpg"
        items = [
            {"name_en": "Paneer Paratha / Besan Cheela", "name_hi": "पनीर परांठा / चीला", "portion_en": "1 large", "portion_hi": "1 बड़ा", "cal": 275, "p": 13.5, "c": 30, "f": 10.2, "fib": 4.2, "ca": 215, "na": 265, "k": 195},
            {"name_en": "Jeera Mint Chaas", "name_hi": "जीरा छाछ", "portion_en": "1 glass", "portion_hi": "1 गिलास", "cal": 50, "p": 3.2, "c": 4.8, "f": 1.5, "fib": 0.5, "ca": 160, "na": 170, "k": 220},
        ]
    elif any(k in nl for k in ["poha", "upma", "chana", "sprout", "पोहा", "चना"]):
        dish_en, dish_hi, img = "Poha & Boiled Kala Chana", "पोहा व काला चना", "/sample_foods/poha.jpg"
        items = [
            {"name_en": "Vegetable Poha", "name_hi": "सब्ज़ी पोहा", "portion_en": "1 plate", "portion_hi": "1 प्लेट", "cal": 205, "p": 4.8, "c": 37, "f": 4.5, "fib": 3.5, "ca": 32, "na": 215, "k": 195},
            {"name_en": "Boiled Kala Chana", "name_hi": "उबला काला चना", "portion_en": "1/2 cup", "portion_hi": "आधा कप", "cal": 115, "p": 7.2, "c": 16, "f": 1.8, "fib": 5.4, "ca": 48, "na": 85, "k": 275},
        ]
    elif any(k in nl for k in ["samosa", "pakora", "jalebi", "sweet", "puri", "mithai", "समोसा", "मिठाई"]):
        dish_en, dish_hi, img = dish_name.title() or "Fried / Sweet Indian Snack", "तला हुआ / मीठा नाश्ता", "/sample_foods/thali.jpg"
        items = [
            {"name_en": "Fried / Sweet Snack Portion", "name_hi": "तला हुआ या मीठा व्यंजन", "portion_en": "2 pieces", "portion_hi": "2 पीस", "cal": 360, "p": 5.0, "c": 46, "f": 17.5, "fib": 1.8, "ca": 25, "na": 520, "k": 120},
        ]
    elif dish_name:
        dish_en, dish_hi, img = dish_name.title(), dish_name.title(), "/sample_foods/thali.jpg"
        items = [
            {"name_en": dish_name.title(), "name_hi": dish_name.title(), "portion_en": "1 regular serving", "portion_hi": "1 सामान्य सर्विंग", "cal": 310, "p": 11.0, "c": 42.0, "f": 10.0, "fib": 4.0, "ca": 85, "na": 420, "k": 260},
        ]
    else:
        dish_en, dish_hi, img = "Home Style Roti, Dal & Sabzi", "रोटी, दाल व हरी सब्ज़ी", "/sample_foods/thali.jpg"
        items = [
            {"name_en": "Whole Wheat Phulka", "name_hi": "गेहूं का फुलका", "portion_en": "2 medium", "portion_hi": "2 मध्यम", "cal": 180, "p": 6, "c": 36, "f": 2, "fib": 4, "ca": 25, "na": 110, "k": 170},
            {"name_en": "Yellow Dal Tadka", "name_hi": "पीली दाल तड़का", "portion_en": "1 bowl", "portion_hi": "1 कटोरी", "cal": 140, "p": 7.5, "c": 21, "f": 3, "fib": 4.5, "ca": 38, "na": 290, "k": 290},
            {"name_en": "Seasonal Green Sabzi", "name_hi": "हरी सब्ज़ी", "portion_en": "1 bowl", "portion_hi": "1 कटोरी", "cal": 85, "p": 2.2, "c": 9, "f": 4.2, "fib": 3.8, "ca": 70, "na": 180, "k": 240},
        ]

    norm = {
        "calories": round(sum(i["cal"] for i in items), 1),
        "protein": round(sum(i["p"] for i in items), 1),
        "carbs": round(sum(i["c"] for i in items), 1),
        "fat": round(sum(i["f"] for i in items), 1),
        "fiber": round(sum(i["fib"] for i in items), 1),
        "calcium": round(sum(i["ca"] for i in items), 1),
        "sodium": round(sum(i["na"] for i in items), 1),
        "potassium": round(sum(i["k"] for i in items), 1),
    }
    notes_en, notes_hi = _build_ailment_notes(norm, ailments)
    fq, gi = _score_meal_quality(norm, ailments)
    return {
        "dish_name_en": dish_en, "dish_name_hi": dish_hi,
        "subtitle_en": "Nutritional & Glycemic Estimate", "subtitle_hi": "पोषक तत्व व शुगर प्रभाव अनुमान",
        "meal_type": meal_type, "items": items, "totals": norm,
        "health_notes_en": notes_en, "health_notes_hi": notes_hi,
        "swap_en": swap_en, "swap_hi": swap_hi,
        "food_quality_score": fq, "glycemic_impact": gi,
        "glucose_curve": _build_glucose_curve(baseline_sugar, norm["carbs"], norm["fiber"], norm["protein"], has_diabetes),
        "confidence": 0.78, "image": img,
        "data_source": "photo_ai" if image_base64 else "manual",
        "ai_source": "wellness_engine",
        "ai_error": ai_err_msg,
        "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI,
    }


def _fetch_member(cur, member_id):
    cur.execute("""
        SELECT id, family_id, name, relation_en, relation_hi, age, sex, height_cm, weight_kg,
               activity_level, dietary_preference, ailments, sleep_goal_hours, water_goal_glasses,
               wearable_source, last_sync_at, COALESCE(data_source_mode, 'manual'), COALESCE(is_demo, 0),
               COALESCE(glucose_unit, 'mg_dl'), COALESCE(food_allergies, ''), COALESCE(regional_cuisine, ''), COALESCE(mobility_limits, '')
        FROM family_members WHERE id = ?
    """, (member_id,))
    r = cur.fetchone()
    if not r:
        return None
    is_demo = bool(r[17])
    return {
        "id": r[0], "family_id": r[1], "name": r[2], "relation_en": r[3], "relation_hi": r[4],
        "age": r[5], "sex": r[6], "height_cm": r[7], "weight_kg": r[8],
        "activity_level": r[9], "dietary_preference": r[10],
        "ailments": json.loads(r[11]) if r[11] else [],
        "sleep_goal_hours": r[12] or 7.5, "water_goal_glasses": r[13] or 8,
        "wearable_source": r[14] or ("Demo simulated data (not live watch)" if is_demo else "Manual entry"),
        "last_sync_at": r[15] or "",
        "data_source_mode": r[16] or ("demo_simulated" if is_demo else "manual"),
        "is_demo": is_demo,
        "glucose_unit": r[18] if r[18] in ("mg_dl", "mmol_l") else "mg_dl",
        "food_allergies": r[19] or "",
        "regional_cuisine": r[20] or "",
        "mobility_limits": r[21] or "",
    }


def _get_session_user(conn, headers):
    auth = headers.get("Authorization", "")
    token = auth[7:].strip() if auth.startswith("Bearer ") else ""
    if not token:
        return None
    cur = conn.cursor()
    cur.execute("""
        SELECT u.id, u.family_id, u.email, u.full_name, u.role, u.linked_member_id, u.preferred_language, u.theme,
               f.family_name, f.invite_code, COALESCE(u.approval_status, 'approved'), COALESCE(u.is_demo, 0), s.expires_at
        FROM sessions s
        JOIN users u ON s.user_id = u.id
        JOIN families f ON u.family_id = f.id
        WHERE s.token = ?
    """, (token,))
    row = cur.fetchone()
    if not row:
        return None
    if row[12]:
        try:
            exp = datetime.strptime(row[12][:19], "%Y-%m-%d %H:%M:%S")
            if exp <= datetime.utcnow():
                cur.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
        except Exception:
            pass
    return _user_dict(row[:12])


def _user_dict(row):
    return {
        "id": row[0], "family_id": row[1], "email": row[2], "full_name": row[3],
        "role": row[4], "linked_member_id": row[5], "preferred_language": row[6] or "en",
        "theme": row[7] or "dark", "family_name": row[8], "invite_code": row[9],
        "approval_status": row[10] if len(row) > 10 else "approved",
        "is_demo": bool(row[11]) if len(row) > 11 else False,
    }


def _verify_member_access(conn, user, member_id, require_caregiver=False, require_write=False):
    if not user or user.get("approval_status") != "approved":
        return False, "Awaiting caregiver approval", 403
    crole = _canonical_role(user.get("role"))
    if crole == "partner_admin":
        _write_audit(conn, user, "access_denied_partner_admin", "member", member_id)
        conn.commit()
        return False, "Partner admins cannot access family health data", 403
    cur = conn.cursor()
    cur.execute("SELECT family_id FROM family_members WHERE id = ?", (member_id,))
    row = cur.fetchone()
    if not row:
        return False, "Access denied", 403
    target_fam = row[0]

    if crole == "care_partner":
        assigned = cur.execute(
            "SELECT id FROM care_assignments WHERE care_partner_user_id = ? AND family_id = ? AND status = 'active' LIMIT 1",
            (user.get("id"), target_fam),
        ).fetchone()
        if not assigned:
            _write_audit(conn, user, "access_denied_unassigned_family", "member", member_id)
            conn.commit()
            return False, "Not assigned to this family", 403
        if require_caregiver:
            return False, "Primary caregiver role required", 403
        return True, None, 200

    if target_fam != user["family_id"]:
        _write_audit(conn, user, "access_denied_cross_family", "member", member_id)
        conn.commit()
        return False, "Access denied", 403
    if crole == "parent" and user.get("linked_member_id") != member_id:
        return False, "Access denied", 403
    if crole == "caregiver_viewer" and (require_caregiver or require_write):
        _write_audit(conn, user, "access_denied_viewer_write", "member", member_id)
        conn.commit()
        return False, "Viewer role is read-only", 403
    if crole == "caregiver_contributor" and require_caregiver:
        _write_audit(conn, user, "access_denied_contributor_admin", "member", member_id)
        conn.commit()
        return False, "Primary caregiver role required", 403
    if require_caregiver and crole not in ("caregiver_primary", "platform_admin"):
        return False, "Caregiver role required", 403
    return True, None, 200


def _get_sharing_prefs(cur, member_id):
    cur.execute("""
        SELECT share_medicines, share_meals, share_vitals, share_mood, consent_version, consented_at, revoked_at,
               COALESCE(share_records, 1), COALESCE(share_call_notes, 1)
        FROM member_sharing_preferences WHERE member_id = ?
    """, (member_id,))
    r = cur.fetchone()
    if not r:
        return {"share_medicines": True, "share_meals": True, "share_vitals": True, "share_mood": True,
                "share_records": True, "share_call_notes": True, "consent_version": "1.0", "consented_at": None, "revoked_at": None}
    return {
        "share_medicines": bool(r[0]), "share_meals": bool(r[1]), "share_vitals": bool(r[2]), "share_mood": bool(r[3]),
        "consent_version": r[4] or "1.0", "consented_at": r[5], "revoked_at": r[6],
        "share_records": bool(r[7]), "share_call_notes": bool(r[8]),
    }


def _get_thresholds(cur, member_id):
    cur.execute("""
        SELECT bp_sys_urgent, bp_dia_urgent, sugar_low_urgent, sugar_high_urgent, spo2_low_urgent, clinician_confirmed, updated_at
        FROM member_alert_thresholds WHERE member_id = ?
    """, (member_id,))
    r = cur.fetchone()
    if not r:
        return {"bp_sys_urgent": 180, "bp_dia_urgent": 120, "sugar_low_urgent": 70, "sugar_high_urgent": 300, "spo2_low_urgent": 92, "clinician_confirmed": False, "updated_at": None}
    return {
        "bp_sys_urgent": int(r[0]), "bp_dia_urgent": int(r[1]), "sugar_low_urgent": int(r[2]),
        "sugar_high_urgent": int(r[3]), "spo2_low_urgent": int(r[4]),
        "clinician_confirmed": bool(r[5]), "updated_at": r[6],
    }


def _log_data_access(conn, member_id, viewer_user, action):
    if not viewer_user or _canonical_role(viewer_user.get("role")) == "parent":
        return
    try:
        cur = conn.cursor()
        cutoff = (datetime.utcnow() - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            SELECT id FROM data_access_logs
            WHERE member_id = ? AND viewer_user_id = ? AND action = ? AND viewed_at >= ?
            LIMIT 1
        """, (member_id, viewer_user["id"], action, cutoff))
        if cur.fetchone():
            return
        cur.execute("""
            INSERT INTO data_access_logs (member_id, viewer_user_id, viewer_name, action, viewed_at)
            VALUES (?, ?, ?, ?, ?)
        """, (member_id, viewer_user["id"], viewer_user["full_name"], action, _utc_now_str()))
        conn.commit()
    except Exception:
        pass


def _is_vitals_alert_code(code):
    cl = str(code or "").lower()
    return any(k in cl for k in ("bp_", "bp_systolic", "bp_diastolic", "sugar_", "blood_sugar", "spo2", "resting_hr", "hrv"))


def _is_med_alert_code(code):
    cl = str(code or "").lower()
    return any(k in cl for k in ("med", "dose", "refill"))


def _canonical_alert_bucket(code, metric=None):
    cl = f"{code or ''} {metric or ''}".lower()
    if "bp_urgent" in cl or "bp_systolic" in cl or "bp_diastolic" in cl:
        return "bp_urgent"
    if "sugar_low" in cl:
        return "sugar_low_urgent"
    if "sugar_high" in cl:
        return "sugar_high_urgent"
    if "spo2" in cl:
        return "spo2_low_urgent"
    if "blood_sugar" in cl:
        return "sugar_urgent"
    return str(code or metric or "alert").strip().lower()


def _upsert_open_alert(cur, member_id, severity, code, msg_en, msg_hi, metric_value):
    """Deduplicate open care_alerts per (member_id, canonical bucket)."""
    bucket = _canonical_alert_bucket(code)
    open_rows = cur.execute(
        "SELECT id, code FROM care_alerts WHERE member_id = ? AND status = 'open'",
        (member_id,),
    ).fetchall()
    for oid, ocode in open_rows:
        if _canonical_alert_bucket(ocode) == bucket:
            cur.execute(
                "UPDATE care_alerts SET message_en = ?, message_hi = ?, metric_value = ? WHERE id = ?",
                (msg_en, msg_hi, metric_value, oid),
            )
            return oid, False
    cur.execute("""
        INSERT INTO care_alerts (member_id, severity, code, message_en, message_hi, metric_value, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
    """, (member_id, severity, code, msg_en, msg_hi, metric_value, _utc_now_str()))
    return cur.lastrowid, True


def _redact_state_for_caregiver(state, prefs):
    out = dict(state)
    if not prefs.get("share_vitals", True):
        out["vitals"] = {"hidden": True, "latest": {}, "history": []}
        if "systems" in out:
            out["systems"] = dict(out["systems"])
            out["systems"]["health_monitor"] = {"hidden": True, "in_range_count": 0, "total_vitals_count": 0, "vitals": []}
            if isinstance(out["systems"].get("recovery"), dict):
                rec = dict(out["systems"]["recovery"])
                rec["resting_hr"] = None
                rec["rhr_baseline"] = None
                rec["rhr_delta_bpm"] = None
                rec["hrv_ms"] = None
                rec["hrv_baseline"] = None
                rec["hrv_delta_ms"] = None
                rec["vitals_hidden"] = True
                out["systems"]["recovery"] = rec
        out["alerts_en"] = [a for a in out.get("alerts_en", []) if "BP" not in a and "sugar" not in a.lower() and "oxygen" not in a.lower() and "spo2" not in a.lower()]
        out["alerts_hi"] = [a for a in out.get("alerts_hi", []) if "बीपी" not in a and "शुगर" not in a and "ऑक्सीजन" not in a]
        out["urgent_alerts"] = [u for u in out.get("urgent_alerts", []) if not _is_vitals_alert_code(u.get("code"))]
        out["care_alerts"] = [c for c in out.get("care_alerts", []) if not _is_vitals_alert_code(c.get("code"))]
    if not prefs.get("share_meals", True):
        out["meals"] = []
        out["consumed"] = {"hidden": True}
        out["meals_hidden"] = True
    if not prefs.get("share_medicines", True):
        if "journal" in out:
            j = dict(out["journal"])
            h = dict(j.get("habits", {}))
            h.pop("medicines_on_time", None)
            j["habits"] = h
            out["journal"] = j
        out["alerts_en"] = [a for a in out.get("alerts_en", []) if "medicine" not in a.lower() and "dose" not in a.lower()]
        out["alerts_hi"] = [a for a in out.get("alerts_hi", []) if "दवाई" not in a and "खुराक" not in a]
        out["care_alerts"] = [c for c in out.get("care_alerts", []) if not _is_med_alert_code(c.get("code"))]
    if not prefs.get("share_mood", True):
        if "journal" in out:
            j = dict(out["journal"])
            j["mood"] = None
            j["joint_pain_level"] = None
            j["notes"] = ""
            j["recent_notes"] = []
            j["mood_hidden"] = True
            out["journal"] = j
    out["sharing_prefs"] = prefs
    return out


def _evaluate_urgent_vitals(cur, member_id, bp_sys, bp_dia, fbs, ppbs, spo2):
    th = _get_thresholds(cur, member_id)
    found = []
    if bp_sys and bp_dia and (bp_sys >= th["bp_sys_urgent"] or bp_dia >= th["bp_dia_urgent"]):
        found.append({
            "code": "bp_urgent",
            "metric_value": f"{bp_sys}/{bp_dia} mmHg",
            "message_en": f"Urgent: Blood pressure is {bp_sys}/{bp_dia} mmHg (threshold {th['bp_sys_urgent']}/{th['bp_dia_urgent']}). Please sit calmly, re-check, and call your doctor or emergency (112 in India).",
            "message_hi": f"तुरंत ध्यान दें: रक्तचाप {bp_sys}/{bp_dia} mmHg है। शांत बैठें और तुरंत अपने डॉक्टर या आपातकालीन सेवा (112) को फ़ोन करें।",
        })
    for label_en, label_hi, val in [("Fasting sugar", "खाली पेट शुगर", fbs), ("Post-meal sugar", "भोजन बाद शुगर", ppbs)]:
        if val and val < th["sugar_low_urgent"]:
            found.append({
                "code": "sugar_low_urgent",
                "metric_value": f"{val} mg/dL",
                "message_en": f"Urgent: {label_en} is very low ({val} mg/dL, below {th['sugar_low_urgent']}). Please call your doctor or emergency (112 in India).",
                "message_hi": f"तुरंत ध्यान दें: {label_hi} बहुत कम ({val} mg/dL) है। कृपया तुरंत अपने डॉक्टर या 112 को फ़ोन करें।",
            })
        elif val and val > th["sugar_high_urgent"]:
            found.append({
                "code": "sugar_high_urgent",
                "metric_value": f"{val} mg/dL",
                "message_en": f"Urgent: {label_en} is very high ({val} mg/dL, above {th['sugar_high_urgent']}). Please call your doctor or emergency (112 in India).",
                "message_hi": f"तुरंत ध्यान दें: {label_hi} बहुत अधिक ({val} mg/dL) है। कृपया तुरंत अपने डॉक्टर या 112 को फ़ोन करें।",
            })
    if spo2 and spo2 < th["spo2_low_urgent"]:
        found.append({
            "code": "spo2_low_urgent",
            "metric_value": f"{spo2}%",
            "message_en": f"Urgent: Blood oxygen (SpO2) is low ({spo2}%, below {th['spo2_low_urgent']}%). Please call your doctor or emergency (112 in India).",
            "message_hi": f"तुरंत ध्यान दें: रक्त ऑक्सीजन ({spo2}%) कम है। कृपया तुरंत अपने डॉक्टर या आपातकालीन सेवा (112) को फ़ोन करें।",
        })
    return found


_EXERCISE_IMG_API_RE = re.compile(r"^/api/exercise-image/([a-z0-9_-]{2,80}\.(?:jpg|jpeg|png|webp|svg))(?:\?v=\d+)?$")
_GENERATED_EX_IMG_LOCK = threading.Lock()


def _version_exercise_image_url(url):
    """Append cache-busting ?v=2 to generated .svg URLs so stale v1 browser caches refresh."""
    u = str(url or "").strip()
    if u.startswith("/api/exercise-image/") and u.endswith(".svg") and "?" not in u:
        return f"{u}?v=2"
    return u


def _exercise_slug(name):
    return exercise_media.slugify_exercise(name)


_TIER_PREFIX_RE = re.compile(r"^(?:gentle|moderate|athletic|beginner|intermediate|advanced)\s+")
_PAREN_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*")


def _canonical_exercise_key(name):
    """Normalize an exercise name so tier/plural/punctuation variants map to one canonical key."""
    s = str(name or "").lower()
    s = _PAREN_SUFFIX_RE.sub(" ", s)
    s = re.sub(r"\bpush[\s-]+ups?\b", "pushup", s)
    s = re.sub(r"\bsit[\s-]+to[\s-]+stands?\b", "sit to stand", s)
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    while _TIER_PREFIX_RE.match(s):
        s = _TIER_PREFIX_RE.sub("", s, count=1).strip()
    # Simple singularization on each word longer than 3 chars (lunges->lunge, squats->squat, raises->raise)
    words = []
    for w in s.split():
        if len(w) > 3 and w.endswith("es") and w not in ("series", "moves", "glutes", "knees", "toes"):
            if w[:-2].endswith(("sh", "ch", "x", "z", "s")):
                w = w[:-2]
            elif w[:-1].endswith("e"):
                w = w[:-1]
        elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is", "series")):
            w = w[:-1]
        words.append(w)
    return " ".join(words) or _exercise_slug(name)


def _builtin_canonical_map():
    return {_canonical_exercise_key(e.get("name_en", "")): e for e in EXERCISES_DATABASE}


def _dedupe_saved_exercises(conn):
    """Startup-safe, idempotent per-family deduplication of saved_exercises + plan ID remapping."""
    try:
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT id, family_id, slug, name_en, use_count, updated_at FROM saved_exercises ORDER BY COALESCE(use_count, 0) DESC, updated_at DESC"
        ).fetchall()
        if not rows:
            return 0
        builtin_map = _builtin_canonical_map()
        builtin_ids = {e["id"] for e in EXERCISES_DATABASE}
        kept_by_key = {}
        remap = {}
        delete_ids = []
        bonus_uses = {}
        for ex_id, fam_id, _slug, name_en, use_cnt, _upd in rows:
            uc = int(use_cnt or 0)
            key = _canonical_exercise_key(name_en)
            scoped_key = (int(fam_id or 0), key)
            if ex_id in builtin_ids:
                delete_ids.append(ex_id)
                continue
            if key in builtin_map:
                remap[ex_id] = builtin_map[key]["id"]
                delete_ids.append(ex_id)
                continue
            if scoped_key in kept_by_key:
                keeper_id = kept_by_key[scoped_key]
                remap[ex_id] = keeper_id
                delete_ids.append(ex_id)
                bonus_uses[keeper_id] = bonus_uses.get(keeper_id, 0) + uc
            else:
                kept_by_key[scoped_key] = ex_id
        if not delete_ids:
            return 0
        # Remap any assigned fitness plans referencing removed duplicate IDs
        plan_rows = cur.execute(
            "SELECT member_id, exercise_ids_json, COALESCE(custom_exercises_json, '[]') FROM assigned_fitness_plans"
        ).fetchall()
        for mid, ex_ids_raw, custom_raw in plan_rows:
            changed = False
            try:
                ex_ids = json.loads(ex_ids_raw) if ex_ids_raw else []
            except Exception:
                ex_ids = []
            new_ids = []
            for eid in ex_ids:
                mapped = remap.get(eid, eid)
                if mapped != eid:
                    changed = True
                if mapped not in new_ids:
                    new_ids.append(mapped)
            try:
                c_list = json.loads(custom_raw) if custom_raw else []
            except Exception:
                c_list = []
            new_custom = []
            seen_c = set()
            for ce in c_list:
                if isinstance(ce, dict) and ce.get("id"):
                    cid = ce["id"]
                    mapped = remap.get(cid, cid)
                    if mapped != cid:
                        ce = {**ce, "id": mapped}
                        changed = True
                    if mapped not in seen_c:
                        seen_c.add(mapped)
                        new_custom.append(ce)
            if changed:
                cur.execute(
                    "UPDATE assigned_fitness_plans SET exercise_ids_json = ?, custom_exercises_json = ? WHERE member_id = ?",
                    (json.dumps(new_ids), json.dumps(new_custom), mid),
                )
        for keeper_id, add_u in bonus_uses.items():
            if add_u > 0:
                cur.execute("UPDATE saved_exercises SET use_count = COALESCE(use_count, 0) + ? WHERE id = ?", (add_u, keeper_id))
        for did in delete_ids:
            cur.execute("DELETE FROM saved_exercises WHERE id = ?", (did,))
        return len(delete_ids)
    except Exception:
        return 0


def _row_to_saved_exercise(r):
    try:
        steps_en = json.loads(r[19]) if r[19] else []
    except Exception:
        steps_en = []
    try:
        steps_hi = json.loads(r[20]) if r[20] else []
    except Exception:
        steps_hi = []
    return {
        "id": r[0],
        "slug": r[1],
        "fitness_tier": r[2] or "gentle",
        "family_id": r[3],
        "name_en": r[5],
        "name_hi": r[6] or r[5],
        "category_en": r[7] or "Saved Library",
        "category_hi": r[8] or "सहेजा गया व्यायाम",
        "primary_ailments": [],
        "workout_type": r[9] or "recovery",
        "posture": r[10] or "standing",
        "target_muscles_en": r[11] or "Full Body",
        "target_muscles_hi": r[12] or "संपूर्ण शरीर",
        "duration_en": r[13] or "10 mins",
        "duration_hi": r[14] or r[13] or "10 मिनट",
        "recommended_time_en": r[15] or "",
        "recommended_time_hi": r[16] or r[15] or "",
        "timer_seconds": int(r[17] or 60),
        "calories_burned": int(r[18] or 25),
        "strain_points": float(r[21] or 6.0),
        "steps_en": steps_en,
        "steps_hi": steps_hi or steps_en,
        "precautions_en": r[22] or "Stop immediately if you feel pain or dizziness.",
        "precautions_hi": r[23] or "दर्द या चक्कर महसूस होने पर तुरंत रुक जाएं।",
        "suitability_note_en": r[24] or "",
        "suitability_note_hi": r[25] or "",
        "image_file": _version_exercise_image_url(r[26] or "/exercises/chair_surya_namaskar.jpg"),
        "source": r[27] or "wellness_engine",
        "use_count": int(r[28] or 1),
        "is_custom": True,
        "is_saved_library": True,
        "contraindication_tags": [],
        "breathing_cue_en": "Breathe steadily and never hold your breath.",
        "breathing_cue_hi": "सामान्य सांस लेते रहें; सांस न रोकें।",
    }


_SAVED_EX_SELECT = """
    SELECT id, slug, fitness_tier, family_id, created_by_user_id,
           name_en, name_hi, category_en, category_hi, workout_type, posture,
           target_muscles_en, target_muscles_hi, duration_en, duration_hi,
           recommended_time_en, recommended_time_hi, timer_seconds, calories_burned,
           steps_en_json, steps_hi_json, strain_points,
           precautions_en, precautions_hi, suitability_note_en, suitability_note_hi,
           image_file, source, use_count
    FROM saved_exercises
"""


def _lookup_saved_exercise(conn, slug, fitness_tier, family_id=None):
    cur = conn.cursor()
    if family_id is not None:
        row = cur.execute(
            _SAVED_EX_SELECT + " WHERE slug = ? AND fitness_tier = ? AND (family_id = ? OR family_id IS NULL) ORDER BY CASE WHEN family_id = ? THEN 0 ELSE 1 END LIMIT 1",
            (slug, fitness_tier, family_id, family_id),
        ).fetchone()
    else:
        row = cur.execute(
            _SAVED_EX_SELECT + " WHERE slug = ? AND fitness_tier = ? AND family_id IS NULL LIMIT 1",
            (slug, fitness_tier),
        ).fetchone()
    if not row:
        return None
    cur.execute("UPDATE saved_exercises SET use_count = COALESCE(use_count, 0) + 1, updated_at = ? WHERE id = ?", (_utc_now_str(), row[0]))
    ex = _row_to_saved_exercise(row)
    ex["use_count"] = int(ex["use_count"]) + 1
    return ex


def _upsert_saved_exercise(conn, ex_obj, fitness_tier="gentle", family_id=None, user_id=None, source="wellness_engine", allow_external_ai_img=False):
    if not isinstance(ex_obj, dict) or not (ex_obj.get("name_en") or ex_obj.get("name_hi")):
        return None
    name_en = str(ex_obj.get("name_en") or ex_obj.get("name_hi")).strip()[:90]
    raw_in_id = str(ex_obj.get("id") or "").strip()
    builtin_ids = {e["id"] for e in EXERCISES_DATABASE}
    if raw_in_id in builtin_ids:
        return None
    canon_key = _canonical_exercise_key(name_en)
    builtin_match = _builtin_canonical_map().get(canon_key)
    if builtin_match:
        return None
    slug = _exercise_slug(name_en)
    ft = str(fitness_tier or ex_obj.get("fitness_tier") or "gentle").strip().lower()
    if ft not in ("gentle", "moderate", "athletic"):
        ft = "gentle"
    ex_id = raw_in_id
    id_prefix = f"saved_f{family_id}_{slug[:22]}_{ft[:3]}" if family_id is not None else f"saved_{slug[:30]}_{ft[:3]}"
    if not ex_id or not re.match(r"^[a-zA-Z0-9_-]{4,64}$", ex_id) or ex_id in builtin_ids:
        ex_id = id_prefix
    wtype = str(ex_obj.get("workout_type") or "recovery").strip().lower()
    if wtype not in ("recovery", "strength", "cardio"):
        wtype = "recovery"
    posture = str(ex_obj.get("posture") or ("seated" if "seat" in name_en.lower() or "chair" in name_en.lower() else "standing")).strip().lower()
    img = str(ex_obj.get("image_file") or "").strip()
    if not img or not (img.startswith("/api/exercise-image/") or img.startswith("/exercises/")):
        img = _generate_or_match_exercise_image(
            name_en,
            target_muscles=str(ex_obj.get("target_muscles_en") or ""),
            workout_type=wtype,
            posture=posture,
            allow_external_ai=allow_external_ai_img,
        )
    now_s = _utc_now_str()
    cur = conn.cursor()
    # Prevent colliding on PRIMARY KEY with another family's saved row
    _owner_row = cur.execute("SELECT family_id FROM saved_exercises WHERE id = ? LIMIT 1", (ex_id,)).fetchone()
    if _owner_row and _owner_row[0] != family_id:
        ex_id = id_prefix
        _owner_row2 = cur.execute("SELECT family_id FROM saved_exercises WHERE id = ? LIMIT 1", (ex_id,)).fetchone()
        if _owner_row2 and _owner_row2[0] != family_id:
            ex_id = f"{id_prefix[:52]}_{secrets.token_hex(3)}"
    # One row per canonical exercise PER FAMILY in saved_exercises (strictly isolated)
    if family_id is not None:
        existing = cur.execute("SELECT id, use_count, fitness_tier FROM saved_exercises WHERE family_id = ? AND slug = ? AND fitness_tier = ? LIMIT 1", (family_id, slug, ft)).fetchone()
        if not existing:
            existing = cur.execute("SELECT id, use_count, fitness_tier FROM saved_exercises WHERE family_id = ? AND slug = ? ORDER BY COALESCE(use_count, 0) DESC, updated_at DESC LIMIT 1", (family_id, slug)).fetchone()
        if not existing:
            for cand_id, cand_name, cand_uc, cand_ft in cur.execute("SELECT id, name_en, use_count, fitness_tier FROM saved_exercises WHERE family_id = ? ORDER BY COALESCE(use_count, 0) DESC, updated_at DESC", (family_id,)).fetchall():
                if _canonical_exercise_key(cand_name) == canon_key:
                    existing = (cand_id, cand_uc, cand_ft)
                    break
    else:
        existing = cur.execute("SELECT id, use_count, fitness_tier FROM saved_exercises WHERE family_id IS NULL AND slug = ? AND fitness_tier = ? LIMIT 1", (slug, ft)).fetchone()
        if not existing:
            existing = cur.execute("SELECT id, use_count, fitness_tier FROM saved_exercises WHERE family_id IS NULL AND slug = ? ORDER BY COALESCE(use_count, 0) DESC, updated_at DESC LIMIT 1", (slug,)).fetchone()
        if not existing:
            for cand_id, cand_name, cand_uc, cand_ft in cur.execute("SELECT id, name_en, use_count, fitness_tier FROM saved_exercises WHERE family_id IS NULL ORDER BY COALESCE(use_count, 0) DESC, updated_at DESC").fetchall():
                if _canonical_exercise_key(cand_name) == canon_key:
                    existing = (cand_id, cand_uc, cand_ft)
                    break
    if existing:
        ex_id = existing[0]
        if source in ("user_saved", "plan_assigned") and existing[2]:
            ft = existing[2]
        cur.execute("""
            UPDATE saved_exercises
            SET name_en = ?, name_hi = ?, category_en = ?, category_hi = ?,
                workout_type = ?, posture = ?, target_muscles_en = ?, target_muscles_hi = ?,
                duration_en = ?, duration_hi = ?, recommended_time_en = ?, recommended_time_hi = ?,
                timer_seconds = ?, calories_burned = ?, strain_points = ?,
                steps_en_json = ?, steps_hi_json = ?, precautions_en = ?, precautions_hi = ?,
                suitability_note_en = ?, suitability_note_hi = ?, image_file = ?, source = ?,
                fitness_tier = ?, use_count = COALESCE(use_count, 0) + 1, updated_at = ?
            WHERE id = ?
        """, (
            name_en, str(ex_obj.get("name_hi") or name_en)[:90],
            str(ex_obj.get("category_en") or "Saved Library")[:60],
            str(ex_obj.get("category_hi") or "सहेजा गया व्यायाम")[:60],
            wtype, posture,
            str(ex_obj.get("target_muscles_en") or "Full Body")[:60],
            str(ex_obj.get("target_muscles_hi") or "संपूर्ण शरीर")[:60],
            str(ex_obj.get("duration_en") or "10 mins")[:60],
            str(ex_obj.get("duration_hi") or ex_obj.get("duration_en") or "10 मिनट")[:60],
            str(ex_obj.get("recommended_time_en") or "")[:120],
            str(ex_obj.get("recommended_time_hi") or "")[:120],
            int(ex_obj.get("timer_seconds") or 60),
            int(ex_obj.get("calories_burned") or 25),
            float(ex_obj.get("strain_points") or 6.0),
            json.dumps(ex_obj.get("steps_en") or []),
            json.dumps(ex_obj.get("steps_hi") or ex_obj.get("steps_en") or []),
            str(ex_obj.get("precautions_en") or "Stop immediately if you feel pain or dizziness.")[:200],
            str(ex_obj.get("precautions_hi") or "दर्द या चक्कर आने पर तुरंत रुकें।")[:200],
            str(ex_obj.get("suitability_note_en") or "")[:200],
            str(ex_obj.get("suitability_note_hi") or "")[:200],
            img, source, ft, now_s, ex_id,
        ))
    else:
        cur.execute("""
            INSERT INTO saved_exercises (
                id, slug, fitness_tier, family_id, created_by_user_id,
                name_en, name_hi, category_en, category_hi, workout_type, posture,
                target_muscles_en, target_muscles_hi, duration_en, duration_hi,
                recommended_time_en, recommended_time_hi, timer_seconds, calories_burned, strain_points,
                steps_en_json, steps_hi_json, precautions_en, precautions_hi,
                suitability_note_en, suitability_note_hi, image_file, source, use_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        """, (
            ex_id, slug, ft, family_id, user_id,
            name_en, str(ex_obj.get("name_hi") or name_en)[:90],
            str(ex_obj.get("category_en") or "Saved Library")[:60],
            str(ex_obj.get("category_hi") or "सहेजा गया व्यायाम")[:60],
            wtype, posture,
            str(ex_obj.get("target_muscles_en") or "Full Body")[:60],
            str(ex_obj.get("target_muscles_hi") or "संपूर्ण शरीर")[:60],
            str(ex_obj.get("duration_en") or "10 mins")[:60],
            str(ex_obj.get("duration_hi") or ex_obj.get("duration_en") or "10 मिनट")[:60],
            str(ex_obj.get("recommended_time_en") or "")[:120],
            str(ex_obj.get("recommended_time_hi") or "")[:120],
            int(ex_obj.get("timer_seconds") or 60),
            int(ex_obj.get("calories_burned") or 25),
            float(ex_obj.get("strain_points") or 6.0),
            json.dumps(ex_obj.get("steps_en") or []),
            json.dumps(ex_obj.get("steps_hi") or ex_obj.get("steps_en") or []),
            str(ex_obj.get("precautions_en") or "Stop immediately if you feel pain or dizziness.")[:200],
            str(ex_obj.get("precautions_hi") or "दर्द या चक्कर आने पर तुरंत रुकें।")[:200],
            str(ex_obj.get("suitability_note_en") or "")[:200],
            str(ex_obj.get("suitability_note_hi") or "")[:200],
            img, source, now_s, now_s,
        ))
    row = cur.execute(_SAVED_EX_SELECT + " WHERE id = ?", (ex_id,)).fetchone()
    return _row_to_saved_exercise(row) if row else None


def _get_all_library_exercises(conn, family_id=None):
    out = list(EXERCISES_DATABASE)
    seen_ids = {e["id"] for e in out}
    seen_keys = {_canonical_exercise_key(e.get("name_en", "")) for e in out}
    try:
        cur = conn.cursor()
        if family_id is not None:
            rows = cur.execute(_SAVED_EX_SELECT + " WHERE family_id IS NULL OR family_id = ? ORDER BY COALESCE(use_count, 0) DESC, updated_at DESC LIMIT 200", (family_id,)).fetchall()
        else:
            rows = cur.execute(_SAVED_EX_SELECT + " WHERE family_id IS NULL ORDER BY COALESCE(use_count, 0) DESC, updated_at DESC LIMIT 200").fetchall()
        for r in rows:
            ex_obj = _row_to_saved_exercise(r)
            ckey = _canonical_exercise_key(ex_obj.get("name_en", ""))
            if ex_obj["id"] not in seen_ids and ckey not in seen_keys:
                out.append(ex_obj)
                seen_ids.add(ex_obj["id"])
                seen_keys.add(ckey)
    except Exception:
        pass
    return out


def _generated_exercises_dir():
    base_dir = os.path.dirname(os.path.abspath(DB_PATH))
    d = os.path.join(base_dir, "generated_exercises")
    os.makedirs(d, exist_ok=True)
    return d


def _match_best_exercise_image(name_en, workout_type="recovery", target_muscles=""):
    """Map any custom/arbitrary exercise to the closest cohesive Bevel-style illustration."""
    blob = f"{name_en or ''} {target_muscles or ''}".lower()
    if any(k in blob for k in ("neck", "trapezius", "cervical", "गर्दन")):
        return "/exercises/gentle_neck_tilt.jpg"
    if any(k in blob for k in ("shoulder roll", "shoulder circle", "shrug")):
        return "/exercises/seated_shoulder_rolls.jpg"
    if any(k in blob for k in ("arm raise", "overhead", "wrist", "finger", "hand", "grip", "bicep", "shoulder")):
        return "/exercises/seated_arm_raises.jpg"
    if any(k in blob for k in ("push", "chest", "tricep", "wall", "row", "band", "upper back", "bench")):
        return "/exercises/wall_pushups.jpg"
    if any(k in blob for k in ("squat", "sit-to-stand", "sit to stand", "lunge", "glute", "bridge", "plank", "core", "deadlift")):
        return "/exercises/chair_sit_to_stand.jpg"
    if any(k in blob for k in ("knee", "quad", "hamstring", "thigh", "hip", "leg slide", "march", "leg extension", "stretch leg")):
        return "/exercises/chair_knee_extension.jpg"
    if any(k in blob for k in ("ankle", "shin", "foot circle", "toe pump")):
        return "/exercises/ankle_pumps_circles.jpg"
    if any(k in blob for k in ("heel-to-toe", "heel to toe", "tandem")):
        return "/exercises/standing_heel_toe_walk.jpg"
    if any(k in blob for k in ("calf", "balance", "single-leg", "single leg", "tiptoe", "side leg")):
        return "/exercises/calf_raises_chair.jpg"
    if any(k in blob for k in ("walk", "jog", "run", "sprint", "cycl", "bike", "step", "stair", "swim", "cardio", "treadmill")):
        return "/exercises/shatapawali_brisk_walk.jpg"
    if any(k in blob for k in ("anulom", "nostril", "pranayama")):
        return "/exercises/anulom_vilom_pranayama.jpg"
    if any(k in blob for k in ("breath", "bhramari", "belly", "calm", "meditat", "cool-down", "cooldown")):
        return "/exercises/deep_belly_breathing.jpg"
    if any(k in blob for k in ("yoga", "surya", "spine", "cat-cow", "cat cow", "back", "posture", "twist", "tai chi", "stretch")):
        return "/exercises/chair_surya_namaskar.jpg"
    wtype = str(workout_type or "recovery").lower()
    if wtype == "cardio":
        return "/exercises/shatapawali_brisk_walk.jpg"
    if wtype == "strength":
        return "/exercises/chair_knee_extension.jpg"
    return "/exercises/chair_surya_namaskar.jpg"


def _generate_or_match_exercise_image(exercise_name, target_muscles="", workout_type="recovery", posture="standing", allow_external_ai=True):
    """Cache-first resolver: cached file -> optional Gemini/HF/OpenAI raster -> guaranteed zero-quota Bevel SVG."""
    try:
        return exercise_media.resolve_exercise_image(
            _generated_exercises_dir(),
            exercise_name,
            target_muscles=target_muscles,
            workout_type=workout_type,
            posture=posture,
            gemini_key=_get_gemini_key() if allow_external_ai else "",
            allow_external_ai=allow_external_ai,
        )
    except Exception:
        return _match_best_exercise_image(exercise_name, workout_type, target_muscles)


def _sanitize_custom_exercises(raw_list, allow_override_ids=True):
    """Validate and normalize caregiver/AI custom exercises & per-plan overrides with safety filtering."""
    if not isinstance(raw_list, list):
        return []
    out = []
    seen = set()
    builtin_ids = {e["id"] for e in EXERCISES_DATABASE}
    for item in raw_list[:20]:
        if not isinstance(item, dict):
            continue
        name_en = _apply_medical_safety_text(str(item.get("name_en") or item.get("name") or "").strip()[:90], "en")
        name_hi = _apply_medical_safety_text(str(item.get("name_hi") or name_en).strip()[:90], "hi")
        if not name_en:
            continue
        raw_id = str(item.get("id") or "").strip()
        is_valid_id = bool(raw_id and re.match(r"^[a-zA-Z0-9_-]{4,64}$", raw_id))
        if not is_valid_id or (not allow_override_ids and raw_id in builtin_ids):
            raw_id = f"custom_{secrets.token_hex(4)}"
        if raw_id in seen:
            continue
        seen.add(raw_id)
        wtype = str(item.get("workout_type") or "recovery").strip().lower()
        if wtype not in ("recovery", "strength", "cardio"):
            wtype = "recovery"
        try:
            tsec = max(15, min(3600, int(item.get("timer_seconds") or 60)))
        except Exception:
            tsec = 60
        dur_en = str(item.get("duration_en") or item.get("duration") or f"{max(1, round(tsec / 60))} min").strip()[:60]
        dur_hi = str(item.get("duration_hi") or dur_en).strip()[:60]
        steps_en = item.get("steps_en") or item.get("steps") or []
        if isinstance(steps_en, str):
            steps_en = [s.strip() for s in steps_en.splitlines() if s.strip()]
        steps_en = [_apply_medical_safety_text(str(s).strip()[:180], "en") for s in steps_en if str(s).strip()][:6]
        if not steps_en:
            steps_en = ["Move gently with steady support and breathe naturally."]
        steps_hi = item.get("steps_hi") or steps_en
        if isinstance(steps_hi, str):
            steps_hi = [s.strip() for s in steps_hi.splitlines() if s.strip()]
        steps_hi = [_apply_medical_safety_text(str(s).strip()[:180], "hi") for s in steps_hi if str(s).strip()][:6]
        prec_en = _apply_medical_safety_text(str(item.get("precautions_en") or item.get("precautions") or "Stop immediately if you feel pain or dizziness.").strip()[:180], "en")
        prec_hi = _apply_medical_safety_text(str(item.get("precautions_hi") or "दर्द या चक्कर महसूस होने पर तुरंत रुक जाएं।").strip()[:180], "hi")
        default_img = _match_best_exercise_image(name_en, wtype, str(item.get("target_muscles_en") or ""))
        img = str(item.get("image_file") or default_img).strip()
        is_valid_static = img.startswith("/exercises/") and ".." not in img and bool(re.match(r"^/exercises/[a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp|svg)$", img))
        is_valid_gen = bool(_EXERCISE_IMG_API_RE.match(img))
        if not (is_valid_static or is_valid_gen):
            img = default_img
        else:
            img = _version_exercise_image_url(img)
        try:
            strain_pts = round(max(1.0, min(21.0, float(item.get("strain_points") or (5.0 if wtype == "recovery" else (10.0 if wtype == "strength" else 13.0))))), 1)
        except Exception:
            strain_pts = 5.0 if wtype == "recovery" else (10.0 if wtype == "strength" else 13.0)
        try:
            cals_b = int(round(max(5.0, min(600.0, float(item.get("calories_burned") or (20 if wtype == "recovery" else (35 if wtype == "strength" else 48)))))))
        except Exception:
            cals_b = 20 if wtype == "recovery" else (35 if wtype == "strength" else 48)
        rec_time_en = _apply_medical_safety_text(str(item.get("recommended_time_en") or item.get("recommended_time") or "").strip()[:120], "en")
        rec_time_hi = _apply_medical_safety_text(str(item.get("recommended_time_hi") or rec_time_en).strip()[:120], "hi")
        suit_en = _apply_medical_safety_text(str(item.get("suitability_note_en") or "").strip()[:200], "en")
        raw_suit_hi = str(item.get("suitability_note_hi") or "").strip()[:200]
        if not raw_suit_hi or not re.search(r"[\u0900-\u097F]", raw_suit_hi):
            raw_suit_hi = "यह व्यायाम आपकी उम्र, स्वास्थ्य और सुरक्षा के अनुसार तैयार किया गया है।"
        suit_hi = _apply_medical_safety_text(raw_suit_hi, "hi")
        out.append({
            "id": raw_id,
            "name_en": name_en,
            "name_hi": name_hi,
            "category_en": str(item.get("category_en") or "Custom Care Routine").strip()[:60],
            "category_hi": str(item.get("category_hi") or "कस्टम अभ्यास").strip()[:60],
            "primary_ailments": [],
            "workout_type": wtype,
            "target_muscles_en": str(item.get("target_muscles_en") or "Gentle Full Body").strip()[:60],
            "target_muscles_hi": str(item.get("target_muscles_hi") or "कोमल व्यायाम").strip()[:60],
            "strain_points": strain_pts,
            "calories_burned": cals_b,
            "difficulty_en": "Gentle" if wtype != "cardio" else "Moderate",
            "difficulty_hi": "सरल" if wtype != "cardio" else "मध्यम",
            "duration_en": dur_en,
            "duration_hi": dur_hi,
            "recommended_time_en": rec_time_en,
            "recommended_time_hi": rec_time_hi,
            "suitability_note_en": suit_en,
            "suitability_note_hi": suit_hi,
            "image_file": img,
            "description_en": _apply_medical_safety_text(str(item.get("description_en") or "Added by family caregiver.").strip()[:180], "en"),
            "description_hi": _apply_medical_safety_text(str(item.get("description_hi") or "परिवार द्वारा जोड़ा गया व्यायाम।").strip()[:180], "hi"),
            "steps_en": steps_en,
            "steps_hi": steps_hi,
            "precautions_en": prec_en,
            "precautions_hi": prec_hi,
            "timer_seconds": tsec,
            "is_custom": True,
        })
    return out


def _sanitize_meal_slots(raw_slots, fallback_slots):
    """Validate and normalize editable meal slots (4 standard + up to 4 custom extra slots)."""
    if not isinstance(raw_slots, dict):
        return dict(fallback_slots)
    default_times = {"breakfast": "08:30", "lunch": "13:00", "snack": "17:00", "dinner": "19:30"}
    std_keys = ["breakfast", "lunch", "snack", "dinner"]
    extra_keys = [k for k in raw_slots.keys() if k not in std_keys and re.match(r"^(extra|custom)_[a-z0-9_]{1,18}$", str(k))][:4]
    out = {}
    for sk in std_keys + extra_keys:
        s = raw_slots.get(sk)
        if not isinstance(s, dict):
            continue
        fb = (fallback_slots or {}).get(sk) or {}
        name_en = _apply_medical_safety_text(str(s.get("name_en") or s.get("name") or fb.get("name_en") or "").strip()[:120], "en")
        if not name_en:
            continue
        name_hi = _apply_medical_safety_text(str(s.get("name_hi") or fb.get("name_hi") or name_en).strip()[:120], "hi")
        time_str = str(s.get("time") or fb.get("time") or default_times.get(sk, "16:00")).strip()[:10]
        def _num(k, default_val):
            try:
                v = float(s.get(k)) if s.get(k) is not None and s.get(k) != "" else float(fb.get(k, default_val))
                return round(max(0.0, min(5000.0, v)), 1)
            except Exception:
                return round(float(fb.get(k, default_val)), 1)
        img = str(s.get("image") or fb.get("image") or "/sample_foods/thali.jpg").strip()
        if not (img.startswith("/sample_foods/") or img.startswith("/")):
            img = "/sample_foods/thali.jpg"
        slot_obj = {
            "preset_id": s.get("preset_id") or fb.get("preset_id"),
            "time": time_str,
            "name_en": name_en,
            "name_hi": name_hi,
            "cal": int(round(_num("cal", 280))),
            "p": _num("p", 10),
            "c": _num("c", 38),
            "f": _num("f", 8),
            "fib": _num("fib", 5),
            "ca": _num("ca", 150),
            "na": _num("na", 320),
            "k": _num("k", 360),
            "image": img,
        }
        if s.get("glycemic_impact") in ("low", "moderate", "high"):
            slot_obj["glycemic_impact"] = s["glycemic_impact"]
        if s.get("health_note_en"):
            slot_obj["health_note_en"] = _apply_medical_safety_text(str(s["health_note_en"])[:200], "en")
        if s.get("health_note_hi"):
            slot_obj["health_note_hi"] = _apply_medical_safety_text(str(s["health_note_hi"])[:200], "hi")
        if s.get("swap_en"):
            slot_obj["swap_en"] = _apply_medical_safety_text(str(s["swap_en"])[:200], "en")
        if s.get("swap_hi"):
            slot_obj["swap_hi"] = _apply_medical_safety_text(str(s["swap_hi"])[:200], "hi")
        if s.get("ai_source") in ("gemini", "wellness_engine", "manual"):
            slot_obj["ai_source"] = s["ai_source"]
        out[sk] = slot_obj
    return out if out else dict(fallback_slots)


UNSAFE_FRAIL_CUE_RE = re.compile(
    r"(headstand|handstand|inversion|invert\b|head\s+hang|head\s+down|head\s+below|upside\s*down|"
    r"deadlift|jump(ing)?|skipping\s+rope|burpee|deep\s+squat|loaded\s+twist|heavy\s+spinal\s+flexion|"
    r"शीर्षासन|सिर\s+नीचे\s+लटका|उल्टी\s+स्थिति|डेडलिफ्ट|कूद)",
    re.I,
)


def _resolve_fitness_tier(profile, requested_level=None, state=None):
    """Resolve exercise tier ('athletic'|'moderate'|'gentle') with safety ceilings for age, ailments, pain & recovery."""
    req = str(requested_level or "auto").strip().lower()
    try:
        age = int(profile.get("age") or 60)
    except Exception:
        age = 60
    activity = str(profile.get("activity_level") or "light").strip().lower()
    ailments = set(profile.get("ailments") or [])
    jp = ((state or {}).get("journal") or {}).get("joint_pain_level")
    rec_zone = (((state or {}).get("systems") or {}).get("recovery") or {}).get("zone")
    genuine_red = (rec_zone == "red") and (
        bool((state or {}).get("has_metrics_today"))
        or bool((state or {}).get("is_demo"))
        or bool((state or {}).get("urgent_alerts"))
    )
    has_high_risk = bool(
        age >= 75
        or (ailments & {"heart", "osteoporosis"})
        or (jp is not None and int(jp) >= 4)
        or genuine_red
        or (age >= 65 and "joint_pain" in ailments)
    )
    if req in ("athletic", "moderate", "gentle"):
        if has_high_risk and req == "athletic":
            return "gentle"
        if (ailments & {"heart", "osteoporosis"}) or (jp is not None and int(jp) >= 4) or genuine_red:
            return "gentle"
        return req
    if has_high_risk:
        return "gentle"
    if (age < 45 and activity != "sedentary" and not (ailments & {"heart", "osteoporosis", "joint_pain"})) or (activity == "active" and not (ailments & {"heart", "osteoporosis"})):
        return "athletic"
    if (age < 60 and "heart" not in ailments) or (activity == "moderate" and "heart" not in ailments):
        return "moderate"
    return "gentle"


def _check_exercise_safety_block(profile, state, thresholds=None):
    """Hard urgent-vitals pre-flight gate before recommending any exercise."""
    th = thresholds or ((state or {}).get("alert_thresholds") or {"bp_sys_urgent": 180, "bp_dia_urgent": 120, "sugar_low_urgent": 70, "sugar_high_urgent": 300, "spo2_low_urgent": 92})
    lv = ((state or {}).get("vitals") or {}).get("latest") or {}
    reasons_en, reasons_hi = [], []
    spo2 = lv.get("spo2")
    if spo2 is not None and spo2 < th.get("spo2_low_urgent", 92):
        reasons_en.append(f"SpO2 is low ({spo2}%, below {th.get('spo2_low_urgent', 92)}%)")
        reasons_hi.append(f"रक्त ऑक्सीजन (SpO2) कम है ({spo2}%)")
    bps, bpd = lv.get("bp_systolic"), lv.get("bp_diastolic")
    if bps is not None and bpd is not None and (bps >= th.get("bp_sys_urgent", 180) or bpd >= th.get("bp_dia_urgent", 120)):
        reasons_en.append(f"Blood pressure is high ({bps}/{bpd} mmHg)")
        reasons_hi.append(f"रक्तचाप अधिक है ({bps}/{bpd} mmHg)")
    fbs = lv.get("blood_sugar_fasting")
    ppbs = lv.get("blood_sugar_pp")
    for lbl_en, lbl_hi, sv in (("Fasting sugar", "खाली पेट शुगर", fbs), ("Post-meal sugar", "भोजन बाद शुगर", ppbs)):
        if sv is not None and sv < th.get("sugar_low_urgent", 70):
            reasons_en.append(f"{lbl_en} is very low ({sv} mg/dL)")
            reasons_hi.append(f"{lbl_hi} बहुत कम है ({sv} mg/dL)")
        elif sv is not None and sv > th.get("sugar_high_urgent", 300):
            reasons_en.append(f"{lbl_en} is very high ({sv} mg/dL)")
            reasons_hi.append(f"{lbl_hi} बहुत अधिक है ({sv} mg/dL)")
    if not reasons_en:
        return None
    joined_en = "; ".join(reasons_en)
    joined_hi = "; ".join(reasons_hi)
    return {
        "exercise_blocked": True,
        "is_emergency": True,
        "emergency_number": "112",
        "source": "safety_block",
        "model_used": "",
        "ai_error": "",
        "fitness_tier": "gentle",
        "reason_en": f"Exercise paused for safety: {joined_en}. Please rest calmly, check with your doctor, and call emergency (112 in India) if you feel unwell.",
        "reason_hi": f"सुरक्षा कारणों से आज व्यायाम रोका गया है: {joined_hi}। कृपया शांत बैठकर आराम करें, डॉक्टर से सलाह लें, और असहज महसूस होने पर 112 पर कॉल करें।",
    }


def _apply_frail_exercise_filter(exercise_obj, profile):
    """Replace unsafe cues (inversions, head-below-heart, high impact) for frail/high-risk profiles."""
    if not exercise_obj:
        return exercise_obj
    try:
        age = int(profile.get("age") or 60)
    except Exception:
        age = 60
    ailments = set(profile.get("ailments") or [])
    if not (age >= 75 or (ailments & {"heart", "osteoporosis", "hypertension"})):
        return exercise_obj
    blob = " ".join([
        str(exercise_obj.get("name_en") or ""),
        str(exercise_obj.get("name_hi") or ""),
        " ".join(exercise_obj.get("steps_en") or []),
        " ".join(exercise_obj.get("steps_hi") or []),
    ])
    if not UNSAFE_FRAIL_CUE_RE.search(blob):
        return exercise_obj
    return {
        **exercise_obj,
        "name_en": "Safe Seated Upright Breathing & Posture",
        "name_hi": "सुरक्षित बैठी हुई श्वास व सीधी मुद्रा",
        "workout_type": "recovery",
        "duration_en": "3 to 5 minutes upright seated",
        "duration_hi": "3 से 5 मिनट सीधे बैठकर",
        "strain_points": 2.0,
        "calories_burned": 10,
        "difficulty_en": "Gentle",
        "difficulty_hi": "सरल",
        "timer_seconds": 180,
        "image_file": "/exercises/pranayama.png",
        "steps_en": [
            "Sit upright on a sturdy chair with your back supported and feet flat on the floor.",
            "Keep your head comfortably above heart level at all times — avoid bending forward or inversions.",
            "Place one palm on your belly and inhale gently through your nose for 3 to 4 counts.",
            "Exhale softly through your nose for 4 to 5 counts and rest whenever needed.",
        ],
        "steps_hi": [
            "पीठ के सहारे मजबूत कुर्सी पर सीधे बैठें और पैर फर्श पर सपाट रखें।",
            "सिर हमेशा दिल के स्तर से ऊपर रखें — आगे झुकने या उलटी मुद्रा से बचें।",
            "एक हथेली पेट पर रखें और नाक से 3 से 4 गिनती तक धीरे सांस अंदर लें।",
            "नाक से 4 से 5 गिनती तक धीरे सांस छोड़ें और आवश्यकता अनुसार आराम करें।",
        ],
        "precautions_en": "Inversions, head-below-heart poses, and heavy spinal bending are avoided for your safety. Confirm any new exercise with your doctor or physiotherapist.",
        "precautions_hi": "आपकी सुरक्षा के लिए शीर्षासन, सिर नीचे झुकने और भारी खिंचाव से बचा गया है। नए व्यायाम से पहले डॉक्टर या फिजियोथेरेपिस्ट से पुष्टि करें।",
        "suitability_note_en": "Replaced with a safe upright seated breathing alternative tailored to your age and health considerations.",
        "suitability_note_hi": "आपकी उम्र और स्वास्थ्य सुरक्षा के अनुसार इसे सुरक्षित सीधे बैठकर सांस लेने के अभ्यास से बदला गया है।",
    }


def _generate_exercise_with_ai(profile, state, exercise_name, goal_note="", intensity_level="auto"):
    """Generate age- and fitness-appropriate directions, duration, timer, best time of day, and precautions for ANY exercise."""
    block = _check_exercise_safety_block(profile, state)
    if block:
        return {
            **block,
            "exercise": {
                "id": "safety_rest_notice",
                "name_en": "Rest & Check With Doctor (Exercise Paused)",
                "name_hi": "आराम करें व डॉक्टर से मिलें (व्यायाम रोका गया)",
                "workout_type": "recovery",
                "duration_en": "Rest today",
                "duration_hi": "आज आराम करें",
                "timer_seconds": 60,
                "steps_en": [block["reason_en"]],
                "steps_hi": [block["reason_hi"]],
                "precautions_en": "Do not exercise while urgent vitals are out of range. Call 112 in India for emergencies.",
                "precautions_hi": "आपातकालीन मानक होने पर व्यायाम न करें। आपात स्थिति में 112 पर कॉल करें।",
                "suitability_note_en": block["reason_en"],
                "suitability_note_hi": block["reason_hi"],
                "image_file": "/exercises/pranayama.png",
                "is_custom": False,
                "exercise_blocked": True,
            },
        }
    ex_name = str(exercise_name or "").strip()[:100]
    goal_clean = str(goal_note or "").strip()[:200]
    ailments = profile.get("ailments") or []
    age = int(profile.get("age") or 60)
    activity = str(profile.get("activity_level") or "light")
    tier = _resolve_fitness_tier(profile, intensity_level, state=state)
    lv = ((state.get("vitals") or {}).get("latest") or {})
    slp = ((state.get("systems") or {}).get("sleep") or {}).get("hours")
    jp = ((state.get("journal") or {}).get("joint_pain_level"))
    recovery_zone = ((state.get("systems") or {}).get("recovery") or {}).get("zone") or "unknown"
    recovery_ctx = "no metrics logged today (normal baseline)" if recovery_zone == "unknown" else recovery_zone
    downgrade_reasons_en, downgrade_reasons_hi = [], []
    req_lvl = str(intensity_level or "auto").strip().lower()
    if req_lvl in ("moderate", "athletic") and tier == "gentle":
        ail_set = set(ailments)
        if "heart" in ail_set:
            downgrade_reasons_en.append("heart condition")
            downgrade_reasons_hi.append("हृदय समस्या")
        if "osteoporosis" in ail_set:
            downgrade_reasons_en.append("osteoporosis")
            downgrade_reasons_hi.append("ऑस्टियोपोरोसिस")
        if age >= 75 and req_lvl == "athletic":
            downgrade_reasons_en.append(f"age {age}")
            downgrade_reasons_hi.append(f"उम्र {age}")
        if age >= 65 and "joint_pain" in ail_set and req_lvl == "athletic":
            downgrade_reasons_en.append("joint pain")
            downgrade_reasons_hi.append("जोड़ों का दर्द")
        if jp is not None and int(jp) >= 4:
            downgrade_reasons_en.append(f"joint pain {jp}/5")
            downgrade_reasons_hi.append(f"जोड़ों का दर्द {jp}/5")
        if recovery_zone == "red" and (state.get("has_metrics_today") or state.get("is_demo") or state.get("urgent_alerts")):
            downgrade_reasons_en.append("low/urgent recovery")
            downgrade_reasons_hi.append("कम/अत्यावश्यक रिकवरी")
    ai_err_msg = ""

    def _apply_downgrade_notice(ex_obj):
        if downgrade_reasons_en and isinstance(ex_obj, dict):
            rs_en = ", ".join(downgrade_reasons_en)
            rs_hi = ", ".join(downgrade_reasons_hi)
            prefix_en = f"Adjusted from {req_lvl} to Gentle for safety ({rs_en}). "
            prefix_hi = f"सुरक्षा हेतु {req_lvl} से सरल स्तर किया गया ({rs_hi})। "
            if not str(ex_obj.get("suitability_note_en") or "").startswith("Adjusted from"):
                ex_obj["suitability_note_en"] = prefix_en + str(ex_obj.get("suitability_note_en") or "")
            if not str(ex_obj.get("suitability_note_hi") or "").startswith("सुरक्षा हेतु"):
                ex_obj["suitability_note_hi"] = prefix_hi + str(ex_obj.get("suitability_note_hi") or "")
        return ex_obj

    if tier == "athletic":
        tier_guidance = (
            f"Design a FULL, real-world {exercise_name} workout appropriate for a {age}-year-old with '{activity}' fitness level. "
            "Do NOT default to chair or senior-gentle modifications — give authentic duration, intensity/cadence/sets, and proper warm-up/cool-down."
        )
    elif tier == "moderate":
        tier_guidance = (
            f"Design a balanced, moderate-intensity {exercise_name} workout appropriate for a {age}-year-old with '{activity}' fitness level. "
            "Do NOT convert into a chair-supported or senior-seated modification unless the user explicitly asked for chair/seated. "
            "Use real standing/active form, authentic name, sets/reps, and duration with sensible pacing and safety cues."
        )
    else:
        tier_guidance = (
            f"Design a gentle, joint-safe, low-impact adaptation of {exercise_name} appropriate for a {age}-year-old with '{activity}' fitness level "
            f"and health considerations ({', '.join(ailments) if ailments else 'general comfort'}). "
            "NEVER instruct inversions, head hanging down/below heart, jumping, or loaded spinal flexion for seniors or those with osteoporosis/heart conditions."
        )

    gemini_key = _get_gemini_key()
    if gemini_key and ex_name:
        try:
            prompt = (
                f"You are a personalized fitness guidance assistant ({age}yo {profile.get('sex')}, "
                f"fitness/activity level: {activity}, target intensity tier: {tier}, "
                f"ailments: {', '.join(ailments) if ailments else 'none listed'}, BP: {lv.get('bp_systolic')}/{lv.get('bp_diastolic')}, "
                f"fasting sugar: {lv.get('blood_sugar_fasting')} mg/dL, SpO2: {lv.get('spo2')}%, resting HR: {lv.get('resting_hr')} bpm, "
                f"sleep: {slp}h, joint pain: {jp}/5, recovery zone: {recovery_ctx}). "
                "STRICT SAFETY RULES: NEVER diagnose conditions, NEVER prescribe or change medications or doses. "
                f"{tier_guidance}\n"
                f"Requested activity/exercise: {ex_name}. Extra goal note: {goal_clean or 'none'}.\n"
                "Return ONLY valid JSON with keys: "
                "name_en, name_hi, category_en, category_hi, "
                "workout_type ('recovery'|'strength'|'cardio'), "
                "duration_en (concrete time/reps matching fitness tier), duration_hi, "
                "recommended_time_en (best time of day), recommended_time_hi, "
                "timer_seconds (integer between 30 and 3600 matching duration), "
                "calories_burned (integer realistic for tier), strain_points (number 1 to 21), "
                "steps_en (array of 4 concise step-by-step directions), steps_hi (array of 4 Hindi directions), "
                "precautions_en (1 clear safety precaution tailored to tier and ailments), precautions_hi, "
                "suitability_note_en (1 short sentence explaining how this matches their age & fitness level), suitability_note_hi (strictly in Hindi Devanagari script). "
                "Keep English and Hindi strictly separate."
            )
            raw_txt, used_model = _call_gemini_generate([{"text": prompt}], prefer_lite=True, timeout=14, json_mode=True)
            parsed = _parse_gemini_json(raw_txt)
            if not parsed.get("name_en"):
                parsed["name_en"] = ex_name.title()
            san = _sanitize_custom_exercises([parsed])
            if san:
                safe_ex = _apply_downgrade_notice(_apply_frail_exercise_filter(san[0], profile))
                safe_ex["image_file"] = _generate_or_match_exercise_image(
                    safe_ex.get("name_en") or ex_name,
                    target_muscles=safe_ex.get("target_muscles_en") or "",
                    workout_type=safe_ex.get("workout_type") or "recovery",
                    posture=safe_ex.get("posture") or "standing",
                )
                return {"source": "gemini", "model_used": used_model, "ai_error": "", "fitness_tier": tier, "exercise": safe_ex}
        except Exception as exc:
            ai_err_msg = str(exc)[:140]
            print(f"AI exercise generation fallback ({ex_name}, {tier}): {exc}")

    # Tier-aware activity fallback (reads age, fitness level, and explicit intensity override!)
    el = ex_name.lower()
    if any(k in el for k in ["cycl", "bike", "bicycle", "pedal", "साइकिल"]):
        if tier == "athletic":
            data_fb = {
                "name_en": f"Road / Tempo {ex_name.title()}" if "road" not in el and "tempo" not in el else ex_name.title(),
                "name_hi": "रोड / टेम्पो साइकिलिंग",
                "category_en": "Endurance & Cardio", "category_hi": "स्टैमिना व कार्डियो",
                "workout_type": "cardio",
                "duration_en": "35 to 45 mins road or indoor tempo cycling", "duration_hi": "35 से 45 मिनट रोड या इंडोर टेम्पो साइकिलिंग",
                "recommended_time_en": "Early morning 6:00–8:00 AM or evening 5:00–6:30 PM",
                "recommended_time_hi": "सुबह 6:00–8:00 बजे या शाम 5:00–6:30 बजे",
                "timer_seconds": 2100, "calories_burned": 340, "strain_points": 16.0,
                "steps_en": [
                    "Check helmet, brakes, tire pressure, and adjust saddle so your knee has a slight bend at bottom of the pedal stroke.",
                    "Warm up for 5 minutes at an easy cadence (70–75 RPM) in a light gear.",
                    "Ride 25–30 minutes steady aerobic pace at 80–90 RPM (or alternate 3 min brisk effort with 2 min easy spin).",
                    "Cool down for 5 minutes of easy spinning, then stretch quads, hamstrings, and calves.",
                ],
                "steps_hi": [
                    "हेलमेट, ब्रेक और टायर प्रेशर जांचें; सीट ऐसे सेट करें कि पैडल नीचे होने पर घुटना हल्का मुड़ा रहे।",
                    "हल्के गियर में 5 मिनट आसान कैडेंस (70–75 RPM) पर वार्म-अप करें।",
                    "25–30 मिनट 80–90 RPM पर निरंतर गति रखें (या 3 मिनट तेज व 2 मिनट हल्के अंतराल करें)।",
                    "अंत में 5 मिनट धीरे पैडल चलाकर कूल-डाउन करें और जांघ व पिंडलियों की स्ट्रेचिंग करें।",
                ],
                "precautions_en": "Wear a properly fitted helmet, use front/rear lights in traffic, and drink water every 15 minutes.",
                "precautions_hi": "हमेशा हेलमेट पहनें, ट्रैफिक में लाइट्स का उपयोग करें और हर 15 मिनट पर पानी पिएं।",
                "suitability_note_en": f"Built as a full {age}yo / {tier}-level cycling session (change intensity selector anytime if you want a lighter ride).",
                "suitability_note_hi": f"{age} वर्ष व {tier} स्तर के लिए पूर्ण साइकिलिंग सत्र तैयार किया गया है।",
            }
        elif tier == "moderate":
            data_fb = {
                "name_en": ex_name.title(),
                "name_hi": "मध्यम साइकिलिंग",
                "category_en": "Cardio Fitness", "category_hi": "कार्डियो फिटनेस",
                "workout_type": "cardio",
                "duration_en": "25 mins steady outdoor or indoor cycling", "duration_hi": "25 मिनट नियमित आउटडोर या इंडोर साइकिलिंग",
                "recommended_time_en": "Morning 6:30–8:30 AM or cool evening 5:15 PM",
                "recommended_time_hi": "सुबह 6:30–8:30 बजे या शाम 5:15 बजे",
                "timer_seconds": 1500, "calories_burned": 210, "strain_points": 13.0,
                "steps_en": [
                    "Check helmet and saddle height on a safe cycle path or stationary bike.",
                    "Warm up with 3 minutes of light, smooth pedaling.",
                    "Ride 19 minutes at a brisk yet conversational cadence using flat/moderate gears.",
                    "Cool down with 3 minutes of easy spinning and hydrate well.",
                ],
                "steps_hi": [
                    "सुरक्षित रास्ते या स्टेशनरी साइकिल पर हेलमेट व सीट की ऊंचाई जांचें।",
                    "3 मिनट हल्की पैडलिंग से वार्म-अप करें।",
                    "19 मिनट मध्यम व नियमित गति से चलाएं।",
                    "अंत में 3 मिनट धीमा कूल-डाउन करें और पानी पिएं।",
                ],
                "precautions_en": "Wear a helmet outdoors and ease resistance if knees feel strained or breathing gets too heavy.",
                "precautions_hi": "बाहर हेलमेट पहनें; घुटनों में खिंचाव या अधिक सांस फूलने पर गति घटाएं।",
                "suitability_note_en": f"Balanced moderate cycling session matched to age {age} and '{activity}' fitness.",
                "suitability_note_hi": f"उम्र {age} और '{activity}' स्तर के अनुकूल मध्यम साइकिलिंग सत्र।",
            }
        else:
            data_fb = {
                "name_en": ex_name.title(),
                "name_hi": "हल्की साइकिलिंग",
                "category_en": "Low-Impact Cardio", "category_hi": "हल्का कार्डियो",
                "workout_type": "cardio",
                "duration_en": "12 to 15 mins easy flat pace", "duration_hi": "12 से 15 मिनट धीमी गति",
                "recommended_time_en": "Morning 7:00–8:30 AM or cool evening 5:30 PM (avoid right after heavy meals)",
                "recommended_time_hi": "सुबह 7:00–8:30 बजे या शाम 5:30 बजे (भारी भोजन के तुरंत बाद न करें)",
                "timer_seconds": 900, "calories_burned": 85, "strain_points": 10.0,
                "steps_en": [
                    "Use a stationary cycle or flat, traffic-free path; adjust seat height so knee stays slightly bent at the bottom.",
                    "Start with 2 minutes of very slow warm-up pedaling to loosen knees and ankles.",
                    "Pedal smoothly for 8 to 10 minutes at a pace where you can still speak comfortably.",
                    "Cool down for 2 minutes of slow pedaling and sip water afterward.",
                ],
                "steps_hi": [
                    "स्टेशनरी साइकिल या समतल, सुरक्षित रास्ते का उपयोग करें; सीट इस तरह सेट करें कि घुटना थोड़ा मुड़ा रहे।",
                    "शुरुआत में 2 मिनट बहुत धीमी पैडलिंग करके घुटनों व टखनों को गर्म करें।",
                    "8 से 10 मिनट आरामदायक गति में चलाएं जिससे आप सहजता से बात कर सकें।",
                    "अंत में 2 मिनट धीरे-धीरे कूल-डाउन करें और बाद में पानी पिएं।",
                ],
                "precautions_en": "Prefer a stationary bike if balance is unsteady. Stop immediately if knee pain, chest tightness, or dizziness occurs.",
                "precautions_hi": "संतुलन में समस्या हो तो स्टेशनरी साइकिल चुनें। घुटना दर्द, सीने में भारीपन या चक्कर आने पर तुरंत रुकें।",
                "suitability_note_en": "Gentle cycling adaptation based on age/fitness/ailments — switch intensity to Moderate or Active if desired.",
                "suitability_note_hi": "उम्र व स्वास्थ्य के अनुसार हल्की साइकिलिंग — चाहें तो तीव्रता बदल सकते हैं।",
            }
    elif any(k in el for k in ["swim", "pool", "water", "तैराकी"]):
        if tier == "athletic":
            dur_en, dur_hi, tsec, cals, stp = "30 mins continuous laps & drills", "30 मिनट निरंतर तैराकी लैप्स", 1800, 290, 15.0
        elif tier == "moderate":
            dur_en, dur_hi, tsec, cals, stp = "20 mins steady freestyle/breaststroke", "20 मिनट नियमित तैराकी", 1200, 185, 13.0
        else:
            dur_en, dur_hi, tsec, cals, stp = "15 mins gentle laps or pool walking", "15 मिनट हल्का पूल वॉक / तैराकी", 900, 95, 10.0
        data_fb = {
            "name_en": ex_name.title(), "name_hi": "तैराकी",
            "category_en": "Full-Body Cardio", "category_hi": "फुल-बॉडी कार्डियो",
            "workout_type": "cardio",
            "duration_en": dur_en, "duration_hi": dur_hi,
            "recommended_time_en": "Morning 6:30–9:00 AM or evening 5:00–6:30 PM",
            "recommended_time_hi": "सुबह 6:30–9:00 बजे या शाम 5:00–6:30 बजे",
            "timer_seconds": tsec, "calories_burned": cals, "strain_points": stp,
            "steps_en": [
                "Warm up shoulders, neck, and ankles beside the pool for 3 minutes.",
                "Swim at a controlled rhythm with steady bilateral breathing and smooth kicks.",
                "Take brief 20–30 second wall rests between sets as needed.",
                "Finish with 2–3 easy cool-down laps and hydrate afterward.",
            ],
            "steps_hi": [
                "पूल के पास 3 मिनट कंधों, गर्दन व टखनों का वार्म-अप करें।",
                "संतुलित सांस और सहज किक के साथ लय में तैराकी करें।",
                "आवश्यकता अनुसार सेट्स के बीच दीवार पर 20–30 सेकंड रुकें।",
                "अंत में 2–3 हल्के कूल-डाउन लैप करें और पानी पिएं।",
            ],
            "precautions_en": "Swim in supervised lanes and avoid slippery decks.",
            "precautions_hi": "सुरक्षित पूल में ही तैरें और फिसलन से बचें।",
            "suitability_note_en": f"Matched to {tier} intensity for age {age} and '{activity}' fitness.",
            "suitability_note_hi": f"उम्र {age} और '{activity}' स्तर के अनुसार {tier} तीव्रता।",
        }
    elif any(k in el for k in ["run", "jog", "sprint", "walk", "treadmill", "दौड़", "सैर"]):
        is_run = any(k in el for k in ["run", "jog", "sprint", "दौड़"])
        if tier == "athletic":
            dur_en, dur_hi, tsec, cals, stp = ("30 mins steady run / intervals", "30 मिनट नियमित दौड़ / इंटरवल", 1800, 320, 16.0) if is_run else ("35 mins brisk power walk", "35 मिनट तेज सैर", 2100, 210, 13.0)
        elif tier == "moderate":
            dur_en, dur_hi, tsec, cals, stp = ("20 mins easy jog-walk intervals", "20 मिनट हल्की जॉग-वॉक", 1200, 180, 13.0) if is_run else ("25 mins brisk steady walk", "25 मिनट तेज नियमित सैर", 1500, 135, 11.0)
        else:
            dur_en, dur_hi, tsec, cals, stp = "15 mins comfortable steady pace", "15 मिनट आरामदायक गति", 900, 70, 9.0
        data_fb = {
            "name_en": ex_name.title(), "name_hi": ex_name.title(),
            "category_en": "Cardio & Stamina", "category_hi": "कार्डियो व स्टैमिना",
            "workout_type": "cardio",
            "duration_en": dur_en, "duration_hi": dur_hi,
            "recommended_time_en": "Morning 6:00–8:00 AM or cool evening 5:30 PM",
            "recommended_time_hi": "सुबह 6:00–8:00 बजे या शाम 5:30 बजे",
            "timer_seconds": tsec, "calories_burned": cals, "strain_points": stp,
            "steps_en": [
                "Wear cushioned running/walking shoes and warm up with 3 minutes of light walking and leg swings.",
                f"Maintain a {'strong rhythmic stride' if tier == 'athletic' and is_run else 'steady comfortable pace'} with relaxed shoulders.",
                "Keep breathing rhythmic and hydrate briefly if going past 20 minutes.",
                "Cool down with 3 minutes of easy walking and calf/quad stretches.",
            ],
            "steps_hi": [
                "अच्छे जूते पहनें और 3 मिनट हल्की चाल से वार्म-अप करें।",
                "कंधे ढीले रखकर नियमित व सहज गति बनाए रखें।",
                "सांस की लय बनाए रखें और बीच-बीच में पानी लें।",
                "अंत में 3 मिनट धीमी चाल और हल्की स्ट्रेचिंग करें।",
            ],
            "precautions_en": "Pause if dizzy, chest feels tight, or sharp joint pain develops.",
            "precautions_hi": "चक्कर, सीने में भारीपन या तेज जोड़ों के दर्द पर तुरंत रुकें।",
            "suitability_note_en": f"Calibrated for {tier} fitness tier (age {age}, activity: {activity}).",
            "suitability_note_hi": f"उम्र {age} व '{activity}' स्तर के लिए {tier} तीव्रता।",
        }
    elif any(k in el for k in ["yoga", "stretch", "tai chi", "योग"]):
        if tier == "athletic":
            dur_en, dur_hi, tsec, cals, stp = "30 mins dynamic vinyasa flow", "30 मिनट सक्रिय विन्यास योग", 1800, 145, 11.0
        elif tier == "moderate":
            dur_en, dur_hi, tsec, cals, stp = "20 mins full-body mobility & yoga flow", "20 मिनट संपूर्ण योग अभ्यास", 1200, 90, 8.5
        else:
            dur_en, dur_hi, tsec, cals, stp = "10 mins gentle flow", "10 मिनट कोमल अभ्यास", 600, 32, 6.0
        data_fb = {
            "name_en": ex_name.title(), "name_hi": ex_name.title(),
            "category_en": "Mobility & Calm", "category_hi": "लचीलापन व शांति",
            "workout_type": "recovery",
            "duration_en": dur_en, "duration_hi": dur_hi,
            "recommended_time_en": "Morning 6:30–8:00 AM on a light stomach or evening before dinner",
            "recommended_time_hi": "सुबह 6:30–8:00 बजे या शाम भोजन से पहले",
            "timer_seconds": tsec, "calories_burned": cals, "strain_points": stp,
            "steps_en": [
                "Practice on a non-slip mat (or beside a chair if extra balance support is needed).",
                "Flow smoothly with steady nasal breathing through mobility and core postures.",
                "Hold key stretches comfortably for 10 to 30 seconds without straining.",
                "Finish with 2 minutes of quiet relaxation and slow breathing.",
            ],
            "steps_hi": [
                "फिसलन-रहित चटाई पर (या जरूरत हो तो कुर्सी के सहारे) अभ्यास करें।",
                "शांत सांस के साथ सहज प्रवाह में योग मुद्राएं करें।",
                "मुख्य स्ट्रेच को बिना जोर लगाए 10 से 30 सेकंड तक रोकें।",
                "अंत में 2 मिनट शांत विश्राम व गहरी सांस लें।",
            ],
            "precautions_en": "Modify deep bends if dizzy, pregnant, or managing high BP.",
            "precautions_hi": "चक्कर या उच्च बीपी होने पर बहुत आगे झुकने से बचें।",
            "suitability_note_en": f"Scaled for {tier} tier (age {age}, activity: {activity}).",
            "suitability_note_hi": f"उम्र {age} व '{activity}' स्तर के अनुकूल।",
        }
    elif any(k in el for k in ["weight", "dumbbell", "band", "strength", "squat", "push", "gym", "deadlift", "bench", "plank"]):
        if tier == "athletic":
            dur_en, dur_hi, tsec, cals, stp = "10 to 12 reps, 3–4 sets (30 mins)", "10 से 12 दोहराव, 3–4 सेट (30 मिनट)", 1800, 220, 15.0
        elif tier == "moderate":
            dur_en, dur_hi, tsec, cals, stp = "10 reps, 3 sets (15 mins)", "10 दोहराव, 3 सेट (15 मिनट)", 900, 110, 11.5
        else:
            dur_en, dur_hi, tsec, cals, stp = "8 to 10 slow reps, 2 sets (5 mins)", "8 से 10 धीमे दोहराव, 2 सेट (5 मिनट)", 300, 40, 8.5
        data_fb = {
            "name_en": ex_name.title(), "name_hi": ex_name.title(),
            "category_en": "Strength Training", "category_hi": "शक्ति व्यायाम",
            "workout_type": "strength",
            "duration_en": dur_en, "duration_hi": dur_hi,
            "recommended_time_en": "Morning 7:00–10:00 AM or late afternoon 4:30–6:30 PM",
            "recommended_time_hi": "सुबह 7:00–10:00 बजे या शाम 4:30–6:30 बजे",
            "timer_seconds": tsec, "calories_burned": cals, "strain_points": stp,
            "steps_en": [
                "Complete 3–5 minutes of dynamic warm-up before loading muscles.",
                "Use controlled full-range form (2 seconds lifting, brief pause, 2–3 seconds lowering).",
                "Exhale during exertion and never hold your breath.",
                "Rest 60–90 seconds between sets and hydrate well.",
            ],
            "steps_hi": [
                "वजन उठाने से पहले 3–5 मिनट हल्का वार्म-अप करें।",
                "संतुलित और नियंत्रित तरीके से पूरा दोहराव करें।",
                "जोर लगाते समय सांस छोड़ें; सांस कभी न रोकें।",
                "सेट्स के बीच 60–90 सेकंड आराम करें और पानी पिएं।",
            ],
            "precautions_en": "Prioritize clean form over heavy load; stop immediately if joints pinch sharply.",
            "precautions_hi": "अधिक वजन से अधिक सही मुद्रा पर ध्यान दें; तेज दर्द पर रुकें।",
            "suitability_note_en": f"Calibrated to {tier} strength tier for age {age} ({activity}).",
            "suitability_note_hi": f"उम्र {age} ({activity}) के लिए {tier} शक्ति स्तर।",
        }
    else:
        if tier == "athletic":
            dur_en, dur_hi, tsec, cals, stp = "30 mins active session", "30 मिनट सक्रिय अभ्यास", 1800, 230, 14.0
        elif tier == "moderate":
            dur_en, dur_hi, tsec, cals, stp = "20 mins steady pace", "20 मिनट नियमित गति", 1200, 130, 11.0
        else:
            dur_en, dur_hi, tsec, cals, stp = "10 mins gentle pace", "10 मिनट आरामदायक गति", 600, 35, 7.0
        data_fb = {
            "name_en": ex_name.title(), "name_hi": ex_name.title(),
            "category_en": "Custom Activity", "category_hi": "कस्टम व्यायाम",
            "workout_type": "cardio" if tier != "gentle" else "recovery",
            "duration_en": dur_en, "duration_hi": dur_hi,
            "recommended_time_en": "Morning 6:30–8:30 AM or pleasant late afternoon 5:00 PM",
            "recommended_time_hi": "सुबह 6:30–8:30 बजे या शाम 5:00 बजे",
            "timer_seconds": tsec, "calories_burned": cals, "strain_points": stp,
            "steps_en": [
                "Start with 3–5 minutes of light warm-up movements.",
                f"Perform {ex_name} with steady form and pace suited to your {tier} fitness level.",
                "Take short hydration breaks whenever needed.",
                "Finish with 2–3 minutes of easy cool-down and light stretching.",
            ],
            "steps_hi": [
                "3–5 मिनट हल्के वार्म-अप से शुरुआत करें।",
                f"{ex_name} को अपने {tier} फिटनेस स्तर के अनुसार सही मुद्रा में करें।",
                "जरूरत पड़ने पर पानी पीने के लिए छोटा विराम लें।",
                "अंत में 2–3 मिनट कूल-डाउन व हल्की स्ट्रेचिंग करें।",
            ],
            "precautions_en": "Stop immediately if you feel sharp pain, chest tightness, or dizziness.",
            "precautions_hi": "तेज दर्द, सीने में भारीपन या चक्कर आने पर तुरंत रुकें।",
            "suitability_note_en": f"Adapted to {tier} fitness tier (age {age}, activity: {activity}).",
            "suitability_note_hi": f"उम्र {age} व '{activity}' स्तर के अनुसार {tier} तीव्रता।",
        }

    san = _apply_downgrade_notice(_sanitize_custom_exercises([data_fb])[0])
    san["image_file"] = _generate_or_match_exercise_image(
        san.get("name_en") or ex_name,
        target_muscles=san.get("target_muscles_en") or "",
        workout_type=san.get("workout_type") or "recovery",
        posture=san.get("posture") or "standing",
    )
    return {"source": "wellness_engine", "model_used": "wellness_engine", "ai_error": ai_err_msg, "fitness_tier": tier, "exercise": san}


def _suggest_plan_for_member(profile, state, plan_type="fitness", goal_note="", intensity_level="auto"):
    """Generate age- and fitness-aware AI fitness or meal plan with strict safety rules and smart fallback."""
    plan_type = "meal" if str(plan_type).strip().lower() == "meal" else "fitness"
    goal_clean = str(goal_note or "").strip()[:240]
    ailments = profile.get("ailments") or []
    age = int(profile.get("age") or 60)
    activity = str(profile.get("activity_level") or "light")
    if plan_type == "fitness":
        block = _check_exercise_safety_block(profile, state)
        if block:
            return {
                **block,
                "suggestion": {
                    "plan_id": "safety_rest",
                    "plan_name_en": "Rest & Check With Doctor (Exercise Paused)",
                    "plan_name_hi": "आराम करें व डॉक्टर से मिलें (व्यायाम रोका गया)",
                    "rationale_en": block["reason_en"],
                    "rationale_hi": block["reason_hi"],
                    "exercise_ids": [],
                    "custom_exercises": [],
                    "caregiver_note_en": "Exercise paused until urgent vitals are reviewed by a doctor.",
                    "caregiver_note_hi": "आपातकालीन मानकों की डॉक्टर द्वारा समीक्षा तक व्यायाम रोका गया है।",
                    "safety_note_en": block["reason_en"],
                    "safety_note_hi": block["reason_hi"],
                },
            }
    tier = _resolve_fitness_tier(profile, intensity_level, state=state)
    recovery_zone = ((state.get("systems") or {}).get("recovery") or {}).get("zone") or "unknown"
    recovery_ctx = "no metrics logged today (normal baseline)" if recovery_zone == "unknown" else recovery_zone
    lv = ((state.get("vitals") or {}).get("latest") or {})
    slp = ((state.get("systems") or {}).get("sleep") or {}).get("hours")
    jp = ((state.get("journal") or {}).get("joint_pain_level"))

    gemini_key = _get_gemini_key()
    if gemini_key:
        try:
            safety_rule = (
                "STRICT SAFETY RULES: NEVER diagnose medical conditions, NEVER prescribe, suggest, or adjust any medications or doses "
                "(such as insulin, metformin, or BP tablets). Match intensity honestly to the person's age, fitness level, and conditions, "
                "and remind the family to confirm with a doctor/physiotherapist/dietitian if medical conditions exist."
            )
            ctx = (
                f"Member profile: ({age}yo {profile.get('sex')}, "
                f"height: {profile.get('height_cm')}cm, weight: {profile.get('weight_kg')}kg, "
                f"fitness/activity level: {activity}, target intensity tier: {tier}, "
                f"conditions/ailments: {', '.join(ailments) if ailments else 'none listed'}, "
                f"diet: {profile.get('dietary_preference')}, latest BP: {lv.get('bp_systolic')}/{lv.get('bp_diastolic')}, "
                f"fasting sugar: {lv.get('blood_sugar_fasting')} mg/dL, SpO2: {lv.get('spo2')}%, resting HR: {lv.get('resting_hr')} bpm, "
                f"sleep: {slp}h, joint pain: {jp}/5, recovery zone: {recovery_ctx}. Goal note: {goal_clean or 'balanced daily fitness'}."
            )
            if plan_type == "fitness":
                if tier in ("athletic", "moderate"):
                    prompt = (
                        f"You are a personalized fitness planner. {safety_rule}\n{ctx}\n"
                        f"Build a real, age-appropriate {tier}-level workout routine with 3 to 5 exercises in custom_exercises "
                        "(e.g., Road/Outdoor Cycling, Running, Push-ups, Squats, Planks, Dumbbell Training, Vinyasa Yoga — do NOT restrict to chair or senior-gentle movements unless the goal asks for it!).\n"
                        "Return ONLY valid JSON with keys: plan_name_en, plan_name_hi, rationale_en, rationale_hi, "
                        "exercise_ids ([]), custom_exercises (array of {name_en, name_hi, workout_type ('recovery'|'strength'|'cardio'), duration_en, duration_hi, recommended_time_en, recommended_time_hi, timer_seconds, calories_burned, steps_en, steps_hi, precautions_en, precautions_hi}), "
                        "caregiver_note_en, caregiver_note_hi, safety_note_en, safety_note_hi. Keep English and Hindi strictly separate."
                    )
                else:
                    catalog_lines = "\n".join(
                        f"- {e['id']}: {e['name_en']} ({e['workout_type']}, {e['duration_en']}, helps: {', '.join(e['primary_ailments'])})"
                        for e in EXERCISES_DATABASE
                    )
                    prompt = (
                        f"You are a personalized gentle fitness planner. {safety_rule}\n{ctx}\n"
                        f"Choose 3 to 5 suitable exercise IDs from this catalog:\n{catalog_lines}\n"
                        "Optionally add 0 to 2 gentle custom exercises in custom_exercises if the goal asks for something specific.\n"
                        "Return ONLY valid JSON with keys: plan_name_en, plan_name_hi, rationale_en, rationale_hi, "
                        "exercise_ids (array of catalog IDs), custom_exercises (array of {name_en, name_hi, workout_type ('recovery'|'strength'|'cardio'), duration_en, duration_hi, recommended_time_en, recommended_time_hi, timer_seconds, steps_en, steps_hi, precautions_en, precautions_hi}), "
                        "caregiver_note_en, caregiver_note_hi, safety_note_en, safety_note_hi. Keep English and Hindi strictly separate."
                    )
            else:
                prompt = (
                    f"You are an Indian and global nutrition meal planner. {safety_rule}\n{ctx}\n"
                    "Build a practical 1-day meal plan matched honestly to the person's age, weight, fitness level, diet, and goal.\n"
                    "Return ONLY valid JSON with keys: plan_name_en, plan_name_hi, rationale_en, rationale_hi, "
                    "slots ({breakfast, lunch, snack, dinner}, each with {time, name_en, name_hi, cal, p, c, f, fib, ca, na, k}), "
                    "caregiver_note_en, caregiver_note_hi, safety_note_en, safety_note_hi. Keep English and Hindi strictly separate."
                )
            raw_txt, used_model = _call_gemini_generate([{"text": prompt}], prefer_lite=True, timeout=14, json_mode=True)
            parsed = _parse_gemini_json(raw_txt)
            if plan_type == "fitness":
                valid_ids = [eid for eid in (parsed.get("exercise_ids") or []) if any(e["id"] == eid for e in EXERCISES_DATABASE)]
                custom_ex = _sanitize_custom_exercises(parsed.get("custom_exercises") or [])
                all_ids = valid_ids + [c["id"] for c in custom_ex]
                if len(all_ids) >= 2:
                    return {
                        "source": "gemini",
                        "model_used": used_model,
                        "ai_error": "",
                        "fitness_tier": tier,
                        "suggestion": {
                            "plan_id": "ai_suggested",
                            "plan_name_en": _apply_medical_safety_text(str(parsed.get("plan_name_en") or "AI Personalized Routine")[:90], "en"),
                            "plan_name_hi": _apply_medical_safety_text(str(parsed.get("plan_name_hi") or "एआई अनुकूलित दिनचर्या")[:90], "hi"),
                            "rationale_en": _apply_medical_safety_text(str(parsed.get("rationale_en") or "")[:360], "en"),
                            "rationale_hi": _apply_medical_safety_text(str(parsed.get("rationale_hi") or "")[:360], "hi"),
                            "exercise_ids": all_ids[:8],
                            "custom_exercises": custom_ex,
                            "caregiver_note_en": _apply_medical_safety_text(str(parsed.get("caregiver_note_en") or "")[:200], "en"),
                            "caregiver_note_hi": _apply_medical_safety_text(str(parsed.get("caregiver_note_hi") or "")[:200], "hi"),
                            "safety_note_en": _apply_medical_safety_text(str(parsed.get("safety_note_en") or "General wellness guidance — confirm with a doctor or physiotherapist if needed.")[:220], "en"),
                            "safety_note_hi": _apply_medical_safety_text(str(parsed.get("safety_note_hi") or "यह सामान्य स्वास्थ्य सुझाव है — आवश्यकता होने पर डॉक्टर या फिजियोथेरेपिस्ट से पुष्टि करें।")[:220], "hi"),
                        },
                    }
            else:
                fb_tpl = MEAL_PLAN_TEMPLATES[0]["slots"]
                slots = _sanitize_meal_slots(parsed.get("slots"), fb_tpl)
                if len(slots) >= 2:
                    return {
                        "source": "gemini",
                        "model_used": used_model,
                        "ai_error": "",
                        "fitness_tier": tier,
                        "suggestion": {
                            "plan_id": "ai_suggested",
                            "plan_name_en": _apply_medical_safety_text(str(parsed.get("plan_name_en") or "AI Personalized Meal Plan")[:90], "en"),
                            "plan_name_hi": _apply_medical_safety_text(str(parsed.get("plan_name_hi") or "एआई अनुकूलित आहार योजना")[:90], "hi"),
                            "rationale_en": _apply_medical_safety_text(str(parsed.get("rationale_en") or "")[:360], "en"),
                            "rationale_hi": _apply_medical_safety_text(str(parsed.get("rationale_hi") or "")[:360], "hi"),
                            "slots": slots,
                            "caregiver_note_en": _apply_medical_safety_text(str(parsed.get("caregiver_note_en") or "")[:200], "en"),
                            "caregiver_note_hi": _apply_medical_safety_text(str(parsed.get("caregiver_note_hi") or "")[:200], "hi"),
                            "safety_note_en": _apply_medical_safety_text(str(parsed.get("safety_note_en") or "General wellness guidance — confirm with a doctor or dietitian before major diet changes.")[:220], "en"),
                            "safety_note_hi": _apply_medical_safety_text(str(parsed.get("safety_note_hi") or "यह सामान्य स्वास्थ्य सुझाव है — बड़े बदलाव से पहले डॉक्टर या आहार विशेषज्ञ से पुष्टि करें।")[:220], "hi"),
                        },
                    }
        except Exception as exc:
            ai_err_msg = str(exc)[:140]
            print(f"AI plan suggestion fallback ({plan_type}, {tier}): {exc}")
    else:
        ai_err_msg = "GEMINI_API_KEY not set"

    if "ai_err_msg" not in locals():
        ai_err_msg = ""

    # Tier- and goal-aware deterministic fallback
    gl = goal_clean.lower()
    if plan_type == "fitness":
        custom_fb = []
        if tier in ("athletic", "moderate") and not any(k in gl for k in ("gentle", "chair", "senior")):
            if any(k in gl for k in ("back", "spine", "posture", "कमर", "पीठ")):
                custom_fb = _sanitize_custom_exercises([
                    {"name_en": "Cat-Cow & Thoracic Mobility", "name_hi": "कैट-काउ व पीठ मोबिलिटी", "workout_type": "recovery", "duration_en": "10 slow cycles (5 mins)", "duration_hi": "10 धीमे चक्र (5 मिनट)", "recommended_time_en": "Morning or post-work", "timer_seconds": 300, "steps_en": ["Start on hands and knees on a mat.", "Inhale arch gently, exhale round spine smoothly.", "Repeat 10 controlled cycles."], "precautions_en": "Stop if sharp lower-back pain occurs."},
                    {"name_en": "Glute Bridges", "name_hi": "ग्लूट ब्रिज", "workout_type": "strength", "duration_en": "12 reps, 3 sets (8 mins)", "duration_hi": "12 दोहराव, 3 सेट (8 मिनट)", "recommended_time_en": "Morning or evening", "timer_seconds": 480, "steps_en": ["Lie on back with knees bent, feet flat.", "Lift hips smoothly squeezing glutes.", "Pause 2 seconds and lower slowly."], "precautions_en": "Keep lower back neutral; avoid over-arching."},
                    {"name_en": "Forearm / High Plank", "name_hi": "कोर प्लैंक", "workout_type": "strength", "duration_en": "30–45s hold, 3 sets", "duration_hi": "30–45 सेकंड, 3 सेट", "recommended_time_en": "Any active session", "timer_seconds": 180, "steps_en": ["Keep body in one straight line from head to heels.", "Brace core and breathe steadily."], "precautions_en": "Drop to knees if hips sag or back aches."},
                    {"name_en": "Brisk Walk or Easy Cycling", "name_hi": "तेज सैर या हल्की साइकिलिंग", "workout_type": "cardio", "duration_en": "25 mins steady pace", "duration_hi": "25 मिनट नियमित गति", "recommended_time_en": "Morning 6:30 AM or evening 5:30 PM", "timer_seconds": 1500, "calories_burned": 190, "steps_en": ["Warm up 3 mins, keep steady rhythmic pace, cool down 2 mins."], "precautions_en": "Wear supportive shoes / helmet."},
                ])
                pname_en = f"Active Back Strength & Mobility ({profile.get('name')})"
                pname_hi = f"सक्रिय कमर मजबूती व मोबिलिटी ({profile.get('name')})"
            else:
                is_ath = tier == "athletic"
                custom_fb = _sanitize_custom_exercises([
                    {"name_en": "Road / Outdoor Cycling" if is_ath else "Steady Cycling or Brisk Walk", "name_hi": "रोड साइकिलिंग" if is_ath else "नियमित साइकिलिंग / तेज सैर", "workout_type": "cardio", "duration_en": "35 mins tempo" if is_ath else "25 mins steady", "duration_hi": "35 मिनट" if is_ath else "25 मिनट", "recommended_time_en": "Morning 6:00–8:00 AM", "timer_seconds": 2100 if is_ath else 1500, "calories_burned": 320 if is_ath else 190, "steps_en": ["Check helmet/gear and warm up 5 mins.", "Hold steady aerobic pace.", "Cool down 5 mins & stretch."], "precautions_en": "Wear a helmet and hydrate every 15 mins."},
                    {"name_en": "Bodyweight Squats & Lunges", "name_hi": "स्क्वैट्स व लंजेस", "workout_type": "strength", "duration_en": "12 reps, 3 sets (12 mins)", "duration_hi": "12 दोहराव, 3 सेट", "recommended_time_en": "Morning or evening", "timer_seconds": 720, "calories_burned": 110, "steps_en": ["Keep chest tall, lower hips back smoothly.", "Drive through heels back up.", "Rest 60s between sets."], "precautions_en": "Keep knees aligned over toes."},
                    {"name_en": "Push-ups & Core Plank", "name_hi": "पुश-अप्स व प्लैंक", "workout_type": "strength", "duration_en": "10–15 push-ups + 45s plank, 3 sets", "duration_hi": "3 सेट पुश-अप्स व प्लैंक", "recommended_time_en": "Any active session", "timer_seconds": 600, "calories_burned": 95, "steps_en": ["Keep core braced and back straight.", "Lower chest with control and press up.", "Follow with a 45s plank hold."], "precautions_en": "Scale to incline/knees if form breaks."},
                    {"name_en": "Dynamic Mobility & Stretch", "name_hi": "डायनामिक स्ट्रेचिंग", "workout_type": "recovery", "duration_en": "10 mins full body", "duration_hi": "10 मिनट संपूर्ण स्ट्रेच", "recommended_time_en": "Post-workout cool-down", "timer_seconds": 600, "calories_burned": 40, "steps_en": ["Stretch hamstrings, quads, hips, chest, and shoulders for 30s each."], "precautions_en": "Never bounce during stretches."},
                ])
                pname_en = f"{'Active Athletic' if is_ath else 'Moderate Fitness'} Plan ({profile.get('name')})"
                pname_hi = f"{'सक्रिय एथलेटिक' if is_ath else 'मध्यम फिटनेस'} योजना ({profile.get('name')})"
            picked = [c["id"] for c in custom_fb]
            rat_en = f"Built as a real {tier}-tier workout for age {age} ({activity}) — not senior chair exercises."
            rat_hi = f"उम्र {age} ({activity}) के लिए वास्तविक {tier} स्तर की व्यायाम योजना।"
            return {
                "source": "wellness_engine",
                "model_used": "wellness_engine",
                "ai_error": ai_err_msg,
                "fitness_tier": tier,
                "suggestion": {
                    "plan_id": "ai_suggested",
                    "plan_name_en": pname_en,
                    "plan_name_hi": pname_hi,
                    "rationale_en": rat_en,
                    "rationale_hi": rat_hi,
                    "exercise_ids": picked,
                    "custom_exercises": custom_fb,
                    "caregiver_note_en": goal_clean or "Warm up properly and hydrate throughout.",
                    "caregiver_note_hi": goal_clean or "सही वार्म-अप करें और पर्याप्त पानी पिएं।",
                    "safety_note_en": "General fitness guidance — adjust intensity to comfort and consult a professional if you have pain or medical conditions.",
                    "safety_note_hi": "यह सामान्य फिटनेस सुझाव है — दर्द या चिकित्सा समस्या होने पर विशेषज्ञ से पूछें।",
                },
            }
        if any(k in gl for k in ("back", "spine", "posture", "neck", "shoulder", "कमर", "पीठ")):
            picked = ["chair_surya_namaskar", "seated_shoulder_rolls", "deep_belly_breathing", "wall_pushups"]
            custom_fb = _sanitize_custom_exercises([{
                "name_en": "Seated Cat-Cow Spine Stretch",
                "name_hi": "कुर्सी पर हल्की रीढ़ लचीलापन मुद्रा",
                "workout_type": "recovery",
                "duration_en": "8 slow breath cycles (90s)",
                "duration_hi": "8 धीमी सांस चक्र (90 सेकंड)",
                "recommended_time_en": "Morning 7:30 AM or after sitting for 1 hour",
                "recommended_time_hi": "सुबह 7:30 बजे या 1 घंटा बैठने के बाद",
                "timer_seconds": 90,
                "steps_en": ["Sit forward on a sturdy chair with hands on knees.", "Inhale, lift chest gently.", "Exhale, round upper back softly."],
                "steps_hi": ["मजबूत कुर्सी पर बैठें और हाथ घुटनों पर रखें।", "सांस लें और सीना हल्का ऊपर उठाएं।", "सांस छोड़ते हुए पीठ हल्की गोल करें।"],
                "precautions_en": "Move gently within comfort; stop if back pain sharpens.",
                "precautions_hi": "आरामदायक दायरे में धीरे करें; तेज दर्द पर रुकें।",
            }])
            picked = [custom_fb[0]["id"]] + picked
            pname_en = f"Gentle Back & Posture Routine ({profile.get('name')})"
            pname_hi = f"कोमल कमर व रीढ़ दिनचर्या ({profile.get('name')})"
            rat_en = f"Focused on spine mobility, upper-back release, and gentle posture support for '{goal_clean}'."
            rat_hi = f"'{goal_clean}' के लिए रीढ़ के लचीलेपन और कमर आराम पर केंद्रित सुरक्षित व्यायाम।"
        elif any(k in gl for k in ("knee", "joint", "arthritis", "घुटन", "जोड़")):
            picked = ["chair_knee_extension", "ankle_pumps_circles", "calf_raises_chair", "chair_surya_namaskar"]
            pname_en = f"Joint & Knee Comfort Routine ({profile.get('name')})"
            pname_hi = f"जोड़ों व घुटनों के आराम की दिनचर्या ({profile.get('name')})"
            rat_en = f"Low-impact seated and supported movements tailored for '{goal_clean}'."
            rat_hi = f"'{goal_clean}' के लिए बिना दबाव वाले कुर्सी व्यायाम।"
        elif any(k in gl for k in ("muscle", "strength", "strong", "power", "मजबूत")):
            picked = ["chair_sit_to_stand", "wall_pushups", "seated_arm_raises", "calf_raises_chair"]
            pname_en = f"Gentle Strength & Muscle Routine ({profile.get('name')})"
            pname_hi = f"हल्की मजबूती व मांसपेशी दिनचर्या ({profile.get('name')})"
            rat_en = f"Progressive bodyweight & supported strength movements tailored for '{goal_clean}'."
            rat_hi = f"'{goal_clean}' के लिए सुरक्षित व सहारे वाले शक्ति व्यायाम।"
        else:
            ranked = rank_exercises(ailments, recovery_zone)
            picked = [e["id"] for e in ranked[:4]]
            cond_en = ", ".join(ailments) if ailments else "daily mobility"
            pname_en = f"Personalized Gentle Routine ({profile.get('name')})"
            pname_hi = f"अनुकूलित कोमल दिनचर्या ({profile.get('name')})"
            rat_en = f"Selected 4 low-impact exercises matching {cond_en} and today's {recovery_zone} recovery status."
            rat_hi = f"{cond_en} और आज की स्थिति के अनुसार 4 सुरक्षित व हल्के व्यायाम चुने गए हैं।"
        return {
            "source": "wellness_engine",
            "model_used": "wellness_engine",
            "ai_error": ai_err_msg,
            "suggestion": {
                "plan_id": "ai_suggested",
                "plan_name_en": pname_en,
                "plan_name_hi": pname_hi,
                "rationale_en": rat_en,
                "rationale_hi": rat_hi,
                "exercise_ids": picked,
                "custom_exercises": custom_fb,
                "caregiver_note_en": goal_clean or "Take it gently and pause if anything feels uncomfortable.",
                "caregiver_note_hi": goal_clean or "आराम से करें और किसी भी असुविधा पर रुक जाएं।",
                "safety_note_en": "General wellness guidance — confirm with doctor or physiotherapist before starting.",
                "safety_note_hi": "यह सामान्य स्वास्थ्य सुझाव है — शुरू करने से पहले डॉक्टर या फिजियोथेरेपिस्ट से पुष्टि करें।",
            },
        }
    if any(k in gl for k in ("muscle", "protein", "strength", "weight gain", "body", "प्रोटीन", "मांसपेशी")):
        return {
            "source": "wellness_engine",
            "model_used": "wellness_engine",
            "ai_error": ai_err_msg,
            "suggestion": {
                "plan_id": "ai_suggested",
                "plan_name_en": "High-Protein Muscle Support Plan",
                "plan_name_hi": "उच्च प्रोटीन मांसपेशी आहार योजना",
                "rationale_en": f"Higher-protein Indian home meals (~78g protein, ~1,600 kcal) tailored for '{goal_clean}' while staying gentle on digestion.",
                "rationale_hi": f"'{goal_clean}' के लिए लगभग 78 ग्राम प्रोटीन वाला संतुलित घरेलू भारतीय आहार।",
                "slots": {
                    "breakfast": {"preset_id": None, "time": "08:30", "name_en": "Moong Dal & Paneer Chilla with Curd", "name_hi": "मूंग दाल व पनीर चीला और दही", "cal": 390, "p": 22.0, "c": 42.0, "f": 13.5, "fib": 6.5, "ca": 280, "na": 340, "k": 410, "image": "/sample_foods/paneer_paratha.jpg", "glycemic_impact": "low", "ai_source": "wellness_engine"},
                    "lunch": {"preset_id": None, "time": "13:00", "name_en": "2 Rotis, Thick Dal, Soya/Paneer Bhurji & Dahi", "name_hi": "2 रोटी, गाढ़ी दाल, सोया/पनीर भुर्जी व दही", "cal": 560, "p": 28.0, "c": 62.0, "f": 18.0, "fib": 10.5, "ca": 340, "na": 490, "k": 680, "image": "/sample_foods/thali.jpg", "glycemic_impact": "moderate", "ai_source": "wellness_engine"},
                    "snack": {"preset_id": None, "time": "17:00", "name_en": "Roasted Chana & Milk / Sattu Drink", "name_hi": "भुना चना व दूध / सत्तू", "cal": 250, "p": 12.5, "c": 30.0, "f": 6.5, "fib": 5.5, "ca": 220, "na": 110, "k": 340, "image": "/sample_foods/khichdi.jpg", "glycemic_impact": "low", "ai_source": "wellness_engine"},
                    "dinner": {"preset_id": None, "time": "19:30", "name_en": "Palak Paneer (or 2 Eggs) & 2 Phulkas", "name_hi": "पालक पनीर (या 2 अंडे) व 2 फुलके", "cal": 400, "p": 18.0, "c": 40.0, "f": 15.0, "fib": 7.0, "ca": 290, "na": 360, "k": 510, "image": "/sample_foods/thepla.jpg", "glycemic_impact": "low", "ai_source": "wellness_engine"},
                },
                "caregiver_note_en": goal_clean or "Spread protein evenly across meals and stay well hydrated.",
                "caregiver_note_hi": goal_clean or "हर भोजन में प्रोटीन संतुलित रखें और पर्याप्त पानी पिएं।",
                "safety_note_en": "General wellness guidance — confirm protein targets with a doctor or dietitian (especially with kidney concerns).",
                "safety_note_hi": "यह सामान्य स्वास्थ्य सुझाव है — किडनी या अन्य समस्या में प्रोटीन मात्रा डॉक्टर से पुष्टि करें।",
            },
        }
    if any(k in gl for k in ("weight", "fat", "slim", "light", "lose", "वज़न", "हल्का")):
        return {
            "source": "wellness_engine",
            "model_used": "wellness_engine",
            "ai_error": ai_err_msg,
            "suggestion": {
                "plan_id": "ai_suggested",
                "plan_name_en": "Light High-Fiber Indian Plan",
                "plan_name_hi": "हल्की उच्च-फाइबर आहार योजना",
                "rationale_en": f"Calorie-conscious (~1,180 kcal), high-fiber home meals tailored for '{goal_clean}'.",
                "rationale_hi": f"'{goal_clean}' के लिए कम कैलोरी और उच्च फाइबर घरेलू भोजन।",
                "slots": {
                    "breakfast": {"preset_id": None, "time": "08:30", "name_en": "Vegetable Dalia or Poha with Sprouts", "name_hi": "सब्ज़ी दलिया या अंकुरित पोहा", "cal": 265, "p": 9.5, "c": 43.0, "f": 4.5, "fib": 7.5, "ca": 65, "na": 250, "k": 380, "image": "/sample_foods/poha.jpg", "glycemic_impact": "low", "ai_source": "wellness_engine"},
                    "lunch": {"preset_id": None, "time": "13:00", "name_en": "1-2 Phulkas, Yellow Dal, Green Sabzi & Salad", "name_hi": "1-2 फुलके, पीली दाल, हरी सब्ज़ी व सलाद", "cal": 410, "p": 16.0, "c": 58.0, "f": 9.0, "fib": 12.0, "ca": 195, "na": 420, "k": 690, "image": "/sample_foods/thali.jpg", "glycemic_impact": "low", "ai_source": "wellness_engine"},
                    "snack": {"preset_id": None, "time": "16:30", "name_en": "Roasted Makhana & Green Tea / Chaas", "name_hi": "भुना मखाना व छाछ", "cal": 145, "p": 4.5, "c": 22.0, "f": 3.0, "fib": 3.0, "ca": 120, "na": 120, "k": 240, "image": "/sample_foods/khichdi.jpg", "glycemic_impact": "low", "ai_source": "wellness_engine"},
                    "dinner": {"preset_id": None, "time": "19:15", "name_en": "Light Moong Dal Khichdi & Cucumber Raita", "name_hi": "हल्की मूंग दाल खिचड़ी व खीरा रायता", "cal": 340, "p": 13.5, "c": 51.0, "f": 6.5, "fib": 7.5, "ca": 170, "na": 310, "k": 490, "image": "/sample_foods/khichdi.jpg", "glycemic_impact": "low", "ai_source": "wellness_engine"},
                },
                "caregiver_note_en": goal_clean or "Keep dinner light and finish 2 hours before sleep.",
                "caregiver_note_hi": goal_clean or "रात का भोजन हल्का रखें।",
                "safety_note_en": "General wellness guidance — confirm with doctor or dietitian.",
                "safety_note_hi": "यह सामान्य स्वास्थ्य सुझाव है — डॉक्टर या आहार विशेषज्ञ से पुष्टि करें।",
            },
        }
    if "diabetes" in ailments:
        tpl = MEAL_PLAN_TEMPLATES[0]
    elif "hypertension" in ailments or "heart" in ailments:
        tpl = MEAL_PLAN_TEMPLATES[1]
    elif "joint_pain" in ailments or "osteoporosis" in ailments:
        tpl = MEAL_PLAN_TEMPLATES[2]
    else:
        tpl = MEAL_PLAN_TEMPLATES[3]
    return {
        "source": "wellness_engine",
        "model_used": "wellness_engine",
        "ai_error": ai_err_msg,
        "suggestion": {
            "plan_id": "ai_suggested",
            "plan_name_en": tpl["name_en"],
            "plan_name_hi": tpl["name_hi"],
            "rationale_en": f"Matched to {tpl['focus_en'].lower()} based on parent profile.",
            "rationale_hi": f"माता-पिता की प्रोफाइल के अनुसार {tpl['focus_hi']} चुना गया।",
            "slots": dict(tpl["slots"]),
            "caregiver_note_en": goal_clean or "Simple home-cooked meals with steady timing.",
            "caregiver_note_hi": goal_clean or "समय पर सरल व घर का बना भोजन।",
            "safety_note_en": "General wellness guidance — confirm with doctor or dietitian.",
            "safety_note_hi": "यह सामान्य स्वास्थ्य सुझाव है — डॉक्टर या आहार विशेषज्ञ से पुष्टि करें।",
        },
    }


def rank_exercises(user_ailments, recovery_zone="green", assigned_ids=None, age=60):
    assigned_set = set(assigned_ids or [])
    ail_set = set(user_ailments or [])
    try:
        is_frail = int(age or 60) >= 75
    except Exception:
        is_frail = False
    phase_order = {"warmup": 0, "main": 1, "cooldown": 2}
    scored = []
    for ex in EXERCISES_DATABASE:
        contras = set(ex.get("contraindication_tags") or [])
        if (contras & ail_set) or (is_frail and "frail_75plus" in contras):
            if ex["id"] not in assigned_set:
                continue
        matches = set(ex["primary_ailments"]).intersection(ail_set)
        is_assigned = ex["id"] in assigned_set
        boost = 4 if is_assigned else (2 if recovery_zone == "red" and ex["workout_type"] == "recovery" else 0)
        scored.append({
            **ex,
            "matched_ailments": list(matches),
            "is_assigned": is_assigned,
            "is_recommended": is_assigned or len(matches) > 0,
            "_k": (0 if is_assigned else 1, phase_order.get(ex.get("phase", "main"), 1), -(len(matches) + boost), ex["strain_points"]),
        })
    scored.sort(key=lambda x: x["_k"])
    for item in scored:
        item.pop("_k", None)
    return scored if scored else [EXERCISES_DATABASE[1]]


def compute_habit_correlations(cur, member_id):
    cur.execute("""
        SELECT j.habits_json, m.recovery_score
        FROM member_journal_entries j
        JOIN member_daily_metrics m ON j.member_id = m.member_id AND j.log_date = m.log_date
        WHERE j.member_id = ?
        ORDER BY j.log_date DESC LIMIT 90
    """, (member_id,))
    rows = cur.fetchall()
    out = []
    for h in HABIT_CATALOG:
        hid = h["id"]
        yes_v, no_v = [], []
        for hj, rec in rows:
            try:
                hm = json.loads(hj) if hj else {}
            except Exception:
                hm = {}
            (yes_v if hm.get(hid) else no_v).append(rec)
        if not (yes_v and no_v):
            continue
        delta = round(sum(yes_v) / len(yes_v) - sum(no_v) / len(no_v))
        if delta != 0:
            out.append({"id": hid, "name_en": h["name_en"], "name_hi": h["name_hi"], "icon": h["icon"], "delta_recovery": delta, "samples": len(yes_v)})
    out.sort(key=lambda x: abs(x["delta_recovery"]), reverse=True)
    return out


def compute_member_state(conn, member_id):
    cur = conn.cursor()
    profile = _fetch_member(cur, member_id)
    if not profile:
        return None

    today_str = get_today_str()
    sleep_goal = float(profile.get("sleep_goal_hours", 7.5))
    water_goal = int(profile.get("water_goal_glasses", 8))
    ailments = profile.get("ailments", [])

    cur.execute("""
        SELECT log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
               sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes,
               resting_hr, hrv_ms, resp_rate, spo2, steps
        FROM member_daily_metrics WHERE member_id = ? ORDER BY log_date DESC LIMIT 7
    """, (member_id,))
    m_rows = cur.fetchall()
    today_m = next((r for r in m_rows if r[0] == today_str), None)
    is_demo_member = bool(profile.get("is_demo"))
    has_metrics_today = today_m is not None
    if not today_m and is_demo_member:
        cur.execute("""
            INSERT OR IGNORE INTO member_daily_metrics
            (member_id, log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
             sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes, resting_hr, hrv_ms, resp_rate, spo2, steps)
            VALUES (?, ?, 7.2, 80, 82, 95, 225, 30, 80, 76, 10.0, 28, 78, 3, 0, 68, 42, 15.1, 98, 2800)
        """, (member_id, today_str))
        cur.execute("""
            INSERT OR IGNORE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes)
            VALUES (?, ?, ?, 4, 2, '')
        """, (member_id, today_str, json.dumps({"morning_sunlight": True, "medicines_on_time": True})))
        conn.commit()
        cur.execute("""
            SELECT log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
                   sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes,
                   resting_hr, hrv_ms, resp_rate, spo2, steps
            FROM member_daily_metrics WHERE member_id = ? ORDER BY log_date DESC LIMIT 7
        """, (member_id,))
        m_rows = cur.fetchall()
        today_m = next((r for r in m_rows if r[0] == today_str), m_rows[0] if m_rows else None)
        has_metrics_today = today_m is not None

    # Journal
    cur.execute("SELECT habits_json, mood, joint_pain_level, notes FROM member_journal_entries WHERE member_id = ? AND log_date = ?", (member_id, today_str))
    jrow = cur.fetchone()
    habits = json.loads(jrow[0]) if (jrow and jrow[0]) else {}
    mood = jrow[1] if jrow else (4 if is_demo_member else None)
    joint_pain = jrow[2] if jrow else (2 if is_demo_member else None)
    j_notes = (jrow[3] or "") if jrow else ""
    cur.execute("""
        SELECT log_date, mood, joint_pain_level, notes
        FROM member_journal_entries
        WHERE member_id = ?
        ORDER BY log_date DESC LIMIT 5
    """, (member_id,))
    recent_notes = [{"date": r[0], "mood": r[1], "joint_pain_level": r[2], "notes": r[3] or ""} for r in cur.fetchall()]

    # Vitals
    cur.execute("""
        SELECT id, log_date, timestamp, bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp, resting_hr, hrv_ms, resp_rate, spo2, weight_kg, COALESCE(data_source, 'manual')
        FROM member_vitals_logs WHERE member_id = ? ORDER BY id DESC LIMIT 7
    """, (member_id,))
    vrows = cur.fetchall()
    has_vitals = len(vrows) > 0
    if has_vitals:
        lv = vrows[0]
        latest_vitals_source = "demo_simulated" if is_demo_member else (lv[12] or "manual")
    elif is_demo_member:
        lv = (0, today_str, f"{today_str} 08:15:00", 126, 80, 110, 142, 68, 42, 15.1, 98, profile["weight_kg"], "demo_simulated")
        latest_vitals_source = "demo_simulated"
    else:
        lv = (0, today_str, None, None, None, None, None, None, None, None, None, profile["weight_kg"], "manual")
        latest_vitals_source = "manual"

    # Meals today
    cur.execute("""
        SELECT id, meal_type, slot_key, dish_name_en, dish_name_hi, calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
               health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, timestamp, COALESCE(data_source, 'manual')
        FROM member_meal_logs WHERE member_id = ? AND log_date = ? ORDER BY id DESC
    """, (member_id, today_str))
    meal_rows = cur.fetchall()

    # Workouts today
    cur.execute("""
        SELECT id, timestamp, exercise_id, name_en, name_hi, category_en, category_hi, workout_type, duration_minutes, strain_added, calories_burned
        FROM member_workout_logs WHERE member_id = ? AND log_date = ? ORDER BY id DESC
    """, (member_id, today_str))
    wrows = cur.fetchall()

    # Assigned Plans
    cur.execute("SELECT plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi FROM assigned_meal_plans WHERE member_id = ?", (member_id,))
    amp_row = cur.fetchone()
    completed_slots = {m[2] for m in meal_rows if m[2]}
    assigned_meal_plan = None
    if amp_row:
        raw_slots = json.loads(amp_row[4]) if amp_row[4] else {}
        slots_out = {}
        std_keys = ["breakfast", "lunch", "snack", "dinner"]
        extra_keys = [k for k in raw_slots.keys() if k not in std_keys]
        for sk in std_keys + extra_keys:
            if sk in raw_slots:
                slots_out[sk] = {**raw_slots[sk], "slot_key": sk, "completed": sk in completed_slots}
        done_cnt = sum(1 for v in slots_out.values() if v["completed"])
        assigned_meal_plan = {
            "plan_id": amp_row[0], "plan_name_en": amp_row[1], "plan_name_hi": amp_row[2],
            "assigned_by_name": amp_row[3] or "Family",
            "slots": slots_out,
            "completed_count": done_cnt, "total_count": max(1, len(slots_out)),
            "adherence_pct": round((done_cnt / max(1, len(slots_out))) * 100),
            "caregiver_note_en": amp_row[5] or "", "caregiver_note_hi": amp_row[6] or "",
        }

    cur.execute("SELECT plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi, COALESCE(custom_exercises_json, '[]') FROM assigned_fitness_plans WHERE member_id = ?", (member_id,))
    afp_row = cur.fetchone()
    completed_ex_ids = {w[2] for w in wrows if w[2]}
    assigned_fitness_plan = None
    custom_exercises = []
    if afp_row:
        ex_ids = json.loads(afp_row[4]) if afp_row[4] else []
        try:
            custom_exercises = json.loads(afp_row[7]) if afp_row[7] else []
            if not isinstance(custom_exercises, list):
                custom_exercises = []
        except Exception:
            custom_exercises = []
        combined_ex_map = {e["id"]: e for e in _get_all_library_exercises(conn, profile.get("family_id"))}
        for ce in custom_exercises:
            if isinstance(ce, dict) and ce.get("id"):
                combined_ex_map[ce["id"]] = ce
        ex_items = []
        for eid in ex_ids:
            eobj = combined_ex_map.get(eid)
            if eobj:
                ex_items.append({**eobj, "completed": eid in completed_ex_ids})
        done_ex = sum(1 for e in ex_items if e["completed"])
        assigned_fitness_plan = {
            "plan_id": afp_row[0], "plan_name_en": afp_row[1], "plan_name_hi": afp_row[2],
            "assigned_by_name": afp_row[3] or "Family",
            "exercise_ids": ex_ids, "exercises": ex_items,
            "custom_exercises": custom_exercises,
            "completed_count": done_ex, "total_count": max(1, len(ex_items)),
            "adherence_pct": round((done_ex / max(1, len(ex_items))) * 100),
            "caregiver_note_en": afp_row[5] or "", "caregiver_note_hi": afp_row[6] or "",
        }

    # Physiology Calculations (strictly honest when a real member has no logged metrics yet)
    _jp = joint_pain if joint_pain is not None else 2
    _src_tag = "demo_simulated" if is_demo_member else "manual"
    if today_m:
        sleep_hours = float(today_m[1] if today_m[1] is not None else 0)
        sleep_quality = int(today_m[2] or 0)
        deep_min = int(today_m[3] or 0)
        rem_min = int(today_m[4] or 0)
        core_min = int(today_m[5] or 0)
        awake_min = int(today_m[6] or 0)
        water_glasses = int(today_m[12] or 0)
        nap_minutes = int(today_m[13] or 0)
        rhr = int(lv[7] if lv[7] is not None else (today_m[14] or 0))
        hrv = int(lv[8] if lv[8] is not None else (today_m[15] or 0))
        resp_rate = float(lv[9] if lv[9] is not None else (today_m[16] or 0))
        spo2 = int(lv[10] if lv[10] is not None else (today_m[17] or 0))
        steps = int(today_m[18] or 0)
    else:
        sleep_hours = 0.0
        sleep_quality = 0
        deep_min = rem_min = core_min = awake_min = 0
        water_glasses = 0
        nap_minutes = 0
        rhr = int(lv[7] or 0)
        hrv = int(lv[8] or 0)
        resp_rate = float(lv[9] or 0)
        spo2 = int(lv[10] or 0)
        steps = 0

    # Read today's real synced Health Connect / Apple Health samples (HR for stress, active kcal, provenance)
    hr_samples = []
    hr_platform = None
    active_kcal = 0.0
    wearable_platform = None
    try:
        for _sp, _st, _rec, _pj in cur.execute(
            "SELECT source_platform, sample_type, recorded_at, payload_json FROM wearable_samples WHERE member_id = ? AND log_date = ? ORDER BY recorded_at ASC",
            (member_id, today_str),
        ).fetchall():
            if not wearable_platform and _sp:
                wearable_platform = _sp
            try:
                _p = json.loads(_pj) if _pj else {}
            except Exception:
                _p = {}
            if _st == "hr":
                _bpm = _p.get("bpm") if _p.get("bpm") is not None else _p.get("value")
                try:
                    _bpm_f = float(_bpm)
                except (TypeError, ValueError):
                    _bpm_f = 0.0
                if 25 <= _bpm_f <= 240:
                    _hr_ist = _p.get("hour_ist")
                    if _hr_ist is None:
                        try:
                            _dt = datetime.strptime(str(_rec)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S") + timedelta(hours=5, minutes=30)
                            _hr_ist = _dt.hour
                        except Exception:
                            _hr_ist = 12
                    hr_samples.append({"hour": int(_hr_ist) % 24, "bpm": _bpm_f})
                    if not hr_platform and _sp:
                        hr_platform = _sp
            elif _st == "active_kcal":
                _kv = _p.get("kcal") if _p.get("kcal") is not None else _p.get("value")
                try:
                    _kf = float(_kv)
                except (TypeError, ValueError):
                    _kf = 0.0
                if 1 <= _kf <= 6000:
                    active_kcal = max(active_kcal, _kf)
    except Exception:
        pass
    try:
        wearable_status = wearables.get_wearable_status(conn, member_id)
    except Exception:
        wearable_status = {"connected": False, "connected_apps": [], "devices": []}
    if steps > 0 or hr_samples or wrows:
        has_metrics_today = True

    # 7-Day Rolling Baseline Regulators (only from real rows present)
    hrv_vals = [float(r[15]) for r in m_rows if r[15]]
    rhr_vals = [float(r[14]) for r in m_rows if r[14]]
    rr_vals = [float(r[16]) for r in m_rows if r[16]]
    sh_vals = [float(r[1]) for r in m_rows if r[1]]
    hrv_baseline = round(sum(hrv_vals) / len(hrv_vals)) if hrv_vals else 0
    rhr_baseline = round(sum(rhr_vals) / len(rhr_vals)) if rhr_vals else 0
    resp_baseline = round(sum(rr_vals) / len(rr_vals), 1) if rr_vals else 0.0
    hrv_delta_ms = int(hrv - hrv_baseline) if (hrv and hrv_baseline) else 0
    rhr_delta_bpm = int(rhr - rhr_baseline) if (rhr and rhr_baseline) else 0
    resp_delta = round(resp_rate - resp_baseline, 1) if (resp_rate and resp_baseline) else 0.0
    skin_temp_delta_c = round((rhr_delta_bpm * 0.04) + (resp_delta * 0.08), 1) if (rhr_baseline or resp_baseline) else 0.0
    if skin_temp_delta_c == 0.0:
        skin_temp_delta_c = 0.0

    # Sleep Architecture & Dynamic Sleep Need Planner (WHOOP / Bevel)
    history_7d = []
    sleep_bank_hours = 0.0
    for r in reversed(m_rows):
        d_s = r[0]
        sh = float(r[1] or 7.0)
        sleep_bank_hours += (sh - sleep_goal)
        history_7d.append({
            "date": d_s,
            "day": datetime.strptime(d_s, "%Y-%m-%d").strftime("%a"),
            "sleep_hours": sh,
            "sleep_score": int(r[7] or 75),
            "recovery_score": int(r[8] or 72),
            "strain_score": float(r[9] or 25.0),
            "stress_score": int(r[10] or 30),
            "energy_bank": int(r[11] or 75),
        })
    sleep_bank_hours = round(sleep_bank_hours, 1)

    # Strain calculation (needed for dynamic Sleep Need & Strain Coach)
    base_ambient = 10.0 if profile["activity_level"] != "sedentary" else 6.0
    cardio_strain, muscular_strain = 0.0, 0.0
    workouts = []
    for w in wrows:
        wt = w[7] or "strength"
        sa = float(w[9] or 8.0)
        if wt == "cardio":
            cardio_strain += sa
        elif wt == "strength":
            muscular_strain += sa
        else:
            cardio_strain += sa * 0.4
        workouts.append({
            "id": w[0], "timestamp": w[1], "exercise_id": w[2],
            "name_en": w[3], "name_hi": w[4], "category_en": w[5], "category_hi": w[6],
            "workout_type": wt, "duration_minutes": w[8], "strain_added": sa, "calories_burned": w[10],
        })
    step_strain = min(28.0, round((steps / 1000.0) * 2.4, 1)) if steps > 0 else 0.0
    kcal_strain = min(22.0, round(active_kcal / 35.0, 1)) if active_kcal > 0 else 0.0
    strain_score = min(100.0, round(base_ambient + cardio_strain + muscular_strain + step_strain + kcal_strain, 1))
    # WHOOP iconic logarithmic 0.0 - 21.0 Strain scale
    strain_21 = round(min(21.0, max(0.0, 21.0 * math.log1p(strain_score * 0.068) / math.log1p(100.0 * 0.068))), 1)

    # Dynamic Sleep Need (baseline + recent strain + sleep debt payback - nap credit)
    strain_sleep_add = round((strain_21 / 21.0) * 0.75, 2)
    debt_payback = round(max(0.0, -sleep_bank_hours) * 0.22, 2)
    nap_credit = round(min(0.6, nap_minutes / 60.0 * 0.85), 2)
    sleep_need_hours = round(max(6.5, min(9.8, sleep_goal + strain_sleep_add + debt_payback - nap_credit)), 1)

    raw_stage_sum = int(deep_min or 0) + int(rem_min or 0) + int(core_min or 0)
    stages_tracked = raw_stage_sum > 0
    if stages_tracked:
        asleep_min = raw_stage_sum
        time_in_bed_min = asleep_min + int(awake_min or 0)
        sleep_efficiency = min(99, max(50, round((asleep_min / max(1, time_in_bed_min)) * 100)))
    else:
        asleep_min = int(round(sleep_hours * 60)) if sleep_hours else 0
        sleep_efficiency = None
    if len(sh_vals) >= 2:
        sh_mean = sum(sh_vals) / len(sh_vals)
        sh_var = sum((x - sh_mean) ** 2 for x in sh_vals) / len(sh_vals)
        sleep_consistency = min(97, max(45, round(96 - math.sqrt(sh_var) * 24)))
    else:
        sleep_consistency = None
    _eff_calc = sleep_efficiency if sleep_efficiency is not None else 82
    _cons_calc = sleep_consistency if sleep_consistency is not None else 82
    sleep_score = min(100, max(30, round((min(sleep_hours, sleep_need_hours + 0.3) / sleep_need_hours) * 62 + _eff_calc * 0.22 + _cons_calc * 0.16))) if (has_metrics_today or is_demo_member) else 0

    # Sleep Planner bedtime windows (assuming 06:15 AM wake time)
    def _bedtime_str(hours_needed):
        wake_min = 6 * 60 + 15
        bed_min = (wake_min - int(round(hours_needed * 60)) - 15) % (24 * 60)
        return f"{bed_min // 60:02d}:{bed_min % 60:02d}"

    peak_bedtime = _bedtime_str(sleep_need_hours)
    perform_bedtime = _bedtime_str(max(6.5, sleep_need_hours * 0.88))
    get_by_bedtime = _bedtime_str(max(6.0, sleep_need_hours * 0.78))

    # Recovery Regulator (1-99%) using baseline deviations (WHOOP semantic green/yellow/red)
    hrv_z_score = max(15, min(100, round(68 + hrv_delta_ms * 3.8)))
    rhr_z_score = max(15, min(100, round(72 - rhr_delta_bpm * 4.5)))
    h_score = 70 + (8 if habits.get("medicines_on_time") else 0) + (8 if habits.get("pranayama") else 0) + (6 if habits.get("afternoon_nap") or nap_minutes >= 15 else 0) + (5 if habits.get("morning_sunlight") else 0) - (12 if habits.get("late_dinner") else 0) - (10 if habits.get("high_salt_snack") else 0) - max(0, (_jp - 2) * 6)
    h_score = max(20, min(100, h_score))
    recovery_score = min(99, max(1, round(hrv_z_score * 0.35 + rhr_z_score * 0.20 + sleep_score * 0.30 + h_score * 0.15))) if (has_metrics_today or is_demo_member) else 0
    if not (has_metrics_today or is_demo_member):
        recovery_zone = "unknown"
    else:
        recovery_zone = "green" if recovery_score >= 67 else ("yellow" if recovery_score >= 34 else "red")

    # Adaptive Strain Target Band (0-100% AND WHOOP 0.0-21.0)
    if recovery_zone == "green" and _jp <= 3:
        target_strain = [34, 54]
        target_min_21, target_max_21 = 8.0, 12.5
    elif recovery_zone in ("yellow", "unknown"):
        target_strain = [20, 36]
        target_min_21, target_max_21 = 5.0, 8.5
    else:
        target_strain = [10, 22]
        target_min_21, target_max_21 = 2.0, 5.0

    bp_sys, bp_dia = (int(lv[3]), int(lv[4])) if (lv[3] is not None and lv[4] is not None) else (None, None)
    pranayama_done = bool(habits.get("pranayama")) or any(w["exercise_id"] == "anulom_vilom_pranayama" for w in workouts)
    _bp_s = bp_sys or 120
    _rhr_s = rhr or 68
    if hr_samples:
        _by_hr = {}
        for _hs in hr_samples:
            _by_hr.setdefault(_hs["hour"], []).append(_hs["bpm"])
        _base_rhr = rhr if rhr >= 40 else 65
        stress_curve = []
        for _h in sorted(_by_hr.keys()):
            _avg_bpm = sum(_by_hr[_h]) / len(_by_hr[_h])
            _val = int(max(10, min(95, round(24 + max(0.0, _avg_bpm - _base_rhr) * 1.55 - (hrv_delta_ms * 0.55) - (8 if pranayama_done else 0)))))
            _h12 = _h % 12 or 12
            _lbl = f"{_h12}{'a' if _h < 12 else 'p'}"
            stress_curve.append({"label": _lbl, "value": _val})
        stress_score = int(round(sum(p["value"] for p in stress_curve) / len(stress_curve)))
        stress_3 = round(min(3.0, max(0.0, (stress_score / 100.0) * 3.0)), 1)
        stress_source = hr_platform or wearable_platform or "health_connect"
    else:
        stress_score = int(max(12, min(92, round(34 + (_rhr_s - 66) * 1.1 + max(0, (_bp_s - 125) * 0.7) + (_jp - 1) * 4 + (8 if habits.get("late_dinner") else 0) - (9 if pranayama_done else 0) - (6 if nap_minutes >= 15 else 0))))) if (has_metrics_today or is_demo_member) else 0
        stress_3 = round(min(3.0, max(0.0, (stress_score / 100.0) * 3.0)), 1) if stress_score else 0.0
        stress_curve = [{"label": lbl, "value": int(max(10, min(95, round(max(14, stress_score - 8) + math.sin(i * 0.65) * 8 - (8 if pranayama_done and i in (2, 3) else 0) - (9 if nap_minutes >= 15 and i in (6, 7) else 0)))))} for i, lbl in enumerate(["6a", "7a", "8a", "9a", "11a", "1p", "2p", "4p", "5p", "7p", "8p", "9p"])] if stress_score else []
        stress_source = "estimated" if stress_score else "none"

    # Health Monitor Vitals (honestly labelled with source; no fake values for empty real profiles)
    hm_vitals = []
    if hrv:
        hm_vitals.append({"key": "hrv", "label_en": "HRV", "label_hi": "एचआरवी", "value": f"{hrv} ms", "delta": f"{hrv_delta_ms:+d} ms" if hrv_baseline else "—", "status": "in_range" if hrv_delta_ms >= -5 else ("watch" if hrv_delta_ms >= -10 else "alert"), "source": latest_vitals_source})
    if rhr:
        hm_vitals.append({"key": "rhr", "label_en": "Resting HR", "label_hi": "विश्राम हृदय गति", "value": f"{rhr} bpm", "delta": f"{rhr_delta_bpm:+d} bpm" if rhr_baseline else "—", "status": "in_range" if rhr_delta_bpm <= 3 else ("watch" if rhr_delta_bpm <= 6 else "alert"), "source": latest_vitals_source})
    if resp_rate:
        hm_vitals.append({"key": "resp", "label_en": "Resp Rate", "label_hi": "श्वसन दर", "value": f"{resp_rate} /m", "delta": f"{resp_delta:+.1f}" if resp_baseline else "—", "status": "in_range" if abs(resp_delta) <= 1.2 else "watch", "source": latest_vitals_source})
    if spo2:
        th_check = _get_thresholds(cur, member_id)
        hm_vitals.append({"key": "spo2", "label_en": "Blood Oxygen", "label_hi": "रक्त ऑक्सीजन", "value": f"{spo2}%", "delta": f"≥{th_check['spo2_low_urgent']}%", "status": "in_range" if spo2 >= 95 else ("watch" if spo2 >= th_check["spo2_low_urgent"] else "alert"), "source": latest_vitals_source})
    if is_demo_member:
        hm_vitals.append({"key": "temp", "label_en": "Skin Temp", "label_hi": "त्वचा तापमान", "value": f"{skin_temp_delta_c:+.1f}°C", "delta": "±0.5°C", "status": "in_range" if abs(skin_temp_delta_c) <= 0.5 else "watch", "source": "demo_simulated"})
    if bp_sys is not None and bp_dia is not None:
        th_check = _get_thresholds(cur, member_id)
        bp_status = "alert" if (bp_sys >= th_check["bp_sys_urgent"] or bp_dia >= th_check["bp_dia_urgent"] or bp_sys > 145) else ("in_range" if bp_sys <= 130 and bp_dia <= 85 else "watch")
        hm_vitals.append({"key": "bp", "label_en": "Blood Pressure", "label_hi": "रक्तचाप", "value": f"{bp_sys}/{bp_dia}", "delta": "mmHg", "status": bp_status, "source": latest_vitals_source})
    if lv[5] is not None:
        th_check = _get_thresholds(cur, member_id)
        sg = int(lv[5])
        sg_status = "alert" if (sg < th_check["sugar_low_urgent"] or sg > th_check["sugar_high_urgent"] or sg > 150) else ("in_range" if sg <= 125 else "watch")
        hm_vitals.append({"key": "sugar", "label_en": "Fasting Sugar", "label_hi": "खाली पेट शुगर", "value": f"{sg} mg/dL", "delta": f"PP {lv[6]}" if lv[6] is not None else "—", "status": sg_status, "source": latest_vitals_source})
    in_range_count = sum(1 for hv in hm_vitals if hv["status"] == "in_range")

    # Pace of Aging / Vitality Regulator
    avg_rec_7d = sum(d["recovery_score"] for d in history_7d) / max(1, len(history_7d)) if history_7d else 0
    _cons_poa = sleep_consistency if sleep_consistency is not None else 80
    pace_of_aging = round(max(0.68, min(1.32, 1.04 - (avg_rec_7d - 65) * 0.008 - (_cons_poa - 80) * 0.004 + (0.06 if (bp_sys or 0) > 135 else 0.0))), 2) if history_7d else 1.0
    healthspan_years_delta = round((pace_of_aging - 1.0) * 14.0, 1) if history_7d else 0.0

    targets = calculate_daily_targets(profile)
    consumed = {"calories": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0, "fiber": 0.0, "calcium": 0.0, "sodium": 0.0, "potassium": 0.0}
    meals, fq_scores, gi_counts = [], [], {"low": 0, "moderate": 0, "high": 0}
    latest_glucose_curve = _build_glucose_curve(lv[5] or 108, 42, 7.0, 12.0, "diabetes" in ailments)

    for m in meal_rows:
        fq = int(m[15] or 84)
        gi = m[16] or "low"
        fq_scores.append(fq)
        gi_counts[gi] = gi_counts.get(gi, 0) + 1
        gc = json.loads(m[17]) if m[17] else None
        if gc and len(meals) == 0:
            latest_glucose_curve = gc
        meals.append({
            "id": m[0], "meal_type": m[1], "slot_key": m[2],
            "dish_name_en": m[3], "dish_name_hi": m[4],
            "calories": m[5] or 0, "protein": m[6] or 0, "carbs": m[7] or 0, "fat": m[8] or 0,
            "fiber": m[9] or 0, "calcium": m[10] or 0, "sodium": m[11] or 0, "potassium": m[12] or 0,
            "health_notes_en": json.loads(m[13]) if m[13] else [],
            "health_notes_hi": json.loads(m[14]) if m[14] else [],
            "food_quality_score": fq, "glycemic_impact": gi,
            "glucose_curve": gc, "timestamp": m[18],
            "data_source": "demo_simulated" if is_demo_member else (m[19] if len(m) > 19 and m[19] else "manual"),
        })
        for k, idx in [("calories", 5), ("protein", 6), ("carbs", 7), ("fat", 8), ("fiber", 9), ("calcium", 10), ("sodium", 11), ("potassium", 12)]:
            consumed[k] += (m[idx] or 0)

    deficit = {k: round(targets[k] - consumed[k], 1) for k in ("calories", "protein", "carbs", "fat", "fiber", "calcium")}
    deficit["sodium_remaining"] = round(targets["sodium_max"] - consumed["sodium"], 1)
    avg_fq = round(sum(fq_scores) / len(fq_scores)) if fq_scores else 86
    overall_gi = "high" if gi_counts["high"] > 0 else ("moderate" if gi_counts["moderate"] > gi_counts["low"] else "low")
    recommendations = generate_meal_recommendations(deficit, profile)

    energy_bank = int(max(18, min(98, round(recovery_score * 0.86 - strain_score * 0.28 - stress_score * 0.14 + min(8, consumed["protein"] / 12.0) + min(6, water_glasses) + min(10, nap_minutes / 3.0)))))
    energy_curve = []
    cur_e = min(98, max(45, recovery_score + 4))
    for i, lbl in enumerate(["6a", "7a", "9a", "11a", "1p", "2p", "4p", "5p", "6p", "7p", "8p", "9p"]):
        if i in (4, 5) and nap_minutes >= 15:
            cur_e = min(96, cur_e + 7)
        elif i in (2, 7) and meals:
            cur_e = min(96, cur_e + 3)
        else:
            cur_e = max(22, cur_e - (2.6 + strain_score * 0.05 + stress_score * 0.03))
        energy_curve.append({"label": lbl, "value": int(round(cur_e))})
    energy_curve[-1]["value"] = energy_bank

    if today_m:
        cur.execute("""
            UPDATE member_daily_metrics
            SET sleep_score = ?, recovery_score = ?, strain_score = ?, stress_score = ?, energy_bank = ?, resting_hr = ?, hrv_ms = ?
            WHERE member_id = ? AND log_date = ?
        """, (sleep_score, recovery_score, strain_score, stress_score, energy_bank, rhr, hrv, member_id, today_str))
        conn.commit()
    if history_7d and history_7d[-1]["date"] == today_str:
        history_7d[-1].update({"sleep_score": sleep_score, "recovery_score": recovery_score, "strain_score": strain_score, "stress_score": stress_score, "energy_bank": energy_bank})

    assigned_ex_ids = assigned_fitness_plan["exercise_ids"] if assigned_fitness_plan else []
    base_ranked = rank_exercises(ailments, recovery_zone, assigned_ex_ids, age=profile.get("age", 60))
    # Lead ranked_ex with assigned_fitness_plan.exercises in exact caregiver order
    # (preserving inline sets/reps overrides & saved library items so timer/TTS/briefing always match!)
    ranked_ex = []
    seen_ranked = set()
    if assigned_fitness_plan and assigned_fitness_plan.get("exercises"):
        for ae in assigned_fitness_plan["exercises"]:
            aid = ae.get("id")
            if aid and aid not in seen_ranked:
                ranked_ex.append({
                    **ae,
                    "matched_ailments": ae.get("matched_ailments") or [],
                    "is_assigned": True,
                    "is_recommended": True,
                })
                seen_ranked.add(aid)
    for re_item in base_ranked:
        if re_item["id"] not in seen_ranked:
            ranked_ex.append(re_item)
            seen_ranked.add(re_item["id"])
    top_ex = ranked_ex[0]

    # Care Alerts & Persistent Urgent Alerts (configurable clinical thresholds)
    urgent_items = _evaluate_urgent_vitals(cur, member_id, bp_sys, bp_dia, lv[5], lv[6], spo2) if has_vitals or is_demo_member else []
    alerts_en, alerts_hi = [], []
    for u in urgent_items:
        alerts_en.append(u["message_en"])
        alerts_hi.append(u["message_hi"])
    if bp_sys is not None and bp_dia is not None and (bp_sys >= 135 or bp_dia >= 86) and not any(u["code"] == "bp_urgent" for u in urgent_items):
        alerts_en.append(f"Elevated BP ({bp_sys}/{bp_dia}) — monitor and consult doctor if persistent")
        alerts_hi.append(f"बढ़ा हुआ बीपी ({bp_sys}/{bp_dia}) — निगरानी रखें व बढ़ने पर डॉक्टर से मिलें")
    if lv[5] is not None and lv[5] >= 126 and not any(u["code"].startswith("sugar_") for u in urgent_items):
        alerts_en.append(f"Elevated fasting sugar ({lv[5]} mg/dL)")
        alerts_hi.append(f"बढ़ी हुई फास्टिंग शुगर ({lv[5]} mg/dL)")
    if has_metrics_today and water_glasses < 4:
        alerts_en.append(f"Low hydration ({water_glasses}/{water_goal} glasses)")
        alerts_hi.append(f"कम पानी सेवन ({water_glasses}/{water_goal} गिलास)")
    if (has_metrics_today or is_demo_member) and not habits.get("medicines_on_time"):
        alerts_en.append("Medicines not confirmed yet today")
        alerts_hi.append("आज की दवाई की पुष्टि अभी बाकी है")

    cur.execute("""
        SELECT id, severity, code, message_en, message_hi, metric_value, status, created_at
        FROM care_alerts WHERE member_id = ? AND status = 'open' ORDER BY id DESC LIMIT 10
    """, (member_id,))
    open_care_alerts = [
        {"id": r[0], "severity": r[1], "code": r[2], "message_en": r[3], "message_hi": r[4], "metric_value": r[5], "status": r[6], "created_at": r[7]}
        for r in cur.fetchall()
    ]
    thresholds = _get_thresholds(cur, member_id)
    sharing_prefs = _get_sharing_prefs(cur, member_id)

    has_urgent_open = bool(urgent_items) or any(a.get("severity") == "urgent" for a in open_care_alerts)
    if has_urgent_open:
        recovery_zone = "red"
        recovery_score = min(recovery_score, 32) if recovery_score else 0

    # Morning Briefing (strictly honest when no real readings exist yet)
    p_rem = max(0, round(deficit["protein"], 1))
    ca_rem = max(0, round(deficit["calcium"]))
    fbs = lv[5]
    if has_urgent_open:
        hl_en = "Urgent reading detected — please contact your doctor or call 112"
        hl_hi = "अत्यावश्यक मानक मिला — कृपया तुरंत डॉक्टर से संपर्क करें या 112 पर कॉल करें"
        summary_en = (urgent_items[0]["message_en"] if urgent_items else (open_care_alerts[0]["message_en"] if open_care_alerts else "An urgent alert is currently open.")) + " Rest and seek medical care right away."
        summary_hi = (urgent_items[0]["message_hi"] if urgent_items else (open_care_alerts[0]["message_hi"] if open_care_alerts else "एक अत्यावश्यक अलर्ट खुला है।")) + " कृपया तुरंत आराम करें व चिकित्सा सहायता लें।"
    elif not has_metrics_today and not has_vitals and not is_demo_member:
        hl_en = "Welcome — log your first meal or reading to start"
        hl_hi = "स्वागत है — शुरुआत करने हेतु आज का भोजन या मानक दर्ज करें"
        summary_en = "No health readings logged yet. All data entered here is manual unless connected."
        summary_hi = "अभी कोई स्वास्थ्य मानक दर्ज नहीं है। यहां दर्ज सभी आंकड़े मैनुअल हैं।"
    elif recovery_zone == "green":
        hl_en, hl_hi = f"Strong {recovery_score}% Recovery — Ready for Today's Plan", f"उत्तम {recovery_score}% रिकवरी — आज की दिनचर्या हेतु तैयार"
        summary_en = f"Energy Bank is {energy_bank}%, sleep was {sleep_hours}h ({sleep_bank_hours:+.1f}h 7-day bank), fasting sugar {fbs if fbs is not None else '—'} mg/dL, BP {f'{bp_sys}/{bp_dia}' if bp_sys is not None else '—'}."
        summary_hi = f"एनर्जी बैंक {energy_bank}%, नींद {sleep_hours} घंटे ({sleep_bank_hours:+.1f} घंटे बैंक), शुगर {fbs if fbs is not None else '—'} mg/dL और बीपी {f'{bp_sys}/{bp_dia}' if bp_sys is not None else '—'} है।"
    elif recovery_zone in ("yellow", "unknown"):
        hl_en, hl_hi = f"Steady {recovery_score}% Recovery — Pace Gently Today", f"संतुलित {recovery_score}% रिकवरी — आज सहज गति से चलें"
        summary_en = f"Energy Bank is {energy_bank}%, sleep was {sleep_hours}h ({sleep_bank_hours:+.1f}h 7-day bank), fasting sugar {fbs if fbs is not None else '—'} mg/dL, BP {f'{bp_sys}/{bp_dia}' if bp_sys is not None else '—'}."
        summary_hi = f"एनर्जी बैंक {energy_bank}%, नींद {sleep_hours} घंटे ({sleep_bank_hours:+.1f} घंटे बैंक), शुगर {fbs if fbs is not None else '—'} mg/dL और बीपी {f'{bp_sys}/{bp_dia}' if bp_sys is not None else '—'} है।"
    else:
        hl_en, hl_hi = f"Low {recovery_score}% Recovery — Focus on Rest & Breathing", f"कम {recovery_score}% रिकवरी — आज विश्राम व प्राणायाम करें"
        summary_en = f"Energy Bank is {energy_bank}%, sleep was {sleep_hours}h ({sleep_bank_hours:+.1f}h 7-day bank), fasting sugar {fbs if fbs is not None else '—'} mg/dL, BP {f'{bp_sys}/{bp_dia}' if bp_sys is not None else '—'}."
        summary_hi = f"एनर्जी बैंक {energy_bank}%, नींद {sleep_hours} घंटे ({sleep_bank_hours:+.1f} घंटे बैंक), शुगर {fbs if fbs is not None else '—'} mg/dL और बीपी {f'{bp_sys}/{bp_dia}' if bp_sys is not None else '—'} है।"

    briefing_en = {
        "headline": hl_en,
        "summary": summary_en,
        "actions": [
            f"Complete {p_rem}g protein and {ca_rem}mg calcium with {recommendations[0]['title_en']}.",
            f"Today's movement: {top_ex['name_en']} ({top_ex['duration_en']}).",
            f"Drink {max(0, water_goal - water_glasses)} more glasses of water today.",
        ],
    }
    briefing_hi = {
        "headline": hl_hi,
        "summary": summary_hi,
        "actions": [
            f"शेष {p_rem} ग्राम प्रोटीन व {ca_rem} मि.ग्रा. कैल्शियम के लिए {recommendations[0]['title_hi']} लें।",
            f"आज का व्यायाम: {top_ex['name_hi']} ({top_ex['duration_hi']})।",
            f"आज {max(0, water_goal - water_glasses)} गिलास पानी और पिएं।",
        ],
    }

    with AI_LOCK:
        cached_ai = AI_CACHE.get(member_id)
    if cached_ai:
        if cached_ai.get("briefing_en"):
            briefing_en["headline"] = cached_ai["briefing_en"].get("headline", briefing_en["headline"])
            briefing_en["summary"] = cached_ai["briefing_en"].get("summary", briefing_en["summary"])
        if cached_ai.get("briefing_hi"):
            briefing_hi["headline"] = cached_ai["briefing_hi"].get("headline", briefing_hi["headline"])
            briefing_hi["summary"] = cached_ai["briefing_hi"].get("summary", briefing_hi["summary"])
    ai_mode = (cached_ai and cached_ai.get("ai_mode")) or ("gemini_live" if _has_any_gemini_key(profile) else "clinical_engine")
    last_reg_run = (cached_ai and cached_ai.get("last_run_at")) or _now_ts()

    timeline = []
    for m in meals:
        timeline.append({"kind": "meal", "id": m["id"], "time": (m["timestamp"] or "")[11:16] or "12:00", "title_en": m["dish_name_en"], "title_hi": m["dish_name_hi"], "meta_en": f"{round(m['calories'])} kcal • {round(m['protein'],1)}g P • Quality {m['food_quality_score']}", "meta_hi": f"{round(m['calories'])} कैलोरी • {round(m['protein'],1)} ग्राम प्रोटीन • गुणवत्ता {m['food_quality_score']}"})
    for w in workouts:
        timeline.append({"kind": "workout", "id": w["id"], "time": (w["timestamp"] or "")[11:16] or "08:00", "title_en": w["name_en"], "title_hi": w["name_hi"], "meta_en": f"+{w['strain_added']} Strain • {round(w['calories_burned'])} kcal", "meta_hi": f"+{w['strain_added']} स्ट्रेन • {round(w['calories_burned'])} कैलोरी"})
    if (has_vitals or is_demo_member) and lv and lv[1] == today_str and bp_sys is not None:
        src_lbl = "Demo simulated" if latest_vitals_source == "demo_simulated" else "Manual entry"
        src_lbl_hi = "डेमो डेटा" if latest_vitals_source == "demo_simulated" else "मैनुअल प्रविष्टि"
        timeline.append({"kind": "vitals", "id": lv[0], "time": (lv[2] or "")[11:16] or "08:15", "title_en": f"Vitals ({src_lbl})", "title_hi": f"स्वास्थ्य मानक ({src_lbl_hi})", "meta_en": f"BP {bp_sys}/{bp_dia} • Sugar {fbs if fbs is not None else '—'} • RHR {rhr or '—'} bpm", "meta_hi": f"बीपी {bp_sys}/{bp_dia} • शुगर {fbs if fbs is not None else '—'} • हृदय गति {rhr or '—'}"})
    timeline.sort(key=lambda x: x["time"], reverse=True)

    _active_devs = [d for d in (wearable_status.get("devices") or []) if d.get("status") == "connected"]
    _active_dev = _active_devs[0] if _active_devs else None
    wearable_summary = {
        "connected": bool(wearable_status.get("connected")),
        "platform": _active_dev["platform"] if _active_dev else wearable_platform,
        "device_name": _active_dev["device_name"] if _active_dev else "",
        "connected_apps": wearable_status.get("connected_apps") or [],
        "last_sync_at": _active_dev.get("last_sync_at") if _active_dev else None,
        "steps_today": steps,
        "active_kcal_today": round(active_kcal),
        "synced_workouts_today": sum(1 for w in workouts if str(w.get("exercise_id") or "").startswith("watch_")),
    }

    return {
        "today": today_str,
        "has_metrics_today": has_metrics_today,
        "has_vitals": has_vitals or is_demo_member,
        "is_demo": is_demo_member,
        "data_source": _src_tag,
        "wearable_summary": wearable_summary,
        "disclaimer_en": DISCLAIMER_EN,
        "disclaimer_hi": DISCLAIMER_HI,
        "profile": profile,
        "systems": {
            "strain": {"score": strain_score, "strain_21": strain_21, "target_min": target_strain[0], "target_max": target_strain[1], "target_min_21": target_min_21, "target_max_21": target_max_21, "cardio_load": round(base_ambient + cardio_strain + step_strain + kcal_strain, 1), "muscular_load": round(muscular_strain, 1), "steps": steps, "active_kcal": round(active_kcal), "workouts_count": len(workouts), "source": wearable_platform or _src_tag, "data_source": _src_tag},
            "recovery": {"score": recovery_score, "zone": recovery_zone, "resting_hr": rhr, "rhr_baseline": rhr_baseline, "rhr_delta_bpm": rhr_delta_bpm, "hrv_ms": hrv, "hrv_baseline": hrv_baseline, "hrv_delta_ms": hrv_delta_ms, "data_source": latest_vitals_source},
            "sleep": {"score": sleep_score if (has_metrics_today or is_demo_member) else 0, "hours": sleep_hours, "quality": sleep_quality, "goal_hours": sleep_goal, "sleep_need_hours": sleep_need_hours, "sleep_efficiency": sleep_efficiency, "stages_tracked": stages_tracked, "sleep_consistency": sleep_consistency, "sleep_bank_hours": sleep_bank_hours, "nap_minutes": nap_minutes, "deep_min": deep_min, "rem_min": rem_min, "core_min": core_min, "awake_min": awake_min, "recommended_bedtime": peak_bedtime, "peak_bedtime": peak_bedtime, "perform_bedtime": perform_bedtime, "get_by_bedtime": get_by_bedtime, "data_source": _src_tag},
            "energy_bank": {"score": energy_bank if (has_metrics_today or is_demo_member) else 0, "curve": energy_curve if (has_metrics_today or is_demo_member) else [], "recharged_by_nap": nap_minutes >= 15, "data_source": _src_tag},
            "stress": {"score": stress_score, "stress_3": stress_3, "zone": "low" if stress_score < 35 else ("moderate" if stress_score < 65 else "elevated"), "curve": stress_curve, "source": stress_source, "hr_samples_count": len(hr_samples), "data_source": stress_source},
            "nutrition_score": {"food_quality": avg_fq, "glycemic_impact": overall_gi, "meals_count": len(meals), "water_glasses": water_glasses, "water_goal": water_goal, "glucose_curve": latest_glucose_curve, "data_source": _src_tag},
            "health_monitor": {"in_range_count": in_range_count, "total_vitals_count": len(hm_vitals), "skin_temp_delta_c": skin_temp_delta_c, "vitals": hm_vitals, "data_source": latest_vitals_source},
            "vitality": {"pace_of_aging": pace_of_aging, "healthspan_years_delta": healthspan_years_delta, "data_source": _src_tag},
        },
        "regulator_meta": {"ai_mode": ai_mode, "background_active": REGULATOR_ACTIVE, "last_run_at": last_reg_run, "battery_pct": 94 if is_demo_member else None, "is_demo": is_demo_member},
        "assigned_meal_plan": assigned_meal_plan,
        "assigned_fitness_plan": assigned_fitness_plan,
        "alerts_en": alerts_en,
        "alerts_hi": alerts_hi,
        "care_alerts": open_care_alerts,
        "urgent_alerts": urgent_items,
        "alert_thresholds": thresholds,
        "sharing_prefs": sharing_prefs,
        "briefing_en": briefing_en,
        "briefing_hi": briefing_hi,
        "targets": targets,
        "consumed": {k: round(v, 1) for k, v in consumed.items()},
        "deficit": deficit,
        "meals": meals,
        "workouts": workouts,
        "recommendations": recommendations,
        "exercises": ranked_ex,
        "journal": {"habits": habits, "habit_catalog": HABIT_CATALOG, "mood": mood, "joint_pain_level": joint_pain, "notes": j_notes, "recent_notes": recent_notes, "correlations": compute_habit_correlations(cur, member_id)},
        "vitals": {
            "latest": {"id": lv[0], "date": lv[1], "timestamp": lv[2], "bp_systolic": bp_sys, "bp_diastolic": bp_dia, "blood_sugar_fasting": lv[5], "blood_sugar_pp": lv[6], "resting_hr": rhr or None, "hrv_ms": hrv or None, "resp_rate": resp_rate or None, "spo2": spo2 or None, "weight_kg": lv[11], "data_source": latest_vitals_source},
            "history": [{"date": v[1], "bp_systolic": v[3], "bp_diastolic": v[4], "blood_sugar_fasting": v[5], "blood_sugar_pp": v[6], "resting_hr": v[7], "hrv_ms": v[8], "spo2": v[10], "weight_kg": v[11], "data_source": "demo_simulated" if is_demo_member else (v[12] or "manual")} for v in reversed(vrows)],
        },
        "history_7d": history_7d,
        "timeline": timeline,
    }


def generate_coach_reply(question, lang, state, profile):
    q = (question or "").strip()
    disclaimer = DISCLAIMER_HI if lang == "hi" else DISCLAIMER_EN

    # 1. Self-harm / crisis check FIRST (routes to India national Tele-MANAS 14416, 24/7)
    if SELF_HARM_RE.search(q):
        if lang == "hi":
            return {
                "reply": (
                    f"आप अकेले नहीं हैं और मदद अभी उपलब्ध है। कृपया तुरंत भारत की राष्ट्रीय टेली-मानस हेल्पलाइन "
                    f"{TELE_MANAS_NUMBER} (या {TELE_MANAS_TOLLFREE}, 24x7 निःशुल्क) पर बात करें और अपने परिवार या भरोसेमंद व्यक्ति को सूचना दें। "
                    f"यदि तुरंत शारीरिक खतरा हो तो 112 पर कॉल करें। ({disclaimer})"
                ),
                "source": "crisis_support",
                "is_emergency": True,
                "helpline_number": TELE_MANAS_NUMBER,
                "emergency_number": "112",
                "disclaimer": disclaimer,
            }
        return {
            "reply": (
                f"You are not alone, and free confidential support is available right now. Please call India's national "
                f"Tele-MANAS helpline at {TELE_MANAS_NUMBER} (or {TELE_MANAS_TOLLFREE}, 24/7) and let a trusted family member know. "
                f"If you are in immediate physical danger, call 112. ({disclaimer})"
            ),
            "source": "crisis_support",
            "is_emergency": True,
            "helpline_number": TELE_MANAS_NUMBER,
            "emergency_number": "112",
            "disclaimer": disclaimer,
        }

    # 2. Symptom red-flag emergency check (always returns 112 guidance)
    if SYMPTOM_RED_FLAG_RE.search(q):
        if lang == "hi":
            return {
                "reply": f"यह गंभीर लक्षण हो सकते हैं। कृपया तुरंत आपातकालीन सेवा 112 पर फ़ोन करें या नज़दीकी अस्पताल जाएं और अपने परिवार को सूचना दें। किसी भी AI सलाह का इंतज़ार न करें। ({disclaimer})",
                "source": "emergency_guidance",
                "is_emergency": True,
                "emergency_number": "112",
                "disclaimer": disclaimer,
            }
        return {
            "reply": f"These symptoms may need urgent medical care. Please call emergency services (112 in India) or go to the nearest hospital right away, and notify your family. Do not wait for AI advice. ({disclaimer})",
            "source": "emergency_guidance",
            "is_emergency": True,
            "emergency_number": "112",
            "disclaimer": disclaimer,
        }

    # 2. Hard medical safety guardrail: never change meds, give doses, or diagnose
    if MEDICAL_GUARDRAIL_RE.search(q):
        if lang == "hi":
            return {"reply": f"मैं दवाइयों, उनकी खुराक बदलने या बीमारी के निदान पर सलाह नहीं दे सकता। कृपया अपनी दवा या लक्षणों के लिए तुरंत अपने डॉक्टर से बात करें। ({disclaimer})", "source": "safety_refusal", "disclaimer": disclaimer}
        return {"reply": f"I cannot give advice on changing medications, doses, or diagnosing conditions. Please speak with your doctor directly about your medicines or symptoms. ({disclaimer})", "source": "safety_refusal", "disclaimer": disclaimer}

    gemini_key = _get_gemini_key()
    sys_s = state["systems"]
    rec, slp, eb = sys_s["recovery"]["score"], sys_s["sleep"]["hours"], sys_s["energy_bank"]["score"]
    deficit = state["deficit"]
    top_rec = state["recommendations"][0]
    lv = state["vitals"]["latest"]

    if gemini_key and q:
        try:
            lang_name = "Hindi (Devanagari script only)" if lang == "hi" else "English only"
            prompt = (
                f"You are AarogyaMitr AI Wellness Assistant for an adult ({profile['age']}yo, {profile['ailments']}). "
                "STRICT SAFETY RULES: NEVER diagnose conditions, NEVER prescribe or change medications or doses (insulin, metformin, BP tablets, etc.). Remind the user this is general wellness guidance and to check with their doctor. "
                f"Sleep {slp}h, BP {lv.get('bp_systolic')}/{lv.get('bp_diastolic')}, "
                f"Sugar {lv.get('blood_sugar_fasting')}, remaining protein {deficit['protein']}g, calcium {deficit['calcium']}mg. "
                f"Answer concisely in 2-3 caring sentences strictly in {lang_name}: {q}"
            )
            ans, _ = _call_gemini_generate([{"text": prompt}], prefer_lite=False, timeout=10)
            ans = _apply_medical_safety_text(ans, lang)
            return {"reply": f"{ans} ({disclaimer})", "source": "gemini", "disclaimer": disclaimer}
        except Exception:
            pass

    ql = q.lower()
    if any(k in ql for k in ["eat", "food", "dinner", "meal", "protein", "calcium", "खा", "भोजन", "प्रोटीन"]):
        if lang == "hi":
            return {"reply": f"आज {max(0, round(deficit['protein'], 1))} ग्राम प्रोटीन और {max(0, round(deficit['calcium']))} मि.ग्रा. कैल्शियम शेष है। एक अच्छा विकल्प '{top_rec['title_hi']}' हो सकता है। ({disclaimer})", "source": "engine", "disclaimer": disclaimer}
        return {"reply": f"You still have about {max(0, round(deficit['protein'], 1))}g protein and {max(0, round(deficit['calcium']))}mg calcium remaining today. Consider {top_rec['title_en']}. ({disclaimer})", "source": "engine", "disclaimer": disclaimer}
    if any(k in ql for k in ["exercise", "walk", "yoga", "knee", "pain", "व्यायाम", "सैर", "घुटने"]):
        ex = state["exercises"][0]
        if lang == "hi":
            return {"reply": f"आज हल्के अभ्यास के रूप में '{ex['name_hi']}' ({ex['duration_hi']}) एक सौम्य विकल्प है। दर्द बढ़े तो तुरंत रुक जाएं। ({disclaimer})", "source": "engine", "disclaimer": disclaimer}
        return {"reply": f"For gentle movement today, {ex['name_en']} ({ex['duration_en']}) is a supportive option. Stop if you feel pain. ({disclaimer})", "source": "engine", "disclaimer": disclaimer}
    if lang == "hi":
        return {"reply": f"आज पर्याप्त पानी पिएं, समय पर भोजन करें और '{top_rec['title_hi']}' जैसा संतुलित विकल्प शामिल करें। ({disclaimer})", "source": "engine", "disclaimer": disclaimer}
    return {"reply": f"Stay hydrated today, keep regular meal times, and consider a balanced option like {top_rec['title_en']}. ({disclaimer})", "source": "engine", "disclaimer": disclaimer}


# ==============================================================================
# HTTP REQUEST HANDLER
# ==============================================================================

class AarogyaRequestHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".json": "application/json; charset=utf-8",
        ".webmanifest": "application/manifest+json; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PUBLIC_DIR, **kwargs)

    def _client_ip(self):
        fwd = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if fwd:
            return fwd
        return self.client_address[0] if self.client_address else "unknown"

    def end_headers(self):
        clean_path = self.path.split("?")[0]
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "geolocation=(), payment=()")
        if (self.headers.get("X-Forwarded-Proto") or "").lower() == "https":
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; "
            "font-src 'self' data: https://fonts.gstatic.com; frame-ancestors 'none'",
        )
        if clean_path == "/sw.js":
            self.send_header("Service-Worker-Allowed", "/")
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _resolve_member_id(self, conn, user, qs_member_id=None, body_member_id=None):
        if not user:
            return None
        candidate = body_member_id if body_member_id not in (None, "") else qs_member_id
        if candidate not in (None, ""):
            if isinstance(candidate, (dict, list)):
                return -1
            try:
                return int(candidate)
            except (ValueError, TypeError):
                return -1
        if _canonical_role(user.get("role")) == "parent" and user.get("linked_member_id"):
            return user["linked_member_id"]
        if user.get("linked_member_id"):
            return user["linked_member_id"]
        cur = conn.cursor()
        cur.execute("SELECT id FROM family_members WHERE family_id = ? ORDER BY id ASC LIMIT 1", (user["family_id"],))
        row = cur.fetchone()
        return row[0] if row else None

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        path = url.path
        qs = urllib.parse.parse_qs(url.query)
        q_mid = qs.get("member_id", [None])[0]

        if path == "/health":
            saved_cnt = 0
            try:
                _hc = sqlite3.connect(DB_PATH)
                saved_cnt = int(_hc.execute("SELECT COUNT(*) FROM saved_exercises").fetchone()[0] or 0)
                _hc.close()
            except Exception:
                pass
            self._send_json({
                "status": "ok",
                "version": "4.2.1-accurate-exercise-visuals",
                "background_regulator": REGULATOR_ACTIVE,
                "ai_mode": "gemini_live" if _has_any_gemini_key() else "clinical_engine",
                "gemini_model": _get_gemini_model(),
                "gemini_lite_model": _get_gemini_lite_model(),
                "demo_enabled": os.environ.get("DISABLE_DEMO_MODE") != "1",
                "wearables_api": True,
                "exercises_count": len(EXERCISES_DATABASE),
                "saved_exercises_count": saved_cnt,
            })
            return

        if path.startswith("/api/exercise-image/"):
            fname = path.split("/api/exercise-image/", 1)[1]
            if not re.match(r"^[a-z0-9_-]{2,80}\.(?:jpg|jpeg|png|webp|svg)$", fname):
                self._send_json({"error": "Invalid image name"}, 400)
                return
            gen_dir = _generated_exercises_dir()
            img_path = os.path.join(gen_dir, fname)
            slug_part, ext = fname.rsplit(".", 1)
            # If a raster upgrade (.jpg/.png/.webp) exists for this slug, prefer serving it directly
            if ext == "svg":
                for r_ext in ("jpg", "png", "webp"):
                    r_path = os.path.join(gen_dir, f"{slug_part}.{r_ext}")
                    if os.path.isfile(r_path) and os.path.getsize(r_path) > 500:
                        img_path = r_path
                        ext = r_ext
                        break
            if not os.path.isfile(img_path):
                self._send_json({"error": "Image not found"}, 404)
                return
            if ext == "svg":
                ctype = "image/svg+xml; charset=utf-8"
                with open(img_path, "rb") as f:
                    body = f.read()
                # Transparently upgrade stale v1 SVGs on disk using metadata from saved_exercises
                if exercise_media.SVG_VERSION_MARKER.encode("ascii") not in body[:512]:
                    ex_name = slug_part.replace("_", " ")
                    ex_muscles = ""
                    ex_wtype = "recovery"
                    ex_posture = "standing"
                    try:
                        _sc = sqlite3.connect(DB_PATH)
                        _sr = _sc.execute(
                            "SELECT name_en, target_muscles_en, workout_type, posture FROM saved_exercises WHERE slug = ? LIMIT 1",
                            (slug_part,),
                        ).fetchone()
                        _sc.close()
                        if _sr:
                            ex_name = _sr[0] or ex_name
                            ex_muscles = _sr[1] or ""
                            ex_wtype = _sr[2] or "recovery"
                            ex_posture = _sr[3] or "standing"
                    except Exception:
                        pass
                    svg_txt = exercise_media.render_bevel_svg(ex_name, ex_muscles, ex_wtype, ex_posture)
                    body = svg_txt.encode("utf-8")
                    tmp_path = f"{img_path}.tmp.{os.getpid()}.{threading.get_ident()}"
                    try:
                        with open(tmp_path, "wb") as tf:
                            tf.write(body)
                        os.replace(tmp_path, img_path)
                    except Exception:
                        try:
                            if os.path.exists(tmp_path):
                                os.remove(tmp_path)
                        except Exception:
                            pass
                cache_hdr = "public, max-age=300, must-revalidate"
            else:
                ctype = "image/png" if ext == "png" else ("image/webp" if ext == "webp" else "image/jpeg")
                with open(img_path, "rb") as f:
                    body = f.read()
                cache_hdr = "public, max-age=604800"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache_hdr)
            if ext == "svg":
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/robots.txt":
            body = b"User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /api/\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/sitemap.xml":
            host = self.headers.get("Host") or "web-production-cba1251b.up.railway.app"
            base = f"https://{host}"
            urls = ["/", "/site", "/app", "/privacy", "/terms", "/refunds", "/grievance"]
            xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{base}{u}</loc></url>" for u in urls) + "</urlset>"
            body = xml.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path in ("/privacy", "/terms", "/refunds", "/grievance"):
            self.path = f"{path}.html"
            super().do_GET()
            return

        if path == "/site":
            self.path = "/site.html"
            super().do_GET()
            return

        if path == "/admin":
            self.path = "/admin.html"
            super().do_GET()
            return

        if path.startswith("/api/share/"):
            conn_pe = sqlite3.connect(DB_PATH)
            handled = phase_e.handle_public_post(self, conn_pe, path, data)
            conn_pe.close()
            if handled:
                return

        if path == "/api/whatsapp/webhook":
            phase_d.handle_public_webhook_get(self, qs)
            return

        if path == "/partner":
            self.path = "/partner.html"
            super().do_GET()
            return

        if path.startswith("/p/"):
            conn_pf = sqlite3.connect(DB_PATH)
            handled = phase_f.handle_public_get(self, conn_pf, path, qs, _is_flag_enabled)
            conn_pf.close()
            if handled:
                return

        if path == "/care-partner":
            self.path = "/care_partner.html"
            super().do_GET()
            return

        if path.startswith("/share/") or path.startswith("/api/records/signed/"):
            conn_pe = sqlite3.connect(DB_PATH)
            handled = phase_e.handle_public_get(self, conn_pe, path, qs)
            conn_pe.close()
            if handled:
                return

        if path.startswith("/checkout/hosted/"):
            conn_tmp = sqlite3.connect(DB_PATH)
            handled = phase_b.handle_public_get(self, conn_tmp, path)
            conn_tmp.close()
            if handled:
                return

        if path in ("/app", "/login"):
            self.path = "/index.html"
            super().do_GET()
            return

        if path == "/":
            ff_list = qs.get("ff", [])
            use_site_v2 = "site_v2" in ff_list
            if not use_site_v2:
                try:
                    c_tmp = sqlite3.connect(DB_PATH)
                    use_site_v2 = _is_flag_enabled(c_tmp, "site_v2", False)
                    c_tmp.close()
                except Exception:
                    use_site_v2 = False
            self.path = "/site.html" if use_site_v2 else "/index.html"
            super().do_GET()
            return

        if path == "/api/public/config":
            c_tmp = sqlite3.connect(DB_PATH)
            flags_list = _get_all_flags(c_tmp)
            plans_list = _get_all_plans(c_tmp)
            c_tmp.close()
            self._send_json({
                "brand": BUSINESS_CONFIG.get("brand", {}),
                "currencies": BUSINESS_CONFIG.get("currencies", {}),
                "country_to_currency": BUSINESS_CONFIG.get("country_to_currency", {}),
                "plans": plans_list,
                "feature_flags": {f["key"]: f["enabled"] for f in flags_list},
                "legal_stubs": BUSINESS_CONFIG.get("legal_stubs", {}),
                "demo_enabled": os.environ.get("DISABLE_DEMO_MODE") != "1",
                "disclaimer_en": DISCLAIMER_EN,
                "disclaimer_hi": DISCLAIMER_HI,
            })
            return

        if path == "/api/presets":
            self._send_json(INDIAN_FOOD_PRESETS)
            return

        if path == "/api/packaged-foods":
            self._send_json(PACKAGED_INDIAN_FOODS)
            return

        if path == "/api/plan-templates":
            _pt_conn = sqlite3.connect(DB_PATH)
            _pt_user = _get_session_user(_pt_conn, self.headers)
            if _pt_user and _pt_user.get("family_id") is not None:
                _all_ex = _get_all_library_exercises(_pt_conn, _pt_user.get("family_id"))
            else:
                _all_ex = list(EXERCISES_DATABASE)
            _pt_conn.close()
            self._send_json({"meal_plans": MEAL_PLAN_TEMPLATES, "fitness_plans": FITNESS_PLAN_TEMPLATES, "exercises": _all_ex, "food_presets": INDIAN_FOOD_PRESETS, "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI})
            return

        # -------- AUTHENTICATED GET ROUTES --------
        if path.startswith("/api/"):
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            if not user:
                conn.close()
                self._send_json({"error": "Authentication required"}, 401)
                return

            if path == "/api/auth/me":
                members = []
                if user.get("approval_status") == "approved":
                    cur = conn.cursor()
                    if user.get("role") == "parent":
                        cur.execute("SELECT id, name, relation_en, relation_hi, age, sex, COALESCE(is_demo, 0) FROM family_members WHERE id = ? AND family_id = ?", (user.get("linked_member_id"), user["family_id"]))
                    else:
                        cur.execute("SELECT id, name, relation_en, relation_hi, age, sex, COALESCE(is_demo, 0) FROM family_members WHERE family_id = ? ORDER BY id ASC", (user["family_id"],))
                    members = [{"id": r[0], "name": r[1], "relation_en": r[2], "relation_hi": r[3], "age": r[4], "sex": r[5], "is_demo": bool(r[6])} for r in cur.fetchall()]
                conn.close()
                safe_user = {k: v for k, v in user.items() if k != "invite_code"}
                self._send_json({"user": safe_user, "members": members})
                return

            if user.get("approval_status") != "approved":
                conn.close()
                self._send_json({"error": "Awaiting caregiver approval", "approval_status": user.get("approval_status")}, 403)
                return

            if path == "/api/family/invites":
                if user.get("role") != "child":
                    conn.close()
                    self._send_json({"error": "Caregiver role required"}, 403)
                    return
                cur = conn.cursor()
                cur.execute("""
                    SELECT id, member_id, code, role, created_by_name, expires_at, used_at, status, created_at
                    FROM family_invites WHERE family_id = ? ORDER BY id DESC LIMIT 20
                """, (user["family_id"],))
                invites = [
                    {"id": r[0], "member_id": r[1], "code": _format_invite_code(r[2]), "role": r[3], "created_by_name": r[4], "expires_at": r[5], "used_at": r[6], "status": r[7], "created_at": r[8]}
                    for r in cur.fetchall()
                ]
                cur.execute("""
                    SELECT id, full_name, email, role, linked_member_id, approval_status, created_at
                    FROM users WHERE family_id = ? AND approval_status = 'pending_approval' ORDER BY id DESC
                """, (user["family_id"],))
                pending = [
                    {"id": r[0], "full_name": r[1], "email": r[2], "role": r[3], "linked_member_id": r[4], "approval_status": r[5], "created_at": r[6]}
                    for r in cur.fetchall()
                ]
                conn.close()
                self._send_json({"invites": invites, "pending_approvals": pending})
                return

            if path == "/api/family/overview":
                if _canonical_role(user.get("role")) == "partner_admin":
                    _write_audit(conn, user, "access_denied_partner_admin", "family_overview", user.get("family_id"))
                    conn.commit()
                    conn.close()
                    self._send_json({"error": "Partner admins cannot access family health data"}, 403)
                    return
                cur = conn.cursor()
                if user.get("role") == "parent":
                    mids = [user["linked_member_id"]] if user.get("linked_member_id") else []
                else:
                    cur.execute("SELECT id FROM family_members WHERE family_id = ? ORDER BY id ASC", (user["family_id"],))
                    mids = [r[0] for r in cur.fetchall()]
                cards = []
                for mid in mids:
                    st = compute_member_state(conn, mid)
                    if not st:
                        continue
                    if _canonical_role(user.get("role")) != "parent":
                        _log_data_access(conn, mid, user, "viewed daily summary")
                        st = _redact_state_for_caregiver(st, st.get("sharing_prefs", {}))
                    cards.append({
                        "id": mid,
                        "is_demo": st.get("is_demo", False),
                        "has_vitals": st.get("has_vitals", False),
                        "has_metrics_today": st.get("has_metrics_today", False),
                        "profile": st["profile"],
                        "systems": {k: st["systems"][k] for k in ("strain", "recovery", "sleep", "energy_bank", "stress", "nutrition_score", "health_monitor", "vitality")},
                        "regulator_meta": st["regulator_meta"],
                        "vitals": st["vitals"]["latest"],
                        "vitals_hidden": bool(st["vitals"].get("hidden")),
                        "assigned_meal_plan": st["assigned_meal_plan"],
                        "assigned_fitness_plan": st["assigned_fitness_plan"],
                        "alerts_en": st["alerts_en"],
                        "alerts_hi": st["alerts_hi"],
                        "care_alerts": st.get("care_alerts", []),
                        "alert_thresholds": st.get("alert_thresholds", {}),
                        "sharing_prefs": st.get("sharing_prefs", {}),
                        "consumed": st["consumed"],
                        "targets": st["targets"],
                    })
                pending_count = 0
                if user.get("role") == "child":
                    cur.execute("SELECT COUNT(*) FROM users WHERE family_id = ? AND approval_status = 'pending_approval'", (user["family_id"],))
                    pending_count = cur.fetchone()[0]
                conn.close()
                self._send_json({"family_name": user["family_name"], "pending_approvals_count": pending_count, "members": cards, "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI})
                return

            if path == "/api/dashboard":
                mid = self._resolve_member_id(conn, user, q_mid)
                if not mid:
                    conn.close()
                    self._send_json({"error": "No family member linked"}, 404)
                    return
                ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                state = compute_member_state(conn, mid)
                if _canonical_role(user.get("role")) != "parent":
                    _log_data_access(conn, mid, user, "opened detailed health view")
                    state = _redact_state_for_caregiver(state, state.get("sharing_prefs", {}))
                conn.close()
                self._send_json(state)
                return

            if path == "/api/exercises":
                mid = self._resolve_member_id(conn, user, q_mid)
                ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                state = compute_member_state(conn, mid)
                conn.close()
                self._send_json({"exercises": state["exercises"], "assigned_fitness_plan": state["assigned_fitness_plan"], "strain": state["systems"]["strain"]})
                return

            if path.startswith("/api/member/") and path.endswith("/thresholds"):
                try:
                    mid = int(path.split("/")[3])
                except Exception:
                    conn.close()
                    self._send_json({"error": "Invalid member ID"}, 400)
                    return
                ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                th = _get_thresholds(conn.cursor(), mid)
                conn.close()
                self._send_json(th)
                return

            if path == "/api/admin/overview":
                if not _is_platform_admin(user):
                    _write_audit(conn, user, "admin_access_denied", "admin", "overview")
                    conn.commit()
                    conn.close()
                    self._send_json({"error": "Platform admin access required"}, 403)
                    return
                cur = conn.cursor()
                pilot_rows = cur.execute("""
                    SELECT id, caregiver_name, email, country, parent_city, parent_language, main_concern,
                           has_smartphone, has_whatsapp, heard_about, partner_code, status, notes, created_at
                    FROM pilot_applications ORDER BY id DESC LIMIT 200
                """).fetchall()
                pilots = [{
                    "id": r[0], "caregiver_name": r[1], "email": r[2], "country": r[3],
                    "parent_city": r[4], "parent_language": r[5], "main_concern": r[6],
                    "has_smartphone": bool(r[7]), "has_whatsapp": bool(r[8]),
                    "heard_about": r[9], "partner_code": r[10], "status": r[11],
                    "notes": r[12] or "", "created_at": r[13],
                } for r in pilot_rows]
                audit_rows = cur.execute("""
                    SELECT id, actor_email, actor_role, action, target_type, target_id, reason, created_at
                    FROM audit_logs ORDER BY id DESC LIMIT 100
                """).fetchall()
                audits = [{
                    "id": r[0], "actor_email": r[1], "actor_role": r[2], "action": r[3],
                    "target_type": r[4], "target_id": r[5], "reason": r[6], "created_at": r[7],
                } for r in audit_rows]
                consent_rows = cur.execute("""
                    SELECT id, member_id, actor_name, consent_type, consent_version, granted, categories_json, created_at
                    FROM consent_logs ORDER BY id DESC LIMIT 50
                """).fetchall()
                consents = [{
                    "id": r[0], "member_id": r[1], "actor_name": r[2], "consent_type": r[3],
                    "consent_version": r[4], "granted": bool(r[5]),
                    "categories": json.loads(r[6]) if r[6] else {}, "created_at": r[7],
                } for r in consent_rows]
                ev_rows = cur.execute("SELECT event_name, COUNT(*) FROM event_logs GROUP BY event_name ORDER BY COUNT(*) DESC").fetchall()
                fam_rows = cur.execute("""
                    SELECT f.id, f.family_name, COALESCE(f.plan_key, 'free'), COALESCE(f.is_demo, 0),
                           COUNT(fm.id), f.created_at
                    FROM families f LEFT JOIN family_members fm ON fm.family_id = f.id
                    GROUP BY f.id ORDER BY f.id DESC LIMIT 100
                """).fetchall()
                families_meta = [{
                    "id": r[0], "family_name": r[1], "plan_key": r[2],
                    "is_demo": bool(r[3]), "member_count": int(r[4] or 0), "created_at": r[5],
                } for r in fam_rows]
                flags = _get_all_flags(conn)
                plans = _get_all_plans(conn)
                conn.close()
                self._send_json({
                    "pilot_applications": pilots,
                    "feature_flags": flags,
                    "plans": plans,
                    "audit_logs": audits,
                    "consent_logs": consents,
                    "event_counts": {r[0]: r[1] for r in ev_rows},
                    "families": families_meta,
                })
                return

            if path == "/api/admin/launch-readiness":
                if not _is_platform_admin(user):
                    conn.close()
                    self._send_json({"error": "Platform admin access required"}, 403)
                    return
                rep = _compute_launch_readiness(conn)
                conn.close()
                self._send_json(rep)
                return

            if path == "/api/admin/staff":
                if not _is_platform_admin(user):
                    conn.close()
                    self._send_json({"error": "Platform admin access required"}, 403)
                    return
                cur = conn.cursor()
                s_rows = cur.execute("""
                    SELECT id, full_name, email, role, COALESCE(is_demo, 0), created_at
                    FROM users WHERE role IN ('platform_admin', 'care_partner', 'clinical_reviewer', 'partner_admin')
                    ORDER BY is_demo ASC, id DESC
                """).fetchall()
                a_rows = cur.execute("""
                    SELECT ca.id, ca.family_id, f.family_name, ca.care_partner_user_id, u.full_name, ca.status
                    FROM care_assignments ca
                    JOIN families f ON f.id = ca.family_id
                    JOIN users u ON u.id = ca.care_partner_user_id
                    ORDER BY ca.id DESC
                """).fetchall()
                conn.close()
                self._send_json({
                    "staff": [{"id": r[0], "full_name": r[1], "email": r[2], "role": r[3], "is_demo": bool(r[4]), "created_at": r[5]} for r in s_rows],
                    "assignments": [{"id": r[0], "family_id": r[1], "family_name": r[2], "care_partner_user_id": r[3], "care_partner_name": r[4], "status": r[5]} for r in a_rows],
                })
                return

            if path == "/api/privacy/settings":
                mid = self._resolve_member_id(conn, user, q_mid)
                if not mid:
                    conn.close()
                    self._send_json({"error": "No member found"}, 404)
                    return
                ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                cur = conn.cursor()
                prefs = _get_sharing_prefs(cur, mid)
                cur.execute("SELECT id, full_name, email, role FROM users WHERE family_id = ? AND role = 'child' AND approval_status = 'approved'", (user["family_id"],))
                caregivers = [{"id": r[0], "full_name": r[1], "email": r[2], "role": r[3]} for r in cur.fetchall()]
                cur.execute("SELECT viewer_name, action, viewed_at FROM data_access_logs WHERE member_id = ? ORDER BY id DESC LIMIT 30", (mid,))
                access_logs = [{"viewer_name": r[0], "action": r[1], "viewed_at": r[2]} for r in cur.fetchall()]
                cur.execute("SELECT plan_type, plan_name, assigned_by_name, clinician_confirmed, confirmed_at FROM plan_assignment_logs WHERE member_id = ? ORDER BY id DESC LIMIT 20", (mid,))
                plan_logs = [{"plan_type": r[0], "plan_name": r[1], "assigned_by_name": r[2], "clinician_confirmed": bool(r[3]), "confirmed_at": r[4]} for r in cur.fetchall()]
                conn.close()
                self._send_json({"member_id": mid, "sharing_prefs": prefs, "caregivers": caregivers, "access_logs": access_logs, "plan_assignment_logs": plan_logs})
                return

            if path == "/api/export/health.csv":
                mid = self._resolve_member_id(conn, user, q_mid)
                if not mid:
                    conn.close()
                    self._send_json({"error": "No member found"}, 404)
                    return
                ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                cur = conn.cursor()
                prefs = _get_sharing_prefs(cur, mid)
                is_parent_self = (_canonical_role(user.get("role")) == "parent")
                allow_vitals = is_parent_self or bool(prefs.get("share_vitals", 1))
                allow_meals = is_parent_self or bool(prefs.get("share_meals", 1))
                allow_mood = is_parent_self or bool(prefs.get("share_mood", 1))
                _log_data_access(conn, mid, user, "Exported health CSV (Share with doctor)")

                def _csv_safe(v):
                    if v is None:
                        return ""
                    s = str(v)
                    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
                        return "'" + s
                    return s

                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow([
                    "date", "record_type", "source",
                    "bp_systolic", "bp_diastolic", "blood_sugar_fasting_mgdl", "blood_sugar_pp_mgdl",
                    "resting_hr", "hrv_ms", "resp_rate", "spo2_pct", "weight_kg",
                    "sleep_hours", "nap_minutes", "mood_1_5", "joint_pain_1_5",
                    "meal_type", "dish_name", "calories_kcal", "protein_g", "notes",
                ])
                if allow_vitals:
                    for r in cur.execute("""
                        SELECT log_date, data_source, bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp,
                               resting_hr, hrv_ms, resp_rate, spo2, weight_kg
                        FROM member_vitals_logs WHERE member_id = ? ORDER BY log_date DESC, id DESC LIMIT 365
                    """, (mid,)).fetchall():
                        w.writerow([
                            _csv_safe(r[0]), "vitals", _csv_safe(r[1] or "manual"),
                            _csv_safe(r[2]), _csv_safe(r[3]), _csv_safe(r[4]), _csv_safe(r[5]),
                            _csv_safe(r[6]), _csv_safe(r[7]), _csv_safe(r[8]), _csv_safe(r[9]), _csv_safe(r[10]),
                            "", "", "", "", "", "", "", "", "",
                        ])
                if allow_mood:
                    for r in cur.execute("""
                        SELECT m.log_date, m.sleep_hours, m.nap_minutes, j.mood, j.joint_pain_level, j.notes
                        FROM member_daily_metrics m
                        LEFT JOIN member_journal_entries j ON m.member_id = j.member_id AND m.log_date = j.log_date
                        WHERE m.member_id = ? ORDER BY m.log_date DESC LIMIT 365
                    """, (mid,)).fetchall():
                        w.writerow([
                            _csv_safe(r[0]), "daily_checkin", "manual",
                            "", "", "", "", "", "", "", "", "",
                            _csv_safe(r[1]), _csv_safe(r[2]), _csv_safe(r[3]), _csv_safe(r[4]),
                            "", "", "", "", _csv_safe(r[5]),
                        ])
                if allow_meals:
                    for r in cur.execute("""
                        SELECT log_date, meal_type, dish_name_en, calories, protein
                        FROM member_meal_logs WHERE member_id = ? ORDER BY log_date DESC, id DESC LIMIT 500
                    """, (mid,)).fetchall():
                        w.writerow([
                            _csv_safe(r[0]), "meal", "manual",
                            "", "", "", "", "", "", "", "", "",
                            "", "", "", "",
                            _csv_safe(r[1]), _csv_safe(r[2]), _csv_safe(r[3]), _csv_safe(r[4]), "",
                        ])
                conn.close()
                body = ("\ufeff" + buf.getvalue()).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="aarogyamitr-health-{mid}.csv"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/api/exercises/library":
                ex_list = _get_all_library_exercises(conn, user.get("family_id"))
                saved_only = [e for e in ex_list if e.get("is_saved_library")]
                conn.close()
                self._send_json({"exercises": ex_list, "saved_count": len(saved_only), "builtin_count": len(EXERCISES_DATABASE)})
                return

            if path == "/api/privacy/export":
                mid = self._resolve_member_id(conn, user, q_mid)
                if not mid:
                    conn.close()
                    self._send_json({"error": "No member found"}, 404)
                    return
                ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                cur = conn.cursor()
                state = compute_member_state(conn, mid)
                prefs = _get_sharing_prefs(cur, mid)
                cur.execute("SELECT viewer_name, action, viewed_at FROM data_access_logs WHERE member_id = ? ORDER BY id DESC LIMIT 100", (mid,))
                access_logs = [{"viewer_name": r[0], "action": r[1], "viewed_at": r[2]} for r in cur.fetchall()]
                cur.execute("SELECT plan_type, plan_name, assigned_by_name, clinician_confirmed, confirmed_at FROM plan_assignment_logs WHERE member_id = ? ORDER BY id DESC LIMIT 50", (mid,))
                plan_logs = [{"plan_type": r[0], "plan_name": r[1], "assigned_by_name": r[2], "clinician_confirmed": bool(r[3]), "confirmed_at": r[4]} for r in cur.fetchall()]
                meals_hist = [
                    {"id": r[0], "date": r[1], "meal_type": r[2], "dish_name_en": r[3], "dish_name_hi": r[4], "calories": r[5], "protein": r[6], "carbs": r[7], "fat": r[8], "fiber": r[9], "timestamp": r[10]}
                    for r in cur.execute("SELECT id, log_date, meal_type, dish_name_en, dish_name_hi, calories, protein, carbs, fat, fiber, timestamp FROM member_meal_logs WHERE member_id = ? ORDER BY id DESC LIMIT 500", (mid,)).fetchall()
                ]
                workouts_hist = [
                    {"id": r[0], "date": r[1], "exercise_id": r[2], "name_en": r[3], "workout_type": r[4], "duration_minutes": r[5], "calories_burned": r[6], "timestamp": r[7]}
                    for r in cur.execute("SELECT id, log_date, exercise_id, name_en, workout_type, duration_minutes, calories_burned, timestamp FROM member_workout_logs WHERE member_id = ? ORDER BY id DESC LIMIT 500", (mid,)).fetchall()
                ]
                daily_hist = [
                    {"date": r[0], "sleep_hours": r[1], "sleep_quality": r[2], "sleep_deep_min": r[3], "sleep_rem_min": r[4], "sleep_core_min": r[5], "sleep_awake_min": r[6], "water_glasses": r[7], "nap_minutes": r[8], "resting_hr": r[9], "hrv_ms": r[10], "spo2": r[11], "steps": r[12]}
                    for r in cur.execute("SELECT log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min, water_glasses, nap_minutes, resting_hr, hrv_ms, spo2, steps FROM member_daily_metrics WHERE member_id = ? ORDER BY log_date DESC LIMIT 365", (mid,)).fetchall()
                ]
                journal_hist = [
                    {"date": r[0], "mood": r[1], "joint_pain_level": r[2], "notes": r[3], "habits": json.loads(r[4]) if r[4] else {}}
                    for r in cur.execute("SELECT log_date, mood, joint_pain_level, notes, habits_json FROM member_journal_entries WHERE member_id = ? ORDER BY log_date DESC LIMIT 365", (mid,)).fetchall()
                ]
                try:
                    meds_hist = [
                        {"id": r[0], "name": r[1], "strength": r[2], "dose_text": r[3], "schedule_times": r[4], "active": bool(r[5])}
                        for r in cur.execute("SELECT id, name, strength, dose_text, schedule_times_json, active FROM medications WHERE member_id = ?", (mid,)).fetchall()
                    ]
                except Exception:
                    meds_hist = []
                try:
                    dose_hist = [
                        {"medication_id": r[0], "due_date": r[1], "due_time": r[2], "status": r[3], "logged_at": r[4]}
                        for r in cur.execute("SELECT medication_id, due_date, due_time, status, logged_at FROM dose_logs WHERE member_id = ? ORDER BY id DESC LIMIT 500", (mid,)).fetchall()
                    ]
                except Exception:
                    dose_hist = []
                alerts_hist = [
                    {"id": r[0], "severity": r[1], "code": r[2], "message_en": r[3], "metric_value": r[4], "status": r[5], "created_at": r[6]}
                    for r in cur.execute("SELECT id, severity, code, message_en, metric_value, status, created_at FROM care_alerts WHERE member_id = ? ORDER BY id DESC LIMIT 200", (mid,)).fetchall()
                ]
                w_status = wearables.get_wearable_status(conn, mid)
                conn.close()
                export_payload = {
                    "exported_at": _utc_now_str(),
                    "profile": state["profile"],
                    "sharing_preferences": prefs,
                    "vitals_history": state["vitals"]["history"],
                    "meals_today": state["meals"],
                    "meals_history": meals_hist,
                    "workouts_today": state["workouts"],
                    "workouts_history": workouts_hist,
                    "daily_metrics_history": daily_hist,
                    "journal_history": journal_hist,
                    "medications": meds_hist,
                    "dose_logs_today": dose_hist,
                    "care_alerts": alerts_hist,
                    "wearable_devices": w_status.get("devices") or [],
                    "access_logs": access_logs,
                    "plan_assignment_logs": plan_logs,
                }
                body = json.dumps(export_payload, indent=2).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="aarogyamitr-export-{mid}.json"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            pb_ctx = {
                "is_flag": _is_flag_enabled,
                "canonical_role": _canonical_role,
                "verify_member": _verify_member_access,
                "is_admin": _is_platform_admin,
                "write_audit": _write_audit,
                "write_consent": _write_consent,
                "record_event": _record_event,
                "get_sharing": _get_sharing_prefs,
                "resolve_member_id": self._resolve_member_id,
                "compute_member_state": compute_member_state,
                "redact_state": _redact_state_for_caregiver,
                "business_config": BUSINESS_CONFIG,
                "analyze_food": analyze_food_input,
                "symptom_red_flag_re": SYMPTOM_RED_FLAG_RE,
            }
            if wearables.handle_get(self, conn, user, path, qs, pb_ctx):
                conn.close()
                return
            if phase_f.handle_get(self, conn, user, path, qs, pb_ctx):
                conn.close()
                return
            if phase_e.handle_get(self, conn, user, path, qs, pb_ctx):
                conn.close()
                return
            if phase_d.handle_get(self, conn, user, path, qs, pb_ctx):
                conn.close()
                return
            if phase_c.handle_get(self, conn, user, path, qs, pb_ctx):
                conn.close()
                return
            if phase_b.handle_get(self, conn, user, path, qs, pb_ctx):
                conn.close()
                return

            conn.close()
            self._send_json({"error": "Not found"}, 404)
            return

        # Clean SPA fallback for root
        if path in ("/", "/app"):
            self.path = "/index.html"
        super().do_GET()

    def do_PATCH(self):
        url = urllib.parse.urlparse(self.path)
        path = url.path
        if path.startswith("/api/meal/"):
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            if not user:
                conn.close()
                self._send_json({"error": "Authentication required"}, 401)
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length < 0 or length > 65536:
                    conn.close()
                    self._send_json({"error": "Request body too large"}, 413)
                    return
                data = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
                meal_id = int(path.split("/api/meal/")[1])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid meal ID or JSON"}, 400)
                return
            cur = conn.cursor()
            row = cur.execute("SELECT member_id, meal_type, dish_name_en, dish_name_hi, calories, protein, carbs, fat, fiber, calcium, sodium, potassium FROM member_meal_logs WHERE id = ?", (meal_id,)).fetchone()
            if not row:
                conn.close()
                self._send_json({"error": "Meal not found"}, 404)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, row[0], require_caregiver=False, require_write=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            mt = str(data.get("meal_type") or row[1] or "lunch").strip().lower()
            if mt not in ("breakfast", "lunch", "snack", "dinner"):
                mt = row[1] or "lunch"
            name_en = str(data.get("dish_name_en") if "dish_name_en" in data else (row[2] or "")).strip()[:120]
            name_hi = str(data.get("dish_name_hi") if "dish_name_hi" in data else (row[3] or name_en)).strip()[:120]
            try:
                def _mf(k, idx, hi):
                    val = float(data[k]) if k in data and data[k] not in (None, "") else float(row[idx] or 0)
                    if math.isnan(val) or math.isinf(val) or val < 0 or val > hi:
                        raise ValueError(k)
                    return round(val, 1)
                cal = _mf("calories", 4, 6000)
                prot = _mf("protein", 5, 400)
                carb = _mf("carbs", 6, 800)
                fat = _mf("fat", 7, 400)
                fib = _mf("fiber", 8, 200)
                ca = _mf("calcium", 9, 5000)
                na = _mf("sodium", 10, 15000)
                k = _mf("potassium", 11, 15000)
            except Exception as exc:
                conn.close()
                self._send_json({"error": f"Invalid nutrient value: {exc}"}, 400)
                return
            cur.execute("""
                UPDATE member_meal_logs
                SET meal_type = ?, dish_name_en = ?, dish_name_hi = ?,
                    calories = ?, protein = ?, carbs = ?, fat = ?, fiber = ?, calcium = ?, sodium = ?, potassium = ?
                WHERE id = ?
            """, (mt, name_en, name_hi, cal, prot, carb, fat, fib, ca, na, k, meal_id))
            conn.commit()
            conn.close()
            trigger_regulator(row[0])
            self._send_json({"success": True, "meal_id": meal_id})
            return
        self._send_json({"error": "Not found"}, 404)

    def do_DELETE(self):
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/api/exercises/library/"):
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            if not user:
                conn.close()
                self._send_json({"error": "Authentication required"}, 401)
                return
            ex_id = path.split("/api/exercises/library/", 1)[1].strip()
            if any(e["id"] == ex_id for e in EXERCISES_DATABASE):
                conn.close()
                self._send_json({"error": "Built-in exercises cannot be deleted"}, 400)
                return
            row = conn.execute("SELECT family_id FROM saved_exercises WHERE id = ?", (ex_id,)).fetchone()
            if not row:
                conn.close()
                self._send_json({"error": "Exercise not found"}, 404)
                return
            if not _is_platform_admin(user) and (user.get("role") != "child" or (row[0] is not None and row[0] != user.get("family_id"))):
                conn.close()
                self._send_json({"error": "Permission denied"}, 403)
                return
            conn.execute("DELETE FROM saved_exercises WHERE id = ?", (ex_id,))
            conn.commit()
            conn.close()
            self._send_json({"success": True})
            return
        if path.startswith("/api/meal/"):
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            if not user:
                conn.close()
                self._send_json({"error": "Authentication required"}, 401)
                return
            try:
                meal_id = int(path.split("/api/meal/")[1])
                cur = conn.cursor()
                cur.execute("SELECT member_id FROM member_meal_logs WHERE id = ?", (meal_id,))
                row = cur.fetchone()
                if not row:
                    conn.close()
                    self._send_json({"error": "Meal not found"}, 404)
                    return
                ok, err_msg, err_code = _verify_member_access(conn, user, row[0], require_caregiver=False, require_write=True)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                cur.execute("DELETE FROM member_meal_logs WHERE id = ?", (meal_id,))
                conn.commit()
                conn.close()
                self._send_json({"success": True})
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid meal ID"}, 400)
            return
        self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        path = url.path
        ip = self._client_ip()
        max_len = 6_000_000 if path in ("/api/analyze-food", "/api/labs/upload", "/api/records/upload", "/api/records/documents", "/api/circle/voice-messages") else 131_072
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            self._send_json({"error": "Invalid Content-Length"}, 400)
            return
        if length < 0 or length > max_len:
            self._send_json({"error": "Request body too large"}, 413)
            return
        raw = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
        try:
            data = json.loads(raw)
        except Exception:
            data = {}

        raw_bytes = raw.encode("utf-8")
        if path.startswith("/api/share/"):
            conn_pe = sqlite3.connect(DB_PATH)
            handled = phase_e.handle_public_post(self, conn_pe, path, data)
            conn_pe.close()
            if handled:
                return

        if path == "/api/whatsapp/webhook":
            conn_wa = sqlite3.connect(DB_PATH)
            wa_ctx = {
                "write_audit": _write_audit,
                "write_consent": _write_consent,
                "record_event": _record_event,
                "compute_member_state": compute_member_state,
                "business_config": BUSINESS_CONFIG,
                "analyze_food": analyze_food_input,
                "symptom_red_flag_re": SYMPTOM_RED_FLAG_RE,
            }
            phase_d.handle_public_webhook_post(self, conn_wa, raw_bytes, data, wa_ctx)
            conn_wa.close()
            return

        if path == "/api/billing/webhook":
            conn_wh = sqlite3.connect(DB_PATH)
            phase_b.handle_webhook_post(self, conn_wh, path, raw_bytes, data, _write_audit, _record_event, BUSINESS_CONFIG)
            conn_wh.close()
            return

        # -------- PUBLIC AUTH & INVITE PREVIEW ROUTES --------
        if path == "/api/auth/register":
            allowed, retry = _check_rate_limit(f"reg:{ip}", 10, 900)
            if not allowed:
                self._send_json({"error": "Too many attempts. Please try again later.", "retry_after_seconds": retry}, 429)
                return
            email = (data.get("email") or "").strip().lower()
            password = data.get("password") or ""
            full_name = (data.get("full_name") or "Caregiver").strip()
            family_name = (data.get("family_name") or f"{full_name.split()[0]} Family").strip()
            parent_name = (data.get("parent_name") or "Parent").strip()
            if not email or "@" not in email or len(password) < 8:
                self._send_json({"error": "Valid email and password (8+ chars) required"}, 400)
                return
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            try:
                inv = _generate_secure_invite_code()
                cur.execute("INSERT INTO families (family_name, invite_code, is_demo) VALUES (?, ?, 0)", (family_name, _format_invite_code(inv)))
                fam_id = cur.lastrowid
                sex = "male" if data.get("parent_sex") == "male" else "female"
                rel_en = "Father" if sex == "male" else "Mother"
                rel_hi = "पिता जी" if sex == "male" else "माता जी"
                cur.execute("""
                    INSERT INTO family_members (family_id, name, relation_en, relation_hi, age, sex, ailments, wearable_source, data_source_mode, is_demo, last_sync_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'Manual entry', 'manual', 0, '')
                """, (fam_id, parent_name, rel_en, rel_hi, int(data.get("parent_age", 62)), sex, json.dumps(data.get("ailments", []))))
                mid = cur.lastrowid
                cur.execute("INSERT OR IGNORE INTO member_sharing_preferences (member_id, share_medicines, share_meals, share_vitals, share_mood) VALUES (?, 1, 1, 1, 1)", (mid,))
                cur.execute("INSERT OR IGNORE INTO member_alert_thresholds (member_id) VALUES (?)", (mid,))
                cur.execute("INSERT INTO users (family_id, email, password_hash, full_name, role, approval_status, is_demo) VALUES (?, ?, ?, ?, 'child', 'approved', 0)",
                            (fam_id, email, hash_password(password), full_name))
                uid = cur.lastrowid
                token = secrets.token_urlsafe(32)
                expires_at = (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
                cur.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, uid, expires_at))
                conn.commit()
                self._send_json({"token": token, "user": {"id": uid, "family_id": fam_id, "email": email, "full_name": full_name, "role": "child", "family_name": family_name, "approval_status": "approved", "is_demo": False}, "member_id": mid})
            except sqlite3.IntegrityError:
                self._send_json({"error": "Email already registered"}, 409)
            finally:
                conn.close()
            return

        if path == "/api/invites/preview":
            locked, retry = _is_join_locked(ip)
            if locked:
                self._send_json({"error": "Too many failed attempts. Please try again later.", "retry_after_seconds": retry}, 429)
                return
            code = _normalize_invite_code(data.get("invite_code"))
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("""
                SELECT fi.id, fi.family_id, fi.member_id, fi.role, fi.created_by_name, fi.expires_at, fi.used_at, fi.status,
                       f.family_name, fm.name
                FROM family_invites fi
                JOIN families f ON fi.family_id = f.id
                LEFT JOIN family_members fm ON fi.member_id = fm.id
                WHERE fi.code = ?
            """, (code,))
            row = cur.fetchone()
            conn.close()
            valid = False
            if row and row[7] == "active" and not row[6]:
                try:
                    exp = datetime.strptime(row[5][:19], "%Y-%m-%d %H:%M:%S")
                    valid = exp > datetime.utcnow()
                except Exception:
                    valid = False
            if not valid:
                _record_join_failure(ip)
                self._send_json({"error": "Invalid or expired invite code"}, 404)
                return
            self._send_json({
                "valid": True,
                "family_name": row[8],
                "invited_by": row[4] or "Family",
                "member_name": row[9] or "",
                "role": row[3] or "parent",
                "expires_at": row[5],
            })
            return

        if path == "/api/auth/join":
            locked, retry = _is_join_locked(ip)
            if locked:
                self._send_json({"error": "Too many failed attempts. Please try again later.", "retry_after_seconds": retry}, 429)
                return
            code = _normalize_invite_code(data.get("invite_code"))
            email = (data.get("email") or "").strip().lower()
            password = data.get("password") or ""
            full_name = (data.get("full_name") or "Member").strip()
            if not email or "@" not in email or len(password) < 8:
                self._send_json({"error": "Valid email and password (8+ chars) required"}, 400)
                return
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("""
                SELECT fi.id, fi.family_id, fi.member_id, fi.role, fi.expires_at, fi.used_at, fi.status, f.family_name
                FROM family_invites fi
                JOIN families f ON fi.family_id = f.id
                WHERE fi.code = ?
            """, (code,))
            inv_row = cur.fetchone()
            valid = False
            if inv_row and inv_row[6] == "active" and not inv_row[5]:
                try:
                    exp = datetime.strptime(inv_row[4][:19], "%Y-%m-%d %H:%M:%S")
                    valid = exp > datetime.utcnow()
                except Exception:
                    valid = False
            if not valid:
                conn.close()
                _record_join_failure(ip)
                self._send_json({"error": "Invalid or expired invite code"}, 404)
                return
            inv_id, fam_id, linked_mid, role, _, _, _, fam_name = inv_row
            if role == "parent" and not data.get("consent_accepted"):
                conn.close()
                self._send_json({"error": "Parent consent is required before joining"}, 400)
                return
            _clear_join_failures(ip)
            if role == "parent" and not linked_mid:
                cur.execute("SELECT id FROM family_members WHERE family_id = ? ORDER BY id ASC LIMIT 1", (fam_id,))
                mr = cur.fetchone()
                linked_mid = mr[0] if mr else None
            try:
                cur.execute("""
                    INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
                    VALUES (?, ?, ?, ?, ?, ?, 'pending_approval', 0)
                """, (fam_id, email, hash_password(password), full_name, role, linked_mid))
                uid = cur.lastrowid
                cur.execute("UPDATE family_invites SET used_at = ?, used_by_user_id = ?, status = 'used' WHERE id = ?", (_utc_now_str(), uid, inv_id))
                if role == "parent" and linked_mid:
                    sp = data.get("sharing_prefs") if isinstance(data.get("sharing_prefs"), dict) else {}
                    cats = {
                        "share_medicines": bool(sp.get("share_medicines", True)),
                        "share_meals": bool(sp.get("share_meals", True)),
                        "share_vitals": bool(sp.get("share_vitals", True)),
                        "share_mood": bool(sp.get("share_mood", True)),
                    }
                    cur.execute("""
                        INSERT OR REPLACE INTO member_sharing_preferences
                        (member_id, share_medicines, share_meals, share_vitals, share_mood, consent_version, consented_at, revoked_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, '1.0', ?, NULL, CURRENT_TIMESTAMP)
                    """, (
                        linked_mid,
                        1 if cats["share_medicines"] else 0,
                        1 if cats["share_meals"] else 0,
                        1 if cats["share_vitals"] else 0,
                        1 if cats["share_mood"] else 0,
                        _utc_now_str(),
                    ))
                    _write_consent(conn, linked_mid, {"id": uid, "full_name": full_name}, "parent_join_consent", True, cats)
                _record_event(conn, "parent_joined", {"role": role}, anon_id="")
                token = secrets.token_urlsafe(32)
                expires_at = (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
                cur.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, uid, expires_at))
                conn.commit()
                self._send_json({"token": token, "user": {"id": uid, "family_id": fam_id, "email": email, "full_name": full_name, "role": role, "linked_member_id": linked_mid, "family_name": fam_name, "approval_status": "pending_approval", "is_demo": False}})
            except sqlite3.IntegrityError:
                self._send_json({"error": "Email already registered"}, 409)
            finally:
                conn.close()
            return

        if path == "/api/auth/login":
            allowed, retry = _check_rate_limit(f"login:{ip}", 10, 900)
            if not allowed:
                self._send_json({"error": "Too many login attempts. Please try again later.", "retry_after_seconds": retry}, 429)
                return
            email = (data.get("email") or "").strip().lower()
            password = data.get("password") or ""
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("""
                SELECT u.id, u.family_id, u.email, u.full_name, u.role, u.linked_member_id, u.preferred_language, u.theme,
                       f.family_name, f.invite_code, COALESCE(u.approval_status, 'approved'), COALESCE(u.is_demo, 0), u.password_hash
                FROM users u JOIN families f ON u.family_id = f.id WHERE u.email = ?
            """, (email,))
            row = cur.fetchone()
            if not row or not verify_password(password, row[12]):
                conn.close()
                self._send_json({"error": "Invalid email or password"}, 401)
                return
            token = secrets.token_urlsafe(32)
            expires_at = (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
            cur.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, row[0], expires_at))
            conn.commit()
            conn.close()
            uobj = _user_dict(row[:12])
            uobj.pop("invite_code", None)
            self._send_json({"token": token, "user": uobj})
            return

        if path == "/api/pilot/apply":
            allowed, retry = _check_rate_limit(f"pilot:{ip}", 5, 900)
            if not allowed:
                self._send_json({"error": "Too many submissions. Please try again later.", "retry_after_seconds": retry}, 429)
                return
            cname = (data.get("caregiver_name") or "").strip()[:120]
            email = (data.get("email") or "").strip().lower()[:160]
            if not cname or not email or "@" not in email:
                self._send_json({"error": "Your name and a valid email address are required."}, 400)
                return
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO pilot_applications
                (caregiver_name, email, country, parent_city, parent_language, main_concern,
                 has_smartphone, has_whatsapp, heard_about, partner_code, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
            """, (
                cname, email,
                (data.get("country") or "")[:80],
                (data.get("parent_city") or "")[:80],
                (data.get("parent_language") or "hi")[:40],
                (data.get("main_concern") or "general")[:40],
                1 if data.get("has_smartphone", True) else 0,
                1 if data.get("has_whatsapp", True) else 0,
                (data.get("heard_about") or "")[:120],
                (data.get("partner_code") or "").strip().upper()[:32],
                _utc_now_str(), _utc_now_str(),
            ))
            aid = cur.lastrowid
            _record_event(conn, "pilot_application_submitted", {"concern": (data.get("main_concern") or "general")[:24], "country": (data.get("country") or "")[:24]})
            conn.commit()
            conn.close()
            self._send_json({"success": True, "application_id": aid, "ref_code": f"PILOT-{aid:04d}"})
            return

        if path == "/api/events":
            allowed, retry = _check_rate_limit(f"evt:{ip}", 60, 300)
            if not allowed:
                self._send_json({"error": "Rate limit exceeded"}, 429)
                return
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            ok = _record_event(conn, data.get("event_name", ""), data.get("props") or {}, user=user, anon_id=data.get("anon_id", ""))
            conn.commit()
            conn.close()
            self._send_json({"success": ok})
            return

        if path == "/api/auth/demo":
            if os.environ.get("DISABLE_DEMO_MODE") == "1" or data.get("demo_mode") is not True:
                self._send_json({"error": "Demo mode is disabled"}, 403)
                return
            role = data.get("role", "child")
            if role == "admin":
                target_email = "ops@aarogyamitr.demo"
            elif role == "care_partner":
                target_email = "meera.partner@aarogyamitr.demo"
            elif role == "clinical_reviewer":
                target_email = "dr.kavita@aarogyamitr.demo"
            elif role == "partner_admin":
                target_email = "partner@nribank.demo"
            elif role == "contributor":
                target_email = "neha.sibling@sharma.family"
            elif role == "viewer":
                target_email = "priya.viewer@sharma.family"
            elif role == "child":
                target_email = "rohan@sharma.family"
            elif role == "father":
                target_email = "rajesh@sharma.family"
            else:
                target_email = "sunita@sharma.family"
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("""
                SELECT u.id, u.family_id, u.email, u.full_name, u.role, u.linked_member_id, u.preferred_language, u.theme,
                       f.family_name, f.invite_code, COALESCE(u.approval_status, 'approved'), COALESCE(u.is_demo, 1)
                FROM users u JOIN families f ON u.family_id = f.id WHERE u.email = ?
            """, (target_email,))
            row = cur.fetchone()
            if not row:
                conn.close()
                self._send_json({"error": "Demo account not found"}, 404)
                return
            token = secrets.token_urlsafe(32)
            expires_at = (datetime.utcnow() + timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
            cur.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)", (token, row[0], expires_at))
            conn.commit()
            conn.close()
            uobj = _user_dict(row[:12])
            uobj["is_demo"] = True
            uobj.pop("invite_code", None)
            self._send_json({"token": token, "user": uobj})
            return

        if path == "/api/auth/logout":
            auth = self.headers.get("Authorization", "")
            token = auth[7:].strip() if auth.startswith("Bearer ") else ""
            if token:
                conn = sqlite3.connect(DB_PATH)
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                conn.close()
            self._send_json({"success": True})
            return

        # -------- AUTHENTICATED FAMILY ACTIONS --------
        conn = sqlite3.connect(DB_PATH)
        user = _get_session_user(conn, self.headers)
        if not user:
            conn.close()
            self._send_json({"error": "Authentication required"}, 401)
            return
        if user.get("approval_status") != "approved":
            conn.close()
            self._send_json({"error": "Awaiting caregiver approval", "approval_status": user.get("approval_status")}, 403)
            return
        cur = conn.cursor()

        pb_ctx = {
            "is_flag": _is_flag_enabled,
            "canonical_role": _canonical_role,
            "verify_member": _verify_member_access,
            "is_admin": _is_platform_admin,
            "write_audit": _write_audit,
            "write_consent": _write_consent,
            "record_event": _record_event,
            "get_sharing": _get_sharing_prefs,
            "resolve_member_id": self._resolve_member_id,
            "compute_member_state": compute_member_state,
            "redact_state": _redact_state_for_caregiver,
            "business_config": BUSINESS_CONFIG,
            "analyze_food": analyze_food_input,
            "symptom_red_flag_re": SYMPTOM_RED_FLAG_RE,
            "evaluate_urgent_vitals": _evaluate_urgent_vitals,
            "upsert_open_alert": _upsert_open_alert,
            "trigger_regulator": trigger_regulator,
        }
        if wearables.handle_post(self, conn, user, path, data, pb_ctx):
            conn.close()
            return
        if phase_f.handle_post(self, conn, user, path, data, pb_ctx):
            conn.close()
            return
        if phase_e.handle_post(self, conn, user, path, data, pb_ctx):
            conn.close()
            return
        if phase_d.handle_post(self, conn, user, path, data, pb_ctx):
            conn.close()
            return
        if phase_c.handle_post(self, conn, user, path, data, pb_ctx):
            conn.close()
            return
        if phase_b.handle_post(self, conn, user, path, data, pb_ctx):
            conn.close()
            return

        if path == "/api/family/members":
            if user.get("role") != "child":
                conn.close()
                self._send_json({"error": "Caregiver role required"}, 403)
                return
            name = (data.get("name") or "").strip()[:80]
            if not name:
                conn.close()
                self._send_json({"error": "Name is required."}, 400)
                return
            try:
                age = int(data.get("age", 64))
                wt = float(data.get("weight_kg", 66))
                ht = float(data.get("height_cm", 162))
            except (ValueError, TypeError):
                conn.close()
                self._send_json({"error": "Invalid age, weight, or height."}, 400)
                return
            if not (1 <= age <= 120) or not (20 <= wt <= 300) or not (80 <= ht <= 250):
                conn.close()
                self._send_json({"error": "Age must be 1–120, weight 20–300 kg, height 80–250 cm."}, 400)
                return
            sex = "male" if data.get("sex") == "male" else "female"
            rel_en = data.get("relation_en") or ("Father" if sex == "male" else "Mother")
            rel_hi = data.get("relation_hi") or ("पिता जी" if sex == "male" else "माता जी")
            act_lvl = str(data.get("activity_level") or ("moderate" if age < 45 else "light")).strip().lower()
            if act_lvl not in ("sedentary", "light", "moderate", "active"):
                act_lvl = "moderate" if age < 45 else "light"
            ailments = data.get("ailments", []) if isinstance(data.get("ailments"), list) else []
            # DEF-017: On Free tier, if family has only an unconfigured default "Parent" placeholder with zero logs, update it in place
            placeholder = cur.execute("""
                SELECT id FROM family_members
                WHERE family_id = ? AND name = 'Parent' AND COALESCE(is_demo, 0) = 0
                LIMIT 1
            """, (user["family_id"],)).fetchone()
            reuse_id = None
            if placeholder:
                pm = placeholder[0]
                has_data = (
                    cur.execute("SELECT COUNT(*) FROM member_vitals_logs WHERE member_id = ?", (pm,)).fetchone()[0]
                    + cur.execute("SELECT COUNT(*) FROM member_meal_logs WHERE member_id = ?", (pm,)).fetchone()[0]
                    + cur.execute("SELECT COUNT(*) FROM member_workout_logs WHERE member_id = ?", (pm,)).fetchone()[0]
                )
                if has_data == 0:
                    reuse_id = pm
            if reuse_id:
                cur.execute("""
                    UPDATE family_members
                    SET name = ?, relation_en = ?, relation_hi = ?, age = ?, sex = ?, weight_kg = ?, height_cm = ?,
                        activity_level = ?, dietary_preference = ?, ailments = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (name, rel_en, rel_hi, age, sex, wt, ht, act_lvl, data.get("dietary_preference", "vegetarian"), json.dumps(ailments), reuse_id))
                conn.commit()
                conn.close()
                self._send_json({"success": True, "member_id": reuse_id, "updated_placeholder": True})
                return
            if _is_flag_enabled(conn, "billing"):
                ok_lim, cur_cnt, max_p = phase_c.check_parent_limit(conn, user["family_id"])
                if not ok_lim:
                    conn.close()
                    self._send_json({"error": f"Parent limit ({max_p}) reached for your current plan. Upgrade to Family or Care Circle to add another parent.", "entitlement_required": "max_parents"}, 403)
                    return
            cur.execute("""
                INSERT INTO family_members (family_id, name, relation_en, relation_hi, age, sex, weight_kg, height_cm, activity_level, dietary_preference, ailments, wearable_source, data_source_mode, is_demo, last_sync_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Manual entry', 'manual', 0, '')
            """, (user["family_id"], name, rel_en, rel_hi, age, sex, wt, ht, act_lvl, data.get("dietary_preference", "vegetarian"), json.dumps(ailments)))
            mid = cur.lastrowid
            cur.execute("INSERT OR IGNORE INTO member_sharing_preferences (member_id, share_medicines, share_meals, share_vitals, share_mood) VALUES (?, 1, 1, 1, 1)", (mid,))
            cur.execute("INSERT OR IGNORE INTO member_alert_thresholds (member_id) VALUES (?)", (mid,))
            conn.commit()
            conn.close()
            self._send_json({"success": True, "member_id": mid})
            return

        if path == "/api/family/invites":
            if user.get("role") != "child":
                conn.close()
                self._send_json({"error": "Caregiver role required"}, 403)
                return
            role = "child" if data.get("role") == "child" else "parent"
            member_id = data.get("member_id")
            if member_id:
                ok, err_msg, err_code = _verify_member_access(conn, user, int(member_id), require_caregiver=True)
                if not ok:
                    conn.close()
                    self._send_json({"error": err_msg}, err_code)
                    return
                member_id = int(member_id)
            code = _generate_secure_invite_code()
            expires_at = (datetime.utcnow() + timedelta(hours=48)).strftime("%Y-%m-%d %H:%M:%S")
            cur.execute("""
                INSERT INTO family_invites (family_id, member_id, code, role, created_by_user_id, created_by_name, expires_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'active')
            """, (user["family_id"], member_id, code, role, user["id"], user["full_name"], expires_at))
            conn.commit()
            conn.close()
            fmt = _format_invite_code(code)
            self._send_json({"success": True, "code": fmt, "invite_url": f"/?invite={fmt}", "expires_at": expires_at, "role": role, "member_id": member_id})
            return

        if path.startswith("/api/family/approvals/"):
            if user.get("role") != "child":
                conn.close()
                self._send_json({"error": "Caregiver role required"}, 403)
                return
            try:
                target_uid = int(path.split("/api/family/approvals/")[1])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid user ID"}, 400)
                return
            decision = data.get("decision")
            if decision not in ("approve", "reject"):
                conn.close()
                self._send_json({"error": "Invalid decision"}, 400)
                return
            new_status = "approved" if decision == "approve" else "rejected"
            cur.execute("UPDATE users SET approval_status = ? WHERE id = ? AND family_id = ?", (new_status, target_uid, user["family_id"]))
            if cur.rowcount == 0:
                conn.close()
                self._send_json({"error": "Pending user not found"}, 404)
                return
            if decision == "approve" and data.get("member_id"):
                cur.execute("UPDATE users SET linked_member_id = ? WHERE id = ? AND family_id = ?", (int(data["member_id"]), target_uid, user["family_id"]))
            conn.commit()
            conn.close()
            self._send_json({"success": True, "status": new_status})
            return

        if path.startswith("/api/alerts/"):
            if user.get("role") != "child":
                conn.close()
                self._send_json({"error": "Caregiver role required"}, 403)
                return
            try:
                alert_id = int(path.split("/api/alerts/")[1])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid alert ID"}, 400)
                return
            action = data.get("action", "resolve")
            new_status = "resolved" if action == "resolve" else "snoozed"
            cur.execute("SELECT member_id FROM care_alerts WHERE id = ?", (alert_id,))
            ar = cur.fetchone()
            if not ar:
                conn.close()
                self._send_json({"error": "Alert not found"}, 404)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, ar[0], require_caregiver=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            cur.execute("UPDATE care_alerts SET status = ?, resolved_at = ? WHERE id = ?", (new_status, _utc_now_str(), alert_id))
            conn.commit()
            conn.close()
            self._send_json({"success": True, "status": new_status})
            return

        # -------- PLATFORM ADMIN ACTIONS --------
        if path.startswith("/api/admin/"):
            if not _is_platform_admin(user):
                _write_audit(conn, user, "admin_access_denied", "admin", path)
                conn.commit()
                conn.close()
                self._send_json({"error": "Platform admin access required"}, 403)
                return
            if path == "/api/admin/backup-now":
                res = _backup_sqlite_daily(force=True)
                _write_audit(conn, user, "db_backup_manual", "database", res.get("filename", ""))
                conn.commit()
                conn.close()
                self._send_json(res)
                return
            if path == "/api/admin/smoke-test":
                res = _run_live_smoke_test()
                _write_audit(conn, user, "admin_smoke_test", "providers", "all", metadata={k: v.get("ok") for k, v in res.items()})
                conn.commit()
                conn.close()
                self._send_json({"results": res})
                return
            if path == "/api/admin/flags/preset":
                preset = (data.get("preset") or "").strip()
                if preset not in FLAG_ROLLOUT_PRESETS:
                    conn.close()
                    self._send_json({"error": "Unknown preset"}, 400)
                    return
                on_set = set(FLAG_ROLLOUT_PRESETS[preset])
                for fk in FLAG_ROLLOUT_PRESETS["full_platform"]:
                    cur.execute("UPDATE feature_flags SET enabled = ?, updated_by = ?, updated_at = ? WHERE key = ?",
                                (1 if fk in on_set else 0, user["email"], _utc_now_str(), fk))
                _write_audit(conn, user, "flags_preset_applied", "feature_flag", preset, metadata={"enabled": sorted(on_set)})
                conn.commit()
                conn.close()
                self._send_json({"success": True, "preset": preset, "enabled": sorted(on_set)})
                return
            if path == "/api/admin/staff":
                full_name = (data.get("full_name") or "").strip()
                email = (data.get("email") or "").strip().lower()
                pw = data.get("password") or ""
                role = (data.get("role") or "care_partner").strip()
                if role not in ("care_partner", "clinical_reviewer", "partner_admin"):
                    conn.close()
                    self._send_json({"error": "Invalid staff role"}, 400)
                    return
                if not full_name or not email or len(pw) < 8:
                    conn.close()
                    self._send_json({"error": "Name, email, and 8+ character password required"}, 400)
                    return
                if cur.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                    conn.close()
                    self._send_json({"error": "Email already exists"}, 409)
                    return
                fam_id = cur.execute("SELECT id FROM families ORDER BY id LIMIT 1").fetchone()[0]
                cur.execute("""
                    INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
                    VALUES (?, ?, ?, ?, ?, NULL, 'approved', 0)
                """, (fam_id, email, hash_password(pw), full_name[:120], role))
                uid = cur.lastrowid
                if role == "partner_admin" and data.get("partner_id"):
                    try:
                        cur.execute("INSERT OR IGNORE INTO partner_admin_users (partner_id, user_id, created_at) VALUES (?, ?, ?)",
                                    (int(data["partner_id"]), uid, _utc_now_str()))
                    except Exception:
                        pass
                _write_audit(conn, user, "staff_user_created", "user", uid, metadata={"role": role})
                conn.commit()
                conn.close()
                self._send_json({"success": True, "id": uid, "email": email, "role": role}, 201)
                return
            if path == "/api/admin/assignments":
                try:
                    fam_id = int(data.get("family_id"))
                    cp_uid = int(data.get("care_partner_user_id"))
                except Exception:
                    conn.close()
                    self._send_json({"error": "Valid family_id and care_partner_user_id required"}, 400)
                    return
                cur.execute("UPDATE care_assignments SET status = 'inactive' WHERE family_id = ?", (fam_id,))
                cur.execute("INSERT INTO care_assignments (care_partner_user_id, family_id, status) VALUES (?, ?, 'active')", (cp_uid, fam_id))
                _write_audit(conn, user, "care_partner_assigned", "family", fam_id, metadata={"care_partner_user_id": cp_uid})
                conn.commit()
                conn.close()
                self._send_json({"success": True, "family_id": fam_id, "care_partner_user_id": cp_uid})
                return
            if path == "/api/admin/flags":
                fkey = (data.get("key") or "").strip()
                enabled = 1 if data.get("enabled") else 0
                cur.execute("UPDATE feature_flags SET enabled = ?, updated_by = ?, updated_at = ? WHERE key = ?", (enabled, user["email"], _utc_now_str(), fkey))
                if cur.rowcount == 0:
                    conn.close()
                    self._send_json({"error": "Flag not found"}, 404)
                    return
                _write_audit(conn, user, "flag_updated", "feature_flag", fkey, metadata={"enabled": bool(enabled)})
                conn.commit()
                conn.close()
                self._send_json({"success": True, "key": fkey, "enabled": bool(enabled)})
                return
            if path == "/api/admin/plans":
                pkey = (data.get("plan_key") or "").strip()
                cur.execute("""
                    UPDATE plan_configs SET
                        price_usd_monthly = ?, price_usd_yearly = ?, price_usd_once = ?,
                        trial_rule_en = ?, updated_at = ?
                    WHERE plan_key = ?
                """, (
                    float(data.get("price_usd_monthly", 0)),
                    float(data.get("price_usd_yearly", 0)),
                    float(data.get("price_usd_once", 0)),
                    (data.get("trial_rule_en") or "")[:200],
                    _utc_now_str(), pkey,
                ))
                if cur.rowcount == 0:
                    conn.close()
                    self._send_json({"error": "Plan not found"}, 404)
                    return
                _write_audit(conn, user, "plan_config_updated", "plan", pkey, metadata={"monthly": float(data.get("price_usd_monthly", 0)), "once": float(data.get("price_usd_once", 0))})
                conn.commit()
                conn.close()
                self._send_json({"success": True, "plan_key": pkey})
                return
            if path.startswith("/api/admin/pilot/"):
                try:
                    aid = int(path.split("/api/admin/pilot/")[1])
                except Exception:
                    conn.close()
                    self._send_json({"error": "Invalid application ID"}, 400)
                    return
                status = data.get("status") if data.get("status") in ("new", "contacted", "scheduled", "onboarded", "archived") else "new"
                notes = (data.get("notes") or "")[:500]
                cur.execute("UPDATE pilot_applications SET status = ?, notes = ?, updated_at = ? WHERE id = ?", (status, notes, _utc_now_str(), aid))
                _write_audit(conn, user, "pilot_status_updated", "pilot_application", aid, metadata={"status": status})
                conn.commit()
                conn.close()
                self._send_json({"success": True})
                return
            if path == "/api/admin/phi-view":
                reason = (data.get("reason") or "").strip()
                if len(reason) < 5:
                    conn.close()
                    self._send_json({"error": "A reason (5+ characters) is required to view health data."}, 400)
                    return
                try:
                    fam_id = int(data.get("family_id"))
                except Exception:
                    conn.close()
                    self._send_json({"error": "Valid family_id required"}, 400)
                    return
                _write_audit(conn, user, "admin_phi_view", "family", fam_id, reason=reason)
                rows = cur.execute("SELECT id, name, age, relation_en, COALESCE(is_demo, 0) FROM family_members WHERE family_id = ?", (fam_id,)).fetchall()
                conn.commit()
                conn.close()
                self._send_json({"family_id": fam_id, "reason_logged": True, "members": [{"id": r[0], "name": r[1], "age": r[2], "relation": r[3], "is_demo": bool(r[4])} for r in rows]})
                return
            conn.close()
            self._send_json({"error": "Not found"}, 404)
            return

        # Privacy actions (parent data-subject only)
        if path == "/api/privacy/sharing":
            mid = self._resolve_member_id(conn, user, None, data.get("member_id"))
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            if _canonical_role(user.get("role")) != "parent" or user.get("linked_member_id") != mid:
                _write_audit(conn, user, "consent_change_denied", "member", mid)
                conn.commit()
                conn.close()
                self._send_json({"error": "Only the parent can change their own sharing consent settings."}, 403)
                return
            cats = {
                "share_medicines": bool(data.get("share_medicines", True)),
                "share_meals": bool(data.get("share_meals", True)),
                "share_vitals": bool(data.get("share_vitals", True)),
                "share_mood": bool(data.get("share_mood", True)),
                "share_records": bool(data.get("share_records", True)),
                "share_call_notes": bool(data.get("share_call_notes", True)),
            }
            cur.execute("""
                INSERT OR REPLACE INTO member_sharing_preferences
                (member_id, share_medicines, share_meals, share_vitals, share_mood, share_records, share_call_notes, consent_version, consented_at, revoked_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, '1.0', COALESCE((SELECT consented_at FROM member_sharing_preferences WHERE member_id=?), ?), NULL, CURRENT_TIMESTAMP)
            """, (
                mid,
                1 if cats["share_medicines"] else 0,
                1 if cats["share_meals"] else 0,
                1 if cats["share_vitals"] else 0,
                1 if cats["share_mood"] else 0,
                1 if cats["share_records"] else 0,
                1 if cats["share_call_notes"] else 0,
                mid, _utc_now_str(),
            ))
            _write_consent(conn, mid, user, "sharing_updated", True, cats)
            _write_audit(conn, user, "sharing_prefs_updated", "member", mid)
            conn.commit()
            conn.close()
            self._send_json({"success": True})
            return

        if path == "/api/privacy/revoke":
            mid = self._resolve_member_id(conn, user, None, data.get("member_id"))
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            if _canonical_role(user.get("role")) != "parent" or user.get("linked_member_id") != mid:
                _write_audit(conn, user, "consent_change_denied", "member", mid)
                conn.commit()
                conn.close()
                self._send_json({"error": "Only the parent can revoke their own sharing consent settings."}, 403)
                return
            cur.execute("""
                INSERT OR REPLACE INTO member_sharing_preferences
                (member_id, share_medicines, share_meals, share_vitals, share_mood, consent_version, consented_at, revoked_at, updated_at)
                VALUES (?, 0, 0, 0, 0, '1.0', (SELECT consented_at FROM member_sharing_preferences WHERE member_id=?), ?, CURRENT_TIMESTAMP)
            """, (mid, mid, _utc_now_str()))
            _write_consent(conn, mid, user, "sharing_revoked", False, {"share_medicines": False, "share_meals": False, "share_vitals": False, "share_mood": False})
            _write_audit(conn, user, "sharing_revoked", "member", mid)
            conn.commit()
            conn.close()
            self._send_json({"success": True})
            return

        if path == "/api/privacy/delete":
            if data.get("confirm") != "DELETE":
                conn.close()
                self._send_json({"error": "Type DELETE to confirm account deletion"}, 400)
                return
            if user.get("is_demo"):
                conn.close()
                self._send_json({"error": "Demo profiles cannot be deleted"}, 400)
                return
            mid = user.get("linked_member_id")
            if user.get("role") == "parent" and mid:
                for tbl in ("member_meal_logs", "member_daily_metrics", "member_workout_logs", "member_journal_entries", "member_vitals_logs", "assigned_meal_plans", "assigned_fitness_plans", "member_sharing_preferences", "data_access_logs", "plan_assignment_logs", "member_alert_thresholds", "care_alerts"):
                    cur.execute(f"DELETE FROM {tbl} WHERE member_id = ?", (mid,))
                cur.execute("DELETE FROM family_members WHERE id = ?", (mid,))
                cur.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
                cur.execute("DELETE FROM users WHERE id = ?", (user["id"],))
            else:
                fam_id = user["family_id"]
                cur.execute("SELECT id FROM family_members WHERE family_id = ?", (fam_id,))
                fam_mids = [r[0] for r in cur.fetchall()]
                for m_i in fam_mids:
                    for tbl in ("member_meal_logs", "member_daily_metrics", "member_workout_logs", "member_journal_entries", "member_vitals_logs", "assigned_meal_plans", "assigned_fitness_plans", "member_sharing_preferences", "data_access_logs", "plan_assignment_logs", "member_alert_thresholds", "care_alerts"):
                        cur.execute(f"DELETE FROM {tbl} WHERE member_id = ?", (m_i,))
                cur.execute("DELETE FROM family_invites WHERE family_id = ?", (fam_id,))
                cur.execute("DELETE FROM family_members WHERE family_id = ?", (fam_id,))
                cur.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE family_id = ?)", (fam_id,))
                cur.execute("DELETE FROM users WHERE family_id = ?", (fam_id,))
                cur.execute("DELETE FROM families WHERE id = ?", (fam_id,))
            conn.commit()
            conn.close()
            self._send_json({"success": True, "deleted": True})
            return

        # AI Meal Nutrient Estimator: POST /api/member/<id>/estimate-meal
        if path.startswith("/api/member/") and path.endswith("/estimate-meal"):
            try:
                mid = int(path.split("/")[3])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid member ID"}, 400)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            u_ok, u_retry = _check_rate_limit(f"ai_user:{user['id']}", 20, 600)
            f_ok, f_retry = _check_rate_limit(f"ai_fam:{user['family_id']}", 40, 600)
            if not u_ok or not f_ok:
                conn.close()
                self._send_json({"error": f"AI limit reached. Try again in {max(u_retry, f_retry)}s."}, 429)
                return
            dish_name = str(data.get("dish_name") or "").strip()[:140]
            if len(dish_name) < 2:
                conn.close()
                self._send_json({"error": "Please enter a meal or dish name."}, 400)
                return
            slot_key = str(data.get("slot_key") or "lunch").strip()
            profile = _fetch_member(cur, mid)
            conn.close()
            if not profile:
                self._send_json({"error": "Member not found"}, 404)
                return
            res = analyze_food_input({"dish_name": dish_name, "meal_type": slot_key}, profile)
            tot = res.get("totals") or {}
            notes_en = res.get("health_notes_en") or []
            notes_hi = res.get("health_notes_hi") or []
            self._send_json({
                "ok": True,
                "source": res.get("ai_source", "wellness_engine"),
                "model_used": res.get("model_used", ""),
                "ai_error": res.get("ai_error", ""),
                "slot": {
                    "name_en": res.get("dish_name_en") or dish_name,
                    "name_hi": res.get("dish_name_hi") or dish_name,
                    "cal": int(round(float(tot.get("calories", 0) or 0))),
                    "p": round(float(tot.get("protein", 0) or 0), 1),
                    "c": round(float(tot.get("carbs", 0) or 0), 1),
                    "f": round(float(tot.get("fat", 0) or 0), 1),
                    "fib": round(float(tot.get("fiber", 0) or 0), 1),
                    "ca": round(float(tot.get("calcium", 0) or 0), 1),
                    "na": round(float(tot.get("sodium", 0) or 0), 1),
                    "k": round(float(tot.get("potassium", 0) or 0), 1),
                    "glycemic_impact": res.get("glycemic_impact", "moderate"),
                    "food_quality_score": res.get("food_quality_score", 70),
                    "health_note_en": notes_en[0] if notes_en else "",
                    "health_note_hi": notes_hi[0] if notes_hi else "",
                    "swap_en": res.get("swap_en", ""),
                    "swap_hi": res.get("swap_hi", ""),
                    "image": res.get("image") or "/sample_foods/thali.jpg",
                    "ai_source": res.get("ai_source", "wellness_engine"),
                },
                "disclaimer_en": DISCLAIMER_EN,
                "disclaimer_hi": DISCLAIMER_HI,
            })
            return

        # Save custom exercise persistently to reusable library: POST /api/exercises/library
        if path == "/api/exercises/library":
            if user.get("role") != "child" and not _is_platform_admin(user):
                conn.close()
                self._send_json({"error": "Caregiver role required"}, 403)
                return
            san_list = _sanitize_custom_exercises([data])
            if not san_list:
                conn.close()
                self._send_json({"error": "Please enter a valid exercise name."}, 400)
                return
            ex_obj = san_list[0]
            if not str(data.get("image_file") or "").strip():
                ex_obj["image_file"] = _generate_or_match_exercise_image(
                    ex_obj["name_en"],
                    target_muscles=ex_obj.get("target_muscles_en") or "",
                    workout_type=ex_obj.get("workout_type") or "recovery",
                    posture=str(data.get("posture") or "standing"),
                    allow_external_ai=bool(data.get("use_ai_image", False)),
                )
            saved = _upsert_saved_exercise(
                conn, ex_obj,
                fitness_tier=str(data.get("fitness_tier") or "gentle"),
                family_id=user.get("family_id"),
                user_id=user.get("id"),
                source="user_saved",
                allow_external_ai_img=bool(data.get("use_ai_image", False)),
            )
            conn.commit()
            conn.close()
            self._send_json({"success": True, "exercise": saved})
            return

        # Refresh visual only for a saved exercise (zero text-AI rerun): POST /api/exercises/library/<ex_id>/refresh-image
        if path.startswith("/api/exercises/library/") and path.endswith("/refresh-image"):
            if user.get("role") != "child" and not _is_platform_admin(user):
                conn.close()
                self._send_json({"error": "Caregiver role required"}, 403)
                return
            ex_id = path[len("/api/exercises/library/"):-len("/refresh-image")].strip("/")
            if not re.match(r"^[a-zA-Z0-9_-]{2,64}$", ex_id):
                conn.close()
                self._send_json({"error": "Invalid exercise ID"}, 400)
                return
            row = conn.execute(_SAVED_EX_SELECT + " WHERE id = ? LIMIT 1", (ex_id,)).fetchone()
            if not row:
                conn.close()
                self._send_json({"error": "Exercise not found"}, 404)
                return
            if not _is_platform_admin(user) and row[3] is not None and row[3] != user.get("family_id"):
                conn.close()
                self._send_json({"error": "Permission denied"}, 403)
                return
            ex_dict = _row_to_saved_exercise(row)
            new_img = exercise_media.resolve_exercise_image(
                _generated_exercises_dir(),
                ex_dict["name_en"],
                target_muscles=ex_dict.get("target_muscles_en") or "",
                workout_type=ex_dict.get("workout_type") or "recovery",
                posture=ex_dict.get("posture") or "standing",
                gemini_key=_get_gemini_key(),
                allow_external_ai=True,
                force_refresh=True,
            )
            new_img = _version_exercise_image_url(new_img)
            conn.execute("UPDATE saved_exercises SET image_file = ?, updated_at = ? WHERE id = ?", (new_img, _utc_now_str(), ex_id))
            conn.commit()
            updated_row = conn.execute(_SAVED_EX_SELECT + " WHERE id = ? LIMIT 1", (ex_id,)).fetchone()
            conn.close()
            self._send_json({
                "ok": True,
                "exercise": _row_to_saved_exercise(updated_row),
                "image_provider_status": dict(exercise_media.LAST_IMAGE_GEN_STATUS),
            })
            return

        # AI Exercise Generator (cache-first, zero-repeat-AI!): POST /api/member/<id>/generate-exercise
        if path.startswith("/api/member/") and path.endswith("/generate-exercise"):
            try:
                mid = int(path.split("/")[3])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid member ID"}, 400)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            ex_name = str(data.get("exercise_name") or "").strip()[:100]
            if len(ex_name) < 2:
                conn.close()
                self._send_json({"error": "Please enter an exercise or activity name."}, 400)
                return
            goal_note = str(data.get("goal_note") or "").strip()[:200]
            intensity_level = str(data.get("intensity_level") or "auto").strip().lower()
            force_regen = bool(data.get("force_regenerate", False))
            profile = _fetch_member(cur, mid)
            state = compute_member_state(conn, mid)
            if not profile or not state:
                conn.close()
                self._send_json({"error": "Member not found"}, 404)
                return

            # Safety check ALWAYS runs first (never serve cached exercise on urgent vitals!)
            safety_block = _check_exercise_safety_block(profile, state)
            if not safety_block and not force_regen:
                tier = _resolve_fitness_tier(profile, intensity_level, state=state)
                slug = _exercise_slug(ex_name)
                cached_ex = _lookup_saved_exercise(conn, slug, tier, family_id=user.get("family_id"))
                if cached_ex:
                    safe_cached = _apply_frail_exercise_filter(cached_ex, profile)
                    conn.commit()
                    conn.close()
                    self._send_json({
                        "ok": True,
                        "source": "library_cache",
                        "model_used": "saved_library",
                        "ai_error": "",
                        "cached": True,
                        "quota_saved": True,
                        "fitness_tier": tier,
                        "exercise": safe_cached,
                        "disclaimer_en": DISCLAIMER_EN,
                        "disclaimer_hi": DISCLAIMER_HI,
                    })
                    return

            u_ok, u_retry = _check_rate_limit(f"ai_user:{user['id']}", 20, 600)
            f_ok, f_retry = _check_rate_limit(f"ai_fam:{user['family_id']}", 40, 600)
            if not u_ok or not f_ok:
                conn.close()
                self._send_json({"error": f"AI limit reached. Try again in {max(u_retry, f_retry)}s."}, 429)
                return
            res = _generate_exercise_with_ai(profile, state, ex_name, goal_note, intensity_level=intensity_level)
            saved_ex = res["exercise"]
            saved_to_lib = False
            if not res.get("exercise_blocked") and saved_ex and not saved_ex.get("exercise_blocked"):
                persisted = _upsert_saved_exercise(
                    conn, saved_ex,
                    fitness_tier=res.get("fitness_tier", "gentle"),
                    family_id=user.get("family_id"),
                    user_id=user.get("id"),
                    source=res.get("source", "wellness_engine"),
                )
                if persisted:
                    saved_ex = persisted
                    saved_to_lib = True
                conn.commit()
            conn.close()
            payload_out = {
                "ok": True,
                "source": res["source"],
                "model_used": res["model_used"],
                "ai_error": res.get("ai_error", ""),
                "cached": False,
                "saved_to_library": saved_to_lib,
                "fitness_tier": res.get("fitness_tier", "gentle"),
                "exercise": saved_ex,
                "disclaimer_en": DISCLAIMER_EN,
                "disclaimer_hi": DISCLAIMER_HI,
            }
            if res.get("exercise_blocked"):
                payload_out["exercise_blocked"] = True
                payload_out["is_emergency"] = True
                payload_out["emergency_number"] = res.get("emergency_number", "112")
                payload_out["reason_en"] = res.get("reason_en", "")
                payload_out["reason_hi"] = res.get("reason_hi", "")
            self._send_json(payload_out)
            return

        # AI Plan Suggestion: POST /api/member/<id>/suggest-plan
        if path.startswith("/api/member/") and path.endswith("/suggest-plan"):
            try:
                mid = int(path.split("/")[3])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid member ID"}, 400)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            u_ok, u_retry = _check_rate_limit(f"ai_user:{user['id']}", 20, 600)
            f_ok, f_retry = _check_rate_limit(f"ai_fam:{user['family_id']}", 40, 600)
            if not u_ok or not f_ok:
                conn.close()
                self._send_json({"error": f"AI limit reached. Try again in {max(u_retry, f_retry)}s."}, 429)
                return
            plan_type = "meal" if str(data.get("plan_type") or "fitness").lower() == "meal" else "fitness"
            goal_note = str(data.get("goal_note") or "").strip()[:240]
            profile = _fetch_member(cur, mid)
            state = compute_member_state(conn, mid)
            if not profile or not state:
                conn.close()
                self._send_json({"error": "Member not found"}, 404)
                return
            _write_audit(conn, user, "plan_ai_suggest", target_type="member", target_id=str(mid), metadata={"plan_type": plan_type})
            conn.commit()
            conn.close()
            res = _suggest_plan_for_member(profile, state, plan_type=plan_type, goal_note=goal_note, intensity_level=str(data.get("intensity_level") or "auto"))
            payload_out = {
                "ok": True,
                "plan_type": plan_type,
                "source": res["source"],
                "model_used": res["model_used"],
                "ai_error": res.get("ai_error", ""),
                "fitness_tier": res.get("fitness_tier", "gentle"),
                "suggestion": res["suggestion"],
                "disclaimer_en": DISCLAIMER_EN,
                "disclaimer_hi": DISCLAIMER_HI,
            }
            if res.get("exercise_blocked"):
                payload_out["exercise_blocked"] = True
                payload_out["is_emergency"] = True
                payload_out["emergency_number"] = res.get("emergency_number", "112")
                payload_out["reason_en"] = res.get("reason_en", "")
                payload_out["reason_hi"] = res.get("reason_hi", "")
            self._send_json(payload_out)
            return

        # Assign Meal Plan: POST /api/member/<id>/meal-plan
        if path.startswith("/api/member/") and path.endswith("/meal-plan"):
            try:
                mid = int(path.split("/")[3])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid member ID"}, 400)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            raw_pid = str(data.get("plan_id") or "").strip()
            tpl_match = next((p for p in MEAL_PLAN_TEMPLATES if p["id"] == raw_pid), None)
            plan_id = raw_pid if raw_pid in ("custom", "ai_suggested") else (tpl_match["id"] if tpl_match else MEAL_PLAN_TEMPLATES[0]["id"])
            tpl = tpl_match or MEAL_PLAN_TEMPLATES[0]
            requires_confirm = bool(tpl.get("is_medical_condition")) or plan_id in ("custom", "ai_suggested")
            if requires_confirm and not data.get("clinician_confirmed"):
                conn.close()
                self._send_json({"error": "Please confirm you will check this plan with the parent's doctor or dietitian."}, 400)
                return
            slots = _sanitize_meal_slots(data.get("slots"), tpl["slots"])
            note_en = _apply_medical_safety_text(str(data.get("caregiver_note_en") or "")[:240], "en")
            note_hi = _apply_medical_safety_text(str(data.get("caregiver_note_hi") or note_en)[:240], "hi")
            p_en = _apply_medical_safety_text(str(data.get("plan_name_en") or tpl["name_en"]).strip()[:100], "en")
            p_hi = _apply_medical_safety_text(str(data.get("plan_name_hi") or (p_en if plan_id in ("custom", "ai_suggested") else tpl["name_hi"])).strip()[:100], "hi")
            cur.execute("""
                INSERT OR REPLACE INTO assigned_meal_plans
                (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (mid, plan_id, p_en, p_hi, user["full_name"].split()[0], json.dumps(slots), note_en, note_hi))
            cur.execute("""
                INSERT INTO plan_assignment_logs (member_id, plan_type, plan_id, plan_name, assigned_by_user_id, assigned_by_name, clinician_confirmed, confirmed_at)
                VALUES (?, 'meal', ?, ?, ?, ?, ?, ?)
            """, (mid, plan_id, p_en, user["id"], user["full_name"], 1 if data.get("clinician_confirmed") else 0, _utc_now_str()))
            phase_e.record_plan_version(conn, user["family_id"], mid, "meal", plan_id, p_en, user, note_en, {"slots": slots})
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True, "plan_id": plan_id, "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI})
            return

        # Assign Fitness Plan: POST /api/member/<id>/fitness-plan
        if path.startswith("/api/member/") and path.endswith("/fitness-plan"):
            try:
                mid = int(path.split("/")[3])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid member ID"}, 400)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            raw_pid = str(data.get("plan_id") or "").strip()
            tpl_match = next((p for p in FITNESS_PLAN_TEMPLATES if p["id"] == raw_pid), None)
            plan_id = raw_pid if raw_pid in ("custom", "ai_suggested") else (tpl_match["id"] if tpl_match else FITNESS_PLAN_TEMPLATES[0]["id"])
            tpl = tpl_match or FITNESS_PLAN_TEMPLATES[0]
            requires_confirm = bool(tpl.get("is_medical_condition")) or plan_id in ("custom", "ai_suggested")
            if requires_confirm and not data.get("clinician_confirmed"):
                conn.close()
                self._send_json({"error": "Please confirm you will check this plan with the parent's doctor or dietitian."}, 400)
                return
            custom_exercises = _sanitize_custom_exercises(data.get("custom_exercises") or [], allow_override_ids=True)
            saved_lib_list = _get_all_library_exercises(conn, user.get("family_id"))
            saved_lib_ids = {e["id"] for e in saved_lib_list}
            builtin_ids = {e["id"] for e in EXERCISES_DATABASE}
            valid_ex_ids = saved_lib_ids | {c["id"] for c in custom_exercises}
            for ce in custom_exercises:
                # Only save genuinely new custom exercises; never duplicate built-in/existing library rows when tweaking sets/reps
                if ce["id"] not in builtin_ids and ce["id"] not in saved_lib_ids:
                    _upsert_saved_exercise(conn, ce, fitness_tier="gentle", family_id=user.get("family_id"), user_id=user.get("id"), source="plan_assigned")
            raw_ids = data.get("exercise_ids")
            if isinstance(raw_ids, list):
                ex_ids = []
                for eid in raw_ids:
                    if eid in valid_ex_ids and eid not in ex_ids:
                        ex_ids.append(eid)
            else:
                ex_ids = list(tpl["exercise_ids"])
            if not ex_ids:
                conn.close()
                self._send_json({"error": "Please keep at least one exercise in the routine."}, 400)
                return
            ex_ids_set = set(ex_ids)
            custom_exercises = [c for c in custom_exercises if c.get("id") in ex_ids_set]
            note_en = _apply_medical_safety_text(str(data.get("caregiver_note_en") or "")[:240], "en")
            note_hi = _apply_medical_safety_text(str(data.get("caregiver_note_hi") or note_en)[:240], "hi")
            p_en = _apply_medical_safety_text(str(data.get("plan_name_en") or tpl["name_en"]).strip()[:100], "en")
            p_hi = _apply_medical_safety_text(str(data.get("plan_name_hi") or (p_en if plan_id in ("custom", "ai_suggested") else tpl["name_hi"])).strip()[:100], "hi")
            cur.execute("""
                INSERT OR REPLACE INTO assigned_fitness_plans
                (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, custom_exercises_json, caregiver_note_en, caregiver_note_hi, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (mid, plan_id, p_en, p_hi, user["full_name"].split()[0], json.dumps(ex_ids), json.dumps(custom_exercises), note_en, note_hi))
            cur.execute("""
                INSERT INTO plan_assignment_logs (member_id, plan_type, plan_id, plan_name, assigned_by_user_id, assigned_by_name, clinician_confirmed, confirmed_at)
                VALUES (?, 'fitness', ?, ?, ?, ?, ?, ?)
            """, (mid, plan_id, p_en, user["id"], user["full_name"], 1 if data.get("clinician_confirmed") else 0, _utc_now_str()))
            phase_e.record_plan_version(conn, user["family_id"], mid, "fitness", plan_id, p_en, user, note_en, {"exercise_ids": ex_ids, "custom_exercises": custom_exercises})
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True, "plan_id": plan_id, "disclaimer_en": DISCLAIMER_EN, "disclaimer_hi": DISCLAIMER_HI})
            return

        # Configure Alert Thresholds: POST /api/member/<id>/thresholds
        if path.startswith("/api/member/") and path.endswith("/thresholds"):
            try:
                mid = int(path.split("/")[3])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid member ID"}, 400)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=True)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            if data.get("clinician_confirmed") is not True:
                conn.close()
                self._send_json({"error": "Please confirm these alert limits with the parent's doctor before saving."}, 400)
                return
            try:
                bp_sys_t = int(data.get("bp_sys_urgent", 180))
                bp_dia_t = int(data.get("bp_dia_urgent", 120))
                sg_low_t = int(data.get("sugar_low_urgent", 70))
                sg_high_t = int(data.get("sugar_high_urgent", 300))
                spo2_t = int(data.get("spo2_low_urgent", 92))
            except (ValueError, TypeError):
                conn.close()
                self._send_json({"error": "Alert threshold values must be valid whole numbers."}, 400)
                return
            if not (110 <= bp_sys_t <= 250) or not (70 <= bp_dia_t <= 160) or bp_sys_t <= bp_dia_t:
                conn.close()
                self._send_json({"error": "BP alert limits must be within 110–250 / 70–160 mmHg with systolic > diastolic."}, 400)
                return
            if not (40 <= sg_low_t <= 100) or not (150 <= sg_high_t <= 600) or sg_low_t >= sg_high_t:
                conn.close()
                self._send_json({"error": "Sugar alert limits must be within 40–100 (low) and 150–600 (high) mg/dL."}, 400)
                return
            if not (80 <= spo2_t <= 97):
                conn.close()
                self._send_json({"error": "SpO2 alert limit must be between 80% and 97%."}, 400)
                return
            cur.execute("""
                INSERT OR REPLACE INTO member_alert_thresholds
                (member_id, bp_sys_urgent, bp_dia_urgent, sugar_low_urgent, sugar_high_urgent, spo2_low_urgent, clinician_confirmed, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            """, (mid, bp_sys_t, bp_dia_t, sg_low_t, sg_high_t, spo2_t))
            _write_audit(conn, user, "alert_thresholds_updated", "member", mid, metadata={"bp_sys": bp_sys_t, "bp_dia": bp_dia_t, "sg_low": sg_low_t, "sg_high": sg_high_t, "spo2": spo2_t})
            conn.commit()
            conn.close()
            self._send_json({"success": True})
            return

        # 1-Tap Complete Assigned Meal Slot: POST /api/member/<id>/complete-plan-meal
        if path.startswith("/api/member/") and path.endswith("/complete-plan-meal"):
            try:
                mid = int(path.split("/")[3])
            except Exception:
                conn.close()
                self._send_json({"error": "Invalid member ID"}, 400)
                return
            ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
            if not ok:
                conn.close()
                self._send_json({"error": err_msg}, err_code)
                return
            slot_key = data.get("slot_key", "lunch")
            cur.execute("SELECT slots_json FROM assigned_meal_plans WHERE member_id = ?", (mid,))
            row = cur.fetchone()
            if not row:
                conn.close()
                self._send_json({"error": "No meal plan assigned"}, 404)
                return
            slots = json.loads(row[0])
            slot = slots.get(slot_key)
            if not slot:
                conn.close()
                self._send_json({"error": "Slot not found"}, 404)
                return
            profile = _fetch_member(cur, mid)
            norm = {"calories": slot.get("cal", 300), "protein": slot.get("p", 12), "carbs": slot.get("c", 40), "fat": slot.get("f", 8), "fiber": slot.get("fib", 5), "calcium": slot.get("ca", 180), "sodium": slot.get("na", 320), "potassium": slot.get("k", 350)}
            fq, gi = _score_meal_quality(norm, profile["ailments"])
            notes_en, notes_hi = _build_ailment_notes(norm, profile["ailments"])
            gc = _build_glucose_curve(108, norm["carbs"], norm["fiber"], norm["protein"], "diabetes" in profile["ailments"])
            cur.execute("""
                INSERT INTO member_meal_logs
                (member_id, log_date, meal_type, slot_key, dish_name_en, dish_name_hi, items_json,
                 calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
                 health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, image_path, data_source)
                VALUES (?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual')
            """, (mid, get_today_str(), slot_key, slot_key, slot["name_en"], slot["name_hi"],
                  norm["calories"], norm["protein"], norm["carbs"], norm["fat"], norm["fiber"], norm["calcium"], norm["sodium"], norm["potassium"],
                  json.dumps(notes_en), json.dumps(notes_hi), fq, gi, json.dumps(gc), slot.get("image", "/sample_foods/thali.jpg")))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        mid = self._resolve_member_id(conn, user, None, data.get("member_id"))
        if not mid:
            conn.close()
            self._send_json({"error": "No family member found"}, 404)
            return
        ok, err_msg, err_code = _verify_member_access(conn, user, mid, require_caregiver=False)
        if not ok:
            conn.close()
            self._send_json({"error": err_msg}, err_code)
            return
        profile = _fetch_member(cur, mid)

        if path == "/api/analyze-food":
            u_ok, u_retry = _check_rate_limit(f"ai_user:{user['id']}", 20, 600)
            f_ok, f_retry = _check_rate_limit(f"ai_fam:{user['family_id']}", 40, 600)
            if not u_ok or not f_ok:
                conn.close()
                self._send_json({"error": "Rate limit reached. Please wait a few minutes.", "retry_after_seconds": max(u_retry, f_retry)}, 429)
                return
            if _is_flag_enabled(conn, "billing") and data.get("image_base64"):
                quota = has_entitlement(conn, user["family_id"], "food_ai_per_month")
                q_lim = int(quota) if quota is not None else 20
                used = phase_c.get_food_ai_usage_month(conn, user["family_id"])
                if used >= q_lim:
                    conn.close()
                    self._send_json({
                        "quota_reached": True,
                        "used": used,
                        "quota": q_lim,
                        "dish_name_en": "Monthly photo AI allowance reached",
                        "dish_name_hi": "इस महीने की फ़ोटो AI सीमा पूरी हो गई",
                        "glycemic_impact": "moderate",
                        "food_quality_score": 0,
                        "totals": {"calories": 0, "protein": 0, "carbs": 0, "fat": 0, "fiber": 0, "calcium": 0, "sodium": 0},
                        "health_notes_en": [f"You have used {used} of {q_lim} photo AI checks this month. You can still type meals or tap Popular plates for free, or upgrade to Family for 300/month."],
                        "health_notes_hi": [f"आपने इस महीने {q_lim} में से {used} फ़ोटो AI जांच उपयोग कर ली हैं। आप भोजन लिखकर या लोकप्रिय थाली से निःशुल्क दर्ज कर सकते हैं।"],
                        "glucose_curve": [],
                        "data_source": "manual",
                        "disclaimer_en": DISCLAIMER_EN,
                        "disclaimer_hi": DISCLAIMER_HI,
                    })
                    return
                phase_c.record_food_ai_usage(conn, user["family_id"], mid, user["id"])
            res = analyze_food_input(data, profile)
            conn.close()
            self._send_json(res)
            return

        if path == "/api/log-meal":
            tot = data.get("totals", {})
            src = data.get("data_source") if data.get("data_source") in ("manual", "photo_ai", "demo_simulated") else "manual"
            gc = data.get("glucose_curve") or _build_glucose_curve(108, tot.get("carbs", 35), tot.get("fiber", 5), tot.get("protein", 12), "diabetes" in profile["ailments"])
            cur.execute("""
                INSERT INTO member_meal_logs
                (member_id, log_date, meal_type, slot_key, dish_name_en, dish_name_hi, items_json,
                 calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
                 health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, image_path, data_source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, get_today_str(), data.get("meal_type", "lunch"), data.get("slot_key"),
                  data.get("dish_name_en") or "Home Meal", data.get("dish_name_hi") or "घरेलू भोजन",
                  json.dumps(data.get("items", [])),
                  tot.get("calories", 0), tot.get("protein", 0), tot.get("carbs", 0), tot.get("fat", 0),
                  tot.get("fiber", 0), tot.get("calcium", 0), tot.get("sodium", 0), tot.get("potassium", 0),
                  json.dumps(data.get("health_notes_en", [])), json.dumps(data.get("health_notes_hi", [])),
                  int(data.get("food_quality_score", 84)), data.get("glycemic_impact", "low"),
                  json.dumps(gc), data.get("image", "/sample_foods/thali.jpg"), src))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        if path == "/api/clear-today":
            cur.execute("DELETE FROM member_meal_logs WHERE member_id = ? AND log_date = ?", (mid, get_today_str()))
            conn.commit()
            conn.close()
            self._send_json({"success": True})
            return

        if path == "/api/log-workout":
            ex_id = data.get("exercise_id")
            ex = next((e for e in _get_all_library_exercises(conn, user.get("family_id")) if e["id"] == ex_id), None)
            if not ex and ex_id:
                try:
                    cur.execute("SELECT COALESCE(custom_exercises_json, '[]') FROM assigned_fitness_plans WHERE member_id = ?", (mid,))
                    crow = cur.fetchone()
                    if crow and crow[0]:
                        ex = next((c for c in json.loads(crow[0]) if isinstance(c, dict) and c.get("id") == ex_id), None)
                except Exception:
                    ex = None
            cur.execute("""
                INSERT INTO member_workout_logs
                (member_id, log_date, exercise_id, name_en, name_hi, category_en, category_hi, workout_type, duration_minutes, strain_added, calories_burned)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, get_today_str(), ex_id,
                  data.get("name_en") or (ex["name_en"] if ex else "Gentle Exercise"),
                  data.get("name_hi") or (ex["name_hi"] if ex else "हल्का व्यायाम"),
                  data.get("category_en") or (ex["category_en"] if ex else "Wellness"),
                  data.get("category_hi") or (ex["category_hi"] if ex else "स्वास्थ्य"),
                  data.get("workout_type") or (ex["workout_type"] if ex else "strength"),
                  float(data.get("duration_minutes") or (round(ex["timer_seconds"] / 60.0, 1) if ex else 10)),
                  float(data.get("strain_added") or (ex["strain_points"] if ex else 10)),
                  float(data.get("calories_burned") or (ex["calories_burned"] if ex else 35))))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        if path == "/api/log-water":
            delta = int(data.get("delta", 1))
            today_str = get_today_str()
            cur.execute("INSERT OR IGNORE INTO member_daily_metrics (member_id, log_date, water_glasses) VALUES (?, ?, 0)", (mid, today_str))
            cur.execute("SELECT water_glasses FROM member_daily_metrics WHERE member_id = ? AND log_date = ?", (mid, today_str))
            row = cur.fetchone()
            nw = max(0, min(20, (int(row[0]) if (row and row[0] is not None) else 0) + delta))
            cur.execute("UPDATE member_daily_metrics SET water_glasses = ? WHERE member_id = ? AND log_date = ?", (nw, mid, today_str))
            cur.execute("SELECT habits_json FROM member_journal_entries WHERE member_id = ? AND log_date = ?", (mid, today_str))
            jr = cur.fetchone()
            hm = json.loads(jr[0]) if (jr and jr[0]) else {}
            hm["hydration_goal"] = nw >= profile["water_goal_glasses"]
            cur.execute("INSERT OR REPLACE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes, updated_at) VALUES (?, ?, ?, COALESCE((SELECT mood FROM member_journal_entries WHERE member_id=? AND log_date=?), 4), COALESCE((SELECT joint_pain_level FROM member_journal_entries WHERE member_id=? AND log_date=?), 2), COALESCE((SELECT notes FROM member_journal_entries WHERE member_id=? AND log_date=?), ''), CURRENT_TIMESTAMP)",
                        (mid, today_str, json.dumps(hm), mid, today_str, mid, today_str, mid, today_str))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True, "water_glasses": nw})
            return

        if path == "/api/journal":
            today_str = get_today_str()
            if "sleep_hours" in data:
                try:
                    sh = float(data["sleep_hours"])
                    sq = int(data.get("sleep_quality", 80))
                    nm = int(data.get("nap_minutes", 0))
                except (ValueError, TypeError):
                    conn.close()
                    self._send_json({"error": "Invalid sleep values."}, 400)
                    return
                if not (0 <= sh <= 24) or not (0 <= sq <= 100) or not (0 <= nm <= 360):
                    conn.close()
                    self._send_json({"error": "Sleep hours must be 0–24, quality 0–100, nap 0–360 mins."}, 400)
                    return
                cur.execute("INSERT OR IGNORE INTO member_daily_metrics (member_id, log_date, water_glasses) VALUES (?, ?, 0)", (mid, today_str))
                cur.execute("UPDATE member_daily_metrics SET sleep_hours = ?, sleep_quality = ?, nap_minutes = ? WHERE member_id = ? AND log_date = ?",
                            (sh, sq, nm, mid, today_str))
            cur.execute("SELECT habits_json, mood, joint_pain_level, notes FROM member_journal_entries WHERE member_id = ? AND log_date = ?", (mid, today_str))
            jr = cur.fetchone()
            prev_h = json.loads(jr[0]) if (jr and jr[0]) else {}
            merged_h = data.get("habits") if isinstance(data.get("habits"), dict) else prev_h
            if data.get("toggle_habit"):
                merged_h[data["toggle_habit"]] = not bool(merged_h.get(data["toggle_habit"]))
            merged_notes = str(data["notes"] if "notes" in data else (jr[3] if jr else ""))[:1000]
            try:
                mood_v = int(data.get("mood", jr[1] if jr else 4))
                pain_v = int(data.get("joint_pain_level", jr[2] if jr else 2))
            except (ValueError, TypeError):
                conn.close()
                self._send_json({"error": "Invalid mood or pain level."}, 400)
                return
            if not (1 <= mood_v <= 5) or not (1 <= pain_v <= 5):
                conn.close()
                self._send_json({"error": "Mood and joint pain must be between 1 and 5."}, 400)
                return
            cur.execute("INSERT OR REPLACE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes, updated_at) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                        (mid, today_str, json.dumps(merged_h), mood_v, pain_v, merged_notes))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True, "habits": merged_h})
            return

        if path == "/api/vitals":
            def _parse_opt_num(key, as_float=False):
                raw = data.get(key)
                if raw in (None, ""):
                    return None, None
                if isinstance(raw, bool):
                    return None, f"Invalid number for {key}."
                try:
                    val = float(raw)
                except (ValueError, TypeError):
                    return None, f"Invalid number for {key}. Please enter digits only."
                if math.isnan(val) or math.isinf(val):
                    return None, f"Invalid number for {key}."
                if as_float:
                    return val, None
                if val != int(val):
                    return val, None
                return int(val), None

            errs = []
            bps, e = _parse_opt_num("bp_systolic")
            if e: errs.append(e)
            bpd, e = _parse_opt_num("bp_diastolic")
            if e: errs.append(e)
            fbs_raw, e = _parse_opt_num("blood_sugar_fasting", as_float=True)
            if e: errs.append(e)
            ppbs_raw, e = _parse_opt_num("blood_sugar_pp", as_float=True)
            if e: errs.append(e)
            rhr, e = _parse_opt_num("resting_hr")
            if e: errs.append(e)
            spo2, e = _parse_opt_num("spo2")
            if e: errs.append(e)
            hrv, e = _parse_opt_num("hrv_ms")
            if e: errs.append(e)
            rr, e = _parse_opt_num("resp_rate", as_float=True)
            if e: errs.append(e)
            wt, e = _parse_opt_num("weight_kg", as_float=True)
            if e: errs.append(e)

            if errs:
                conn.close()
                self._send_json({"error": errs[0], "error_hi": "कृपया केवल मान्य संख्या दर्ज करें।"}, 400)
                return

            has_any_vital = any(v is not None for v in (bps, bpd, fbs_raw, ppbs_raw, rhr, spo2, hrv, rr, wt))
            if not has_any_vital:
                conn.close()
                self._send_json({"error": "Please enter at least one vital reading.", "error_hi": "कृपया कम से कम एक मानक दर्ज करें।"}, 400)
                return

            if (bps is None) != (bpd is None):
                conn.close()
                self._send_json({"error": "Please enter both systolic (top) and diastolic (bottom) BP numbers.", "error_hi": "कृपया बीपी के दोनों अंक (ऊपरी और निचला) दर्ज करें।"}, 400)
                return

            if bps is not None and bpd is not None:
                if isinstance(bps, float) or isinstance(bpd, float) or not (50 <= bps <= 300) or not (30 <= bpd <= 200) or bps <= bpd:
                    conn.close()
                    self._send_json({"error": "Blood pressure must be between 50–300 / 30–200 mmHg with top number greater than bottom number.", "error_hi": "रक्तचाप 50–300 / 30–200 mmHg के बीच होना चाहिए और ऊपरी अंक निचले से बड़ा हो।"}, 400)
                    return

            # Glucose unit handling (mg/dL vs mmol/L) — prevent 7.2 mmol/L -> 7 mg/dL trap
            g_unit = str(data.get("glucose_unit") or profile.get("glucose_unit") or "mg_dl").strip().lower()
            if g_unit not in ("mg_dl", "mmol_l"):
                conn.close()
                self._send_json({"error": "Invalid glucose_unit. Use 'mg_dl' or 'mmol_l'."}, 400)
                return
            converted_from_mmol = False
            def _normalize_glucose(raw_g, label_en):
                nonlocal converted_from_mmol
                if raw_g is None:
                    return None, None
                if g_unit == "mmol_l":
                    if not (1.5 <= raw_g <= 35.0):
                        return None, {"error": f"{label_en} in mmol/L must be between 1.5 and 35.0."}
                    converted_from_mmol = True
                    return int(round(raw_g * 18.0182)), None
                # mg/dL selected — reject decimal or plausible mmol/L (<25) to stop false 112 alerts
                if (raw_g != int(raw_g)) or (0 < raw_g < 25):
                    return None, {
                        "error": f"{label_en} value {raw_g} looks like mmol/L, not mg/dL. Please confirm unit (mg/dL vs mmol/L).",
                        "error_hi": f"{label_en} का मान {raw_g} mmol/L जैसा लग रहा है। कृपया इकाई (mg/dL या mmol/L) की पुष्टि करें।",
                        "code": "possible_mmol_unit_trap",
                    }
                if not (25 <= raw_g <= 700):
                    return None, {"error": f"{label_en} in mg/dL must be between 25 and 700."}
                return int(raw_g), None

            fbs, gerr = _normalize_glucose(fbs_raw, "Fasting sugar")
            if gerr:
                conn.close()
                self._send_json(gerr, 400)
                return
            ppbs, gerr = _normalize_glucose(ppbs_raw, "Post-meal sugar")
            if gerr:
                conn.close()
                self._send_json(gerr, 400)
                return

            if rhr is not None and (isinstance(rhr, float) or not (25 <= rhr <= 240)):
                conn.close()
                self._send_json({"error": "Resting heart rate must be between 25 and 240 bpm."}, 400)
                return
            if spo2 is not None and (isinstance(spo2, float) or not (50 <= spo2 <= 100)):
                conn.close()
                self._send_json({"error": "SpO2 must be between 50% and 100%."}, 400)
                return
            if hrv is not None and (isinstance(hrv, float) or not (1 <= hrv <= 300)):
                conn.close()
                self._send_json({"error": "HRV must be between 1 and 300 ms."}, 400)
                return
            if rr is not None and not (4 <= rr <= 60):
                conn.close()
                self._send_json({"error": "Respiratory rate must be between 4 and 60 breaths/min."}, 400)
                return
            if wt is not None and not (20 <= wt <= 300):
                conn.close()
                self._send_json({"error": "Weight must be between 20 and 300 kg."}, 400)
                return

            today_str = get_today_str()
            wt_store = float(wt) if wt is not None else profile["weight_kg"]
            src = "demo_simulated" if profile.get("is_demo") else "manual"
            cur.execute("""
                INSERT INTO member_vitals_logs (member_id, log_date, bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp, resting_hr, hrv_ms, resp_rate, spo2, weight_kg, data_source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, today_str, bps, bpd, fbs, ppbs, rhr, hrv, rr, spo2, wt_store, src))
            cur.execute("INSERT OR IGNORE INTO member_daily_metrics (member_id, log_date, water_glasses) VALUES (?, ?, 0)", (mid, today_str))
            if rhr is not None or hrv is not None or rr is not None or spo2 is not None:
                cur.execute("""
                    UPDATE member_daily_metrics
                    SET resting_hr = COALESCE(?, resting_hr), hrv_ms = COALESCE(?, hrv_ms),
                        resp_rate = COALESCE(?, resp_rate), spo2 = COALESCE(?, spo2)
                    WHERE member_id = ? AND log_date = ?
                """, (rhr, hrv, rr, spo2, mid, today_str))
            cur.execute("UPDATE family_members SET weight_kg = ?, last_sync_at = ? WHERE id = ?", (wt_store, _now_ts(), mid))
            urgent_items = _evaluate_urgent_vitals(cur, mid, bps, bpd, fbs, ppbs, spo2)
            for u in urgent_items:
                _upsert_open_alert(cur, mid, "urgent", u["code"], u["message_en"], u["message_hi"], u["metric_value"])
            if _is_flag_enabled(conn, "alerts_v2"):
                phase_b.evaluate_member_alerts(conn, mid, user, _write_audit)
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({
                "success": True,
                "data_source": src,
                "glucose_unit_used": g_unit,
                "converted_from_mmol": converted_from_mmol,
                "urgent_alert": urgent_items[0] if urgent_items else None,
                "urgent_alerts": urgent_items,
            })
            return

        if path == "/api/wearable-sync":
            w_status = wearables.get_wearable_status(conn, mid)
            conn.close()
            if w_status.get("connected"):
                dev = next((d for d in w_status["devices"] if d["status"] == "connected"), {})
                self._send_json({
                    "success": True,
                    "connected": True,
                    "is_demo_simulated": False,
                    "data_source": dev.get("platform") or "wearable",
                    "source": dev.get("device_name") or dev.get("platform"),
                    "last_sync_at": dev.get("last_sync_at"),
                    "message_en": f"Connected to {dev.get('device_name') or 'wearable'}. Open the AarogyaMitr mobile app to push fresh Apple Health / Health Connect readings.",
                    "message_hi": f"{dev.get('device_name') or 'वॉच'} जुड़ा है। ताज़ा रीडिंग के लिए आरोग्यमित्र मोबाइल ऐप खोलें।",
                })
                return
            self._send_json({
                "success": True,
                "connected": False,
                "demo_only": False,
                "is_demo_simulated": False,
                "data_source": "manual",
                "source": "Manual entry (no watch connected)",
                "message_en": "No smartwatch connected yet. Apple HealthKit and Android Health Connect sync run through the native AarogyaMitr mobile app (/api/v1/wearables/sync). Use manual entry for live readings on web.",
                "message_hi": "अभी कोई स्मार्टवॉच जुड़ी नहीं है। एप्पल हेल्थ व एंड्रॉयड हेल्थ कनेक्ट सिंक नेटिव मोबाइल ऐप में चलता है। वेब पर मैनुअल प्रविष्टि का उपयोग करें।",
            })
            return

        if path == "/api/profile":
            try:
                p_age = int(data.get("age", profile["age"]))
                p_ht = float(data.get("height_cm", profile["height_cm"]))
                p_wt = float(data.get("weight_kg", profile["weight_kg"]))
                p_slp = float(data.get("sleep_goal_hours", profile["sleep_goal_hours"]))
                p_wat = int(data.get("water_goal_glasses", profile["water_goal_glasses"]))
            except (ValueError, TypeError):
                conn.close()
                self._send_json({"error": "Invalid numeric profile value."}, 400)
                return
            if not (1 <= p_age <= 120) or not (80 <= p_ht <= 250) or not (20 <= p_wt <= 300) or not (3 <= p_slp <= 14) or not (1 <= p_wat <= 20):
                conn.close()
                self._send_json({"error": "Profile values out of safe range (age 1–120, height 80–250 cm, weight 20–300 kg, sleep 3–14 h, water 1–20 glasses)."}, 400)
                return
            g_unit = str(data.get("glucose_unit") or profile.get("glucose_unit") or "mg_dl").strip().lower()
            if g_unit not in ("mg_dl", "mmol_l"):
                g_unit = "mg_dl"
            p_name = str(data.get("name", profile["name"]) or profile["name"]).strip()[:80]
            p_sex = "male" if str(data.get("sex", profile["sex"])).lower() == "male" else "female"
            p_act = str(data.get("activity_level", profile["activity_level"])).strip().lower()
            if p_act not in ("sedentary", "light", "moderate", "active"):
                p_act = profile["activity_level"] or "light"
            p_diet = str(data.get("dietary_preference", profile["dietary_preference"]) or "vegetarian").strip()[:40]
            p_ail = data.get("ailments", profile["ailments"])
            if not isinstance(p_ail, list):
                p_ail = profile["ailments"]
            p_allergy = str(data.get("food_allergies", profile.get("food_allergies") or "") or "").strip()[:300]
            p_cuisine = str(data.get("regional_cuisine", profile.get("regional_cuisine") or "") or "").strip()[:80]
            p_mob = str(data.get("mobility_limits", profile.get("mobility_limits") or "") or "").strip()[:300]
            cur.execute("""
                UPDATE family_members SET
                    name = ?, age = ?, sex = ?, height_cm = ?, weight_kg = ?,
                    activity_level = ?, dietary_preference = ?, ailments = ?,
                    sleep_goal_hours = ?, water_goal_glasses = ?, glucose_unit = ?,
                    food_allergies = ?, regional_cuisine = ?, mobility_limits = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (
                p_name, p_age, p_sex, p_ht, p_wt,
                p_act, p_diet, json.dumps(p_ail),
                p_slp, p_wat, g_unit,
                p_allergy, p_cuisine, p_mob,
                mid,
            ))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        if path == "/api/coach":
            u_ok, u_retry = _check_rate_limit(f"ai_user:{user['id']}", 20, 600)
            f_ok, f_retry = _check_rate_limit(f"ai_fam:{user['family_id']}", 40, 600)
            if not u_ok or not f_ok:
                conn.close()
                self._send_json({"error": "Rate limit reached. Please wait a few minutes.", "retry_after_seconds": max(u_retry, f_retry)}, 429)
                return
            state = compute_member_state(conn, mid)
            lang = data.get("lang") or "en"
            reply = generate_coach_reply(data.get("question", ""), lang, state, profile)
            if reply.get("source") in ("safety_refusal", "emergency_guidance"):
                _write_audit(conn, user, "ai_safety_refusal", target_type="coach", target_id=str(mid), reason=reply["source"], metadata={"reason": reply["source"]})
                conn.commit()
            conn.close()
            self._send_json(reply)
            return

        conn.close()
        self._send_json({"error": "Not found"}, 404)


def run_server():
    init_db()
    start_background_regulator()
    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), AarogyaRequestHandler)
    print(f"AarogyaMitr 4.2.1-accurate-exercise-visuals (Accurate Bevel Visuals + AI Image Discovery) live on http://0.0.0.0:{PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    run_server()
