# AarogyaMitr Native Mobile Apps (Android Health Connect + iOS HealthKit)

This Capacitor 7 workspace wraps the live AarogyaMitr web application (`https://web-production-cba1251b.up.railway.app/app`) into real native Android and iOS binaries capable of reading **Google Health Connect** (Wear OS, Samsung Health, Fitbit, Garmin, Pixel Watch, etc.) and **Apple HealthKit** (Apple Watch) sensors via `@capgo/capacitor-health`.

## Download Android APK (Automated via GitHub Actions)
Every push touching `mobile/**` or `.github/workflows/build-android-apk.yml` (or a manual run from **GitHub → Actions → Build Android APK**) automatically builds and publishes a fresh debug-signed `.apk`:

- **Direct download link:** `https://github.com/amandhuria/aarogyamitr/releases/download/android-latest/AarogyaMitr-android.apk`
- **Backup artifact:** **GitHub → Actions → Build Android APK → Artifacts → `AarogyaMitr-Android-APK`**

### Installing & Connecting Health Connect on Android
1. Open the download link on an Android phone (Android 8.0 / API 26 or newer; Android 14+ has Health Connect built-in).
2. Allow **"Install unknown apps"** for Chrome if prompted, then install **AarogyaMitr**.
3. On Android 9–13, install **Google Health Connect** from the Google Play Store if not already installed.
4. Sign in to AarogyaMitr → **Health → Log BP and sugar** → tap **Sync Health Connect** and grant read-only permissions for the metrics you want to sync (steps, heart rate, resting HR, HRV, SpO2, respiratory rate, sleep, BP, blood glucose, workouts).

## Local Build Steps (Optional)
```bash
cd mobile
npm install
npx cap add android
npm run configure:android
npm run sync:android
cd android && ./gradlew assembleDebug
```
Output APK: `mobile/android/app/build/outputs/apk/debug/app-debug.apk`.

### For Google Play Store Production (Later)
1. Lock final brand / `appId` in `capacitor.config.json` *before* first Play Store upload.
2. Create a Google Play Console account (\$25 one-time) and upload a signed release `.aab`.
3. Complete the Play Console **Health Apps / Health Connect** declaration form referencing `https://web-production-cba1251b.up.railway.app/privacy`.
4. Add `google-services.json` from Firebase if enabling native FCM push notifications.

## Backend Endpoints Already Live
- `POST /api/v1/wearables/connect`
- `POST /api/v1/wearables/sync` (idempotent batch sync up to 500 samples per call)
- `GET  /api/v1/wearables/status?member_id=<id>`
- `POST /api/v1/wearables/disconnect`
