# AarogyaMitr 3.0 — Family Health, Bevel Physiology & Indian Nutrition

An investor-ready health platform designed for **Indian parents and their children**. Combines **Bevel's biometric & AI systems** with a serene, uncluttered **Parent Mode**, a full **Family Caregiver Portal** (where children select meal & fitness plans and track parents daily), strict single-language toggling (`EN` | `हिं`), PWA installation, macOS `.app` bundle, and zero-dependency **Railway** deployment.

---

## Investor Demo Flow (30 Seconds)
1. **Family Care Portal** (default demo: **Sharma Family**, invite code `SHARMA-482`):
   * See **Sunita (Mother, 62)** and **Rajesh (Father, 66)** side-by-side with live Recovery, Strain, Sleep, Energy Bank, adherence progress, BP, Blood Sugar, and smart Care Alerts.
   * Click **Manage Plans** to assign a clinical Meal Plan (*Diabetic Low-GI*, *Heart DASH*, *Bone & Joint High-Calcium*, *Gentle Gut*) or Senior Fitness Plan + write a loving note for the parent.
2. **Switch to Parent View** (`Parent View` button):
   * Ultra-calm, un-busy daily screen with 3 rings, today's assigned meal & exercise with 1-tap **"I Ate This"** / **"Start Timer"**, water `+1`, medicines confirmation, and `🔊 Listen` voice guidance.
   * Open **Meals** to snap a food photo, speak/type a meal, or tap a packaged Indian food barcode to see **Food Quality Score**, **Glycemic Impact**, and the **2-Hour Post-Meal Glucose Curve**.
3. **Open Insights (Full Bevel Assessment)**:
   * **Overview**: Morning Intelligence Briefing, Interactive AI Health Coach, Energy Bank & Stress Monitor curves, Timeline.
   * **Sleep**: Deep / REM / Core / Awake Sleep Stages bar, 7-Day Sleep Bank, Recovery vs Strain trend.
   * **Vitals**: Clinical Health Monitor (BP, Sugar, RHR, HRV, SpO2, Resp Rate), Wearable Sync simulation, CSV export.
   * **Journal**: Daily check-in, 8 senior habits, automatic Habit Impact Correlations (`+X%` / `-Y%`).
   * **Profile**: Full parent profile, ailments, sleep/water goals, optional Gemini API key.

Demo accounts (password: `demo123`):
* Caregiver: `rohan@sharma.family`
* Mother: `sunita@sharma.family`
* Father: `rajesh@sharma.family`

---

## Run Locally
```bash
python3 -u server.py
# Open http://localhost:8080
```
Zero pip packages required (Python 3.9+ stdlib).

## Deploy on Railway
1. Push this repo to GitHub (`amandhuria/aarogyamitr`).
2. Create a new project in Railway -> **Deploy from GitHub repo**.
3. Railway automatically builds with `Dockerfile` and runs the healthcheck on `/health`.
4. Generate a public `*.up.railway.app` domain in **Settings -> Networking**.
5. (Optional) Attach a Railway Volume at `/app/data` to persist SQLite across redeploys, and optionally set `GEMINI_API_KEY` for live multimodal Gemini Vision meal scanning.
