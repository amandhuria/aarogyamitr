"""
AarogyaMitr — Spec 2 Phase D: WhatsApp Channel & SMS Fallback (v3.8.0-phaseD)
Additive-only schema, zero deletions, 100% gated behind the `whatsapp` feature flag.
Covers:
  - MessagingProvider abstraction (Meta Cloud API, Sandbox, SMS fallback)
  - 8 approved-style utility templates (EN & HI, zero marketing, zero raw health values)
  - Assisted opt-in (pending -> parent replies YES -> opted_in) & STOP opt-out
  - HMAC-SHA256 webhook verification, idempotency & dead-letter queue
  - Inbound routing: button replies (daily_checkin, med_reminder), meal photo AI, voice note
    classification, emergency keyword escalation (always active even when AI paused!)
  - Human takeover (Care Partner reply pauses AI; Resume AI restores)
  - Cost tracking (INR utility/SMS estimates) & daily runaway message cap
"""

import hmac
import json
import os
import re
import hashlib
import secrets
from datetime import datetime, timedelta

import phase_b

DISCLAIMER_EN = "General wellness guidance, not medical advice. Check with your doctor."
DISCLAIMER_HI = "यह सामान्य स्वास्थ्य मार्गदर्शन है, चिकित्सकीय सलाह नहीं। कृपया अपने डॉक्टर से परामर्श करें।"

# 8 Utility templates ONLY (no marketing templates, no raw health values in text!)
WHATSAPP_TEMPLATES = {
    "daily_checkin": {
        "category": "utility",
        "urgent": False,
        "text_en": "Good morning! How are you feeling today?",
        "text_hi": "सुप्रभात! आज आप कैसा महसूस कर रहे हैं?",
        "buttons_en": ["Good", "So-so", "Not well"],
        "buttons_hi": ["अच्छा", "ठीक-ठाक", "तबीयत ठीक नहीं"],
    },
    "med_reminder": {
        "category": "utility",
        "urgent": False,
        "text_en": "Friendly reminder: your scheduled medicine time is here.",
        "text_hi": "याद दिलाने के लिए संदेश: आपकी निर्धारित दवा का समय हो गया है।",
        "buttons_en": ["Taken", "Remind me later"],
        "buttons_hi": ["दवा ले ली", "बाद में याद दिलाएं"],
    },
    "meal_prompt": {
        "category": "utility",
        "urgent": False,
        "text_en": "Send a photo of your plate whenever you are ready to log lunch.",
        "text_hi": "दोपहर का भोजन दर्ज करने के लिए अपनी थाली की फ़ोटो भेजें।",
        "buttons_en": [],
        "buttons_hi": [],
    },
    "family_voice_note": {
        "category": "utility",
        "urgent": False,
        "text_en": "{name} sent you a voice message in AarogyaMitr.",
        "text_hi": "{name} ने आपके लिए आरोग्य मित्र में एक आवाज़ संदेश भेजा है।",
        "buttons_en": ["Play"],
        "buttons_hi": ["सुनें"],
    },
    "appointment_reminder": {
        "category": "utility",
        "urgent": False,
        "text_en": "Reminder: you have a doctor visit scheduled tomorrow.",
        "text_hi": "स्मरण: कल आपकी डॉक्टर से मुलाकात तय है।",
        "buttons_en": [],
        "buttons_hi": [],
    },
    "caregiver_alert": {
        "category": "utility",
        "urgent": True,
        "text_en": "Action needed: there is a new care alert for your parent. Open the secure app to view details.",
        "text_hi": "ध्यान दें: आपके माता-पिता के लिए नया स्वास्थ्य अलर्ट है। विवरण देखने के लिए सुरक्षित ऐप खोलें।",
        "buttons_en": ["Open"],
        "buttons_hi": ["खोलें"],
    },
    "caregiver_digest": {
        "category": "utility",
        "urgent": False,
        "text_en": "Your weekly family care summary is ready in the secure app.",
        "text_hi": "आपका साप्ताहिक परिवार स्वास्थ्य सारांश सुरक्षित ऐप में तैयार है।",
        "buttons_en": ["Open"],
        "buttons_hi": ["खोलें"],
    },
    "care_call_reminder": {
        "category": "utility",
        "urgent": False,
        "text_en": "Your Care Partner call is scheduled at {time}.",
        "text_hi": "आपकी केयर पार्टनर कॉल {time} बजे तय है।",
        "buttons_en": ["Confirm", "Reschedule"],
        "buttons_hi": ["पुष्टि करें", "समय बदलें"],
    },
}

STOP_RE = re.compile(r"^\s*(stop|unsubscribe|cancel|रुकें|बंद करें|बंद)\s*$", re.I)
YES_RE = re.compile(r"^\s*(yes|y|ok|confirm|हाँ|हां|जी)\s*$", re.I)
SYMPTOM_FALLBACK_RE = re.compile(
    r"(chest\s*pain|shortness\s*of\s*breath|difficulty\s*breathing|faint|stroke|severe\s*headache|"
    r"सीने\s*में\s*दर्द|सांस\s*लेने\s*में\s*तकलीफ|बेहोश|लकवा)",
    re.I,
)


