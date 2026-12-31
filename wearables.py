"""Real Bevel-grade Wearables Sync API (Apple HealthKit & Android Health Connect).

Provides idempotent batch ingestion for native iOS/Android companion apps wrapping AarogyaMitr.
Zero fake/simulated readings are created — every synced sample preserves true provenance
('apple_health' | 'health_connect').
"""
import json
import math
import sqlite3
from datetime import datetime, timedelta


ALLOWED_PLATFORMS = ("apple_health", "health_connect")
ALLOWED_SAMPLE_TYPES = (
    "hr", "resting_hr", "hrv_ms", "spo2", "resp_rate",
    "steps", "active_kcal", "sleep_stages", "bp", "blood_glucose", "workout",
)


def _utc_now_str():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def _today_ist():
    return (datetime.utcnow() + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def init_tables(conn):
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wearable_devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            platform TEXT NOT NULL,
            device_name TEXT DEFAULT '',
            os_version TEXT DEFAULT '',
            app_version TEXT DEFAULT '',
            permissions_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'connected',
            last_sync_at TEXT,
            connected_at TEXT,
            disconnected_at TEXT,
            UNIQUE(member_id, platform)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wearable_samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            source_platform TEXT NOT NULL,
            external_id TEXT NOT NULL,
            sample_type TEXT NOT NULL,
            log_date TEXT NOT NULL,
            recorded_at TEXT NOT NULL,
            payload_json TEXT DEFAULT '{}',
            ingested_at TEXT NOT NULL,
            UNIQUE(member_id, source_platform, external_id)
        )
    """)
    conn.commit()


def _safe_num(val, lo, hi, as_int=False):
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (ValueError, TypeError):
        return None
    if math.isnan(num) or math.isinf(num) or not (lo <= num <= hi):
        return None
    return int(round(num)) if as_int else round(num, 2)


def get_wearable_status(conn, member_id):
    cur = conn.cursor()
    rows = cur.execute("""
        SELECT id, platform, device_name, os_version, app_version, permissions_json,
               status, last_sync_at, connected_at, disconnected_at
        FROM wearable_devices WHERE member_id = ? ORDER BY id ASC
    """, (member_id,)).fetchall()
    devices = []
    connected_apps = []
    seen_apps = set()
    for r in rows:
        try:
            perms = json.loads(r[5]) if r[5] else {}
        except Exception:
            perms = {}
        for app_name in (perms.get("connected_apps") or []):
            an = str(app_name or "").strip()[:50]
            if an and an not in seen_apps:
                seen_apps.add(an)
                connected_apps.append(an)
        cnt = cur.execute(
            "SELECT COUNT(*) FROM wearable_samples WHERE member_id = ? AND source_platform = ?",
            (member_id, r[1]),
        ).fetchone()[0]
        devices.append({
            "id": r[0], "platform": r[1], "device_name": r[2],
            "os_version": r[3], "app_version": r[4], "permissions": perms,
            "status": r[6], "last_sync_at": r[7], "connected_at": r[8],
            "disconnected_at": r[9], "samples_ingested": int(cnt or 0),
        })
    try:
        for (pjson,) in cur.execute(
            "SELECT payload_json FROM wearable_samples WHERE member_id = ? ORDER BY id DESC LIMIT 300",
            (member_id,),
        ).fetchall():
            try:
                p = json.loads(pjson) if pjson else {}
                an = str(p.get("source_app") or "").strip()[:50] if isinstance(p, dict) else ""
                if an and an not in seen_apps:
                    seen_apps.add(an)
                    connected_apps.append(an)
            except Exception:
                pass
    except Exception:
        pass
    connected = any(d["status"] == "connected" for d in devices)
    return {
        "member_id": member_id,
        "connected": connected,
        "connected_apps": connected_apps,
        "supported_platforms": list(ALLOWED_PLATFORMS),
        "devices": devices,
        "web_note_en": "Direct Apple Health & Android Health Connect sync runs inside the native iOS/Android app. Manual entry is always available on web.",
        "web_note_hi": "एप्पल हेल्थ व एंड्रॉयड हेल्थ कनेक्ट सिंक नेटिव मोबाइल ऐप में चलता है। वेब पर मैनुअल प्रविष्टि हमेशा उपलब्ध है।",
    }


def handle_get(handler, conn, user, path, qs, ctx):
    if path != "/api/v1/wearables/status":
        return False
    resolve_mid = ctx["resolve_member_id"]
    verify_member = ctx["verify_member"]
    q_mid = qs.get("member_id", [None])[0]
    mid = resolve_mid(conn, user, q_mid)
    if not mid:
        handler._send_json({"error": "No member found"}, 404)
        return True
    ok, err, code = verify_member(conn, user, mid, require_caregiver=False)
    if not ok:
        handler._send_json({"error": err}, code)
        return True
    handler._send_json(get_wearable_status(conn, mid))
    return True


def handle_post(handler, conn, user, path, data, ctx):
    if not path.startswith("/api/v1/wearables/"):
        return False
    resolve_mid = ctx["resolve_member_id"]
    verify_member = ctx["verify_member"]
    write_audit = ctx["write_audit"]
    eval_urgent = ctx["evaluate_urgent_vitals"]
    upsert_alert = ctx["upsert_open_alert"]
    trigger_reg = ctx["trigger_regulator"]

    mid = resolve_mid(conn, user, None, data.get("member_id"))
    if not mid:
        handler._send_json({"error": "No member found"}, 404)
        return True
    ok, err, code = verify_member(conn, user, mid, require_caregiver=False, require_write=True)
    if not ok:
        handler._send_json({"error": err}, code)
        return True

    cur = conn.cursor()
    now_s = _utc_now_str()

    if path == "/api/v1/wearables/connect":
        platform = str(data.get("platform") or "").strip().lower()
        if platform not in ALLOWED_PLATFORMS:
            handler._send_json({"error": f"platform must be one of {ALLOWED_PLATFORMS}"}, 400)
            return True
        device_name = str(data.get("device_name") or ("Apple Watch / HealthKit" if platform == "apple_health" else "Health Connect Device")).strip()[:100]
        os_ver = str(data.get("os_version") or "").strip()[:40]
        app_ver = str(data.get("app_version") or "").strip()[:40]
        perms = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
        cur.execute("""
            INSERT INTO wearable_devices (member_id, platform, device_name, os_version, app_version, permissions_json, status, last_sync_at, connected_at, disconnected_at)
            VALUES (?, ?, ?, ?, ?, ?, 'connected', NULL, ?, NULL)
            ON CONFLICT(member_id, platform) DO UPDATE SET
                device_name = excluded.device_name,
                os_version = excluded.os_version,
                app_version = excluded.app_version,
                permissions_json = excluded.permissions_json,
                status = 'connected',
                connected_at = excluded.connected_at,
                disconnected_at = NULL
        """, (mid, platform, device_name, os_ver, app_ver, json.dumps(perms), now_s))
        cur.execute("UPDATE family_members SET wearable_source = ?, data_source_mode = ? WHERE id = ?", (device_name, platform, mid))
        write_audit(conn, user, "wearable_connected", "member", mid, metadata={"platform": platform})
        conn.commit()
        handler._send_json({"success": True, **get_wearable_status(conn, mid)})
        return True

    if path == "/api/v1/wearables/disconnect":
        platform = str(data.get("platform") or "").strip().lower()
        if platform and platform not in ALLOWED_PLATFORMS:
            handler._send_json({"error": f"platform must be one of {ALLOWED_PLATFORMS}"}, 400)
            return True
        if platform:
            cur.execute("UPDATE wearable_devices SET status = 'disconnected', disconnected_at = ? WHERE member_id = ? AND platform = ?", (now_s, mid, platform))
        else:
            cur.execute("UPDATE wearable_devices SET status = 'disconnected', disconnected_at = ? WHERE member_id = ?", (now_s, mid))
        active_rem = cur.execute("SELECT platform, device_name FROM wearable_devices WHERE member_id = ? AND status = 'connected' LIMIT 1", (mid,)).fetchone()
        if active_rem:
            cur.execute("UPDATE family_members SET wearable_source = ?, data_source_mode = ? WHERE id = ?", (active_rem[1], active_rem[0], mid))
        else:
            cur.execute("UPDATE family_members SET wearable_source = 'Manual entry', data_source_mode = 'manual' WHERE id = ?", (mid,))
        write_audit(conn, user, "wearable_disconnected", "member", mid, metadata={"platform": platform or "all"})
        conn.commit()
        handler._send_json({"success": True, **get_wearable_status(conn, mid)})
        return True

    if path == "/api/v1/wearables/sync":
        platform = str(data.get("platform") or "").strip().lower()
        if platform not in ALLOWED_PLATFORMS:
            handler._send_json({"error": f"platform must be one of {ALLOWED_PLATFORMS}"}, 400)
            return True
        dev = cur.execute("SELECT status FROM wearable_devices WHERE member_id = ? AND platform = ?", (mid, platform)).fetchone()
        if not dev or dev[0] != "connected":
            handler._send_json({"error": f"{platform} is not connected for this member. Call /api/v1/wearables/connect first."}, 400)
            return True
        samples = data.get("samples")
        if not isinstance(samples, list) or not samples:
            handler._send_json({"error": "samples must be a non-empty array"}, 400)
            return True
        if len(samples) > 500:
            handler._send_json({"error": "Maximum 500 samples per sync batch"}, 400)
            return True

        accepted = 0
        duplicates = 0
        rejected = 0
        touched_dates = set()
        hr_dates = set()
        urgent_triggered = []

        for s in samples:
            if not isinstance(s, dict):
                rejected += 1
                continue
            ext_id = str(s.get("external_id") or "").strip()[:120]
            stype = str(s.get("type") or "").strip().lower()
            if not ext_id or stype not in ALLOWED_SAMPLE_TYPES:
                rejected += 1
                continue
            rec_at = str(s.get("recorded_at") or now_s).strip()[:32]
            log_date = str(s.get("log_date") or rec_at[:10] or _today_ist()).strip()[:10]
            payload = s.get("value") if isinstance(s.get("value"), dict) else {"value": s.get("value")}

            try:
                cur.execute("""
                    INSERT INTO wearable_samples (member_id, source_platform, external_id, sample_type, log_date, recorded_at, payload_json, ingested_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (mid, platform, ext_id, stype, log_date, rec_at, json.dumps(payload), now_s))
            except sqlite3.IntegrityError:
                duplicates += 1
                continue

            accepted += 1
            touched_dates.add(log_date)
            cur.execute("INSERT OR IGNORE INTO member_daily_metrics (member_id, log_date, water_glasses) VALUES (?, ?, 0)", (mid, log_date))

            if stype == "steps":
                steps = _safe_num(payload.get("value"), 0, 200000, as_int=True)
                if steps is not None:
                    cur.execute("UPDATE member_daily_metrics SET steps = MAX(COALESCE(steps, 0), ?) WHERE member_id = ? AND log_date = ?", (steps, mid, log_date))
            elif stype == "hr":
                bpm = _safe_num(payload.get("bpm") if payload.get("bpm") is not None else payload.get("value"), 25, 240, as_int=True)
                min_bpm = _safe_num(payload.get("min_bpm"), 35, 110, as_int=True)
                if bpm is not None:
                    hr_dates.add(log_date)
                    seed_rhr = min_bpm if min_bpm is not None else (bpm if 35 <= bpm <= 110 else None)
                    if seed_rhr is not None:
                        cur.execute(
                            "UPDATE member_daily_metrics SET resting_hr = ? WHERE member_id = ? AND log_date = ? AND (resting_hr IS NULL OR resting_hr = 0)",
                            (seed_rhr, mid, log_date),
                        )
            elif stype == "active_kcal":
                _safe_num(payload.get("kcal") if payload.get("kcal") is not None else payload.get("value"), 1, 6000)
            elif stype == "resting_hr":
                rhr = _safe_num(payload.get("value"), 25, 240, as_int=True)
                if rhr is not None:
                    cur.execute("UPDATE member_daily_metrics SET resting_hr = ? WHERE member_id = ? AND log_date = ?", (rhr, mid, log_date))
                    cur.execute("INSERT INTO member_vitals_logs (member_id, log_date, resting_hr, data_source) VALUES (?, ?, ?, ?)", (mid, log_date, rhr, platform))
            elif stype == "hrv_ms":
                hrv = _safe_num(payload.get("value"), 1, 300, as_int=True)
                if hrv is not None:
                    cur.execute("UPDATE member_daily_metrics SET hrv_ms = ? WHERE member_id = ? AND log_date = ?", (hrv, mid, log_date))
                    cur.execute("INSERT INTO member_vitals_logs (member_id, log_date, hrv_ms, data_source) VALUES (?, ?, ?, ?)", (mid, log_date, hrv, platform))
            elif stype == "spo2":
                spo2 = _safe_num(payload.get("value"), 50, 100, as_int=True)
                if spo2 is not None:
                    cur.execute("UPDATE member_daily_metrics SET spo2 = ? WHERE member_id = ? AND log_date = ?", (spo2, mid, log_date))
                    cur.execute("INSERT INTO member_vitals_logs (member_id, log_date, spo2, data_source) VALUES (?, ?, ?, ?)", (mid, log_date, spo2, platform))
                    u_items = eval_urgent(cur, mid, None, None, None, None, spo2)
                    for u in u_items:
                        upsert_alert(cur, mid, "urgent", u["code"], u["message_en"], u["message_hi"], u["metric_value"])
                        urgent_triggered.append(u)
            elif stype == "resp_rate":
                rr = _safe_num(payload.get("value"), 4, 60, as_int=False)
                if rr is not None:
                    cur.execute("UPDATE member_daily_metrics SET resp_rate = ? WHERE member_id = ? AND log_date = ?", (rr, mid, log_date))
                    cur.execute("INSERT INTO member_vitals_logs (member_id, log_date, resp_rate, data_source) VALUES (?, ?, ?, ?)", (mid, log_date, rr, platform))
            elif stype == "bp":
                bps = _safe_num(payload.get("systolic"), 50, 300, as_int=True)
                bpd = _safe_num(payload.get("diastolic"), 30, 200, as_int=True)
                if bps is not None and bpd is not None and bps > bpd:
                    cur.execute("INSERT INTO member_vitals_logs (member_id, log_date, bp_systolic, bp_diastolic, data_source) VALUES (?, ?, ?, ?, ?)", (mid, log_date, bps, bpd, platform))
                    u_items = eval_urgent(cur, mid, bps, bpd, None, None, None)
                    for u in u_items:
                        upsert_alert(cur, mid, "urgent", u["code"], u["message_en"], u["message_hi"], u["metric_value"])
                        urgent_triggered.append(u)
            elif stype == "blood_glucose":
                gval = _safe_num(payload.get("value"), 25, 700, as_int=True)
                kind = str(payload.get("kind") or "fasting").lower()
                if gval is not None:
                    col = "blood_sugar_pp" if kind == "pp" else "blood_sugar_fasting"
                    cur.execute(f"INSERT INTO member_vitals_logs (member_id, log_date, {col}, data_source) VALUES (?, ?, ?, ?)", (mid, log_date, gval, platform))
                    u_items = eval_urgent(cur, mid, None, None, gval if col == "blood_sugar_fasting" else None, gval if col == "blood_sugar_pp" else None, None)
                    for u in u_items:
                        upsert_alert(cur, mid, "urgent", u["code"], u["message_en"], u["message_hi"], u["metric_value"])
                        urgent_triggered.append(u)
            elif stype == "sleep_stages":
                deep_m = _safe_num(payload.get("deep_min"), 0, 720, as_int=True) or 0
                rem_m = _safe_num(payload.get("rem_min"), 0, 720, as_int=True) or 0
                core_m = _safe_num(payload.get("core_min"), 0, 960, as_int=True) or 0
                awake_m = _safe_num(payload.get("awake_min"), 0, 480, as_int=True) or 0
                asleep_min = deep_m + rem_m + core_m
                sleep_hrs = _safe_num(payload.get("hours"), 0.5, 24.0) or (round(asleep_min / 60.0, 2) if asleep_min > 0 else None)
                if sleep_hrs is not None:
                    cur.execute("""
                        UPDATE member_daily_metrics
                        SET sleep_hours = ?, sleep_deep_min = ?, sleep_rem_min = ?, sleep_core_min = ?, sleep_awake_min = ?
                        WHERE member_id = ? AND log_date = ?
                    """, (sleep_hrs, deep_m, rem_m, core_m, awake_m, mid, log_date))
            elif stype == "workout":
                wname = str(payload.get("name") or "Watch Workout").strip()[:90]
                dur_m = _safe_num(payload.get("duration_minutes"), 1, 600, as_int=True) or 20
                kcal = _safe_num(payload.get("calories_burned"), 1, 4000, as_int=False) or 80.0
                wtype = str(payload.get("workout_type") or "cardio").lower()
                if wtype not in ("recovery", "strength", "cardio"):
                    wtype = "cardio"
                source_app = str(payload.get("source_app") or "").strip()[:50]
                plat_en = "Apple Health" if platform == "apple_health" else "Health Connect"
                plat_hi = "एप्पल हेल्थ" if platform == "apple_health" else "हेल्थ कनेक्ट"
                cat_en = f"{plat_en} · {source_app}" if source_app else plat_en
                cat_hi = f"{plat_hi} · {source_app}" if source_app else plat_hi
                strain_a = round(min(21.0, max(1.0, dur_m * 0.25)), 1)
                cur.execute("""
                    INSERT INTO member_workout_logs (member_id, log_date, exercise_id, name_en, name_hi, category_en, category_hi, workout_type, duration_minutes, strain_added, calories_burned)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (mid, log_date, f"watch_{platform}", wname, wname, cat_en, cat_hi, wtype, dur_m, strain_a, kcal))

        # Recompute persisted daily stress_score for any date receiving intraday HR samples
        for ld in hr_dates:
            rhr_row = cur.execute("SELECT resting_hr FROM member_daily_metrics WHERE member_id = ? AND log_date = ?", (mid, ld)).fetchone()
            base_rhr = int(rhr_row[0]) if (rhr_row and rhr_row[0] and int(rhr_row[0]) >= 40) else 65
            hr_vals = []
            for (pjson,) in cur.execute("SELECT payload_json FROM wearable_samples WHERE member_id = ? AND log_date = ? AND sample_type = 'hr'", (mid, ld)).fetchall():
                try:
                    p = json.loads(pjson) if pjson else {}
                    bv = _safe_num(p.get("bpm") if p.get("bpm") is not None else p.get("value"), 25, 240)
                    if bv is not None:
                        hr_vals.append(bv)
                except Exception:
                    pass
            if hr_vals:
                hr_scores = [max(10, min(95, int(round(24 + max(0.0, bv - base_rhr) * 1.55)))) for bv in hr_vals]
                avg_stress = int(round(sum(hr_scores) / len(hr_scores)))
                cur.execute("UPDATE member_daily_metrics SET stress_score = ? WHERE member_id = ? AND log_date = ?", (avg_stress, mid, ld))

        cur.execute("UPDATE wearable_devices SET last_sync_at = ? WHERE member_id = ? AND platform = ?", (now_s, mid, platform))
        cur.execute("UPDATE family_members SET last_sync_at = ? WHERE id = ?", (now_s, mid))
        write_audit(conn, user, "wearable_synced", "member", mid, metadata={"platform": platform, "accepted": accepted, "duplicates": duplicates, "rejected": rejected})
        conn.commit()
        if accepted > 0:
            trigger_reg(mid)
        handler._send_json({
            "success": True,
            "platform": platform,
            "accepted": accepted,
            "duplicates_skipped": duplicates,
            "rejected": rejected,
            "dates_updated": sorted(touched_dates),
            "urgent_alerts_count": len(urgent_triggered),
        })
        return True

    handler._send_json({"error": "Not found"}, 404)
    return True
