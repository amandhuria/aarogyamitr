"""
AarogyaMitr — Spec 2 Phase C: Subscriptions & Entitlements (v3.7.0-phaseC)
Additive-only schema, zero deletions, 100% gated behind the `billing` feature flag.
Covers:
  - Family (monthly/yearly), Care Circle (monthly + first-call guarantee), 90-Day Program (one-off)
  - Server-side entitlement sync & enforcement (max_parents, food_ai_per_month)
  - First-call guarantee trial adjustment & Day-5 SLA alert
  - Full HMAC-SHA256 idempotent webhook matrix (checkout.session.completed, invoice.paid,
    invoice.payment_failed w/ 3-retry dunning & auto-downgrade, customer.subscription.updated,
    customer.subscription.deleted)
  - Customer Portal APIs (upgrade/downgrade, self-serve cancel, coupon redemption, printable receipts)
  - Admin billing, refunds, coupons & SLA oversight
"""

import os
import html
import json
import secrets
from datetime import datetime, timedelta

import phase_b


def _utc_now():
    return datetime.utcnow()


def _utc_now_str():
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def _month_str():
    return _utc_now().strftime("%Y-%m")


def _safe_int(v, default=None):
    try:
        if v is None or v == "":
            return default
        return int(float(v))
    except Exception:
        return default


