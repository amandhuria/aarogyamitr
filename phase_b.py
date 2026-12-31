"""
AarogyaMitr — Spec 2 Phase B: Pilot Delivery Core (v3.6.0-phaseB)
Additive-only schema, zero deletions, 100% feature-flag gated.
Covers:
  - Per-dose medicines, refill tracking, prescriber-approved change log (alerts_v2)
  - Rules engine, deduplicated alerts, 5-step escalation ladder w/ quiet hours, weekly digest (alerts_v2)
  - BillingProvider (Stripe / Hosted Test Checkout), HMAC idempotent webhooks, entitlements (billing)
  - 90-Day Outcome Program lifecycle, lab upload & unit normalization, verification gate, bilingual Day-90 report (programs, lab_extract)
  - Care Partner queue, scoped family view, structured call notes, tasks, escalation, handover, ratings (care_partner)
  - Admin Phase B extensions (/api/admin/phase-b, /api/admin/assign-partner)
"""

import os
import re
import json
import hmac
import html
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

DISCLAIMER_EN = "General wellness guidance, not medical advice. Check with your doctor."
DISCLAIMER_HI = "यह सामान्य स्वास्थ्य मार्गदर्शन है, चिकित्सकीय सलाह नहीं। कृपया अपने डॉक्टर से परामर्श करें।"


def _utc_now():
    return datetime.utcnow()


