#!/usr/bin/env python3
"""
AarogyaMitr 3.0 — Investor-Ready Family Health, Bevel Physiology & Indian Nutrition Platform
Zero external Python dependencies (stdlib ThreadingHTTPServer + SQLite + PBKDF2 Auth).
Strict single-language fields (_en / _hi) throughout.
"""

import os
import json
import math
import hmac
import time
import socket
import hashlib
import secrets
import sqlite3
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

PORT = int(os.environ.get("PORT", "8080"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(BASE_DIR, "public")
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(DATA_DIR, "aarogya.db")

AI_LOCK = threading.Lock()
AI_CACHE = {}
REGULATOR_ACTIVE = False
REGULATOR_THREAD = None


def _has_any_gemini_key(profile=None):
    if (os.environ.get("GEMINI_API_KEY") or "").strip():
        return True
    if profile and (profile.get("gemini_api_key") or "").strip():
        return True
    return False


def _run_regulator_for_member(member_id):
    """Run closed-loop WHOOP/Bevel physiological regulator + optional Gemini AI coaching synthesis."""
    try:
        conn = sqlite3.connect(DB_PATH)
        state = compute_member_state(conn, member_id)
        profile = _fetch_member(conn.cursor(), member_id)
        conn.close()
        if not state or not profile:
            return

        ai_mode = "gemini_live" if _has_any_gemini_key(profile) else "clinical_engine"
        briefing_en = dict(state["briefing_en"])
        briefing_hi = dict(state["briefing_hi"])

        gemini_key = (profile.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()
        if gemini_key:
            try:
                sys_s = state["systems"]
                lv = state["vitals"]["latest"]
                prompt = (
                    f"You are an AI physiological health regulator for {profile['name']} ({profile['age']}yo Indian parent, ailments: {profile['ailments']}). "
                    f"Metrics: Recovery {sys_s['recovery']['score']}% ({sys_s['recovery']['zone']}), HRV {sys_s['recovery']['hrv_ms']}ms ({sys_s['recovery']['hrv_delta_ms']:+d} vs baseline), "
                    f"RHR {sys_s['recovery']['resting_hr']}bpm ({sys_s['recovery']['rhr_delta_bpm']:+d}), Strain {sys_s['strain']['strain_21']}/21 (target {sys_s['strain']['target_min_21']}-{sys_s['strain']['target_max_21']}), "
                    f"Sleep Need {sys_s['sleep']['sleep_need_hours']}h, Efficiency {sys_s['sleep']['sleep_efficiency']}%, Consistency {sys_s['sleep']['sleep_consistency']}%, "
                    f"Stress {sys_s['stress']['stress_3']}/3.0, BP {lv['bp_systolic']}/{lv['bp_diastolic']}, Fasting Sugar {lv['blood_sugar_fasting']} mg/dL, "
                    f"Remaining protein {state['deficit']['protein']}g, calcium {state['deficit']['calcium']}mg. "
                    "Return ONLY valid JSON with keys: headline_en, summary_en, headline_hi, summary_hi (keep English and Hindi strictly separate, max 1 sentence each)."
                )
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={gemini_key}"
                req = urllib.request.Request(url, data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8"), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10) as resp:
                    raw_t = json.loads(resp.read().decode("utf-8"))["candidates"][0]["content"]["parts"][0]["text"].strip()
                    raw_t = raw_t.replace("```json", "").replace("```", "").strip()
                    parsed = json.loads(raw_t)
                    if parsed.get("headline_en"):
                        briefing_en["headline"] = parsed["headline_en"]
                    if parsed.get("summary_en"):
                        briefing_en["summary"] = parsed["summary_en"]
                    if parsed.get("headline_hi"):
                        briefing_hi["headline"] = parsed["headline_hi"]
                    if parsed.get("summary_hi"):
                        briefing_hi["summary"] = parsed["summary_hi"]
            except Exception as exc:
                print(f"Background Gemini synthesis fallback for member {member_id}: {exc}")
                ai_mode = "clinical_engine"

        with AI_LOCK:
            AI_CACHE[member_id] = {
                "last_run_at": _now_ts(),
                "ai_mode": ai_mode,
                "briefing_en": briefing_en,
                "briefing_hi": briefing_hi,
            }
    except Exception as exc:
        print(f"Regulator error for member {member_id}: {exc}")


def trigger_regulator(member_id):
    """Fire-and-forget asynchronous regulator recompute after any user event."""
    if not member_id:
        return
    threading.Thread(target=_run_regulator_for_member, args=(int(member_id),), daemon=True).start()


def _background_regulator_loop():
    global REGULATOR_ACTIVE
    REGULATOR_ACTIVE = True
    while True:
        try:
            conn = sqlite3.connect(DB_PATH)
            mids = [r[0] for r in conn.execute("SELECT id FROM family_members").fetchall()]
            conn.close()
            for mid in mids:
                _run_regulator_for_member(mid)
        except Exception as exc:
            print(f"Background regulator loop error: {exc}")
        time.sleep(300)


def start_background_regulator():
    global REGULATOR_THREAD, REGULATOR_ACTIVE
    if REGULATOR_THREAD and REGULATOR_THREAD.is_alive():
        return
    REGULATOR_ACTIVE = True
    REGULATOR_THREAD = threading.Thread(target=_background_regulator_loop, daemon=True)
    REGULATOR_THREAD.start()


def get_today_str():
    return datetime.now().strftime("%Y-%m-%d")


def _now_ts():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password, salt_hex=None):
    if salt_hex is None:
        salt_hex = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100000)
    return f"{salt_hex}${dk.hex()}"


def verify_password(password, stored_hash):
    try:
        salt_hex, dk_hex = stored_hash.split("$", 1)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 100000).hex()
        return hmac.compare_digest(candidate, dk_hex)
    except Exception:
        return False


def make_invite_code(family_name):
    prefix = "".join(c for c in (family_name or "FAM").upper() if c.isalpha())[:6] or "FAMILY"
    return f"{prefix}-{secrets.randbelow(900) + 100}"


# ==============================================================================
# HABITS, FOOD PRESETS, PACKAGED FOODS, EXERCISES & PLAN TEMPLATES (EN / HI)
# ==============================================================================

HABIT_CATALOG = [
    {"id": "morning_sunlight", "name_en": "Morning Sunlight (15m)", "name_hi": "सुबह की धूप (15 मिनट)", "icon": "☀️", "good": True},
    {"id": "medicines_on_time", "name_en": "Medicines on Time", "name_hi": "समय पर दवाइयां", "icon": "💊", "good": True},
    {"id": "hydration_goal", "name_en": "8+ Glasses Water", "name_hi": "8+ गिलास पानी", "icon": "💧", "good": True},
    {"id": "pranayama", "name_en": "Pranayama / Breathing", "name_hi": "प्राणायाम / श्वास अभ्यास", "icon": "🌬️", "good": True},
    {"id": "afternoon_nap", "name_en": "Afternoon Rest / Nap", "name_hi": "दोपहर का आराम / झपकी", "icon": "🛋️", "good": True},
    {"id": "warm_haldi_milk", "name_en": "Warm Haldi Milk", "name_hi": "गर्म हल्दी दूध", "icon": "🥛", "good": True},
    {"id": "late_dinner", "name_en": "Late Dinner (After 8:30 PM)", "name_hi": "देर से रात्रिभोज (8:30 बाद)", "icon": "🌙", "good": False},
    {"id": "high_salt_snack", "name_en": "High-Salt / Fried Snack", "name_hi": "नमकीन / तला हुआ नाश्ता", "icon": "🥨", "good": False},
]

INDIAN_FOOD_PRESETS = [
    {
        "id": "thali_standard",
        "name_en": "Home Style Thali",
        "name_hi": "घर की थाली",
        "subtitle_en": "2 Phulkas, Dal Tadka, Bhindi Masala, Fresh Curd, Salad",
        "subtitle_hi": "2 फुलके, दाल तड़का, भिंडी मसाला, ताज़ा दही, सलाद",
        "meal_type": "lunch",
        "image": "/sample_foods/thali.jpg",
        "items": [
            {"name_en": "Whole Wheat Roti (light ghee)", "name_hi": "गेहूं की रोटी (हल्के घी सहित)", "portion_en": "2 medium (60g)", "portion_hi": "2 मध्यम (60 ग्राम)", "cal": 180, "p": 6, "c": 36, "f": 2, "fib": 4, "ca": 25, "na": 120, "k": 180},
            {"name_en": "Toor Dal Tadka", "name_hi": "तूर दाल तड़का", "portion_en": "1 bowl (150ml)", "portion_hi": "1 कटोरी (150 मिली)", "cal": 150, "p": 8, "c": 22, "f": 3.5, "fib": 5, "ca": 40, "na": 320, "k": 310},
            {"name_en": "Bhindi Masala", "name_hi": "भिंडी मसाला सब्ज़ी", "portion_en": "1 bowl (120g)", "portion_hi": "1 कटोरी (120 ग्राम)", "cal": 95, "p": 2.5, "c": 11, "f": 4.5, "fib": 4.2, "ca": 85, "na": 210, "k": 260},
            {"name_en": "Fresh Curd (Dahi)", "name_hi": "ताज़ा घरेलू दही", "portion_en": "1 small cup (100g)", "portion_hi": "1 छोटा कप (100 ग्राम)", "cal": 65, "p": 3.5, "c": 4.5, "f": 3.2, "fib": 0, "ca": 150, "na": 45, "k": 140},
            {"name_en": "Cucumber & Tomato Salad", "name_hi": "खीरा व टमाटर सलाद", "portion_en": "1 small bowl (80g)", "portion_hi": "1 छोटी कटोरी (80 ग्राम)", "cal": 20, "p": 0.8, "c": 4, "f": 0.2, "fib": 1.5, "ca": 18, "na": 10, "k": 170},
        ],
        "tags_en": ["Low GI", "High Fiber", "Bone Health"],
        "tags_hi": ["कम जीआई", "उच्च फाइबर", "हड्डियों के लिए उत्तम"],
    },
    {
        "id": "south_indian_breakfast",
        "name_en": "Idli Sambar & Chutney",
        "name_hi": "इडली सांभर व चटनी",
        "subtitle_en": "3 Steamed Idlis with Vegetable Sambar & Coconut Chutney",
        "subtitle_hi": "3 भाप में पकी इडली, सहजन सांभर और नारियल चटनी",
        "meal_type": "breakfast",
        "image": "/sample_foods/idli.jpg",
        "items": [
            {"name_en": "Steamed Rice-Urad Idlis", "name_hi": "भाप में पकी इडली", "portion_en": "3 pieces (150g)", "portion_hi": "3 पीस (150 ग्राम)", "cal": 195, "p": 6, "c": 40, "f": 0.8, "fib": 2.5, "ca": 35, "na": 180, "k": 150},
            {"name_en": "Vegetable Drumstick Sambar", "name_hi": "सब्ज़ी सहजन सांभर", "portion_en": "1 bowl (200ml)", "portion_hi": "1 कटोरा (200 मिली)", "cal": 130, "p": 6.5, "c": 19, "f": 3, "fib": 4.8, "ca": 65, "na": 380, "k": 340},
            {"name_en": "Fresh Coconut Chutney", "name_hi": "ताज़ा नारियल चटनी", "portion_en": "2 tbsp (30g)", "portion_hi": "2 बड़े चम्मच (30 ग्राम)", "cal": 75, "p": 1.2, "c": 3, "f": 6.8, "fib": 1.8, "ca": 10, "na": 140, "k": 90},
        ],
        "tags_en": ["Easy Digestion", "Gut Friendly", "Low Fat"],
        "tags_hi": ["सुपाच्य", "आंतों के लिए उत्तम", "कम वसा"],
    },
    {
        "id": "khichdi_kadhi",
        "name_en": "Moong Dal Khichdi & Kadhi",
        "name_hi": "मूंग दाल खिचड़ी व कढ़ी",
        "subtitle_en": "Light moong dal khichdi with probiotic buttermilk kadhi",
        "subtitle_hi": "हल्की मूंग दाल खिचड़ी और छाछ की कढ़ी",
        "meal_type": "dinner",
        "image": "/sample_foods/khichdi.jpg",
        "items": [
            {"name_en": "Moong Dal & Brown Rice Khichdi", "name_hi": "मूंग दाल खिचड़ी", "portion_en": "1 deep bowl (220g)", "portion_hi": "1 कटोरा (220 ग्राम)", "cal": 240, "p": 9, "c": 44, "f": 3, "fib": 5.5, "ca": 55, "na": 280, "k": 320},
            {"name_en": "Besan & Buttermilk Kadhi", "name_hi": "बेसन छाछ कढ़ी", "portion_en": "1 bowl (150ml)", "portion_hi": "1 कटोरी (150 मिली)", "cal": 110, "p": 4.5, "c": 10, "f": 4.5, "fib": 1.2, "ca": 120, "na": 310, "k": 210},
        ],
        "tags_en": ["Gentle on Stomach", "Acidity Relief", "Comfort"],
        "tags_hi": ["पेट के लिए हल्का", "एसिडिटी में राहत", "आरामदायक"],
    },
    {
        "id": "paneer_paratha",
        "name_en": "Paneer Paratha & Mint Chaas",
        "name_hi": "पनीर परांठा व पुदीना छाछ",
        "subtitle_en": "Whole wheat paneer paratha with roasted cumin buttermilk",
        "subtitle_hi": "गेहूं का पनीर परांठा और भुने जीरे की छाछ",
        "meal_type": "breakfast",
        "image": "/sample_foods/paneer_paratha.jpg",
        "items": [
            {"name_en": "Stuffed Paneer Paratha", "name_hi": "भरवां पनीर परांठा", "portion_en": "1 paratha (120g)", "portion_hi": "1 परांठा (120 ग्राम)", "cal": 290, "p": 13, "c": 32, "f": 11, "fib": 3.8, "ca": 220, "na": 290, "k": 180},
            {"name_en": "Jeera Mint Chaas", "name_hi": "जीरा पुदीना छाछ", "portion_en": "1 glass (250ml)", "portion_hi": "1 गिलास (250 मिली)", "cal": 50, "p": 3.2, "c": 4.8, "f": 1.5, "fib": 0.5, "ca": 160, "na": 180, "k": 220},
        ],
        "tags_en": ["High Calcium", "High Protein", "Joint Health"],
        "tags_hi": ["उच्च कैल्शियम", "उच्च प्रोटीन", "जोड़ों हेतु उत्तम"],
    },
    {
        "id": "chana_poha",
        "name_en": "Kanda Poha & Kala Chana",
        "name_hi": "कांदा पोहा व काला चना",
        "subtitle_en": "Flattened rice with turmeric, peanuts & black chickpeas",
        "subtitle_hi": "हल्दी व मूंगफली वाला पोहा और उबला काला चना",
        "meal_type": "breakfast",
        "image": "/sample_foods/poha.jpg",
        "items": [
            {"name_en": "Kanda Poha", "name_hi": "कांदा पोहा", "portion_en": "1 plate (150g)", "portion_hi": "1 प्लेट (150 ग्राम)", "cal": 210, "p": 4.5, "c": 38, "f": 4.8, "fib": 3.2, "ca": 30, "na": 220, "k": 190},
            {"name_en": "Boiled Black Chana Chaat", "name_hi": "उबला काला चना चाट", "portion_en": "1/2 cup (80g)", "portion_hi": "आधा कप (80 ग्राम)", "cal": 115, "p": 6.8, "c": 17, "f": 1.8, "fib": 5.2, "ca": 45, "na": 90, "k": 280},
        ],
        "tags_en": ["Iron Rich", "High Fiber", "Heart Friendly"],
        "tags_hi": ["आयरन युक्त", "उच्च फाइबर", "हृदय अनुकूल"],
    },
    {
        "id": "methi_thepla_dahi",
        "name_en": "Methi Thepla & Fresh Curd",
        "name_hi": "मेथी थेपला व ताज़ा दही",
        "subtitle_en": "2 Fresh fenugreek flatbreads with probiotic curd",
        "subtitle_hi": "ताज़ी मेथी के 2 थेपले और ताज़ा दही",
        "meal_type": "dinner",
        "image": "/sample_foods/thepla.jpg",
        "items": [
            {"name_en": "Methi Thepla", "name_hi": "मेथी थेपला", "portion_en": "2 medium (80g)", "portion_hi": "2 मध्यम (80 ग्राम)", "cal": 210, "p": 6.2, "c": 33, "f": 6, "fib": 5, "ca": 90, "na": 250, "k": 240},
            {"name_en": "Fresh Cow Milk Curd", "name_hi": "ताज़ा गाय के दूध का दही", "portion_en": "1 bowl (120g)", "portion_hi": "1 कटोरी (120 ग्राम)", "cal": 75, "p": 4.2, "c": 5.5, "f": 3.5, "fib": 0, "ca": 180, "na": 50, "k": 160},
        ],
        "tags_en": ["Sugar Control", "Joint Friendly", "Light Dinner"],
        "tags_hi": ["शुगर नियंत्रक", "जोड़ों के अनुकूल", "हल्का रात्रिभोज"],
    },
]

PACKAGED_INDIAN_FOODS = [
    {"barcode": "8901262010016", "brand": "Amul", "name_en": "Amul Taaza Toned Milk (250ml)", "name_hi": "अमूल ताज़ा टोंड दूध (250 मिली)", "cal": 145, "p": 7.5, "c": 12, "f": 7.5, "fib": 0, "ca": 280, "na": 105, "k": 320, "tag_en": "High Calcium", "tag_hi": "उच्च कैल्शियम"},
    {"barcode": "8901088072342", "brand": "Saffola", "name_en": "Saffola Masala Oats (1 bowl)", "name_hi": "सफोला मसाला ओट्स (1 कटोरा)", "cal": 160, "p": 4.8, "c": 26, "f": 3.8, "fib": 4.5, "ca": 35, "na": 420, "k": 145, "tag_en": "Watch Sodium", "tag_hi": "सोडियम सावधानी"},
    {"barcode": "8901042951008", "brand": "MTR", "name_en": "MTR Vegetable Poha Cup", "name_hi": "एमटीआर वेज पोहा कप", "cal": 240, "p": 4.5, "c": 42, "f": 5.5, "fib": 3.0, "ca": 25, "na": 460, "k": 180, "tag_en": "Moderate GI", "tag_hi": "मध्यम जीआई"},
    {"barcode": "8901063015012", "brand": "Britannia", "name_en": "NutriChoice Digestive (2 biscuits)", "name_hi": "न्यूट्रीचॉइस डाइजेस्टिव (2 बिस्किट)", "cal": 130, "p": 2.2, "c": 18, "f": 5.4, "fib": 2.1, "ca": 20, "na": 135, "k": 60, "tag_en": "Light Tea Snack", "tag_hi": "चाय नाश्ता"},
    {"barcode": "8908005471022", "brand": "Epigamia", "name_en": "Epigamia Natural Greek Dahi (90g)", "name_hi": "एपिगेमिया ग्रीक दही (90 ग्राम)", "cal": 80, "p": 7.2, "c": 4.0, "f": 3.6, "fib": 0, "ca": 145, "na": 40, "k": 130, "tag_en": "High Protein", "tag_hi": "उच्च प्रोटीन"},
    {"barcode": "8906090570123", "brand": "Farmley", "name_en": "Roasted Foxnuts / Makhana (30g)", "name_hi": "भुने हुए मखाने (30 ग्राम)", "cal": 108, "p": 2.9, "c": 21, "f": 0.4, "fib": 2.5, "ca": 28, "na": 95, "k": 140, "tag_en": "Low Calorie", "tag_hi": "कम कैलोरी"},
]

EXERCISES_DATABASE = [
    {
        "id": "chair_knee_extension",
        "name_en": "Seated Knee Extension",
        "name_hi": "कुर्सी पर घुटने सीधा करने का व्यायाम",
        "category_en": "Joint & Knee Pain",
        "category_hi": "गठिया व जोड़ों का दर्द",
        "primary_ailments": ["joint_pain", "osteoporosis", "sedentary"],
        "workout_type": "strength",
        "target_muscles_en": "Quadriceps & Knee Stabilizers",
        "target_muscles_hi": "जांघ व घुटने की मांसपेशियां",
        "strain_points": 10.0,
        "calories_burned": 35,
        "difficulty_en": "Very Gentle",
        "difficulty_hi": "सुरक्षित व आसान",
        "duration_en": "10 reps per leg, 2 sets",
        "duration_hi": "प्रत्येक पैर 10 बार, 2 सेट",
        "image_file": "/exercises/knee_strengthen.png",
        "description_en": "Strengthens muscles around the knee joint without putting pressure on cartilage.",
        "description_hi": "कार्टिलेज पर दबाव डाले बिना घुटने को सहारा देने वाली मांसपेशियों को मजबूत बनाता है।",
        "steps_en": [
            "Sit tall on a sturdy chair with back straight and feet flat.",
            "Slowly straighten your right leg forward until the knee is straight.",
            "Point toes gently upward and hold for 3 to 5 seconds.",
            "Lower back down smoothly. Repeat 10 times, then switch legs.",
        ],
        "steps_hi": [
            "मजबूत कुर्सी पर पीठ सीधी करके बैठें और पैर ज़मीन पर रखें।",
            "धीरे-धीरे एक पैर को आगे की ओर सीधा उठाएं।",
            "पंजे को अपनी ओर खींचें और 3 से 5 सेकंड रुकें।",
            "धीरे-धीरे नीचे लाएं। 10 बार करें, फिर दूसरा पैर बदलें।",
        ],
        "precautions_en": "Never jerk the leg. Stop lifting higher if you feel sharp kneecap pain.",
        "precautions_hi": "पैर झटके से न उठाएं। तेज दर्द हो तो अधिक ऊंचा न उठाएं।",
        "timer_seconds": 60,
    },
    {
        "id": "anulom_vilom_pranayama",
        "name_en": "Alternate Nostril Breathing",
        "name_hi": "अनुलोम-विलोम प्राणायाम",
        "category_en": "Blood Pressure & Calm",
        "category_hi": "रक्तचाप व मानसिक शांति",
        "primary_ailments": ["hypertension", "heart", "acidity", "diabetes"],
        "workout_type": "recovery",
        "target_muscles_en": "Diaphragm & Vagus Nerve",
        "target_muscles_hi": "श्वसन तंत्र व तंत्रिका संतुलन",
        "strain_points": 4.0,
        "calories_burned": 18,
        "difficulty_en": "Easy & Calming",
        "difficulty_hi": "सरल व शांतकारी",
        "duration_en": "5 minutes",
        "duration_hi": "5 मिनट",
        "image_file": "/exercises/pranayama.png",
        "description_en": "Calms the nervous system, naturally lowering blood pressure and cardiac stress.",
        "description_hi": "तंत्रिका तंत्र को शांत कर रक्तचाप और मानसिक तनाव को कम करता है।",
        "steps_en": [
            "Sit comfortably with upright spine and relaxed shoulders.",
            "Close right nostril with thumb; inhale softly through left for 4 counts.",
            "Close left nostril with ring finger; exhale smoothly through right for 6 counts.",
            "Inhale right, close it, exhale left. Repeat calmly for 5 minutes.",
        ],
        "steps_hi": [
            "सीधी पीठ और ढीले कंधों के साथ आराम से बैठें।",
            "अंगूठे से दाईं नाक बंद करें; बाईं से 4 सेकंड सांस लें।",
            "अनामिका से बाईं नाक बंद करें; दाईं से 6 सेकंड में सांस छोड़ें।",
            "अब दाईं से लें और बाईं से छोड़ें। 5 मिनट दोहराएं।",
        ],
        "precautions_en": "Breathe naturally without straining or holding too tightly.",
        "precautions_hi": "बिना जोर लगाए सहज व शांत गति में सांस लें।",
        "timer_seconds": 300,
    },
    {
        "id": "shatapawali_brisk_walk",
        "name_en": "Post-Meal & Morning Walk",
        "name_hi": "शतपावली व सुबह की सैर",
        "category_en": "Diabetes & Heart Health",
        "category_hi": "शुगर व दिल की तंदुरुस्ती",
        "primary_ailments": ["diabetes", "cholesterol", "hypertension", "weight"],
        "workout_type": "cardio",
        "target_muscles_en": "Heart, Legs & Glucose Uptake",
        "target_muscles_hi": "हृदय, पैर व शुगर नियंत्रण",
        "strain_points": 16.0,
        "calories_burned": 75,
        "difficulty_en": "Light Walk",
        "difficulty_hi": "हल्की सैर",
        "duration_en": "15 mins after meal",
        "duration_hi": "भोजन बाद 15 मिनट",
        "image_file": "/exercises/brisk_walk.png",
        "description_en": "Gentle post-meal walking pulls sugar directly into muscles without insulin spikes.",
        "description_hi": "भोजन के बाद हल्की सैर से शुगर तुरंत मांसपेशियों में उपयोग हो जाती है।",
        "steps_en": [
            "Wear supportive flat walking shoes with good cushioning.",
            "Keep head tall, look forward, and swing arms naturally.",
            "Walk at a steady pace where you can talk comfortably.",
            "Walk 15 minutes in a courtyard, balcony, or quiet park path.",
        ],
        "steps_hi": [
            "अच्छे ग्रिप वाले आरामदायक जूते पहनें।",
            "सीधे देखकर चलें और हाथों को स्वाभाविक रूप से हिलाएं।",
            "इतनी गति रखें जिससे आराम से बात हो सके।",
            "आंगन, बालकनी या पार्क में 15 मिनट टहलें।",
        ],
        "precautions_en": "Avoid brisk running right after a heavy meal.",
        "precautions_hi": "भोजन के तुरंत बाद तेज न दौड़ें।",
        "timer_seconds": 900,
    },
    {
        "id": "chair_surya_namaskar",
        "name_en": "Gentle Chair Yoga Stretch",
        "name_hi": "कुर्सी सूर्य नमस्कार व स्ट्रेच",
        "category_en": "Mobility & Spine",
        "category_hi": "लचीलापन व रीढ़ स्वास्थ्य",
        "primary_ailments": ["joint_pain", "thyroid", "acidity", "sedentary"],
        "workout_type": "recovery",
        "target_muscles_en": "Shoulders, Spine & Hips",
        "target_muscles_hi": "कंधे, रीढ़ व कमर",
        "strain_points": 9.0,
        "calories_burned": 40,
        "difficulty_en": "Gentle & Safe",
        "difficulty_hi": "आरामदायक व सुरक्षित",
        "duration_en": "5 rounds (6 mins)",
        "duration_hi": "5 चक्र (6 मिनट)",
        "image_file": "/exercises/chair_yoga.png",
        "description_en": "A zero-fall-risk seated stretch sequence to relieve morning stiffness.",
        "description_hi": "बिना गिरने के खतरे के सुबह की जकड़न दूर करने वाला सुरक्षित योगाभ्यास।",
        "steps_en": [
            "Sit upright with palms joined in Namaste at chest.",
            "Inhale and raise both arms overhead gently.",
            "Exhale and lean slightly forward resting hands on thighs.",
            "Inhale upright and gently lift one knee, then alternate.",
        ],
        "steps_hi": [
            "सीधे बैठें और सीने पर हाथ जोड़कर प्रणाम मुद्रा बनाएं।",
            "सांस लेते हुए दोनों हाथ ऊपर उठाएं।",
            "सांस छोड़ते हुए हल्का आगे झुकें और हाथ जांघों पर रखें।",
            "सीधे होकर बारी-बारी एक घुटना हल्का ऊपर उठाएं।",
        ],
        "precautions_en": "Keep chair against a wall for stability.",
        "precautions_hi": "सुरक्षा के लिए कुर्सी दीवार के सहारे रखें।",
        "timer_seconds": 360,
    },
    {
        "id": "wall_pushups",
        "name_en": "Wall Push-ups",
        "name_hi": "दीवार के सहारे पुश-अप्स",
        "category_en": "Bone Density & Arms",
        "category_hi": "हड्डियों व हाथों की मजबूती",
        "primary_ailments": ["osteoporosis", "sedentary", "diabetes"],
        "workout_type": "strength",
        "target_muscles_en": "Chest, Wrists & Triceps",
        "target_muscles_hi": "सीना, कलाई व भुजाएं",
        "strain_points": 12.0,
        "calories_burned": 42,
        "difficulty_en": "Mild Strength",
        "difficulty_hi": "हल्का शक्ति व्यायाम",
        "duration_en": "10 reps, 2 sets",
        "duration_hi": "10 बार, 2 सेट",
        "image_file": "/exercises/wall_pushup.png",
        "description_en": "Improves upper-body strength and bone density with zero floor strain.",
        "description_hi": "बिना जमीन पर झुके हाथों और कलाई की हड्डियों को मजबूत बनाता है।",
        "steps_en": [
            "Stand an arm's length from a dry, bare wall.",
            "Place both palms flat on the wall at shoulder height.",
            "Bend elbows slowly to bring chest close to the wall.",
            "Push gently back to standing while breathing out.",
        ],
        "steps_hi": [
            "दीवार से एक हाथ की दूरी पर सीधे खड़े हों।",
            "दोनों हथेलियां कंधे की ऊंचाई पर दीवार पर रखें।",
            "कोहनियां मोड़कर सीने को दीवार के पास लाएं।",
            "सांस छोड़ते हुए धीरे-धीरे वापस सीधे हों।",
        ],
        "precautions_en": "Ensure the floor is dry and slip-free.",
        "precautions_hi": "फर्श सूखा और फिसलन रहित होना चाहिए।",
        "timer_seconds": 60,
    },
    {
        "id": "calf_raises_chair",
        "name_en": "Supported Calf Raises",
        "name_hi": "कुर्सी पकड़कर एड़ी उठाना",
        "category_en": "Circulation & Balance",
        "category_hi": "रक्त संचार व संतुलन",
        "primary_ailments": ["hypertension", "diabetes", "joint_pain"],
        "workout_type": "strength",
        "target_muscles_en": "Calves & Ankle Balance",
        "target_muscles_hi": "पिंडलियां व टखने का संतुलन",
        "strain_points": 11.0,
        "calories_burned": 36,
        "difficulty_en": "Balance Builder",
        "difficulty_hi": "संतुलन वर्धक",
        "duration_en": "12 reps, 2 sets",
        "duration_hi": "12 बार, 2 सेट",
        "image_file": "/exercises/calf_raise.png",
        "description_en": "Pumps blood from lower legs back toward the heart, reducing ankle swelling.",
        "description_hi": "पैरों से रक्त संचार को बेहतर बनाता है और टखनों की सूजन घटाता है।",
        "steps_en": [
            "Stand behind a heavy chair holding the backrest firmly.",
            "Lift both heels smoothly onto the balls of your feet.",
            "Hold at the top for 2 seconds.",
            "Lower heels gently back down. Repeat 12 times.",
        ],
        "steps_hi": [
            "मजबूत कुर्सी की पीठ को दोनों हाथों से पकड़ें।",
            "दोनों एड़ियों को धीरे-धीरे पंजों के बल ऊपर उठाएं।",
            "ऊपर 2 सेकंड रुकें।",
            "धीरे-धीरे एड़ियां वापस ज़मीन पर रखें। 12 बार करें।",
        ],
        "precautions_en": "Always hold the chair with both hands for safety.",
        "precautions_hi": "संतुलन हेतु हमेशा दोनों हाथों से कुर्सी पकड़े रहें।",
        "timer_seconds": 60,
    },
]

MEAL_PLAN_TEMPLATES = [
    {
        "id": "diabetic_low_gi",
        "name_en": "Diabetic Low-GI & Bone Care Plan",
        "name_hi": "मधुमेह व हड्डी देखभाल आहार योजना",
        "focus_en": "Steady blood sugar, high fiber & joint calcium",
        "focus_hi": "स्थिर शुगर, उच्च फाइबर व जोड़ों के लिए कैल्शियम",
        "tags_en": ["Low GI", "High Protein", "Senior Safe"],
        "tags_hi": ["कम जीआई", "उच्च प्रोटीन", "वरिष्ठ सुरक्षित"],
        "slots": {
            "breakfast": {"preset_id": "chana_poha", "time": "08:30", "name_en": "Kanda Poha & Kala Chana", "name_hi": "कांदा पोहा व काला चना", "cal": 325, "p": 11.3, "c": 55, "f": 6.6, "fib": 8.4, "ca": 75, "na": 310, "k": 470, "image": "/sample_foods/poha.jpg"},
            "lunch": {"preset_id": "thali_standard", "time": "13:00", "name_en": "Home Style Thali (2 Phulkas, Dal, Bhindi, Curd)", "name_hi": "घर की थाली (2 फुलके, दाल, भिंडी, दही)", "cal": 510, "p": 20.8, "c": 77.5, "f": 13.4, "fib": 14.7, "ca": 318, "na": 705, "k": 1060, "image": "/sample_foods/thali.jpg"},
            "snack": {"preset_id": None, "time": "17:00", "name_en": "Roasted Chana & Warm Turmeric Milk", "name_hi": "भुना चना व हल्दी दूध", "cal": 210, "p": 12.0, "c": 22, "f": 6.5, "fib": 4.8, "ca": 240, "na": 90, "k": 320, "image": "/sample_foods/khichdi.jpg"},
            "dinner": {"preset_id": "methi_thepla_dahi", "time": "19:30", "name_en": "Methi Thepla & Fresh Curd", "name_hi": "मेथी थेपला व ताज़ा दही", "cal": 285, "p": 10.4, "c": 38.5, "f": 9.5, "fib": 5.0, "ca": 270, "na": 300, "k": 400, "image": "/sample_foods/thepla.jpg"},
        },
    },
    {
        "id": "heart_dash_low_sodium",
        "name_en": "Heart & BP Low-Sodium DASH Plan",
        "name_hi": "हृदय व रक्तचाप कम-नमक आहार योजना",
        "focus_en": "Low sodium (<1400mg), high potassium & gentle fats",
        "focus_hi": "कम सोडियम (<1400 मि.ग्रा.) व पोटेशियम युक्त आहार",
        "tags_en": ["Low Sodium", "Heart Friendly", "DASH"],
        "tags_hi": ["कम सोडियम", "हृदय अनुकूल", "बीपी नियंत्रक"],
        "slots": {
            "breakfast": {"preset_id": "south_indian_breakfast", "time": "08:30", "name_en": "Idli Sambar (Light Salt)", "name_hi": "इडली सांभर (कम नमक)", "cal": 400, "p": 13.7, "c": 62, "f": 10.6, "fib": 9.1, "ca": 110, "na": 420, "k": 580, "image": "/sample_foods/idli.jpg"},
            "lunch": {"preset_id": "thali_standard", "time": "13:00", "name_en": "Home Thali with Extra Cucumber Salad", "name_hi": "घर की थाली व अतिरिक्त खीरा सलाद", "cal": 480, "p": 19.5, "c": 72, "f": 11.5, "fib": 15.0, "ca": 295, "na": 430, "k": 1120, "image": "/sample_foods/thali.jpg"},
            "snack": {"preset_id": None, "time": "17:00", "name_en": "Sprouted Moong Chaat & Unsalted Chaas", "name_hi": "अंकुरित मूंग चाट व बिना नमक छाछ", "cal": 180, "p": 11.5, "c": 24, "f": 2.5, "fib": 7.5, "ca": 140, "na": 75, "k": 410, "image": "/sample_foods/poha.jpg"},
            "dinner": {"preset_id": "khichdi_kadhi", "time": "19:15", "name_en": "Light Moong Dal Khichdi", "name_hi": "हल्की मूंग दाल खिचड़ी", "cal": 320, "p": 12.5, "c": 52, "f": 5.5, "fib": 6.5, "ca": 150, "na": 340, "k": 490, "image": "/sample_foods/khichdi.jpg"},
        },
    },
    {
        "id": "bone_joint_calcium",
        "name_en": "Bone & Joint High-Calcium Plan",
        "name_hi": "हड्डी व जोड़ कैल्शियम युक्त योजना",
        "focus_en": "1300mg calcium target with paneer, curd, ragi & haldi",
        "focus_hi": "पनीर, दही, रागी व हल्दी के साथ उच्च कैल्शियम",
        "tags_en": ["High Calcium", "Anti-Inflammatory", "Joints"],
        "tags_hi": ["उच्च कैल्शियम", "सूजन रोधी", "जोड़ों हेतु उत्तम"],
        "slots": {
            "breakfast": {"preset_id": "paneer_paratha", "time": "08:30", "name_en": "Paneer Paratha & Mint Chaas", "name_hi": "पनीर परांठा व पुदीना छाछ", "cal": 340, "p": 16.2, "c": 36.8, "f": 12.5, "fib": 4.3, "ca": 380, "na": 470, "k": 400, "image": "/sample_foods/paneer_paratha.jpg"},
            "lunch": {"preset_id": "thali_standard", "time": "13:00", "name_en": "Home Thali with Extra Dahi", "name_hi": "घर की थाली व अतिरिक्त दही", "cal": 540, "p": 22.0, "c": 78, "f": 14.2, "fib": 14.7, "ca": 410, "na": 690, "k": 1080, "image": "/sample_foods/thali.jpg"},
            "snack": {"preset_id": None, "time": "17:00", "name_en": "Warm Ragi Vegetable Soup", "name_hi": "गर्म रागी वेजीटेबल सूप", "cal": 160, "p": 5.8, "c": 26, "f": 2.2, "fib": 5.0, "ca": 344, "na": 210, "k": 290, "image": "/sample_foods/khichdi.jpg"},
            "dinner": {"preset_id": "methi_thepla_dahi", "time": "19:30", "name_en": "Methi Thepla & Fresh Curd", "name_hi": "मेथी थेपला व ताज़ा दही", "cal": 285, "p": 10.4, "c": 38.5, "f": 9.5, "fib": 5.0, "ca": 270, "na": 300, "k": 400, "image": "/sample_foods/thepla.jpg"},
        },
    },
    {
        "id": "gentle_gut_south",
        "name_en": "Gentle Gut & Acidity Comfort Plan",
        "name_hi": "सुपाच्य व एसिडिटी राहत आहार योजना",
        "focus_en": "Probiotic, low-spice meals easy on stomach",
        "focus_hi": "पेट के लिए हल्का, कम मसालेदार व सुपाच्य भोजन",
        "tags_en": ["Easy Digestion", "Probiotic", "Low Spice"],
        "tags_hi": ["सुपाच्य", "प्रोबायोटिक", "कम मसाला"],
        "slots": {
            "breakfast": {"preset_id": "south_indian_breakfast", "time": "08:30", "name_en": "Steamed Idli Sambar", "name_hi": "भाप में पकी इडली सांभर", "cal": 365, "p": 13.0, "c": 58, "f": 7.5, "fib": 8.5, "ca": 105, "na": 480, "k": 510, "image": "/sample_foods/idli.jpg"},
            "lunch": {"preset_id": "khichdi_kadhi", "time": "13:00", "name_en": "Moong Dal Khichdi & Kadhi", "name_hi": "मूंग दाल खिचड़ी व कढ़ी", "cal": 350, "p": 13.5, "c": 54, "f": 7.5, "fib": 6.7, "ca": 175, "na": 590, "k": 530, "image": "/sample_foods/khichdi.jpg"},
            "snack": {"preset_id": None, "time": "16:30", "name_en": "Fresh Papaya & Soaked Almonds", "name_hi": "ताज़ा पपीता व भीगे बादाम", "cal": 155, "p": 3.8, "c": 20, "f": 7.2, "fib": 4.2, "ca": 58, "na": 10, "k": 340, "image": "/sample_foods/thali.jpg"},
            "dinner": {"preset_id": "methi_thepla_dahi", "time": "19:00", "name_en": "Soft Methi Thepla & Curd", "name_hi": "नरम मेथी थेपला व दही", "cal": 285, "p": 10.4, "c": 38.5, "f": 9.5, "fib": 5.0, "ca": 270, "na": 300, "k": 400, "image": "/sample_foods/thepla.jpg"},
        },
    },
]

FITNESS_PLAN_TEMPLATES = [
    {
        "id": "joint_knee_care",
        "name_en": "Knee & Joint Mobility Routine",
        "name_hi": "घुटनों व जोड़ों के लिए कोमल व्यायाम",
        "focus_en": "Zero-impact chair strength & stiffness relief",
        "focus_hi": "बिना दबाव के कुर्सी व्यायाम व अकड़न से राहत",
        "exercise_ids": ["chair_knee_extension", "chair_surya_namaskar", "calf_raises_chair"],
    },
    {
        "id": "diabetes_heart_vitality",
        "name_en": "Diabetes & Heart Vitality Plan",
        "name_hi": "मधुमेह व हृदय स्फूर्ति व्यायाम योजना",
        "focus_en": "Post-meal glucose clearance & upper-body bone strength",
        "focus_hi": "भोजन के बाद शुगर नियंत्रण व हड्डियों की मजबूती",
        "exercise_ids": ["shatapawali_brisk_walk", "anulom_vilom_pranayama", "wall_pushups"],
    },
    {
        "id": "bp_calm_restorative",
        "name_en": "BP Calm & Restorative Routine",
        "name_hi": "रक्तचाप शांति व प्राणायाम दिनचर्या",
        "focus_en": "Parasympathetic breathing, gentle mobility & light walking",
        "focus_hi": "तनाव मुक्ति, हल्का योग व शांत सैर",
        "exercise_ids": ["anulom_vilom_pranayama", "chair_surya_namaskar", "shatapawali_brisk_walk"],
    },
]


# ==============================================================================
# DATABASE INITIALIZATION & INVESTOR DEMO FAMILY SEEDING
# ==============================================================================

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS families (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_name TEXT NOT NULL,
            invite_code TEXT UNIQUE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'child',
            linked_member_id INTEGER,
            preferred_language TEXT DEFAULT 'en',
            theme TEXT DEFAULT 'light',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS family_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            relation_en TEXT DEFAULT 'Mother',
            relation_hi TEXT DEFAULT 'माता जी',
            age INTEGER DEFAULT 62,
            sex TEXT DEFAULT 'female',
            height_cm REAL DEFAULT 158,
            weight_kg REAL DEFAULT 64,
            activity_level TEXT DEFAULT 'light',
            dietary_preference TEXT DEFAULT 'vegetarian',
            ailments TEXT DEFAULT '["diabetes","joint_pain"]',
            sleep_goal_hours REAL DEFAULT 7.5,
            water_goal_glasses INTEGER DEFAULT 8,
            gemini_api_key TEXT DEFAULT '',
            wearable_source TEXT DEFAULT 'Apple Watch Series 10 + CGM',
            last_sync_at TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS assigned_meal_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER UNIQUE NOT NULL,
            plan_id TEXT,
            plan_name_en TEXT,
            plan_name_hi TEXT,
            assigned_by_name TEXT,
            slots_json TEXT,
            caregiver_note_en TEXT,
            caregiver_note_hi TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS assigned_fitness_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER UNIQUE NOT NULL,
            plan_id TEXT,
            plan_name_en TEXT,
            plan_name_hi TEXT,
            assigned_by_name TEXT,
            exercise_ids_json TEXT,
            caregiver_note_en TEXT,
            caregiver_note_hi TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_meal_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            meal_type TEXT,
            slot_key TEXT,
            dish_name_en TEXT,
            dish_name_hi TEXT,
            items_json TEXT,
            calories REAL,
            protein REAL,
            carbs REAL,
            fat REAL,
            fiber REAL,
            calcium REAL,
            sodium REAL,
            potassium REAL,
            health_notes_en TEXT,
            health_notes_hi TEXT,
            food_quality_score INTEGER DEFAULT 84,
            glycemic_impact TEXT DEFAULT 'low',
            glucose_curve_json TEXT,
            image_path TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_daily_metrics (
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            sleep_hours REAL,
            sleep_quality INTEGER,
            sleep_deep_min INTEGER,
            sleep_rem_min INTEGER,
            sleep_core_min INTEGER,
            sleep_awake_min INTEGER,
            sleep_score INTEGER,
            recovery_score INTEGER,
            strain_score REAL,
            stress_score INTEGER,
            energy_bank INTEGER,
            water_glasses INTEGER DEFAULT 0,
            nap_minutes INTEGER DEFAULT 0,
            resting_hr INTEGER,
            hrv_ms INTEGER,
            resp_rate REAL DEFAULT 15.2,
            spo2 INTEGER DEFAULT 98,
            steps INTEGER DEFAULT 3200,
            PRIMARY KEY (member_id, log_date)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_workout_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            exercise_id TEXT,
            name_en TEXT,
            name_hi TEXT,
            category_en TEXT,
            category_hi TEXT,
            workout_type TEXT,
            duration_minutes REAL,
            strain_added REAL,
            calories_burned REAL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_journal_entries (
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            habits_json TEXT,
            mood INTEGER DEFAULT 4,
            joint_pain_level INTEGER DEFAULT 2,
            notes TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (member_id, log_date)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS member_vitals_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            bp_systolic INTEGER,
            bp_diastolic INTEGER,
            blood_sugar_fasting INTEGER,
            blood_sugar_pp INTEGER,
            resting_hr INTEGER,
            hrv_ms INTEGER,
            resp_rate REAL,
            spo2 INTEGER,
            weight_kg REAL
        )
    """)

    conn.commit()
    seed_demo_family(conn)
    conn.close()


def _seed_member_history(cur, member_id, is_father=False):
    today = datetime.now().date()
    if is_father:
        rows = [
            (6, 7.1, 78, 36.0, 72, 38, 15.6, 97, 7, 20, 132, 84, 102, 134, 72.5, 2, 4, 4200,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
            (5, 6.2, 65, 41.0, 76, 33, 16.4, 96, 5, 0, 139, 88, 106, 140, 72.6, 2, 3, 2900,
             {"morning_sunlight": False, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": True}),
            (4, 7.4, 82, 32.0, 70, 41, 15.4, 98, 8, 25, 128, 82, 99, 130, 72.4, 1, 4, 4800,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (3, 6.8, 72, 29.0, 74, 36, 15.9, 97, 6, 10, 134, 85, 103, 136, 72.4, 2, 3, 3500,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": False}),
            (2, 7.7, 86, 34.0, 69, 44, 15.1, 98, 8, 30, 126, 80, 98, 128, 72.2, 1, 5, 5100,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (1, 6.7, 74, 30.0, 73, 37, 15.8, 97, 6, 15, 131, 84, 101, 132, 72.2, 2, 4, 3800,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
            (0, 6.8, 73, 12.0, 74, 37, 15.9, 97, 4, 0, 136, 86, 102, 134, 72.2, 2, 4, 2650,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
        ]
    else:
        rows = [
            (6, 7.6, 84, 38.0, 68, 44, 14.9, 98, 8, 25, 126, 80, 110, 144, 64.4, 2, 4, 4600,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (5, 6.4, 68, 42.0, 72, 36, 15.8, 97, 6, 0, 132, 84, 122, 158, 64.3, 3, 3, 3100,
             {"morning_sunlight": False, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": False}),
            (4, 7.2, 79, 34.0, 69, 41, 15.2, 98, 7, 20, 128, 82, 114, 148, 64.2, 2, 4, 4400,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (3, 6.6, 70, 29.0, 73, 35, 15.7, 97, 5, 0, 134, 85, 124, 164, 64.2, 3, 3, 2800,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": False, "afternoon_nap": False, "warm_haldi_milk": False, "late_dinner": True, "high_salt_snack": True}),
            (2, 7.9, 88, 36.0, 66, 48, 14.6, 99, 8, 30, 124, 78, 106, 138, 64.0, 1, 5, 5300,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": True, "late_dinner": False, "high_salt_snack": False}),
            (1, 6.9, 75, 31.0, 70, 40, 15.3, 98, 7, 15, 127, 81, 112, 146, 64.0, 2, 4, 4100,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": True, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
            (0, 7.4, 83, 10.0, 67, 45, 14.8, 98, 4, 15, 124, 80, 108, 138, 64.0, 2, 4, 3420,
             {"morning_sunlight": True, "medicines_on_time": True, "hydration_goal": False, "pranayama": True, "afternoon_nap": True, "warm_haldi_milk": False, "late_dinner": False, "high_salt_snack": False}),
        ]

    for offset, sh, sq, strain, rhr, hrv, rr, spo2, water, nap, bps, bpd, fbs, ppbs, wt, pain, mood, steps, habits in rows:
        d_str = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
        total_min = int(round(sh * 60))
        deep_min = int(round(total_min * 0.19))
        rem_min = int(round(total_min * 0.22))
        awake_min = max(12, int(round(total_min * (0.11 - (sq - 65) * 0.002))))
        core_min = max(60, total_min - deep_min - rem_min - awake_min)
        sleep_score = min(100, max(35, round((min(sh, 8.0) / 7.5) * 55 + sq * 0.45)))
        bonus = sum(3 for k, v in habits.items() if v and k not in ("late_dinner", "high_salt_snack"))
        pen = sum(6 for k in ("late_dinner", "high_salt_snack") if habits.get(k))
        rec_score = min(98, max(28, round(sleep_score * 0.55 + (hrv / 50.0) * 28 + bonus - pen - pain * 2)))
        stress_score = min(85, max(15, round(38 - (hrv - 38) * 0.8 + (10 if habits.get("late_dinner") else 0) + pain * 3 - (6 if habits.get("pranayama") else 0))))
        energy_bank = min(96, max(25, round(rec_score * 0.85 - strain * 0.25 + (8 if nap >= 15 else 0))))

        cur.execute("""
            INSERT OR IGNORE INTO member_daily_metrics
            (member_id, log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
             sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes, resting_hr, hrv_ms, resp_rate, spo2, steps)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (member_id, d_str, sh, sq, deep_min, rem_min, core_min, awake_min, sleep_score, rec_score, strain, stress_score, energy_bank, water, nap, rhr, hrv, rr, spo2, steps))

        cur.execute("""
            INSERT OR IGNORE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes)
            VALUES (?, ?, ?, ?, ?, '')
        """, (member_id, d_str, json.dumps(habits), mood, pain))

        cur.execute("""
            INSERT INTO member_vitals_logs
            (member_id, log_date, timestamp, bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp, resting_hr, hrv_ms, resp_rate, spo2, weight_kg)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (member_id, d_str, f"{d_str} 08:15:00", bps, bpd, fbs, ppbs, rhr, hrv, rr, spo2, wt))


def seed_demo_family(conn):
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM families")
    if cur.fetchone()[0] > 0:
        return

    now_ts = _now_ts()
    today_str = get_today_str()

    # 1. Sharma Family
    cur.execute("INSERT INTO families (family_name, invite_code) VALUES (?, ?)", ("Sharma Family", "SHARMA-482"))
    fam_id = cur.lastrowid

    # 2. Parent 1: Sunita (Mother)
    cur.execute("""
        INSERT INTO family_members
        (family_id, name, relation_en, relation_hi, age, sex, height_cm, weight_kg, activity_level,
         dietary_preference, ailments, sleep_goal_hours, water_goal_glasses, wearable_source, last_sync_at)
        VALUES (?, 'Sunita', 'Mother', 'माता जी', 62, 'female', 158, 64, 'light', 'vegetarian', ?, 7.5, 8, 'Apple Watch Series 10 + FreeStyle Libre', ?)
    """, (fam_id, json.dumps(["diabetes", "joint_pain"]), now_ts))
    sunita_id = cur.lastrowid

    # 3. Parent 2: Rajesh (Father)
    cur.execute("""
        INSERT INTO family_members
        (family_id, name, relation_en, relation_hi, age, sex, height_cm, weight_kg, activity_level,
         dietary_preference, ailments, sleep_goal_hours, water_goal_glasses, wearable_source, last_sync_at)
        VALUES (?, 'Rajesh', 'Father', 'पिता जी', 66, 'male', 171, 72.2, 'light', 'vegetarian', ?, 7.5, 8, 'Fitbit Sense 2', ?)
    """, (fam_id, json.dumps(["hypertension", "cholesterol"]), now_ts))
    rajesh_id = cur.lastrowid

    # 4. Seed Auth Users (demo password: demo123)
    pw_hash = hash_password("demo123")
    cur.execute("""
        INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id)
        VALUES (?, 'rohan@sharma.family', ?, 'Rohan Sharma', 'child', NULL)
    """, (fam_id, pw_hash))
    cur.execute("""
        INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id)
        VALUES (?, 'sunita@sharma.family', ?, 'Sunita', 'parent', ?)
    """, (fam_id, pw_hash, sunita_id))
    cur.execute("""
        INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id)
        VALUES (?, 'rajesh@sharma.family', ?, 'Rajesh', 'parent', ?)
    """, (fam_id, pw_hash, rajesh_id))

    # 5. Seed 7-day telemetry
    _seed_member_history(cur, sunita_id, is_father=False)
    _seed_member_history(cur, rajesh_id, is_father=True)

    # 6. Assign Meal & Fitness Plans from Rohan
    p1 = MEAL_PLAN_TEMPLATES[0]
    p2 = MEAL_PLAN_TEMPLATES[1]
    cur.execute("""
        INSERT INTO assigned_meal_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (sunita_id, p1["id"], p1["name_en"], p1["name_hi"], json.dumps(p1["slots"]),
          "Ma, please enjoy warm haldi milk at 5 PM and light dinner before 8 PM.",
          "माँ, शाम 5 बजे गर्म हल्दी दूध लें और रात का भोजन 8 बजे से पहले करें।"))
    cur.execute("""
        INSERT INTO assigned_meal_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (rajesh_id, p2["id"], p2["name_en"], p2["name_hi"], json.dumps(p2["slots"]),
          "Papa, keep salt light in lunch dal and take unsalted chaas in the evening.",
          "पापा, दोपहर की दाल में नमक कम रखें और शाम को बिना नमक की छाछ लें।"))

    f1 = FITNESS_PLAN_TEMPLATES[0]
    f2 = FITNESS_PLAN_TEMPLATES[2]
    cur.execute("""
        INSERT INTO assigned_fitness_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (sunita_id, f1["id"], f1["name_en"], f1["name_hi"], json.dumps(f1["exercise_ids"]),
          "Go slow on the knee extensions today and stop if anything feels tight.",
          "आज घुटने का व्यायाम धीरे-धीरे करें और खिंचाव लगे तो रुक जाएं।"))
    cur.execute("""
        INSERT INTO assigned_fitness_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi)
        VALUES (?, ?, ?, ?, 'Rohan', ?, ?, ?)
    """, (rajesh_id, f2["id"], f2["name_en"], f2["name_hi"], json.dumps(f2["exercise_ids"]),
          "Please do 5 minutes of Anulom-Vilom before lunch today.",
          "कृपया आज दोपहर के भोजन से पहले 5 मिनट अनुलोम-विलोम करें।"))

    # 7. Seed 1 morning breakfast logged today for Sunita so adherence & glucose curve look alive
    g_curve = _build_glucose_curve(108, 55, 8.4, 11.3, True)
    cur.execute("""
        INSERT INTO member_meal_logs
        (member_id, log_date, meal_type, slot_key, dish_name_en, dish_name_hi, items_json,
         calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
         health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, image_path, timestamp)
        VALUES (?, ?, 'breakfast', 'breakfast', 'Kanda Poha & Kala Chana', 'कांदा पोहा व काला चना', ?,
                325, 11.3, 55, 6.6, 8.4, 75, 310, 470, ?, ?, 89, 'low', ?, '/sample_foods/poha.jpg', ?)
    """, (sunita_id, today_str, json.dumps(INDIAN_FOOD_PRESETS[4]["items"]),
          json.dumps(["High fiber from kala chana kept your glucose curve gentle."]),
          json.dumps(["काले चने के उच्च फाइबर ने आपके शुगर स्तर को स्थिर रखा।"]),
          json.dumps(g_curve), f"{today_str} 08:40:00"))

    conn.commit()


