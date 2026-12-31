/**
 * Unified Wearable Bridge for AarogyaMitr Native Mobile Apps (Capacitor 7 iOS & Android).
 *
 * Uses @capgo/capacitor-health (plugin name: "Health") to read real sensor data from:
 *   - Android: Google Health Connect (Wear OS, Samsung Health, Fitbit, Garmin, etc.)
 *   - iOS: Apple HealthKit (Apple Watch)
 *
 * Runtime WebView integration lives in ../public/native-health.js (window.AM_NATIVE_HEALTH).
 * No simulated/fake data is ever sent to /api/v1/wearables/sync.
 */
export const HEALTH_READ_TYPES = [
  "steps",
  "heartRate",
  "restingHeartRate",
  "heartRateVariability",
  "oxygenSaturation",
  "respiratoryRate",
  "sleep",
  "bloodPressure",
  "bloodGlucose",
  "workouts",
];

export async function syncWearableBatch({ apiBase, authToken, memberId, platform, samples }) {
  if (!authToken || !memberId || !["apple_health", "health_connect"].includes(platform)) {
    throw new Error("Invalid wearable sync parameters");
  }
  const url = `${apiBase}/api/v1/wearables/sync`;
  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${authToken}`,
    },
    body: JSON.stringify({
      member_id: memberId,
      platform,
      samples,
    }),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    throw new Error(err.error || `Wearable sync failed (${resp.status})`);
  }
  return resp.json();
}

export async function connectWearableDevice({ apiBase, authToken, memberId, platform, deviceName, osVersion, appVersion, permissions }) {
  const resp = await fetch(`${apiBase}/api/v1/wearables/connect`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${authToken}`,
    },
    body: JSON.stringify({
      member_id: memberId,
      platform,
      device_name: deviceName,
      os_version: osVersion,
      app_version: appVersion,
      permissions: permissions || {},
    }),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    throw new Error(err.error || `Connect failed (${resp.status})`);
  }
  return resp.json();
}
