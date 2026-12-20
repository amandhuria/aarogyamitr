// AarogyaMitr 3.0 — Calm Parent UX + Family Caregiver Portal + Full Bevel Assessment
// Strict single-language mode (en | hi) and zero native alert/confirm popups.

const API_BASE = (window.APP_CONFIG && window.APP_CONFIG.API_BASE) || "";
let authToken = localStorage.getItem("aarogya_token") || "";
let currentLang = localStorage.getItem("aarogya_lang") || "en";
let currentTheme = localStorage.getItem("aarogya_theme") || "light";
let viewMode = "parent"; // 'parent' | 'family'
let activeMemberId = null;
let currentUser = null;
let familyOverview = null;
let dash = null;
let templates = { meal_plans: [], fitness_plans: [], exercises: [] };
let presets = [];
let packagedFoods = [];
let currentAnalysis = null;
let currentMealType = "lunch";
let cameraStream = null;
let timerInterval = null;
let timerLeft = 60;
let timerRunning = false;
let timerEx = null;
let journalMood = 4;
let journalPain = 2;
let journalHabits = {};
let editingPlanMemberId = null;
let selectedMealPlanId = "diabetic_low_gi";
let selectedFitnessPlanId = "joint_knee_care";
let lastCoachReply = "";

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

const I18N = {
  en: {
    brand: "AarogyaMitr",
    to_family: "Family Care",
    to_parent: "Parent View",
    nav_today: "Today",
    nav_meals: "Meals",
    nav_move: "Move",
    nav_insights: "Insights",
    fam_eyebrow: "FAMILY CARE PORTAL",
    fam_sub: "Select meal & fitness plans and monitor your parents daily.",
    invite_lbl: "Invite Code",
    copy: "Copy",
    add_parent: "+ Add Parent",
    switch_acc: "Switch Account",
    manage_plans: "Manage Plans",
    deep_assess: "Full Assessment",
    view_parent: "Parent View",
    namaste: (n) => `Namaste, ${n}`,
    tap_ring: "Tap any ring to open detailed health assessment",
    ready: "Ready", pace: "Pace", rest: "Rest",
    strain: "Strain", recovery: "Recovery", sleep: "Sleep",
    target: "Target",
    today_plan_eyebrow: "TODAY'S PLAN",
    plan_from: (n) => `Care Plan from ${n}`,
    listen: "Listen",
    next_meal: "Next Meal",
    next_ex: "Today's Exercise",
    i_ate_this: "I Ate This",
    snap_food: "Snap Food",
    start_timer: "Start Timer",
    all_meals_done: "All planned meals completed today",
    all_ex_done: "All planned exercises completed today",
    water_lbl: (c, g) => `Water ${c}/${g}`,
    plus_glass: "+1 Glass",
    meds_lbl: "Medicines",
    meds_done: "Taken",
    meds_todo: "Mark Taken",
    snap_cta: "Check Plate",
    entry_eyebrow: "FULL ASSESSMENT",
    entry_headline: (e) => `Energy Bank is ${e}% today`,
    entry_sub: "Sleep Stages, Glucose Curve, Vitals, AI Coach & Habit Trends",
    assigned_meal_eyebrow: "ASSIGNED MEAL PLAN",
    done_suffix: "Done",
    log_meal_title: "Check & Log Any Meal",
    log_meal_sub: "Snap a photo, speak or type what you ate, or pick a dish below.",
    open_cam: "Open Camera", snap_photo: "Take Photo", upload_photo: "Upload Photo",
    type_meal_ph: "Type meal (e.g., 2 rotis, dal, bhindi)",
    check_btn: "Check",
    breakfast: "Breakfast", lunch: "Lunch", snack: "Snack", dinner: "Dinner",
    popular_plates: "Popular Indian Plates",
    packaged_foods: "Packaged Foods & Barcode Scan",
    targets_title: "Today's Nutrients",
    reset: "Reset",
    next_meal_title: "What to Eat Next",
    protein: "Protein", calcium: "Calcium", fiber: "Fiber", calories: "Calories", sodium: "Sodium",
    g: "g", mg: "mg", kcal: "kcal",
    assigned_routine: "ASSIGNED ROUTINE",
    cardio_load: "Cardio Load", muscular_load: "Muscular Load",
    log_ex: "Mark Done", timer: "Timer",
    assigned_tag: "In Today's Plan", rec_tag: "Recommended", general_tag: "Wellness",
    precaution: "Precaution",
    seg_overview: "Overview", seg_sleep: "Sleep", seg_vitals: "Vitals", seg_journal: "Journal", seg_profile: "Profile",
    daily_intel: "DAILY INTELLIGENCE",
    coach_ph: "Ask about food, sugar, sleep or exercise...",
    ask: "Ask", coach_badge: "Health Coach",
    eb_title: "Energy Bank", eb_sub: "Intraday battery",
    stress_title: "Stress Monitor", stress_sub: "Autonomic load",
    timeline_title: "Today's Timeline",
    timeline_empty: "No activities logged yet today.",
    sleep_stages: "Sleep Stages", sleep_stages_sub: "Deep, REM, Core & Awake breakdown",
    bedtime: "Bedtime", deep: "Deep", rem: "REM", core: "Core", awake: "Awake",
    sleep_bank: "7-Day Sleep Bank", rec_strain: "Recovery vs Strain (7d)",
    health_monitor: "Health Monitor", sync_wearable: "Sync Wearable", export_csv: "Export CSV",
    log_vitals: "Log Vitals", vit_sys: "BP Systolic", vit_dia: "BP Diastolic",
    vit_fbs: "Fasting Sugar", vit_ppbs: "Post-Meal Sugar", vit_rhr: "Resting HR", vit_spo2: "SpO2 (%)",
    save_vitals: "Save Vitals",
    journal_title: "Daily Check-in", sleep_hrs: "Sleep Hours", nap_min: "Afternoon Nap",
    mood: "Mood (1–5)", pain: "Joint Pain (1–5)", habits: "Daily Habits", save_checkin: "Save Check-in",
    corr_title: "Habit Impact on Recovery",
    prof_title: "Health Profile & Ailments",
    p_name: "Name", p_age: "Age", p_sex: "Sex", female: "Female", male: "Male",
    p_weight: "Weight (kg)", p_height: "Height (cm)", p_sleep: "Sleep Goal (hrs)",
    p_ailments: "Health Conditions", p_gemini: "Gemini API Key (Optional)", save_prof: "Save Profile",
    ailments: { diabetes: "Type 2 Diabetes", joint_pain: "Joint Pain", hypertension: "High BP", cholesterol: "Cholesterol", osteoporosis: "Osteoporosis", thyroid: "Thyroid", acidity: "Acidity" },
    quality: "Quality", gi_low: "Low GI", gi_moderate: "Moderate GI", gi_high: "High GI",
    glucose_title: "Estimated 2-Hour Glucose Curve",
    add_diary: "Add to Today's Diary",
    remove: "Remove",
    acc_title: "Family Account", demo_lbl: "Instant Demo Profiles",
    auth_create: "Create Family", auth_join: "Join Code", auth_login: "Sign In",
    btn_reg: "Create Family Account", btn_join: "Join Family", btn_login: "Sign In",
    manage_title: "Manage Care Plans", meal_plan: "Meal Plan", fitness_plan: "Fitness Plan",
    assign_meal: "Assign Meal Plan", assign_fit: "Assign Fitness Plan",
    add_parent_title: "Add Parent", btn_create_parent: "Add to Family",
    pause: "Pause", resume: "Resume", complete: "Complete", close: "Close",
    confirm_title: "Confirm", confirm_reset: "Clear all meals logged today?", cancel: "Cancel",
    toast_copied: "Invite code copied", toast_saved: "Saved", toast_meal_ok: "Meal logged",
    toast_ex_ok: "Exercise completed", toast_water: "Hydration updated", toast_synced: "Wearable synced",
    toast_cam_err: "Camera unavailable. Upload a photo or choose a dish below.",
    toast_voice_err: "Voice typing not supported in this browser",
    toast_plan_ok: "Care plan updated for parent",
    toast_meds_ok: "Medicines marked taken",
    toast_parent_added: "Parent added to family"
  },
  hi: {
    brand: "आरोग्य मित्र",
    to_family: "परिवार केंद्र",
    to_parent: "अभिभावक व्यू",
    nav_today: "आज",
    nav_meals: "आहार",
    nav_move: "व्यायाम",
    nav_insights: "विवरण",
    fam_eyebrow: "परिवार देखभाल केंद्र",
    fam_sub: "माता-पिता के आहार व व्यायाम चुनें और प्रतिदिन निगरानी रखें।",
    invite_lbl: "निमंत्रण कोड",
    copy: "कॉपी",
    add_parent: "+ माता-पिता जोड़ें",
    switch_acc: "खाता बदलें",
    manage_plans: "योजना बदलें",
    deep_assess: "पूर्ण जांच",
    view_parent: "अभिभावक व्यू",
    namaste: (n) => `नमस्ते, ${n}`,
    tap_ring: "विस्तृत स्वास्थ्य जानकारी के लिए किसी भी रिंग पर टैप करें",
    ready: "उत्तम", pace: "संतुलित", rest: "विश्राम",
    strain: "श्रम", recovery: "रिकवरी", sleep: "नींद",
    target: "लक्ष्य",
    today_plan_eyebrow: "आज की योजना",
    plan_from: (n) => `${n} द्वारा चुनी गई योजना`,
    listen: "सुनें",
    next_meal: "अगला भोजन",
    next_ex: "आज का व्यायाम",
    i_ate_this: "मैंने खाया",
    snap_food: "फोटो लें",
    start_timer: "टाइमर शुरू",
    all_meals_done: "आज के सभी निर्धारित भोजन पूर्ण",
    all_ex_done: "आज के सभी निर्धारित व्यायाम पूर्ण",
    water_lbl: (c, g) => `पानी ${c}/${g}`,
    plus_glass: "+1 गिलास",
    meds_lbl: "दवाइयां",
    meds_done: "ले ली",
    meds_todo: "दर्ज करें",
    snap_cta: "थाली जांचें",
    entry_eyebrow: "पूर्ण स्वास्थ्य आकलन",
    entry_headline: (e) => `आज एनर्जी बैंक ${e}% है`,
    entry_sub: "नींद के चरण, शुगर ग्राफ, प्रमुख मानक, AI सलाहकार व आदत प्रभाव",
    assigned_meal_eyebrow: "निर्धारित आहार योजना",
    done_suffix: "पूर्ण",
    log_meal_title: "कोई भी भोजन जांचें व दर्ज करें",
    log_meal_sub: "फोटो लें, बोलकर या लिखकर बताएं, या नीचे थाली चुनें।",
    open_cam: "कैमरा खोलें", snap_photo: "फोटो खींचें", upload_photo: "फोटो चुनें",
    type_meal_ph: "भोजन लिखें (जैसे 2 रोटी, दाल, भिंडी)",
    check_btn: "जांचें",
    breakfast: "नाश्ता", lunch: "दोपहर", snack: "अल्पाहार", dinner: "रात",
    popular_plates: "लोकप्रिय भारतीय थालियां",
    packaged_foods: "पैकेट आहार व बारकोड",
    targets_title: "आज के पोषक तत्व",
    reset: "रीसेट",
    next_meal_title: "आगे क्या खाएं",
    protein: "प्रोटीन", calcium: "कैल्शियम", fiber: "फाइबर", calories: "कैलोरी", sodium: "सोडियम",
    g: "ग्राम", mg: "मि.ग्रा.", kcal: "कैलोरी",
    assigned_routine: "निर्धारित व्यायाम",
    cardio_load: "हृदय भार", muscular_load: "मांसपेशी भार",
    log_ex: "पूर्ण दर्ज करें", timer: "टाइमर",
    assigned_tag: "आज की योजना में", rec_tag: "अनुशंसित", general_tag: "सामान्य",
    precaution: "सावधानी",
    seg_overview: "सारांश", seg_sleep: "नींद", seg_vitals: "मानक", seg_journal: "डायरी", seg_profile: "प्रोफ़ाइल",
    daily_intel: "दैनिक स्वास्थ्य सलाह",
    coach_ph: "भोजन, शुगर, नींद या व्यायाम के बारे में पूछें...",
    ask: "पूछें", coach_badge: "स्वास्थ्य सलाहकार",
    eb_title: "एनर्जी बैंक", eb_sub: "दिनभर की ऊर्जा",
    stress_title: "तनाव स्तर", stress_sub: "शारीरिक दबाव",
    timeline_title: "आज की दिनचर्या",
    timeline_empty: "आज अभी कोई गतिविधि दर्ज नहीं है।",
    sleep_stages: "नींद के चरण", sleep_stages_sub: "गहरी, स्वप्न, हल्की व जागने की अवधि",
    bedtime: "सोने का समय", deep: "गहरी", rem: "स्वप्न", core: "हल्की", awake: "जागना",
    sleep_bank: "7-दिन नींद बैंक", rec_strain: "रिकवरी बनाम श्रम (7 दिन)",
    health_monitor: "स्वास्थ्य मॉनिटर", sync_wearable: "वॉच सिंक करें", export_csv: "CSV डाउनलोड",
    log_vitals: "मानक दर्ज करें", vit_sys: "ऊपरी बीपी", vit_dia: "निचला बीपी",
    vit_fbs: "खाली पेट शुगर", vit_ppbs: "भोजन बाद शुगर", vit_rhr: "हृदय गति", vit_spo2: "ऑक्सीजन (%)",
    save_vitals: "मानक सुरक्षित करें",
    journal_title: "दैनिक जांच", sleep_hrs: "नींद के घंटे", nap_min: "दोपहर का आराम",
    mood: "मन (1–5)", pain: "जोड़ों का दर्द (1–5)", habits: "दैनिक आदतें", save_checkin: "सुरक्षित करें",
    corr_title: "आदतों का रिकवरी पर प्रभाव",
    prof_title: "स्वास्थ्य प्रोफ़ाइल व रोग",
    p_name: "नाम", p_age: "उम्र", p_sex: "लिंग", female: "महिला", male: "पुरुष",
    p_weight: "वजन (किलो)", p_height: "ऊंचाई (सेमी)", p_sleep: "नींद लक्ष्य (घंटे)",
    p_ailments: "स्वास्थ्य स्थितियां", p_gemini: "Gemini API Key (वैकल्पिक)", save_prof: "प्रोफ़ाइल सुरक्षित करें",
    ailments: { diabetes: "मधुमेह", joint_pain: "जोड़ों का दर्द", hypertension: "उच्च रक्तचाप", cholesterol: "कोलेस्ट्रॉल", osteoporosis: "कमजोर हड्डियां", thyroid: "थायराइड", acidity: "एसिडिटी" },
    quality: "गुणवत्ता", gi_low: "कम जीआई", gi_moderate: "मध्यम जीआई", gi_high: "उच्च जीआई",
    glucose_title: "अनुमानित 2-घंटे शुगर ग्राफ",
    add_diary: "आज की डायरी में जोड़ें",
    remove: "हटाएं",
    acc_title: "परिवार खाता", demo_lbl: "त्वरित डेमो प्रोफ़ाइल",
    auth_create: "परिवार बनाएं", auth_join: "कोड से जुड़ें", auth_login: "लॉग इन",
    btn_reg: "परिवार खाता बनाएं", btn_join: "परिवार से जुड़ें", btn_login: "लॉग इन करें",
    manage_title: "योजना प्रबंधन", meal_plan: "आहार योजना", fitness_plan: "व्यायाम योजना",
    assign_meal: "आहार योजना लागू करें", assign_fit: "व्यायाम योजना लागू करें",
    add_parent_title: "माता-पिता जोड़ें", btn_create_parent: "परिवार में जोड़ें",
    pause: "रोकें", resume: "जारी रखें", complete: "पूर्ण", close: "बंद करें",
    confirm_title: "पुष्टि करें", confirm_reset: "आज के सभी भोजन लॉग हटाएं?", cancel: "रद्द करें",
    toast_copied: "निमंत्रण कोड कॉपी हुआ", toast_saved: "सुरक्षित हो गया", toast_meal_ok: "भोजन दर्ज हो गया",
    toast_ex_ok: "व्यायाम पूरा दर्ज हुआ", toast_water: "पानी अपडेट हुआ", toast_synced: "डेटा सिंक हुआ",
    toast_cam_err: "कैमरा उपलब्ध नहीं है। फोटो अपलोड करें या नीचे थाली चुनें।",
    toast_voice_err: "इस ब्राउज़र में बोलकर लिखना उपलब्ध नहीं है",
    toast_plan_ok: "नई योजना अपडेट हो गई",
    toast_meds_ok: "दवाई ली गई दर्ज हुई",
    toast_parent_added: "माता-पिता जुड़ गए"
  }
};

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.innerText = val;
}