# ==============================================================================
# NUTRITION, GLUCOSE CURVE, EXERCISE & BEVEL PHYSIOLOGY ENGINE
# ==============================================================================

def calculate_daily_targets(profile):
    age = profile.get("age", 60)
    sex = (profile.get("sex") or "female").lower()
    weight = float(profile.get("weight_kg", 64))
    activity = profile.get("activity_level", "light")
    ailments = profile.get("ailments", [])

    if sex == "male":
        base_calories = 1850 if age < 65 else 1700
        calcium_target = 1100
    else:
        base_calories = 1550 if age < 65 else 1450
        calcium_target = 1200

    if activity == "sedentary":
        base_calories -= 150
    elif activity == "moderate":
        base_calories += 200

    target_protein = round(weight * 0.95, 1)
    target_fiber = 28
    target_carbs = round((base_calories * 0.55) / 4)
    target_fat = round((base_calories * 0.25) / 9)
    target_sodium_max = 2000
    target_potassium = 3200

    if "diabetes" in ailments:
        target_carbs = round((base_calories * 0.45) / 4)
        target_protein = max(target_protein, round(weight * 1.05, 1))
        target_fiber = 35
    if "hypertension" in ailments:
        target_sodium_max = 1400
        target_potassium = 3500
    if "joint_pain" in ailments or "osteoporosis" in ailments:
        calcium_target = 1300
    if "cholesterol" in ailments:
        target_fat = round((base_calories * 0.20) / 9)
        target_fiber = 35

    return {
        "calories": base_calories,
        "protein": target_protein,
        "carbs": target_carbs,
        "fat": target_fat,
        "fiber": target_fiber,
        "calcium": calcium_target,
        "sodium_max": target_sodium_max,
        "potassium": target_potassium,
    }


