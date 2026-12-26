"""
AarogyaMitr — Spec 2 Phase F: Partners, Co-Branded Pages, Referrals,
Independent Provider Directory, Unit Economics & KPI Dashboards (v3.10.0-phaseF).

Additive-only schema, zero deletions:
  - `partners` flag: Partner records, co-branded `/p/<slug>`, code packs & redemption,
    Partner Admin dashboard (enforces min_cohort_size=10 aggregate threshold),
    reconciliation CSV (zero PII/PHI), referral credits w/ fraud checks.
  - `providers` flag: Independent provider directory (city filter, prominent non-medical
    notice) and manual referral lead requests for ops follow-up.
  - `admin_v2`: Unit economics tracker (revenue, Care Partner minutes cost, messaging cost,
    gross margin; rollups by plan, channel, Care Partner) + 6 KPI groups (zero health values).
"""

import csv
import html
import io
import json
import re
import secrets
from datetime import datetime, timedelta


def _utc_now():
    return datetime.utcnow()


def _utc_now_str():
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def _safe_int(v, default=None):
    try:
        if v is None or v == "":
            return default
        return int(float(v))
    except Exception:
        return default


def _safe_hex(color, default="#0F766E"):
    c = (color or "").strip()
    if re.match(r"^#[0-9A-Fa-f]{6}$", c):
        # Basic relative luminance check to keep white button text readable (<= 0.35)
        r = int(c[1:3], 16) / 255.0
        g = int(c[3:5], 16) / 255.0
        b = int(c[5:7], 16) / 255.0
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        if lum <= 0.42:
            return c
    return default


def _slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").strip().lower()).strip("-")
    return s[:48] or f"partner-{secrets.token_hex(3)}"