function showToast(msg) {
  const w = document.getElementById("toast-wrap");
  if (!w) return;
  const d = document.createElement("div");
  d.className = "toast-item";
  d.innerText = msg;
  w.appendChild(d);
  setTimeout(() => d.remove(), 2600);
}

function openConfirm(msg, onYes) {
  setText("confirm-msg", msg);
  document.getElementById("confirm-yes").onclick = () => { closeModal("confirm-modal"); onYes(); };
  document.getElementById("confirm-modal").classList.add("active");
}

function closeModal(id, e) {
  if (!e || e.target.id === id) document.getElementById(id).classList.remove("active");
}

document.addEventListener("DOMContentLoaded", () => {
  applyTheme(currentTheme);
  applyStaticLanguage(currentLang);
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  bootstrapApp();
});

async function bootstrapApp() {
  try {
    const [me, tpls, prs, pkg] = await Promise.all([
      apiFetch("/api/auth/me"),
      apiFetch("/api/plan-templates"),
      apiFetch("/api/presets"),
      apiFetch("/api/packaged-foods"),
    ]);
    currentUser = me.user;
    templates = tpls;
    presets = prs;
    packagedFoods = pkg;
    if (!activeMemberId) {
      activeMemberId = currentUser.linked_member_id || (me.members[0] && me.members[0].id);
    }
    viewMode = currentUser.role === "child" ? "family" : "parent";
    await refreshAll();
  } catch (err) {
    console.error("Bootstrap error:", err);
  }
}