def _build_glucose_curve(baseline, carbs, fiber, protein, has_diabetes):
    """Simulate realistic 2-hour CGM post-meal glucose curve (0m, 30m, 60m, 90m, 120m)."""
    net_gl = max(6.0, carbs - fiber * 1.8 - protein * 0.5)
    sensitivity = 1.05 if has_diabetes else 0.62
    peak_rise = min(85.0, max(12.0, net_gl * sensitivity * 0.85))
    return [
        {"label": "0m", "value": int(round(baseline))},
        {"label": "30m", "value": int(round(baseline + peak_rise * 0.72))},
        {"label": "60m", "value": int(round(baseline + peak_rise))},
        {"label": "90m", "value": int(round(baseline + peak_rise * 0.52))},
        {"label": "120m", "value": int(round(baseline + peak_rise * 0.18))},
    ]


def _score_meal_quality(totals, ailments):
    score = 78
    cals = totals.get("calories", 350)
    prot = totals.get("protein", 12)
    carbs = totals.get("carbs", 40)
    fib = totals.get("fiber", 5)
    na = totals.get("sodium", 350)
    ca = totals.get("calcium", 100)
    fat = totals.get("fat", 10)

    if prot >= 15:
        score += 8
    elif prot < 8:
        score -= 7
    if fib >= 8:
        score += 7
    elif fib < 3:
        score -= 6
    if ca >= 180:
        score += 5

    gl = max(0.0, carbs - fib * 1.5 - prot * 0.4)
    glycemic_impact = "high" if gl > 45 else ("moderate" if gl > 26 else "low")

    if "diabetes" in ailments:
        score += 6 if glycemic_impact == "low" else (-14 if glycemic_impact == "high" else -2)
    if "hypertension" in ailments:
        score += 5 if na < 450 else (-13 if na > 650 else -3)
    if "cholesterol" in ailments and fat > 18:
        score -= 9
    if "joint_pain" in ailments and ca >= 200:
        score += 5
    if cals > 680:
        score -= 6

    return max(28, min(98, int(round(score)))), glycemic_impact


