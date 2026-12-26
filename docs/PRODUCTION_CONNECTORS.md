# AarogyaMitr — Free-Now vs Paid-Later Production Connectors Checklist

Use this list when transitioning from free-tier testing to paid commercial scale.

## Currently Active / Free-Tier Ready (Zero Extra Cost Now)
- **Web Hosting & SQLite WAL Volume:** Railway current plan (`/app/data` persistent volume + daily rotating 7-day SQLite backups).
- **AI (Meal Photo, Voice/Text Estimation, Exercise & Coach):** Google Gemini API (`GEMINI_API_KEY`, server-side only, `20/10m` per user rate cap).
- **Voiceover (Exercise Guidance):** Free browser `speechSynthesis` with smart `getVoices()` selection + `0.8x/1.0x` speed, mute, replay, captions, and cancel-on-pause/close. Pre-rendered MP3 generator (`scripts/generate_voice_clips.py`) defaults to **Google Cloud TTS Neural2** (1,000,000 free characters/month).
- **Real Wearables Backend API:** `/api/v1/wearables/{connect,sync,status,disconnect}` is live and ready for native iOS (HealthKit) & Android (Health Connect) clients.
- **CSV / JSON Exports:** Built-in server-side `/api/export/health.csv` (UTF-8 BOM, formula-safe) and `/api/privacy/export` (full history JSON).

## Paid Connectors Required When Scaling / Selling Live
| Connector | Why Needed | Est. Cost | Railway Env Vars |
|---|---|---|---|
| **Google Cloud TTS Neural2** (over 1M chars/mo) *or* **Sarvam AI Bulbul V3/V4 Flash** | Pre-rendered warm Indian-accent / Hindi / regional MP3 voiceovers cached in PWA | Google: Free ≤1M chars/mo, then \$16/1M; Sarvam: ₹2–₹3 per 1k chars (~₹212–₹318 one-time for 60×8×2 clips) | `GOOGLE_TTS_API_KEY` or `SARVAM_API_KEY` |
| **Stripe Live Billing** | Collect ₹500/mo Family, ₹1,000/mo Care Circle, ₹5,000 90-Day Program + foreign cards (USD/AUD/GBP/AED/CAD) | ~2.9%–4.3% per txn (no monthly fee) | `STRIPE_SECRET_KEY` (`sk_live_...`), `STRIPE_WEBHOOK_SECRET` (`whsec_...`) |
| **Meta WhatsApp Cloud API** | Parent check-ins, medicine reminders, meal photos & caregiver alerts on WhatsApp | 1,000 free service msgs/mo; ~₹0.115 per utility template (India) | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET` |
| **Transactional Email (Resend / SendGrid)** | Password resets, billing receipts, weekly digests, pilot application confirmations | Free tier (3,000 emails/mo on Resend), then ~\$20/mo | `EMAIL_PROVIDER_KEY` |
| **SMS Fallback (Twilio / MSG91)** | Urgent alert fallback when push/WhatsApp delivery fails | ~₹0.15–₹0.25/SMS in India (DLT registration required) | `SMS_PROVIDER_KEY` |
| **Railway Managed PostgreSQL** | Multi-instance scaling, automated point-in-time encrypted backups (migration script: `scripts/migrate_sqlite_to_postgres.py`) | ~\$5–\$20/mo depending on RAM/disk | `DATABASE_URL` |
| **Private Object Storage (Cloudflare R2 / AWS S3)** | Meal photos, lab PDFs, family voice notes with expiring signed URLs | R2: Free ≤10 GB, \$0.015/GB-mo | `STORAGE_BUCKET`, `STORAGE_REGION`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY` |
| **Custom Domain + TLS** | Final brand domain (`Kaimo` or `AarogyaMitr`) | ~\$10–\$15/yr | `APP_BASE_URL` |
| **Apple Developer Program** | Publish native iOS app with **Apple HealthKit** (reads Apple Watch vitals/sleep/HRV/SpO2) | \$99/yr | Xcode signing & APNs key |
| **Google Play Console** | Publish native Android app with **Health Connect** & exact medicine alarms | \$25 one-time | Play signing & FCM key |
| **Clinical & Legal Review** | Sign off alert thresholds, exercise contraindications, fasting prompts, DPDP/GST/refund terms | One-time retainer | n/a |
| **Malware Scanning (optional Vault)** | Scan uploaded lab PDFs/images before storing | Hosted ClamAV / VirusTotal API | `CLAMAV_HOST` |