async function refreshAll() {
  try {
    const [fam, st] = await Promise.all([
      apiFetch("/api/family/overview"),
      apiFetch(`/api/dashboard?member_id=${activeMemberId || ""}`),
    ]);
    familyOverview = fam;
    dash = st;
    if (st && st.profile) activeMemberId = st.profile.id;
    journalHabits = { ...(st.journal.habits || {}) };
    journalMood = st.journal.mood || 4;
    journalPain = st.journal.joint_pain_level || 2;
    renderApp();
  } catch (err) {
    console.error("Refresh failed:", err);
  }
}

function toggleTheme() {
  currentTheme = currentTheme === "light" ? "dark" : "light";
  localStorage.setItem("aarogya_theme", currentTheme);
  applyTheme(currentTheme);
}
function applyTheme(th) {
  document.documentElement.setAttribute("data-theme", th);
  setText("theme-icon", th === "dark" ? "☀️" : "🌙");
}

function setLanguage(lang) {
  currentLang = lang;
  localStorage.setItem("aarogya_lang", lang);
  document.documentElement.lang = lang;
  applyStaticLanguage(lang);
  renderApp();
}

function applyStaticLanguage(lang) {
  const t = I18N[lang];
  document.getElementById("btn-lang-en").classList.toggle("active", lang === "en");
  document.getElementById("btn-lang-hi").classList.toggle("active", lang === "hi");
  document.title = t.brand;
  setText("brand-title", t.brand);
  setText("nav-lbl-today", t.nav_today);
  setText("nav-lbl-meals", t.nav_meals);
  setText("nav-lbl-move", t.nav_move);
  setText("nav-lbl-insights", t.nav_insights);
  setText("fam-eyebrow", t.fam_eyebrow);
  setText("fam-sub", t.fam_sub);
  setText("lbl-invite-code", t.invite_lbl);
  setText("lbl-copy", t.copy);
  setText("btn-add-parent", t.add_parent);
  setText("btn-switch-account", t.switch_acc);
  setText("today-plan-eyebrow", t.today_plan_eyebrow);
  setText("lbl-listen-plan", t.listen);
  setText("entry-eyebrow", t.entry_eyebrow);
  setText("entry-sub", t.entry_sub);
  setText("meals-plan-eyebrow", t.assigned_meal_eyebrow);
  setText("log-meal-title", t.log_meal_title);
  setText("log-meal-sub", t.log_meal_sub);
  setText("lbl-open-camera", t.open_cam);
  setText("lbl-snap-photo", t.snap_photo);
  setText("lbl-upload-photo", t.upload_photo);
  document.getElementById("describe-meal-input").placeholder = t.type_meal_ph;
  setText("lbl-analyze-btn", t.check_btn);
  setText("chip-breakfast", t.breakfast);
  setText("chip-lunch", t.lunch);
  setText("chip-snack", t.snack);
  setText("chip-dinner", t.dinner);
  setText("lbl-popular-plates", t.popular_plates);
  setText("lbl-packaged-foods", t.packaged_foods);
  setText("lbl-targets-title", t.targets_title);
  setText("lbl-reset-meals", t.reset);
  setText("lbl-next-meal-title", t.next_meal_title);
  setText("move-plan-eyebrow", t.assigned_routine);
  setText("seg-overview", t.seg_overview);
  setText("seg-sleep", t.seg_sleep);
  setText("seg-vitals", t.seg_vitals);
  setText("seg-journal", t.seg_journal);
  setText("seg-profile", t.seg_profile);
  setText("ins-brief-eyebrow", t.daily_intel);
  document.getElementById("coach-input").placeholder = t.coach_ph;
  setText("lbl-ask-coach", t.ask);
  setText("lbl-coach-badge", t.coach_badge);
  setText("lbl-eb-title", t.eb_title);
  setText("lbl-eb-sub", t.eb_sub);
  setText("lbl-stress-title", t.stress_title);
  setText("lbl-stress-sub", t.stress_sub);
  setText("lbl-timeline-title", t.timeline_title);
  setText("lbl-sleep-stages", t.sleep_stages);
  setText("sleep-stages-sub", t.sleep_stages_sub);
  setText("lbl-sleep-bank", t.sleep_bank);
  setText("lbl-rec-strain-trend", t.rec_strain);
  setText("lbl-vitals-title", t.health_monitor);
  setText("btn-sync-wearable", t.sync_wearable);
  setText("btn-export-csv", t.export_csv);
  setText("lbl-log-vitals", t.log_vitals);
  setText("lbl-vit-sys", t.vit_sys);
  setText("lbl-vit-dia", t.vit_dia);
  setText("lbl-vit-fbs", t.vit_fbs);
  setText("lbl-vit-ppbs", t.vit_ppbs);
  setText("lbl-vit-rhr", t.vit_rhr);
  setText("lbl-vit-spo2", t.vit_spo2);
  setText("btn-save-vitals", t.save_vitals);
  setText("lbl-journal-title", t.journal_title);
  setText("lbl-sleep-hrs", t.sleep_hrs);
  setText("lbl-nap-min", t.nap_min);
  setText("lbl-mood", t.mood);
  setText("lbl-pain", t.pain);
  setText("lbl-habits", t.habits);
  setText("btn-save-journal", t.save_checkin);
  setText("lbl-corr-title", t.corr_title);
  setText("lbl-prof-title", t.prof_title);
  setText("lbl-p-name", t.p_name);
  setText("lbl-p-age", t.p_age);
  setText("lbl-p-sex", t.p_sex);
  setText("opt-f", t.female);
  setText("opt-m", t.male);
  setText("lbl-p-weight", t.p_weight);
  setText("lbl-p-height", t.p_height);
  setText("lbl-p-sleep", t.p_sleep);
  setText("lbl-p-ailments", t.p_ailments);
  setText("lbl-p-gemini", t.p_gemini);
  setText("btn-save-prof", t.save_prof);
  setText("acc-modal-title", t.acc_title);
  setText("lbl-demo-switcher", t.demo_lbl);
  setText("auth-tab-create", t.auth_create);
  setText("auth-tab-join", t.auth_join);
  setText("auth-tab-login", t.auth_login);
  setText("btn-reg-submit", t.btn_reg);
  setText("btn-join-submit", t.btn_join);
  setText("btn-login-submit", t.btn_login);
  setText("plan-modal-title", t.manage_title);
  setText("ptab-meal", t.meal_plan);
  setText("ptab-fitness", t.fitness_plan);
  setText("btn-save-meal-plan", t.assign_meal);
  setText("btn-save-fitness-plan", t.assign_fit);
  setText("add-parent-title", t.add_parent_title);
  setText("btn-create-parent", t.btn_create_parent);
  setText("confirm-title", t.confirm_title);
  setText("confirm-yes", t.reset);
  setText("confirm-no", t.cancel);
  setText("btn-timer-done", t.complete);
  setText("btn-timer-close", t.close);
}

function toggleRoleView() {
  viewMode = viewMode === "family" ? "parent" : "family";
  renderApp();
}

