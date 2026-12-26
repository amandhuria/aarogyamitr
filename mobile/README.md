# AarogyaMitr Native Mobile Apps (iOS HealthKit + Android Health Connect)

This Capacitor workspace wraps the live AarogyaMitr web application (`https://web-production-cba1251b.up.railway.app/app`) into real native iOS and Android binaries capable of reading Apple Watch (via **Apple HealthKit**) and Android/Wear OS/Samsung/Fitbit/Garmin sensors (via **Google Health Connect**).

## Prerequisites (Owner Accounts)
1. **Apple Developer Program** (\$99/year) + macOS with Xcode 16+.
2. **Google Play Console** (\$25 one-time) + Android Studio.

## Build Steps
```bash
cd mobile
npm install
npx cap add ios
npx cap add android
```
1. **iOS (Apple Watch / HealthKit):**
   - Open `npx cap open ios` in Xcode.
   - Enable **HealthKit** and **Push Notifications** capabilities under *Signing & Capabilities*.
   - Copy keys from `ios-Info.plist.snippet` into `ios/App/App/Info.plist`.
   - Call `connectWearableDevice()` then schedule `HKObserverQuery` / background delivery calling `syncWearableBatch()` (`mobile/src/wearable-bridge.js`) against `POST /api/v1/wearables/sync`.
   - Submit TestFlight build → App Store review.
2. **Android (Health Connect + Exact Alarms):**
   - Open `npx cap open android` in Android Studio.
   - Add permissions from `android-manifest.snippet` into `AndroidManifest.xml`.
   - Register the Health Connect privacy policy rationale intent (`https://web-production-cba1251b.up.railway.app/privacy`).
   - Complete the Google Play Health Connect declaration form before rolling out to production.

## Backend Endpoints Already Live
- `POST /api/v1/wearables/connect`
- `POST /api/v1/wearables/sync` (idempotent batch sync up to 500 samples per call)
- `GET  /api/v1/wearables/status?member_id=<id>`
- `POST /api/v1/wearables/disconnect`