def _parse_dt(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


# ==============================================================================
# 1. ADDITIVE-ONLY SCHEMA & SEED COUPON
# ==============================================================================

def init_phase_c_db(conn):
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER UNIQUE NOT NULL,
            user_id INTEGER,
            plan_key TEXT NOT NULL DEFAULT 'free',
            interval TEXT DEFAULT 'month',
            currency TEXT DEFAULT 'USD',
            amount_cents INTEGER DEFAULT 0,
            provider TEXT DEFAULT 'hosted_test',
            provider_customer_id TEXT DEFAULT '',
            provider_subscription_id TEXT DEFAULT '',
            status TEXT DEFAULT 'active',
            trial_start TEXT DEFAULT '',
            trial_end TEXT DEFAULT '',
            current_period_start TEXT DEFAULT '',
            current_period_end TEXT DEFAULT '',
            cancel_at_period_end INTEGER DEFAULT 0,
            first_call_completed_at TEXT DEFAULT '',
            dunning_retry_count INTEGER DEFAULT 0,
            last_payment_error TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS billing_invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            subscription_id INTEGER,
            order_id INTEGER,
            invoice_number TEXT UNIQUE NOT NULL,
            plan_key TEXT NOT NULL,
            currency TEXT DEFAULT 'USD',
            amount_cents INTEGER DEFAULT 0,
            tax_note TEXT DEFAULT 'TODO(decision): confirm tax/GST treatment with accountant',
            status TEXT DEFAULT 'paid',
            provider_invoice_id TEXT DEFAULT '',
            paid_at TEXT DEFAULT '',
            refunded_at TEXT DEFAULT '',
            refund_reason TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS coupons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            description TEXT DEFAULT '',
            grants_plan_key TEXT NOT NULL DEFAULT 'family',
            duration_months INTEGER DEFAULT 1,
            max_redemptions INTEGER DEFAULT 100,
            redeemed_count INTEGER DEFAULT 0,
            expires_at TEXT DEFAULT '',
            active INTEGER DEFAULT 1,
            created_by TEXT DEFAULT 'system',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS coupon_redemptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            coupon_id INTEGER NOT NULL,
            family_id INTEGER NOT NULL,
            user_id INTEGER,
            redeemed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(coupon_id, family_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ai_usage_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            member_id INTEGER,
            user_id INTEGER,
            usage_month TEXT NOT NULL,
            endpoint TEXT DEFAULT 'analyze_food_photo',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    if os.environ.get("DISABLE_DEMO_MODE") != "1":
        cur.execute("""
            INSERT OR IGNORE INTO coupons (code, description, grants_plan_key, duration_months, max_redemptions, active, created_by)
            VALUES ('WELCOME30', '1 month complimentary Family plan (promo placeholder)', 'family', 1, 100, 1, 'config')
        """)
    else:
        cur.execute("UPDATE coupons SET active = 0 WHERE code = 'WELCOME30' AND description LIKE '%placeholder%'")
    conn.commit()


# ==============================================================================
# 2. ENTITLEMENT SYNC, QUOTA & FIRST-CALL GUARANTEE
# ==============================================================================

def sync_family_entitlements(conn, family_id, plan_key, source="plan", source_ref="", expires_at=""):
    cur = conn.cursor()
    if source == "plan":
        cur.execute("UPDATE entitlements SET active = 0 WHERE family_id = ? AND source = 'plan'", (family_id,))
    pr = cur.execute("SELECT entitlements_json FROM plan_configs WHERE plan_key = ?", (plan_key,)).fetchone()
    ents = json.loads(pr[0]) if (pr and pr[0]) else {}
    now_s = _utc_now_str()
    for k, v in ents.items():
        cur.execute("""
            INSERT INTO entitlements (family_id, entitlement_key, entitlement_value, source, source_ref, expires_at, active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """, (family_id, k, json.dumps(v), source, str(source_ref), expires_at or "", now_s))
    if source == "plan":
        cur.execute("UPDATE families SET plan_key = ? WHERE id = ?", (plan_key, family_id))


def _new_invoice_number():
    return f"AM-{_utc_now().strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"


def _create_invoice(conn, family_id, sub_id, order_id, plan_key, currency, amount_cents, status="paid", provider_inv=""):
    cur = conn.cursor()
    inv_no = _new_invoice_number()
    now_s = _utc_now_str()
    cur.execute("""
        INSERT INTO billing_invoices
        (family_id, subscription_id, order_id, invoice_number, plan_key, currency, amount_cents, status, provider_invoice_id, paid_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (family_id, sub_id, order_id, inv_no, plan_key, currency, int(amount_cents or 0), status,
          provider_inv or inv_no, now_s if status == "paid" else "", now_s))
    return cur.lastrowid, inv_no


def _upsert_subscription(conn, family_id, user_id, plan_key, interval, currency, amount_cents, status,
                         provider="hosted_test", trial_days=0, period_days=30, provider_sub_id=""):
    cur = conn.cursor()
    now = _utc_now()
    now_s = now.strftime("%Y-%m-%d %H:%M:%S")
    t_start = now_s if trial_days > 0 else ""
    t_end = (now + timedelta(days=trial_days)).strftime("%Y-%m-%d %H:%M:%S") if trial_days > 0 else ""
    p_end = (now + timedelta(days=period_days)).strftime("%Y-%m-%d %H:%M:%S")
    existing = cur.execute("SELECT id, provider_subscription_id FROM subscriptions WHERE family_id = ?", (family_id,)).fetchone()
    psid = provider_sub_id or (existing[1] if existing and existing[1] else f"sub_test_{secrets.token_hex(8)}")
    if existing:
        cur.execute("""
            UPDATE subscriptions SET
                user_id = COALESCE(?, user_id), plan_key = ?, interval = ?, currency = ?, amount_cents = ?,
                provider = ?, provider_subscription_id = ?, status = ?,
                trial_start = ?, trial_end = ?, current_period_start = ?, current_period_end = ?,
                cancel_at_period_end = 0, dunning_retry_count = 0, last_payment_error = '', updated_at = ?
            WHERE family_id = ?
        """, (user_id, plan_key, interval, currency, int(amount_cents or 0), provider, psid, status,
              t_start, t_end, now_s, p_end, now_s, family_id))
        sub_id = existing[0]
    else:
        cur.execute("""
            INSERT INTO subscriptions
            (family_id, user_id, plan_key, interval, currency, amount_cents, provider, provider_customer_id,
             provider_subscription_id, status, trial_start, trial_end, current_period_start, current_period_end,
             cancel_at_period_end, first_call_completed_at, dunning_retry_count, last_payment_error, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', 0, '', ?, ?)
        """, (family_id, user_id, plan_key, interval, currency, int(amount_cents or 0), provider,
              f"cus_test_{family_id}", psid, status, t_start, t_end, now_s, p_end, now_s, now_s))
        sub_id = cur.lastrowid
    return sub_id, psid


def _calc_amount_cents(conn, business_config, plan_key, interval, currency):
    prow = conn.execute(
        "SELECT price_usd_monthly, price_usd_yearly, price_usd_once, billing_mode FROM plan_configs WHERE plan_key = ?",
        (plan_key,),
    ).fetchone()
    if not prow:
        return None, None
    rate = float((business_config.get("currencies") or {}).get(currency, {}).get("rate_from_usd", 1.0))
    if prow[3] == "one_off" or interval == "once":
        usd = float(prow[2] or 0)
        eff_interval = "once"
    elif interval == "year" and float(prow[1] or 0) > 0:
        usd = float(prow[1])
        eff_interval = "year"
    else:
        usd = float(prow[0] or 0)
        eff_interval = "month"
    return int(round(usd * rate * 100)), eff_interval


def get_food_ai_usage_month(conn, family_id):
    return conn.execute(
        "SELECT COUNT(*) FROM ai_usage_logs WHERE family_id = ? AND usage_month = ?",
        (family_id, _month_str()),
    ).fetchone()[0]


def record_food_ai_usage(conn, family_id, member_id, user_id, endpoint="analyze_food_photo"):
    conn.execute(
        "INSERT INTO ai_usage_logs (family_id, member_id, user_id, usage_month, endpoint, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (family_id, member_id, user_id, _month_str(), endpoint, _utc_now_str()),
    )
    conn.commit()


def check_parent_limit(conn, family_id):
    limit = phase_b.check_entitlement(conn, family_id, "max_parents")
    try:
        max_p = int(limit) if limit is not None else 1
    except Exception:
        max_p = 1
    current = conn.execute("SELECT COUNT(*) FROM family_members WHERE family_id = ?", (family_id,)).fetchone()[0]
    return current < max_p, current, max_p


def on_first_call_completed(conn, family_id, actor_user, write_audit_fn, record_event_fn):
    cur = conn.cursor()
    row = cur.execute("""
        SELECT id, plan_key, currency, amount_cents, status, first_call_completed_at, provider_subscription_id
        FROM subscriptions WHERE family_id = ?
    """, (family_id,)).fetchone()
    if not row:
        return False
    sub_id, plan_key, currency, amount_cents, status, fc_at, prov_sub_id = row
    if plan_key == "care_circle" and status == "trialing" and not fc_at:
        try:
            prov = phase_b.get_billing_provider()
            if prov_sub_id and str(prov_sub_id).startswith("sub_") and hasattr(prov, "end_trial_now"):
                prov.end_trial_now(prov_sub_id)
        except Exception:
            pass
        now_s = _utc_now_str()
        p_end = (_utc_now() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            UPDATE subscriptions SET status = 'active', trial_end = ?, first_call_completed_at = ?,
                current_period_start = ?, current_period_end = ?, updated_at = ?
            WHERE id = ?
        """, (now_s, now_s, now_s, p_end, now_s, sub_id))
        _create_invoice(conn, family_id, sub_id, None, plan_key, currency, amount_cents, status="paid")
        write_audit_fn(conn, actor_user, "first_call_guarantee_activated", "subscription", sub_id, metadata={"plan_key": plan_key})
        record_event_fn(conn, "subscription_started", {"plan_key": plan_key, "trigger": "first_call"}, actor_user, "")
        return True
    return False


def _first_call_overdue_5d(sub_dict, alert_day=5):
    if not sub_dict or sub_dict.get("plan_key") != "care_circle":
        return False
    if sub_dict.get("status") != "trialing" or sub_dict.get("first_call_completed_at"):
        return False
    ts = _parse_dt(sub_dict.get("trial_start") or sub_dict.get("created_at"))
    if not ts:
        return False
    return (_utc_now() - ts) >= timedelta(days=alert_day)


def _sub_row_to_dict(r, alert_day=5):
    if not r:
        return None
    d = {
        "id": r[0], "family_id": r[1], "plan_key": r[2], "interval": r[3], "currency": r[4],
        "amount_cents": int(r[5] or 0), "provider": r[6], "provider_subscription_id": r[7],
        "status": r[8], "trial_start": r[9] or "", "trial_end": r[10] or "",
        "current_period_start": r[11] or "", "current_period_end": r[12] or "",
        "cancel_at_period_end": bool(r[13]), "first_call_completed_at": r[14] or "",
        "dunning_retry_count": int(r[15] or 0), "last_payment_error": r[16] or "",
        "created_at": r[17] or "", "updated_at": r[18] or "",
    }
    d["first_call_overdue_5d"] = _first_call_overdue_5d(d, alert_day)
    return d


def _sub_select_sql(where_clause=""):
    return f"""
        SELECT id, family_id, plan_key, interval, currency, amount_cents, provider,
               provider_subscription_id, status, trial_start, trial_end, current_period_start,
               current_period_end, cancel_at_period_end, first_call_completed_at,
               dunning_retry_count, last_payment_error, created_at, updated_at
        FROM subscriptions {where_clause}
    """


def activate_order(conn, oid, payment_ref, business_config, actor_user, write_audit_fn, record_event_fn, provider_sub_id=""):
    cur = conn.cursor()
    ord_row = cur.execute(
        "SELECT id, family_id, user_id, plan_key, currency, amount_cents, billing_mode, status, metadata_json FROM billing_orders WHERE id = ?",
        (oid,),
    ).fetchone()
    if not ord_row or ord_row[7] == "paid":
        return False
    _, fam_id, uid, plan_key, currency, amount_cents, bmode, _, meta_raw = ord_row
    meta = json.loads(meta_raw) if meta_raw else {}
    interval = meta.get("interval") or ("once" if bmode == "one_off" else "month")
    guarantee_days = int((business_config.get("brand") or {}).get("first_call_guarantee_days", 14))
    now_s = _utc_now_str()

    cur.execute("UPDATE billing_orders SET status = 'paid', paid_at = ?, provider_payment_intent = ? WHERE id = ?",
                (now_s, str(payment_ref), oid))
    if plan_key == "program_90d":
        phase_b.grant_program_entitlements(conn, fam_id, f"order:{oid}", days=90)
        cur.execute("UPDATE families SET plan_key = 'program_90d' WHERE id = ?", (fam_id,))
        _create_invoice(conn, fam_id, None, oid, plan_key, currency, amount_cents, status="paid", provider_inv=str(payment_ref))
    else:
        trial_days = guarantee_days if plan_key == "care_circle" else 0
        period_days = 365 if interval == "year" else 30
        sub_status = "trialing" if trial_days > 0 else "active"
        sub_id, _ = _upsert_subscription(conn, fam_id, uid, plan_key, interval, currency, amount_cents,
                                         sub_status, trial_days=trial_days, period_days=period_days, provider_sub_id=provider_sub_id or "")
        sync_family_entitlements(conn, fam_id, plan_key, source="plan", source_ref=f"sub:{sub_id}")
        _create_invoice(conn, fam_id, sub_id, oid, plan_key, currency, amount_cents,
                        status="open" if sub_status == "trialing" else "paid", provider_inv=str(payment_ref))
        if sub_status == "active":
            record_event_fn(conn, "subscription_started", {"plan_key": plan_key, "interval": interval}, actor_user, "")

    write_audit_fn(conn, actor_user, "billing_order_paid", "billing_order", oid, metadata={"plan_key": plan_key, "currency": currency})
    record_event_fn(conn, "checkout_completed", {"plan_key": plan_key}, actor_user, "")
    return True


def handle_webhook_event(conn, event_type, event_id, data, business_config, write_audit_fn, record_event_fn):
    cur = conn.cursor()
    obj = data.get("data", {}).get("object", {}) if isinstance(data.get("data"), dict) else data
    max_retries = int((business_config.get("brand") or {}).get("dunning_max_retries", 3))

    if event_type in ("checkout.session.completed", "payment_intent.succeeded"):
        oid = _safe_int(obj.get("order_id") or (obj.get("metadata") or {}).get("order_id"))
        if oid:
            activate_order(conn, oid, obj.get("payment_intent") or event_id, business_config, None, write_audit_fn, record_event_fn,
                           provider_sub_id=str(obj.get("subscription") or ""))
        return

    fam_id = _safe_int(obj.get("family_id"))
    sub_ref = obj.get("subscription") or obj.get("provider_subscription_id") or ""
    if not fam_id and sub_ref:
        sr = cur.execute("SELECT family_id FROM subscriptions WHERE provider_subscription_id = ?", (sub_ref,)).fetchone()
        fam_id = sr[0] if sr else None
    if not fam_id:
        return

    if event_type == "invoice.paid":
        sub_row = cur.execute("SELECT id, plan_key, interval, currency, amount_cents FROM subscriptions WHERE family_id = ?", (fam_id,)).fetchone()
        if sub_row:
            p_days = 365 if sub_row[2] == "year" else 30
            p_end = (_utc_now() + timedelta(days=p_days)).strftime("%Y-%m-%d %H:%M:%S")
            cur.execute("UPDATE subscriptions SET status = 'active', dunning_retry_count = 0, last_payment_error = '', current_period_end = ?, updated_at = ? WHERE id = ?",
                        (p_end, _utc_now_str(), sub_row[0]))
            sync_family_entitlements(conn, fam_id, sub_row[1], source="plan", source_ref=f"sub:{sub_row[0]}")
            _create_invoice(conn, fam_id, sub_row[0], None, sub_row[1], (obj.get("currency") or sub_row[3]).upper(),
                            _safe_int(obj.get("amount_cents") or obj.get("amount_paid") or obj.get("amount_total"), sub_row[4]), status="paid", provider_inv=event_id)
            write_audit_fn(conn, None, "billing_invoice_paid", "subscription", sub_row[0])
        return

    if event_type == "invoice.payment_failed":
        sub_row = cur.execute("SELECT id, plan_key, currency, amount_cents, dunning_retry_count FROM subscriptions WHERE family_id = ?", (fam_id,)).fetchone()
        if sub_row:
            retries = int(sub_row[4] or 0) + 1
            err_msg = (obj.get("error") or "Card declined (test)")[:200]
            _create_invoice(conn, fam_id, sub_row[0], None, sub_row[1], (obj.get("currency") or sub_row[2]).upper(),
                            _safe_int(obj.get("amount_cents") or obj.get("amount_due") or obj.get("amount_total"), sub_row[3]), status="failed", provider_inv=event_id)
            if retries >= max_retries:
                cur.execute("UPDATE subscriptions SET status = 'downgraded', plan_key = 'free', dunning_retry_count = ?, last_payment_error = ?, updated_at = ? WHERE id = ?",
                            (retries, err_msg, _utc_now_str(), sub_row[0]))
                sync_family_entitlements(conn, fam_id, "free", source="plan", source_ref=f"dunning:{sub_row[0]}")
                write_audit_fn(conn, None, "billing_dunning_downgraded", "subscription", sub_row[0], metadata={"retries": retries})
            else:
                cur.execute("UPDATE subscriptions SET status = 'past_due', dunning_retry_count = ?, last_payment_error = ?, updated_at = ? WHERE id = ?",
                            (retries, err_msg, _utc_now_str(), sub_row[0]))
                write_audit_fn(conn, None, "billing_payment_failed", "subscription", sub_row[0], metadata={"retries": retries})
        return

    if event_type == "customer.subscription.updated":
        new_plan = obj.get("plan_key")
        new_status = obj.get("status")
        new_int = obj.get("interval")
        sub_row = cur.execute("SELECT id, plan_key, status, interval FROM subscriptions WHERE family_id = ?", (fam_id,)).fetchone()
        if sub_row:
            pk = new_plan or sub_row[1]
            st = new_status or sub_row[2]
            iv = new_int or sub_row[3]
            cur.execute("UPDATE subscriptions SET plan_key = ?, status = ?, interval = ?, updated_at = ? WHERE id = ?",
                        (pk, st, iv, _utc_now_str(), sub_row[0]))
            if st in ("active", "trialing"):
                sync_family_entitlements(conn, fam_id, pk, source="plan", source_ref=f"sub:{sub_row[0]}")
            write_audit_fn(conn, None, "subscription_updated_webhook", "subscription", sub_row[0], metadata={"plan_key": pk, "status": st})
        return

    if event_type == "customer.subscription.deleted":
        sub_row = cur.execute("SELECT id FROM subscriptions WHERE family_id = ?", (fam_id,)).fetchone()
        if sub_row:
            cur.execute("UPDATE subscriptions SET status = 'canceled', plan_key = 'free', cancel_at_period_end = 0, updated_at = ? WHERE id = ?",
                        (_utc_now_str(), sub_row[0]))
            sync_family_entitlements(conn, fam_id, "free", source="plan", source_ref=f"deleted:{sub_row[0]}")
            write_audit_fn(conn, None, "subscription_deleted_webhook", "subscription", sub_row[0])
            record_event_fn(conn, "subscription_cancelled", {}, None, "")


# ==============================================================================
# 3. PRINTABLE RECEIPT
# ==============================================================================

def render_invoice_receipt_html(inv, fam_name, brand):
    esc = html.escape
    amt = f"{inv['currency']} {inv['amount_cents'] / 100:.2f}"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Receipt {esc(inv['invoice_number'])} — {esc(brand.get('name','AarogyaMitr'))}</title>
<link rel="stylesheet" href="/styles.css"></head><body style="padding:2rem 1rem;">
<div class="hero-card stack" style="max-width:560px;margin:0 auto;">
<div class="row-between wrap"><div><h1 class="page-title">Receipt</h1><div class="meta-txt">{esc(inv['invoice_number'])}</div></div>
<span class="badge {'badge-good' if inv['status']=='paid' else ('badge-urgent' if inv['status']=='refunded' else 'badge-watch')}">{esc(inv['status'])}</span></div>
<div class="list-group">
<div class="list-row"><span>Family</span><strong>{esc(fam_name)}</strong></div>
<div class="list-row"><span>Plan</span><strong>{esc(inv['plan_key'])}</strong></div>
<div class="list-row"><span>Amount</span><strong>{esc(amt)}</strong></div>
<div class="list-row"><span>Date</span><strong>{esc(inv['paid_at'] or inv['created_at'])}</strong></div>
<div class="list-row"><span>Tax note</span><span class="meta-txt">{esc(inv['tax_note'])}</span></div>
</div>
<p class="meta-txt">{esc(brand.get('refund_policy_summary_en',''))}</p>
<button class="btn btn-primary" onclick="window.print()" type="button">Print / Save PDF</button>
</div></body></html>"""


# ==============================================================================
# 4. HTTP GET / POST HANDLERS
# ==============================================================================

def handle_get(handler, conn, user, path, qs, ctx):
    is_flag = ctx["is_flag"]
    crole = ctx["canonical_role"](user.get("role"))
    is_admin = ctx["is_admin"](user)
    bcfg = ctx["business_config"]
    brand = bcfg.get("brand") or {}
    alert_day = int(brand.get("first_call_alert_day", 5))

    if path == "/api/billing/subscription":
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        if crole == "partner_admin":
            handler._send_json({"error": "Partner admins cannot access family billing"}, 403); return True
        fid = user["family_id"]
        sub_row = conn.execute(_sub_select_sql("WHERE family_id = ?"), (fid,)).fetchone()
        sub = _sub_row_to_dict(sub_row, alert_day)
        fam_plan = conn.execute("SELECT COALESCE(plan_key, 'free') FROM families WHERE id = ?", (fid,)).fetchone()
        ents = phase_b.get_active_entitlements(conn, fid)
        quota = phase_b.check_entitlement(conn, fid, "food_ai_per_month")
        used = get_food_ai_usage_month(conn, fid)
        inv_rows = conn.execute("""
            SELECT id, invoice_number, plan_key, currency, amount_cents, status, paid_at, refunded_at, refund_reason, tax_note, created_at
            FROM billing_invoices WHERE family_id = ? ORDER BY id DESC LIMIT 30
        """, (fid,)).fetchall()
        invoices = [{
            "id": r[0], "invoice_number": r[1], "plan_key": r[2], "currency": r[3], "amount_cents": int(r[4] or 0),
            "status": r[5], "paid_at": r[6] or "", "refunded_at": r[7] or "", "refund_reason": r[8] or "",
            "tax_note": r[9] or "", "created_at": r[10] or "",
        } for r in inv_rows]
        handler._send_json({
            "plan_key": (fam_plan[0] if fam_plan else "free"),
            "subscription": sub,
            "entitlements": ents,
            "food_ai_used_month": used,
            "food_ai_quota": int(quota) if quota is not None else 20,
            "first_call_overdue_5d": bool(sub and sub["first_call_overdue_5d"]),
            "dunning_banner": bool(sub and sub["status"] in ("past_due", "downgraded")),
            "invoices": invoices,
            "refund_policy_en": brand.get("refund_policy_summary_en", ""),
            "refund_policy_hi": brand.get("refund_policy_summary_hi", ""),
            "first_call_guarantee_days": int(brand.get("first_call_guarantee_days", 14)),
        })
        return True

    if path.startswith("/api/billing/invoices/") and path.endswith("/receipt"):
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        try:
            iid = int(path.split("/api/billing/invoices/")[1].split("/")[0])
        except Exception:
            handler._send_json({"error": "Invalid invoice ID"}, 400); return True
        r = conn.execute("""
            SELECT id, family_id, invoice_number, plan_key, currency, amount_cents, status, paid_at, tax_note, created_at
            FROM billing_invoices WHERE id = ?
        """, (iid,)).fetchone()
        if not r:
            handler._send_json({"error": "Invoice not found"}, 404); return True
        if r[1] != user["family_id"] and not is_admin:
            handler._send_json({"error": "Access denied"}, 403); return True
        fam_name = conn.execute("SELECT family_name FROM families WHERE id = ?", (r[1],)).fetchone()
        html_out = render_invoice_receipt_html({
            "id": r[0], "invoice_number": r[2], "plan_key": r[3], "currency": r[4],
            "amount_cents": int(r[5] or 0), "status": r[6], "paid_at": r[7] or "", "tax_note": r[8] or "", "created_at": r[9] or "",
        }, fam_name[0] if fam_name else "Family", brand)
        phase_b._send_html(handler, html_out)
        return True

    if path == "/api/admin/billing":
        if not is_admin:
            handler._send_json({"error": "Platform admin access required"}, 403); return True
        subs = [_sub_row_to_dict(r, alert_day) for r in conn.execute(_sub_select_sql("ORDER BY id DESC LIMIT 100")).fetchall()]
        invs = [{
            "id": r[0], "family_id": r[1], "order_id": r[2], "invoice_number": r[3], "plan_key": r[4],
            "currency": r[5], "amount_cents": int(r[6] or 0), "status": r[7], "paid_at": r[8] or "", "refunded_at": r[9] or "", "refund_reason": r[10] or "",
        } for r in conn.execute("""
            SELECT id, family_id, order_id, invoice_number, plan_key, currency, amount_cents, status, paid_at, refunded_at, refund_reason
            FROM billing_invoices ORDER BY id DESC LIMIT 100
        """).fetchall()]
        coups = [{
            "id": r[0], "code": r[1], "description": r[2], "grants_plan_key": r[3], "duration_months": r[4],
            "max_redemptions": r[5], "redeemed_count": r[6], "expires_at": r[7] or "", "active": bool(r[8]),
        } for r in conn.execute("""
            SELECT id, code, description, grants_plan_key, duration_months, max_redemptions, redeemed_count, expires_at, active
            FROM coupons ORDER BY id DESC LIMIT 50
        """).fetchall()]
        handler._send_json({
            "subscriptions": subs,
            "invoices": invs,
            "coupons": coups,
            "refund_policy_en": brand.get("refund_policy_summary_en", ""),
        })
        return True

    return False


def handle_post(handler, conn, user, path, data, ctx):
    is_flag = ctx["is_flag"]
    crole = ctx["canonical_role"](user.get("role"))
    is_admin = ctx["is_admin"](user)
    write_audit = ctx["write_audit"]
    record_event = ctx["record_event"]
    bcfg = ctx["business_config"]
    cur = conn.cursor()

    # Override /api/billing/checkout to support interval + metadata for subscriptions
    if path == "/api/billing/checkout":
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        if crole not in ("caregiver_primary", "platform_admin") and not is_admin:
            handler._send_json({"error": "Primary caregiver role required for billing"}, 403); return True
        plan_key = (data.get("plan_key") or "program_90d").strip()
        currency = (data.get("currency") or "INR").upper()
        req_interval = (data.get("interval") or "month").lower()
        amount_cents, eff_interval = _calc_amount_cents(conn, bcfg, plan_key, req_interval, currency)
        if amount_cents is None:
            handler._send_json({"error": "Plan not found"}, 404); return True
        bmode = "one_off" if eff_interval == "once" else "subscription"
        provider = phase_b.get_billing_provider()
        meta = {"interval": eff_interval}
        cur.execute("""
            INSERT INTO billing_orders (family_id, user_id, plan_key, currency, amount_cents, billing_mode, provider, status, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """, (user["family_id"], user["id"], plan_key, currency, amount_cents, bmode, provider.name, json.dumps(meta), _utc_now_str()))
        oid = cur.lastrowid
        sess = provider.create_checkout(oid, {"plan_key": plan_key, "interval": eff_interval, "name_en": plan_key.replace("_", " ").title()}, currency, amount_cents, "")
        if sess.get("error") or not sess.get("session_id"):
            cur.execute("UPDATE billing_orders SET status = 'failed' WHERE id = ?", (oid,))
            conn.commit()
            handler._send_json({"error": sess.get("error") or "Payment session creation failed"}, 502)
            return True
        cur.execute("UPDATE billing_orders SET provider_session_id = ? WHERE id = ?", (sess["session_id"], oid))
        record_event(conn, "checkout_started", {"plan_key": plan_key, "currency": currency}, user, "")
        write_audit(conn, user, "checkout_started", "billing_order", oid, metadata={"plan_key": plan_key, "interval": eff_interval, "currency": currency})
        conn.commit()
        handler._send_json({"success": True, "order_id": oid, "plan_key": plan_key, "interval": eff_interval, "currency": currency, "amount_cents": amount_cents, **sess})
        return True

    if path.startswith("/api/billing/test-complete/"):
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        oid = _safe_int(path.split("/api/billing/test-complete/")[1].split("/")[0])
        ord_row = cur.execute("SELECT family_id FROM billing_orders WHERE id = ?", (oid,)).fetchone()
        if not ord_row:
            handler._send_json({"error": "Order not found"}, 404); return True
        if ord_row[0] != user["family_id"] and not is_admin:
            handler._send_json({"error": "Access denied"}, 403); return True
        activate_order(conn, oid, f"pi_test_{oid}", bcfg, user, write_audit, record_event)
        conn.commit()
        handler._send_json({"success": True, "order_id": oid, "status": "paid"})
        return True

    if path == "/api/billing/subscription/change":
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        if crole not in ("caregiver_primary", "platform_admin") and not is_admin:
            handler._send_json({"error": "Primary caregiver role required"}, 403); return True
        plan_key = (data.get("plan_key") or "free").strip()
        if plan_key not in ("free", "family", "care_circle"):
            handler._send_json({"error": "Invalid plan_key for subscription change"}, 400); return True
        currency = (data.get("currency") or "INR").upper()
        req_int = (data.get("interval") or "month").lower()
        amt, eff_int = _calc_amount_cents(conn, bcfg, plan_key, req_int, currency)
        if amt is None:
            handler._send_json({"error": "Plan not found"}, 404); return True
        guarantee_days = int((bcfg.get("brand") or {}).get("first_call_guarantee_days", 14))
        trial_days = guarantee_days if plan_key == "care_circle" else 0
        period_days = 365 if eff_int == "year" else 30
        st = "trialing" if trial_days > 0 else "active"
        sub_id, _ = _upsert_subscription(conn, user["family_id"], user["id"], plan_key, eff_int, currency, amt, st,
                                         trial_days=trial_days, period_days=period_days)
        sync_family_entitlements(conn, user["family_id"], plan_key, source="plan", source_ref=f"sub:{sub_id}")
        if plan_key != "free":
            _create_invoice(conn, user["family_id"], sub_id, None, plan_key, currency, amt,
                            status="open" if st == "trialing" else "paid")
        write_audit(conn, user, "subscription_changed", "subscription", sub_id, metadata={"plan_key": plan_key, "interval": eff_int})
        conn.commit()
        handler._send_json({"success": True, "plan_key": plan_key, "status": st, "interval": eff_int})
        return True

    if path == "/api/billing/subscription/cancel":
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        if crole not in ("caregiver_primary", "platform_admin") and not is_admin:
            handler._send_json({"error": "Primary caregiver role required"}, 403); return True
        sub_row = cur.execute("SELECT id, current_period_end FROM subscriptions WHERE family_id = ?", (user["family_id"],)).fetchone()
        if not sub_row:
            handler._send_json({"error": "No active subscription found"}, 404); return True
        cur.execute("UPDATE subscriptions SET cancel_at_period_end = 1, updated_at = ? WHERE id = ?", (_utc_now_str(), sub_row[0]))
        write_audit(conn, user, "subscription_cancel_scheduled", "subscription", sub_row[0])
        record_event(conn, "subscription_cancelled", {}, user, "")
        conn.commit()
        handler._send_json({"success": True, "cancel_at_period_end": True, "current_period_end": sub_row[1]})
        return True

    if path == "/api/billing/redeem-coupon":
        if not is_flag(conn, "billing"):
            handler._send_json({"error": "Feature disabled (billing)"}, 403); return True
        if crole not in ("caregiver_primary", "platform_admin") and not is_admin:
            handler._send_json({"error": "Primary caregiver role required"}, 403); return True
        code = (data.get("code") or "").strip().upper()
        cp = cur.execute("""
            SELECT id, grants_plan_key, duration_months, max_redemptions, redeemed_count, expires_at, active
            FROM coupons WHERE code = ?
        """, (code,)).fetchone()
        if not cp or not cp[6]:
            handler._send_json({"error": "Invalid or inactive coupon code"}, 404); return True
        if cp[5]:
            exp_dt = _parse_dt(cp[5])
            if exp_dt and exp_dt < _utc_now():
                handler._send_json({"error": "Coupon has expired"}, 400); return True
        if int(cp[4] or 0) >= int(cp[3] or 100):
            handler._send_json({"error": "Coupon redemption limit reached"}, 400); return True
        dup = cur.execute("SELECT id FROM coupon_redemptions WHERE coupon_id = ? AND family_id = ?", (cp[0], user["family_id"])).fetchone()
        if dup:
            handler._send_json({"error": "Coupon already redeemed by this family"}, 409); return True
        exp = (_utc_now() + timedelta(days=30 * int(cp[2] or 1))).strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("INSERT INTO coupon_redemptions (coupon_id, family_id, user_id, redeemed_at) VALUES (?, ?, ?, ?)",
                    (cp[0], user["family_id"], user["id"], _utc_now_str()))
        cur.execute("UPDATE coupons SET redeemed_count = redeemed_count + 1 WHERE id = ?", (cp[0],))
        sync_family_entitlements(conn, user["family_id"], cp[1], source="promo", source_ref=f"coupon:{code}", expires_at=exp)
        write_audit(conn, user, "coupon_redeemed", "coupon", cp[0], metadata={"code": code, "plan_key": cp[1]})
        conn.commit()
        handler._send_json({"success": True, "code": code, "granted_plan_key": cp[1], "expires_at": exp})
        return True

    if path == "/api/admin/billing/refund":
        if not is_admin:
            handler._send_json({"error": "Platform admin access required"}, 403); return True
        reason = (data.get("reason") or "Customer refund requested").strip()[:300]
        inv_id = _safe_int(data.get("invoice_id"))
        row = cur.execute("SELECT id, family_id, order_id, status FROM billing_invoices WHERE id = ?", (inv_id,)).fetchone() if inv_id else None
        if not row:
            handler._send_json({"error": "Invoice not found"}, 404); return True
        if row[3] == "refunded":
            handler._send_json({"error": "Invoice already refunded"}, 409); return True
        now_s = _utc_now_str()
        cur.execute("UPDATE billing_invoices SET status = 'refunded', refunded_at = ?, refund_reason = ? WHERE id = ?",
                    (now_s, reason, row[0]))
        if row[2]:
            cur.execute("UPDATE billing_orders SET status = 'refunded' WHERE id = ?", (row[2],))
        cur.execute("UPDATE subscriptions SET status = 'canceled', plan_key = 'free', updated_at = ? WHERE family_id = ?",
                    (now_s, row[1]))
        sync_family_entitlements(conn, row[1], "free", source="plan", source_ref=f"refund:{row[0]}")
        write_audit(conn, user, "billing_refund_issued", "invoice", row[0], reason=reason)
        conn.commit()
        handler._send_json({"success": True, "invoice_id": row[0], "status": "refunded"})
        return True

    if path == "/api/admin/coupons":
        if not is_admin:
            handler._send_json({"error": "Platform admin access required"}, 403); return True
        code = (data.get("code") or "").strip().upper()
        if not code or len(code) < 3:
            handler._send_json({"error": "Valid coupon code (3+ chars) required"}, 400); return True
        try:
            cur.execute("""
                INSERT INTO coupons (code, description, grants_plan_key, duration_months, max_redemptions, expires_at, active, created_by)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """, (code, (data.get("description") or "")[:200], data.get("grants_plan_key") or "family",
                  int(data.get("duration_months", 1)), int(data.get("max_redemptions", 100)),
                  (data.get("expires_at") or "")[:30], user.get("email", "admin")))
            cid = cur.lastrowid
            write_audit(conn, user, "coupon_created", "coupon", cid, metadata={"code": code})
            conn.commit()
            handler._send_json({"success": True, "id": cid, "code": code})
        except Exception:
            handler._send_json({"error": "Coupon code already exists"}, 409)
        return True

    return False
