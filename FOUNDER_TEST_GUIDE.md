# AarogyaMitr (Amanishe Health Essentials LLP) — 10-Minute Founder Test & Go-Live Guide

**Live App:** `https://web-production-cba1251b.up.railway.app/app`  
**Public Marketing Site:** `https://web-production-cba1251b.up.railway.app/site` (serves at `/` once `site_v2` is ON)  
**Admin Console:** `https://web-production-cba1251b.up.railway.app/admin`  
**Care Partner Console:** `https://web-production-cba1251b.up.railway.app/care-partner`  
**Partner Portal:** `https://web-production-cba1251b.up.railway.app/partner`

---

## Step 1 — Run the 1-Click Live Smoke Test (1 min)
1. Open `/admin` and sign in with **`dhuria.aman@gmail.com`** and the password you registered.
2. On **Pilot pipeline → Launch readiness**, click **`Run live smoke test`**.
   - Checks live connectivity (read-only, zero charges) to:
     - **Gemini 2.5 Flash-Lite** (live AI reply)
     - **Stripe Live** (authenticated customer list call)
     - **Meta WhatsApp Cloud API** (verified sender phone & name)
3. Verify the persistent volume backup card shows `/app/data · writable=True · mode=wal`.

## Step 2 — Create Your First Real Staff Accounts (2 min)
Now that demo mode is locked down (`DISABLE_DEMO_MODE=1`), create real accounts in `/admin` → **Families** → **Staff accounts and Care Partner assignments**:
1. Create a **Care Partner** account (signs in at `/care-partner`).
2. Create a **Clinical Reviewer** account (approves templates/rules/fasting drafts in `/admin` → **Clinical & programs**).
3. Use **Assign Care Partner** to link a Care Partner user ID to any family ID.

## Step 3 — Clinical Sign-Offs & Rollout Flags (2 min)
1. In `/admin` → **Clinical & programs**, review and approve:
   - The **2 draft program templates**
   - Default urgent alert thresholds (`180/120`, `<70`/`>300`, `SpO2 <92%`)
   - The **1 fasting calendar draft**
2. In `/admin` → **Feature flags**, click one rollout preset:
   - **`1. Pilot site`** — public landing page & pilot form at `/`
   - **`2. Paid core`** — adds live Stripe billing (`₹0 / ₹500 / ₹1,000 / ₹5,000`), meds/alerts v2, Care Partner console, 90-Day Program, lab verification
   - **`3. Full platform`** — enables all 12 modules including Family Circle, Records Vault, Fasting, WhatsApp, Partners & Provider Directory

## Step 4 — End-to-End Live Test Checklist (5 min)
- [ ] **Public site & pilot lead:** Open `/site`, confirm INR pricing (`₹0`, `₹500/mo`, `₹1,000/mo`, `₹5,000`), submit a test pilot application, verify it appears in `/admin` → **Pilot pipeline**.
- [ ] **Caregiver + Parent flow:** From your caregiver account, generate an 8-char invite link, open it in an incognito tab to join as a parent, confirm consent toggles, approve in Caregiver **Family**.
- [ ] **Gemini 2.5 live AI:** Log a meal (photo or text) and ask Health Coach a wellness question; also ask a medicine/dose change question to confirm the safety refusal works.
- [ ] **Safety alerts:** Enter BP `190/125` and confirm urgent state + `112` guidance + caregiver alert.
- [ ] **Records & Emergency Card:** Upload a test PDF/image, create a PIN-protected `/share/...` doctor link, test PIN unlock, revoke and confirm `410`, preview printable Emergency Card with QR.
- [ ] **Stripe & Refunds:** When testing real billing (`billing` ON), complete a small live checkout and verify `/api/billing/webhook` marks the order paid in `/admin` → **Billing & refunds** (you can issue a refund right from the Stripe Dashboard).
- [ ] **WhatsApp:** Note the current Meta access token is **temporary** on the test sender number. Once Meta verifies **Amanishe Health Essentials LLP**, switch to a permanent System User token + real sender phone number, submit the 8 utility templates in `phase_d.py`, and add `SMS_PROVIDER_KEY`.
- [ ] **Offline & Hindi:** Toggle **हिं** (Hindi) and confirm all labels switch cleanly with zero clipping.

## Legal & Brand Notes
- Entity: **Amanishe Health Essentials LLP (India)**
- Grievance Officer: **Aman Dhuria** (`gymfuel7@gmail.com`)
- Live pages: `/privacy`, `/terms`, `/refunds`, `/grievance`
- When ready to rebrand to **Kaimo** and attach a custom domain, update `APP_BASE_URL` in Railway and run a brand sweep across `config/business_config.json` and `public/`.