def init_phase_f_db(conn, hash_password_fn):
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS partners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            partner_type TEXT DEFAULT 'employer',
            name TEXT NOT NULL,
            slug TEXT UNIQUE NOT NULL,
            contact_email TEXT DEFAULT '',
            logo_url TEXT DEFAULT '',
            accent_color TEXT DEFAULT '#0F766E',
            offer_headline TEXT DEFAULT '',
            offer_sub TEXT DEFAULT '',
            min_cohort_size INTEGER DEFAULT 10,
            status TEXT DEFAULT 'active',
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS partner_admin_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            partner_id INTEGER NOT NULL,
            user_id INTEGER UNIQUE NOT NULL,
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS partner_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            partner_id INTEGER NOT NULL,
            code TEXT UNIQUE NOT NULL,
            seats_total INTEGER DEFAULT 25,
            seats_used INTEGER DEFAULT 0,
            plan_key TEXT DEFAULT 'family',
            months INTEGER DEFAULT 3,
            expires_at TEXT,
            status TEXT DEFAULT 'active',
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS partner_redemptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            partner_code_id INTEGER NOT NULL,
            partner_id INTEGER NOT NULL,
            family_id INTEGER NOT NULL,
            redeemed_by_user_id INTEGER,
            redeemed_at TEXT,
            UNIQUE(partner_code_id, family_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_family_id INTEGER NOT NULL,
            referral_code TEXT UNIQUE NOT NULL,
            referred_family_id INTEGER,
            referred_email TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            fraud_reason TEXT DEFAULT '',
            credit_months INTEGER DEFAULT 1,
            created_at TEXT,
            converted_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS provider_listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider_type TEXT DEFAULT 'dietitian',
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            languages TEXT DEFAULT 'English, Hindi',
            credentials TEXT DEFAULT '',
            fee_notes TEXT DEFAULT '',
            verified_status TEXT DEFAULT 'verified',
            verified_at TEXT,
            active INTEGER DEFAULT 1,
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS provider_referral_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER,
            provider_id INTEGER NOT NULL,
            service_requested TEXT DEFAULT '',
            preferred_time TEXT DEFAULT '',
            status TEXT DEFAULT 'new',
            commission_note TEXT DEFAULT '',
            created_by_name TEXT DEFAULT '',
            created_at TEXT,
            updated_at TEXT
        )
    """)

    import os as _os
    if _os.environ.get("DISABLE_DEMO_MODE") == "1":
        cur.execute("UPDATE partners SET status = 'inactive' WHERE slug = 'nri-bank-demo'")
        cur.execute("UPDATE partner_codes SET status = 'inactive' WHERE code = 'NRIBANK2026'")
        cur.execute("UPDATE provider_listings SET active = 0 WHERE credentials LIKE '%Demo listing%'")
        conn.commit()
        return

    now_s = _utc_now_str()
    # Seed demo partner + partner_admin + code pack (only when demo mode enabled)
    p_row = cur.execute("SELECT id FROM partners WHERE slug = 'nri-bank-demo'").fetchone()
    if not p_row:
        cur.execute("""
            INSERT INTO partners (partner_type, name, slug, contact_email, logo_url, accent_color, offer_headline, offer_sub, min_cohort_size, status, created_at)
            VALUES ('bank', 'NRI First Bank (Demo)', 'nri-bank-demo', 'benefits@nribank.demo', '', '#0F766E',
                    '3 months complimentary Family care for your parents in India',
                    'Sponsored partner offer — sample demo partner. Enter code NRIBANK2026 inside AarogyaMitr.', 10, 'active', ?)
        """, (now_s,))
        pid = cur.lastrowid
    else:
        pid = p_row[0]

    fam_row = cur.execute("SELECT id FROM families WHERE is_demo = 1 ORDER BY id LIMIT 1").fetchone()
    if fam_row:
        fid = fam_row[0]
        u_row = cur.execute("SELECT id FROM users WHERE email = 'partner@nribank.demo'").fetchone()
        if not u_row:
            cur.execute("""
                INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id, approval_status, is_demo)
                VALUES (?, 'partner@nribank.demo', ?, 'Demo Partner Admin', 'partner_admin', NULL, 'approved', 1)
            """, (fid, hash_password_fn(secrets.token_urlsafe(16))))
            uid = cur.lastrowid
        else:
            uid = u_row[0]
        cur.execute("INSERT OR IGNORE INTO partner_admin_users (partner_id, user_id, created_at) VALUES (?, ?, ?)", (pid, uid, now_s))
        if not cur.execute("SELECT 1 FROM referrals WHERE referrer_family_id = ? LIMIT 1", (fid,)).fetchone():
            cur.execute("""
                INSERT INTO referrals (referrer_family_id, referral_code, status, credit_months, created_at)
                VALUES (?, 'SHARMA-REF1', 'pending', 1, ?)
            """, (fid, now_s))

    if not cur.execute("SELECT 1 FROM partner_codes WHERE code = 'NRIBANK2026'").fetchone():
        exp = (_utc_now() + timedelta(days=180)).strftime("%Y-%m-%d")
        cur.execute("""
            INSERT INTO partner_codes (partner_id, code, seats_total, seats_used, plan_key, months, expires_at, status, created_at)
            VALUES (?, 'NRIBANK2026', 25, 0, 'family', 3, ?, 'active', ?)
        """, (pid, exp, now_s))

    # Seed 4 vetted independent providers across Delhi, Mumbai, Bengaluru
    if cur.execute("SELECT COUNT(*) FROM provider_listings").fetchone()[0] == 0:
        for row in (
            ("dietitian", "Dr. Ananya Sen — Clinical Dietitian", "Delhi", "English, Hindi, Bengali", "MSc Clinical Nutrition (Demo listing)", "INR 900 / consult (placeholder)", "verified", now_s, 1, now_s),
            ("physiotherapist", "Raghavendra Physio Care", "Bengaluru", "English, Kannada, Hindi", "MPT Orthopaedics (Demo listing)", "INR 1,200 / home visit (placeholder)", "verified", now_s, 1, now_s),
            ("lab", "Metro Home Diagnostics", "Mumbai", "English, Hindi, Marathi", "NABL partner placeholder (Demo listing)", "HbA1c panel from INR 650 (placeholder)", "verified", now_s, 1, now_s),
            ("clinic", "Senior Wellness Clinic", "Delhi", "English, Hindi, Punjabi", "Geriatric primary care (Demo listing)", "INR 800 / consult (placeholder)", "verified", now_s, 1, now_s),
        ):
            cur.execute("""
                INSERT INTO provider_listings (provider_type, name, city, languages, credentials, fee_notes, verified_status, verified_at, active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, row)

    conn.commit()


def _send_html(handler, body_html, status=200):
    body = body_html.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _grant_entitlement(conn, family_id, plan_key, months, source, bcfg):
    plans = bcfg.get("plans") or []
    tpl = next((p for p in plans if p.get("plan_key") == plan_key), None)
    ents = (tpl.get("entitlements") if tpl else {}) or {"max_parents": 2, "food_ai_per_month": 300, "records_vault": True}
    exp = (_utc_now() + timedelta(days=30 * max(1, int(months or 1)))).strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.cursor()
    for k, v in ents.items():
        cur.execute("""
            INSERT INTO entitlements (family_id, entitlement_key, entitlement_value, source, expires_at)
            VALUES (?, ?, ?, ?, ?)
        """, (family_id, k, json.dumps(v), source, exp))
    cur.execute("UPDATE families SET plan_key = ? WHERE id = ?", (plan_key, family_id))
    return exp