function switchTab(tabId) {
  viewMode = "parent";
  document.querySelectorAll(".tab-pane").forEach(p => p.classList.remove("active"));
  document.querySelectorAll(".bnav-btn").forEach(b => b.classList.remove("active"));
  document.getElementById(`pane-${tabId}`).classList.add("active");
  document.getElementById(`bnav-${tabId}`).classList.add("active");
  syncShellVisibility();
  if (tabId !== "meals" && cameraStream) stopCamera();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function openInsightsSection(sub) {
  switchTab("insights");
  const btn = document.getElementById(`seg-${sub}`);
  setInsightsSub(sub, btn);
}

function setInsightsSub(sub, btn) {
  document.querySelectorAll(".insights-sub").forEach(s => s.classList.remove("active"));
  document.querySelectorAll("#insights-subnav .seg-btn").forEach(b => b.classList.remove("active"));
  document.getElementById(`ins-${sub}`).classList.add("active");
  if (btn) btn.classList.add("active");
}

function syncShellVisibility() {
  const isFam = viewMode === "family";
  document.getElementById("view-family").classList.toggle("active", isFam);
  document.getElementById("parent-bottom-nav").style.display = isFam ? "none" : "grid";
  document.querySelectorAll(".tab-pane").forEach(p => {
    if (isFam) p.style.display = "none";
    else p.style.display = "";
  });
  setText("lbl-mode-switch", isFam ? I18N[currentLang].to_parent : I18N[currentLang].to_family);
}

function renderApp() {
  if (!dash || !familyOverview) return;
  const isHi = currentLang === "hi";
  setText("top-family-chip", familyOverview.family_name);
  const rel = isHi ? dash.profile.relation_hi : dash.profile.relation_en;
  setText("top-active-sub", `${dash.profile.name} • ${rel}`);
  syncShellVisibility();
  renderFamilyPortal();
  renderTodayTab();
  renderMealsTab();
  renderMoveTab();
  renderInsightsTab();
  if (currentAnalysis) renderAnalysisResult(currentAnalysis);
}

// ==============================================================================
// FAMILY CAREGIVER PORTAL
// ==============================================================================
function renderFamilyPortal() {
  const t = I18N[currentLang];
  const isHi = currentLang === "hi";
  setText("fam-heading", familyOverview.family_name);
  setText("val-invite-code", familyOverview.invite_code);

  const grid = document.getElementById("family-parents-grid");
  grid.innerHTML = (familyOverview.members || []).map(m => {
    const rel = isHi ? m.profile.relation_hi : m.profile.relation_en;
    const mp = m.assigned_meal_plan;
    const fp = m.assigned_fitness_plan;
    const mpName = mp ? (isHi ? mp.plan_name_hi : mp.plan_name_en) : "-";
    const fpName = fp ? (isHi ? fp.plan_name_hi : fp.plan_name_en) : "-";
    const alerts = isHi ? m.alerts_hi : m.alerts_en;
    const zoneCls = m.systems.recovery.zone === "green" ? "green" : (m.systems.recovery.zone === "amber" ? "amber" : "red");
    return `
      <div class="calm-card">
        <div class="parent-card-head">
          <div>
            <h2 class="section-h2">${m.profile.name}</h2>
            <p class="muted-txt">${rel} • ${m.profile.age} ${isHi ? "वर्ष" : "yrs"} • ${m.profile.wearable_source}</p>
          </div>
          <span class="pill-badge ${zoneCls}">${t.recovery} ${m.systems.recovery.score}%</span>
        </div>

        <div class="mini-rings-row">
          <div class="mini-stat"><strong style="color:var(--orange);">${Math.round(m.systems.strain.score)}%</strong><span>${t.strain}</span></div>
          <div class="mini-stat"><strong style="color:var(--indigo);">${m.systems.sleep.hours}h</strong><span>${t.sleep}</span></div>
          <div class="mini-stat"><strong style="color:var(--sky);">${m.systems.energy_bank.score}%</strong><span>${t.eb_title}</span></div>
        </div>

        <div class="plan-pill-row">
          <div><strong>🍽️ ${mpName}</strong> — ${mp ? `${mp.completed_count}/${mp.total_count} ${t.done_suffix}` : ""}</div>
          <div><strong>🧘 ${fpName}</strong> — ${fp ? `${fp.completed_count}/${fp.total_count} ${t.done_suffix}` : ""}</div>
          <div class="muted-txt">BP ${m.vitals.bp_systolic}/${m.vitals.bp_diastolic} • ${t.vit_fbs} ${m.vitals.blood_sugar_fasting} mg/dL • RHR ${m.vitals.resting_hr}</div>
        </div>

        ${alerts.map(a => `<div class="alert-chip">⚠️ ${a}</div>`).join("")}

        <div class="row-gap wrap-gap" style="margin-top:0.85rem;">
          <button class="primary-btn small" onclick="openPlanModal(${m.id})">${t.manage_plans}</button>
          <button class="soft-btn small" onclick="jumpToParentInsights(${m.id})">${t.deep_assess}</button>
          <button class="soft-btn small" onclick="switchToParentMember(${m.id})">${t.view_parent}</button>
        </div>
      </div>
    `;
  }).join("");
}

async function switchToParentMember(mid) {
  activeMemberId = mid;
  viewMode = "parent";
  await refreshAll();
  switchTab("today");
}

async function jumpToParentInsights(mid) {
  activeMemberId = mid;
  viewMode = "parent";
  await refreshAll();
  openInsightsSection("overview");
}

function copyInviteCode() {
  const code = familyOverview.invite_code || "";
  if (navigator.clipboard) navigator.clipboard.writeText(code).catch(() => {});
  showToast(I18N[currentLang].toast_copied);
}

// ==============================================================================
// PARENT MODE: TODAY (SERENE HOME)
// ==============================================================================
function renderTodayTab() {
  const t = I18N[currentLang];
  const isHi = currentLang === "hi";
  const sys = dash.systems;

  setText("parent-greeting", t.namaste(dash.profile.name));
  setText("parent-date-sub", t.tap_ring);

  const z = sys.recovery.zone;
  const rPill = document.getElementById("today-recovery-pill");
  rPill.className = `pill-badge ${z === "green" ? "green" : (z === "amber" ? "amber" : "red")}`;
  rPill.innerText = z === "green" ? t.ready : (z === "amber" ? t.pace : t.rest);

  const rings = [
    { name: t.strain, val: `${Math.round(sys.strain.score)}%`, pct: sys.strain.score, color: "var(--orange)", meta: `${t.target} ${sys.strain.target_min}–${sys.strain.target_max}%`, go: () => switchTab("move") },
    { name: t.recovery, val: `${sys.recovery.score}%`, pct: sys.recovery.score, color: "var(--green)", meta: `HRV ${sys.recovery.hrv_ms} • RHR ${sys.recovery.resting_hr}`, go: () => openInsightsSection("overview") },
    { name: t.sleep, val: `${sys.sleep.score}%`, pct: sys.sleep.score, color: "var(--indigo)", meta: `${sys.sleep.hours}h`, go: () => openInsightsSection("sleep") },
  ];
  const r = 36, circ = 2 * Math.PI * r;
  document.getElementById("today-rings-row").innerHTML = rings.map((rg, idx) => `
    <div class="ring-tile" onclick="handleRingTap(${idx})">
      <div class="ring-svg">
        <svg viewBox="0 0 88 88">
          <circle class="ring-track" cx="44" cy="44" r="${r}" />
          <circle class="ring-arc" cx="44" cy="44" r="${r}" stroke="${rg.color}" stroke-dasharray="${circ}" stroke-dashoffset="${circ * (1 - Math.max(0.04, Math.min(1, rg.pct / 100)))}" />
        </svg>
        <div class="ring-center" style="color:${rg.color};">${rg.val}</div>
      </div>
      <div class="ring-name">${rg.name}</div>
      <div class="ring-meta">${rg.meta}</div>
    </div>
  `).join("");

  // Today's Care Plan Tile
  const mp = dash.assigned_meal_plan;
  const fp = dash.assigned_fitness_plan;
  setText("today-plan-title", t.plan_from((mp && mp.assigned_by_name) || (fp && fp.assigned_by_name) || "Family"));
  const noteEl = document.getElementById("today-caregiver-note");
  const noteTxt = mp ? (isHi ? mp.caregiver_note_hi : mp.caregiver_note_en) : "";
  if (noteTxt) { noteEl.style.display = "block"; noteEl.innerText = `"${noteTxt}"`; } else { noteEl.style.display = "none"; }

  const nextMealSlot = mp ? Object.values(mp.slots).find(s => !s.completed) : null;
  document.getElementById("today-next-meal-tile").innerHTML = nextMealSlot ? `
    <div class="tile-media-row">
      <img class="tile-thumb" src="${nextMealSlot.image || '/sample_foods/thali.jpg'}" alt="">
      <div>
        <span class="tiny-lbl">${t.next_meal} • ${nextMealSlot.time}</span>
        <strong>${isHi ? nextMealSlot.name_hi : nextMealSlot.name_en}</strong>
      </div>
    </div>
    <div class="row-gap">
      <button class="primary-btn small" style="flex:1;" onclick="completePlanMeal('${nextMealSlot.slot_key}')">✓ ${t.i_ate_this}</button>
      <button class="soft-btn small" onclick="switchTab('meals')">📸 ${t.snap_food}</button>
    </div>
  ` : `<div class="muted-txt" style="padding:0.8rem 0;">✅ ${t.all_meals_done}</div>`;

  const nextEx = fp ? (fp.exercises.find(e => !e.completed) || null) : null;
  document.getElementById("today-next-ex-tile").innerHTML = nextEx ? `
    <div class="tile-media-row">
      <img class="tile-thumb" src="${nextEx.image_file}" alt="">
      <div>
        <span class="tiny-lbl">${t.next_ex}</span>
        <strong>${isHi ? nextEx.name_hi : nextEx.name_en}</strong>
        <div class="tiny-lbl">${isHi ? nextEx.duration_hi : nextEx.duration_en}</div>
      </div>
    </div>
    <div class="row-gap">
      <button class="accent-btn small" style="flex:1;" onclick="openTimer('${nextEx.id}')">⏱ ${t.start_timer}</button>
      <button class="soft-btn small" onclick="logWorkout('${nextEx.id}')">✓</button>
    </div>
  ` : `<div class="muted-txt" style="padding:0.8rem 0;">✅ ${t.all_ex_done}</div>`;

  // 1-Tap Care Strip
  const ns = sys.nutrition_score;
  setText("strip-water-lbl", t.water_lbl(ns.water_glasses, ns.water_goal));
  setText("strip-water-cta", t.plus_glass);
  const medsDone = Boolean(dash.journal.habits.medicines_on_time);
  document.getElementById("strip-meds-btn").classList.toggle("done", medsDone);
  setText("strip-meds-lbl", t.meds_lbl);
  setText("strip-meds-cta", medsDone ? `✓ ${t.meds_done}` : t.meds_todo);
  setText("strip-snap-lbl", t.snap_food);
  setText("strip-snap-cta", t.snap_cta);
  setText("entry-headline", t.entry_headline(sys.energy_bank.score));
}

function handleRingTap(idx) {
  if (idx === 0) switchTab("move");
  else if (idx === 1) openInsightsSection("overview");
  else openInsightsSection("sleep");
}

async function completePlanMeal(slotKey) {
  await apiFetch(`/api/member/${activeMemberId}/complete-plan-meal`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slot_key: slotKey }),
  });
  showToast(I18N[currentLang].toast_meal_ok);
  await refreshAll();
}