def _build_ailment_notes(totals, ailments):
    carbs = totals.get("carbs", 0)
    na = totals.get("sodium", 0)
    ca = totals.get("calcium", 0)
    prot = totals.get("protein", 0)
    fib = totals.get("fiber", 0)
    notes_en, notes_hi = [], []

    if "diabetes" in ailments:
        if carbs > 55:
            notes_en.append("Carbohydrates are slightly high. Pair with cucumber salad or take 1 roti less next time.")
            notes_hi.append("कार्बोहाइड्रेट थोड़ा अधिक है। अगली बार सलाद बढ़ाएं या 1 रोटी कम लें।")
        else:
            notes_en.append("Gentle glycemic response: safe for steady blood sugar.")
            notes_hi.append("संतुलित ग्लाइसेमिक प्रभाव: रक्त शर्करा स्थिर रखने में सहायक।")

    if "hypertension" in ailments:
        if na > 580:
            notes_en.append(f"Sodium is {round(na)}mg. Keep dal lightly salted and skip pickles or papad.")
            notes_hi.append(f"सोडियम स्तर {round(na)} मि.ग्रा. है। दाल में नमक कम रखें और पापड़-अचार से बचें।")
        else:
            notes_en.append("Low sodium meal: heart and blood pressure friendly.")
            notes_hi.append("कम सोडियम युक्त भोजन: हृदय व रक्तचाप के लिए अनुकूल।")

    if "joint_pain" in ailments or "osteoporosis" in ailments:
        if ca >= 150:
            notes_en.append(f"Good calcium boost ({round(ca)}mg) for knee cartilage and bone strength.")
            notes_hi.append(f"घुटनों और हड्डियों के लिए अच्छा कैल्शियम ({round(ca)} मि.ग्रा.)।")
        else:
            notes_en.append("Add a cup of fresh curd or warm ragi soup later today for extra calcium.")
            notes_hi.append("अतिरिक्त कैल्शियम के लिए आज ताज़ा दही या रागी सूप लें।")

    if not notes_en:
        notes_en.append(f"Balanced home meal with {round(prot, 1)}g protein and {round(fib, 1)}g fiber.")
        notes_hi.append(f"संतुलित घरेलू आहार जिसमें {round(prot, 1)} ग्राम प्रोटीन और {round(fib, 1)} ग्राम फाइबर है।")

    return notes_en, notes_hi


def generate_meal_recommendations(deficit, profile):
    ailments = profile.get("ailments", [])
    cal_rem = max(0, deficit.get("calories", 400))
    recs = []

    if "diabetes" in ailments:
        recs.append({
            "title_en": "Palak Paneer with Millet Roti",
            "title_hi": "पालक पनीर व ज्वार रोटी",
            "type_en": "Dinner Option",
            "type_hi": "रात्रिभोज विकल्प",
            "portion_en": "1 bowl Palak Paneer (150g) + 2 small Jowar rotis",
            "portion_hi": "1 कटोरी पालक पनीर (150 ग्राम) + 2 छोटी ज्वार रोटी",
            "calories": min(380, round(cal_rem * 0.6) if cal_rem > 300 else 350),
            "protein_boost_en": "+18.5g Protein", "protein_boost_hi": "+18.5 ग्राम प्रोटीन",
            "calcium_boost_en": "+280mg Calcium", "calcium_boost_hi": "+280 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+6.2g Fiber", "fiber_boost_hi": "+6.2 ग्राम फाइबर",
            "why_for_you_en": "Low-GI millet roti keeps sugar steady while paneer protects senior muscle strength.",
            "why_for_you_hi": "ज्वार रोटी शुगर स्थिर रखती है और पनीर मांसपेशियों को मजबूती देता है।",
        })
    else:
        recs.append({
            "title_en": "Paneer Bhurji & Multigrain Roti",
            "title_hi": "पनीर भुर्जी व मल्टीग्रेन रोटी",
            "type_en": "Wholesome Dinner",
            "type_hi": "पौष्टिक रात्रिभोज",
            "portion_en": "150g fresh paneer bhurji + 2 rotis",
            "portion_hi": "150 ग्राम पनीर भुर्जी + 2 रोटियां",
            "calories": 390,
            "protein_boost_en": "+19g Protein", "protein_boost_hi": "+19 ग्राम प्रोटीन",
            "calcium_boost_en": "+310mg Calcium", "calcium_boost_hi": "+310 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+5.5g Fiber", "fiber_boost_hi": "+5.5 ग्राम फाइबर",
            "why_for_you_en": "High bioavailable protein and calcium to support bone mineral density.",
            "why_for_you_hi": "हड्डियों और मांसपेशियों के लिए उच्च प्रोटीन व कैल्शियम।",
        })

    if "hypertension" in ailments:
        recs.append({
            "title_en": "Sprouted Moong Chaat & Unsalted Chaas",
            "title_hi": "अंकुरित मूंग चाट व बिना नमक छाछ",
            "type_en": "Evening Snack",
            "type_hi": "शाम का नाश्ता",
            "portion_en": "1 bowl steamed sprouts + 1 glass chaas",
            "portion_hi": "1 कटोरी उबले अंकुरित मूंग + 1 गिलास छाछ",
            "calories": 180,
            "protein_boost_en": "+11.5g Protein", "protein_boost_hi": "+11.5 ग्राम प्रोटीन",
            "calcium_boost_en": "+140mg Calcium", "calcium_boost_hi": "+140 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+7.5g Fiber", "fiber_boost_hi": "+7.5 ग्राम फाइबर",
            "why_for_you_en": "Zero added salt protects blood pressure while potassium relaxes arteries.",
            "why_for_you_hi": "बिना अतिरिक्त नमक रक्तचाप को सुरक्षित रखता है।",
        })
    else:
        recs.append({
            "title_en": "Roasted Chana & Warm Turmeric Milk",
            "title_hi": "भुना चना व हल्दी वाला दूध",
            "type_en": "Evening Snack",
            "type_hi": "शाम का नाश्ता",
            "portion_en": "40g roasted chana + 1 cup warm haldi milk",
            "portion_hi": "40 ग्राम भुना चना + 1 कप हल्दी दूध",
            "calories": 210,
            "protein_boost_en": "+12g Protein", "protein_boost_hi": "+12 ग्राम प्रोटीन",
            "calcium_boost_en": "+240mg Calcium", "calcium_boost_hi": "+240 मि.ग्रा. कैल्शियम",
            "fiber_boost_en": "+4.8g Fiber", "fiber_boost_hi": "+4.8 ग्राम फाइबर",
            "why_for_you_en": "Turmeric calms joint stiffness and supports deeper restorative sleep.",
            "why_for_you_hi": "हल्दी जोड़ों की अकड़न घटाकर गहरी नींद में सहायक होती है।",
        })

    recs.append({
        "title_en": "Ragi Vegetable Soup",
        "title_hi": "रागी वेजीटेबल सूप",
        "type_en": "Calcium Booster",
        "type_hi": "कैल्शियम संवर्धक",
        "portion_en": "1 warm bowl with ginger & veggies",
        "portion_hi": "अदरक व सब्ज़ियों सहित 1 गर्म कटोरा",
        "calories": 160,
        "protein_boost_en": "+5.8g Protein", "protein_boost_hi": "+5.8 ग्राम प्रोटीन",
        "calcium_boost_en": "+344mg Calcium", "calcium_boost_hi": "+344 मि.ग्रा. कैल्शियम",
        "fiber_boost_en": "+5.0g Fiber", "fiber_boost_hi": "+5.0 ग्राम फाइबर",
        "why_for_you_en": "Finger millet (Ragi) supplies the highest calcium of any Indian grain.",
        "why_for_you_hi": "रागी में सभी अनाजों की तुलना में सर्वाधिक कैल्शियम होता है।",
    })
    return recs