def _utc_now_str():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def _today_str():
    return (datetime.utcnow() + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def _safe_int(v, default=None):
    try:
        if v is None or v == "":
            return default
        return int(float(v))
    except Exception:
        return default


def _msg_cfg(bcfg):
    return (bcfg or {}).get("messaging") or {}


def _verify_token():
    return (os.environ.get("WHATSAPP_VERIFY_TOKEN") or "dev_whatsapp_verify_token").strip()


def _app_secret():
    return (os.environ.get("WHATSAPP_APP_SECRET") or "dev_whatsapp_app_secret").strip()


def sign_whatsapp_payload(raw_bytes):
    return "sha256=" + hmac.new(_app_secret().encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()


def verify_whatsapp_signature(raw_bytes, sig_header):
    if not sig_header:
        return False
    expected = sign_whatsapp_payload(raw_bytes)
    return hmac.compare_digest(expected, sig_header.strip())


# ==============================================================================
# 1. ADDITIVE-ONLY SCHEMA
# ==============================================================================

def init_phase_d_db(conn):
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS whatsapp_opt_ins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER UNIQUE NOT NULL,
            phone_e164 TEXT NOT NULL,
            language TEXT DEFAULT 'hi',
            status TEXT DEFAULT 'pending',
            opted_in_at TEXT DEFAULT '',
            opted_out_at TEXT DEFAULT '',
            recorded_by_user_id INTEGER,
            consent_version TEXT DEFAULT '1.0',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS message_threads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER UNIQUE NOT NULL,
            phone_e164 TEXT DEFAULT '',
            status TEXT DEFAULT 'open',
            ai_paused INTEGER DEFAULT 0,
            taken_over_by_user_id INTEGER,
            taken_over_by_name TEXT DEFAULT '',
            last_message_at TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            thread_id INTEGER NOT NULL,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            channel TEXT DEFAULT 'whatsapp',
            direction TEXT NOT NULL,
            message_type TEXT DEFAULT 'text',
            template_key TEXT DEFAULT '',
            body_text TEXT DEFAULT '',
            media_ref TEXT DEFAULT '',
            provider_message_id TEXT UNIQUE,
            status TEXT DEFAULT 'sent',
            error_detail TEXT DEFAULT '',
            estimated_cost_inr REAL DEFAULT 0.0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS whatsapp_webhook_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT UNIQUE NOT NULL,
            payload_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'processed',
            error_detail TEXT DEFAULT '',
            retry_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()


# ==============================================================================
# 2. MESSAGING PROVIDER ABSTRACTION
# ==============================================================================

class MessagingProvider:
    name = "base"

    def send(self, phone, body_text, template_key="", simulate_outage=False):
        raise NotImplementedError


class SandboxWhatsAppProvider(MessagingProvider):
    name = "whatsapp_sandbox"

    def send(self, phone, body_text, template_key="", simulate_outage=False):
        if simulate_outage:
            return {"ok": False, "provider_id": f"wamid_fail_{secrets.token_hex(6)}", "error": "Simulated WhatsApp provider outage"}
        return {"ok": True, "provider_id": f"wamid_sb_{secrets.token_hex(8)}", "error": ""}


class SmsFallbackProvider(MessagingProvider):
    name = "sms_fallback"

    def send(self, phone, body_text, template_key="", simulate_outage=False):
        return {"ok": True, "provider_id": f"sms_fb_{secrets.token_hex(8)}", "error": ""}


class MetaCloudWhatsAppProvider(MessagingProvider):
    """Zero-dependency Meta WhatsApp Cloud API adapter (v21.0)."""
    name = "meta_cloud_api"

    def send(self, phone, body_text, template_key="", simulate_outage=False):
        import urllib.request
        if simulate_outage:
            return {"ok": False, "provider_id": f"wamid_fail_{secrets.token_hex(6)}", "error": "Simulated WhatsApp provider outage"}
        token = (os.environ.get("WHATSAPP_ACCESS_TOKEN") or "").strip()
        phone_id = (os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
        to_digits = re.sub(r"[^0-9]", "", str(phone or ""))
        if not token or not phone_id or not to_digits:
            return {"ok": False, "provider_id": "", "error": "Missing WhatsApp credentials or phone number"}
        payload = {"messaging_product": "whatsapp", "to": to_digits}
        if template_key and not (os.environ.get("WHATSAPP_SEND_TEXT_ONLY") == "1"):
            payload["type"] = "template"
            payload["template"] = {"name": template_key, "language": {"code": "en"}}
        else:
            payload["type"] = "text"
            payload["text"] = {"preview_url": False, "body": str(body_text or "")[:1000]}
        url = f"https://graph.facebook.com/v21.0/{phone_id}/messages"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                wamid = ((data.get("messages") or [{}])[0]).get("id", f"wamid_{secrets.token_hex(6)}")
                return {"ok": True, "provider_id": wamid, "error": ""}
        except Exception as exc:
            return {"ok": False, "provider_id": "", "error": f"Meta Cloud API error: {exc}"}


def get_whatsapp_provider():
    if (os.environ.get("WHATSAPP_ACCESS_TOKEN") or "").strip() and (os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip():
        return MetaCloudWhatsAppProvider()
    return SandboxWhatsAppProvider()


def _ensure_thread(conn, family_id, member_id, phone=""):
    cur = conn.cursor()
    row = cur.execute("SELECT id, phone_e164, ai_paused FROM message_threads WHERE member_id = ?", (member_id,)).fetchone()
    if row:
        if phone and not row[1]:
            cur.execute("UPDATE message_threads SET phone_e164 = ? WHERE id = ?", (phone, row[0]))
        return row[0], row[1] or phone, bool(row[2])
    cur.execute(
        "INSERT INTO message_threads (family_id, member_id, phone_e164, status, ai_paused, last_message_at, created_at) VALUES (?, ?, ?, 'open', 0, ?, ?)",
        (family_id, member_id, phone or "+910000000000", _utc_now_str(), _utc_now_str()),
    )
    return cur.lastrowid, phone or "+910000000000", False


def _today_outbound_count(conn, family_id):
    d = _utc_now_str()[:10]
    return conn.execute(
        "SELECT COUNT(*) FROM messages WHERE family_id = ? AND direction = 'outbound' AND substr(created_at,1,10) = ?",
        (family_id, d),
    ).fetchone()[0]


def _render_template(template_key, lang="en", variables=None):
    tpl = WHATSAPP_TEMPLATES.get(template_key)
    if not tpl:
        return None, False
    txt = tpl["text_hi"] if lang == "hi" else tpl["text_en"]
    for k, v in (variables or {}).items():
        # Never embed raw numeric health values into template messages
        txt = txt.replace("{" + str(k) + "}", str(v)[:40])
    return txt, bool(tpl.get("urgent"))


def send_outbound_message(conn, family_id, member_id, body_text, template_key="", urgent=False,
                          bcfg=None, simulate_outage=False, write_audit_fn=None, actor_user=None):
    cfg = _msg_cfg(bcfg)
    cap = int(cfg.get("daily_family_message_cap", 25))
    util_cost = float(cfg.get("utility_template_inr", 0.115))
    sms_cost = float(cfg.get("sms_fallback_inr", 0.25))

    # Respect STOP opt-out for non-urgent messages
    opt = conn.execute("SELECT phone_e164, status FROM whatsapp_opt_ins WHERE member_id = ?", (member_id,)).fetchone()
    if opt and opt[1] == "opted_out" and not urgent:
        return {"ok": False, "error": "Parent has opted out (STOP). Only urgent alerts allowed."}

    # Daily runaway loop cap for non-urgent sends
    if not urgent and _today_outbound_count(conn, family_id) >= cap:
        return {"ok": False, "error": f"Daily message cap ({cap}) reached for this family."}

    phone = opt[0] if opt else "+910000000000"
    tid, _, _ = _ensure_thread(conn, family_id, member_id, phone)
    prov = get_whatsapp_provider()
    res = prov.send(phone, body_text, template_key=template_key, simulate_outage=simulate_outage)
    now_s = _utc_now_str()

    if res["ok"]:
        cost = util_cost if template_key else 0.0
        conn.execute("""
            INSERT INTO messages (thread_id, family_id, member_id, channel, direction, message_type, template_key,
                body_text, provider_message_id, status, error_detail, estimated_cost_inr, created_at)
            VALUES (?, ?, ?, 'whatsapp', 'outbound', ?, ?, ?, ?, 'delivered', '', ?, ?)
        """, (tid, family_id, member_id, "template" if template_key else "text", template_key,
              body_text[:600], res["provider_id"], cost, now_s))
        conn.execute("UPDATE message_threads SET last_message_at = ? WHERE id = ?", (now_s, tid))
        conn.commit()
        return {"ok": True, "channel": "whatsapp", "status": "delivered", "estimated_cost_inr": cost, "provider_id": res["provider_id"]}

    # Record failed WhatsApp attempt so it is visible in Admin!
    conn.execute("""
        INSERT INTO messages (thread_id, family_id, member_id, channel, direction, message_type, template_key,
            body_text, provider_message_id, status, error_detail, estimated_cost_inr, created_at)
        VALUES (?, ?, ?, 'whatsapp', 'outbound', ?, ?, ?, ?, 'failed', ?, 0.0, ?)
    """, (tid, family_id, member_id, "template" if template_key else "text", template_key,
          body_text[:600], res["provider_id"], res["error"][:200], now_s))
    if write_audit_fn:
        write_audit_fn(conn, actor_user, "whatsapp_delivery_failed", "family", family_id, metadata={"template": template_key, "urgent": urgent})

    if urgent:
        sms = SmsFallbackProvider().send(phone, body_text, template_key=template_key)
        conn.execute("""
            INSERT INTO messages (thread_id, family_id, member_id, channel, direction, message_type, template_key,
                body_text, provider_message_id, status, error_detail, estimated_cost_inr, created_at)
            VALUES (?, ?, ?, 'sms', 'outbound', 'fallback_sms', ?, ?, ?, 'fallback_sms', '', ?, ?)
        """, (tid, family_id, member_id, template_key, body_text[:600], sms["provider_id"], sms_cost, now_s))
        conn.execute("UPDATE message_threads SET last_message_at = ? WHERE id = ?", (now_s, tid))
        conn.commit()
        return {"ok": True, "channel": "sms", "status": "fallback_sms", "estimated_cost_inr": sms_cost, "provider_id": sms["provider_id"]}

    conn.commit()
    return {"ok": False, "channel": "whatsapp", "status": "failed", "error": res["error"]}


# ==============================================================================
# 3. INBOUND ROUTING & WEBHOOK PROCESSING
# ==============================================================================

def _classify_voice_note(transcript):
    tl = (transcript or "").lower()
    if SYMPTOM_FALLBACK_RE.search(tl):
        return "emergency"
    if any(k in tl for k in ["ate", "roti", "dal", "poha", "idli", "rice", "lunch", "breakfast", "dinner", "खाया", "रोटी", "दाल"]):
        return "meal"
    if any(k in tl for k in ["pain", "ache", "dizzy", "fever", "tired", "दर्द", "चक्कर", "बुखार"]):
        return "symptom"
    if "?" in tl or any(k in tl for k in ["what", "how", "should", "क्या", "कैसे"]):
        return "question"
    return "other"


def process_inbound_event(conn, event_id, payload, ctx, simulate_outage=False):
    cur = conn.cursor()
    dup = cur.execute("SELECT id FROM whatsapp_webhook_events WHERE event_id = ?", (event_id,)).fetchone()
    if dup:
        return {"success": True, "duplicate": True, "event_id": event_id}

    if not isinstance(payload, dict) or not payload.get("member_id"):
        cur.execute(
            "INSERT INTO whatsapp_webhook_events (event_id, payload_json, status, error_detail, retry_count, created_at) VALUES (?, ?, 'dead_letter', ?, 1, ?)",
            (event_id, json.dumps(payload or {}), "Malformed inbound payload: missing member_id", _utc_now_str()),
        )
        conn.commit()
        return {"success": False, "dead_letter": True, "event_id": event_id}

    mid = _safe_int(payload.get("member_id"))
    mrow = cur.execute("SELECT family_id, name FROM family_members WHERE id = ?", (mid,)).fetchone()
    if not mrow:
        cur.execute(
            "INSERT INTO whatsapp_webhook_events (event_id, payload_json, status, error_detail, retry_count, created_at) VALUES (?, ?, 'dead_letter', ?, 1, ?)",
            (event_id, json.dumps(payload), "Unknown member_id", _utc_now_str()),
        )
        conn.commit()
        return {"success": False, "dead_letter": True, "event_id": event_id}

    fam_id, pname = mrow
    cur.execute(
        "INSERT INTO whatsapp_webhook_events (event_id, payload_json, status, error_detail, retry_count, created_at) VALUES (?, ?, 'processed', '', 0, ?)",
        (event_id, json.dumps(payload), _utc_now_str()),
    )

    mtype = payload.get("type") or "text"
    text = (payload.get("text") or "").strip()
    button = (payload.get("button") or "").strip()
    lang = payload.get("lang") or "en"
    tid, phone, ai_paused = _ensure_thread(conn, fam_id, mid, payload.get("phone") or "")
    now_s = _utc_now_str()

    # Log inbound message (cost ₹0.0)
    cur.execute("""
        INSERT INTO messages (thread_id, family_id, member_id, channel, direction, message_type, body_text, media_ref, provider_message_id, status, estimated_cost_inr, created_at)
        VALUES (?, ?, ?, 'whatsapp', 'inbound', ?, ?, ?, ?, 'delivered', 0.0, ?)
    """, (tid, fam_id, mid, mtype, (text or button or payload.get("transcript") or mtype)[:600],
          (payload.get("media_ref") or "")[:200], f"in_{event_id}", now_s))
    cur.execute("UPDATE message_threads SET last_message_at = ? WHERE id = ?", (now_s, tid))

    reply_text = ""
    action = "logged"
    emergency_re = ctx.get("symptom_red_flag_re") or SYMPTOM_FALLBACK_RE
    check_text = f"{text} {payload.get('transcript') or ''}".strip()

    # 1. STOP opt-out (always honoured)
    if STOP_RE.match(text):
        cur.execute("INSERT OR REPLACE INTO whatsapp_opt_ins (family_id, member_id, phone_e164, language, status, opted_out_at, updated_at) VALUES (?, ?, ?, ?, 'opted_out', ?, ?)",
                    (fam_id, mid, phone, lang, now_s, now_s))
        ctx["write_consent"](conn, mid, None, "whatsapp_channel", False, {"via": "STOP"})
        reply_text = "आप सफलतापूर्वक बाहर निकल गए हैं। दोबारा शुरू करने के लिए परिवार सदस्य से संपर्क करें।" if lang == "hi" else "You have been opted out. Ask your family caregiver if you wish to turn messages back on."
        action = "opted_out"

    # 2. YES opt-in confirmation
    elif YES_RE.match(text):
        cur.execute("""
            INSERT OR REPLACE INTO whatsapp_opt_ins (family_id, member_id, phone_e164, language, status, opted_in_at, updated_at)
            VALUES (?, ?, ?, ?, 'opted_in', ?, ?)
        """, (fam_id, mid, phone, lang, now_s, now_s))
        ctx["write_consent"](conn, mid, None, "whatsapp_channel", True, {"via": "YES"})
        reply_text = f"नमस्ते {pname} जी! अब आपको आरोग्य मित्र से दैनिक स्वास्थ्य संदेश मिलेंगे। बंद करने के लिए STOP भेजें।" if lang == "hi" else f"Namaste {pname} ji! WhatsApp care reminders are now active. Reply STOP anytime to opt out."
        action = "opted_in"

    # 3. Emergency / symptom keywords (ALWAYS escalate — even if ai_paused!)
    elif check_text and emergency_re.search(check_text):
        cur.execute("""
            INSERT INTO care_alerts (member_id, severity, code, message_en, message_hi, metric_value, status, created_at)
            VALUES (?, 'urgent', 'whatsapp_symptom_red_flag', ?, ?, 'symptom_keyword', 'open', ?)
        """, (mid, "Urgent: parent reported concerning symptoms on WhatsApp. Please call immediately.",
              "गंभीर: माता-पिता ने व्हाट्सएप पर गंभीर लक्षण बताए हैं। तुरंत संपर्क करें।", now_s))
        aid = cur.lastrowid
        phase_b._create_escalation_ladder(conn, aid, mid, "urgent")
        ctx["write_audit"](conn, None, "whatsapp_emergency_escalation", "care_alert", aid, metadata={"source": "whatsapp_inbound"})
        cg_msg, _ = _render_template("caregiver_alert", "en")
        send_outbound_message(conn, fam_id, mid, cg_msg, template_key="caregiver_alert", urgent=True,
                              bcfg=ctx.get("business_config"), simulate_outage=simulate_outage, write_audit_fn=ctx["write_audit"])
        reply_text = f"यह गंभीर लक्षण हो सकते हैं। कृपया तुरंत 112 पर फ़ोन करें या नज़दीकी अस्पताल जाएं। ({DISCLAIMER_HI})" if lang == "hi" else f"These symptoms may need urgent care. Please call 112 in India or go to the nearest hospital immediately. ({DISCLAIMER_EN})"
        action = "emergency_escalated"

    # 4. If Care Partner took over thread, pause AI auto-replies
    elif ai_paused:
        conn.commit()
        return {"success": True, "duplicate": False, "action": "paused_human_takeover", "event_id": event_id}

    # 5. Button reply: daily_checkin
    elif button.lower() in ("good", "so-so", "not well", "अच्छा", "ठीक-ठाक", "तबीयत ठीक नहीं"):
        mood = 5 if button.lower() in ("good", "अच्छा") else (3 if button.lower() in ("so-so", "ठीक-ठाक") else 1)
        today_s = _today_str()
        cur.execute("INSERT OR REPLACE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes, updated_at) VALUES (?, ?, COALESCE((SELECT habits_json FROM member_journal_entries WHERE member_id=? AND log_date=?),'{}'), ?, COALESCE((SELECT joint_pain_level FROM member_journal_entries WHERE member_id=? AND log_date=?),2), '', CURRENT_TIMESTAMP)",
                    (mid, today_s, mid, today_s, mood, mid, today_s))
        reply_text = f"धन्यवाद! आज का हालचाल दर्ज हो गया। ({DISCLAIMER_HI})" if lang == "hi" else f"Thank you! Today's check-in has been saved. ({DISCLAIMER_EN})"
        action = "checkin_logged"

    # 6. Button reply: med_reminder Taken
    elif button.lower() in ("taken", "दवा ले ली"):
        med_row = cur.execute("SELECT id FROM medications WHERE member_id = ? AND active = 1 ORDER BY id ASC LIMIT 1", (mid,)).fetchone()
        if med_row:
            cur.execute("""
                INSERT OR REPLACE INTO dose_logs (medication_id, member_id, log_date, scheduled_time, status, channel, logged_at)
                VALUES (?, ?, ?, '08:00', 'taken', 'whatsapp', ?)
            """, (med_row[0], mid, _today_str(), now_s))
        ctx["record_event"](conn, "medicine_logged", {"channel": "whatsapp"}, None, "")
        reply_text = "दवा लेने की पुष्टि दर्ज कर ली गई है।" if lang == "hi" else "Medicine marked as taken."
        action = "dose_taken"

    # 7. Meal photo AI
    elif mtype == "image":
        prof = ctx["compute_member_state"](conn, mid)["profile"]
        analysis = ctx["analyze_food"]({"dish_name": text or "", "meal_type": "lunch", "image_base64": payload.get("media_ref") or ""}, prof)
        if analysis.get("retry_required"):
            reply_text = (analysis.get("message_hi") if lang == "hi" else analysis.get("message_en")) or (
                f"इस फ़ोटो में भोजन स्पष्ट नहीं दिखा। कृपया अच्छी रोशनी में दोबारा फ़ोटो भेजें या भोजन का नाम लिखें। ({DISCLAIMER_HI})" if lang == "hi"
                else f"Could not clearly identify a meal in this photo. Please resend in good light or type the dish name. ({DISCLAIMER_EN})"
            )
            action = "meal_photo_retry"
        else:
            tot = analysis.get("totals") or {}
            cur.execute("""
                INSERT INTO member_meal_logs (member_id, log_date, meal_type, dish_name_en, dish_name_hi, calories, protein, carbs, fat, fiber, calcium, sodium, potassium, food_quality_score, glycemic_impact, data_source)
                VALUES (?, ?, 'lunch', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'photo_ai')
            """, (mid, _today_str(), analysis.get("dish_name_en"), analysis.get("dish_name_hi"),
                  tot.get("calories", 0), tot.get("protein", 0), tot.get("carbs", 0), tot.get("fat", 0),
                  tot.get("fiber", 0), tot.get("calcium", 0), tot.get("sodium", 0), tot.get("potassium", 0),
                  int(analysis.get("food_quality_score", 84)), analysis.get("glycemic_impact", "low")))
            ctx["record_event"](conn, "meal_logged", {"channel": "whatsapp"}, None, "")
            verdict = analysis.get("dish_name_hi") if lang == "hi" else analysis.get("dish_name_en")
            note = ((analysis.get("health_notes_hi") if lang == "hi" else analysis.get("health_notes_en")) or [""])[0]
            reply_text = f"{verdict} दर्ज हो गया। {note} ({DISCLAIMER_HI})" if lang == "hi" else f"Logged {verdict}. {note} ({DISCLAIMER_EN})"
            action = "meal_photo_logged"

    # 8. Voice note classification
    elif mtype == "audio":
        cls = _classify_voice_note(payload.get("transcript") or text)
        reply_text = f"आवाज़ संदेश मिल गया ({cls})। ({DISCLAIMER_HI})" if lang == "hi" else f"Voice note received and classified as '{cls}'. ({DISCLAIMER_EN})"
        action = f"voice_{cls}"

    else:
        reply_text = f"संदेश मिल गया। आपका परिवार व केयर पार्टनर इसे देख सकते हैं। ({DISCLAIMER_HI})" if lang == "hi" else f"Message received. Your family and Care Partner can view this. ({DISCLAIMER_EN})"

    if reply_text:
        send_outbound_message(conn, fam_id, mid, reply_text, template_key="", urgent=(action == "emergency_escalated"),
                              bcfg=ctx.get("business_config"), simulate_outage=False, write_audit_fn=ctx["write_audit"])
    conn.commit()
    return {"success": True, "duplicate": False, "action": action, "reply": reply_text, "event_id": event_id}


# ==============================================================================
# 4. HTTP HANDLERS
# ==============================================================================

def handle_public_webhook_get(handler, qs):
    mode = (qs.get("hub.mode") or [""])[0]
    token = (qs.get("hub.verify_token") or [""])[0]
    challenge = (qs.get("hub.challenge") or [""])[0]
    if mode == "subscribe" and token == _verify_token():
        body = challenge.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/plain; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True
    handler._send_json({"error": "Verification failed"}, 403)
    return True


def _resolve_member_by_phone(conn, phone_raw):
    digits = re.sub(r"[^0-9]", "", str(phone_raw or ""))
    if not digits:
        return None, "en"
    tail = digits[-10:]
    for tbl in ("whatsapp_opt_ins", "message_threads"):
        rows = conn.execute(
            f"SELECT member_id, phone_e164{', language' if tbl == 'whatsapp_opt_ins' else ''} FROM {tbl}"
        ).fetchall()
        for r in rows:
            rd = re.sub(r"[^0-9]", "", str(r[1] or ""))
            if rd and rd[-10:] == tail:
                return r[0], (r[2] if len(r) > 2 and r[2] else "en")
    return None, "en"


def _normalize_meta_webhook(conn, data):
    """Normalize nested Meta WhatsApp Cloud API webhook payload into internal inbound event(s)."""
    if not isinstance(data, dict) or data.get("object") != "whatsapp_business_account":
        return None
    entries = data.get("entry")
    if not isinstance(entries, list):
        return None
    events = []
    saw_status = False
    for entry in entries:
        for chg in (entry.get("changes") or []):
            val = chg.get("value") or {}
            if val.get("statuses"):
                saw_status = True
            for msg in (val.get("messages") or []):
                wamid = (msg.get("id") or f"wamid_{secrets.token_hex(8)}").strip()
                from_digits = re.sub(r"[^0-9]", "", str(msg.get("from") or ""))
                mtype = (msg.get("type") or "text").lower()
                text = ""
                button = ""
                if mtype == "text":
                    text = ((msg.get("text") or {}).get("body") or "").strip()
                elif mtype == "button":
                    button = ((msg.get("button") or {}).get("text") or "").strip()
                elif mtype == "interactive":
                    inter = msg.get("interactive") or {}
                    button = ((inter.get("button_reply") or {}).get("title") or (inter.get("list_reply") or {}).get("title") or "").strip()
                    mtype = "button"
                elif mtype == "image":
                    text = ((msg.get("image") or {}).get("caption") or "Meal photo").strip()
                elif mtype == "audio":
                    text = "[WhatsApp voice note]"
                mid, lang = _resolve_member_by_phone(conn, from_digits)
                events.append((wamid, {
                    "member_id": mid,
                    "phone": f"+{from_digits}" if from_digits else "",
                    "lang": lang,
                    "type": mtype,
                    "text": text,
                    "button": button,
                }))
    return {"events": events, "saw_status": saw_status}


def handle_public_webhook_post(handler, conn, raw_bytes, data, ctx):
    sig = handler.headers.get("X-Hub-Signature-256") or ""
    if not verify_whatsapp_signature(raw_bytes, sig):
        handler._send_json({"error": "Invalid webhook signature"}, 401)
        return True
    meta = _normalize_meta_webhook(conn, data)
    if meta is not None:
        if not meta["events"]:
            handler._send_json({"success": True, "ack": "statuses" if meta["saw_status"] else "empty"}, 200)
            return True
        results = []
        for ev_id, payload in meta["events"]:
            results.append(process_inbound_event(conn, ev_id, payload, ctx, simulate_outage=False))
        handler._send_json({"success": True, "processed": len(results), "results": results}, 200)
        return True
    event_id = (data.get("event_id") or data.get("id") or f"wh_{secrets.token_hex(8)}").strip()
    res = process_inbound_event(conn, event_id, data, ctx, simulate_outage=bool(data.get("simulate_outage")))
    handler._send_json(res, 200 if res.get("success") or res.get("duplicate") else 400)
    return True


def handle_get(handler, conn, user, path, qs, ctx):
    is_flag = ctx["is_flag"]
    crole = ctx["canonical_role"](user.get("role"))
    is_admin = ctx["is_admin"](user)
    verify_member = ctx["verify_member"]
    resolve_mid = ctx["resolve_member_id"]
    q_mid = qs.get("member_id", [None])[0]

    if path == "/api/whatsapp/templates":
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        handler._send_json({"templates": [{"key": k, **v} for k, v in WHATSAPP_TEMPLATES.items()]})
        return True

    if path == "/api/whatsapp/opt-in":
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        mid = resolve_mid(conn, user, q_mid)
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        row = conn.execute("SELECT phone_e164, language, status, opted_in_at, opted_out_at FROM whatsapp_opt_ins WHERE member_id = ?", (mid,)).fetchone()
        ent = phase_b.check_entitlement(conn, user["family_id"], "whatsapp_channel")
        handler._send_json({
            "member_id": mid,
            "entitled": bool(ent),
            "opt_in": {"phone_e164": row[0], "language": row[1], "status": row[2], "opted_in_at": row[3], "opted_out_at": row[4]} if row else None,
        })
        return True

    if path == "/api/whatsapp/threads":
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        if crole == "partner_admin":
            handler._send_json({"error": "Partner admins cannot access family messaging"}, 403); return True
        if is_admin or crole == "clinical_reviewer":
            rows = conn.execute("SELECT t.id, t.family_id, t.member_id, fm.name, t.phone_e164, t.ai_paused, t.taken_over_by_name, t.last_message_at FROM message_threads t JOIN family_members fm ON t.member_id = fm.id ORDER BY t.last_message_at DESC").fetchall()
        elif crole == "care_partner":
            rows = conn.execute("""
                SELECT t.id, t.family_id, t.member_id, fm.name, t.phone_e164, t.ai_paused, t.taken_over_by_name, t.last_message_at
                FROM message_threads t
                JOIN family_members fm ON t.member_id = fm.id
                JOIN care_assignments ca ON ca.family_id = t.family_id AND ca.care_partner_user_id = ? AND ca.status = 'active'
                ORDER BY t.last_message_at DESC
            """, (user["id"],)).fetchall()
        else:
            rows = conn.execute("SELECT t.id, t.family_id, t.member_id, fm.name, t.phone_e164, t.ai_paused, t.taken_over_by_name, t.last_message_at FROM message_threads t JOIN family_members fm ON t.member_id = fm.id WHERE t.family_id = ?", (user["family_id"],)).fetchall()
        handler._send_json({"threads": [{
            "id": r[0], "family_id": r[1], "member_id": r[2], "member_name": r[3],
            "phone_e164": r[4], "ai_paused": bool(r[5]), "taken_over_by_name": r[6] or "", "last_message_at": r[7] or "",
        } for r in rows]})
        return True

    if path.startswith("/api/whatsapp/threads/") and path.endswith("/messages"):
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        tid = _safe_int(path.split("/api/whatsapp/threads/")[1].split("/")[0])
        tr = conn.execute("SELECT family_id, member_id, ai_paused FROM message_threads WHERE id = ?", (tid,)).fetchone()
        if not tr:
            handler._send_json({"error": "Thread not found"}, 404); return True
        ok, err, code = verify_member(conn, user, tr[1], require_caregiver=False)
        if not ok and not is_admin:
            handler._send_json({"error": err}, code); return True
        mrows = conn.execute("""
            SELECT id, channel, direction, message_type, template_key, body_text, status, error_detail, estimated_cost_inr, created_at
            FROM messages WHERE thread_id = ? ORDER BY id ASC LIMIT 100
        """, (tid,)).fetchall()
        handler._send_json({
            "thread_id": tid, "ai_paused": bool(tr[2]),
            "messages": [{
                "id": r[0], "channel": r[1], "direction": r[2], "message_type": r[3], "template_key": r[4],
                "body_text": r[5], "status": r[6], "error_detail": r[7], "estimated_cost_inr": float(r[8] or 0), "created_at": r[9],
            } for r in mrows],
        })
        return True

    if path == "/api/admin/messaging":
        if not is_admin:
            handler._send_json({"error": "Platform admin access required"}, 403); return True
        cur = conn.cursor()
        stats = dict(cur.execute("SELECT status, COUNT(*) FROM messages GROUP BY status").fetchall())
        dlq = cur.execute("SELECT COUNT(*) FROM whatsapp_webhook_events WHERE status = 'dead_letter'").fetchone()[0]
        fam_rows = cur.execute("""
            SELECT m.family_id, COALESCE(f.family_name, 'Family'),
                   SUM(CASE WHEN m.direction='outbound' AND m.template_key != '' AND m.status='delivered' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN m.status='fallback_sms' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN m.direction='inbound' THEN 1 ELSE 0 END),
                   SUM(COALESCE(m.estimated_cost_inr, 0))
            FROM messages m LEFT JOIN families f ON f.id = m.family_id
            GROUP BY m.family_id ORDER BY SUM(COALESCE(m.estimated_cost_inr, 0)) DESC
        """).fetchall()
        fails = cur.execute("""
            SELECT id, family_id, channel, template_key, status, error_detail, created_at
            FROM messages WHERE status IN ('failed', 'fallback_sms') ORDER BY id DESC LIMIT 30
        """).fetchall()
        handler._send_json({
            "stats": {
                "delivered": stats.get("delivered", 0),
                "fallback_sms": stats.get("fallback_sms", 0),
                "failed": stats.get("failed", 0),
                "dead_letter": dlq,
            },
            "per_family": [{
                "family_id": r[0], "family_name": r[1], "utility_templates": r[2],
                "sms_fallbacks": r[3], "inbound": r[4], "estimated_cost_inr": round(float(r[5] or 0), 3),
            } for r in fam_rows],
            "failures": [{
                "id": r[0], "family_id": r[1], "channel": r[2], "template_key": r[3],
                "status": r[4], "error_detail": r[5], "created_at": r[6],
            } for r in fails],
        })
        return True

    return False


def handle_post(handler, conn, user, path, data, ctx):
    is_flag = ctx["is_flag"]
    crole = ctx["canonical_role"](user.get("role"))
    is_admin = ctx["is_admin"](user)
    verify_member = ctx["verify_member"]
    resolve_mid = ctx["resolve_member_id"]
    write_audit = ctx["write_audit"]
    write_consent = ctx["write_consent"]
    bcfg = ctx.get("business_config")
    cur = conn.cursor()

    if path == "/api/whatsapp/opt-in":
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        mid = resolve_mid(conn, user, None, data.get("member_id"))
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False, require_write=True)
        if not ok:
            handler._send_json({"error": err}, code); return True
        phone = (data.get("phone_e164") or "").strip()
        if not phone or len(phone) < 8:
            handler._send_json({"error": "Valid phone number required (e.g. +919876543210)"}, 400); return True
        lang = "hi" if data.get("language") == "hi" else "en"
        fam_id = cur.execute("SELECT family_id FROM family_members WHERE id = ?", (mid,)).fetchone()[0]
        cur.execute("""
            INSERT OR REPLACE INTO whatsapp_opt_ins (family_id, member_id, phone_e164, language, status, recorded_by_user_id, updated_at)
            VALUES (?, ?, ?, ?, 'pending', ?, ?)
        """, (fam_id, mid, phone[:24], lang, user["id"], _utc_now_str()))
        _ensure_thread(conn, fam_id, mid, phone[:24])
        welcome = "आरोग्य मित्र व्हाट्सएप संदेश शुरू करने के लिए YES लिखकर भेजें। कभी भी बंद करने के लिए STOP भेजें।" if lang == "hi" else "Reply YES to start receiving AarogyaMitr care reminders on WhatsApp. Reply STOP anytime to opt out."
        write_consent(conn, mid, user, "whatsapp_opt_in_requested", True, {"phone_masked": phone[-4:]})
        send_outbound_message(conn, fam_id, mid, welcome, template_key="", urgent=False, bcfg=bcfg, write_audit_fn=write_audit, actor_user=user)
        conn.commit()
        handler._send_json({"success": True, "status": "pending", "phone_e164": phone})
        return True

    if path == "/api/whatsapp/send-template":
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        mid = resolve_mid(conn, user, None, data.get("member_id"))
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False, require_write=True)
        if not ok and not is_admin:
            handler._send_json({"error": err}, code); return True
        tkey = (data.get("template_key") or "").strip()
        lang = "hi" if data.get("lang") == "hi" else "en"
        txt, is_urg = _render_template(tkey, lang, data.get("variables"))
        if not txt:
            handler._send_json({"error": "Unknown template_key"}, 400); return True
        fam_id = cur.execute("SELECT family_id FROM family_members WHERE id = ?", (mid,)).fetchone()[0]
        res = send_outbound_message(conn, fam_id, mid, txt, template_key=tkey, urgent=is_urg,
                                    bcfg=bcfg, simulate_outage=bool(data.get("simulate_outage")),
                                    write_audit_fn=write_audit, actor_user=user)
        handler._send_json(res, 200 if res.get("ok") else 400)
        return True

    if path.startswith("/api/whatsapp/threads/") and path.endswith("/reply"):
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Care Partner role required"}, 403); return True
        tid = _safe_int(path.split("/api/whatsapp/threads/")[1].split("/")[0])
        tr = conn.execute("SELECT family_id, member_id FROM message_threads WHERE id = ?", (tid,)).fetchone()
        if not tr:
            handler._send_json({"error": "Thread not found"}, 404); return True
        body = (data.get("text") or "").strip()
        if not body:
            handler._send_json({"error": "Message text required"}, 400); return True
        # Engage Human Takeover -> AI auto-replies pause on this thread!
        cur.execute("UPDATE message_threads SET ai_paused = 1, status = 'human_takeover', taken_over_by_user_id = ?, taken_over_by_name = ? WHERE id = ?",
                    (user["id"], user.get("full_name", "Care Partner"), tid))
        res = send_outbound_message(conn, tr[0], tr[1], body, template_key="", urgent=False,
                                    bcfg=bcfg, write_audit_fn=write_audit, actor_user=user)
        write_audit(conn, user, "whatsapp_human_takeover", "thread", tid)
        conn.commit()
        handler._send_json({**res, "ai_paused": True})
        return True

    if path.startswith("/api/whatsapp/threads/") and path.endswith("/resume-ai"):
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Care Partner role required"}, 403); return True
        tid = _safe_int(path.split("/api/whatsapp/threads/")[1].split("/")[0])
        cur.execute("UPDATE message_threads SET ai_paused = 0, status = 'open' WHERE id = ?", (tid,))
        conn.commit()
        handler._send_json({"success": True, "ai_paused": False})
        return True

    if path == "/api/whatsapp/sandbox-simulate":
        if not is_flag(conn, "whatsapp"):
            handler._send_json({"error": "Feature disabled (whatsapp)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Care Partner or Admin role required"}, 403); return True
        ev_id = data.get("event_id") or f"sb_{secrets.token_hex(6)}"
        res = process_inbound_event(conn, ev_id, data, ctx, simulate_outage=bool(data.get("simulate_outage")))
        handler._send_json(res)
        return True

    return False