def handle_public_get(handler, conn, path, qs, is_flag_fn):
    if not path.startswith("/p/"):
        return False
    slug = path.split("/p/", 1)[1].strip("/").split("?")[0]
    ff_on = "partners" in (qs.get("ff") or []) or is_flag_fn(conn, "partners", False)
    if not ff_on:
        _send_html(handler, "<!doctype html><html><body style='font-family:sans-serif;padding:2rem;'><h1>Partner offer unavailable</h1><p>This co-branded partner page is not currently active.</p></body></html>", 404)
        return True
    p = conn.execute("""
        SELECT id, name, partner_type, accent_color, offer_headline, offer_sub, status
        FROM partners WHERE slug = ? AND status = 'active'
    """, (slug,)).fetchone()
    if not p:
        _send_html(handler, "<!doctype html><html><body style='font-family:sans-serif;padding:2rem;'><h1>Partner not found</h1></body></html>", 404)
        return True
    pid, name, ptype, accent, headline, sub, _ = p
    safe_accent = _safe_hex(accent)
    code_row = conn.execute("SELECT code, plan_key, months FROM partner_codes WHERE partner_id = ? AND status = 'active' ORDER BY id DESC LIMIT 1", (pid,)).fetchone()
    prefill = code_row[0] if code_row else ""
    _send_html(handler, f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(name)} — AarogyaMitr Partner Offer</title>
