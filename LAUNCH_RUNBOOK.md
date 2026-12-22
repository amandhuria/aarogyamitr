# AarogyaMitr — Production Launch Runbook (`v3.11.0-launch-ready`)

Live URL: `https://web-production-cba1251b.up.railway.app/`  
Admin Console: `/admin` · Care Partner Console: `/care-partner` · Partner Portal: `/partner`

## 1. Railway Storage & Backups (Do First — 2 min)
1. Open Railway project → Service → **Volumes** → **Add Volume**.
2. Mount path: **`/app/data`** (SQLite WAL database + daily rotating 7-day backups in `/app/data/backups/`).
3. Verify in `/admin` → **Pilot pipeline** → **Launch readiness** card that `SQLite WAL & writable data dir` is green and click **Run DB backup** once.

## 2. Railway Environment Variables (Copy from `.env.example`)
- **Security (required before real users):** `SESSION_SECRET`, `ENCRYPTION_KEY`, `ADMIN_ALLOWED_EMAILS`, `APP_BASE_URL`, `DISABLE_DEMO_MODE=1`.
- **AI (activates live Gemini 2.5 instead of deterministic engine):** `GEMINI_API_KEY` (defaults: `gemini-2.5-flash` for food photo vision & Health Coach; `gemini-2.5-flash-lite` for background regulator synthesis).
- **Stripe (activates live Checkout, trial-end & refunds):** `STRIPE_SECRET_KEY` (`sk_live_...` or `sk_test_...`), `STRIPE_WEBHOOK_SECRET` (`whsec_...`).
  - Webhook URL: `https://web-production-cba1251b.up.railway.app/api/billing/webhook`
  - Events: `checkout.session.completed`, `payment_intent.succeeded`, `invoice.paid`, `invoice.payment_failed`, `customer.subscription.updated`, `customer.subscription.deleted`.
- **WhatsApp Cloud API (activates live Meta sends + SMS fallback):** `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `SMS_PROVIDER_KEY`.
  - Webhook URL: `https://web-production-cba1251b.up.railway.app/api/whatsapp/webhook`
  - Register & get Meta approval for the 8 utility templates listed in `phase_d.py` (`daily_checkin`, `med_reminder`, `meal_prompt`, `family_voice_note`, `appointment_reminder`, `caregiver_alert`, `caregiver_digest`, `care_call_reminder`).
- **Scheduled Worker (optional separate Railway Cron service):** Run `python3 worker.py --once` daily (morning IST) to send opted-in WhatsApp daily check-ins.

## 3. Clinical & Legal Sign-Off (Before Enabling Paid Tiers)
1. **Legal & Brand (`config/business_config.json` + legal HTML pages):** Replace all `TODO(decision)` markers — domain, legal entity, hosting region, overseas tax/GST note, grievance officer name/email (`public/grievance.html`), final prices, and refund policy (`public/refunds.html`).
2. **Clinical Reviewer (`/admin` → `Clinical & programs`):** Approve program templates, urgent alert thresholds (`180/120`, `<70`/`>300`, `SpO2 <92%`), and fasting calendar drafts.
3. **Custom Domain (optional):** Add your domain in Railway → Networking → Custom Domain, update `APP_BASE_URL`.

## 4. Phased Feature Flag Rollout (`/admin` → `Feature flags`)
All 12 business flags ship safely as **`false`**. Turn them ON in this order after checking **Launch readiness**:
1. Pilot intake: `site_v2`
2. Core paid care: `alerts_v2`, `care_partner`, `programs`, `lab_extract`, `billing`
3. Retention & extras: `family_circle`, `records`, `fasting_aware`
4. WhatsApp channel: `whatsapp` (after Meta template approvals)
5. B2B & directory: `partners`, `providers`