async function logWater(delta) {
  await apiFetch("/api/log-water", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_id: activeMemberId, delta }),
  });
  showToast(I18N[currentLang].toast_water);
  await refreshAll();
}

async function toggleQuickHabit(hid) {
  await apiFetch("/api/journal", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_id: activeMemberId, toggle_habit: hid }),
  });
  showToast(I18N[currentLang].toast_meds_ok);
  await refreshAll();
}

// ==============================================================================
// MEALS TAB (CHECKLIST + PHOTO + VOICE + PACKAGED + GLUCOSE CURVE)
// ==============================================================================
function renderMealsTab() {
  const t = I18N[currentLang];
  const isHi = currentLang === "hi";
  const mp = dash.assigned_meal_plan;

  setText("meals-plan-name", mp ? (isHi ? mp.plan_name_hi : mp.plan_name_en) : "-");
  setText("meals-adherence-pill", mp ? `${mp.completed_count} / ${mp.total_count} ${t.done_suffix}` : "0 / 4");
  document.getElementById("meals-slot-list").innerHTML = mp ? Object.values(mp.slots).map(s => `
    <div class="slot-row ${s.completed ? 'done' : ''}">
      <img class="slot-thumb" src="${s.image || '/sample_foods/thali.jpg'}" alt="">
      <div class="slot-meta">
        <strong>${isHi ? s.name_hi : s.name_en}</strong>
        <span>${t[s.slot_key] || s.slot_key} • ${s.time} • ${s.cal} ${t.kcal}</span>
      </div>
      ${s.completed ? `<span class="pill-badge green">✓</span>` : `<button class="primary-btn small" onclick="completePlanMeal('${s.slot_key}')">${t.i_ate_this}</button>`}
    </div>
  `).join("") : "";

  document.getElementById("presets-container").innerHTML = presets.map(p => `
    <div class="preset-card" onclick="analyzeFood({food_id:'${p.id}'})">
      <img src="${p.image}" alt="${isHi ? p.name_hi : p.name_en}" loading="lazy">
      <div class="preset-card-body">
        <strong>${isHi ? p.name_hi : p.name_en}</strong>
        <span>${(isHi ? p.tags_hi : p.tags_en).slice(0, 2).join(" • ")}</span>
      </div>
    </div>
  `).join("");

  document.getElementById("packaged-container").innerHTML = packagedFoods.map(pf => `
    <button class="packaged-item" type="button" onclick="analyzeFood({barcode:'${pf.barcode}'})">
      <div><strong>${isHi ? pf.name_hi : pf.name_en}</strong><span>${pf.brand} • ${pf.cal} ${t.kcal}</span></div>
      <span class="pill-badge blue">${isHi ? pf.tag_hi : pf.tag_en}</span>
    </button>
  `).join("");

  const c = dash.consumed, tg = dash.targets;
  const rows = [
    { lbl: t.protein, cur: c.protein, max: tg.protein, u: t.g, col: "var(--green)" },
    { lbl: t.calcium, cur: c.calcium, max: tg.calcium, u: t.mg, col: "var(--sky)" },
    { lbl: t.fiber, cur: c.fiber, max: tg.fiber, u: t.g, col: "var(--indigo)" },
    { lbl: t.calories, cur: c.calories, max: tg.calories, u: t.kcal, col: "var(--orange)" },
  ];
  document.getElementById("meals-macro-bars").innerHTML = rows.map(r => {
    const pct = Math.min(100, Math.round((r.cur / (r.max || 1)) * 100));
    return `<div><div class="bar-label-row"><span>${r.lbl}</span><span>${Math.round(r.cur)} / ${Math.round(r.max)} ${r.u}</span></div><div class="bar-bg"><div class="bar-fill" style="width:${pct}%;background:${r.col};"></div></div></div>`;
  }).join("");

  document.getElementById("meals-logged-list").innerHTML = dash.meals.map(m => `
    <div class="logged-row">
      <div><strong>${isHi ? m.dish_name_hi : m.dish_name_en}</strong><div class="tiny-lbl">${Math.round(m.calories)} ${t.kcal} • ${t.quality} ${m.food_quality_score}</div></div>
      <button class="del-btn" onclick="deleteMeal(${m.id})">${t.remove}</button>
    </div>
  `).join("");

  document.getElementById("recommendations-container").innerHTML = dash.recommendations.map(rec => `
    <div class="rec-tile">
      <div class="row-between"><strong>${isHi ? rec.title_hi : rec.title_en}</strong><span class="pill-badge orange">~${rec.calories}</span></div>
      <div class="tiny-lbl" style="margin:0.25rem 0;">${isHi ? rec.portion_hi : rec.portion_en}</div>
      <div class="row-gap wrap-gap" style="margin:0.4rem 0;">
        <span class="pill-badge green">${isHi ? rec.protein_boost_hi : rec.protein_boost_en}</span>
        <span class="pill-badge blue">${isHi ? rec.calcium_boost_hi : rec.calcium_boost_en}</span>
      </div>
      <p class="muted-txt" style="margin-bottom:0.5rem;">${isHi ? rec.why_for_you_hi : rec.why_for_you_en}</p>
      <button class="primary-btn small" onclick="logRecMeal('${encodeURIComponent(JSON.stringify(rec))}')">+ ${t.add_diary}</button>
    </div>
  `).join("");
}

function setMealType(mt, btn) {
  currentMealType = mt;
  document.querySelectorAll(".meal-chips-row .chip-btn").forEach(b => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
}

function startVoiceMealInput() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { showToast(I18N[currentLang].toast_voice_err); return; }
  const rec = new SR();
  rec.lang = currentLang === "hi" ? "hi-IN" : "en-IN";
  rec.onresult = (ev) => {
    const txt = ev.results[0][0].transcript;
    document.getElementById("describe-meal-input").value = txt;
    analyzeFood({ dish_name: txt });
  };
  rec.start();
}