def _utc_now_str():
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def _today_str():
    return (datetime.utcnow() + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def _ist_now():
    return datetime.utcnow() + timedelta(hours=5, minutes=30)


def _ist_time_str():
    return _ist_now().strftime("%I:%M %p IST").lstrip("0")


def _parse_json(raw, fallback):
    try:
        return json.loads(raw) if raw else fallback
    except Exception:
        return fallback


def _safe_float(v, default=None):
    try:
        if v is None or v == "":
            return default
        return float(v)
    except Exception:
        return default


def _safe_int(v, default=None):
    try:
        if v is None or v == "":
            return default
        return int(float(v))
    except Exception:
        return default


# ==============================================================================
# 1. ADDITIVE-ONLY SCHEMA & IDEMPOTENT SEEDS
# ==============================================================================

def init_phase_b_db(conn, hash_password_fn):
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS medications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            strength TEXT DEFAULT '',
            prescribed_dose TEXT DEFAULT '',
            schedule_times_json TEXT DEFAULT '["08:00"]',
            with_food TEXT DEFAULT 'after',
            start_date TEXT DEFAULT '',
            end_date TEXT DEFAULT '',
            prescriber_name TEXT DEFAULT '',
            quantity_remaining INTEGER DEFAULT 30,
            refill_threshold_days INTEGER DEFAULT 7,
            priority TEXT DEFAULT 'normal',
            active INTEGER DEFAULT 1,
            created_by INTEGER,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS medication_change_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medication_id INTEGER,
            member_id INTEGER NOT NULL,
            changed_by_user_id INTEGER,
            changed_by_name TEXT DEFAULT '',
            change_type TEXT NOT NULL,
            prescriber_approved INTEGER DEFAULT 0,
            summary TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS dose_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            medication_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            scheduled_time TEXT NOT NULL,
            status TEXT NOT NULL,
            skip_reason TEXT DEFAULT '',
            logged_by_user_id INTEGER,
            channel TEXT DEFAULT 'app',
            logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(medication_id, log_date, scheduled_time)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS alert_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scope TEXT DEFAULT 'global',
            member_id INTEGER,
            metric TEXT NOT NULL,
            operator TEXT NOT NULL,
            threshold_value REAL NOT NULL,
            severity TEXT DEFAULT 'urgent',
            grace_minutes INTEGER DEFAULT 0,
            reviewer_name TEXT DEFAULT '',
            reviewer_signed_at TEXT DEFAULT '',
            status TEXT DEFAULT 'draft',
            active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS alert_escalations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alert_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            step_number INTEGER NOT NULL,
            channel TEXT NOT NULL,
            recipient_label TEXT NOT NULL,
            recipient_tz TEXT DEFAULT 'Asia/Kolkata',
            quiet_hours_deferred INTEGER DEFAULT 0,
            status TEXT DEFAULT 'pending',
            due_at TIMESTAMP,
            acknowledged_by TEXT DEFAULT '',
            acknowledged_at TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS weekly_digests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            week_start TEXT NOT NULL,
            week_end TEXT NOT NULL,
            summary_json TEXT DEFAULT '{}',
            rendered_en TEXT DEFAULT '',
            rendered_hi TEXT DEFAULT '',
            delivery_status TEXT DEFAULT 'generated',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS program_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT UNIQUE NOT NULL,
            name_en TEXT NOT NULL,
            name_hi TEXT NOT NULL,
            version TEXT DEFAULT '1.0',
            focus_en TEXT DEFAULT '',
            focus_hi TEXT DEFAULT '',
            duration_days INTEGER DEFAULT 90,
            weeks_json TEXT DEFAULT '[]',
            baseline_metrics_json TEXT DEFAULT '[]',
            reviewer_user_id INTEGER,
            reviewer_name TEXT DEFAULT '',
            reviewer_signed_at TEXT DEFAULT '',
            status TEXT DEFAULT 'draft',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS programs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            template_id INTEGER NOT NULL,
            status TEXT DEFAULT 'active',
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            current_week INTEGER DEFAULT 1,
            baseline_json TEXT DEFAULT '{}',
            goals_json TEXT DEFAULT '[]',
            checkpoint_30_json TEXT DEFAULT '{}',
            checkpoint_60_json TEXT DEFAULT '{}',
            final_json TEXT DEFAULT '{}',
            parent_consent_at TEXT DEFAULT '',
            enrolled_by_user_id INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS lab_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            program_id INTEGER,
            file_name TEXT DEFAULT '',
            mime_type TEXT DEFAULT '',
            file_b64 TEXT DEFAULT '',
            report_date TEXT DEFAULT '',
            phase TEXT DEFAULT 'baseline',
            extracted_json TEXT DEFAULT '[]',
            verification_status TEXT DEFAULT 'pending',
            verified_by_user_id INTEGER,
            verified_by_name TEXT DEFAULT '',
            verified_at TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS verified_measurements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            program_id INTEGER,
            lab_document_id INTEGER,
            metric_key TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            original_value REAL,
            original_unit TEXT DEFAULT '',
            reference_range TEXT DEFAULT '',
            implausible_flag INTEGER DEFAULT 0,
            source TEXT DEFAULT 'lab_upload',
            phase TEXT DEFAULT 'baseline',
            verified_by_user_id INTEGER,
            verified_by_name TEXT DEFAULT '',
            verified_at TEXT DEFAULT '',
            measured_at TEXT DEFAULT ''
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS care_calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER NOT NULL,
            program_id INTEGER,
            care_partner_user_id INTEGER,
            scheduled_at_utc TEXT DEFAULT '',
            care_partner_tz TEXT DEFAULT 'Asia/Kolkata',
            parent_tz TEXT DEFAULT 'Asia/Kolkata',
            caregiver_tz TEXT DEFAULT 'Australia/Melbourne',
            status TEXT DEFAULT 'scheduled',
            agenda_json TEXT DEFAULT '[]',
            completed_at TEXT DEFAULT '',
            mood_note TEXT DEFAULT '',
            adherence_barriers TEXT DEFAULT '',
            food_issues TEXT DEFAULT '',
            symptoms_mentioned TEXT DEFAULT '',
            actions_agreed TEXT DEFAULT '',
            next_call_at TEXT DEFAULT '',
            escalate_to_clinician INTEGER DEFAULT 0,
            shareable_summary_en TEXT DEFAULT '',
            shareable_summary_hi TEXT DEFAULT '',
            shared_with_caregiver INTEGER DEFAULT 0,
            caregiver_rating INTEGER,
            caregiver_feedback TEXT DEFAULT '',
            sla_breached INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS care_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER,
            assignee_role TEXT DEFAULT 'caregiver_primary',
            assignee_name TEXT DEFAULT '',
            title TEXT NOT NULL,
            due_date TEXT DEFAULT '',
            status TEXT DEFAULT 'open',
            created_by_user_id INTEGER,
            created_by_name TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS care_handovers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            from_partner_id INTEGER,
            to_partner_id INTEGER,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS billing_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            user_id INTEGER,
            plan_key TEXT NOT NULL,
            currency TEXT DEFAULT 'USD',
            amount_cents INTEGER DEFAULT 0,
            billing_mode TEXT DEFAULT 'one_off',
            provider TEXT DEFAULT 'hosted_test',
            provider_session_id TEXT DEFAULT '',
            provider_payment_intent TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            metadata_json TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            paid_at TEXT DEFAULT ''
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS entitlements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            entitlement_key TEXT NOT NULL,
            entitlement_value TEXT NOT NULL,
            source TEXT DEFAULT 'plan',
            source_ref TEXT DEFAULT '',
            expires_at TEXT DEFAULT '',
            active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS billing_webhook_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            event_id TEXT UNIQUE NOT NULL,
            event_type TEXT NOT NULL,
            raw_payload_json TEXT DEFAULT '{}',
            processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Seed 4 program templates (2 approved, 2 draft pending Clinical Reviewer sign-off)
    weeks_t2d = [
        {"week": 1, "topic_en": "Baseline labs & daily rhythm", "topic_hi": "प्रारंभिक जाँच और दैनिक दिनचर्या"},
        {"week": 2, "topic_en": "Low-GI Indian breakfast swaps", "topic_hi": "कम जीआई भारतीय नाश्ते के विकल्प"},
        {"week": 4, "topic_en": "Day-30 checkpoint & review", "topic_hi": "दिन-30 प्रगति समीक्षा"},
        {"week": 8, "topic_en": "Day-60 checkpoint & strength", "topic_hi": "दिन-60 समीक्षा और कोमल व्यायाम"},
        {"week": 12, "topic_en": "Repeat labs & Day-90 report", "topic_hi": "दोबारा जाँच और दिन-90 रिपोर्ट"},
    ]
    tpl_seeds = [
        ("t2d_support", "Type 2 diabetes support", "मधुमेह (टाइप 2) सहायता", "1.0",
         "90-day structured glucose awareness, Indian meal rhythm, and gentle movement.",
         "90-दिन की शुगर जागरूकता, भारतीय भोजन दिनचर्या और कोमल व्यायाम।",
         ["hba1c", "fasting_glucose", "pp_glucose", "bp_systolic", "bp_diastolic", "weight_kg"],
         "approved", "Dr. Kavita Rao (Placeholder)", "2026-12-01"),
        ("bp_support", "Blood pressure support", "रक्तचाप सहायता", "1.0",
         "90-day home BP tracking, lower-sodium Indian meals, breathing, and weekly check-ins.",
         "90-दिन का घरेलू बीपी ट्रैक, कम नमक वाला भारतीय भोजन और साप्ताहिक कॉल।",
         ["bp_systolic", "bp_diastolic", "resting_hr", "weight_kg", "cholesterol_total"],
         "approved", "Dr. Kavita Rao (Placeholder)", "2026-12-01"),
        ("joint_mobility", "Joint and mobility", "जोड़ और गतिशीलता", "1.0",
         "Seated strength, gentle chair stretches, and daily stiffness check-ins.",
         "बैठकर की जाने वाली कसरत और जोड़ों की जकड़न की दैनिक निगरानी।",
         ["weight_kg", "waist_cm", "bp_systolic"],
         "draft", "", ""),
        ("healthy_ageing", "Healthy ageing", "स्वस्थ वृद्धावस्था", "1.0",
         "Balanced nutrition, sleep rhythm, social connection, and preventive habits.",
         "संतुलित आहार, नींद की दिनचर्या और नियमित स्वास्थ्य आदतें।",
         ["hba1c", "bp_systolic", "bp_diastolic", "weight_kg"],
         "draft", "", ""),
    ]
    for slug, ne, nh, ver, fe, fh, bm, st, rev_name, rev_at in tpl_seeds:
        cur.execute("""
            INSERT OR IGNORE INTO program_templates
            (slug, name_en, name_hi, version, focus_en, focus_hi, duration_days, weeks_json, baseline_metrics_json, reviewer_name, reviewer_signed_at, status)
            VALUES (?, ?, ?, ?, ?, ?, 90, ?, ?, ?, ?, ?)
        """, (slug, ne, nh, ver, fe, fh, json.dumps(weeks_t2d), json.dumps(bm), rev_name, rev_at, st))

    # Seed 7 global alert rules (idempotent check)
    if cur.execute("SELECT COUNT(*) FROM alert_rules WHERE scope = 'global'").fetchone()[0] == 0:
        default_rules = [
            ("bp_systolic", ">=", 180, "urgent", 0, "Placeholder — confirm with clinician"),
            ("bp_diastolic", ">=", 120, "urgent", 0, "Placeholder — confirm with clinician"),
            ("blood_sugar_fasting", "<", 70, "urgent", 0, "Placeholder — confirm with clinician"),
            ("blood_sugar_fasting", ">", 300, "urgent", 0, "Placeholder — confirm with clinician"),
            ("spo2", "<", 92, "urgent", 0, "Placeholder — confirm with clinician"),
            ("missed_high_priority_dose", ">=", 1, "watch", 60, "Placeholder — confirm with clinician"),
            ("no_checkin_hours", ">=", 48, "watch", 0, "Placeholder — confirm with clinician"),
        ]
        for metric, op, th, sev, grace, rname in default_rules:
            cur.execute("""
                INSERT INTO alert_rules (scope, metric, operator, threshold_value, severity, grace_minutes, reviewer_name, reviewer_signed_at, status, active)
                VALUES ('global', ?, ?, ?, ?, ?, ?, '2026-12-01', 'approved', 1)
            """, (metric, op, th, sev, grace, rname))

    # Demo Care Partner & Clinical Reviewer accounts (strictly is_demo = 1, assigned to demo Sharma Family only)
    demo_fam = cur.execute("SELECT id FROM families WHERE is_demo = 1 ORDER BY id ASC LIMIT 1").fetchone()
    if demo_fam:
        fam_id = demo_fam[0]
        cur.execute("""
            INSERT OR IGNORE INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
            VALUES (?, 'meera.partner@aarogyamitr.demo', ?, 'Meera Nair (Care Partner)', 'care_partner', NULL, 'approved', 1)
        """, (fam_id, hash_password_fn("demo123")))
        cur.execute("""
            INSERT OR IGNORE INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
            VALUES (?, 'dr.kavita@aarogyamitr.demo', ?, 'Dr. Kavita Rao (Clinical Reviewer)', 'clinical_reviewer', NULL, 'approved', 1)
        """, (fam_id, hash_password_fn("demo123")))
        cp_row = cur.execute("SELECT id FROM users WHERE email = 'meera.partner@aarogyamitr.demo'").fetchone()
        if cp_row:
            exists = cur.execute(
                "SELECT id FROM care_assignments WHERE care_partner_user_id = ? AND family_id = ? AND status = 'active'",
                (cp_row[0], fam_id),
            ).fetchone()
            if not exists:
                cur.execute(
                    "INSERT INTO care_assignments (care_partner_user_id, family_id, status) VALUES (?, ?, 'active')",
                    (cp_row[0], fam_id),
                )
        # Seed 2 demo medications for Sunita Demo
        sunita = cur.execute(
            "SELECT id FROM family_members WHERE family_id = ? AND name = 'Sunita' AND is_demo = 1 LIMIT 1",
            (fam_id,),
        ).fetchone()
        if sunita and cur.execute("SELECT COUNT(*) FROM medications WHERE member_id = ?", (sunita[0],)).fetchone()[0] == 0:
            cur.execute("""
                INSERT INTO medications (member_id, name, strength, prescribed_dose, schedule_times_json, with_food, start_date, prescriber_name, quantity_remaining, refill_threshold_days, priority, active)
                VALUES (?, 'Metformin (Demo)', '500 mg', '1 tablet (as prescribed)', '["08:00","20:00"]', 'with', ?, 'Dr. Sharma (Demo)', 18, 7, 'high', 1)
            """, (sunita[0], _today_str()))
            cur.execute("""
                INSERT INTO medications (member_id, name, strength, prescribed_dose, schedule_times_json, with_food, start_date, prescriber_name, quantity_remaining, refill_threshold_days, priority, active)
                VALUES (?, 'Amlodipine (Demo)', '5 mg', '1 tablet (as prescribed)', '["08:00"]', 'after', ?, 'Dr. Sharma (Demo)', 6, 7, 'high', 1)
            """, (sunita[0], _today_str()))

    conn.commit()


# ==============================================================================
# 2. ENTITLEMENTS & BILLING PROVIDER
# ==============================================================================

def get_active_entitlements(conn, family_id):
    now_str = _utc_now_str()
    rows = conn.execute("""
        SELECT entitlement_key, entitlement_value, source, expires_at
        FROM entitlements
        WHERE family_id = ? AND active = 1
          AND (expires_at IS NULL OR expires_at = '' OR expires_at > ?)
    """, (family_id, now_str)).fetchall()
    out = {}
    for k, v, src, exp in rows:
        try:
            parsed = json.loads(v)
        except Exception:
            parsed = v
        out[k] = parsed
    return out


def check_entitlement(conn, family_id, key):
    ents = get_active_entitlements(conn, family_id)
    if key in ents:
        return ents[key]
    try:
        fr = conn.execute("SELECT COALESCE(plan_key, 'free') FROM families WHERE id = ?", (family_id,)).fetchone()
        pk = fr[0] if fr else "free"
        pr = conn.execute("SELECT entitlements_json FROM plan_configs WHERE plan_key = ?", (pk,)).fetchone()
        plan_ents = json.loads(pr[0]) if (pr and pr[0]) else {}
        return plan_ents.get(key)
    except Exception:
        return None


def _webhook_secret():
    return (os.environ.get("STRIPE_WEBHOOK_SECRET") or os.environ.get("BILLING_WEBHOOK_SECRET") or "dev_test_webhook_secret").strip()


def sign_webhook_payload(raw_bytes):
    return hmac.new(_webhook_secret().encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()


def verify_webhook_signature(raw_bytes, sig_header):
    if not sig_header:
        return False
    # Accept plain hex hmac or Stripe-style t=...,v1=...
    provided = sig_header.strip()
    if "v1=" in provided:
        parts = dict(p.split("=", 1) for p in provided.split(",") if "=" in p)
        provided = parts.get("v1", "")
        ts = parts.get("t", "")
        expected_stripe = hmac.new(_webhook_secret().encode("utf-8"), f"{ts}.".encode("utf-8") + raw_bytes, hashlib.sha256).hexdigest()
        if hmac.compare_digest(expected_stripe, provided):
            return True
    expected = sign_webhook_payload(raw_bytes)
    return hmac.compare_digest(expected, provided)


def grant_program_entitlements(conn, family_id, source_ref, days=90):
    exp = (_utc_now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    grants = [
        ("program_access", True),
        ("care_partner", True),
        ("weekly_calls", 1),
        ("whatsapp_channel", True),
        ("records_vault", True),
    ]
    for k, v in grants:
        conn.execute("""
            INSERT INTO entitlements (family_id, entitlement_key, entitlement_value, source, source_ref, expires_at, active, created_at)
            VALUES (?, ?, ?, 'plan', ?, ?, 1, ?)
        """, (family_id, k, json.dumps(v), str(source_ref), exp, _utc_now_str()))


class BillingProvider:
    name = "base"

    def create_checkout(self, order_id, plan_row, currency, amount_cents, base_url):
        raise NotImplementedError


class HostedTestBillingProvider(BillingProvider):
    name = "hosted_test"

    def create_checkout(self, order_id, plan_row, currency, amount_cents, base_url):
        sid = f"cs_test_{secrets.token_hex(12)}"
        return {
            "provider": self.name,
            "session_id": sid,
            "checkout_url": f"/checkout/hosted/{order_id}",
            "test_mode": True,
        }


class StripeLiveBillingProvider(BillingProvider):
    """Zero-dependency Stripe REST adapter (activates when STRIPE_SECRET_KEY starts with sk_)."""
    name = "stripe_live"

    def _post_form(self, endpoint, fields):
        import urllib.parse
        import urllib.request
        key = (os.environ.get("STRIPE_SECRET_KEY") or "").strip()
        req = urllib.request.Request(
            f"https://api.stripe.com{endpoint}",
            data=urllib.parse.urlencode(fields).encode("utf-8"),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def create_checkout(self, order_id, plan_row, currency, amount_cents, base_url):
        plan_row = plan_row or {}
        plan_key = str(plan_row.get("plan_key") or "family")
        interval = str(plan_row.get("interval") or "month")
        cur_code = str(currency or "INR").upper()
        base = (os.environ.get("APP_BASE_URL") or base_url or "https://web-production-cba1251b.up.railway.app").rstrip("/")
        mode = "payment" if plan_key == "program_90d" else "subscription"
        price_env = f"STRIPE_PRICE_{plan_key.upper()}_{interval.upper()}_{cur_code}"
        price_id = (os.environ.get(price_env) or "").strip()
        fields = {
            "mode": mode,
            "success_url": f"{base}/app?checkout=success&order={order_id}",
            "cancel_url": f"{base}/app?checkout=cancel&order={order_id}",
            "line_items[0][quantity]": "1",
            "metadata[order_id]": str(order_id),
            "metadata[plan_key]": plan_key,
        }
        if price_id:
            fields["line_items[0][price]"] = price_id
        else:
            fields["line_items[0][price_data][currency]"] = cur_code.lower()
            fields["line_items[0][price_data][unit_amount]"] = str(int(amount_cents))
            fields["line_items[0][price_data][product_data][name]"] = f"AarogyaMitr — {plan_row.get('name_en') or plan_key}"
            if mode == "subscription":
                fields["line_items[0][price_data][recurring][interval]"] = "year" if interval == "year" else "month"
        if mode == "subscription" and plan_key == "care_circle":
            fields["subscription_data[trial_period_days]"] = "14"
        try:
            sess = self._post_form("/v1/checkout/sessions", fields)
            return {"provider": self.name, "session_id": sess.get("id", ""), "checkout_url": sess.get("url", ""), "test_mode": False}
        except Exception as exc:
            return {"provider": self.name, "error": f"Stripe checkout error: {exc}", "test_mode": False}

    def end_trial_now(self, provider_subscription_id):
        if not (provider_subscription_id or "").startswith("sub_"):
            return {"ok": False, "skipped": True}
        try:
            res = self._post_form(f"/v1/subscriptions/{provider_subscription_id}", {"trial_end": "now"})
            return {"ok": True, "subscription_id": res.get("id")}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def issue_refund(self, payment_intent_id):
        if not (payment_intent_id or "").startswith("pi_"):
            return {"ok": False, "skipped": True}
        try:
            res = self._post_form("/v1/refunds", {"payment_intent": payment_intent_id})
            return {"ok": True, "refund_id": res.get("id")}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


def get_billing_provider():
    if (os.environ.get("STRIPE_SECRET_KEY") or "").strip().startswith(("sk_", "rk_")):
        return StripeLiveBillingProvider()
    return HostedTestBillingProvider()


# ==============================================================================
# 3. LAB NORMALIZATION, MEDICINES, RULES ENGINE & ESCALATION
# ==============================================================================

LAB_NORMALIZE_SPECS = {
    "hba1c": {"unit": "%", "min": 3.5, "max": 18.0, "label_en": "HbA1c", "label_hi": "HbA1c"},
    "fasting_glucose": {"unit": "mg/dL", "min": 30.0, "max": 700.0, "mmol_factor": 18.0182, "label_en": "Fasting glucose", "label_hi": "खाली पेट शुगर"},
    "pp_glucose": {"unit": "mg/dL", "min": 30.0, "max": 800.0, "mmol_factor": 18.0182, "label_en": "Post-meal glucose", "label_hi": "भोजन बाद शुगर"},
    "cholesterol_total": {"unit": "mg/dL", "min": 60.0, "max": 600.0, "mmol_factor": 38.67, "label_en": "Total cholesterol", "label_hi": "कुल कोलेस्ट्रॉल"},
    "bp_systolic": {"unit": "mmHg", "min": 60.0, "max": 280.0, "label_en": "BP systolic", "label_hi": "ऊपरी बीपी"},
    "bp_diastolic": {"unit": "mmHg", "min": 35.0, "max": 180.0, "label_en": "BP diastolic", "label_hi": "निचला बीपी"},
    "weight_kg": {"unit": "kg", "min": 25.0, "max": 220.0, "label_en": "Weight", "label_hi": "वजन"},
    "waist_cm": {"unit": "cm", "min": 40.0, "max": 200.0, "label_en": "Waist", "label_hi": "कमर माप"},
    "resting_hr": {"unit": "bpm", "min": 30.0, "max": 220.0, "label_en": "Resting HR", "label_hi": "विश्राम हृदय गति"},
}


def normalize_lab_item(item):
    raw_key = (item.get("metric_key") or "").strip().lower()
    val = _safe_float(item.get("value"))
    unit = (item.get("unit") or "").strip()
    ref_range = (item.get("reference_range") or "").strip()
    spec = LAB_NORMALIZE_SPECS.get(raw_key)
    norm_val = val
    norm_unit = unit
    implausible = False
    if spec and val is not None:
        if "mmol" in unit.lower() and spec.get("mmol_factor"):
            norm_val = round(val * spec["mmol_factor"], 1)
            norm_unit = spec["unit"]
        elif not norm_unit:
            norm_unit = spec["unit"]
        if norm_val < spec["min"] or norm_val > spec["max"]:
            implausible = True
    return {
        "metric_key": raw_key,
        "label_en": spec["label_en"] if spec else raw_key,
        "label_hi": spec["label_hi"] if spec else raw_key,
        "value": round(norm_val, 1) if norm_val is not None else None,
        "unit": norm_unit,
        "original_value": val,
        "original_unit": unit or norm_unit,
        "reference_range": ref_range,
        "implausible_flag": implausible,
    }


def extract_labs_from_text(raw_text):
    text = raw_text or ""
    found = []
    patterns = [
        ("hba1c", r"hba1c[:\s=]*([0-9]+(?:\.[0-9]+)?)\s*(%)?"),
        ("fasting_glucose", r"(?:fasting\s*(?:glucose|sugar)|fbs)[:\s=]*([0-9]+(?:\.[0-9]+)?)\s*(mmol/l|mg/dl)?"),
        ("pp_glucose", r"(?:pp\s*(?:glucose|sugar)|ppbs|post[- ]?meal)[:\s=]*([0-9]+(?:\.[0-9]+)?)\s*(mmol/l|mg/dl)?"),
        ("cholesterol_total", r"(?:total\s*)?cholesterol[:\s=]*([0-9]+(?:\.[0-9]+)?)\s*(mmol/l|mg/dl)?"),
    ]
    for key, pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            found.append(normalize_lab_item({"metric_key": key, "value": m.group(1), "unit": m.group(2) or ""}))
    return found


def _is_quiet_hours_ist():
    hr = _ist_now().hour
    return hr >= 22 or hr < 7


def _compare_rule(val, op, threshold):
    if val is None:
        return False
    if op == ">=":
        return val >= threshold
    if op == ">":
        return val > threshold
    if op == "<=":
        return val <= threshold
    if op == "<":
        return val < threshold
    if op == "==":
        return val == threshold
    return False


def get_member_medications_payload(conn, member_id):
    cur = conn.cursor()
    today = _today_str()
    now_hm = _ist_now().strftime("%H:%M")
    meds = cur.execute("""
        SELECT id, name, strength, prescribed_dose, schedule_times_json, with_food,
               start_date, end_date, prescriber_name, quantity_remaining, refill_threshold_days, priority, active, updated_at
        FROM medications WHERE member_id = ? AND active = 1 ORDER BY id ASC
    """, (member_id,)).fetchall()
    drows = cur.execute("""
        SELECT medication_id, scheduled_time, status, skip_reason, logged_at
        FROM dose_logs WHERE member_id = ? AND log_date = ?
    """, (member_id, today)).fetchall()
    dmap = {(r[0], r[1]): {"status": r[2], "skip_reason": r[3] or "", "logged_at": r[4]} for r in drows}

    out_meds = []
    today_doses = []
    refill_alerts = []
    for m in meds:
        times = _parse_json(m[4], ["08:00"])
        doses_per_day = max(1, len(times))
        qty = int(m[9] or 0)
        days_left = round(qty / doses_per_day, 1)
        refill_needed = days_left <= float(m[10] or 7)
        item = {
            "id": m[0], "name": m[1], "strength": m[2], "prescribed_dose": m[3],
            "schedule_times": times, "with_food": m[5], "start_date": m[6], "end_date": m[7],
            "prescriber_name": m[8], "quantity_remaining": qty, "refill_threshold_days": int(m[10] or 7),
            "days_left": days_left, "refill_needed": refill_needed, "priority": m[11] or "normal",
            "updated_at": m[13],
        }
        out_meds.append(item)
        if refill_needed:
            refill_alerts.append({"medication_id": m[0], "name": m[1], "days_left": days_left, "quantity_remaining": qty})
        for tm in times:
            logged = dmap.get((m[0], tm))
            if logged:
                st = logged["status"]
                reason = logged["skip_reason"]
                lat = logged["logged_at"]
            else:
                reason = ""
                lat = ""
                # Simple grace check: > 60 min past scheduled HH:MM in IST => missed, > 0 min => late
                try:
                    sh, sm = [int(x) for x in tm.split(":")[:2]]
                    nh, nm = [int(x) for x in now_hm.split(":")[:2]]
                    diff = (nh * 60 + nm) - (sh * 60 + sm)
                    st = "missed" if diff > 60 else ("late" if diff > 15 else "pending")
                except Exception:
                    st = "pending"
            today_doses.append({
                "medication_id": m[0], "name": m[1], "strength": m[2],
                "prescribed_dose": m[3], "with_food": m[5], "priority": m[11] or "normal",
                "scheduled_time": tm, "status": st, "skip_reason": reason, "logged_at": lat,
            })

    crows = cur.execute("""
        SELECT id, medication_id, changed_by_name, change_type, prescriber_approved, summary, created_at
        FROM medication_change_logs WHERE member_id = ? ORDER BY id DESC LIMIT 20
    """, (member_id,)).fetchall()
    changes = [{
        "id": r[0], "medication_id": r[1], "changed_by_name": r[2],
        "change_type": r[3], "prescriber_approved": bool(r[4]), "summary": r[5], "created_at": r[6],
    } for r in crows]

    taken_cnt = sum(1 for d in today_doses if d["status"] == "taken")
    return {
        "date": today,
        "medications": out_meds,
        "today_doses": today_doses,
        "taken_count": taken_cnt,
        "total_doses": len(today_doses),
        "missed_count": sum(1 for d in today_doses if d["status"] == "missed"),
        "refill_alerts": refill_alerts,
        "change_logs": changes,
        "safety_note_en": "Changes require prescriber approval. Check with your doctor or pharmacist.",
        "safety_note_hi": "किसी भी दवा बदलाव के लिए डॉक्टर की अनुमति आवश्यक है। डॉक्टर या फ़ार्मासिस्ट से पुष्टि करें।",
    }


def _create_escalation_ladder(conn, alert_id, member_id, severity):
    cur = conn.cursor()
    existing = cur.execute("SELECT COUNT(*) FROM alert_escalations WHERE alert_id = ?", (alert_id,)).fetchone()[0]
    if existing > 0:
        return
    is_urgent = severity == "urgent"
    quiet = (not is_urgent) and _is_quiet_hours_ist()
    now = _utc_now()
    steps = [
        (1, "app_prompt", "Parent (Are you OK?)", "Asia/Kolkata", 0),
        (2, "push_whatsapp_sms", "Primary caregiver", "Australia/Melbourne", 1 if is_urgent else 15),
        (3, "care_partner_queue", "Assigned Care Partner", "Asia/Kolkata", 5 if is_urgent else 60),
        (4, "emergency_contact", "Emergency contact in India", "Asia/Kolkata", 10 if is_urgent else 120),
        (5, "emergency_guidance", "Call 112 in India (manual dial only)", "Asia/Kolkata", 15 if is_urgent else 180),
    ]
    for step_num, channel, label, tz, offset_min in steps:
        due = (now + timedelta(minutes=offset_min)).strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            INSERT INTO alert_escalations (alert_id, member_id, step_number, channel, recipient_label, recipient_tz, quiet_hours_deferred, status, due_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """, (alert_id, member_id, step_num, channel, label, tz, 1 if (quiet and step_num >= 2) else 0, due, _utc_now_str()))


def _canonical_alert_bucket(code, metric=None, op=None):
    cl = f"{code or ''} {metric or ''}".lower()
    if "bp_urgent" in cl or "bp_systolic" in cl or "bp_diastolic" in cl:
        return "bp_urgent"
    if "sugar_low" in cl or ("blood_sugar" in cl and op in ("<", "<=")):
        return "sugar_low_urgent"
    if "sugar_high" in cl or ("blood_sugar" in cl and op in (">", ">=")):
        return "sugar_high_urgent"
    if "spo2" in cl:
        return "spo2_low_urgent"
    if "blood_sugar" in cl:
        return "sugar_urgent"
    return str(code or metric or "alert").strip().lower()


def _is_vitals_metric_or_code(val):
    cl = str(val or "").lower()
    return any(k in cl for k in ("bp_", "bp_systolic", "bp_diastolic", "sugar_", "blood_sugar", "spo2", "resting_hr", "hrv", "mmhg", "mg/dl"))


def evaluate_member_alerts(conn, member_id, actor_user=None, write_audit_fn=None):
    cur = conn.cursor()
    rules = cur.execute("""
        SELECT id, metric, operator, threshold_value, severity, grace_minutes
        FROM alert_rules
        WHERE active = 1 AND status = 'approved'
          AND (scope = 'global' OR (scope = 'member' AND member_id = ?))
    """, (member_id,)).fetchall()
    vrow = cur.execute("""
        SELECT bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp, spo2, resting_hr
        FROM member_vitals_logs WHERE member_id = ? ORDER BY id DESC LIMIT 1
    """, (member_id,)).fetchall()
    vrow = vrow[0] if vrow else None
    latest = {
        "bp_systolic": vrow[0] if vrow else None,
        "bp_diastolic": vrow[1] if vrow else None,
        "blood_sugar_fasting": vrow[2] if vrow else None,
        "blood_sugar_pp": vrow[3] if vrow else None,
        "spo2": vrow[4] if vrow else None,
        "resting_hr": vrow[5] if vrow else None,
    }
    med_payload = get_member_medications_payload(conn, member_id)
    missed_hp = sum(1 for d in med_payload["today_doses"] if d["status"] == "missed" and d["priority"] == "high")
    latest["missed_high_priority_dose"] = missed_hp

    open_buckets = {
        _canonical_alert_bucket(r[0])
        for r in cur.execute("SELECT code FROM care_alerts WHERE member_id = ? AND status = 'open'", (member_id,)).fetchall()
    }
    opened = []
    for rid, metric, op, threshold, severity, grace in rules:
        val = latest.get(metric)
        if not _compare_rule(val, op, float(threshold)):
            continue
        code = f"rule_{rid}_{metric}"
        bucket = _canonical_alert_bucket(code, metric=metric, op=op)
        dup = cur.execute("SELECT id FROM care_alerts WHERE member_id = ? AND code = ? AND status = 'open' LIMIT 1", (member_id, code)).fetchone()
        if dup or bucket in open_buckets:
            continue
        msg_en = f"Alert triggered ({metric} {val}). Please check in and consult a doctor if needed. Call 112 in India for emergencies."
        msg_hi = f"अलर्ट ({metric} {val})। कृपया जांचें और आवश्यकता होने पर डॉक्टर या 112 पर संपर्क करें।"
        cur.execute("""
            INSERT INTO care_alerts (member_id, severity, code, message_en, message_hi, metric_value, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
        """, (member_id, severity, code, msg_en, msg_hi, f"{metric}={val}", _utc_now_str()))
        aid = cur.lastrowid
        open_buckets.add(bucket)
        _create_escalation_ladder(conn, aid, member_id, severity)
        if write_audit_fn:
            write_audit_fn(conn, actor_user, "alert_opened", "care_alert", aid, metadata={"severity": severity, "rule_id": rid})
        opened.append({"id": aid, "severity": severity, "code": code})
    conn.commit()
    return opened


def generate_weekly_digest(conn, family_id, member_id, compute_member_state_fn):
    state = compute_member_state_fn(conn, member_id)
    meds = get_member_medications_payload(conn, member_id)
    pname = state["profile"]["name"]
    end_d = _today_str()
    start_d = (_ist_now() - timedelta(days=6)).strftime("%Y-%m-%d")
    hist = state.get("history_7d") or []
    avg_sleep = round(sum((d.get("sleep_hours") or 0) for d in hist) / max(1, len(hist)), 1) if hist else 0
    open_alerts = len(state.get("care_alerts") or [])
    zone = "amber" if open_alerts > 0 or meds["missed_count"] > 0 else "green"
    if any(a.get("severity") == "urgent" for a in (state.get("care_alerts") or [])):
        zone = "red"
    rendered_en = (
        f"Weekly summary for {pname} ({start_d} to {end_d}) — Status: {zone.upper()}. "
        f"Medicines today: {meds['taken_count']}/{meds['total_doses']} taken. "
        f"Average sleep: {avg_sleep}h. Open alerts: {open_alerts}. "
        f"Suggested action: review any missed doses and confirm next doctor visit. ({DISCLAIMER_EN})"
    )
    zone_hi_map = {"red": "लाल (तुरंत ध्यान दें)", "amber": "पीला (सावधानी)", "green": "हरा (अच्छा)"}
    rendered_hi = (
        f"{pname} जी का साप्ताहिक सारांश ({start_d} से {end_d}) — स्थिति: {zone_hi_map.get(zone, zone)}। "
        f"आज की दवाइयाँ: {meds['taken_count']}/{meds['total_doses']} ली गईं। "
        f"औसत नींद: {avg_sleep} घंटे। खुले अलर्ट: {open_alerts}। "
        f"सुझाव: छूटी खुराक की समीक्षा करें और डॉक्टर परामर्श तय करें। ({DISCLAIMER_HI})"
    )
    summary = {
        "zone": zone,
        "meds_taken_today": meds["taken_count"],
        "meds_total_today": meds["total_doses"],
        "missed_doses": meds["missed_count"],
        "avg_sleep_hours": avg_sleep,
        "open_alerts": open_alerts,
    }
    conn.execute("""
        INSERT INTO weekly_digests (family_id, member_id, week_start, week_end, summary_json, rendered_en, rendered_hi, delivery_status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'generated', ?)
    """, (family_id, member_id, start_d, end_d, json.dumps(summary), rendered_en, rendered_hi, _utc_now_str()))
    conn.commit()
    return {"week_start": start_d, "week_end": end_d, "summary": summary, "rendered_en": rendered_en, "rendered_hi": rendered_hi}


# ==============================================================================
# 4. BILINGUAL DAY-90 OUTCOME REPORT (verified measurements ONLY)
# ==============================================================================

def build_program_report(conn, program_id, lang="en"):
    cur = conn.cursor()
    pr = cur.execute("""
        SELECT p.id, p.family_id, p.member_id, p.template_id, p.status, p.start_date, p.end_date,
               p.current_week, p.goals_json, p.parent_consent_at,
               t.name_en, t.name_hi, t.reviewer_name, t.reviewer_signed_at,
               fm.name
        FROM programs p
        JOIN program_templates t ON p.template_id = t.id
        JOIN family_members fm ON p.member_id = fm.id
        WHERE p.id = ?
    """, (program_id,)).fetchone()
    if not pr:
        return None
    # STRICT INVARIANT: Only verified_measurements enter the Day-90 Report!
    vm_rows = cur.execute("""
        SELECT metric_key, value, unit, reference_range, source, phase, verified_by_name, verified_at, measured_at, lab_document_id
        FROM verified_measurements
        WHERE program_id = ?
        ORDER BY id ASC
    """, (program_id,)).fetchall()
    baseline = {}
    final = {}
    for r in vm_rows:
        entry = {
            "metric_key": r[0], "value": r[1], "unit": r[2], "reference_range": r[3],
            "source": r[4], "verified_by": r[6], "verified_at": r[7], "measured_at": r[8], "lab_document_id": r[9],
        }
        if r[5] == "final":
            final[r[0]] = entry
        else:
            baseline[r[0]] = entry

    all_keys = sorted(set(baseline.keys()) | set(final.keys()))
    comparison = []
    for k in all_keys:
        b = baseline.get(k)
        f = final.get(k)
        spec = LAB_NORMALIZE_SPECS.get(k, {})
        comparison.append({
            "metric_key": k,
            "label_en": spec.get("label_en", k),
            "label_hi": spec.get("label_hi", k),
            "unit": (f or b or {}).get("unit", ""),
            "baseline_value": b["value"] if b else None,
            "final_value": f["value"] if f else None,
            "reference_range": (f or b or {}).get("reference_range", ""),
            "source": (f or b or {}).get("source", "lab_upload"),
            "verified_by": (f or b or {}).get("verified_by", ""),
            "verified_at": (f or b or {}).get("verified_at", ""),
        })

    crows = cur.execute("""
        SELECT completed_at, shareable_summary_en, shareable_summary_hi, caregiver_rating
        FROM care_calls WHERE program_id = ? AND status = 'completed' ORDER BY id DESC LIMIT 12
    """, (program_id,)).fetchall()
    calls_completed = len(crows)
    ratings = [r[3] for r in crows if r[3] is not None]
    avg_rating = round(sum(ratings) / len(ratings), 1) if ratings else None

    is_hi = lang == "hi"
    return {
        "program_id": pr[0],
        "family_id": pr[1],
        "member_id": pr[2],
        "member_name": pr[14],
        "template_name": pr[11] if is_hi else pr[10],
        "template_reviewer": pr[12],
        "template_signed_at": pr[13],
        "status": pr[4],
        "start_date": pr[5],
        "end_date": pr[6],
        "current_week": pr[7],
        "goals": _parse_json(pr[8], []),
        "parent_consent_at": pr[9],
        "comparison": comparison,
        "calls_completed": calls_completed,
        "avg_call_rating": avg_rating,
        "call_summaries": [r[2] if is_hi else r[1] for r in crows if (r[2] if is_hi else r[1])],
        "disclaimer": DISCLAIMER_HI if is_hi else DISCLAIMER_EN,
        "lang": "hi" if is_hi else "en",
    }


def _fmt_date_in(s):
    txt = str(s or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", txt)
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else txt


def render_program_report_html(rep):
    is_hi = rep["lang"] == "hi"
    esc = html.escape
    title = "90-दिन परिणाम रिपोर्ट" if is_hi else "90-Day Outcome Report"
    rows_html = "".join(
        f"<tr><td>{esc(r['label_hi'] if is_hi else r['label_en'])}</td>"
        f"<td>{esc(str(r['baseline_value']) if r['baseline_value'] is not None else '—')} {esc(r['unit'])}</td>"
        f"<td>{esc(str(r['final_value']) if r['final_value'] is not None else '—')} {esc(r['unit'])}</td>"
        f"<td>{esc(r['reference_range'] or '—')}</td>"
        f"<td>{esc(r['verified_by'] or '—')}</td></tr>"
        for r in rep["comparison"]
    ) or f"<tr><td colspan='5'>{'अभी कोई सत्यापित जाँच मानक नहीं है।' if is_hi else 'No verified lab measurements yet.'}</td></tr>"
    goals_html = "".join(f"<li>{esc(str(g.get('title', g)))}</li>" for g in (rep["goals"] or []))
    notes_html = "".join(f"<li>{esc(n)}</li>" for n in rep["call_summaries"])
    return f"""<!DOCTYPE html><html lang="{rep['lang']}"><head><meta charset="utf-8">
<title>{esc(title)} — {esc(rep['member_name'])}</title>
<style>body{{font-family:'Mukta',sans-serif;background:#F6F8F7;color:#1B2A41;margin:0;padding:24px;line-height:1.5;}}
.sheet{{max-width:860px;margin:0 auto;background:#fff;border:1px solid #D5E0DC;border-radius:16px;padding:28px;}}
h1{{margin:0 0 6px;font-size:28px;}} table{{width:100%;border-collapse:collapse;margin:16px 0;}}
th,td{{text-align:left;padding:10px;border-bottom:1px solid #D5E0DC;}} th{{background:#EDF2F0;}}
.disc{{background:#FEF3C7;border-left:4px solid #E8A317;padding:10px 14px;border-radius:8px;margin-top:18px;font-size:14px;}}
.print-btn{{background:#0F766E;color:#fff;border:none;border-radius:10px;padding:10px 18px;font-weight:700;cursor:pointer;}}
@media print{{.print-btn{{display:none;}}body{{background:#fff;padding:0;}}.sheet{{border:none;}}}}
</style></head><body><div class="sheet">
<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
<div><h1>{esc(title)}</h1><div>{esc(rep['member_name'])} · {esc(rep['template_name'])}</div>
<div style="color:#4B5B6B;font-size:14px;">{esc(_fmt_date_in(rep['start_date']))} → {esc(_fmt_date_in(rep['end_date']))} · {'समीक्षक' if is_hi else 'Reviewed by'}: {esc(rep['template_reviewer'])}</div></div>
<button class="print-btn" onclick="window.print()">{'PDF सहेजें / प्रिंट करें' if is_hi else 'Print / Save PDF'}</button></div>
<h2>{'पहले और बाद की तुलना (केवल सत्यापित मानक)' if is_hi else 'Before and after (verified measurements only)'}</h2>
<table><thead><tr><th>{'जाँच' if is_hi else 'Metric'}</th><th>{'प्रारंभिक' if is_hi else 'Baseline'}</th><th>{'दिन-90' if is_hi else 'Day-90'}</th><th>{'सामान्य सीमा' if is_hi else 'Reference'}</th><th>{'सत्यापनकर्ता' if is_hi else 'Verified by'}</th></tr></thead><tbody>{rows_html}</tbody></table>
<p><strong>{'पूर्ण साप्ताहिक कॉल' if is_hi else 'Completed weekly calls'}:</strong> {rep['calls_completed']}{f" · {'औसत रेटिंग' if is_hi else 'Avg rating'}: {rep['avg_call_rating']}/5" if rep['avg_call_rating'] is not None else ''}</p>
{f"<h3>{'लक्ष्य' if is_hi else 'Goals'}</h3><ul>{goals_html}</ul>" if goals_html else ''}
{f"<h3>{'केयर पार्टनर सारांश' if is_hi else 'Care Partner notes'}</h3><ul>{notes_html}</ul>" if notes_html else ''}
<div class="disc">{esc(rep['disclaimer'])} {'यह रिपोर्ट निदान या दवा बदलाव के लिए नहीं है; अपने डॉक्टर के साथ चर्चा करें।' if is_hi else 'Discuss these verified wellness trends with your doctor. No diagnosis or medication changes are made here.'}</div>
</div></body></html>"""


# ==============================================================================
# 5. HTML HOSTED TEST CHECKOUT PAGE (never handles card numbers)
# ==============================================================================

def render_hosted_checkout_html(order):
    esc = html.escape
    amt = f"{order['currency']} {order['amount_cents'] / 100:.2f}"
    plan_titles = {
        "family": "Family Plan",
        "care_circle": "Care Circle",
        "program_90d": "90-Day Outcome Program",
    }
    plan_title = plan_titles.get(order.get("plan_key"), str(order.get("plan_key") or "Plan"))
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hosted Test Checkout — AarogyaMitr</title>
<link rel="stylesheet" href="/styles.css"></head><body style="padding:2rem 1rem;">
<div class="hero-card stack" style="max-width:480px;margin:0 auto;">
<span class="badge badge-watch">Test mode hosted checkout (no card data collected)</span>
<h1 class="page-title">{esc(plan_title)}</h1>
<p class="body-txt">Order #{esc(str(order['id']))} · Total: <strong>{esc(amt)}</strong></p>
<p class="muted-txt">Live Stripe Checkout activates automatically when STRIPE_SECRET_KEY is configured on the server.</p>
<button class="btn btn-primary btn-lg btn-full" id="pay-btn" type="button">Simulate paid webhook &amp; activate</button>
<a class="btn btn-secondary btn-full" href="/">Return to AarogyaMitr</a>
<div id="status-msg" class="muted-txt"></div>
</div><script>
document.getElementById('pay-btn').onclick = async function(){{
  this.disabled = true;
  const r = await fetch('/api/billing/test-complete/{order['id']}', {{method:'POST', headers:{{'Authorization':'Bearer ' + (localStorage.getItem('aarogya_token')||'')}}}});
  const d = await r.json().catch(()=>({{}}));
  document.getElementById('status-msg').textContent = r.ok ? 'Paid! Entitlements granted. Returning to app...' : (d.error || 'Payment simulation failed');
  if (r.ok) setTimeout(()=>{{ window.location.href='/'; }}, 900);
  else this.disabled = false;
}};
</script></body></html>"""


# ==============================================================================
# 6. HTTP ROUTE HANDLERS
# ==============================================================================

def _send_html(handler, html_str, status=200):
    body = html_str.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def handle_public_get(handler, conn, path):
    if path.startswith("/checkout/hosted/"):
        try:
            oid = int(path.split("/checkout/hosted/")[1].split("/")[0])
        except Exception:
            handler._send_json({"error": "Invalid order ID"}, 400)
            return True
        row = conn.execute(
            "SELECT id, plan_key, currency, amount_cents, status FROM billing_orders WHERE id = ?",
            (oid,),
        ).fetchone()
        if not row:
            handler._send_json({"error": "Order not found"}, 404)
            return True
        _send_html(handler, render_hosted_checkout_html({"id": row[0], "plan_key": row[1], "currency": row[2], "amount_cents": row[3], "status": row[4]}))
        return True
    return False


def handle_webhook_post(handler, conn, path, raw_bytes, data, write_audit_fn, record_event_fn, business_config=None):
    if path != "/api/billing/webhook":
        return False
    sig = handler.headers.get("X-Aarogya-Signature") or handler.headers.get("Stripe-Signature") or ""
    if not verify_webhook_signature(raw_bytes, sig):
        handler._send_json({"error": "Invalid webhook signature"}, 401)
        return True
    event_id = (data.get("id") or data.get("event_id") or "").strip()
    event_type = (data.get("type") or data.get("event_type") or "").strip()
    if not event_id:
        handler._send_json({"error": "Missing event id"}, 400)
        return True
    cur = conn.cursor()
    dup = cur.execute("SELECT id FROM billing_webhook_events WHERE event_id = ?", (event_id,)).fetchone()
    if dup:
        handler._send_json({"success": True, "duplicate": True, "event_id": event_id})
        return True
    cur.execute(
        "INSERT INTO billing_webhook_events (provider, event_id, event_type, raw_payload_json, processed_at) VALUES (?, ?, ?, ?, ?)",
        (data.get("provider") or "hosted_test", event_id, event_type, raw_bytes.decode("utf-8", errors="replace"), _utc_now_str()),
    )
    import phase_c
    phase_c.handle_webhook_event(conn, event_type, event_id, data, business_config or {}, write_audit_fn, record_event_fn)
    conn.commit()
    handler._send_json({"success": True, "duplicate": False, "event_id": event_id})
    return True


def handle_get(handler, conn, user, path, qs, ctx):
    is_flag = ctx["is_flag"]
    crole = ctx["canonical_role"](user.get("role"))
    verify_member = ctx["verify_member"]
    is_admin = ctx["is_admin"](user)
    write_audit = ctx["write_audit"]
    get_sharing = ctx["get_sharing"]
    resolve_mid = ctx["resolve_member_id"]
    q_mid = qs.get("member_id", [None])[0]

    # ---------- ALERTS V2: MEDICATIONS, RULES, ESCALATIONS, DIGEST ----------
    if path == "/api/medications":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        mid = resolve_mid(conn, user, q_mid)
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        if crole != "parent":
            prefs = get_sharing(conn.cursor(), mid)
            if not prefs.get("share_medicines", True):
                handler._send_json({
                    "hidden": True, "date": _today_str(),
                    "medications": [], "today_doses": [],
                    "taken_count": 0, "total_doses": 0, "missed_count": 0,
                    "refill_alerts": [], "change_logs": [],
                    "safety_note_en": "Parent has turned off medication sharing.",
                    "safety_note_hi": "माता-पिता ने दवाई साझाकरण बंद रखा है।",
                })
                return True
        handler._send_json(get_member_medications_payload(conn, mid))
        return True

    if path == "/api/alert-rules":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        if is_admin or crole == "clinical_reviewer":
            rows = conn.execute("""
                SELECT id, scope, member_id, metric, operator, threshold_value, severity, grace_minutes, reviewer_name, reviewer_signed_at, status, active
                FROM alert_rules ORDER BY scope ASC, id ASC
            """).fetchall()
        else:
            rows = conn.execute("""
                SELECT id, scope, member_id, metric, operator, threshold_value, severity, grace_minutes, reviewer_name, reviewer_signed_at, status, active
                FROM alert_rules
                WHERE scope = 'global'
                   OR member_id IN (SELECT id FROM family_members WHERE family_id = ?)
                ORDER BY scope ASC, id ASC
            """, (user["family_id"],)).fetchall()
        handler._send_json({"rules": [{
            "id": r[0], "scope": r[1], "member_id": r[2], "metric": r[3], "operator": r[4],
            "threshold_value": r[5], "severity": r[6], "grace_minutes": r[7],
            "reviewer_name": r[8], "reviewer_signed_at": r[9], "status": r[10], "active": bool(r[11]),
        } for r in rows]})
        return True

    if path == "/api/alerts/escalations":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        mid = resolve_mid(conn, user, q_mid)
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        hide_vitals = (crole != "parent") and (not get_sharing(conn.cursor(), mid).get("share_vitals", True))
        rows = conn.execute("""
            SELECT e.id, e.alert_id, e.step_number, e.channel, e.recipient_label, e.recipient_tz,
                   e.quiet_hours_deferred, e.status, e.due_at, e.acknowledged_by, e.acknowledged_at, a.severity, a.metric_value, a.code
            FROM alert_escalations e JOIN care_alerts a ON e.alert_id = a.id
            WHERE e.member_id = ? ORDER BY e.alert_id DESC, e.step_number ASC LIMIT 60
        """, (mid,)).fetchall()
        handler._send_json({"escalations": [{
            "id": r[0], "alert_id": r[1], "step_number": r[2], "channel": r[3], "recipient_label": r[4],
            "recipient_tz": r[5], "quiet_hours_deferred": bool(r[6]), "status": r[7], "due_at": r[8],
            "acknowledged_by": r[9], "acknowledged_at": r[10], "severity": r[11],
            "metric_value": ("Hidden" if (hide_vitals and (_is_vitals_metric_or_code(r[13]) or _is_vitals_metric_or_code(r[12]))) else r[12]),
        } for r in rows]})
        return True

    if path == "/api/digest/weekly":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        mid = resolve_mid(conn, user, q_mid)
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        rows = conn.execute("""
            SELECT id, week_start, week_end, summary_json, rendered_en, rendered_hi, delivery_status, created_at
            FROM weekly_digests WHERE member_id = ? ORDER BY id DESC LIMIT 8
        """, (mid,)).fetchall()
        handler._send_json({"digests": [{
            "id": r[0], "week_start": r[1], "week_end": r[2], "summary": _parse_json(r[3], {}),
            "rendered_en": r[4], "rendered_hi": r[5], "delivery_status": r[6], "created_at": r[7],
        } for r in rows]})
        return True

    # ---------- BILLING ENTITLEMENTS ----------
    if path == "/api/billing/entitlements":
        if crole == "partner_admin":
            handler._send_json({"error": "Partner admins cannot access family billing"}, 403); return True
        fid = user["family_id"]
        ents = get_active_entitlements(conn, fid)
        orders = conn.execute("""
            SELECT id, plan_key, currency, amount_cents, provider, status, created_at, paid_at
            FROM billing_orders WHERE family_id = ? ORDER BY id DESC LIMIT 20
        """, (fid,)).fetchall()
        handler._send_json({
            "entitlements": ents,
            "program_access": bool(check_entitlement(conn, fid, "program_access")),
            "orders": [{
                "id": r[0], "plan_key": r[1], "currency": r[2], "amount_cents": r[3],
                "provider": r[4], "status": r[5], "created_at": r[6], "paid_at": r[7],
            } for r in orders],
        })
        return True

    # ---------- PROGRAMS & LABS ----------
    if path == "/api/program-templates":
        if not is_flag(conn, "programs"):
            handler._send_json({"error": "Feature disabled (programs)"}, 403); return True
        rows = conn.execute("""
            SELECT id, slug, name_en, name_hi, version, focus_en, focus_hi, duration_days,
                   weeks_json, baseline_metrics_json, reviewer_name, reviewer_signed_at, status
            FROM program_templates ORDER BY id ASC
        """).fetchall()
        handler._send_json({"templates": [{
            "id": r[0], "slug": r[1], "name_en": r[2], "name_hi": r[3], "version": r[4],
            "focus_en": r[5], "focus_hi": r[6], "duration_days": r[7],
            "weeks": _parse_json(r[8], []), "baseline_metrics": _parse_json(r[9], []),
            "reviewer_name": r[10], "reviewer_signed_at": r[11], "status": r[12],
        } for r in rows]})
        return True

    if path == "/api/programs":
        if not is_flag(conn, "programs"):
            handler._send_json({"error": "Feature disabled (programs)"}, 403); return True
        if crole == "partner_admin":
            handler._send_json({"error": "Partner admins cannot access family programs"}, 403); return True
        mid = resolve_mid(conn, user, q_mid)
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        rows = conn.execute("""
            SELECT p.id, p.family_id, p.member_id, p.template_id, p.status, p.start_date, p.end_date,
                   p.current_week, p.goals_json, p.parent_consent_at, t.name_en, t.name_hi, t.reviewer_name
            FROM programs p JOIN program_templates t ON p.template_id = t.id
            WHERE p.member_id = ? ORDER BY p.id DESC
        """, (mid,)).fetchall()
        out = []
        for r in rows:
            out.append({
                "id": r[0], "family_id": r[1], "member_id": r[2], "template_id": r[3], "status": r[4],
                "start_date": r[5], "end_date": r[6], "current_week": r[7],
                "goals": _parse_json(r[8], []), "parent_consent_at": r[9],
                "template_name_en": r[10], "template_name_hi": r[11], "reviewer_name": r[12],
            })
        tasks = conn.execute("""
            SELECT id, title, assignee_name, due_date, status FROM care_tasks WHERE family_id = ? ORDER BY id DESC LIMIT 20
        """, (user["family_id"],)).fetchall()
        calls = conn.execute("""
            SELECT id, scheduled_at_utc, status, shareable_summary_en, shareable_summary_hi, caregiver_rating, completed_at
            FROM care_calls WHERE member_id = ? ORDER BY id DESC LIMIT 12
        """, (mid,)).fetchall()
        handler._send_json({
            "programs": out,
            "tasks": [{"id": x[0], "title": x[1], "assignee_name": x[2], "due_date": x[3], "status": x[4]} for x in tasks],
            "calls": [{"id": c[0], "scheduled_at_utc": c[1], "status": c[2], "summary_en": c[3], "summary_hi": c[4], "caregiver_rating": c[5], "completed_at": c[6]} for c in calls],
        })
        return True

    if path.startswith("/api/programs/") and path.endswith("/report"):
        if not is_flag(conn, "programs"):
            handler._send_json({"error": "Feature disabled (programs)"}, 403); return True
        try:
            pid = int(path.split("/api/programs/")[1].split("/")[0])
        except Exception:
            handler._send_json({"error": "Invalid program ID"}, 400); return True
        pr = conn.execute("SELECT member_id FROM programs WHERE id = ?", (pid,)).fetchone()
        if not pr:
            handler._send_json({"error": "Program not found"}, 404); return True
        ok, err, code = verify_member(conn, user, pr[0], require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        lang = "hi" if qs.get("lang", ["en"])[0] == "hi" else "en"
        fmt = qs.get("format", ["json"])[0]
        rep = build_program_report(conn, pid, lang=lang)
        ctx["record_event"](conn, "report_downloaded", {"lang": lang}, user, "")
        conn.commit()
        if fmt == "html":
            _send_html(handler, render_program_report_html(rep))
        else:
            handler._send_json(rep)
        return True

    if path == "/api/labs":
        if not is_flag(conn, "lab_extract"):
            handler._send_json({"error": "Feature disabled (lab_extract)"}, 403); return True
        mid = resolve_mid(conn, user, q_mid)
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        rows = conn.execute("""
            SELECT id, program_id, file_name, mime_type, report_date, phase, extracted_json, verification_status, verified_by_name, verified_at, created_at
            FROM lab_documents WHERE member_id = ? ORDER BY id DESC LIMIT 30
        """, (mid,)).fetchall()
        vrows = conn.execute("""
            SELECT id, lab_document_id, metric_key, value, unit, reference_range, phase, verified_by_name, verified_at
            FROM verified_measurements WHERE member_id = ? ORDER BY id DESC LIMIT 50
        """, (mid,)).fetchall()
        handler._send_json({
            "labs": [{
                "id": r[0], "program_id": r[1], "file_name": r[2], "mime_type": r[3],
                "report_date": r[4], "phase": r[5], "extracted": _parse_json(r[6], []),
                "verification_status": r[7], "verified_by_name": r[8], "verified_at": r[9], "created_at": r[10],
            } for r in rows],
            "verified_measurements": [{
                "id": r[0], "lab_document_id": r[1], "metric_key": r[2], "value": r[3],
                "unit": r[4], "reference_range": r[5], "phase": r[6], "verified_by_name": r[7], "verified_at": r[8],
            } for r in vrows],
        })
        return True

    # ---------- CARE PARTNER CONSOLE ----------
    if path == "/api/care-partner/queue":
        if not is_flag(conn, "care_partner"):
            handler._send_json({"error": "Feature disabled (care_partner)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin"):
            write_audit(conn, user, "access_denied_care_partner", "queue", "")
            conn.commit()
            handler._send_json({"error": "Care Partner role required"}, 403); return True
        if is_admin or crole == "clinical_reviewer":
            fams = conn.execute("SELECT id, family_name, COALESCE(plan_key,'free'), COALESCE(is_demo,0) FROM families ORDER BY id DESC LIMIT 50").fetchall()
        else:
            fams = conn.execute("""
                SELECT f.id, f.family_name, COALESCE(f.plan_key,'free'), COALESCE(f.is_demo,0)
                FROM families f JOIN care_assignments ca ON ca.family_id = f.id
                WHERE ca.care_partner_user_id = ? AND ca.status = 'active'
            """, (user["id"],)).fetchall()
        queue = []
        for fid, fname, pkey, is_d in fams:
            members = conn.execute("SELECT id, name, age FROM family_members WHERE family_id = ? ORDER BY id ASC", (fid,)).fetchall()
            open_urg = 0
            pending_labs = 0
            for m_id, _, _ in members:
                open_urg += conn.execute("SELECT COUNT(*) FROM care_alerts WHERE member_id = ? AND status = 'open'", (m_id,)).fetchone()[0]
                pending_labs += conn.execute("SELECT COUNT(*) FROM lab_documents WHERE member_id = ? AND verification_status = 'pending'", (m_id,)).fetchone()[0]
            next_call = conn.execute(
                "SELECT id, scheduled_at_utc, status FROM care_calls WHERE family_id = ? AND status = 'scheduled' ORDER BY id ASC LIMIT 1",
                (fid,),
            ).fetchone()
            queue.append({
                "family_id": fid, "family_name": fname, "plan_key": pkey, "is_demo": bool(is_d),
                "parent_local_time": _ist_time_str(),
                "language": "Hindi / English",
                "members": [{"id": m[0], "name": m[1], "age": m[2]} for m in members],
                "open_alerts": open_urg,
                "pending_labs": pending_labs,
                "next_call": {"id": next_call[0], "scheduled_at_utc": next_call[1], "status": next_call[2]} if next_call else None,
                "priority_score": open_urg * 100 + pending_labs * 20,
            })
        queue.sort(key=lambda x: x["priority_score"], reverse=True)
        handler._send_json({"queue": queue, "scope_notice": DISCLAIMER_EN})
        return True

    if path.startswith("/api/care-partner/family/"):
        if not is_flag(conn, "care_partner"):
            handler._send_json({"error": "Feature disabled (care_partner)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin"):
            handler._send_json({"error": "Care Partner role required"}, 403); return True
        try:
            fid = int(path.split("/api/care-partner/family/")[1].split("/")[0])
        except Exception:
            handler._send_json({"error": "Invalid family ID"}, 400); return True
        if crole == "care_partner":
            assigned = conn.execute(
                "SELECT id FROM care_assignments WHERE care_partner_user_id = ? AND family_id = ? AND status = 'active' LIMIT 1",
                (user["id"], fid),
            ).fetchone()
            if not assigned:
                write_audit(conn, user, "access_denied_unassigned_family", "family", fid)
                conn.commit()
                handler._send_json({"error": "Not assigned to this family"}, 403); return True
        fam_row = conn.execute("SELECT id, family_name, COALESCE(plan_key,'free') FROM families WHERE id = ?", (fid,)).fetchone()
        if not fam_row:
            handler._send_json({"error": "Family not found"}, 404); return True
        members_out = []
        for m in conn.execute("SELECT id, name, age FROM family_members WHERE family_id = ?", (fid,)).fetchall():
            prefs = get_sharing(conn.cursor(), m[0])
            st = ctx["compute_member_state"](conn, m[0])
            redacted = ctx["redact_state"](st, prefs)
            labs = conn.execute("""
                SELECT id, program_id, file_name, report_date, phase, extracted_json, verification_status, verified_by_name, verified_at
                FROM lab_documents WHERE member_id = ? ORDER BY id DESC LIMIT 10
            """, (m[0],)).fetchall()
            meds = get_member_medications_payload(conn, m[0]) if prefs.get("share_medicines", True) else {"hidden": True, "today_doses": []}
            progs = conn.execute("""
                SELECT p.id, p.status, p.current_week, p.goals_json, t.name_en
                FROM programs p JOIN program_templates t ON p.template_id = t.id WHERE p.member_id = ? ORDER BY p.id DESC LIMIT 3
            """, (m[0],)).fetchall()
            members_out.append({
                "id": m[0], "name": m[1], "age": m[2], "sharing_prefs": prefs,
                "vitals": redacted.get("vitals"), "alerts": redacted.get("care_alerts", []),
                "medications": meds,
                "labs": [{"id": l[0], "program_id": l[1], "file_name": l[2], "report_date": l[3], "phase": l[4], "extracted": _parse_json(l[5], []), "verification_status": l[6], "verified_by_name": l[7], "verified_at": l[8]} for l in labs],
                "programs": [{"id": p[0], "status": p[1], "current_week": p[2], "goals": _parse_json(p[3], []), "template_name": p[4]} for p in progs],
            })
        calls = conn.execute("""
            SELECT id, member_id, program_id, scheduled_at_utc, status, mood_note, adherence_barriers, food_issues, symptoms_mentioned, actions_agreed, escalate_to_clinician, caregiver_rating, completed_at
            FROM care_calls WHERE family_id = ? ORDER BY id DESC LIMIT 20
        """, (fid,)).fetchall()
        tasks = conn.execute("SELECT id, title, assignee_name, due_date, status FROM care_tasks WHERE family_id = ? ORDER BY id DESC LIMIT 20", (fid,)).fetchall()
        write_audit(conn, user, "care_partner_family_view", "family", fid)
        conn.commit()
        handler._send_json({
            "family_id": fid, "family_name": fam_row[1], "plan_key": fam_row[2],
            "parent_local_time": _ist_time_str(),
            "members": members_out,
            "calls": [{"id": c[0], "member_id": c[1], "program_id": c[2], "scheduled_at_utc": c[3], "status": c[4], "mood_note": c[5], "adherence_barriers": c[6], "food_issues": c[7], "symptoms_mentioned": c[8], "actions_agreed": c[9], "escalate_to_clinician": bool(c[10]), "caregiver_rating": c[11], "completed_at": c[12]} for c in calls],
            "tasks": [{"id": x[0], "title": x[1], "assignee_name": x[2], "due_date": x[3], "status": x[4]} for x in tasks],
            "scope_notice": "Care Partners are dietitians/coordinators, not prescribers. Never prescribe, change doses, or diagnose.",
        })
        return True

    # ---------- ADMIN PHASE B OVERVIEW ----------
    if path == "/api/admin/phase-b":
        if not is_admin:
            handler._send_json({"error": "Platform admin access required"}, 403); return True
        tpls = [{"id": r[0], "slug": r[1], "name_en": r[2], "status": r[3], "reviewer_name": r[4]} for r in conn.execute("SELECT id, slug, name_en, status, reviewer_name FROM program_templates ORDER BY id ASC").fetchall()]
        rules = [{"id": r[0], "metric": r[1], "operator": r[2], "threshold_value": r[3], "severity": r[4], "status": r[5], "reviewer_name": r[6]} for r in conn.execute("SELECT id, metric, operator, threshold_value, severity, status, reviewer_name FROM alert_rules ORDER BY id ASC").fetchall()]
        orders = [{"id": r[0], "family_id": r[1], "plan_key": r[2], "currency": r[3], "amount_cents": r[4], "provider": r[5], "status": r[6], "created_at": r[7]} for r in conn.execute("SELECT id, family_id, plan_key, currency, amount_cents, provider, status, created_at FROM billing_orders ORDER BY id DESC LIMIT 50").fetchall()]
        partners = [{"id": r[0], "full_name": r[1], "email": r[2]} for r in conn.execute("SELECT id, full_name, email FROM users WHERE role = 'care_partner'").fetchall()]
        assigns = [{"id": r[0], "care_partner_user_id": r[1], "family_id": r[2], "status": r[3]} for r in conn.execute("SELECT id, care_partner_user_id, family_id, status FROM care_assignments WHERE status = 'active'").fetchall()]
        ratings = [r[0] for r in conn.execute("SELECT caregiver_rating FROM care_calls WHERE caregiver_rating IS NOT NULL").fetchall()]
        avg_r = round(sum(ratings) / len(ratings), 2) if ratings else None
        handler._send_json({
            "program_templates": tpls, "alert_rules": rules, "billing_orders": orders,
            "care_partners": partners, "care_assignments": assigns, "avg_call_rating": avg_r,
        })
        return True

    return False


def handle_post(handler, conn, user, path, data, ctx):
    is_flag = ctx["is_flag"]
    crole = ctx["canonical_role"](user.get("role"))
    verify_member = ctx["verify_member"]
    is_admin = ctx["is_admin"](user)
    write_audit = ctx["write_audit"]
    write_consent = ctx["write_consent"]
    record_event = ctx["record_event"]
    resolve_mid = ctx["resolve_member_id"]
    cur = conn.cursor()

    # ---------- MEDICATIONS (alerts_v2) ----------
    if path == "/api/medications":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        mid = resolve_mid(conn, user, None, data.get("member_id"))
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False, require_write=True)
        if not ok:
            handler._send_json({"error": err}, code); return True
        if not data.get("prescriber_approved"):
            handler._send_json({"error": "Please confirm the prescriber has approved this medicine or change."}, 400); return True
        name = (data.get("name") or "").strip()
        if not name:
            handler._send_json({"error": "Medicine name is required"}, 400); return True
        times = data.get("schedule_times") or ["08:00"]
        if isinstance(times, str):
            times = [x.strip() for x in times.split(",") if x.strip()]
        med_id = _safe_int(data.get("id"))
        if med_id:
            cur.execute("""
                UPDATE medications SET name=?, strength=?, prescribed_dose=?, schedule_times_json=?,
                    with_food=?, quantity_remaining=?, refill_threshold_days=?, priority=?, prescriber_name=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND member_id=?
            """, (name, (data.get("strength") or "")[:60], (data.get("prescribed_dose") or "")[:120],
                  json.dumps(times), data.get("with_food") or "after", int(data.get("quantity_remaining", 30)),
                  int(data.get("refill_threshold_days", 7)), "high" if data.get("priority") == "high" else "normal",
                  (data.get("prescriber_name") or "")[:100], med_id, mid))
            ctype = "updated"
        else:
            cur.execute("""
                INSERT INTO medications (member_id, name, strength, prescribed_dose, schedule_times_json, with_food, start_date, prescriber_name, quantity_remaining, refill_threshold_days, priority, active, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """, (mid, name[:120], (data.get("strength") or "")[:60], (data.get("prescribed_dose") or "")[:120],
                  json.dumps(times), data.get("with_food") or "after", data.get("start_date") or _today_str(),
                  (data.get("prescriber_name") or "")[:100], int(data.get("quantity_remaining", 30)),
                  int(data.get("refill_threshold_days", 7)), "high" if data.get("priority") == "high" else "normal", user["id"]))
            med_id = cur.lastrowid
            ctype = "created"
        cur.execute("""
            INSERT INTO medication_change_logs (medication_id, member_id, changed_by_user_id, changed_by_name, change_type, prescriber_approved, summary, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
        """, (med_id, mid, user["id"], user.get("full_name", ""), ctype, f"{ctype} schedule", _utc_now_str()))
        write_audit(conn, user, f"medication_{ctype}", "medication", med_id, metadata={"prescriber_approved": True})
        conn.commit()
        handler._send_json({"success": True, "medication_id": med_id})
        return True

    if path.startswith("/api/medications/") and path.endswith("/dose"):
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        try:
            med_id = int(path.split("/api/medications/")[1].split("/")[0])
        except Exception:
            handler._send_json({"error": "Invalid medication ID"}, 400); return True
        mrow = cur.execute("SELECT member_id, quantity_remaining FROM medications WHERE id = ?", (med_id,)).fetchone()
        if not mrow:
            handler._send_json({"error": "Medication not found"}, 404); return True
        ok, err, code = verify_member(conn, user, mrow[0], require_caregiver=False, require_write=True)
        if not ok:
            handler._send_json({"error": err}, code); return True
        st = data.get("status") if data.get("status") in ("taken", "skipped", "late") else "taken"
        sched = (data.get("scheduled_time") or "08:00")[:10]
        cur.execute("""
            INSERT OR REPLACE INTO dose_logs (medication_id, member_id, log_date, scheduled_time, status, skip_reason, logged_by_user_id, channel, logged_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (med_id, mrow[0], _today_str(), sched, st, (data.get("skip_reason") or "")[:200], user["id"], data.get("channel") or "app", _utc_now_str()))
        if st == "taken" and (mrow[1] or 0) > 0:
            cur.execute("UPDATE medications SET quantity_remaining = MAX(0, quantity_remaining - 1) WHERE id = ?", (med_id,))
        record_event(conn, "medicine_logged", {"status": st}, user, "")
        write_audit(conn, user, "dose_logged", "medication", med_id, metadata={"status": st})
        conn.commit()
        handler._send_json({"success": True, "status": st})
        return True

    # ---------- ALERT RULES, EVALUATE, ACK, DIGEST ----------
    if path.startswith("/api/alert-rules/") and path.endswith("/approve"):
        if crole not in ("clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Clinical Reviewer role required"}, 403); return True
        rid = int(path.split("/api/alert-rules/")[1].split("/")[0])
        cur.execute("UPDATE alert_rules SET status='approved', reviewer_name=?, reviewer_signed_at=? WHERE id=?",
                    (user.get("full_name", "Reviewer"), _utc_now_str(), rid))
        write_audit(conn, user, "alert_rule_approved", "alert_rule", rid)
        conn.commit()
        handler._send_json({"success": True})
        return True

    if path == "/api/alert-rules":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        if crole not in ("caregiver_primary", "clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Permission denied"}, 403); return True
        rule_mid = None
        if data.get("member_id") not in (None, ""):
            rule_mid = _safe_int(data.get("member_id"))
            if not rule_mid:
                handler._send_json({"error": "Invalid member_id"}, 400); return True
            ok, err, code = verify_member(conn, user, rule_mid, require_caregiver=True)
            if not ok:
                handler._send_json({"error": err}, code); return True
        elif not is_admin and crole != "clinical_reviewer":
            handler._send_json({"error": "Only platform admins or clinical reviewers can create global alert rules."}, 403); return True
        try:
            th_val = float(data.get("threshold_value", 180))
            grace_val = int(data.get("grace_minutes", 0))
        except (ValueError, TypeError):
            handler._send_json({"error": "Invalid threshold_value or grace_minutes."}, 400); return True
        if not (0 <= th_val <= 1000) or not (0 <= grace_val <= 1440):
            handler._send_json({"error": "threshold_value (0–1000) or grace_minutes (0–1440) out of bounds."}, 400); return True
        cur.execute("""
            INSERT INTO alert_rules (scope, member_id, metric, operator, threshold_value, severity, grace_minutes, status, active)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', 1)
        """, ("member" if rule_mid else "global", rule_mid,
              (data.get("metric") or "bp_systolic")[:40], data.get("operator") if data.get("operator") in (">=", ">", "<=", "<", "==") else ">=",
              th_val, data.get("severity") if data.get("severity") in ("info", "watch", "urgent") else "watch",
              grace_val))
        write_audit(conn, user, "alert_rule_created", "alert_rule", cur.lastrowid)
        conn.commit()
        handler._send_json({"success": True, "id": cur.lastrowid})
        return True

    if path == "/api/alerts/evaluate":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        mid = resolve_mid(conn, user, None, data.get("member_id"))
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        opened = evaluate_member_alerts(conn, mid, user, write_audit)
        handler._send_json({"success": True, "opened_alerts": opened})
        return True

    if path.startswith("/api/alerts/") and path.endswith("/ack"):
        aid = int(path.split("/api/alerts/")[1].split("/")[0])
        arow = cur.execute("SELECT member_id FROM care_alerts WHERE id = ?", (aid,)).fetchone()
        if not arow:
            handler._send_json({"error": "Alert not found"}, 404); return True
        ok, err, code = verify_member(conn, user, arow[0], require_caregiver=False, require_write=True)
        if not ok:
            handler._send_json({"error": err}, code); return True
        now_s = _utc_now_str()
        cur.execute("UPDATE alert_escalations SET status='acknowledged', acknowledged_by=?, acknowledged_at=? WHERE alert_id=?",
                    (user.get("full_name", ""), now_s, aid))
        cur.execute("UPDATE care_alerts SET status='resolved', resolved_at=? WHERE id=?", (now_s, aid))
        write_audit(conn, user, "alert_acknowledged", "care_alert", aid)
        record_event(conn, "alert_acknowledged", {}, user, "")
        conn.commit()
        handler._send_json({"success": True})
        return True

    if path == "/api/digest/weekly":
        if not is_flag(conn, "alerts_v2"):
            handler._send_json({"error": "Feature disabled (alerts_v2)"}, 403); return True
        mid = resolve_mid(conn, user, None, data.get("member_id"))
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
        if not ok:
            handler._send_json({"error": err}, code); return True
        fam_id = cur.execute("SELECT family_id FROM family_members WHERE id = ?", (mid,)).fetchone()[0]
        dig = generate_weekly_digest(conn, fam_id, mid, ctx["compute_member_state"])
        record_event(conn, "digest_opened", {}, user, "")
        conn.commit()
        handler._send_json({"success": True, "digest": dig})
        return True

    # ---------- BILLING CHECKOUT ----------
    if path == "/api/billing/checkout":
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        if crole not in ("caregiver_primary", "platform_admin") and not is_admin:
            handler._send_json({"error": "Primary caregiver role required for billing"}, 403); return True
        plan_key = (data.get("plan_key") or "program_90d").strip()
        currency = (data.get("currency") or "INR").upper()
        prow = cur.execute("SELECT plan_key, price_usd_once, price_usd_monthly, billing_mode FROM plan_configs WHERE plan_key = ?", (plan_key,)).fetchone()
        if not prow:
            handler._send_json({"error": "Plan not found"}, 404); return True
        rate = float(ctx["business_config"].get("currencies", {}).get(currency, {}).get("rate_from_usd", 1.0))
        usd = float(prow[1] if prow[3] == "one_off" else prow[2])
        amount_cents = int(round(usd * rate * 100))
        provider = get_billing_provider()
        cur.execute("""
            INSERT INTO billing_orders (family_id, user_id, plan_key, currency, amount_cents, billing_mode, provider, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (user["family_id"], user["id"], plan_key, currency, amount_cents, prow[3], provider.name, _utc_now_str()))
        oid = cur.lastrowid
        sess = provider.create_checkout(oid, prow, currency, amount_cents, os.environ.get("APP_BASE_URL", ""))
        cur.execute("UPDATE billing_orders SET provider_session_id = ? WHERE id = ?", (sess["session_id"], oid))
        record_event(conn, "checkout_started", {"plan_key": plan_key, "currency": currency}, user, "")
        write_audit(conn, user, "checkout_started", "billing_order", oid, metadata={"plan_key": plan_key, "currency": currency})
        conn.commit()
        handler._send_json({"success": True, "order_id": oid, "currency": currency, "amount_cents": amount_cents, **sess})
        return True

    if path.startswith("/api/billing/test-complete/"):
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        oid = int(path.split("/api/billing/test-complete/")[1].split("/")[0])
        ord_row = cur.execute("SELECT id, family_id, plan_key, status FROM billing_orders WHERE id = ?", (oid,)).fetchone()
        if not ord_row:
            handler._send_json({"error": "Order not found"}, 404); return True
        if ord_row[1] != user["family_id"] and not is_admin:
            handler._send_json({"error": "Access denied"}, 403); return True
        if ord_row[3] != "paid":
            cur.execute("UPDATE billing_orders SET status='paid', paid_at=?, provider_payment_intent=? WHERE id=?",
                        (_utc_now_str(), f"pi_test_{oid}", oid))
            if ord_row[2] == "program_90d":
                grant_program_entitlements(conn, ord_row[1], f"order:{oid}", days=90)
            cur.execute("UPDATE families SET plan_key = ? WHERE id = ?", (ord_row[2], ord_row[1]))
            write_audit(conn, user, "billing_order_paid", "billing_order", oid, metadata={"test_mode": True})
            record_event(conn, "checkout_completed", {"plan_key": ord_row[2]}, user, "")
            conn.commit()
        handler._send_json({"success": True, "order_id": oid, "status": "paid"})
        return True

    # ---------- PROGRAMS & LAB VERIFICATION ----------
    if path.startswith("/api/program-templates/") and path.endswith("/approve"):
        if crole not in ("clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Clinical Reviewer role required"}, 403); return True
        tid = int(path.split("/api/program-templates/")[1].split("/")[0])
        cur.execute("UPDATE program_templates SET status='approved', reviewer_user_id=?, reviewer_name=?, reviewer_signed_at=? WHERE id=?",
                    (user["id"], user.get("full_name", "Reviewer"), _utc_now_str(), tid))
        write_audit(conn, user, "program_template_approved", "program_template", tid)
        conn.commit()
        handler._send_json({"success": True})
        return True

    if path == "/api/programs/enrol":
        if not is_flag(conn, "programs"):
            handler._send_json({"error": "Feature disabled (programs)"}, 403); return True
        if crole not in ("caregiver_primary", "platform_admin") and not is_admin:
            handler._send_json({"error": "Primary caregiver role required"}, 403); return True
        if not check_entitlement(conn, user["family_id"], "program_access"):
            handler._send_json({"error": "90-Day Program entitlement required. Complete checkout first."}, 403); return True
        mid = resolve_mid(conn, user, None, data.get("member_id"))
        ok, err, code = verify_member(conn, user, mid, require_caregiver=True)
        if not ok:
            handler._send_json({"error": err}, code); return True
        if not data.get("parent_consent_accepted"):
            handler._send_json({"error": "Parent consent is required before starting a 90-Day Program."}, 400); return True
        tid = _safe_int(data.get("template_id"))
        trow = cur.execute("SELECT id, status, duration_days FROM program_templates WHERE id = ?", (tid,)).fetchone()
        if not trow:
            handler._send_json({"error": "Program template not found"}, 404); return True
        if trow[1] != "approved":
            handler._send_json({"error": "Program template is still a draft and requires Clinical Reviewer sign-off."}, 400); return True
        sd = _today_str()
        ed = (_ist_now() + timedelta(days=int(trow[2] or 90))).strftime("%Y-%m-%d")
        now_s = _utc_now_str()
        cur.execute("""
            INSERT INTO programs (family_id, member_id, template_id, status, start_date, end_date, current_week, goals_json, parent_consent_at, enrolled_by_user_id, created_at)
            VALUES (?, ?, ?, 'active', ?, ?, 1, '[]', ?, ?, ?)
        """, (user["family_id"], mid, tid, sd, ed, now_s, user["id"], now_s))
        pid = cur.lastrowid
        write_consent(conn, mid, user, "program_90d_enrolment", True, {"program_id": pid})
        write_audit(conn, user, "program_enrolled", "program", pid)
        record_event(conn, "program_started", {"template_id": tid}, user, "")
        conn.commit()
        handler._send_json({"success": True, "program_id": pid, "start_date": sd, "end_date": ed})
        return True

    if path.startswith("/api/programs/") and path.endswith("/goals"):
        pid = int(path.split("/api/programs/")[1].split("/")[0])
        pr = cur.execute("SELECT member_id FROM programs WHERE id = ?", (pid,)).fetchone()
        if not pr:
            handler._send_json({"error": "Program not found"}, 404); return True
        ok, err, code = verify_member(conn, user, pr[0], require_caregiver=False, require_write=True)
        if not ok:
            handler._send_json({"error": err}, code); return True
        goals = data.get("goals") if isinstance(data.get("goals"), list) else []
        clean = [{"title": (g.get("title") if isinstance(g, dict) else str(g))[:160], "status": (g.get("status", "active") if isinstance(g, dict) else "active")} for g in goals[:5]]
        cur.execute("UPDATE programs SET goals_json = ? WHERE id = ?", (json.dumps(clean), pid))
        write_audit(conn, user, "program_goals_updated", "program", pid)
        conn.commit()
        handler._send_json({"success": True, "goals": clean})
        return True

    if path == "/api/labs/upload":
        if not is_flag(conn, "lab_extract"):
            handler._send_json({"error": "Feature disabled (lab_extract)"}, 403); return True
        mid = resolve_mid(conn, user, None, data.get("member_id"))
        ok, err, code = verify_member(conn, user, mid, require_caregiver=False, require_write=True)
        if not ok:
            handler._send_json({"error": err}, code); return True
        fam_id = cur.execute("SELECT family_id FROM family_members WHERE id = ?", (mid,)).fetchone()[0]
        raw_items = data.get("extracted_values")
        if isinstance(raw_items, list) and raw_items:
            extracted = [normalize_lab_item(x) for x in raw_items if isinstance(x, dict)]
        else:
            extracted = extract_labs_from_text(data.get("report_text") or "")
        phase = "final" if data.get("phase") == "final" else "baseline"
        cur.execute("""
            INSERT INTO lab_documents (family_id, member_id, program_id, file_name, mime_type, file_b64, report_date, phase, extracted_json, verification_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (fam_id, mid, _safe_int(data.get("program_id")), (data.get("file_name") or "lab-report.jpg")[:160],
              (data.get("mime_type") or "image/jpeg")[:80], (data.get("file_b64") or "")[:4_500_000],
              data.get("report_date") or _today_str(), phase, json.dumps(extracted), _utc_now_str()))
        lid = cur.lastrowid
        write_audit(conn, user, "lab_uploaded", "lab_document", lid, metadata={"phase": phase, "count": len(extracted)})
        conn.commit()
        handler._send_json({"success": True, "lab_id": lid, "verification_status": "pending", "extracted": extracted})
        return True

    if path.startswith("/api/labs/") and path.endswith("/verify"):
        if not is_flag(conn, "lab_extract"):
            handler._send_json({"error": "Feature disabled (lab_extract)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Care Partner or Clinical Reviewer role required to verify labs"}, 403); return True
        lid = int(path.split("/api/labs/")[1].split("/")[0])
        lrow = cur.execute("SELECT family_id, member_id, program_id, report_date, phase, extracted_json FROM lab_documents WHERE id = ?", (lid,)).fetchone()
        if not lrow:
            handler._send_json({"error": "Lab document not found"}, 404); return True
        if crole == "care_partner":
            assigned = cur.execute("SELECT id FROM care_assignments WHERE care_partner_user_id = ? AND family_id = ? AND status = 'active'", (user["id"], lrow[0])).fetchone()
            if not assigned:
                write_audit(conn, user, "access_denied_unassigned_family", "lab_document", lid)
                conn.commit()
                handler._send_json({"error": "Not assigned to this family"}, 403); return True
        items = data.get("verified_values") if isinstance(data.get("verified_values"), list) else _parse_json(lrow[5], [])
        norm_items = [normalize_lab_item(x) for x in items if isinstance(x, dict)]
        now_s = _utc_now_str()
        vname = user.get("full_name", "Care Partner")
        cur.execute("DELETE FROM verified_measurements WHERE lab_document_id = ?", (lid,))
        for it in norm_items:
            if it["value"] is None:
                continue
            cur.execute("""
                INSERT INTO verified_measurements (member_id, program_id, lab_document_id, metric_key, value, unit, original_value, original_unit, reference_range, implausible_flag, source, phase, verified_by_user_id, verified_by_name, verified_at, measured_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'lab_upload', ?, ?, ?, ?, ?)
            """, (lrow[1], lrow[2], lid, it["metric_key"], it["value"], it["unit"], it["original_value"], it["original_unit"],
                  it["reference_range"], 1 if it["implausible_flag"] else 0, lrow[4], user["id"], vname, now_s, lrow[3]))
        cur.execute("UPDATE lab_documents SET extracted_json=?, verification_status='verified', verified_by_user_id=?, verified_by_name=?, verified_at=? WHERE id=?",
                    (json.dumps(norm_items), user["id"], vname, now_s, lid))
        write_audit(conn, user, "lab_verified", "lab_document", lid, metadata={"count": len(norm_items)})
        conn.commit()
        handler._send_json({"success": True, "lab_id": lid, "verification_status": "verified", "verified_by": vname, "verified_measurements": norm_items})
        return True

    # ---------- CARE PARTNER CALLS, TASKS, ESCALATIONS, HANDOVER ----------
    if path == "/api/care-partner/calls":
        if not is_flag(conn, "care_partner"):
            handler._send_json({"error": "Feature disabled (care_partner)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Care Partner role required"}, 403); return True
        mid = _safe_int(data.get("member_id"))
        mrow = cur.execute("SELECT family_id FROM family_members WHERE id = ?", (mid,)).fetchone() if mid else None
        fid = mrow[0] if mrow else _safe_int(data.get("family_id"))
        if not fid:
            handler._send_json({"error": "Valid family_id or member_id required"}, 400); return True
        if crole == "care_partner":
            assigned = cur.execute("SELECT id FROM care_assignments WHERE care_partner_user_id = ? AND family_id = ? AND status = 'active'", (user["id"], fid)).fetchone()
            if not assigned:
                write_audit(conn, user, "access_denied_unassigned_family", "family", fid)
                conn.commit()
                handler._send_json({"error": "Not assigned to this family"}, 403); return True
        st = "completed" if data.get("status") == "completed" else "scheduled"
        pid = _safe_int(data.get("program_id"))
        cur.execute("""
            INSERT INTO care_calls (family_id, member_id, program_id, care_partner_user_id, scheduled_at_utc, status,
                completed_at, mood_note, adherence_barriers, food_issues, symptoms_mentioned, actions_agreed, next_call_at,
                escalate_to_clinician, shareable_summary_en, shareable_summary_hi, shared_with_caregiver, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (fid, mid or 0, pid, user["id"], data.get("scheduled_at_utc") or _utc_now_str(), st,
              _utc_now_str() if st == "completed" else "",
              (data.get("mood_note") or "")[:300], (data.get("adherence_barriers") or "")[:500],
              (data.get("food_issues") or "")[:500], (data.get("symptoms_mentioned") or "")[:500],
              (data.get("actions_agreed") or "")[:500], (data.get("next_call_at") or "")[:40],
              1 if data.get("escalate_to_clinician") else 0,
              (data.get("shareable_summary_en") or data.get("actions_agreed") or "")[:600],
              (data.get("shareable_summary_hi") or data.get("actions_agreed") or "")[:600],
              1 if data.get("shared_with_caregiver", True) else 0, _utc_now_str()))
        cid = cur.lastrowid
        if st == "completed":
            if pid:
                cur.execute("UPDATE programs SET current_week = MIN(12, current_week + 1) WHERE id = ?", (pid,))
            import phase_c
            phase_c.on_first_call_completed(conn, fid, user, write_audit, record_event)
            record_event(conn, "weekly_call_completed", {"escalated": bool(data.get("escalate_to_clinician"))}, user, "")
        write_audit(conn, user, f"care_call_{st}", "care_call", cid, metadata={"escalate": bool(data.get("escalate_to_clinician"))})
        conn.commit()
        handler._send_json({"success": True, "call_id": cid, "status": st})
        return True

    if path.startswith("/api/care-partner/calls/") and path.endswith("/rate"):
        cid = int(path.split("/api/care-partner/calls/")[1].split("/")[0])
        crow = cur.execute("SELECT family_id FROM care_calls WHERE id = ?", (cid,)).fetchone()
        if not crow:
            handler._send_json({"error": "Call not found"}, 404); return True
        if crow[0] != user["family_id"] and not is_admin:
            handler._send_json({"error": "Access denied"}, 403); return True
        rating = max(1, min(5, _safe_int(data.get("rating"), 5)))
        cur.execute("UPDATE care_calls SET caregiver_rating = ?, caregiver_feedback = ? WHERE id = ?",
                    (rating, (data.get("feedback") or "")[:400], cid))
        write_audit(conn, user, "care_call_rated", "care_call", cid, metadata={"rating": rating})
        conn.commit()
        handler._send_json({"success": True, "rating": rating})
        return True

    if path == "/api/care-partner/tasks":
        if not is_flag(conn, "care_partner"):
            handler._send_json({"error": "Feature disabled (care_partner)"}, 403); return True
        fid = _safe_int(data.get("family_id")) or user["family_id"]
        if crole == "care_partner":
            if not cur.execute("SELECT id FROM care_assignments WHERE care_partner_user_id=? AND family_id=? AND status='active'", (user["id"], fid)).fetchone():
                handler._send_json({"error": "Not assigned to this family"}, 403); return True
        cur.execute("""
            INSERT INTO care_tasks (family_id, member_id, assignee_role, assignee_name, title, due_date, status, created_by_user_id, created_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)
        """, (fid, _safe_int(data.get("member_id")), data.get("assignee_role") or "caregiver_primary",
              (data.get("assignee_name") or "Primary caregiver")[:100], (data.get("title") or "").strip()[:200],
              data.get("due_date") or _today_str(), user["id"], user.get("full_name", ""), _utc_now_str()))
        write_audit(conn, user, "care_task_created", "care_task", cur.lastrowid)
        conn.commit()
        handler._send_json({"success": True, "task_id": cur.lastrowid})
        return True

    if path.startswith("/api/care-partner/tasks/") and path.endswith("/toggle"):
        tid = int(path.split("/api/care-partner/tasks/")[1].split("/")[0])
        trow = cur.execute("SELECT family_id, status FROM care_tasks WHERE id = ?", (tid,)).fetchone()
        if not trow:
            handler._send_json({"error": "Task not found"}, 404); return True
        if trow[0] != user["family_id"] and crole not in ("care_partner", "platform_admin") and not is_admin:
            handler._send_json({"error": "Access denied"}, 403); return True
        nst = "done" if trow[1] != "done" else "open"
        cur.execute("UPDATE care_tasks SET status = ? WHERE id = ?", (nst, tid))
        conn.commit()
        handler._send_json({"success": True, "status": nst})
        return True

    if path == "/api/care-partner/escalate":
        if not is_flag(conn, "care_partner"):
            handler._send_json({"error": "Feature disabled (care_partner)"}, 403); return True
        if crole not in ("care_partner", "clinical_reviewer", "platform_admin") and not is_admin:
            handler._send_json({"error": "Care Partner role required"}, 403); return True
        kind = data.get("kind") or "notify_caregiver"
        fid = _safe_int(data.get("family_id")) or 0
        write_audit(conn, user, f"care_partner_escalation_{kind}", "family", fid, reason=(data.get("note") or "")[:300])
        conn.commit()
        handler._send_json({"success": True, "kind": kind, "emergency_guidance": "Call 112 in India for emergencies."})
        return True

    if path == "/api/care-partner/handover":
        if not is_flag(conn, "care_partner"):
            handler._send_json({"error": "Feature disabled (care_partner)"}, 403); return True
        if crole not in ("care_partner", "platform_admin") and not is_admin:
            handler._send_json({"error": "Care Partner role required"}, 403); return True
        fid = _safe_int(data.get("family_id")) or 0
        cur.execute("INSERT INTO care_handovers (family_id, from_partner_id, to_partner_id, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                    (fid, user["id"], _safe_int(data.get("to_partner_id")), (data.get("notes") or "")[:800], _utc_now_str()))
        write_audit(conn, user, "care_partner_handover", "family", fid)
        conn.commit()
        handler._send_json({"success": True})
        return True

    # ---------- ADMIN ASSIGN PARTNER ----------
    if path == "/api/admin/assign-partner":
        if not is_admin:
            handler._send_json({"error": "Platform admin access required"}, 403); return True
        cp_id = _safe_int(data.get("care_partner_user_id"))
        fid = _safe_int(data.get("family_id"))
        if not cp_id or not fid:
            handler._send_json({"error": "care_partner_user_id and family_id required"}, 400); return True
        cur.execute("INSERT INTO care_assignments (care_partner_user_id, family_id, status) VALUES (?, ?, 'active')", (cp_id, fid))
        write_audit(conn, user, "care_partner_assigned", "family", fid, metadata={"care_partner_user_id": cp_id})
        conn.commit()
        handler._send_json({"success": True})
        return True

    return False
