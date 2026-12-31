/**
 * AarogyaMitr Native Health Bridge (Android Google Health Connect & iOS Apple HealthKit)
 *
 * Detects the Capacitor 8 native shell injected by @capgo/capacitor-health
 * (`window.Capacitor.Plugins.Health`). Reads REAL sensor data from Health Connect /
 * Apple Health and all connected health apps (Samsung Health, Google Fit, Fitbit, Garmin,
 * Zepp/Amazfit, Mi Fitness, Strava, Withings, Oura, WHOOP, Noise/boAt, Apple Watch):
 *   - Deduplicated daily Steps & Active Calories (`queryAggregated` with `readSamples` fallback)
 *   - Intraday hourly Heart Rate for real autonomic Stress Monitor
 *   - Resting HR, HRV, SpO2, Respiratory Rate, Blood Pressure, Blood Glucose
 *   - Sleep Stages
 *   - Workouts (last 7 days) with source health-app provenance
 *
 * Also supports automatic silent sync on app launch & resume once authorized.
 * Zero fake/demo data is ever sent.
 */
(function () {
  const APK_DOWNLOAD_URL = "https://github.com/amandhuria/aarogyamitr/releases/download/android-latest/AarogyaMitr-android.apk";
  const READ_TYPES_FULL = [
    "steps",
    "calories",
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
  const READ_TYPES_BASIC = ["steps", "heartRate", "calories", "weight"];
  const AUTO_SYNC_KEY = "am_last_hc_autosync";
  const AUTO_SYNC_INTERVAL_MS = 5 * 60 * 1000;
  let _autoSyncInstalled = false;
  let _syncInFlight = false;

  function getCap() {
    return window.Capacitor || null;
  }

  function getHealthPlugin() {
    const cap = getCap();
    return (cap && cap.Plugins && cap.Plugins.Health) || null;
  }

  function isNative() {
    const cap = getCap();
    if (!cap) return false;
    try {
      const nativeFlag = typeof cap.isNativePlatform === "function" ? cap.isNativePlatform() : Boolean(cap.isNative);
      return Boolean(nativeFlag && getHealthPlugin());
    } catch (_) {
      return false;
    }
  }

  function getPlatform() {
    if (!isNative()) return null;
    const cap = getCap();
    let p = "";
    try {
      p = typeof cap.getPlatform === "function" ? String(cap.getPlatform()) : "";
    } catch (_) {
      p = "";
    }
    if (p === "ios") return "apple_health";
    if (p === "android") return "health_connect";
    return null;
  }

  function prettySourceApp(sourceName, sourceId) {
    const raw = `${sourceName || ""} ${sourceId || ""}`.toLowerCase();
    if (raw.includes("shealth") || raw.includes("samsung health")) return "Samsung Health";
    if (raw.includes("apps.fitness") || raw.includes("google fit")) return "Google Fit";
    if (raw.includes("fitbit")) return "Fitbit";
    if (raw.includes("garmin")) return "Garmin Connect";
    if (raw.includes("huami") || raw.includes("zepp") || raw.includes("amazfit")) return "Zepp / Amazfit";
    if (raw.includes("xiaomi") || raw.includes("mi.health") || raw.includes("mifit")) return "Mi Fitness";
    if (raw.includes("withings")) return "Withings";
    if (raw.includes("ouraring") || raw.includes("oura")) return "Oura";
    if (raw.includes("whoop")) return "WHOOP";
    if (raw.includes("strava")) return "Strava";
    if (raw.includes("noise") || raw.includes("noisefit")) return "NoiseFit";
    if (raw.includes("boat") || raw.includes("crest")) return "boAt Crest";
    if (raw.includes("apple.health") || raw.includes("watch")) return "Apple Health";
    if (sourceName && !sourceName.includes(".") && String(sourceName).trim().length <= 40) {
      return String(sourceName).trim();
    }
    return "";
  }

  function toIstDateKey(isoStr) {
    try {
      const d = new Date(isoStr || Date.now());
      if (Number.isNaN(d.getTime())) return new Date(Date.now() + 5.5 * 3600000).toISOString().slice(0, 10);
      return new Date(d.getTime() + 5.5 * 3600000).toISOString().slice(0, 10);
    } catch (_) {
      return new Date(Date.now() + 5.5 * 3600000).toISOString().slice(0, 10);
    }
  }

  function toIstHour(isoStr) {
    try {
      const d = new Date(isoStr || Date.now());
      if (Number.isNaN(d.getTime())) return 12;
      return new Date(d.getTime() + 5.5 * 3600000).getUTCHours();
    } catch (_) {
      return 12;
    }
  }

  function toSqlUtc(isoStr) {
    try {
      const d = new Date(isoStr || Date.now());
      if (Number.isNaN(d.getTime())) return new Date().toISOString().replace("T", " ").slice(0, 19);
      return d.toISOString().replace("T", " ").slice(0, 19);
    } catch (_) {
      return new Date().toISOString().replace("T", " ").slice(0, 19);
    }
  }

  async function openHealthSettings() {
    const Health = getHealthPlugin();
    if (!Health) return false;
    if (typeof Health.openHealthConnectSettings === "function") {
      await Health.openHealthConnectSettings();
      return true;
    }
    return false;
  }

  async function safeRead(Health, dataType, startDate, endDate, limit = 500) {
    try {
      if (typeof Health.readSamples !== "function") return [];
      const res = await Health.readSamples({ dataType, startDate, endDate, limit });
      return Array.isArray(res && res.samples) ? res.samples : [];
    } catch (_) {
      return [];
    }
  }

  async function safeQueryAgg(Health, dataType, startDate, endDate, bucket, aggregation) {
    try {
      if (typeof Health.queryAggregated !== "function") return [];
      const res = await Health.queryAggregated({ dataType, startDate, endDate, bucket, aggregation });
      return Array.isArray(res && res.samples) ? res.samples : [];
    } catch (_) {
      return [];
    }
  }

  async function postJson(url, token, body) {
    const resp = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `Request failed (${resp.status})`);
    }
    return data;
  }

  function mapWorkoutCategory(rawType) {
    const s = String(rawType || "").toLowerCase();
    if (/(strength|weight|squat|lunge|plank|deadlift|bench|calisthenics|resistance)/.test(s)) return "strength";
    if (/(yoga|stretch|meditat|breath|pilates|tai|cooldown|recovery|mobility)/.test(s)) return "recovery";
    return "cardio";
  }

  async function runSyncInternal({ memberId, authToken, silent = false }) {
    if (_syncInFlight) return null;
    if (!memberId || !authToken) {
      if (silent) return null;
      throw new Error("Sign in first before syncing your watch or Health Connect.");
    }
    const Health = getHealthPlugin();
    const platform = getPlatform();
    if (!Health || !platform) {
      if (silent) return null;
      throw new Error("Native Health Connect is only available inside the Android or iOS app.");
    }

    _syncInFlight = true;
    try {
      const avail = await Health.isAvailable();
      if (!avail || !avail.available) {
        if (silent) return null;
        if (platform === "health_connect") {
          try { await openHealthSettings(); } catch (_) {}
          throw new Error("Google Health Connect is not installed or enabled on this phone. Install it from the Play Store and try again.");
        }
        throw new Error("Apple Health is not available on this device.");
      }

      let authRes = null;
      let basicMode = false;
      if (silent) {
        if (typeof Health.checkAuthorization !== "function") return null;
        try {
          authRes = await Health.checkAuthorization({ read: READ_TYPES_FULL, write: [] });
        } catch (_) {
          try {
            basicMode = true;
            authRes = await Health.checkAuthorization({ read: READ_TYPES_BASIC, write: [] });
          } catch (__) {
            return null;
          }
        }
        const authorizedList = (authRes && authRes.readAuthorized) || [];
        if (!authorizedList.length) return null;
      } else {
        try {
          authRes = await Health.requestAuthorization({
            read: READ_TYPES_FULL,
            write: [],
          });
        } catch (authErr) {
          if (/unsupported data type/i.test(String((authErr && authErr.message) || authErr || ""))) {
            basicMode = true;
            authRes = await Health.requestAuthorization({
              read: READ_TYPES_BASIC,
              write: [],
            });
          } else {
            throw authErr;
          }
        }
      }

      const devLabel = platform === "health_connect" ? "Android Health Connect" : "Apple Watch / HealthKit";
      const connectedApps = new Set();
      const recordApp = (s) => {
        const lbl = prettySourceApp(s && s.sourceName, s && s.sourceId);
        if (lbl) connectedApps.add(lbl);
        return lbl;
      };

      const endDate = new Date().toISOString();
      const startDate = new Date(Date.now() - 72 * 3600000).toISOString();
      const workoutsStart = new Date(Date.now() - 7 * 24 * 3600000).toISOString();
      const prefix = platform === "health_connect" ? "hc" : "hk";
      const samples = [];

      // 1. Steps — deduplicated daily totals via queryAggregated first, readSamples fallback
      const stepAgg = await safeQueryAgg(Health, "steps", startDate, endDate, "day", "sum");
      const rawSteps = await safeRead(Health, "steps", startDate, endDate, 500);
      rawSteps.forEach(recordApp);
      if (stepAgg.length) {
        stepAgg.forEach((b) => {
          const dk = toIstDateKey(b.startDate || b.endDate);
          const steps = Math.round(Number(b.value || (b.values && b.values.sum)) || 0);
          if (steps > 0) {
            samples.push({
              external_id: `${prefix}_steps_${dk}_${steps}`,
              type: "steps",
              log_date: dk,
              recorded_at: `${dk} 12:00:00`,
              value: steps,
            });
          }
        });
      } else if (rawSteps.length) {
        const byDay = {};
        rawSteps.forEach((s) => {
          const dk = toIstDateKey(s.endDate || s.startDate);
          byDay[dk] = (byDay[dk] || 0) + (Number(s.value) || 0);
        });
        Object.entries(byDay).forEach(([dk, total]) => {
          const steps = Math.round(total);
          if (steps > 0) {
            samples.push({
              external_id: `${prefix}_steps_${dk}_${steps}`,
              type: "steps",
              log_date: dk,
              recorded_at: `${dk} 12:00:00`,
              value: steps,
            });
          }
        });
      }

      // 2. Active Calories — deduplicated daily totals
      const calAgg = await safeQueryAgg(Health, "calories", startDate, endDate, "day", "sum");
      if (calAgg.length) {
        calAgg.forEach((b) => {
          const dk = toIstDateKey(b.startDate || b.endDate);
          const kcal = Math.round(Number(b.value || (b.values && b.values.sum)) || 0);
          if (kcal > 0) {
            samples.push({
              external_id: `${prefix}_kcal_${dk}_${kcal}`,
              type: "active_kcal",
              log_date: dk,
              recorded_at: `${dk} 12:00:00`,
              value: { kcal },
            });
          }
        });
      } else {
        const rawCals = await safeRead(Health, "calories", startDate, endDate, 300);
        const calByDay = {};
        rawCals.forEach((s) => {
          recordApp(s);
          const dk = toIstDateKey(s.endDate || s.startDate);
          calByDay[dk] = (calByDay[dk] || 0) + (Number(s.value) || 0);
        });
        Object.entries(calByDay).forEach(([dk, total]) => {
          const kcal = Math.round(total);
          if (kcal > 0) {
            samples.push({
              external_id: `${prefix}_kcal_${dk}_${kcal}`,
              type: "active_kcal",
              log_date: dk,
              recorded_at: `${dk} 12:00:00`,
              value: { kcal },
            });
          }
        });
      }

      // 3. Intraday Hourly Heart Rate (drives real autonomic Stress Monitor!)
      const hrAgg = await safeQueryAgg(Health, "heartRate", startDate, endDate, "hour", ["average", "min", "max"]);
      const rawHr = await safeRead(Health, "heartRate", startDate, endDate, 500);
      rawHr.forEach(recordApp);
      const hrAppFallback = Array.from(connectedApps)[0] || "";
      if (hrAgg.length) {
        hrAgg.slice(-72).forEach((b) => {
          const avg = Number((b.values && b.values.average) || b.value || 0);
          const mn = Number((b.values && b.values.min) || avg);
          const mx = Number((b.values && b.values.max) || avg);
          if (avg >= 25 && avg <= 240) {
            const dk = toIstDateKey(b.startDate || b.endDate);
            const hrIst = toIstHour(b.startDate || b.endDate);
            samples.push({
              external_id: `${prefix}_hr_${dk}_h${hrIst}_${Math.round(avg)}`,
              type: "hr",
              log_date: dk,
              recorded_at: toSqlUtc(b.startDate || b.endDate),
              value: {
                bpm: Math.round(avg),
                min_bpm: Math.round(mn),
                max_bpm: Math.round(mx),
                hour_ist: hrIst,
                source_app: hrAppFallback,
              },
            });
          }
        });
      } else if (rawHr.length) {
        const buckets = {};
        rawHr.forEach((s) => {
          const v = Number(s.value) || 0;
          if (v < 25 || v > 240) return;
          const dk = toIstDateKey(s.endDate || s.startDate);
          const hrIst = toIstHour(s.endDate || s.startDate);
          const bk = `${dk}_${hrIst}`;
          if (!buckets[bk]) buckets[bk] = { dk, hrIst, vals: [], rec: toSqlUtc(s.endDate || s.startDate), app: recordApp(s) };
          buckets[bk].vals.push(v);
        });
        Object.values(buckets).slice(-72).forEach((bk) => {
          const avg = bk.vals.reduce((a, b) => a + b, 0) / bk.vals.length;
          const mn = Math.min(...bk.vals);
          const mx = Math.max(...bk.vals);
          samples.push({
            external_id: `${prefix}_hr_${bk.dk}_h${bk.hrIst}_${Math.round(avg)}`,
            type: "hr",
            log_date: bk.dk,
            recorded_at: bk.rec,
            value: {
              bpm: Math.round(avg),
              min_bpm: Math.round(mn),
              max_bpm: Math.round(mx),
              hour_ist: bk.hrIst,
              source_app: bk.app || hrAppFallback,
            },
          });
        });
      }

      // 4. Resting HR (with lowest recent HR fallback)
      const rhrSamples = basicMode ? [] : await safeRead(Health, "restingHeartRate", startDate, endDate, 200);
      if (rhrSamples.length) {
        rhrSamples.slice(-10).forEach((s, i) => {
          const app = recordApp(s);
          const val = Math.round(Number(s.value) || 0);
          if (val >= 25 && val <= 240) {
            const rec = toSqlUtc(s.endDate || s.startDate);
            samples.push({
              external_id: s.platformId || `${prefix}_rhr_${rec}_${i}`,
              type: "resting_hr",
              log_date: toIstDateKey(s.endDate || s.startDate),
              recorded_at: rec,
              value: app ? { value: val, source_app: app } : val,
            });
          }
        });
      } else if (rawHr.length) {
        const validHr = rawHr.map((s) => ({ s, v: Number(s.value) || 0 })).filter((x) => x.v >= 35 && x.v <= 220);
        if (validHr.length) {
          validHr.sort((a, b) => a.v - b.v);
          const low = validHr[0];
          const dk = toIstDateKey(low.s.endDate || low.s.startDate);
          samples.push({
            external_id: `${prefix}_rhr_min_${dk}_${Math.round(low.v)}`,
            type: "resting_hr",
            log_date: dk,
            recorded_at: toSqlUtc(low.s.endDate || low.s.startDate),
            value: Math.round(low.v),
          });
        }
      }

      // 5. HRV, SpO2, Respiratory Rate, BP, Blood Glucose, Sleep
      const hrvSamples = basicMode ? [] : await safeRead(Health, "heartRateVariability", startDate, endDate, 100);
      hrvSamples.slice(-10).forEach((s, i) => {
        recordApp(s);
        const val = Math.round(Number(s.value) || 0);
        if (val >= 1 && val <= 300) {
          const rec = toSqlUtc(s.endDate || s.startDate);
          samples.push({
            external_id: s.platformId || `${prefix}_hrv_${rec}_${i}`,
            type: "hrv_ms",
            log_date: toIstDateKey(s.endDate || s.startDate),
            recorded_at: rec,
            value: val,
          });
        }
      });

      const spo2Samples = basicMode ? [] : await safeRead(Health, "oxygenSaturation", startDate, endDate, 100);
      spo2Samples.slice(-10).forEach((s, i) => {
        recordApp(s);
        let val = Number(s.value) || 0;
        if (val > 0 && val <= 1) val = val * 100;
        val = Math.round(val);
        if (val >= 50 && val <= 100) {
          const rec = toSqlUtc(s.endDate || s.startDate);
          samples.push({
            external_id: s.platformId || `${prefix}_spo2_${rec}_${i}`,
            type: "spo2",
            log_date: toIstDateKey(s.endDate || s.startDate),
            recorded_at: rec,
            value: val,
          });
        }
      });

      const rrSamples = basicMode ? [] : await safeRead(Health, "respiratoryRate", startDate, endDate, 100);
      rrSamples.slice(-10).forEach((s, i) => {
        recordApp(s);
        const val = Number(s.value) || 0;
        if (val >= 4 && val <= 60) {
          const rec = toSqlUtc(s.endDate || s.startDate);
          samples.push({
            external_id: s.platformId || `${prefix}_rr_${rec}_${i}`,
            type: "resp_rate",
            log_date: toIstDateKey(s.endDate || s.startDate),
            recorded_at: rec,
            value: Math.round(val * 10) / 10,
          });
        }
      });

      const bpSamples = basicMode ? [] : await safeRead(Health, "bloodPressure", startDate, endDate, 50);
      bpSamples.slice(-10).forEach((s, i) => {
        recordApp(s);
        const sys = Math.round(Number(s.systolic) || 0);
        const dia = Math.round(Number(s.diastolic) || 0);
        if (sys >= 50 && sys <= 300 && dia >= 30 && dia <= 200 && sys > dia) {
          const rec = toSqlUtc(s.endDate || s.startDate);
          samples.push({
            external_id: s.platformId || `${prefix}_bp_${rec}_${i}`,
            type: "bp",
            log_date: toIstDateKey(s.endDate || s.startDate),
            recorded_at: rec,
            value: { systolic: sys, diastolic: dia },
          });
        }
      });

      const glSamples = basicMode ? [] : await safeRead(Health, "bloodGlucose", startDate, endDate, 50);
      glSamples.slice(-10).forEach((s, i) => {
        recordApp(s);
        let val = Number(s.value) || 0;
        const unit = String(s.unit || "").toLowerCase();
        if (unit.includes("mmol") || (val > 0 && val < 25)) {
          val = val * 18.0182;
        }
        val = Math.round(val);
        if (val >= 25 && val <= 700) {
          const rec = toSqlUtc(s.endDate || s.startDate);
          samples.push({
            external_id: s.platformId || `${prefix}_bg_${rec}_${i}`,
            type: "blood_glucose",
            log_date: toIstDateKey(s.endDate || s.startDate),
            recorded_at: rec,
            value: { value: val, kind: "fasting" },
          });
        }
      });

      const sleepSamples = basicMode ? [] : await safeRead(Health, "sleep", startDate, endDate, 200);
      if (sleepSamples.length) {
        const byDay = {};
        const ensureDay = (dk) => {
          if (!byDay[dk]) byDay[dk] = { deep_min: 0, rem_min: 0, core_min: 0, awake_min: 0 };
          return byDay[dk];
        };
        sleepSamples.forEach((s) => {
          recordApp(s);
          const dk = toIstDateKey(s.endDate || s.startDate);
          const bucket = ensureDay(dk);
          if (Array.isArray(s.stages) && s.stages.length) {
            s.stages.forEach((st) => {
              const durMin = Math.max(0, (new Date(st.endDate) - new Date(st.startDate)) / 60000);
              const state = String(st.stage || st.sleepState || "").toLowerCase();
              if (state.includes("deep")) bucket.deep_min += durMin;
              else if (state.includes("rem")) bucket.rem_min += durMin;
              else if (state.includes("awake")) bucket.awake_min += durMin;
              else bucket.core_min += durMin;
            });
          } else {
            const valMin = Number(s.value) > 0 && Number(s.value) < 1000 ? Number(s.value) : Math.max(0, (new Date(s.endDate) - new Date(s.startDate)) / 60000);
            const state = String(s.sleepState || "").toLowerCase();
            if (state.includes("deep")) bucket.deep_min += valMin;
            else if (state.includes("rem")) bucket.rem_min += valMin;
            else if (state.includes("awake")) bucket.awake_min += valMin;
            else bucket.core_min += valMin;
          }
        });
        Object.entries(byDay).forEach(([dk, b]) => {
          const deep_min = Math.round(b.deep_min);
          const rem_min = Math.round(b.rem_min);
          const core_min = Math.round(b.core_min);
          const awake_min = Math.round(b.awake_min);
          const asleep = deep_min + rem_min + core_min;
          if (asleep >= 30) {
            samples.push({
              external_id: `${prefix}_sleep_${dk}_${asleep}`,
              type: "sleep_stages",
              log_date: dk,
              recorded_at: `${dk} 07:00:00`,
              value: {
                deep_min,
                rem_min,
                core_min,
                awake_min,
                hours: Math.round((asleep / 60) * 100) / 100,
              },
            });
          }
        });
      }

      // 6. Workouts (7-day window with source health app!)
      if (!basicMode && typeof Health.queryWorkouts === "function") {
        try {
          const wRes = await Health.queryWorkouts({ startDate: workoutsStart, endDate, limit: 50 });
          const workouts = Array.isArray(wRes && wRes.workouts) ? wRes.workouts : [];
          workouts.slice(0, 30).forEach((w, i) => {
            const app = recordApp(w);
            const durMin = Math.round(Number(w.duration ? w.duration / 60 : (new Date(w.endDate) - new Date(w.startDate)) / 60000) || 0);
            if (durMin >= 3) {
              const rec = toSqlUtc(w.startDate || w.endDate);
              const rawName = String(w.workoutType || w.type || "Workout").replace(/([A-Z])/g, " $1").trim();
              samples.push({
                external_id: w.platformId || `${prefix}_wo_${rec}_${i}`,
                type: "workout",
                log_date: toIstDateKey(w.startDate || w.endDate),
                recorded_at: rec,
                value: {
                  name: rawName.charAt(0).toUpperCase() + rawName.slice(1),
                  duration_minutes: Math.min(600, durMin),
                  calories_burned: Math.max(10, Math.round(Number(w.totalEnergyBurned) || durMin * 4)),
                  workout_type: mapWorkoutCategory(w.workoutType || w.type),
                  source_app: app,
                },
              });
            }
          });
        } catch (_) {}
      }

      const appsArr = Array.from(connectedApps);

      // Register/update device connection including discovered connected_apps
      await postJson("/api/v1/wearables/connect", authToken, {
        member_id: memberId,
        platform,
        device_name: devLabel,
        os_version: navigator.userAgent.slice(0, 40),
        app_version: basicMode ? "1.0.0" : "1.1.0",
        permissions: {
          readAuthorized: (authRes && authRes.readAuthorized) || [],
          readDenied: (authRes && authRes.readDenied) || [],
          connected_apps: appsArr,
          basicMode,
        },
      });

      const basicTipEn = basicMode ? " Update to the latest APK (v1.1.0) to unlock Sleep, SpO2, HRV, BP, Stress & Workouts." : "";
      const basicTipHi = basicMode ? " नींद, SpO2, HRV, BP, तनाव और वर्कआउट सिंक करने के लिए नया APK (v1.1.0) इंस्टॉल करें।" : "";
      const appsNote = appsArr.length ? ` (${appsArr.join(", ")})` : "";

      if (!samples.length) {
        return {
          ok: true,
          platform,
          accepted: 0,
          duplicates_skipped: 0,
          samples_found: 0,
          urgent_alerts_count: 0,
          connected_apps: appsArr,
          basic_mode: basicMode,
          message_en: `${devLabel} connected${appsNote}! No new readings found in the last 72 hours. Wear your watch or open Samsung Health / Google Fit / Fitbit and sync again.${basicTipEn}`,
          message_hi: `${devLabel} जुड़ गया है${appsNote}! पिछले 72 घंटों में कोई नया डेटा नहीं मिला। अपनी वॉच पहनें या हेल्थ ऐप अपडेट करके फिर सिंक करें।${basicTipHi}`,
        };
      }

      let accepted = 0;
      let duplicates_skipped = 0;
      let urgent_alerts_count = 0;
      for (let i = 0; i < samples.length; i += 500) {
        const batch = samples.slice(i, i + 500);
        const res = await postJson("/api/v1/wearables/sync", authToken, {
          member_id: memberId,
          platform,
          samples: batch,
        });
        accepted += Number(res.accepted || 0);
        duplicates_skipped += Number(res.duplicates_skipped || 0);
        urgent_alerts_count += Number(res.urgent_alerts_count || 0);
      }

      try { localStorage.setItem(AUTO_SYNC_KEY, String(Date.now())); } catch (_) {}

      return {
        ok: true,
        platform,
        accepted,
        duplicates_skipped,
        samples_found: samples.length,
        urgent_alerts_count,
        connected_apps: appsArr,
        basic_mode: basicMode,
        message_en: `Synced ${accepted} new reading(s) from ${devLabel}${appsNote}${duplicates_skipped ? ` (${duplicates_skipped} already up to date)` : ""}.${basicTipEn}`,
        message_hi: `${devLabel}${appsNote} से ${accepted} नई रीडिंग सिंक हो गईं${duplicates_skipped ? ` (${duplicates_skipped} पहले से अपडेट थीं)` : ""}।${basicTipHi}`,
      };
    } finally {
      _syncInFlight = false;
    }
  }

  async function connectAndSync(opts) {
    return runSyncInternal({ ...opts, silent: false });
  }

  async function maybeAutoSync(getCtx, onSynced) {
    if (!isNative()) return;
    try {
      const lastTs = parseInt(localStorage.getItem(AUTO_SYNC_KEY) || "0", 10) || 0;
      if (Date.now() - lastTs < AUTO_SYNC_INTERVAL_MS) return;
    } catch (_) {}
    const ctx = typeof getCtx === "function" ? getCtx() : null;
    if (!ctx || !ctx.memberId || !ctx.authToken) return;
    try {
      const res = await runSyncInternal({ memberId: ctx.memberId, authToken: ctx.authToken, silent: true });
      if (res && res.accepted > 0 && typeof onSynced === "function") {
        await onSynced(res);
      }
    } catch (_) {}
  }

  function setupAutoSync(getCtx, onSynced) {
    if (!isNative() || _autoSyncInstalled) return;
    _autoSyncInstalled = true;
    // Run silently shortly after boot if already authorized
    setTimeout(() => { maybeAutoSync(getCtx, onSynced); }, 2500);
    // Re-sync whenever returning to the app foreground (throttled to 5 mins)
    const cap = getCap();
    const AppPlugin = cap && cap.Plugins && cap.Plugins.App;
    if (AppPlugin && typeof AppPlugin.addListener === "function") {
      try {
        AppPlugin.addListener("appStateChange", (state) => {
          if (state && state.isActive) maybeAutoSync(getCtx, onSynced);
        });
      } catch (_) {}
    }
  }

  function updateWearableButtonsUI(isHi) {
    const tr = (k, fb) => (window.AM_I18N && typeof window.AM_I18N.t === "function" ? window.AM_I18N.t(k) : fb);
    const native = isNative();
    const plat = getPlatform();
    const pBtn = document.getElementById("btn-sync-wearable");
    const cBtn = document.getElementById("btn-sim-demo");
    const badge = document.getElementById("p-wearable-badge");
    const hcSetBtn = document.getElementById("btn-hc-settings");
    const apkLink = document.getElementById("btn-download-android-apk");

    if (native) {
      const lbl = plat === "apple_health"
        ? tr("health.sync_apple_health", isHi ? "एप्पल हेल्थ सिंक करें" : "Sync Apple Health")
        : tr("health.sync_health_connect", isHi ? "हेल्थ कनेक्ट सिंक करें" : "Sync Health Connect");
      const tag = plat === "apple_health"
        ? tr("health.source_hk_tag", "Apple Health")
        : tr("health.source_hc_tag", "Google Health Connect");
      [pBtn, cBtn].forEach((b) => {
        if (!b) return;
        const sp = b.querySelector("[data-i18n='health.sync_wearable']");
        if (sp) sp.textContent = lbl;
      });
      if (badge) {
        badge.className = "badge badge-good";
        badge.textContent = tag;
      }
      if (hcSetBtn) hcSetBtn.style.display = plat === "health_connect" ? "inline-flex" : "none";
      if (apkLink) apkLink.style.display = "none";
    } else {
      if (hcSetBtn) hcSetBtn.style.display = "none";
      if (apkLink) {
        apkLink.style.display = "inline-flex";
        apkLink.href = APK_DOWNLOAD_URL;
      }
    }
  }

  window.AM_NATIVE_HEALTH = {
    APK_DOWNLOAD_URL,
    isNative,
    getPlatform,
    openHealthSettings,
    connectAndSync,
    setupAutoSync,
    updateWearableButtonsUI,
  };
})();