async function startCamera() {
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    const v = document.getElementById("camera-video");
    v.srcObject = cameraStream; v.style.display = "block";
    document.getElementById("preview-img").style.display = "none";
    document.getElementById("camera-preview-wrap").style.display = "block";
    document.getElementById("btn-snap-photo").style.display = "inline-flex";
    document.getElementById("btn-start-camera").style.display = "none";
  } catch (_) {
    showToast(I18N[currentLang].toast_cam_err);
  }
}
function stopCamera() {
  if (cameraStream) { cameraStream.getTracks().forEach(x => x.stop()); cameraStream = null; }
  document.getElementById("camera-video").style.display = "none";
  document.getElementById("btn-snap-photo").style.display = "none";
  document.getElementById("btn-start-camera").style.display = "inline-flex";
}
function snapPhoto() {
  const v = document.getElementById("camera-video");
  const cv = document.createElement("canvas");
  cv.width = v.videoWidth || 640; cv.height = v.videoHeight || 480;
  cv.getContext("2d").drawImage(v, 0, 0, cv.width, cv.height);
  const b64 = cv.toDataURL("image/jpeg", 0.85);
  stopCamera();
  const img = document.getElementById("preview-img");
  img.src = b64; img.style.display = "block";
  analyzeFood({ image_base64: b64 });
}
function handleFileUpload(ev) {
  const file = ev.target.files[0]; if (!file) return;
  const rd = new FileReader();
  rd.onload = (e) => {
    const img = document.getElementById("preview-img");
    img.src = e.target.result; img.style.display = "block";
    document.getElementById("camera-preview-wrap").style.display = "block";
    analyzeFood({ image_base64: e.target.result, dish_name: file.name });
  };
  rd.readAsDataURL(file);
}
function analyzeDescribedMeal(e) {
  e.preventDefault();
  const val = document.getElementById("describe-meal-input").value.trim();
  if (val) analyzeFood({ dish_name: val });
}
async function analyzeFood(extra) {
  const card = document.getElementById("analysis-result-card");
  card.style.display = "block";
  card.innerHTML = `<div class="muted-txt" style="text-align:center;padding:1.2rem;">⏳ ...</div>`;
  const res = await apiFetch("/api/analyze-food", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_id: activeMemberId, meal_type: currentMealType, ...extra }),
  });
  currentAnalysis = res;
  renderAnalysisResult(res);
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}
function renderAnalysisResult(a) {
  const t = I18N[currentLang], isHi = currentLang === "hi";
  const tot = a.totals || {};
  const giLbl = a.glycemic_impact === "low" ? t.gi_low : (a.glycemic_impact === "moderate" ? t.gi_moderate : t.gi_high);
  const notes = isHi ? (a.health_notes_hi || []) : (a.health_notes_en || []);
  document.getElementById("analysis-result-card").innerHTML = `
    <div class="row-between wrap-gap">
      <div>
        <div class="row-gap wrap-gap" style="margin-bottom:0.35rem;">
          <span class="pill-badge green">${t.quality} ${a.food_quality_score}/100</span>
          <span class="pill-badge ${a.glycemic_impact === 'low' ? 'blue' : 'amber'}">${giLbl}</span>
        </div>
        <h3 class="section-h2">${isHi ? a.dish_name_hi : a.dish_name_en}</h3>
        <p class="muted-txt">${isHi ? a.subtitle_hi : a.subtitle_en}</p>
      </div>
      <button class="soft-btn small" onclick="speakMealResult()">🔊</button>
    </div>
    <div class="macros-row">
      <div class="macro-tile"><strong style="color:var(--orange);">${tot.calories}</strong><span>${t.calories}</span></div>
      <div class="macro-tile"><strong style="color:var(--green);">${tot.protein}${t.g}</strong><span>${t.protein}</span></div>
      <div class="macro-tile"><strong style="color:var(--sky);">${tot.calcium}${t.mg}</strong><span>${t.calcium}</span></div>
      <div class="macro-tile"><strong style="color:var(--indigo);">${tot.fiber}${t.g}</strong><span>${t.fiber}</span></div>
      <div class="macro-tile"><strong>${tot.sodium}${t.mg}</strong><span>${t.sodium}</span></div>
    </div>
    <div class="tiny-lbl">${t.glucose_title}</div>
    <div class="chart-box" style="height:95px;">${buildAreaSvg(a.glucose_curve || [], "var(--indigo)", "gcGrad", 220)}</div>
    <ul class="clean-list" style="margin:0.65rem 0;">${notes.map(n => `<li>${n}</li>`).join("")}</ul>
    <button class="primary-btn" onclick="logCurrentAnalysis()">✓ ${t.add_diary}</button>
  `;
}
async function logCurrentAnalysis() {
  if (!currentAnalysis) return;
  await apiFetch("/api/log-meal", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_id: activeMemberId, ...currentAnalysis }),
  });
  showToast(I18N[currentLang].toast_meal_ok);
  await refreshAll();
}
async function logRecMeal(enc) {
  const r = JSON.parse(decodeURIComponent(enc));
  await apiFetch("/api/log-meal", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      member_id: activeMemberId, meal_type: "dinner", dish_name_en: r.title_en, dish_name_hi: r.title_hi,
      totals: { calories: r.calories, protein: 16.5, carbs: 28, fat: 6, fiber: 6.5, calcium: 260, sodium: 180, potassium: 300 },
      health_notes_en: [r.why_for_you_en], health_notes_hi: [r.why_for_you_hi],
      food_quality_score: 91, glycemic_impact: "low",
    }),
  });
  showToast(I18N[currentLang].toast_meal_ok);
  await refreshAll();
}
async function deleteMeal(id) {
  await apiFetch(`/api/meal/${id}`, { method: "DELETE" });
  await refreshAll();
}
function confirmResetMeals() {
  openConfirm(I18N[currentLang].confirm_reset, async () => {
    await apiFetch("/api/clear-today", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
    await refreshAll();
  });
}

// ==============================================================================
// MOVE TAB (FITNESS & ILLUSTRATED EXERCISES)
// ==============================================================================
function renderMoveTab() {
  const t = I18N[currentLang], isHi = currentLang === "hi";
  const fp = dash.assigned_fitness_plan, st = dash.systems.strain;
  setText("move-plan-name", fp ? (isHi ? fp.plan_name_hi : fp.plan_name_en) : "-");
  setText("move-strain-line", `${t.target} ${st.target_min}–${st.target_max}% • ${st.steps} steps`);
  setText("move-adherence-pill", fp ? `${fp.completed_count} / ${fp.total_count} ${t.done_suffix}` : "0 / 3");
  document.getElementById("move-load-bars").innerHTML = `
    <div><div class="bar-label-row"><span>${t.cardio_load}</span><span>${st.cardio_load}</span></div><div class="bar-bg"><div class="bar-fill" style="width:${Math.min(100, st.cardio_load * 2)}%;background:var(--orange);"></div></div></div>
    <div><div class="bar-label-row"><span>${t.muscular_load}</span><span>${st.muscular_load}</span></div><div class="bar-bg"><div class="bar-fill" style="width:${Math.min(100, st.muscular_load * 2)}%;background:var(--green);"></div></div></div>
  `;

  document.getElementById("exercise-cards-container").innerHTML = dash.exercises.map(ex => {
    const name = isHi ? ex.name_hi : ex.name_en;
    const tag = ex.is_assigned ? t.assigned_tag : (ex.is_recommended ? t.rec_tag : t.general_tag);
    return `
      <div class="ex-card ${ex.is_assigned ? 'assigned' : ''}">
        <div class="ex-img-box">
          <img src="${ex.image_file}" alt="${name}" loading="lazy">
          <span class="ex-cat-badge">${isHi ? ex.category_hi : ex.category_en}</span>
        </div>
        <div class="ex-body">
          <div>
            <span class="pill-badge ${ex.is_assigned ? 'green' : 'blue'}">${tag}</span>
            <h3 class="section-h3" style="margin:0.35rem 0 0.2rem;">${name}</h3>
            <p class="muted-txt" style="margin-bottom:0.45rem;">${isHi ? ex.description_hi : ex.description_en}</p>
            <ol class="ex-steps">${(isHi ? ex.steps_hi : ex.steps_en).map(s => `<li>${s}</li>`).join("")}</ol>
            <div class="ex-prec" style="margin-top:0.5rem;"><strong>${t.precaution}:</strong> ${isHi ? ex.precautions_hi : ex.precautions_en}</div>
          </div>
          <div class="row-gap wrap-gap">
            <button class="primary-btn small" style="flex:1;" onclick="openTimer('${ex.id}')">⏱ ${t.timer} (${isHi ? ex.duration_hi : ex.duration_en})</button>
            <button class="accent-btn small" onclick="logWorkout('${ex.id}')">✓ ${t.log_ex}</button>
            <button class="soft-btn small" onclick="speakExercise('${ex.id}')">🔊</button>
          </div>
        </div>
      </div>
    `;
  }).join("");
}

async function logWorkout(exId) {
  await apiFetch("/api/log-workout", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_id: activeMemberId, exercise_id: exId }),
  });
  showToast(I18N[currentLang].toast_ex_ok);
  await refreshAll();
}

function openTimer(exId) {
  const ex = dash.exercises.find(e => e.id === exId);
  if (!ex) return;
  timerEx = ex;
  const isHi = currentLang === "hi";
  setText("timer-title", isHi ? ex.name_hi : ex.name_en);
  setText("timer-sub", isHi ? ex.duration_hi : ex.duration_en);
  timerLeft = ex.timer_seconds || 60;
  timerRunning = true;
  updateTimerDisplay();
  setText("btn-timer-toggle", I18N[currentLang].pause);
  document.getElementById("timer-modal").classList.add("active");
  clearInterval(timerInterval);
  timerInterval = setInterval(() => {
    if (!timerRunning) return;
    timerLeft--;
    updateTimerDisplay();
    if (timerLeft <= 0) finishTimedExercise();
  }, 1000);
}
function updateTimerDisplay() {
  setText("timer-display", `${String(Math.floor(timerLeft / 60)).padStart(2, "0")}:${String(timerLeft % 60).padStart(2, "0")}`);
}
function toggleTimer() {
  timerRunning = !timerRunning;
  setText("btn-timer-toggle", timerRunning ? I18N[currentLang].pause : I18N[currentLang].resume);
}
async function finishTimedExercise() {
  const ex = timerEx;
  closeTimer();
  if (ex) await logWorkout(ex.id);
}
function closeTimer() {
  clearInterval(timerInterval); timerRunning = false;
  document.getElementById("timer-modal").classList.remove("active");
}