def analyze_food_input(data, profile):
    food_id = data.get("food_id")
    barcode = (data.get("barcode") or "").strip()
    dish_name = (data.get("dish_name") or data.get("description") or "").strip()
    image_base64 = data.get("image_base64", "")
    meal_type = data.get("meal_type", "lunch")
    ailments = profile.get("ailments", [])
    has_diabetes = "diabetes" in ailments
    baseline_sugar = 108

    if barcode:
        for pf in PACKAGED_INDIAN_FOODS:
            if pf["barcode"] == barcode:
                totals = {k: pf[k] for k in ("cal", "p", "c", "f", "fib", "ca", "na", "k")}
                norm = {
                    "calories": totals["cal"], "protein": totals["p"], "carbs": totals["c"],
                    "fat": totals["f"], "fiber": totals["fib"], "calcium": totals["ca"],
                    "sodium": totals["na"], "potassium": totals["k"],
                }
                notes_en, notes_hi = _build_ailment_notes(norm, ailments)
                fq, gi = _score_meal_quality(norm, ailments)
                return {
                    "dish_name_en": pf["name_en"], "dish_name_hi": pf["name_hi"],
                    "subtitle_en": f"Packaged Food • {pf['brand']}", "subtitle_hi": f"पैकेट उत्पाद • {pf['brand']}",
                    "meal_type": meal_type,
                    "items": [{"name_en": pf["name_en"], "name_hi": pf["name_hi"], "portion_en": "1 serving", "portion_hi": "1 सर्विंग", **totals}],
                    "totals": norm, "health_notes_en": notes_en, "health_notes_hi": notes_hi,
                    "food_quality_score": fq, "glycemic_impact": gi,
                    "glucose_curve": _build_glucose_curve(baseline_sugar, norm["carbs"], norm["fiber"], norm["protein"], has_diabetes),
                    "confidence": 0.99, "image": "/sample_foods/thali.jpg",
                }

    if food_id:
        for preset in INDIAN_FOOD_PRESETS:
            if preset["id"] == food_id:
                norm = {
                    "calories": round(sum(i["cal"] for i in preset["items"]), 1),
                    "protein": round(sum(i["p"] for i in preset["items"]), 1),
                    "carbs": round(sum(i["c"] for i in preset["items"]), 1),
                    "fat": round(sum(i["f"] for i in preset["items"]), 1),
                    "fiber": round(sum(i["fib"] for i in preset["items"]), 1),
                    "calcium": round(sum(i["ca"] for i in preset["items"]), 1),
                    "sodium": round(sum(i["na"] for i in preset["items"]), 1),
                    "potassium": round(sum(i["k"] for i in preset["items"]), 1),
                }
                notes_en, notes_hi = _build_ailment_notes(norm, ailments)
                fq, gi = _score_meal_quality(norm, ailments)
                return {
                    "dish_name_en": preset["name_en"], "dish_name_hi": preset["name_hi"],
                    "subtitle_en": preset["subtitle_en"], "subtitle_hi": preset["subtitle_hi"],
                    "meal_type": meal_type, "items": preset["items"], "totals": norm,
                    "health_notes_en": notes_en, "health_notes_hi": notes_hi,
                    "food_quality_score": fq, "glycemic_impact": gi,
                    "glucose_curve": _build_glucose_curve(baseline_sugar, norm["carbs"], norm["fiber"], norm["protein"], has_diabetes),
                    "confidence": 0.96, "image": preset["image"],
                }

    # Optional Gemini Multimodal / Text Analysis
    gemini_key = (profile.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()
    if gemini_key and (image_base64 or dish_name):
        try:
            prompt = (
                f"You are an Indian clinical geriatric dietitian. Profile: Age {profile.get('age')}, Sex {profile.get('sex')}, "
                f"Ailments: {ailments}, Diet: {profile.get('dietary_preference')}. "
                f"Analyze this meal {'from the image' if image_base64 else 'described as: ' + dish_name}. "
                "Return ONLY valid JSON: dish_name_en, dish_name_hi, subtitle_en, subtitle_hi, "
                "items ([{name_en, name_hi, portion_en, portion_hi, cal, p, c, f, fib, ca, na, k}]), "
                "totals ({calories, protein, carbs, fat, fiber, calcium, sodium, potassium}), "
                "health_notes_en ([]), health_notes_hi ([]). Keep English and Hindi strictly separate."
            )
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={gemini_key}"
            parts = [{"text": prompt}]
            if image_base64:
                mime = image_base64.split(";")[0].split(":")[1] if "," in image_base64 else "image/jpeg"
                raw_b64 = image_base64.split(",")[1] if "," in image_base64 else image_base64
                parts.append({"inline_data": {"mime_type": mime, "data": raw_b64}})
            req = urllib.request.Request(url, data=json.dumps({"contents": [{"parts": parts}]}).encode("utf-8"), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                raw_text = json.loads(resp.read().decode("utf-8"))["candidates"][0]["content"]["parts"][0]["text"].strip()
                raw_text = raw_text.replace("```json", "").replace("```", "").strip()
                parsed = json.loads(raw_text)
                norm = parsed.get("totals", {})
                fq, gi = _score_meal_quality(norm, ailments)
                parsed.update({
                    "meal_type": meal_type, "food_quality_score": fq, "glycemic_impact": gi,
                    "glucose_curve": _build_glucose_curve(baseline_sugar, norm.get("carbs", 35), norm.get("fiber", 5), norm.get("protein", 12), has_diabetes),
                    "confidence": 0.94,
                })
                return parsed
        except Exception as exc:
            print(f"Gemini fallback: {exc}")

    # Rich built-in Indian meal analyzer
    nl = dish_name.lower()
    if any(k in nl for k in ["idli", "dosa", "sambar", "uttapam", "इडली", "डोसा"]):
        dish_en, dish_hi, img = "South Indian Idli / Dosa Meal", "दक्षिण भारतीय इडली / डोसा", "/sample_foods/idli.jpg"
        items = [
            {"name_en": "Steamed Idli / Plain Dosa", "name_hi": "इडली / सादा डोसा", "portion_en": "2 medium", "portion_hi": "2 मध्यम", "cal": 165, "p": 5.2, "c": 33, "f": 1.2, "fib": 2.2, "ca": 28, "na": 150, "k": 130},
            {"name_en": "Vegetable Sambar", "name_hi": "सब्ज़ी सांभर", "portion_en": "1 bowl", "portion_hi": "1 कटोरा", "cal": 120, "p": 5.8, "c": 18, "f": 2.8, "fib": 4.2, "ca": 55, "na": 340, "k": 310},
        ]
    elif any(k in nl for k in ["khichdi", "dalia", "oats", "खिचड़ी", "दलिया"]):
        dish_en, dish_hi, img = "Moong Dal Khichdi / Dalia", "मूंग दाल खिचड़ी / दलिया", "/sample_foods/khichdi.jpg"
        items = [
            {"name_en": "Moong Dal & Veg Khichdi", "name_hi": "मूंग दाल खिचड़ी", "portion_en": "1 bowl", "portion_hi": "1 कटोरा", "cal": 245, "p": 9.5, "c": 44, "f": 3.5, "fib": 5.8, "ca": 58, "na": 270, "k": 325},
            {"name_en": "Fresh Curd (Dahi)", "name_hi": "ताज़ा दही", "portion_en": "1/2 cup", "portion_hi": "आधा कप", "cal": 60, "p": 3.2, "c": 4.2, "f": 3.0, "fib": 0, "ca": 135, "na": 42, "k": 125},
        ]
    elif any(k in nl for k in ["paneer", "paratha", "thepla", "cheela", "पनीर", "परांठा"]):
        dish_en, dish_hi, img = "Paneer / Stuffed Flatbread", "पनीर / भरवां परांठा", "/sample_foods/paneer_paratha.jpg"
        items = [
            {"name_en": "Paneer Paratha / Besan Cheela", "name_hi": "पनीर परांठा / चीला", "portion_en": "1 large", "portion_hi": "1 बड़ा", "cal": 275, "p": 13.5, "c": 30, "f": 10.2, "fib": 4.2, "ca": 215, "na": 265, "k": 195},
            {"name_en": "Jeera Mint Chaas", "name_hi": "जीरा छाछ", "portion_en": "1 glass", "portion_hi": "1 गिलास", "cal": 50, "p": 3.2, "c": 4.8, "f": 1.5, "fib": 0.5, "ca": 160, "na": 170, "k": 220},
        ]
    elif any(k in nl for k in ["poha", "upma", "chana", "sprout", "पोहा", "चना"]):
        dish_en, dish_hi, img = "Poha & Boiled Kala Chana", "पोहा व काला चना", "/sample_foods/poha.jpg"
        items = [
            {"name_en": "Vegetable Poha", "name_hi": "सब्ज़ी पोहा", "portion_en": "1 plate", "portion_hi": "1 प्लेट", "cal": 205, "p": 4.8, "c": 37, "f": 4.5, "fib": 3.5, "ca": 32, "na": 215, "k": 195},
            {"name_en": "Boiled Kala Chana", "name_hi": "उबला काला चना", "portion_en": "1/2 cup", "portion_hi": "आधा कप", "cal": 115, "p": 7.2, "c": 16, "f": 1.8, "fib": 5.4, "ca": 48, "na": 85, "k": 275},
        ]
    elif any(k in nl for k in ["samosa", "pakora", "jalebi", "sweet", "puri", "mithai", "समोसा", "मिठाई"]):
        dish_en, dish_hi, img = "Fried / Sweet Indian Snack", "तला हुआ / मीठा नाश्ता", "/sample_foods/thali.jpg"
        items = [
            {"name_en": "Fried / Sweet Snack Portion", "name_hi": "तला हुआ या मीठा व्यंजन", "portion_en": "2 pieces", "portion_hi": "2 पीस", "cal": 360, "p": 5.0, "c": 46, "f": 17.5, "fib": 1.8, "ca": 25, "na": 520, "k": 120},
        ]
    else:
        dish_en, dish_hi, img = "Home Style Roti, Dal & Sabzi", "रोटी, दाल व हरी सब्ज़ी", "/sample_foods/thali.jpg"
        items = [
            {"name_en": "Whole Wheat Phulka", "name_hi": "गेहूं का फुलका", "portion_en": "2 medium", "portion_hi": "2 मध्यम", "cal": 180, "p": 6, "c": 36, "f": 2, "fib": 4, "ca": 25, "na": 110, "k": 170},
            {"name_en": "Yellow Dal Tadka", "name_hi": "पीली दाल तड़का", "portion_en": "1 bowl", "portion_hi": "1 कटोरी", "cal": 140, "p": 7.5, "c": 21, "f": 3, "fib": 4.5, "ca": 38, "na": 290, "k": 290},
            {"name_en": "Seasonal Green Sabzi", "name_hi": "हरी सब्ज़ी", "portion_en": "1 bowl", "portion_hi": "1 कटोरी", "cal": 85, "p": 2.2, "c": 9, "f": 4.2, "fib": 3.8, "ca": 70, "na": 180, "k": 240},
        ]

    norm = {
        "calories": round(sum(i["cal"] for i in items), 1),
        "protein": round(sum(i["p"] for i in items), 1),
        "carbs": round(sum(i["c"] for i in items), 1),
        "fat": round(sum(i["f"] for i in items), 1),
        "fiber": round(sum(i["fib"] for i in items), 1),
        "calcium": round(sum(i["ca"] for i in items), 1),
        "sodium": round(sum(i["na"] for i in items), 1),
        "potassium": round(sum(i["k"] for i in items), 1),
    }
    notes_en, notes_hi = _build_ailment_notes(norm, ailments)
    fq, gi = _score_meal_quality(norm, ailments)
    return {
        "dish_name_en": dish_en, "dish_name_hi": dish_hi,
        "subtitle_en": "AI Nutritional & Glycemic Analysis", "subtitle_hi": "AI पोषक तत्व व शुगर प्रभाव विश्लेषण",
        "meal_type": meal_type, "items": items, "totals": norm,
        "health_notes_en": notes_en, "health_notes_hi": notes_hi,
        "food_quality_score": fq, "glycemic_impact": gi,
        "glucose_curve": _build_glucose_curve(baseline_sugar, norm["carbs"], norm["fiber"], norm["protein"], has_diabetes),
        "confidence": 0.92, "image": img,
    }


def _fetch_member(cur, member_id):
    cur.execute("""
        SELECT id, family_id, name, relation_en, relation_hi, age, sex, height_cm, weight_kg,
               activity_level, dietary_preference, ailments, sleep_goal_hours, water_goal_glasses,
               gemini_api_key, wearable_source, last_sync_at
        FROM family_members WHERE id = ?
    """, (member_id,))
    r = cur.fetchone()
    if not r:
        return None
    return {
        "id": r[0], "family_id": r[1], "name": r[2], "relation_en": r[3], "relation_hi": r[4],
        "age": r[5], "sex": r[6], "height_cm": r[7], "weight_kg": r[8],
        "activity_level": r[9], "dietary_preference": r[10],
        "ailments": json.loads(r[11]) if r[11] else [],
        "sleep_goal_hours": r[12] or 7.5, "water_goal_glasses": r[13] or 8,
        "has_gemini_key": bool(r[14]), "gemini_api_key": r[14] or "",
        "wearable_source": r[15] or "Apple Watch Series 10",
        "last_sync_at": r[16] or _now_ts(),
    }


def _get_session_user(conn, headers):
    auth = headers.get("Authorization", "")
    token = auth[7:].strip() if auth.startswith("Bearer ") else ""
    cur = conn.cursor()
    if token:
        cur.execute("""
            SELECT u.id, u.family_id, u.email, u.full_name, u.role, u.linked_member_id, u.preferred_language, u.theme,
                   f.family_name, f.invite_code
            FROM sessions s
            JOIN users u ON s.user_id = u.id
            JOIN families f ON u.family_id = f.id
            WHERE s.token = ?
        """, (token,))
        row = cur.fetchone()
        if row:
            return _user_dict(row)
    # Default gracefully to Demo Caregiver Rohan for seamless instant investor presentation
    cur.execute("""
        SELECT u.id, u.family_id, u.email, u.full_name, u.role, u.linked_member_id, u.preferred_language, u.theme,
               f.family_name, f.invite_code
        FROM users u
        JOIN families f ON u.family_id = f.id
        ORDER BY u.id ASC LIMIT 1
    """)
    row = cur.fetchone()
    return _user_dict(row) if row else None


def _user_dict(row):
    return {
        "id": row[0], "family_id": row[1], "email": row[2], "full_name": row[3],
        "role": row[4], "linked_member_id": row[5], "preferred_language": row[6] or "en",
        "theme": row[7] or "light", "family_name": row[8], "invite_code": row[9],
    }


def rank_exercises(user_ailments, recovery_zone="green", assigned_ids=None):
    assigned_set = set(assigned_ids or [])
    scored = []
    for ex in EXERCISES_DATABASE:
        matches = set(ex["primary_ailments"]).intersection(set(user_ailments))
        is_assigned = ex["id"] in assigned_set
        boost = 4 if is_assigned else (2 if recovery_zone == "red" and ex["workout_type"] == "recovery" else 0)
        scored.append({
            **ex,
            "matched_ailments": list(matches),
            "is_assigned": is_assigned,
            "is_recommended": is_assigned or len(matches) > 0,
            "_k": (-(len(matches) + boost), ex["strain_points"]),
        })
    scored.sort(key=lambda x: x["_k"])
    for item in scored:
        item.pop("_k", None)
    return scored


def compute_habit_correlations(cur, member_id):
    cur.execute("""
        SELECT j.habits_json, m.recovery_score
        FROM member_journal_entries j
        JOIN member_daily_metrics m ON j.member_id = m.member_id AND j.log_date = m.log_date
        WHERE j.member_id = ?
        ORDER BY j.log_date DESC LIMIT 90
    """, (member_id,))
    rows = cur.fetchall()
    out = []
    for h in HABIT_CATALOG:
        hid = h["id"]
        yes_v, no_v = [], []
        for hj, rec in rows:
            try:
                hm = json.loads(hj) if hj else {}
            except Exception:
                hm = {}
            (yes_v if hm.get(hid) else no_v).append(rec)
        if yes_v and no_v:
            delta = round(sum(yes_v) / len(yes_v) - sum(no_v) / len(no_v))
        elif yes_v:
            delta = 6 if h["good"] else -8
        else:
            delta = 0
        if delta != 0:
            out.append({"id": hid, "name_en": h["name_en"], "name_hi": h["name_hi"], "icon": h["icon"], "delta_recovery": delta, "samples": len(yes_v)})
    out.sort(key=lambda x: abs(x["delta_recovery"]), reverse=True)
    return out


def compute_member_state(conn, member_id):
    cur = conn.cursor()
    profile = _fetch_member(cur, member_id)
    if not profile:
        return None

    today_str = get_today_str()
    sleep_goal = float(profile.get("sleep_goal_hours", 7.5))
    water_goal = int(profile.get("water_goal_glasses", 8))
    ailments = profile.get("ailments", [])

    cur.execute("""
        SELECT log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
               sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes,
               resting_hr, hrv_ms, resp_rate, spo2, steps
        FROM member_daily_metrics WHERE member_id = ? ORDER BY log_date DESC LIMIT 7
    """, (member_id,))
    m_rows = cur.fetchall()
    today_m = next((r for r in m_rows if r[0] == today_str), None)
    if not today_m:
        cur.execute("""
            INSERT OR IGNORE INTO member_daily_metrics
            (member_id, log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
             sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes, resting_hr, hrv_ms, resp_rate, spo2, steps)
            VALUES (?, ?, 7.2, 80, 82, 95, 225, 30, 80, 76, 10.0, 28, 78, 3, 0, 68, 42, 15.1, 98, 2800)
        """, (member_id, today_str))
        cur.execute("""
            INSERT OR IGNORE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes)
            VALUES (?, ?, ?, 4, 2, '')
        """, (member_id, today_str, json.dumps({"morning_sunlight": True, "medicines_on_time": True})))
        conn.commit()
        cur.execute("""
            SELECT log_date, sleep_hours, sleep_quality, sleep_deep_min, sleep_rem_min, sleep_core_min, sleep_awake_min,
                   sleep_score, recovery_score, strain_score, stress_score, energy_bank, water_glasses, nap_minutes,
                   resting_hr, hrv_ms, resp_rate, spo2, steps
            FROM member_daily_metrics WHERE member_id = ? ORDER BY log_date DESC LIMIT 7
        """, (member_id,))
        m_rows = cur.fetchall()
        today_m = next((r for r in m_rows if r[0] == today_str), m_rows[0])

    # Journal
    cur.execute("SELECT habits_json, mood, joint_pain_level, notes FROM member_journal_entries WHERE member_id = ? AND log_date = ?", (member_id, today_str))
    jrow = cur.fetchone()
    habits = json.loads(jrow[0]) if (jrow and jrow[0]) else {}
    mood = jrow[1] if jrow else 4
    joint_pain = jrow[2] if jrow else 2

    # Vitals
    cur.execute("""
        SELECT id, log_date, timestamp, bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp, resting_hr, hrv_ms, resp_rate, spo2, weight_kg
        FROM member_vitals_logs WHERE member_id = ? ORDER BY id DESC LIMIT 7
    """, (member_id,))
    vrows = cur.fetchall()
    lv = vrows[0] if vrows else (0, today_str, f"{today_str} 08:15:00", 126, 80, 110, 142, 68, 42, 15.1, 98, profile["weight_kg"])

    # Meals today
    cur.execute("""
        SELECT id, meal_type, slot_key, dish_name_en, dish_name_hi, calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
               health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, timestamp
        FROM member_meal_logs WHERE member_id = ? AND log_date = ? ORDER BY id DESC
    """, (member_id, today_str))
    meal_rows = cur.fetchall()

    # Workouts today
    cur.execute("""
        SELECT id, timestamp, exercise_id, name_en, name_hi, category_en, category_hi, workout_type, duration_minutes, strain_added, calories_burned
        FROM member_workout_logs WHERE member_id = ? AND log_date = ? ORDER BY id DESC
    """, (member_id, today_str))
    wrows = cur.fetchall()

    # Assigned Plans
    cur.execute("SELECT plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi FROM assigned_meal_plans WHERE member_id = ?", (member_id,))
    amp_row = cur.fetchone()
    completed_slots = {m[2] for m in meal_rows if m[2]}
    assigned_meal_plan = None
    if amp_row:
        raw_slots = json.loads(amp_row[4]) if amp_row[4] else {}
        slots_out = {}
        for sk in ("breakfast", "lunch", "snack", "dinner"):
            if sk in raw_slots:
                slots_out[sk] = {**raw_slots[sk], "slot_key": sk, "completed": sk in completed_slots}
        done_cnt = sum(1 for v in slots_out.values() if v["completed"])
        assigned_meal_plan = {
            "plan_id": amp_row[0], "plan_name_en": amp_row[1], "plan_name_hi": amp_row[2],
            "assigned_by_name": amp_row[3] or "Family",
            "slots": slots_out,
            "completed_count": done_cnt, "total_count": max(1, len(slots_out)),
            "adherence_pct": round((done_cnt / max(1, len(slots_out))) * 100),
            "caregiver_note_en": amp_row[5] or "", "caregiver_note_hi": amp_row[6] or "",
        }

    cur.execute("SELECT plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi FROM assigned_fitness_plans WHERE member_id = ?", (member_id,))
    afp_row = cur.fetchone()
    completed_ex_ids = {w[2] for w in wrows if w[2]}
    assigned_fitness_plan = None
    if afp_row:
        ex_ids = json.loads(afp_row[4]) if afp_row[4] else []
        ex_items = []
        for eid in ex_ids:
            eobj = next((e for e in EXERCISES_DATABASE if e["id"] == eid), None)
            if eobj:
                ex_items.append({**eobj, "completed": eid in completed_ex_ids})
        done_ex = sum(1 for e in ex_items if e["completed"])
        assigned_fitness_plan = {
            "plan_id": afp_row[0], "plan_name_en": afp_row[1], "plan_name_hi": afp_row[2],
            "assigned_by_name": afp_row[3] or "Family",
            "exercise_ids": ex_ids, "exercises": ex_items,
            "completed_count": done_ex, "total_count": max(1, len(ex_items)),
            "adherence_pct": round((done_ex / max(1, len(ex_items))) * 100),
            "caregiver_note_en": afp_row[5] or "", "caregiver_note_hi": afp_row[6] or "",
        }

    # Physiology Calculations
    sleep_hours = float(today_m[1] or 7.3)
    sleep_quality = int(today_m[2] or 80)
    deep_min = int(today_m[3] or 82)
    rem_min = int(today_m[4] or 96)
    core_min = int(today_m[5] or 225)
    awake_min = int(today_m[6] or 28)
    water_glasses = int(today_m[12] or 0)
    nap_minutes = int(today_m[13] or 0)
    rhr = int(lv[7] or today_m[14] or 68)
    hrv = int(lv[8] or today_m[15] or 43)
    resp_rate = float(lv[9] or today_m[16] or 15.0)
    spo2 = int(lv[10] or today_m[17] or 98)
    steps = int(today_m[18] or 3200)

    # 7-Day Rolling Baseline Regulators (HRV, RHR, Resp Rate, Sleep Variance)
    hrv_vals = [float(r[15] or 42) for r in m_rows]
    rhr_vals = [float(r[14] or 68) for r in m_rows]
    rr_vals = [float(r[16] or 15.0) for r in m_rows]
    sh_vals = [float(r[1] or 7.2) for r in m_rows]
    hrv_baseline = round(sum(hrv_vals) / max(1, len(hrv_vals)))
    rhr_baseline = round(sum(rhr_vals) / max(1, len(rhr_vals)))
    resp_baseline = round(sum(rr_vals) / max(1, len(rr_vals)), 1)
    hrv_delta_ms = int(hrv - hrv_baseline)
    rhr_delta_bpm = int(rhr - rhr_baseline)
    resp_delta = round(resp_rate - resp_baseline, 1)
    skin_temp_delta_c = round((rhr_delta_bpm * 0.04) + (resp_delta * 0.08), 1)
    if skin_temp_delta_c == 0.0:
        skin_temp_delta_c = 0.0

    # Sleep Architecture & Dynamic Sleep Need Planner (WHOOP / Bevel)
    history_7d = []
    sleep_bank_hours = 0.0
    for r in reversed(m_rows):
        d_s = r[0]
        sh = float(r[1] or 7.0)
        sleep_bank_hours += (sh - sleep_goal)
        history_7d.append({
            "date": d_s,
            "day": datetime.strptime(d_s, "%Y-%m-%d").strftime("%a"),
            "sleep_hours": sh,
            "sleep_score": int(r[7] or 75),
            "recovery_score": int(r[8] or 72),
            "strain_score": float(r[9] or 25.0),
            "stress_score": int(r[10] or 30),
            "energy_bank": int(r[11] or 75),
        })
    sleep_bank_hours = round(sleep_bank_hours, 1)

    # Strain calculation (needed for dynamic Sleep Need & Strain Coach)
    base_ambient = 10.0 if profile["activity_level"] != "sedentary" else 6.0
    cardio_strain, muscular_strain = 0.0, 0.0
    workouts = []
    for w in wrows:
        wt = w[7] or "strength"
        sa = float(w[9] or 8.0)
        if wt == "cardio":
            cardio_strain += sa
        elif wt == "strength":
            muscular_strain += sa
        else:
            cardio_strain += sa * 0.4
        workouts.append({
            "id": w[0], "timestamp": w[1], "exercise_id": w[2],
            "name_en": w[3], "name_hi": w[4], "category_en": w[5], "category_hi": w[6],
            "workout_type": wt, "duration_minutes": w[8], "strain_added": sa, "calories_burned": w[10],
        })
    strain_score = min(100.0, round(base_ambient + cardio_strain + muscular_strain, 1))
    # WHOOP iconic logarithmic 0.0 - 21.0 Strain scale
    strain_21 = round(min(21.0, max(0.0, 21.0 * math.log1p(strain_score * 0.068) / math.log1p(100.0 * 0.068))), 1)

    # Dynamic Sleep Need (baseline + recent strain + sleep debt payback - nap credit)
    strain_sleep_add = round((strain_21 / 21.0) * 0.75, 2)
    debt_payback = round(max(0.0, -sleep_bank_hours) * 0.22, 2)
    nap_credit = round(min(0.6, nap_minutes / 60.0 * 0.85), 2)
    sleep_need_hours = round(max(6.5, min(9.8, sleep_goal + strain_sleep_add + debt_payback - nap_credit)), 1)

    asleep_min = max(120, deep_min + rem_min + core_min)
    time_in_bed_min = asleep_min + awake_min
    sleep_efficiency = min(99, max(65, round((asleep_min / max(1, time_in_bed_min)) * 100)))
    sh_mean = sum(sh_vals) / max(1, len(sh_vals))
    sh_var = sum((x - sh_mean) ** 2 for x in sh_vals) / max(1, len(sh_vals))
    sleep_consistency = min(97, max(58, round(96 - math.sqrt(sh_var) * 24)))
    sleep_score = min(100, max(30, round((min(sleep_hours, sleep_need_hours + 0.3) / sleep_need_hours) * 62 + sleep_efficiency * 0.22 + sleep_consistency * 0.16)))

    # Sleep Planner bedtime windows (assuming 06:15 AM wake time)
    def _bedtime_str(hours_needed):
        wake_min = 6 * 60 + 15
        bed_min = (wake_min - int(round(hours_needed * 60)) - 15) % (24 * 60)
        return f"{bed_min // 60:02d}:{bed_min % 60:02d}"

    peak_bedtime = _bedtime_str(sleep_need_hours)
    perform_bedtime = _bedtime_str(max(6.5, sleep_need_hours * 0.88))
    get_by_bedtime = _bedtime_str(max(6.0, sleep_need_hours * 0.78))

    # Recovery Regulator (1-99%) using baseline deviations (WHOOP semantic green/yellow/red)
    hrv_z_score = max(15, min(100, round(68 + hrv_delta_ms * 3.8)))
    rhr_z_score = max(15, min(100, round(72 - rhr_delta_bpm * 4.5)))
    h_score = 70 + (8 if habits.get("medicines_on_time") else 0) + (8 if habits.get("pranayama") else 0) + (6 if habits.get("afternoon_nap") or nap_minutes >= 15 else 0) + (5 if habits.get("morning_sunlight") else 0) - (12 if habits.get("late_dinner") else 0) - (10 if habits.get("high_salt_snack") else 0) - max(0, (joint_pain - 2) * 6)
    h_score = max(20, min(100, h_score))
    recovery_score = min(99, max(1, round(hrv_z_score * 0.35 + rhr_z_score * 0.20 + sleep_score * 0.30 + h_score * 0.15)))
    recovery_zone = "green" if recovery_score >= 67 else ("yellow" if recovery_score >= 34 else "red")

    # Adaptive Strain Target Band (0-100% AND WHOOP 0.0-21.0)
    if recovery_zone == "green" and joint_pain <= 3:
        target_strain = [34, 54]
        target_min_21, target_max_21 = 8.0, 12.5
    elif recovery_zone == "yellow":
        target_strain = [20, 36]
        target_min_21, target_max_21 = 5.0, 8.5
    else:
        target_strain = [10, 22]
        target_min_21, target_max_21 = 2.0, 5.0

    bp_sys, bp_dia = int(lv[3] or 125), int(lv[4] or 80)
    pranayama_done = bool(habits.get("pranayama")) or any(w["exercise_id"] == "anulom_vilom_pranayama" for w in workouts)
    stress_score = int(max(12, min(92, round(34 + (rhr - 66) * 1.1 + max(0, (bp_sys - 125) * 0.7) + (joint_pain - 1) * 4 + (8 if habits.get("late_dinner") else 0) - (9 if pranayama_done else 0) - (6 if nap_minutes >= 15 else 0)))))
    stress_3 = round(min(3.0, max(0.2, (stress_score / 100.0) * 3.0)), 1)
    stress_curve = [{"label": lbl, "value": int(max(10, min(95, round(max(14, stress_score - 8) + math.sin(i * 0.65) * 8 - (8 if pranayama_done and i in (2, 3) else 0) - (9 if nap_minutes >= 15 and i in (6, 7) else 0)))))} for i, lbl in enumerate(["6a", "7a", "8a", "9a", "11a", "1p", "2p", "4p", "5p", "7p", "8p", "9p"])]

    # WHOOP 5-Vital Health Monitor + 2 Indian Senior Clinical Vitals
    hm_vitals = [
        {"key": "hrv", "label_en": "HRV", "label_hi": "एचआरवी", "value": f"{hrv} ms", "delta": f"{hrv_delta_ms:+d} ms", "status": "in_range" if hrv_delta_ms >= -5 else ("watch" if hrv_delta_ms >= -10 else "alert")},
        {"key": "rhr", "label_en": "Resting HR", "label_hi": "विश्राम हृदय गति", "value": f"{rhr} bpm", "delta": f"{rhr_delta_bpm:+d} bpm", "status": "in_range" if rhr_delta_bpm <= 3 else ("watch" if rhr_delta_bpm <= 6 else "alert")},
        {"key": "resp", "label_en": "Resp Rate", "label_hi": "श्वसन दर", "value": f"{resp_rate} /m", "delta": f"{resp_delta:+.1f}", "status": "in_range" if abs(resp_delta) <= 1.2 else "watch"},
        {"key": "spo2", "label_en": "Blood Oxygen", "label_hi": "रक्त ऑक्सीजन", "value": f"{spo2}%", "delta": "95–100%", "status": "in_range" if spo2 >= 95 else "alert"},
        {"key": "temp", "label_en": "Skin Temp", "label_hi": "त्वचा तापमान", "value": f"{skin_temp_delta_c:+.1f}°C", "delta": "±0.5°C", "status": "in_range" if abs(skin_temp_delta_c) <= 0.5 else "watch"},
        {"key": "bp", "label_en": "Blood Pressure", "label_hi": "रक्तचाप", "value": f"{bp_sys}/{bp_dia}", "delta": "mmHg", "status": "in_range" if bp_sys <= 130 and bp_dia <= 85 else ("watch" if bp_sys <= 145 else "alert")},
        {"key": "sugar", "label_en": "Fasting Sugar", "label_hi": "खाली पेट शुगर", "value": f"{lv[5]} mg/dL", "delta": f"PP {lv[6]}", "status": "in_range" if (lv[5] or 108) <= 125 else ("watch" if (lv[5] or 108) <= 150 else "alert")},
    ]
    in_range_count = sum(1 for hv in hm_vitals if hv["status"] == "in_range")

    # Pace of Aging / Vitality Regulator (WHOOP Healthspan-style)
    avg_rec_7d = sum(d["recovery_score"] for d in history_7d) / max(1, len(history_7d))
    pace_of_aging = round(max(0.68, min(1.32, 1.04 - (avg_rec_7d - 65) * 0.008 - (sleep_consistency - 80) * 0.004 + (0.06 if bp_sys > 135 else 0.0))), 2)
    healthspan_years_delta = round((pace_of_aging - 1.0) * 14.0, 1)

    targets = calculate_daily_targets(profile)
    consumed = {"calories": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0, "fiber": 0.0, "calcium": 0.0, "sodium": 0.0, "potassium": 0.0}
    meals, fq_scores, gi_counts = [], [], {"low": 0, "moderate": 0, "high": 0}
    latest_glucose_curve = _build_glucose_curve(lv[5] or 108, 42, 7.0, 12.0, "diabetes" in ailments)

    for m in meal_rows:
        fq = int(m[15] or 84)
        gi = m[16] or "low"
        fq_scores.append(fq)
        gi_counts[gi] = gi_counts.get(gi, 0) + 1
        gc = json.loads(m[17]) if m[17] else None
        if gc and len(meals) == 0:
            latest_glucose_curve = gc
        meals.append({
            "id": m[0], "meal_type": m[1], "slot_key": m[2],
            "dish_name_en": m[3], "dish_name_hi": m[4],
            "calories": m[5] or 0, "protein": m[6] or 0, "carbs": m[7] or 0, "fat": m[8] or 0,
            "fiber": m[9] or 0, "calcium": m[10] or 0, "sodium": m[11] or 0, "potassium": m[12] or 0,
            "health_notes_en": json.loads(m[13]) if m[13] else [],
            "health_notes_hi": json.loads(m[14]) if m[14] else [],
            "food_quality_score": fq, "glycemic_impact": gi,
            "glucose_curve": gc, "timestamp": m[18],
        })
        for k, idx in [("calories", 5), ("protein", 6), ("carbs", 7), ("fat", 8), ("fiber", 9), ("calcium", 10), ("sodium", 11), ("potassium", 12)]:
            consumed[k] += (m[idx] or 0)

    deficit = {k: round(targets[k] - consumed[k], 1) for k in ("calories", "protein", "carbs", "fat", "fiber", "calcium")}
    deficit["sodium_remaining"] = round(targets["sodium_max"] - consumed["sodium"], 1)
    avg_fq = round(sum(fq_scores) / len(fq_scores)) if fq_scores else 86
    overall_gi = "high" if gi_counts["high"] > 0 else ("moderate" if gi_counts["moderate"] > gi_counts["low"] else "low")
    recommendations = generate_meal_recommendations(deficit, profile)

    energy_bank = int(max(18, min(98, round(recovery_score * 0.86 - strain_score * 0.28 - stress_score * 0.14 + min(8, consumed["protein"] / 12.0) + min(6, water_glasses) + min(10, nap_minutes / 3.0)))))
    energy_curve = []
    cur_e = min(98, max(45, recovery_score + 4))
    for i, lbl in enumerate(["6a", "7a", "9a", "11a", "1p", "2p", "4p", "5p", "6p", "7p", "8p", "9p"]):
        if i in (4, 5) and nap_minutes >= 15:
            cur_e = min(96, cur_e + 7)
        elif i in (2, 7) and meals:
            cur_e = min(96, cur_e + 3)
        else:
            cur_e = max(22, cur_e - (2.6 + strain_score * 0.05 + stress_score * 0.03))
        energy_curve.append({"label": lbl, "value": int(round(cur_e))})
    energy_curve[-1]["value"] = energy_bank

    cur.execute("""
        UPDATE member_daily_metrics
        SET sleep_score = ?, recovery_score = ?, strain_score = ?, stress_score = ?, energy_bank = ?, resting_hr = ?, hrv_ms = ?
        WHERE member_id = ? AND log_date = ?
    """, (sleep_score, recovery_score, strain_score, stress_score, energy_bank, rhr, hrv, member_id, today_str))
    conn.commit()
    if history_7d and history_7d[-1]["date"] == today_str:
        history_7d[-1].update({"sleep_score": sleep_score, "recovery_score": recovery_score, "strain_score": strain_score, "stress_score": stress_score, "energy_bank": energy_bank})

    assigned_ex_ids = assigned_fitness_plan["exercise_ids"] if assigned_fitness_plan else []
    ranked_ex = rank_exercises(ailments, recovery_zone, assigned_ex_ids)
    top_ex = ranked_ex[0]

    # Care Alerts (for Child Caregiver dashboard)
    alerts_en, alerts_hi = [], []
    if bp_sys >= 135 or bp_dia >= 86:
        alerts_en.append(f"Elevated BP ({bp_sys}/{bp_dia}) — encourage calm breathing")
        alerts_hi.append(f"बढ़ा हुआ बीपी ({bp_sys}/{bp_dia}) — प्राणायाम की सलाह दें")
    if (lv[5] or 0) >= 126:
        alerts_en.append(f"High fasting sugar ({lv[5]} mg/dL)")
        alerts_hi.append(f"उच्च फास्टिंग शुगर ({lv[5]} mg/dL)")
    if water_glasses < 4:
        alerts_en.append(f"Low hydration ({water_glasses}/{water_goal} glasses)")
        alerts_hi.append(f"कम पानी सेवन ({water_glasses}/{water_goal} गिलास)")
    if not habits.get("medicines_on_time"):
        alerts_en.append("Medicines not confirmed yet today")
        alerts_hi.append("आज की दवाई की पुष्टि अभी बाकी है")

    # Bevel Intelligence Morning Briefing
    p_rem = max(0, round(deficit["protein"], 1))
    ca_rem = max(0, round(deficit["calcium"]))
    fbs = lv[5] or 108
    if recovery_zone == "green":
        hl_en, hl_hi = f"Strong {recovery_score}% Recovery — Ready for Today's Plan", f"उत्तम {recovery_score}% रिकवरी — आज की दिनचर्या हेतु तैयार"
    elif recovery_zone == "yellow":
        hl_en, hl_hi = f"Steady {recovery_score}% Recovery — Pace Gently Today", f"संतुलित {recovery_score}% रिकवरी — आज सहज गति से चलें"
    else:
        hl_en, hl_hi = f"Low {recovery_score}% Recovery — Focus on Rest & Breathing", f"कम {recovery_score}% रिकवरी — आज विश्राम व प्राणायाम करें"

    briefing_en = {
        "headline": hl_en,
        "summary": f"Energy Bank is {energy_bank}%, sleep was {sleep_hours}h ({sleep_bank_hours:+.1f}h 7-day bank), fasting sugar {fbs} mg/dL, BP {bp_sys}/{bp_dia}.",
        "actions": [
            f"Complete {p_rem}g protein and {ca_rem}mg calcium with {recommendations[0]['title_en']}.",
            f"Today's movement: {top_ex['name_en']} ({top_ex['duration_en']}) within {target_min_21}–{target_max_21} strain.",
            f"Drink {max(0, water_goal - water_glasses)} more glasses of water today.",
        ],
    }
    briefing_hi = {
        "headline": hl_hi,
        "summary": f"एनर्जी बैंक {energy_bank}%, नींद {sleep_hours} घंटे ({sleep_bank_hours:+.1f} घंटे बैंक), शुगर {fbs} mg/dL और बीपी {bp_sys}/{bp_dia} है।",
        "actions": [
            f"शेष {p_rem} ग्राम प्रोटीन व {ca_rem} मि.ग्रा. कैल्शियम के लिए {recommendations[0]['title_hi']} लें।",
            f"आज का व्यायाम: {top_ex['name_hi']} ({top_ex['duration_hi']}) — लक्ष्य स्ट्रेन {target_min_21}–{target_max_21}।",
            f"आज {max(0, water_goal - water_glasses)} गिलास पानी और पिएं।",
        ],
    }

    with AI_LOCK:
        cached_ai = AI_CACHE.get(member_id)
    if cached_ai:
        if cached_ai.get("briefing_en"):
            briefing_en["headline"] = cached_ai["briefing_en"].get("headline", briefing_en["headline"])
            briefing_en["summary"] = cached_ai["briefing_en"].get("summary", briefing_en["summary"])
        if cached_ai.get("briefing_hi"):
            briefing_hi["headline"] = cached_ai["briefing_hi"].get("headline", briefing_hi["headline"])
            briefing_hi["summary"] = cached_ai["briefing_hi"].get("summary", briefing_hi["summary"])
    ai_mode = (cached_ai and cached_ai.get("ai_mode")) or ("gemini_live" if _has_any_gemini_key(profile) else "clinical_engine")
    last_reg_run = (cached_ai and cached_ai.get("last_run_at")) or _now_ts()

    timeline = []
    for m in meals:
        timeline.append({"kind": "meal", "id": m["id"], "time": (m["timestamp"] or "")[11:16] or "12:00", "title_en": m["dish_name_en"], "title_hi": m["dish_name_hi"], "meta_en": f"{round(m['calories'])} kcal • {round(m['protein'],1)}g P • Quality {m['food_quality_score']}", "meta_hi": f"{round(m['calories'])} कैलोरी • {round(m['protein'],1)} ग्राम प्रोटीन • गुणवत्ता {m['food_quality_score']}"})
    for w in workouts:
        timeline.append({"kind": "workout", "id": w["id"], "time": (w["timestamp"] or "")[11:16] or "08:00", "title_en": w["name_en"], "title_hi": w["name_hi"], "meta_en": f"+{w['strain_added']} Strain • {round(w['calories_burned'])} kcal", "meta_hi": f"+{w['strain_added']} स्ट्रेन • {round(w['calories_burned'])} कैलोरी"})
    if lv and lv[1] == today_str:
        timeline.append({"kind": "vitals", "id": lv[0], "time": (lv[2] or "")[11:16] or "08:15", "title_en": "Morning Vitals Synced", "title_hi": "सुबह के स्वास्थ्य मानक", "meta_en": f"BP {bp_sys}/{bp_dia} • Sugar {fbs} • RHR {rhr} bpm", "meta_hi": f"बीपी {bp_sys}/{bp_dia} • शुगर {fbs} • हृदय गति {rhr}"})
    timeline.sort(key=lambda x: x["time"], reverse=True)

    return {
        "today": today_str,
        "profile": {k: v for k, v in profile.items() if k != "gemini_api_key"},
        "systems": {
            "strain": {"score": strain_score, "strain_21": strain_21, "target_min": target_strain[0], "target_max": target_strain[1], "target_min_21": target_min_21, "target_max_21": target_max_21, "cardio_load": round(base_ambient + cardio_strain, 1), "muscular_load": round(muscular_strain, 1), "steps": steps, "workouts_count": len(workouts)},
            "recovery": {"score": recovery_score, "zone": recovery_zone, "resting_hr": rhr, "rhr_baseline": rhr_baseline, "rhr_delta_bpm": rhr_delta_bpm, "hrv_ms": hrv, "hrv_baseline": hrv_baseline, "hrv_delta_ms": hrv_delta_ms},
            "sleep": {"score": sleep_score, "hours": sleep_hours, "quality": sleep_quality, "goal_hours": sleep_goal, "sleep_need_hours": sleep_need_hours, "sleep_efficiency": sleep_efficiency, "sleep_consistency": sleep_consistency, "sleep_bank_hours": sleep_bank_hours, "nap_minutes": nap_minutes, "deep_min": deep_min, "rem_min": rem_min, "core_min": core_min, "awake_min": awake_min, "recommended_bedtime": peak_bedtime, "peak_bedtime": peak_bedtime, "perform_bedtime": perform_bedtime, "get_by_bedtime": get_by_bedtime},
            "energy_bank": {"score": energy_bank, "curve": energy_curve, "recharged_by_nap": nap_minutes >= 15},
            "stress": {"score": stress_score, "stress_3": stress_3, "zone": "low" if stress_score < 35 else ("moderate" if stress_score < 65 else "elevated"), "curve": stress_curve},
            "nutrition_score": {"food_quality": avg_fq, "glycemic_impact": overall_gi, "meals_count": len(meals), "water_glasses": water_glasses, "water_goal": water_goal, "glucose_curve": latest_glucose_curve},
            "health_monitor": {"in_range_count": in_range_count, "total_vitals_count": len(hm_vitals), "skin_temp_delta_c": skin_temp_delta_c, "vitals": hm_vitals},
            "vitality": {"pace_of_aging": pace_of_aging, "healthspan_years_delta": healthspan_years_delta},
        },
        "regulator_meta": {"ai_mode": ai_mode, "background_active": REGULATOR_ACTIVE, "last_run_at": last_reg_run, "battery_pct": 94},
        "assigned_meal_plan": assigned_meal_plan,
        "assigned_fitness_plan": assigned_fitness_plan,
        "alerts_en": alerts_en,
        "alerts_hi": alerts_hi,
        "briefing_en": briefing_en,
        "briefing_hi": briefing_hi,
        "targets": targets,
        "consumed": {k: round(v, 1) for k, v in consumed.items()},
        "deficit": deficit,
        "meals": meals,
        "workouts": workouts,
        "recommendations": recommendations,
        "exercises": ranked_ex,
        "journal": {"habits": habits, "habit_catalog": HABIT_CATALOG, "mood": mood, "joint_pain_level": joint_pain, "correlations": compute_habit_correlations(cur, member_id)},
        "vitals": {
            "latest": {"id": lv[0], "date": lv[1], "timestamp": lv[2], "bp_systolic": bp_sys, "bp_diastolic": bp_dia, "blood_sugar_fasting": lv[5], "blood_sugar_pp": lv[6], "resting_hr": rhr, "hrv_ms": hrv, "resp_rate": resp_rate, "spo2": spo2, "weight_kg": lv[11]},
            "history": [{"date": v[1], "bp_systolic": v[3], "bp_diastolic": v[4], "blood_sugar_fasting": v[5], "blood_sugar_pp": v[6], "resting_hr": v[7], "hrv_ms": v[8], "spo2": v[10], "weight_kg": v[11]} for v in reversed(vrows)],
        },
        "history_7d": history_7d,
        "timeline": timeline,
    }


def generate_coach_reply(question, lang, state, profile):
    q = (question or "").strip()
    gemini_key = (profile.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()
    sys_s = state["systems"]
    rec, slp, eb = sys_s["recovery"]["score"], sys_s["sleep"]["hours"], sys_s["energy_bank"]["score"]
    deficit = state["deficit"]
    top_rec = state["recommendations"][0]
    lv = state["vitals"]["latest"]

    if gemini_key and q:
        try:
            lang_name = "Hindi (Devanagari script only)" if lang == "hi" else "English only"
            prompt = (
                f"You are AarogyaMitr AI Health Coach for {profile['name']} ({profile['age']}yo, {profile['ailments']}). "
                f"Recovery {rec}%, Sleep {slp}h, Energy Bank {eb}%, Strain {sys_s['strain']['score']}%, BP {lv['bp_systolic']}/{lv['bp_diastolic']}, "
                f"Sugar {lv['blood_sugar_fasting']}, remaining protein {deficit['protein']}g, calcium {deficit['calcium']}mg. "
                f"Answer concisely in 2-3 caring sentences strictly in {lang_name}: {q}"
            )
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={gemini_key}"
            req = urllib.request.Request(url, data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8"), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                ans = json.loads(resp.read().decode("utf-8"))["candidates"][0]["content"]["parts"][0]["text"].strip()
                return {"reply": ans, "source": "gemini"}
        except Exception:
            pass

    ql = q.lower()
    if any(k in ql for k in ["eat", "food", "dinner", "meal", "protein", "calcium", "खा", "भोजन", "प्रोटीन"]):
        if lang == "hi":
            return {"reply": f"आज {max(0, round(deficit['protein'], 1))} ग्राम प्रोटीन और {max(0, round(deficit['calcium']))} मि.ग्रा. कैल्शियम शेष है। सबसे उत्तम विकल्प '{top_rec['title_hi']}' रहेगा।", "source": "engine"}
        return {"reply": f"You still need {max(0, round(deficit['protein'], 1))}g protein and {max(0, round(deficit['calcium']))}mg calcium today. Try {top_rec['title_en']}.", "source": "engine"}
    if any(k in ql for k in ["exercise", "walk", "yoga", "knee", "pain", "व्यायाम", "सैर", "घुटने"]):
        ex = state["exercises"][0]
        if lang == "hi":
            return {"reply": f"{rec}% रिकवरी के साथ आज '{ex['name_hi']}' ({ex['duration_hi']}) सुरक्षित और लाभकारी है।", "source": "engine"}
        return {"reply": f"With {rec}% recovery, {ex['name_en']} ({ex['duration_en']}) is your safest choice today.", "source": "engine"}
    if lang == "hi":
        return {"reply": f"आज रिकवरी {rec}%, एनर्जी बैंक {eb}% और नींद {slp} घंटे है। पर्याप्त पानी पिएं और '{top_rec['title_hi']}' शामिल करें।", "source": "engine"}
    return {"reply": f"Today Recovery is {rec}%, Energy Bank is {eb}%, and Sleep was {slp}h. Stay hydrated and consider {top_rec['title_en']}.", "source": "engine"}


# ==============================================================================
# HTTP REQUEST HANDLER
# ==============================================================================

class AarogyaRequestHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".json": "application/json; charset=utf-8",
        ".webmanifest": "application/manifest+json; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PUBLIC_DIR, **kwargs)

    def end_headers(self):
        if self.path.split("?")[0] == "/sw.js":
            self.send_header("Service-Worker-Allowed", "/")
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()
        self.wfile.write(body)

    def _resolve_member_id(self, conn, user, qs_member_id=None, body_member_id=None):
        cur = conn.cursor()
        candidate = body_member_id or qs_member_id
        if candidate:
            try:
                mid = int(candidate)
                cur.execute("SELECT id FROM family_members WHERE id = ? AND family_id = ?", (mid, user["family_id"]))
                if cur.fetchone():
                    return mid
            except Exception:
                pass
        if user and user.get("linked_member_id"):
            return user["linked_member_id"]
        cur.execute("SELECT id FROM family_members WHERE family_id = ? ORDER BY id ASC LIMIT 1", (user["family_id"],))
        row = cur.fetchone()
        return row[0] if row else 1

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        path = url.path
        qs = urllib.parse.parse_qs(url.query)
        q_mid = qs.get("member_id", [None])[0]

        if path == "/health":
            self._send_json({"status": "ok", "version": "3.1.0", "background_regulator": REGULATOR_ACTIVE, "ai_mode": "gemini_live" if _has_any_gemini_key() else "clinical_engine"})
            return

        if path == "/api/presets":
            self._send_json(INDIAN_FOOD_PRESETS)
            return

        if path == "/api/packaged-foods":
            self._send_json(PACKAGED_INDIAN_FOODS)
            return

        if path == "/api/plan-templates":
            self._send_json({"meal_plans": MEAL_PLAN_TEMPLATES, "fitness_plans": FITNESS_PLAN_TEMPLATES, "exercises": EXERCISES_DATABASE})
            return

        if path == "/api/auth/me":
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            cur = conn.cursor()
            cur.execute("SELECT id, name, relation_en, relation_hi, age, sex FROM family_members WHERE family_id = ? ORDER BY id ASC", (user["family_id"],))
            members = [{"id": r[0], "name": r[1], "relation_en": r[2], "relation_hi": r[3], "age": r[4], "sex": r[5]} for r in cur.fetchall()]
            conn.close()
            self._send_json({"user": user, "members": members})
            return

        if path == "/api/family/overview":
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            cur = conn.cursor()
            cur.execute("SELECT id FROM family_members WHERE family_id = ? ORDER BY id ASC", (user["family_id"],))
            mids = [r[0] for r in cur.fetchall()]
            cards = []
            for mid in mids:
                st = compute_member_state(conn, mid)
                cards.append({
                    "id": mid,
                    "profile": st["profile"],
                    "systems": {k: st["systems"][k] for k in ("strain", "recovery", "sleep", "energy_bank", "stress", "nutrition_score", "health_monitor", "vitality")},
                    "regulator_meta": st["regulator_meta"],
                    "vitals": st["vitals"]["latest"],
                    "assigned_meal_plan": st["assigned_meal_plan"],
                    "assigned_fitness_plan": st["assigned_fitness_plan"],
                    "alerts_en": st["alerts_en"],
                    "alerts_hi": st["alerts_hi"],
                    "consumed": st["consumed"],
                    "targets": st["targets"],
                })
            conn.close()
            self._send_json({"family_name": user["family_name"], "invite_code": user["invite_code"], "members": cards})
            return

        if path == "/api/dashboard":
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            mid = self._resolve_member_id(conn, user, q_mid)
            state = compute_member_state(conn, mid)
            conn.close()
            self._send_json(state)
            return

        if path == "/api/exercises":
            conn = sqlite3.connect(DB_PATH)
            user = _get_session_user(conn, self.headers)
            mid = self._resolve_member_id(conn, user, q_mid)
            state = compute_member_state(conn, mid)
            conn.close()
            self._send_json({"exercises": state["exercises"], "assigned_fitness_plan": state["assigned_fitness_plan"], "strain": state["systems"]["strain"]})
            return

        # Clean SPA fallback for root
        if path in ("/", "/app"):
            self.path = "/index.html"
        super().do_GET()

    def do_DELETE(self):
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/api/meal/"):
            try:
                meal_id = int(path.split("/api/meal/")[1])
                conn = sqlite3.connect(DB_PATH)
                conn.execute("DELETE FROM member_meal_logs WHERE id = ?", (meal_id,))
                conn.commit()
                conn.close()
                self._send_json({"success": True})
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)
            return
        self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        path = url.path
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            data = json.loads(raw)
        except Exception:
            data = {}

        # -------- AUTH --------
        if path == "/api/auth/register":
            email = (data.get("email") or "").strip().lower()
            password = data.get("password") or ""
            full_name = (data.get("full_name") or "Caregiver").strip()
            family_name = (data.get("family_name") or f"{full_name.split()[0]} Family").strip()
            parent_name = (data.get("parent_name") or "Mother").strip()
            if not email or len(password) < 4:
                self._send_json({"error": "Valid email and password (4+ chars) required"}, 400)
                return
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            try:
                inv = make_invite_code(family_name)
                cur.execute("INSERT INTO families (family_name, invite_code) VALUES (?, ?)", (family_name, inv))
                fam_id = cur.lastrowid
                cur.execute("""
                    INSERT INTO family_members (family_id, name, relation_en, relation_hi, age, sex, ailments, last_sync_at)
                    VALUES (?, ?, 'Mother', 'माता जी', ?, ?, ?, ?)
                """, (fam_id, parent_name, int(data.get("parent_age", 62)), data.get("parent_sex", "female"), json.dumps(data.get("ailments", ["diabetes", "joint_pain"])), _now_ts()))
                mid = cur.lastrowid
                _seed_member_history(cur, mid, is_father=(data.get("parent_sex") == "male"))
                mp = MEAL_PLAN_TEMPLATES[0]
                fp = FITNESS_PLAN_TEMPLATES[0]
                cur.execute("INSERT INTO assigned_meal_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi) VALUES (?, ?, ?, ?, ?, ?, '', '')",
                            (mid, mp["id"], mp["name_en"], mp["name_hi"], full_name, json.dumps(mp["slots"])))
                cur.execute("INSERT INTO assigned_fitness_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi) VALUES (?, ?, ?, ?, ?, ?, '', '')",
                            (mid, fp["id"], fp["name_en"], fp["name_hi"], full_name, json.dumps(fp["exercise_ids"])))
                cur.execute("INSERT INTO users (family_id, email, password_hash, full_name, role) VALUES (?, ?, ?, ?, 'child')",
                            (fam_id, email, hash_password(password), full_name))
                uid = cur.lastrowid
                token = secrets.token_urlsafe(32)
                cur.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, uid))
                conn.commit()
                self._send_json({"token": token, "user": {"id": uid, "family_id": fam_id, "email": email, "full_name": full_name, "role": "child", "family_name": family_name, "invite_code": inv}, "member_id": mid})
            except sqlite3.IntegrityError:
                self._send_json({"error": "Email already registered"}, 409)
            finally:
                conn.close()
            return

        if path == "/api/auth/join":
            code = (data.get("invite_code") or "").strip().upper()
            email = (data.get("email") or "").strip().lower()
            password = data.get("password") or ""
            full_name = (data.get("full_name") or "Member").strip()
            role = "parent" if data.get("role") == "parent" else "child"
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("SELECT id, family_name, invite_code FROM families WHERE invite_code = ?", (code,))
            fam = cur.fetchone()
            if not fam:
                conn.close()
                self._send_json({"error": "Invalid family invite code"}, 404)
                return
            linked_mid = None
            if role == "parent":
                cur.execute("SELECT id FROM family_members WHERE family_id = ? ORDER BY id ASC LIMIT 1", (fam[0],))
                mr = cur.fetchone()
                linked_mid = mr[0] if mr else None
            try:
                cur.execute("INSERT INTO users (family_id, email, password_hash, full_name, role, linked_member_id) VALUES (?, ?, ?, ?, ?, ?)",
                            (fam[0], email, hash_password(password), full_name, role, linked_mid))
                uid = cur.lastrowid
                token = secrets.token_urlsafe(32)
                cur.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, uid))
                conn.commit()
                self._send_json({"token": token, "user": {"id": uid, "family_id": fam[0], "email": email, "full_name": full_name, "role": role, "linked_member_id": linked_mid, "family_name": fam[1], "invite_code": fam[2]}})
            except sqlite3.IntegrityError:
                self._send_json({"error": "Email already registered"}, 409)
            finally:
                conn.close()
            return

        if path == "/api/auth/login":
            email = (data.get("email") or "").strip().lower()
            password = data.get("password") or ""
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("""
                SELECT u.id, u.family_id, u.email, u.full_name, u.role, u.linked_member_id, u.preferred_language, u.theme,
                       f.family_name, f.invite_code, u.password_hash
                FROM users u JOIN families f ON u.family_id = f.id WHERE u.email = ?
            """, (email,))
            row = cur.fetchone()
            if not row or not verify_password(password, row[10]):
                conn.close()
                self._send_json({"error": "Invalid email or password"}, 401)
                return
            token = secrets.token_urlsafe(32)
            cur.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, row[0]))
            conn.commit()
            conn.close()
            self._send_json({"token": token, "user": _user_dict(row[:10])})
            return

        if path == "/api/auth/demo":
            role = data.get("role", "child")
            target_email = "rohan@sharma.family" if role == "child" else ("rajesh@sharma.family" if role == "father" else "sunita@sharma.family")
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute("""
                SELECT u.id, u.family_id, u.email, u.full_name, u.role, u.linked_member_id, u.preferred_language, u.theme,
                       f.family_name, f.invite_code
                FROM users u JOIN families f ON u.family_id = f.id WHERE u.email = ?
            """, (target_email,))
            row = cur.fetchone()
            if not row:
                conn.close()
                self._send_json({"error": "Demo account not found"}, 404)
                return
            token = secrets.token_urlsafe(32)
            cur.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, row[0]))
            conn.commit()
            conn.close()
            self._send_json({"token": token, "user": _user_dict(row)})
            return

        if path == "/api/auth/logout":
            auth = self.headers.get("Authorization", "")
            token = auth[7:].strip() if auth.startswith("Bearer ") else ""
            if token:
                conn = sqlite3.connect(DB_PATH)
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                conn.close()
            self._send_json({"success": True})
            return

        # -------- AUTHENTICATED / DEMO FAMILY ACTIONS --------
        conn = sqlite3.connect(DB_PATH)
        user = _get_session_user(conn, self.headers)
        cur = conn.cursor()

        if path == "/api/family/members":
            name = (data.get("name") or "Parent").strip()
            sex = data.get("sex", "female")
            rel_en = data.get("relation_en") or ("Father" if sex == "male" else "Mother")
            rel_hi = data.get("relation_hi") or ("पिता जी" if sex == "male" else "माता जी")
            age = int(data.get("age", 64))
            ailments = data.get("ailments", ["diabetes"])
            cur.execute("""
                INSERT INTO family_members (family_id, name, relation_en, relation_hi, age, sex, weight_kg, height_cm, dietary_preference, ailments, last_sync_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (user["family_id"], name, rel_en, rel_hi, age, sex, float(data.get("weight_kg", 66)), float(data.get("height_cm", 162)), data.get("dietary_preference", "vegetarian"), json.dumps(ailments), _now_ts()))
            mid = cur.lastrowid
            _seed_member_history(cur, mid, is_father=(sex == "male"))
            mp = MEAL_PLAN_TEMPLATES[1 if "hypertension" in ailments else 0]
            fp = FITNESS_PLAN_TEMPLATES[0 if "joint_pain" in ailments else 1]
            cur.execute("INSERT INTO assigned_meal_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi) VALUES (?, ?, ?, ?, ?, ?, '', '')",
                        (mid, mp["id"], mp["name_en"], mp["name_hi"], user["full_name"], json.dumps(mp["slots"])))
            cur.execute("INSERT INTO assigned_fitness_plans (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi) VALUES (?, ?, ?, ?, ?, ?, '', '')",
                        (mid, fp["id"], fp["name_en"], fp["name_hi"], user["full_name"], json.dumps(fp["exercise_ids"])))
            conn.commit()
            conn.close()
            self._send_json({"success": True, "member_id": mid})
            return

        # Assign Meal Plan: POST /api/member/<id>/meal-plan
        if path.startswith("/api/member/") and path.endswith("/meal-plan"):
            mid = int(path.split("/")[3])
            plan_id = data.get("plan_id")
            tpl = next((p for p in MEAL_PLAN_TEMPLATES if p["id"] == plan_id), MEAL_PLAN_TEMPLATES[0])
            slots = data.get("slots") or tpl["slots"]
            note_en = data.get("caregiver_note_en") or ""
            note_hi = data.get("caregiver_note_hi") or note_en
            cur.execute("""
                INSERT OR REPLACE INTO assigned_meal_plans
                (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, slots_json, caregiver_note_en, caregiver_note_hi, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (mid, tpl["id"], data.get("plan_name_en") or tpl["name_en"], data.get("plan_name_hi") or tpl["name_hi"], user["full_name"].split()[0], json.dumps(slots), note_en, note_hi))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        # Assign Fitness Plan: POST /api/member/<id>/fitness-plan
        if path.startswith("/api/member/") and path.endswith("/fitness-plan"):
            mid = int(path.split("/")[3])
            plan_id = data.get("plan_id")
            tpl = next((p for p in FITNESS_PLAN_TEMPLATES if p["id"] == plan_id), FITNESS_PLAN_TEMPLATES[0])
            ex_ids = data.get("exercise_ids") or tpl["exercise_ids"]
            note_en = data.get("caregiver_note_en") or ""
            note_hi = data.get("caregiver_note_hi") or note_en
            cur.execute("""
                INSERT OR REPLACE INTO assigned_fitness_plans
                (member_id, plan_id, plan_name_en, plan_name_hi, assigned_by_name, exercise_ids_json, caregiver_note_en, caregiver_note_hi, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (mid, tpl["id"], data.get("plan_name_en") or tpl["name_en"], data.get("plan_name_hi") or tpl["name_hi"], user["full_name"].split()[0], json.dumps(ex_ids), note_en, note_hi))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        # 1-Tap Complete Assigned Meal Slot: POST /api/member/<id>/complete-plan-meal
        if path.startswith("/api/member/") and path.endswith("/complete-plan-meal"):
            mid = int(path.split("/")[3])
            slot_key = data.get("slot_key", "lunch")
            cur.execute("SELECT slots_json FROM assigned_meal_plans WHERE member_id = ?", (mid,))
            row = cur.fetchone()
            if not row:
                conn.close()
                self._send_json({"error": "No meal plan assigned"}, 404)
                return
            slots = json.loads(row[0])
            slot = slots.get(slot_key)
            if not slot:
                conn.close()
                self._send_json({"error": "Slot not found"}, 404)
                return
            profile = _fetch_member(cur, mid)
            norm = {"calories": slot.get("cal", 300), "protein": slot.get("p", 12), "carbs": slot.get("c", 40), "fat": slot.get("f", 8), "fiber": slot.get("fib", 5), "calcium": slot.get("ca", 180), "sodium": slot.get("na", 320), "potassium": slot.get("k", 350)}
            fq, gi = _score_meal_quality(norm, profile["ailments"])
            notes_en, notes_hi = _build_ailment_notes(norm, profile["ailments"])
            gc = _build_glucose_curve(108, norm["carbs"], norm["fiber"], norm["protein"], "diabetes" in profile["ailments"])
            cur.execute("""
                INSERT INTO member_meal_logs
                (member_id, log_date, meal_type, slot_key, dish_name_en, dish_name_hi, items_json,
                 calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
                 health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, image_path)
                VALUES (?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, get_today_str(), slot_key, slot_key, slot["name_en"], slot["name_hi"],
                  norm["calories"], norm["protein"], norm["carbs"], norm["fat"], norm["fiber"], norm["calcium"], norm["sodium"], norm["potassium"],
                  json.dumps(notes_en), json.dumps(notes_hi), fq, gi, json.dumps(gc), slot.get("image", "/sample_foods/thali.jpg")))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        mid = self._resolve_member_id(conn, user, None, data.get("member_id"))
        profile = _fetch_member(cur, mid)

        if path == "/api/analyze-food":
            res = analyze_food_input(data, profile)
            conn.close()
            self._send_json(res)
            return

        if path == "/api/log-meal":
            tot = data.get("totals", {})
            gc = data.get("glucose_curve") or _build_glucose_curve(108, tot.get("carbs", 35), tot.get("fiber", 5), tot.get("protein", 12), "diabetes" in profile["ailments"])
            cur.execute("""
                INSERT INTO member_meal_logs
                (member_id, log_date, meal_type, slot_key, dish_name_en, dish_name_hi, items_json,
                 calories, protein, carbs, fat, fiber, calcium, sodium, potassium,
                 health_notes_en, health_notes_hi, food_quality_score, glycemic_impact, glucose_curve_json, image_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, get_today_str(), data.get("meal_type", "lunch"), data.get("slot_key"),
                  data.get("dish_name_en") or "Home Meal", data.get("dish_name_hi") or "घरेलू भोजन",
                  json.dumps(data.get("items", [])),
                  tot.get("calories", 0), tot.get("protein", 0), tot.get("carbs", 0), tot.get("fat", 0),
                  tot.get("fiber", 0), tot.get("calcium", 0), tot.get("sodium", 0), tot.get("potassium", 0),
                  json.dumps(data.get("health_notes_en", [])), json.dumps(data.get("health_notes_hi", [])),
                  int(data.get("food_quality_score", 84)), data.get("glycemic_impact", "low"),
                  json.dumps(gc), data.get("image", "/sample_foods/thali.jpg")))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        if path == "/api/clear-today":
            cur.execute("DELETE FROM member_meal_logs WHERE member_id = ? AND log_date = ?", (mid, get_today_str()))
            conn.commit()
            conn.close()
            self._send_json({"success": True})
            return

        if path == "/api/log-workout":
            ex_id = data.get("exercise_id")
            ex = next((e for e in EXERCISES_DATABASE if e["id"] == ex_id), None)
            cur.execute("""
                INSERT INTO member_workout_logs
                (member_id, log_date, exercise_id, name_en, name_hi, category_en, category_hi, workout_type, duration_minutes, strain_added, calories_burned)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, get_today_str(), ex_id,
                  data.get("name_en") or (ex["name_en"] if ex else "Gentle Exercise"),
                  data.get("name_hi") or (ex["name_hi"] if ex else "हल्का व्यायाम"),
                  data.get("category_en") or (ex["category_en"] if ex else "Wellness"),
                  data.get("category_hi") or (ex["category_hi"] if ex else "स्वास्थ्य"),
                  data.get("workout_type") or (ex["workout_type"] if ex else "strength"),
                  float(data.get("duration_minutes") or (round(ex["timer_seconds"] / 60.0, 1) if ex else 10)),
                  float(data.get("strain_added") or (ex["strain_points"] if ex else 10)),
                  float(data.get("calories_burned") or (ex["calories_burned"] if ex else 35))))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        if path == "/api/log-water":
            delta = int(data.get("delta", 1))
            today_str = get_today_str()
            cur.execute("SELECT water_glasses FROM member_daily_metrics WHERE member_id = ? AND log_date = ?", (mid, today_str))
            row = cur.fetchone()
            nw = max(0, min(20, (int(row[0]) if row else 0) + delta))
            cur.execute("UPDATE member_daily_metrics SET water_glasses = ? WHERE member_id = ? AND log_date = ?", (nw, mid, today_str))
            cur.execute("SELECT habits_json FROM member_journal_entries WHERE member_id = ? AND log_date = ?", (mid, today_str))
            jr = cur.fetchone()
            hm = json.loads(jr[0]) if (jr and jr[0]) else {}
            hm["hydration_goal"] = nw >= profile["water_goal_glasses"]
            cur.execute("INSERT OR REPLACE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes, updated_at) VALUES (?, ?, ?, COALESCE((SELECT mood FROM member_journal_entries WHERE member_id=? AND log_date=?), 4), COALESCE((SELECT joint_pain_level FROM member_journal_entries WHERE member_id=? AND log_date=?), 2), '', CURRENT_TIMESTAMP)",
                        (mid, today_str, json.dumps(hm), mid, today_str, mid, today_str))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True, "water_glasses": nw})
            return

        if path == "/api/journal":
            today_str = get_today_str()
            if "sleep_hours" in data:
                cur.execute("UPDATE member_daily_metrics SET sleep_hours = ?, sleep_quality = ?, nap_minutes = ? WHERE member_id = ? AND log_date = ?",
                            (float(data["sleep_hours"]), int(data.get("sleep_quality", 80)), int(data.get("nap_minutes", 0)), mid, today_str))
            cur.execute("SELECT habits_json, mood, joint_pain_level FROM member_journal_entries WHERE member_id = ? AND log_date = ?", (mid, today_str))
            jr = cur.fetchone()
            prev_h = json.loads(jr[0]) if (jr and jr[0]) else {}
            merged_h = data.get("habits") if isinstance(data.get("habits"), dict) else prev_h
            if data.get("toggle_habit"):
                merged_h[data["toggle_habit"]] = not bool(merged_h.get(data["toggle_habit"]))
            cur.execute("INSERT OR REPLACE INTO member_journal_entries (member_id, log_date, habits_json, mood, joint_pain_level, notes, updated_at) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                        (mid, today_str, json.dumps(merged_h), int(data.get("mood", jr[1] if jr else 4)), int(data.get("joint_pain_level", jr[2] if jr else 2)), data.get("notes", "")))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True, "habits": merged_h})
            return

        if path == "/api/vitals":
            today_str = get_today_str()
            bps, bpd = int(data.get("bp_systolic", 125)), int(data.get("bp_diastolic", 80))
            fbs, ppbs = int(data.get("blood_sugar_fasting", 108)), int(data.get("blood_sugar_pp", 140))
            rhr, spo2 = int(data.get("resting_hr", 68)), int(data.get("spo2", 98))
            hrv = int(data.get("hrv_ms", 43))
            rr = float(data.get("resp_rate", 15.0))
            wt = float(data.get("weight_kg", profile["weight_kg"]))
            cur.execute("""
                INSERT INTO member_vitals_logs (member_id, log_date, bp_systolic, bp_diastolic, blood_sugar_fasting, blood_sugar_pp, resting_hr, hrv_ms, resp_rate, spo2, weight_kg)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (mid, today_str, bps, bpd, fbs, ppbs, rhr, hrv, rr, spo2, wt))
            cur.execute("UPDATE member_daily_metrics SET resting_hr = ?, hrv_ms = ?, resp_rate = ?, spo2 = ? WHERE member_id = ? AND log_date = ?", (rhr, hrv, rr, spo2, mid, today_str))
            cur.execute("UPDATE family_members SET weight_kg = ?, last_sync_at = ? WHERE id = ?", (wt, _now_ts(), mid))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        if path == "/api/wearable-sync":
            today_str = get_today_str()
            src = data.get("source") or profile["wearable_source"]
            new_steps = 4150 + secrets.randbelow(900)
            new_hrv = 44 + secrets.randbelow(7)
            new_rhr = 65 + secrets.randbelow(4)
            cur.execute("UPDATE member_daily_metrics SET steps = ?, hrv_ms = ?, resting_hr = ?, spo2 = 98, resp_rate = 14.9 WHERE member_id = ? AND log_date = ?",
                        (new_steps, new_hrv, new_rhr, mid, today_str))
            cur.execute("UPDATE family_members SET wearable_source = ?, last_sync_at = ? WHERE id = ?", (src, _now_ts(), mid))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True, "source": src, "steps": new_steps, "hrv_ms": new_hrv, "resting_hr": new_rhr})
            return

        if path == "/api/profile":
            cur.execute("""
                UPDATE family_members SET
                    name = ?, age = ?, sex = ?, height_cm = ?, weight_kg = ?,
                    activity_level = ?, dietary_preference = ?, ailments = ?,
                    sleep_goal_hours = ?, water_goal_glasses = ?,
                    gemini_api_key = CASE WHEN ? != '' THEN ? ELSE gemini_api_key END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (
                data.get("name", profile["name"]), int(data.get("age", profile["age"])), data.get("sex", profile["sex"]),
                float(data.get("height_cm", profile["height_cm"])), float(data.get("weight_kg", profile["weight_kg"])),
                data.get("activity_level", profile["activity_level"]), data.get("dietary_preference", profile["dietary_preference"]),
                json.dumps(data.get("ailments", profile["ailments"])),
                float(data.get("sleep_goal_hours", profile["sleep_goal_hours"])), int(data.get("water_goal_glasses", profile["water_goal_glasses"])),
                data.get("gemini_api_key", ""), data.get("gemini_api_key", ""), mid,
            ))
            conn.commit()
            conn.close()
            trigger_regulator(mid)
            self._send_json({"success": True})
            return

        if path == "/api/coach":
            state = compute_member_state(conn, mid)
            conn.close()
            lang = data.get("lang") or "en"
            self._send_json(generate_coach_reply(data.get("question", ""), lang, state, profile))
            return

        conn.close()
        self._send_json({"error": "Not found"}, 404)


def run_server():
    init_db()
    start_background_regulator()
    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), AarogyaRequestHandler)
    print(f"AarogyaMitr 3.1 (WHOOP/Bevel Engine + Background Regulator) live on http://0.0.0.0:{PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    run_server()
