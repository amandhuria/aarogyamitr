/**
 * Unified Wearable Bridge for AarogyaMitr Native Mobile Apps (Capacitor iOS & Android).
 * Reads real sensor data from:
 *   - iOS: Apple HealthKit (Apple Watch: HR, Resting HR, HRV SDNN, SpO2, Respiratory Rate,
 *          Sleep Stages, Steps, BP, Blood Glucose, Workouts)
 *   - Android: Google Health Connect (Wear OS, Samsung Health, Fitbit, Garmin, etc.)
 * Pushes idempotent batches to POST /api/v1/wearables/sync.
 *
 * NOTE: Requires native plugins installed inside Xcode (HealthKit entitlement) and
 * Android Studio (Health Connect permissions). No simulated/fake data is ever sent.
 */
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

/**
 * Sample payload contract produced by native HealthKit / Health Connect readers:
 * [
 *   { external_id: "hk_spo2_2026-12-26T08:00Z", type: "spo2", recorded_at: "2026-12-26 08:00:00", value: 98 },
 *   { external_id: "hk_rhr_2026-12-26", type: "resting_hr", recorded_at: "2026-12-26 07:30:00", value: 64 },
 *   { external_id: "hk_hrv_2026-12-26", type: "hrv_ms", recorded_at: "2026-12-26 07:30:00", value: 42 },
 *   { external_id: "hk_sleep_2026-12-26", type: "sleep_stages", log_date: "2026-12-26",
 *     value: { deep_min: 78, rem_min: 92, core_min: 235, awake_min: 22 } },
 *   { external_id: "hk_steps_2026-12-26", type: "steps", log_date: "2026-12-26", value: 6420 }
 * ]
 */