// ==============================================================================
// INSIGHTS TAB (FULL BEVEL DEEP ASSESSMENT)
// ==============================================================================
function renderInsightsTab() {
  const t = I18N[currentLang], isHi = currentLang === "hi";
  const sys = dash.systems, brief = isHi ? dash.briefing_hi : dash.briefing_en;

  setText("intel-headline", brief.headline);
  setText("intel-summary", brief.summary);
  document.getElementById("intel-actions-list").innerHTML = brief.actions.map(a => `<li>${a}</li>`).join("");
  setText("eb-val", `${sys.energy_bank.score}%`);
  setText("stress-val", `${sys.stress.score}`);
  document.getElementById("eb-chart-wrap").innerHTML = buildAreaSvg(sys.energy_bank.curve, "var(--sky)", "ebGrad", 100);
  document.getElementById("stress-chart-wrap").innerHTML = buildBarSvg(sys.stress.curve, "var(--pink)");

  const tl = dash.timeline || [];
  document.getElementById("timeline-list").innerHTML = tl.length ? tl.map(x => `
    <div class="tl-row">
      <div class="tl-icon">${x.kind === "meal" ? "🍽️" : (x.kind === "workout" ? "🧘" : "🩺")}</div>
      <div class="tl-body"><strong>${isHi ? x.title_hi : x.title_en}</strong><span>${isHi ? x.meta_hi : x.meta_en}</span></div>
      <span class="tl-time">${x.time}</span>
    </div>
  `).join("") : `<p class="muted-txt">${t.timeline_empty}</p>`;

  // Sleep Stages
  const sl = sys.sleep;
  const totalSt = Math.max(1, sl.deep_min + sl.rem_min + sl.core_min + sl.awake_min);
  setText("sleep-bedtime-pill", `${t.bedtime} ${sl.recommended_bedtime}`);
  document.getElementById("sleep-stages-bar").innerHTML = `
    <div class="stages-bar">
      <div style="width:${(sl.deep_min / totalSt) * 100}%;background:var(--indigo);"></div>
      <div style="width:${(sl.rem_min / totalSt) * 100}%;background:var(--sky);"></div>
      <div style="width:${(sl.core_min / totalSt) * 100}%;background:var(--accent);"></div>
      <div style="width:${(sl.awake_min / totalSt) * 100}%;background:var(--amber);"></div>
    </div>
  `;
  document.getElementById("sleep-stages-legend").innerHTML = `
    <span><i class="legend-dot" style="background:var(--indigo);"></i>${t.deep} ${sl.deep_min}m</span>
    <span><i class="legend-dot" style="background:var(--sky);"></i>${t.rem} ${sl.rem_min}m</span>
    <span><i class="legend-dot" style="background:var(--accent);"></i>${t.core} ${sl.core_min}m</span>
    <span><i class="legend-dot" style="background:var(--amber);"></i>${t.awake} ${sl.awake_min}m</span>
  `;
  setText("sleep-bank-pill", `${sl.sleep_bank_hours >= 0 ? "+" : ""}${sl.sleep_bank_hours}h`);
  document.getElementById("sleep-bank-chart").innerHTML = buildSleepBankSvg(dash.history_7d, sl.goal_hours);
  document.getElementById("rec-strain-chart").innerHTML = buildDualLineSvg(dash.history_7d);

  // Vitals
  const v = dash.vitals.latest || {};
  setText("wearable-status-line", `${dash.profile.wearable_source} • ${dash.profile.last_sync_at || ""}`);
  document.getElementById("vitals-cards-grid").innerHTML = `
    <div class="vital-tile"><span class="tiny-lbl">BP</span><strong>${v.bp_systolic}/${v.bp_diastolic}</strong><span class="pill-badge ${v.bp_systolic <= 130 ? 'green' : 'amber'}">mmHg</span></div>
    <div class="vital-tile"><span class="tiny-lbl">${t.vit_fbs}</span><strong>${v.blood_sugar_fasting}</strong><span class="pill-badge ${v.blood_sugar_fasting <= 125 ? 'green' : 'amber'}">mg/dL</span></div>
    <div class="vital-tile"><span class="tiny-lbl">${t.vit_rhr}</span><strong>${v.resting_hr}</strong><span class="pill-badge green">bpm</span></div>
    <div class="vital-tile"><span class="tiny-lbl">HRV</span><strong>${v.hrv_ms}</strong><span class="pill-badge blue">ms</span></div>
    <div class="vital-tile"><span class="tiny-lbl">${t.vit_spo2}</span><strong>${v.spo2}%</strong><span class="pill-badge blue">SpO2</span></div>
    <div class="vital-tile"><span class="tiny-lbl">Resp</span><strong>${v.resp_rate}</strong><span class="pill-badge purple">/min</span></div>
  `;

  // Journal
  document.getElementById("inp-sleep-hrs").value = sl.hours;
  setText("val-sleep-hrs", `${sl.hours}h`);
  document.getElementById("inp-nap-min").value = sl.nap_minutes;
  setText("val-nap-min", `${sl.nap_minutes}m`);
  document.getElementById("mood-row").innerHTML = [1, 2, 3, 4, 5].map(n => `<button type="button" class="chip-btn ${n === journalMood ? 'active' : ''}" onclick="journalMood=${n};renderInsightsTab();">${n}</button>`).join("");
  document.getElementById("pain-row").innerHTML = [1, 2, 3, 4, 5].map(n => `<button type="button" class="chip-btn ${n === journalPain ? 'active' : ''}" onclick="journalPain=${n};renderInsightsTab();">${n}</button>`).join("");
  document.getElementById("habits-grid").innerHTML = (dash.journal.habit_catalog || []).map(h => {
    const on = Boolean(journalHabits[h.id]);
    return `<button type="button" class="habit-btn ${on ? (h.good ? 'good-on' : 'bad-on') : ''}" onclick="journalHabits['${h.id}']=!journalHabits['${h.id}'];renderInsightsTab();"><span>${h.icon} ${isHi ? h.name_hi : h.name_en}</span><span>${on ? "✓" : ""}</span></button>`;
  }).join("");
  document.getElementById("correlations-list").innerHTML = (dash.journal.correlations || []).map(c => `
    <div class="corr-row"><span>${c.icon} ${isHi ? c.name_hi : c.name_en}</span><span class="pill-badge ${c.delta_recovery > 0 ? 'green' : 'red'}">${c.delta_recovery > 0 ? '+' : ''}${c.delta_recovery}%</span></div>
  `).join("");

  // Profile form
  const p = dash.profile;
  document.getElementById("prof-name").value = p.name;
  document.getElementById("prof-age").value = p.age;
  document.getElementById("prof-sex").value = p.sex;
  document.getElementById("prof-weight").value = p.weight_kg;
  document.getElementById("prof-height").value = p.height_cm;
  document.getElementById("prof-sleep").value = p.sleep_goal_hours;
  const aSet = new Set(p.ailments || []);
  document.getElementById("ailments-chips").innerHTML = Object.entries(t.ailments).map(([k, lbl]) => `
    <label class="chip-label ${aSet.has(k) ? 'selected' : ''}" onclick="this.classList.toggle('selected')">
      <input type="checkbox" value="${k}" ${aSet.has(k) ? 'checked' : ''} style="display:none;"> ${lbl}
    </label>
  `).join("");
}

// SVG Chart Helpers
function buildAreaSvg(pts, color, gradId, maxY = 100) {
  if (!pts.length) return "";
  const w = 320, h = 108, px = 8, py = 12;
  const sx = (w - px * 2) / Math.max(1, pts.length - 1);
  const cs = pts.map((p, i) => [px + i * sx, h - py - (Math.min(maxY, p.value) / maxY) * (h - py * 2)]);
  const lp = cs.map((c, i) => `${i ? "L" : "M"}${c[0].toFixed(1)},${c[1].toFixed(1)}`).join(" ");
  const ap = `${lp} L${cs[cs.length - 1][0].toFixed(1)},${h - 4} L${cs[0][0].toFixed(1)},${h - 4} Z`;
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><defs><linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${color}" stop-opacity="0.34"/><stop offset="100%" stop-color="${color}" stop-opacity="0.02"/></linearGradient></defs><path d="${ap}" fill="url(#${gradId})"/><path d="${lp}" fill="none" stroke="${color}" stroke-width="3" stroke-linecap="round"/></svg>`;
}
function buildBarSvg(pts, color) {
  if (!pts.length) return "";
  const w = 320, h = 108, px = 8, cw = (w - px * 2) / pts.length;
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${pts.map((p, i) => {
    const bh = Math.max(8, (p.value / 100) * (h - 20));
    return `<rect x="${(px + i * cw + 2).toFixed(1)}" y="${(h - 10 - bh).toFixed(1)}" width="${(cw - 5).toFixed(1)}" height="${bh.toFixed(1)}" rx="4" fill="${color}" opacity="0.82"/>`;
  }).join("")}</svg>`;
}
function buildSleepBankSvg(hist, goal) {
  if (!hist.length) return "";
  const w = 340, h = 155, px = 14, cw = (w - px * 2) / hist.length, maxH = 10;
  const gy = h - 22 - (goal / maxH) * (h - 36);
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><line x1="${px}" y1="${gy}" x2="${w - px}" y2="${gy}" stroke="var(--accent)" stroke-dasharray="4 4" stroke-width="1.5"/>${hist.map((d, i) => {
    const bh = Math.max(8, (d.sleep_hours / maxH) * (h - 36)), x = px + i * cw + 5;
    return `<rect x="${x}" y="${h - 22 - bh}" width="${cw - 10}" height="${bh}" rx="6" fill="${d.sleep_hours >= goal ? 'var(--indigo)' : 'var(--amber)'}"/><text x="${x + (cw - 10) / 2}" y="${h - 6}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${d.day}</text>`;
  }).join("")}</svg>`;
}
function buildDualLineSvg(hist) {
  if (!hist.length) return "";
  const w = 340, h = 155, px = 16, sx = (w - px * 2) / Math.max(1, hist.length - 1);
  const pf = (k) => hist.map((d, i) => `${i ? "L" : "M"}${(px + i * sx).toFixed(1)},${(h - 22 - (d[k] / 100) * (h - 36)).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><path d="${pf('recovery_score')}" fill="none" stroke="var(--green)" stroke-width="3" stroke-linecap="round"/><path d="${pf('strain_score')}" fill="none" stroke="var(--orange)" stroke-width="3" stroke-linecap="round"/>${hist.map((d, i) => `<text x="${px + i * sx}" y="${h - 6}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${d.day}</text>`).join("")}</svg>`;
}

// ==============================================================================
// FORMS: COACH, VITALS, JOURNAL, PROFILE, WEARABLE, CSV, PLANS & AUTH
// ==============================================================================
async function askHealthCoach(e) {
  e.preventDefault();
  const inp = document.getElementById("coach-input"), q = inp.value.trim();
  if (!q) return;
  document.getElementById("coach-reply-box").style.display = "block";
  const res = await apiFetch("/api/coach", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, question: q, lang: currentLang }) });
  lastCoachReply = res.reply;
  setText("coach-reply-text", lastCoachReply);
  inp.value = "";
}
function adjustSleep(d) {
  const inp = document.getElementById("inp-sleep-hrs");
  const v = Math.max(3, Math.min(12, Math.round((parseFloat(inp.value) + d) * 2) / 2));
  inp.value = v; setText("val-sleep-hrs", `${v}h`);
}
async function saveJournal() {
  await apiFetch("/api/journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, sleep_hours: parseFloat(document.getElementById("inp-sleep-hrs").value), nap_minutes: parseInt(document.getElementById("inp-nap-min").value, 10), mood: journalMood, joint_pain_level: journalPain, habits: journalHabits }) });
  showToast(I18N[currentLang].toast_saved); await refreshAll();
}
async function saveVitals(e) {
  e.preventDefault();
  await apiFetch("/api/vitals", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, bp_systolic: +document.getElementById("vit-bp-sys").value, bp_diastolic: +document.getElementById("vit-bp-dia").value, blood_sugar_fasting: +document.getElementById("vit-fbs").value, blood_sugar_pp: +document.getElementById("vit-ppbs").value, resting_hr: +document.getElementById("vit-rhr").value, spo2: +document.getElementById("vit-spo2").value }) });
  showToast(I18N[currentLang].toast_saved); await refreshAll();
}
async function syncWearable() {
  await apiFetch("/api/wearable-sync", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
  showToast(I18N[currentLang].toast_synced); await refreshAll();
}
function exportHealthCsv() {
  const rows = [["Date", "SleepHrs", "Recovery", "Strain", "Stress", "EnergyBank"], ...dash.history_7d.map(d => [d.date, d.sleep_hours, d.recovery_score, d.strain_score, d.stress_score, d.energy_bank])];
  const blob = new Blob([rows.map(r => r.join(",")).join("\n")], { type: "text/csv" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${dash.profile.name}-health.csv`; a.click();
}
async function saveProfile(e) {
  e.preventDefault();
  const ailments = [...document.querySelectorAll("#ailments-chips input:checked")].map(c => c.value);
  await apiFetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, name: document.getElementById("prof-name").value, age: +document.getElementById("prof-age").value, sex: document.getElementById("prof-sex").value, weight_kg: +document.getElementById("prof-weight").value, height_cm: +document.getElementById("prof-height").value, sleep_goal_hours: +document.getElementById("prof-sleep").value, ailments, gemini_api_key: document.getElementById("prof-gemini").value }) });
  showToast(I18N[currentLang].toast_saved); await refreshAll();
}