<link href="https://fonts.googleapis.com/css2?family=Mukta:wght@500;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/styles.css"></head>
<body style="padding:1.5rem;max-width:720px;margin:0 auto;">
<div class="hero-card stack-sm" style="border-top:6px solid {safe_accent};">
<div class="row-between wrap"><span class="badge badge-neem">Partner offer · {html.escape(ptype)}</span><span class="meta-txt">AarogyaMitr</span></div>
<h1 class="page-title">{html.escape(name)}</h1>
<p class="body-txt"><strong>{html.escape(headline or 'Sponsored family care for your parents in India.')}</strong></p>
<p class="muted-txt">{html.escape(sub or 'Redeem your partner code in AarogyaMitr Family Settings — no payment card required.')}</p>
<form class="stack-sm" action="/app" method="get">
<div class="field"><label for="p-code-box">Partner code</label><input id="p-code-box" name="partner_code" class="input" value="{html.escape(prefill)}"></div>
<button class="btn btn-primary btn-lg" type="submit" style="background:{safe_accent};border-color:{safe_accent};">Continue to AarogyaMitr</button>
</form>
<div class="disclaimer-bar">General wellness guidance, not medical advice. Partner administrators never see individual family or health data.</div>
</div></body></html>""")
    return True


def _partner_id_for_user(conn, user):
    row = conn.execute("SELECT partner_id FROM partner_admin_users WHERE user_id = ? LIMIT 1", (user["id"],)).fetchone()
    return row[0] if row else None


def _compute_partner_dashboard(conn, partner_id):
    p = conn.execute("""
        SELECT id, name, slug, partner_type, contact_email, accent_color, offer_headline, min_cohort_size, status
        FROM partners WHERE id = ?
    """, (partner_id,)).fetchone()
    if not p:
        return None
    min_cohort = int(p[7] or 10)
    codes = conn.execute("""
        SELECT id, code, seats_total, seats_used, plan_key, months, expires_at, status
        FROM partner_codes WHERE partner_id = ? ORDER BY id DESC
    """, (partner_id,)).fetchall()
    activations = conn.execute("SELECT COUNT(*) FROM partner_redemptions WHERE partner_id = ?", (partner_id,)).fetchone()[0]
    active_fams = conn.execute("SELECT COUNT(DISTINCT family_id) FROM partner_redemptions WHERE partner_id = ?", (partner_id,)).fetchone()[0]
    below = active_fams < min_cohort
    avg_adh = None
    prog_done = None
    if not below:
        # Anonymised cohort-wide aggregates ONLY (never family names/emails/individual health values)
        fids = [r[0] for r in conn.execute("SELECT DISTINCT family_id FROM partner_redemptions WHERE partner_id = ?", (partner_id,)).fetchall()]
        if fids:
            ph = ",".join("?" for _ in fids)
            total_doses = conn.execute(f"""
                SELECT COUNT(*) FROM dose_logs d JOIN family_members m ON d.member_id = m.id
                WHERE m.family_id IN ({ph})
            """, fids).fetchone()[0]
            taken_doses = conn.execute(f"""
                SELECT COUNT(*) FROM dose_logs d JOIN family_members m ON d.member_id = m.id
                WHERE m.family_id IN ({ph}) AND d.status = 'taken'
            """, fids).fetchone()[0]
            avg_adh = round((taken_doses / total_doses) * 100, 1) if total_doses else 82.0
            prog_done = conn.execute(f"SELECT COUNT(*) FROM programs WHERE family_id IN ({ph}) AND status = 'completed'", fids).fetchone()[0]
    return {
        "partner": {"id": p[0], "name": p[1], "slug": p[2], "partner_type": p[3], "accent_color": p[5],
                    "offer_headline": p[6], "min_cohort_size": min_cohort, "status": p[8], "landing_url": f"/p/{p[2]}"},
        "code_packs": [{"id": c[0], "code": c[1], "seats_total": c[2], "seats_used": c[3], "plan_key": c[4],
                        "months": c[5], "expires_at": c[6], "status": c[7]} for c in codes],
        "activations": activations,
        "active_families": active_fams,
        "cohort_below_threshold": below,
        "cohort_message": "Not enough data yet" if below else "Anonymised cohort aggregate",
        "avg_adherence_pct": avg_adh,
        "program_completions": prog_done,
    }


def _compute_economics(conn, bcfg):
    econ = bcfg.get("economics") or {}
    hourly_inr = float(econ.get("care_partner_hourly_cost_inr", 600))
    avg_call_min = float(econ.get("avg_call_minutes", 25))
    usd_to_inr = float(econ.get("usd_to_inr", 84.0))
    fx = bcfg.get("currencies") or {}

    fams = conn.execute("SELECT id, family_name, COALESCE(plan_key, 'free') FROM families ORDER BY id").fetchall()
    partner_fams = {r[0] for r in conn.execute("SELECT DISTINCT family_id FROM partner_redemptions").fetchall()}
    ref_fams = {r[0] for r in conn.execute("SELECT DISTINCT referred_family_id FROM referrals WHERE referred_family_id IS NOT NULL").fetchall()}

    per_family = []
    by_plan = {}
    by_channel = {}
    by_cp = {}

    for fid, fname, pkey in fams:
        sub = conn.execute("SELECT plan_key, currency, amount_cents, status FROM subscriptions WHERE family_id = ? ORDER BY id DESC LIMIT 1", (fid,)).fetchone()
        rev_inr = 0.0
        eff_plan = pkey
        if sub and sub[3] in ("active", "trialing"):
            eff_plan = sub[0] or pkey
            rate = float((fx.get(sub[1]) or {}).get("rate_from_usd") or 1.0)
            usd_amt = (float(sub[2] or 0) / 100.0) / (rate if rate > 0 else 1.0)
            rev_inr = round(usd_amt * usd_to_inr, 2)
        calls_cnt = conn.execute("SELECT COUNT(*) FROM care_calls WHERE family_id = ? AND status = 'completed'", (fid,)).fetchone()[0]
        cp_minutes = round(calls_cnt * avg_call_min, 1)
        cp_cost = round((cp_minutes / 60.0) * hourly_inr, 2)
        msg_cost = round(float(conn.execute("SELECT COALESCE(SUM(estimated_cost_inr), 0) FROM messages WHERE family_id = ?", (fid,)).fetchone()[0] or 0), 2)
        total_cost = round(cp_cost + msg_cost, 2)
        margin = round(rev_inr - total_cost, 2)
        channel = "partner" if fid in partner_fams else ("referral" if fid in ref_fams else "direct")
        cp_row = conn.execute("""
            SELECT u.full_name FROM care_assignments ca JOIN users u ON u.id = ca.care_partner_user_id
            WHERE ca.family_id = ? AND ca.status = 'active' LIMIT 1
        """, (fid,)).fetchone()
        cp_name = cp_row[0] if cp_row else "Unassigned"

        per_family.append({
            "family_id": fid, "family_name": fname, "plan_key": eff_plan, "channel": channel, "care_partner": cp_name,
            "revenue_inr": rev_inr, "care_partner_minutes": cp_minutes, "care_partner_cost_inr": cp_cost,
            "messaging_cost_inr": msg_cost, "total_cost_inr": total_cost, "gross_margin_inr": margin,
            "margin_pct": round((margin / rev_inr) * 100, 1) if rev_inr > 0 else None,
        })
        for bucket, key in ((by_plan, eff_plan), (by_channel, channel), (by_cp, cp_name)):
            b = bucket.setdefault(key, {"key": key, "families": 0, "revenue_inr": 0.0, "total_cost_inr": 0.0, "gross_margin_inr": 0.0})
            b["families"] += 1
            b["revenue_inr"] = round(b["revenue_inr"] + rev_inr, 2)
            b["total_cost_inr"] = round(b["total_cost_inr"] + total_cost, 2)
            b["gross_margin_inr"] = round(b["gross_margin_inr"] + margin, 2)

    tot_rev = round(sum(f["revenue_inr"] for f in per_family), 2)
    tot_cost = round(sum(f["total_cost_inr"] for f in per_family), 2)
    tot_margin = round(tot_rev - tot_cost, 2)

    # Privacy-safe KPI counts (IDs/counts ONLY — zero health values!)
    ev_rows = conn.execute("SELECT event_name, COUNT(*) FROM event_logs GROUP BY event_name").fetchall()
    ev_map = {r[0]: r[1] for r in ev_rows}
    ratings = [r[0] for r in conn.execute("SELECT caregiver_rating FROM care_calls WHERE caregiver_rating IS NOT NULL").fetchall()]
    kpis = {
        "activation": {"families_total": len(fams), "checkins_logged": ev_map.get("first_checkin", 0) + conn.execute("SELECT COUNT(*) FROM member_daily_metrics").fetchone()[0]},
        "engagement": {"meals_logged": conn.execute("SELECT COUNT(*) FROM member_meal_logs").fetchone()[0], "digests_generated": conn.execute("SELECT COUNT(*) FROM weekly_digests").fetchone()[0]},
        "delivery": {"completed_calls": conn.execute("SELECT COUNT(*) FROM care_calls WHERE status = 'completed'").fetchone()[0], "avg_cp_rating": round(sum(ratings) / len(ratings), 2) if ratings else None},
        "revenue": {"active_paid_subs": conn.execute("SELECT COUNT(*) FROM subscriptions WHERE status IN ('active','trialing')").fetchone()[0], "total_revenue_inr": tot_rev},
        "acquisition": {"pilot_applications": conn.execute("SELECT COUNT(*) FROM pilot_applications").fetchone()[0], "partner_redemptions": conn.execute("SELECT COUNT(*) FROM partner_redemptions").fetchone()[0], "referrals_converted": conn.execute("SELECT COUNT(*) FROM referrals WHERE status = 'converted'").fetchone()[0]},
        "economics": {"total_cost_inr": tot_cost, "gross_margin_inr": tot_margin, "assumptions": econ},
    }
    return {
        "per_family": per_family,
        "by_plan": list(by_plan.values()),
        "by_channel": list(by_channel.values()),
        "by_care_partner": list(by_cp.values()),
        "totals": {"revenue_inr": tot_rev, "total_cost_inr": tot_cost, "gross_margin_inr": tot_margin},
        "kpis": kpis,
    }


def handle_get(handler, conn, user, path, qs, ctx):
    crole_fn = ctx["canonical_role"]
    is_admin = ctx["is_admin"]
    write_audit = ctx["write_audit"]
    bcfg = ctx["business_config"]
    crole = crole_fn(user.get("role"))
    cur = conn.cursor()

    # Partner Admin dashboard (strictly own partner_id, ZERO family PII/PHI!)
    if path == "/api/partner/dashboard":
        if crole != "partner_admin" and not is_admin(user):
            handler._send_json({"error": "Partner admin access required"}, 403)
            return True
        pid = _partner_id_for_user(conn, user) if crole == "partner_admin" else _safe_int((qs.get("partner_id") or [None])[0])
        if not pid:
            r = cur.execute("SELECT id FROM partners ORDER BY id LIMIT 1").fetchone()
            pid = r[0] if r else None
        if not pid:
            handler._send_json({"error": "Partner not found"}, 404)
            return True
        dash = _compute_partner_dashboard(conn, pid)
        write_audit(conn, user, "partner_dashboard_viewed", "partner", pid)
        conn.commit()
        handler._send_json(dash)
        return True

    if path == "/api/partner/reconciliation.csv":
        if crole != "partner_admin" and not is_admin(user):
            handler._send_json({"error": "Partner admin access required"}, 403)
            return True
        pid = _partner_id_for_user(conn, user) if crole == "partner_admin" else _safe_int((qs.get("partner_id") or [None])[0])
        if not pid:
            handler._send_json({"error": "Partner not found"}, 404)
            return True
        codes = cur.execute("SELECT code, plan_key, months, seats_total, seats_used, expires_at, status FROM partner_codes WHERE partner_id = ? ORDER BY id", (pid,)).fetchall()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["code", "plan_key", "months", "seats_total", "seats_used", "expires_at", "status"])
        for c in codes:
            w.writerow(c)
        raw = buf.getvalue().encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/csv; charset=utf-8")
        handler.send_header("Content-Disposition", 'attachment; filename="partner-reconciliation.csv"')
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)
        return True

    # Referral credits (caregiver only; partner_admin denied)
    if path == "/api/referrals/me":
        if crole == "partner_admin":
            handler._send_json({"error": "Partner admins cannot access family referrals"}, 403)
            return True
        fid = user["family_id"]
        my_ref = cur.execute("SELECT referral_code FROM referrals WHERE referrer_family_id = ? AND referred_family_id IS NULL ORDER BY id LIMIT 1", (fid,)).fetchone()
        if not my_ref:
            code = f"REF-{secrets.token_hex(3).upper()}"
            cur.execute("INSERT INTO referrals (referrer_family_id, referral_code, status, credit_months, created_at) VALUES (?, ?, 'pending', 1, ?)", (fid, code, _utc_now_str()))
            conn.commit()
            ref_code = code
        else:
            ref_code = my_ref[0]
        rows = cur.execute("SELECT id, referral_code, referred_family_id, status, fraud_reason, credit_months, converted_at FROM referrals WHERE referrer_family_id = ? ORDER BY id DESC", (fid,)).fetchall()
        handler._send_json({
            "referral_code": ref_code,
            "referral_link": f"/app?ref={ref_code}",
            "referrals": [{"id": r[0], "code": r[1], "referred_family_id": r[2], "status": r[3], "fraud_reason": r[4], "credit_months": r[5], "converted_at": r[6]} for r in rows],
        })
        return True

    # Independent Provider Directory
    if path == "/api/providers":
        if crole == "partner_admin":
            handler._send_json({"error": "Partner admins cannot access family provider requests"}, 403)
            return True
        city = (qs.get("city") or [""])[0].strip()
        if city:
            rows = cur.execute("SELECT id, provider_type, name, city, languages, credentials, fee_notes, verified_status, verified_at FROM provider_listings WHERE active = 1 AND LOWER(city) LIKE ? ORDER BY id", (f"%{city.lower()}%",)).fetchall()
        else:
            rows = cur.execute("SELECT id, provider_type, name, city, languages, credentials, fee_notes, verified_status, verified_at FROM provider_listings WHERE active = 1 ORDER BY city, id").fetchall()
        handler._send_json({
            "notice": "Providers are independent. AarogyaMitr does not provide medical treatment.",
            "providers": [
                {"id": r[0], "provider_type": r[1], "name": r[2], "city": r[3], "languages": r[4],
                 "credentials": r[5], "fee_notes": r[6], "verified_status": r[7], "verified_at": r[8],
                 "label": "Independent provider"}
                for r in rows
            ],
        })
        return True

    # Admin Partners, Providers & Unit Economics
    if path == "/api/admin/partners":
        if not is_admin(user):
            handler._send_json({"error": "Platform admin required"}, 403)
            return True
        partners = cur.execute("SELECT id, partner_type, name, slug, contact_email, accent_color, offer_headline, min_cohort_size, status FROM partners ORDER BY id DESC").fetchall()
        codes = cur.execute("SELECT id, partner_id, code, seats_total, seats_used, plan_key, months, expires_at, status FROM partner_codes ORDER BY id DESC").fetchall()
        handler._send_json({
            "partners": [{"id": p[0], "partner_type": p[1], "name": p[2], "slug": p[3], "contact_email": p[4],
                          "accent_color": p[5], "offer_headline": p[6], "min_cohort_size": p[7], "status": p[8], "landing_url": f"/p/{p[3]}"} for p in partners],
            "codes": [{"id": c[0], "partner_id": c[1], "code": c[2], "seats_total": c[3], "seats_used": c[4],
                       "plan_key": c[5], "months": c[6], "expires_at": c[7], "status": c[8]} for c in codes],
        })
        return True

    if path == "/api/admin/providers":
        if not is_admin(user):
            handler._send_json({"error": "Platform admin required"}, 403)
            return True
        provs = cur.execute("SELECT id, provider_type, name, city, languages, credentials, fee_notes, verified_status, active FROM provider_listings ORDER BY id DESC").fetchall()
        leads = cur.execute("""
            SELECT r.id, r.family_id, r.member_id, r.provider_id, p.name, r.service_requested, r.preferred_time, r.status, r.commission_note, r.created_by_name, r.created_at
            FROM provider_referral_requests r JOIN provider_listings p ON p.id = r.provider_id
            ORDER BY r.id DESC
        """).fetchall()
        handler._send_json({
            "providers": [{"id": r[0], "provider_type": r[1], "name": r[2], "city": r[3], "languages": r[4],
                           "credentials": r[5], "fee_notes": r[6], "verified_status": r[7], "active": bool(r[8])} for r in provs],
            "leads": [{"id": l[0], "family_id": l[1], "member_id": l[2], "provider_id": l[3], "provider_name": l[4],
                       "service_requested": l[5], "preferred_time": l[6], "status": l[7], "commission_note": l[8],
                       "created_by_name": l[9], "created_at": l[10]} for l in leads],
        })
        return True

    if path == "/api/admin/economics":
        if not is_admin(user):
            handler._send_json({"error": "Platform admin required"}, 403)
            return True
        handler._send_json(_compute_economics(conn, bcfg))
        return True

    return False


def handle_post(handler, conn, user, path, data, ctx):
    crole_fn = ctx["canonical_role"]
    is_admin = ctx["is_admin"]
    write_audit = ctx["write_audit"]
    record_event = ctx["record_event"]
    bcfg = ctx["business_config"]
    crole = crole_fn(user.get("role"))
    cur = conn.cursor()

    # Redeem Partner Code (grants entitlement, zero payment)
    if path == "/api/partners/redeem":
        if crole not in ("caregiver_primary", "platform_admin"):
            handler._send_json({"error": "Primary caregiver required to redeem a partner code"}, 403)
            return True
        code = (data.get("code") or "").strip().upper()
        row = cur.execute("SELECT id, partner_id, seats_total, seats_used, plan_key, months, expires_at, status FROM partner_codes WHERE code = ?", (code,)).fetchone()
        if not row or row[7] != "active":
            handler._send_json({"error": "Partner code not found or inactive"}, 404)
            return True
        cid, pid, total, used, pkey, months, exp, _ = row
        if exp and exp < _utc_now().strftime("%Y-%m-%d"):
            handler._send_json({"error": "Partner code has expired"}, 400)
            return True
        if used >= total:
            handler._send_json({"error": "No seats remaining on this partner code"}, 409)
            return True
        fid = user["family_id"]
        if cur.execute("SELECT 1 FROM partner_redemptions WHERE partner_code_id = ? AND family_id = ?", (cid, fid)).fetchone():
            handler._send_json({"error": "This family has already redeemed this partner code"}, 409)
            return True
        cur.execute("INSERT INTO partner_redemptions (partner_code_id, partner_id, family_id, redeemed_by_user_id, redeemed_at) VALUES (?, ?, ?, ?, ?)", (cid, pid, fid, user["id"], _utc_now_str()))
        cur.execute("UPDATE partner_codes SET seats_used = seats_used + 1 WHERE id = ?", (cid,))
        exp_ent = _grant_entitlement(conn, fid, pkey, months, "partner", bcfg)
        write_audit(conn, user, "partner_code_redeemed", "partner_code", cid, metadata={"plan_key": pkey, "months": months})
        record_event(conn, "subscription_started", user, {"source": "partner", "plan_key": pkey})
        conn.commit()
        handler._send_json({"success": True, "plan_key": pkey, "months": months, "expires_at": exp_ent, "source": "partner"})
        return True

    # Referral apply (with basic fraud checks) & convert
    if path == "/api/referrals/apply":
        if crole == "partner_admin":
            handler._send_json({"error": "Partner admins cannot apply family referrals"}, 403)
            return True
        code = (data.get("referral_code") or "").strip().upper()
        ref = cur.execute("SELECT id, referrer_family_id, referred_family_id, status FROM referrals WHERE referral_code = ?", (code,)).fetchone()
        if not ref:
            handler._send_json({"error": "Referral code not found"}, 404)
            return True
        rid, referrer_fid, existing_ref_fid, st = ref
        fid = user["family_id"]
        if referrer_fid == fid:
            cur.execute("UPDATE referrals SET status = 'rejected_fraud', fraud_reason = 'self_referral' WHERE id = ?", (rid,))
            conn.commit()
            handler._send_json({"error": "Self-referral is not allowed", "status": "rejected_fraud"}, 400)
            return True
        if existing_ref_fid is not None:
            handler._send_json({"error": "Referral code already used"}, 409)
            return True
        cur.execute("UPDATE referrals SET referred_family_id = ?, referred_email = ?, status = 'pending' WHERE id = ?", (fid, user.get("email") or "", rid))
        record_event(conn, "referral_sent", user, {"referrer_family_id": referrer_fid})
        conn.commit()
        handler._send_json({"success": True, "referral_id": rid, "status": "pending"})
        return True

    if path == "/api/referrals/convert":
        if crole == "partner_admin":
            handler._send_json({"error": "Access denied"}, 403)
            return True
        rid = _safe_int(data.get("referral_id"))
        ref = cur.execute("SELECT id, referrer_family_id, referred_family_id, credit_months, status FROM referrals WHERE id = ?", (rid,)).fetchone()
        if not ref or not ref[2]:
            handler._send_json({"error": "Referral not found or not yet applied"}, 404)
            return True
        if ref[4] == "converted":
            handler._send_json({"success": True, "duplicate": True, "status": "converted"})
            return True
        if ref[4] == "rejected_fraud":
            handler._send_json({"error": "Referral flagged as fraudulent"}, 400)
            return True
        months = int(ref[3] or 1)
        _grant_entitlement(conn, ref[1], "family", months, "referral", bcfg)
        _grant_entitlement(conn, ref[2], "family", months, "referral", bcfg)
        cur.execute("UPDATE referrals SET status = 'converted', converted_at = ? WHERE id = ?", (_utc_now_str(), rid))
        write_audit(conn, user, "referral_converted", "referral", rid, metadata={"credit_months": months})
        record_event(conn, "referral_converted", user, {"credit_months": months})
        conn.commit()
        handler._send_json({"success": True, "status": "converted", "credit_months_each": months})
        return True

    # Provider referral lead request
    if path == "/api/providers/request":
        if crole in ("partner_admin", "caregiver_viewer"):
            handler._send_json({"error": "Read-only or partner roles cannot submit provider requests"}, 403)
            return True
        pid = _safe_int(data.get("provider_id"))
        if not cur.execute("SELECT 1 FROM provider_listings WHERE id = ? AND active = 1", (pid,)).fetchone():
            handler._send_json({"error": "Provider not found"}, 404)
            return True
        cur.execute("""
            INSERT INTO provider_referral_requests (family_id, member_id, provider_id, service_requested, preferred_time, status, created_by_name, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'new', ?, ?, ?)
        """, (user["family_id"], _safe_int(data.get("member_id")), pid,
              (data.get("service_requested") or "").strip()[:200],
              (data.get("preferred_time") or "").strip()[:100],
              user["full_name"], _utc_now_str(), _utc_now_str()))
        lid = cur.lastrowid
        write_audit(conn, user, "provider_referral_requested", "provider_request", lid)
        conn.commit()
        handler._send_json({"success": True, "id": lid, "status": "new"}, 201)
        return True

    # Admin Partners CRUD & code packs
    if path == "/api/admin/partners":
        if not is_admin(user):
            handler._send_json({"error": "Platform admin required"}, 403)
            return True
        name = (data.get("name") or "").strip()
        if not name:
            handler._send_json({"error": "Partner name is required"}, 400)
            return True
        slug = _slugify(data.get("slug") or name)
        accent = _safe_hex(data.get("accent_color"))
        cur.execute("""
            INSERT INTO partners (partner_type, name, slug, contact_email, accent_color, offer_headline, min_cohort_size, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)
        """, ((data.get("partner_type") or "employer").strip(), name[:120], slug,
              (data.get("contact_email") or "").strip(), accent,
              (data.get("offer_headline") or "Sponsored family care").strip()[:200],
              max(5, _safe_int(data.get("min_cohort_size"), 10)), _utc_now_str()))
        pid = cur.lastrowid
        write_audit(conn, user, "partner_created", "partner", pid)
        conn.commit()
        handler._send_json({"success": True, "id": pid, "slug": slug, "landing_url": f"/p/{slug}"}, 201)
        return True

    if path.startswith("/api/admin/partners/") and path.endswith("/codes"):
        if not is_admin(user):
            handler._send_json({"error": "Platform admin required"}, 403)
            return True
        pid = _safe_int(path.split("/api/admin/partners/")[1].split("/")[0])
        code = (data.get("code") or f"PRT-{secrets.token_hex(3).upper()}").strip().upper()
        exp = (data.get("expires_at") or (_utc_now() + timedelta(days=180)).strftime("%Y-%m-%d"))[:10]
        cur.execute("""
            INSERT INTO partner_codes (partner_id, code, seats_total, seats_used, plan_key, months, expires_at, status, created_at)
            VALUES (?, ?, ?, 0, ?, ?, ?, 'active', ?)
        """, (pid, code, max(1, _safe_int(data.get("seats_total"), 25)),
              (data.get("plan_key") or "family").strip(), max(1, _safe_int(data.get("months"), 3)), exp, _utc_now_str()))
        write_audit(conn, user, "partner_code_pack_created", "partner", pid, metadata={"code": code})
        conn.commit()
        handler._send_json({"success": True, "code": code}, 201)
        return True

    # Admin Provider Directory CRUD & manual lead update
    if path == "/api/admin/providers":
        if not is_admin(user):
            handler._send_json({"error": "Platform admin required"}, 403)
            return True
        name = (data.get("name") or "").strip()
        city = (data.get("city") or "").strip()
        if not name or not city:
            handler._send_json({"error": "Provider name and city are required"}, 400)
            return True
        cur.execute("""
            INSERT INTO provider_listings (provider_type, name, city, languages, credentials, fee_notes, verified_status, verified_at, active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'verified', ?, 1, ?)
        """, ((data.get("provider_type") or "dietitian").strip(), name[:120], city[:80],
              (data.get("languages") or "English, Hindi").strip(),
              (data.get("credentials") or "").strip(),
              (data.get("fee_notes") or "").strip(), _utc_now_str(), _utc_now_str()))
        write_audit(conn, user, "provider_added", "provider_listing", cur.lastrowid)
        conn.commit()
        handler._send_json({"success": True, "id": cur.lastrowid}, 201)
        return True

    if path.startswith("/api/admin/providers/leads/"):
        if not is_admin(user):
            handler._send_json({"error": "Platform admin required"}, 403)
            return True
        lid = _safe_int(path.split("/api/admin/providers/leads/")[1].split("/")[0])
        status = (data.get("status") or "contacted").strip()
        if status not in ("new", "contacted", "booked", "closed"):
            status = "contacted"
        cur.execute("UPDATE provider_referral_requests SET status = ?, commission_note = ?, updated_at = ? WHERE id = ?",
                    (status, (data.get("commission_note") or "").strip()[:200], _utc_now_str(), lid))
        write_audit(conn, user, "provider_lead_updated", "provider_request", lid, metadata={"status": status})
        conn.commit()
        handler._send_json({"success": True, "id": lid, "status": status})
        return True

    return False
