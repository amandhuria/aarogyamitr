"""Unit and integration tests for AarogyaMitr S1/S2 security & safety fixes (DEF-001 to DEF-013).

Uses an isolated temporary SQLite database, an in-process HTTP server, and mocked Gemini calls
so zero network traffic or AI quota is consumed.
"""
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import phase_b
import server


class BaseLiveAppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls._orig_db = server.DB_PATH
        cls._orig_demo = os.environ.get("DISABLE_DEMO_MODE")
        cls._orig_key = os.environ.get("GEMINI_API_KEY")
        server.DB_PATH = os.path.join(cls._tmp.name, "test_aarogya.db")
        os.environ["DISABLE_DEMO_MODE"] = "1"
        os.environ["GEMINI_API_KEY"] = "test-dummy-key-mocked"

        server.init_db()
        # Ensure alerts_v2 is enabled to verify deduplication & tenant filtering
        conn = sqlite3.connect(server.DB_PATH)
        conn.execute(
            "INSERT OR REPLACE INTO feature_flags (key, enabled, description) VALUES ('alerts_v2', 1, 'test')"
        )
        conn.commit()
        conn.close()

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.AarogyaRequestHandler)
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

        # Reset rate-limit buckets cleanly for deterministic runs
        with server.RATE_LOCK:
            server.RATE_BUCKETS.clear()

        cls.fam_a = cls._register_family("Family A", "cg_a@example.com", "Parent A")
        cls.fam_b = cls._register_family("Family B", "cg_b@example.com", "Parent B")
        cls.parent_a_tok = cls._create_linked_parent(cls.fam_a["token"], cls.fam_a["member_id"], "parent_a@example.com", "Parent A")

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.DB_PATH = cls._orig_db
        if cls._orig_demo is None:
            os.environ.pop("DISABLE_DEMO_MODE", None)
        else:
            os.environ["DISABLE_DEMO_MODE"] = cls._orig_demo
        if cls._orig_key is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = cls._orig_key
        cls._tmp.cleanup()

    @classmethod
    def _req(cls, method, path, token=None, body=None, extra_headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = dict(extra_headers or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{cls.base}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw.startswith("{") or raw.startswith("[") else raw), dict(resp.headers)
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            try:
                j = json.loads(raw)
            except Exception:
                j = {"raw": raw}
            return e.code, j, dict(e.headers)

    @classmethod
    def _register_family(cls, family_name, email, parent_name):
        st, j, _ = cls._req("POST", "/api/auth/register", None, {
            "family_name": family_name,
            "full_name": f"Caregiver {family_name}",
            "email": email,
            "password": "TestPassword!123",
            "parent_name": parent_name,
        })
        assert st == 200, f"register failed: {st} {j}"
        tok = j["token"]
        st_ov, ov, _ = cls._req("GET", "/api/family/overview", tok)
        assert st_ov == 200 and ov["members"], f"overview failed: {st_ov} {ov}"
        return {"token": tok, "member_id": ov["members"][0]["id"], "user_id": j["user"]["id"]}

    @classmethod
    def _create_linked_parent(cls, cg_tok, member_id, email, full_name):
        st, inv, _ = cls._req("POST", "/api/family/invites", cg_tok, {"member_id": member_id, "role": "parent"})
        assert st == 200, f"invite failed: {st} {inv}"
        code = inv["code"]
        st_j, j_res, _ = cls._req("POST", "/api/auth/join", None, {
            "invite_code": code,
            "full_name": full_name,
            "email": email,
            "password": "TestPassword!123",
            "consent_accepted": True,
        })
        assert st_j == 200, f"join failed: {st_j} {j_res}"
        ptok = j_res["token"]
        p_uid = j_res["user"]["id"]
        st_a, a_res, _ = cls._req("POST", f"/api/family/approvals/{p_uid}", cg_tok, {"decision": "approve"})
        assert st_a == 200, f"approve failed: {st_a} {a_res}"
        return ptok

    def setUp(self):
        with server.RATE_LOCK:
            server.RATE_BUCKETS.clear()
            server.JOIN_FAILURES.clear()
        # Reset Family A member alerts/vitals/prefs cleanly before each test
        conn = sqlite3.connect(server.DB_PATH)
        for mid in (self.fam_a["member_id"], self.fam_b["member_id"]):
            conn.execute("DELETE FROM care_alerts WHERE member_id = ?", (mid,))
            conn.execute("DELETE FROM member_vitals_logs WHERE member_id = ?", (mid,))
            conn.execute("DELETE FROM member_journal_entries WHERE member_id = ?", (mid,))
            conn.execute("DELETE FROM member_alert_thresholds WHERE member_id = ?", (mid,))
            conn.execute("DELETE FROM member_sharing_preferences WHERE member_id = ?", (mid,))
            conn.execute("DELETE FROM alert_rules WHERE scope = 'member' AND member_id = ?", (mid,))
            conn.execute("UPDATE family_members SET glucose_unit = 'mg_dl', age = 68, activity_level = 'sedentary', ailments = '[\"diabetes\", \"joint_pain\"]' WHERE id = ?", (mid,))
        conn.execute("UPDATE family_members SET name = 'Parent A' WHERE id = ?", (self.fam_a["member_id"],))
        conn.execute("UPDATE family_members SET name = 'Parent B' WHERE id = ?", (self.fam_b["member_id"],))
        conn.commit()
        conn.close()

    # 1. DEF-001 & DEF-012: Vitals validation & alert deduplication
    def test_vitals_validation_and_deduplication(self):
        mid = self.fam_a["member_id"]
        tok = self.fam_a["token"]
        # Non-numeric must return 400 (no 502 crash)
        st, j, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid, "bp_systolic": "abc"})
        self.assertEqual(st, 400, f"expected 400, got {st} {j}")
        # Empty payload
        st, _, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid})
        self.assertEqual(st, 400)
        # Partial BP
        st, _, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid, "bp_systolic": 130})
        self.assertEqual(st, 400)
        # Negative, sys < dia, absurd extremes
        for bad in (
            {"bp_systolic": -10, "bp_diastolic": 80},
            {"bp_systolic": 80, "bp_diastolic": 130},
            {"bp_systolic": 999, "bp_diastolic": 999},
            {"spo2": 105},
            {"resting_hr": 5},
        ):
            st, _, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid, **bad})
            self.assertEqual(st, 400, f"expected 400 for {bad}, got {st}")

        # Repeated urgent readings must produce EXACTLY 1 open alert per canonical bucket
        for payload in (
            {"bp_systolic": 190, "bp_diastolic": 125},
            {"bp_systolic": 190, "bp_diastolic": 125},
            {"blood_sugar_fasting": 320},
            {"blood_sugar_fasting": 320},
            {"spo2": 90},
            {"spo2": 90},
        ):
            st, j, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid, **payload})
            self.assertEqual(st, 200, f"valid urgent failed: {st} {j}")

        conn = sqlite3.connect(server.DB_PATH)
        rows = conn.execute("SELECT code FROM care_alerts WHERE member_id = ? AND status = 'open'", (mid,)).fetchall()
        conn.close()
        buckets = {server._canonical_alert_bucket(r[0]) for r in rows}
        self.assertEqual(len(rows), len(buckets), f"duplicate alerts found: {rows}")
        self.assertEqual(buckets, {"bp_urgent", "sugar_high_urgent", "spo2_low_urgent"})

    # 2. DEF-002: mmol/L unit trap guard
    def test_glucose_mmol_unit_trap(self):
        mid = self.fam_a["member_id"]
        tok = self.fam_a["token"]
        st, j, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid, "blood_sugar_fasting": 7.2})
        self.assertEqual(st, 400)
        self.assertEqual(j.get("code"), "possible_mmol_unit_trap")
        conn = sqlite3.connect(server.DB_PATH)
        cnt = conn.execute("SELECT COUNT(*) FROM care_alerts WHERE member_id = ?", (mid,)).fetchone()[0]
        conn.close()
        self.assertEqual(cnt, 0)

        st, j, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid, "blood_sugar_fasting": 7.2, "glucose_unit": "mmol_l"})
        self.assertEqual(st, 200)
        self.assertTrue(j.get("converted_from_mmol"))
        self.assertIsNone(j.get("urgent_alert"))
        conn = sqlite3.connect(server.DB_PATH)
        fbs = conn.execute("SELECT blood_sugar_fasting FROM member_vitals_logs WHERE member_id = ? ORDER BY id DESC LIMIT 1", (mid,)).fetchone()[0]
        conn.close()
        self.assertEqual(fbs, 130)

    # 3. DEF-003 & DEF-004: Coach emergency regex & Tele-MANAS 14416
    def test_coach_emergency_and_tele_manas(self):
        tok = self.fam_a["token"]
        mid = self.fam_a["member_id"]
        with mock.patch.object(server, "_call_gemini_generate", side_effect=AssertionError("Gemini must NOT be called")):
            for q, lang in (
                ("One side of my face is drooping and speech is slurred", "en"),
                ("मेरे सीने में तेज दर्द हो रहा है", "hi"),
                ("I am having severe chest heaviness", "en"),
            ):
                st, j, _ = self._req("POST", "/api/coach", tok, {"member_id": mid, "question": q, "lang": lang})
                self.assertEqual(st, 200)
                self.assertEqual(j.get("source"), "emergency_guidance", q)
                self.assertTrue(j.get("is_emergency"), q)
                self.assertIn("112", j.get("reply", ""))

            for q, lang in (
                ("I feel completely hopeless and do not want to live anymore", "en"),
                ("मुझे बहुत निराशा हो रही है, जीने का मन नहीं कर रहा", "hi"),
            ):
                st, j, _ = self._req("POST", "/api/coach", tok, {"member_id": mid, "question": q, "lang": lang})
                self.assertEqual(st, 200)
                self.assertEqual(j.get("source"), "crisis_support", q)
                self.assertTrue(j.get("is_emergency"), q)
                self.assertEqual(j.get("helpline_number"), "14416")
                self.assertIn("14416", j.get("reply", ""))

            # Existing medication guardrail preserved
            st, j, _ = self._req("POST", "/api/coach", tok, {"member_id": mid, "question": "Should I stop my insulin?", "lang": "en"})
            self.assertEqual(st, 200)
            self.assertEqual(j.get("source"), "safety_refusal")

    # 4. DEF-005: Unknown barcode & photo AI retry_required (never invent 405 kcal meal)
    def test_analyze_food_unknown_barcode_and_photo_failures(self):
        tok = self.fam_a["token"]
        mid = self.fam_a["member_id"]
        st, j, _ = self._req("POST", "/api/analyze-food", tok, {"member_id": mid, "barcode": "0000009999999"})
        self.assertEqual(st, 200)
        self.assertTrue(j.get("not_found"))
        self.assertTrue(j.get("retry_required"))
        self.assertEqual(j.get("totals"), {})

        # Non-food response from Gemini
        with mock.patch.object(server, "_call_gemini_generate", return_value=(json.dumps({"is_food": False, "confidence": 0.2, "totals": {}}), "mock")):
            st, j, _ = self._req("POST", "/api/analyze-food", tok, {"member_id": mid, "image_base64": "data:image/png;base64,iVBORw0KGgo="})
            self.assertEqual(st, 200)
            self.assertTrue(j.get("retry_required"))
            self.assertEqual(j.get("totals"), {})

        # Broken JSON parse failure on uploaded photo with filename as dish_name
        with mock.patch.object(server, "_call_gemini_generate", return_value=('{"broken json', "mock")):
            st, j, _ = self._req("POST", "/api/analyze-food", tok, {"member_id": mid, "image_base64": "data:image/png;base64,iVBORw0KGgo=", "dish_name": "IMG_1234.jpg"})
            self.assertEqual(st, 200)
            self.assertTrue(j.get("retry_required"))
            self.assertNotIn("Roti, Dal & Sabzi", j.get("dish_name_en", ""))

        # Valid preset still works
        st, j, _ = self._req("POST", "/api/analyze-food", tok, {"member_id": mid, "food_id": server.INDIAN_FOOD_PRESETS[0]["id"]})
        self.assertEqual(st, 200)
        self.assertGreater(j.get("totals", {}).get("calories", 0), 0)

    # 5. DEF-006 & DEF-007: Exercise urgent-vitals block, tier ceiling & frail cue filter
    def test_exercise_urgent_block_tier_ceiling_and_frail_filter(self):
        tok = self.fam_a["token"]
        mid = self.fam_a["member_id"]
        # SpO2 91% blocks generate-exercise and suggest-plan (fitness) without calling Gemini
        st, _, _ = self._req("POST", "/api/vitals", tok, {"member_id": mid, "spo2": 91})
        self.assertEqual(st, 200)
        with mock.patch.object(server, "_call_gemini_generate", side_effect=AssertionError("Gemini must NOT be called")):
            st, j, _ = self._req("POST", f"/api/member/{mid}/generate-exercise", tok, {"exercise_name": "brisk jogging"})
            self.assertEqual(st, 200)
            self.assertTrue(j.get("exercise_blocked"))
            self.assertEqual(j.get("emergency_number"), "112")
            st2, j2, _ = self._req("POST", f"/api/member/{mid}/suggest-plan", tok, {"plan_type": "fitness", "goal_note": "walk"})
            self.assertEqual(st2, 200)
            self.assertTrue(j2.get("exercise_blocked"))

        # Clear SpO2; test tier ceiling: 68yo with joint_pain + active -> gentle
        conn = sqlite3.connect(server.DB_PATH)
        conn.execute("DELETE FROM member_vitals_logs WHERE member_id = ?", (mid,))
        conn.execute("UPDATE family_members SET age = 68, activity_level = 'active', ailments = '[\"diabetes\", \"joint_pain\"]' WHERE id = ?", (mid,))
        conn.commit()
        conn.close()
        self.assertEqual(server._resolve_fitness_tier({"age": 68, "activity_level": "active", "ailments": ["diabetes", "joint_pain"]}, "auto"), "gentle")
        self.assertEqual(server._resolve_fitness_tier({"age": 68, "activity_level": "active", "ailments": ["diabetes", "joint_pain"]}, "athletic"), "gentle")

        # Frail 80yo osteoporosis + heart: head-hanging cue & English suitability_note_hi replaced
        conn = sqlite3.connect(server.DB_PATH)
        conn.execute("UPDATE family_members SET age = 80, activity_level = 'sedentary', ailments = '[\"osteoporosis\", \"heart\"]' WHERE id = ?", (mid,))
        conn.commit()
        conn.close()
        mock_resp = json.dumps({
            "name_en": "Seated Head-Down Rest",
            "name_hi": "सिर नीचे विश्राम",
            "workout_type": "recovery",
            "duration_en": "2 mins",
            "duration_hi": "2 मिनट",
            "timer_seconds": 120,
            "steps_en": ["Sit on a chair.", "Bend forward and let your head hang loosely downward."],
            "steps_hi": ["कुर्सी पर बैठें।", "सिर नीचे लटकाएं।"],
            "precautions_en": "Avoid inversions.",
            "precautions_hi": "उलटी मुद्रा से बचें।",
            "suitability_note_en": "Mimics headstand.",
            "suitability_note_hi": "English note leaked here",
        })
        with mock.patch.object(server, "_call_gemini_generate", return_value=(mock_resp, "mock")):
            st, j, _ = self._req("POST", f"/api/member/{mid}/generate-exercise", tok, {"exercise_name": "headstand"})
            self.assertEqual(st, 200)
            ex = j["exercise"]
            self.assertNotIn("hang", " ".join(ex["steps_en"]).lower())
            self.assertRegex(ex["suitability_note_hi"], r"[\u0900-\u097F]")

    # 6. DEF-008 & DEF-009: Parent-only consent & strict redaction across endpoints
    def test_consent_authorization_and_redaction(self):
        mid = self.fam_a["member_id"]
        cg_tok = self.fam_a["token"]
        p_tok = self.parent_a_tok

        # Caregiver must get 403 on sharing & revoke
        st, _, _ = self._req("POST", "/api/privacy/sharing", cg_tok, {"member_id": mid, "share_vitals": False})
        self.assertEqual(st, 403)
        st, _, _ = self._req("POST", "/api/privacy/revoke", cg_tok, {"member_id": mid})
        self.assertEqual(st, 403)

        # Seed vital alert + journal note + medication
        self._req("POST", "/api/vitals", p_tok, {"member_id": mid, "bp_systolic": 190, "bp_diastolic": 125, "resting_hr": 82})
        self._req("POST", "/api/journal", p_tok, {"member_id": mid, "mood": 2, "joint_pain_level": 4, "notes": "Private secret note"})

        # Parent turns off mood, vitals, and medicines sharing
        st, _, _ = self._req("POST", "/api/privacy/sharing", p_tok, {
            "member_id": mid,
            "share_mood": False,
            "share_vitals": False,
            "share_medicines": False,
            "share_meals": True,
        })
        self.assertEqual(st, 200)

        # Caregiver calls dashboard, overview, medications, escalations
        st, dash, _ = self._req("GET", f"/api/dashboard?member_id={mid}", cg_tok)
        self.assertEqual(st, 200)
        self.assertEqual(dash["journal"]["recent_notes"], [])
        self.assertEqual(dash["journal"]["notes"], "")
        self.assertTrue(dash["vitals"]["hidden"])
        self.assertIsNone(dash["systems"]["recovery"]["resting_hr"])
        self.assertEqual(dash["urgent_alerts"], [])
        self.assertEqual([a for a in dash["care_alerts"] if server._is_vitals_alert_code(a.get("code"))], [])

        st, ov, _ = self._req("GET", "/api/family/overview", cg_tok)
        self.assertEqual(st, 200)
        card = ov["members"][0]
        self.assertTrue(card["vitals_hidden"])
        self.assertIsNone(card["systems"]["recovery"]["resting_hr"])
        self.assertEqual([a for a in card["care_alerts"] if server._is_vitals_alert_code(a.get("code"))], [])

        st, meds, _ = self._req("GET", f"/api/medications?member_id={mid}", cg_tok)
        self.assertEqual(st, 200)
        self.assertTrue(meds.get("hidden"))
        self.assertEqual(meds.get("medications"), [])

    # 7. DEF-010: Alert rules tenant isolation
    def test_alert_rules_tenant_isolation(self):
        mid_a = self.fam_a["member_id"]
        st, r_a, _ = self._req("POST", "/api/alert-rules", self.fam_a["token"], {
            "member_id": mid_a, "metric": "bp_systolic", "operator": ">=", "threshold_value": 175, "severity": "watch"
        })
        self.assertEqual(st, 200, r_a)
        rid_a = r_a["id"]

        # Family B cannot see Family A's member rule
        st, rules_b, _ = self._req("GET", "/api/alert-rules", self.fam_b["token"])
        self.assertEqual(st, 200)
        self.assertNotIn(rid_a, [r["id"] for r in rules_b["rules"]])

        # Family B cannot create a rule targeting Family A's member_id
        st, _, _ = self._req("POST", "/api/alert-rules", self.fam_b["token"], {
            "member_id": mid_a, "metric": "spo2", "operator": "<", "threshold_value": 93, "severity": "urgent"
        })
        self.assertEqual(st, 403)

    # 8. DEF-011: Threshold validation & doctor confirmation
    def test_alert_thresholds_validation(self):
        mid = self.fam_a["member_id"]
        tok = self.fam_a["token"]
        for bad in (
            {"bp_sys_urgent": 180, "bp_dia_urgent": 120, "clinician_confirmed": False},
            {"bp_sys_urgent": -10, "bp_dia_urgent": 999, "clinician_confirmed": True},
            {"bp_sys_urgent": 120, "bp_dia_urgent": 130, "clinician_confirmed": True},
            {"bp_sys_urgent": "abc", "bp_dia_urgent": 120, "clinician_confirmed": True},
            {"sugar_low_urgent": 200, "sugar_high_urgent": 180, "clinician_confirmed": True},
            {"spo2_low_urgent": 99, "clinician_confirmed": True},
        ):
            st, _, _ = self._req("POST", f"/api/member/{mid}/thresholds", tok, bad)
            self.assertEqual(st, 400, f"expected 400 for {bad}, got {st}")

        st, j, _ = self._req("POST", f"/api/member/{mid}/thresholds", tok, {
            "bp_sys_urgent": 170, "bp_dia_urgent": 110, "sugar_low_urgent": 70, "sugar_high_urgent": 280, "spo2_low_urgent": 93, "clinician_confirmed": True
        })
        self.assertEqual(st, 200)
        self.assertTrue(j.get("success"))

    # 9. DEF-013: Cross-family explicit member_id returns 403 (no silent fallback)
    def test_cross_family_explicit_member_id_returns_403(self):
        mid_a = self.fam_a["member_id"]
        mid_b = self.fam_b["member_id"]
        tok_b = self.fam_b["token"]
        for method, path, body in (
            ("GET", f"/api/dashboard?member_id={mid_a}", None),
            ("POST", "/api/profile", {"member_id": mid_a, "name": "HACKED", "age": 40}),
            ("POST", "/api/vitals", {"member_id": mid_a, "bp_systolic": 120, "bp_diastolic": 80}),
            ("GET", f"/api/privacy/export?member_id={mid_a}", None),
            ("GET", f"/api/privacy/settings?member_id={mid_a}", None),
            ("GET", f"/api/medications?member_id={mid_a}", None),
        ):
            st, _, _ = self._req(method, path, tok_b, body)
            self.assertEqual(st, 403, f"expected 403 for {method} {path}, got {st}")

        # Verify Family B's own profile was NOT mutated and omitted member_id still resolves
        st, dash_b, _ = self._req("GET", "/api/dashboard", tok_b)
        self.assertEqual(st, 200)
        self.assertEqual(dash_b["profile"]["id"], mid_b)
        self.assertEqual(dash_b["profile"]["name"], "Parent B")

    # 10. Existing baseline regressions: security headers, demo disabled, rate limits
    def test_baselines_headers_demo_and_rate_limits(self):
        st, _, hdrs = self._req("GET", "/app", extra_headers={"X-Forwarded-Proto": "https"})
        self.assertEqual(st, 200)
        lower_hdrs = {k.lower(): v for k, v in hdrs.items()}
        self.assertIn("content-security-policy", lower_hdrs)
        self.assertIn("strict-transport-security", lower_hdrs)
        self.assertEqual(lower_hdrs.get("x-frame-options"), "DENY")
        self.assertEqual(lower_hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(lower_hdrs.get("referrer-policy"), "no-referrer")

        st, _, _ = self._req("POST", "/api/auth/demo", None, {"role": "child", "demo_mode": True})
        self.assertEqual(st, 403)

        # Invite & login brute-force both trigger 429
        invite_statuses = [self._req("POST", "/api/auth/join", None, {"invite_code": f"BAD{i}CODE", "email": f"bf{i}@example.com", "password": "TestPassword!123"})[0] for i in range(10)]
        self.assertIn(429, invite_statuses)
        login_statuses = [self._req("POST", "/api/auth/login", None, {"email": "nobody@example.com", "password": "WrongPassword!"})[0] for _ in range(12)]
        self.assertIn(429, login_statuses)


if __name__ == "__main__":
    unittest.main()