// Caregiver Plan Modal
function openPlanModal(mid) {
  editingPlanMemberId = mid;
  const isHi = currentLang === "hi";
  const m = familyOverview.members.find(x => x.id === mid);
  selectedMealPlanId = (m && m.assigned_meal_plan && m.assigned_meal_plan.plan_id) || templates.meal_plans[0].id;
  selectedFitnessPlanId = (m && m.assigned_fitness_plan && m.assigned_fitness_plan.plan_id) || templates.fitness_plans[0].id;
  renderPlanTemplates();
  document.getElementById("plan-modal").classList.add("active");
}
function setPlanTab(tab, btn) {
  document.querySelectorAll("#plan-modal .seg-btn").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  document.getElementById("plan-meal-panel").style.display = tab === "meal" ? "block" : "none";
  document.getElementById("plan-fitness-panel").style.display = tab === "fitness" ? "block" : "none";
}
function renderPlanTemplates() {
  const isHi = currentLang === "hi";
  document.getElementById("meal-plan-templates-list").innerHTML = templates.meal_plans.map(p => `
    <button type="button" class="tpl-card ${p.id === selectedMealPlanId ? 'selected' : ''}" onclick="selectedMealPlanId='${p.id}';renderPlanTemplates();">
      <strong>${isHi ? p.name_hi : p.name_en}</strong><span>${isHi ? p.focus_hi : p.focus_en}</span>
    </button>
  `).join("");
  document.getElementById("fitness-plan-templates-list").innerHTML = templates.fitness_plans.map(p => `
    <button type="button" class="tpl-card ${p.id === selectedFitnessPlanId ? 'selected' : ''}" onclick="selectedFitnessPlanId='${p.id}';renderPlanTemplates();">
      <strong>${isHi ? p.name_hi : p.name_en}</strong><span>${isHi ? p.focus_hi : p.focus_en}</span>
    </button>
  `).join("");
}
async function saveAssignedMealPlan() {
  const note = document.getElementById("meal-caregiver-note").value.trim();
  await apiFetch(`/api/member/${editingPlanMemberId}/meal-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan_id: selectedMealPlanId, caregiver_note_en: note, caregiver_note_hi: note }) });
  closeModal("plan-modal"); showToast(I18N[currentLang].toast_plan_ok); await refreshAll();
}
async function saveAssignedFitnessPlan() {
  const note = document.getElementById("fitness-caregiver-note").value.trim();
  await apiFetch(`/api/member/${editingPlanMemberId}/fitness-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan_id: selectedFitnessPlanId, caregiver_note_en: note, caregiver_note_hi: note }) });
  closeModal("plan-modal"); showToast(I18N[currentLang].toast_plan_ok); await refreshAll();
}

// Auth & Account Switcher Modal
function openAccountModal() { document.getElementById("account-modal").classList.add("active"); }
function openAddParentModal() { document.getElementById("add-parent-modal").classList.add("active"); }
function setAuthTab(tab, btn) {
  document.querySelectorAll("#account-modal .seg-btn").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  ["create", "join", "login"].forEach(k => document.getElementById(`auth-form-${k}`).style.display = k === tab ? "flex" : "none");
}
async function demoLogin(role) {
  const res = await apiFetch("/api/auth/demo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role }) });
  authToken = res.token; localStorage.setItem("aarogya_token", authToken);
  activeMemberId = res.user.linked_member_id || null;
  closeModal("account-modal"); await bootstrapApp();
}
async function submitRegister(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ full_name: document.getElementById("reg-fullname").value, family_name: document.getElementById("reg-family").value, parent_name: document.getElementById("reg-parent").value, email: document.getElementById("reg-email").value, password: document.getElementById("reg-pass").value }) });
    authToken = res.token; localStorage.setItem("aarogya_token", authToken);
    activeMemberId = res.member_id; closeModal("account-modal"); await bootstrapApp();
  } catch (err) { showToast(err.message); }
}
async function submitJoin(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/auth/join", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ invite_code: document.getElementById("join-code").value, full_name: document.getElementById("join-name").value, role: document.getElementById("join-role").value, email: document.getElementById("join-email").value, password: document.getElementById("join-pass").value }) });
    authToken = res.token; localStorage.setItem("aarogya_token", authToken);
    activeMemberId = res.user.linked_member_id || null; closeModal("account-modal"); await bootstrapApp();
  } catch (err) { showToast(err.message); }
}
async function submitLogin(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email: document.getElementById("login-email").value, password: document.getElementById("login-pass").value }) });
    authToken = res.token; localStorage.setItem("aarogya_token", authToken);
    activeMemberId = res.user.linked_member_id || null; closeModal("account-modal"); await bootstrapApp();
  } catch (err) { showToast(err.message); }
}
async function submitAddParent(e) {
  e.preventDefault();
  await apiFetch("/api/family/members", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: document.getElementById("new-p-name").value, age: +document.getElementById("new-p-age").value, sex: document.getElementById("new-p-sex").value }) });
  closeModal("add-parent-modal"); showToast(I18N[currentLang].toast_parent_added); await refreshAll();
}

// Voice Read-Aloud (strictly active language)
function speakText(txt) {
  if (!("speechSynthesis" in window) || !txt) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(txt);
  u.lang = currentLang === "hi" ? "hi-IN" : "en-IN";
  u.rate = 0.92;
  window.speechSynthesis.speak(u);
}
function speakTodayPlan() {
  const isHi = currentLang === "hi", mp = dash.assigned_meal_plan, fp = dash.assigned_fitness_plan;
  const nm = mp ? Object.values(mp.slots).find(s => !s.completed) : null;
  const ne = fp ? fp.exercises.find(e => !e.completed) : null;
  if (isHi) speakText(`नमस्ते ${dash.profile.name}। आपकी रिकवरी ${dash.systems.recovery.score} प्रतिशत है। ${nm ? 'अगला भोजन ' + nm.name_hi + '। ' : ''}${ne ? 'आज का व्यायाम ' + ne.name_hi : ''}`);
  else speakText(`Namaste ${dash.profile.name}. Your recovery is ${dash.systems.recovery.score} percent. ${nm ? 'Next meal is ' + nm.name_en + '. ' : ''}${ne ? 'Today exercise is ' + ne.name_en : ''}`);
}
function speakBriefing() {
  const b = currentLang === "hi" ? dash.briefing_hi : dash.briefing_en;
  speakText(`${b.headline}. ${b.summary}`);
}
function speakCoachReply() { speakText(lastCoachReply); }
function speakMealResult() {
  if (!currentAnalysis) return;
  const isHi = currentLang === "hi";
  speakText(isHi ? currentAnalysis.dish_name_hi : currentAnalysis.dish_name_en);
}
function speakRecommendations() {
  const isHi = currentLang === "hi";
  speakText(dash.recommendations.map(r => isHi ? r.title_hi : r.title_en).join(", "));
}
function speakExercise(exId) {
  const ex = dash.exercises.find(e => e.id === exId); if (!ex) return;
  const isHi = currentLang === "hi";
  speakText(`${isHi ? ex.name_hi : ex.name_en}. ${(isHi ? ex.steps_hi : ex.steps_en).join(". ")}`);
}
