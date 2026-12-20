// AarogyaMitr 3.1 — WHOOP-Style Obsidian UI + Bevel Regulators + Family Care Portal
// Strict single-language mode (en | hi) and zero native alert/confirm popups.

const API_BASE = (window.APP_CONFIG && window.APP_CONFIG.API_BASE) || "";
let authToken = localStorage.getItem("aarogya_token") || "";
let currentLang = localStorage.getItem("aarogya_lang") || "en";
let currentTheme = localStorage.getItem("aarogya_theme") || "dark";
let viewMode = "parent";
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
    brand: "AAROGYAMITR",
    to_family: "Family Care", to_parent: "Parent View",
    nav_today: "Home", nav_meals: "Meals", nav_move: "Move", nav_insights: "Health",
    fam_eyebrow: "FAMILY CARE PORTAL",
    fam_sub: "Select meal & fitness plans and monitor your parents daily.",
    invite_lbl: "Invite Code", copy: "Copy", add_parent: "+ Add Parent", switch_acc: "Switch Account",
    manage_plans: "Manage Plans", deep_assess: "Health", view_parent: "Parent View",
    today_eyebrow: "TODAY'S OVERVIEW", namaste: (n) => `Namaste, ${n}`,
    green: "Optimal", yellow: "Steady", red: "Recover",
    strain: "Strain", recovery: "Recovery", sleep: "Sleep",
    target: "Target",
    hm_in_range: (a, b) => `Health Monitor • ${a}/${b} Vitals In Range`,
    hm_watch: (a, b) => `Health Monitor • ${b - a} Vital Needs Attention`,
    today_plan_eyebrow: "MY PLAN", plan_from: (n) => `Plan from ${n}`, listen: "Listen",
    next_meal: "Next Meal", next_ex: "Today's Exercise",
    i_ate_this: "I Ate This", snap_food: "Snap Food", start_timer: "Start",
    all_meals_done: "All planned meals completed", all_ex_done: "All planned exercises completed",
    water_lbl: (c, g) => `Water ${c}/${g}`, plus_glass: "+1 Glass",
    meds_lbl: "Medicines", meds_done: "Taken", meds_todo: "Mark Taken", snap_cta: "Check Plate",
    ai_live: "GEMINI AI REGULATOR ACTIVE", ai_engine: "CLINICAL AI REGULATOR ACTIVE",
    full_dash: "All Data →", coach_ph: "Ask coach about food, BP, sleep or exercise...", ask: "Ask",
    assigned_meal_eyebrow: "ASSIGNED MEAL PLAN", done_suffix: "Done",
    log_meal_title: "AI Food Scanner", log_meal_sub: "Snap a plate photo, speak or type your meal, or scan a packaged food.",
    open_cam: "Open Camera", snap_photo: "Take Photo", upload_photo: "Upload",
    type_meal_ph: "Type meal (e.g., 2 rotis, dal, bhindi)", check_btn: "Check",
    breakfast: "Breakfast", lunch: "Lunch", snack: "Snack", dinner: "Dinner",
    popular_plates: "Indian Plates", packaged_foods: "Packaged / Barcode",
    targets_title: "Daily Nutrients", reset: "Reset", next_meal_title: "What to Eat Next",
    protein: "Protein", calcium: "Calcium", fiber: "Fiber", calories: "Calories", sodium: "Sodium",
    g: "g", mg: "mg", kcal: "kcal",
    strain_coach: "STRAIN COACH", cardio_load: "Cardio Load", muscular_load: "Muscular Load",
    log_ex: "Done", timer: "Timer",
    assigned_tag: "In Plan", rec_tag: "Recommended", general_tag: "Wellness", precaution: "Precaution",
    seg_overview: "Overview", seg_sleep: "Sleep", seg_monitor: "Monitor", seg_journal: "Journal", seg_profile: "Profile",
    brief_eyebrow: "MORNING BRIEFING", coach_badge: "AI Coach",
    stress_title: "Stress Monitor", stress_sub: "WHOOP 0.0–3.0 scale",
    eb_title: "Energy Bank", eb_sub: "Intraday battery",
    timeline_title: "Today's Timeline", timeline_empty: "No activities logged yet today.",
    sleep_perf_title: "Sleep Regulators", sleep_need: (h) => `Need ${h}h`,
    perf: "Performance", efficiency: "Efficiency", consistency: "Consistency",
    sleep_planner: "Sleep Planner Bedtimes", peak: "Peak", perform: "Perform", get_by: "Get By",
    sleep_stages: "Sleep Stages", deep: "Deep", rem: "REM", core: "Core", awake: "Awake",
    sleep_bank: "7-Day Sleep Bank", rec_strain: "Recovery vs Strain",
    vitality_eyebrow: "PACE OF AGING", vitality_title: "Healthspan Velocity",
    vitality_sub: "Based on HRV, sleep consistency & BP control", yrs: "yrs",
    health_monitor: "Health Monitor", sync_wearable: "Sync", export_csv: "CSV",
    log_vitals: "Log Vitals", vit_sys: "BP Systolic", vit_dia: "BP Diastolic",
    vit_fbs: "Fasting Sugar", vit_ppbs: "Post-Meal Sugar", vit_rhr: "Resting HR", vit_spo2: "SpO2 (%)",
    save_vitals: "Save Vitals",
    in_range: "In Range", watch: "Watch", alert: "Alert",
    journal_title: "Daily Journal", sleep_hrs: "Sleep Hours", nap_min: "Afternoon Nap",
    mood: "Mood (1–5)", pain: "Joint Pain (1–5)", habits: "Daily Habits", save_checkin: "Save Journal",
    corr_title: "Habit Impact", prof_title: "Health Profile",
    p_name: "Name", p_age: "Age", p_sex: "Sex", female: "Female", male: "Male",
    p_weight: "Weight (kg)", p_height: "Height (cm)", p_sleep: "Sleep Goal (hrs)",
    p_ailments: "Health Conditions", save_prof: "Save Profile",
    ailments: { diabetes: "Type 2 Diabetes", joint_pain: "Joint Pain", hypertension: "High BP", cholesterol: "Cholesterol", osteoporosis: "Osteoporosis", thyroid: "Thyroid", acidity: "Acidity" },
    quality: "Quality", gi_low: "Low GI", gi_moderate: "Moderate GI", gi_high: "High GI",
    glucose_title: "Estimated 2-Hour Glucose Curve", add_diary: "Add to Diary", remove: "Remove",
    sheet_title: "Quick Log", qa_snap: "Snap Food", qa_ex: "Exercise", qa_water: "+1 Water",
    qa_vitals: "Vitals", qa_journal: "Journal", qa_family: "Family",
    acc_title: "Family Account", demo_lbl: "Instant Demo Profiles",
    auth_create: "Create Family", auth_join: "Join Code", auth_login: "Sign In",
    btn_reg: "Create Family", btn_join: "Join Family", btn_login: "Sign In",
    manage_title: "Manage Plans", meal_plan: "Meal Plan", fitness_plan: "Fitness Plan",
    assign_meal: "Assign Meal Plan", assign_fit: "Assign Fitness Plan",
    add_parent_title: "Add Parent", btn_create_parent: "Add to Family",
    pause: "Pause", resume: "Resume", complete: "Complete", close: "Close",
    confirm_title: "Confirm", confirm_reset: "Clear all meals logged today?", cancel: "Cancel",
    toast_copied: "Invite code copied", toast_saved: "Saved", toast_meal_ok: "Meal logged",
    toast_ex_ok: "Exercise completed", toast_water: "Hydration updated", toast_synced: "Wearable synced",
    toast_cam_err: "Camera unavailable. Upload a photo or choose a dish.",
    toast_voice_err: "Voice typing not supported in this browser",
    toast_plan_ok: "Care plan updated", toast_meds_ok: "Medicines updated", toast_parent_added: "Parent added"
  },
  hi: {
    brand: "आरोग्य मित्र",
    to_family: "परिवार केंद्र", to_parent: "अभिभावक व्यू",
    nav_today: "होम", nav_meals: "आहार", nav_move: "व्यायाम", nav_insights: "स्वास्थ्य",
    fam_eyebrow: "परिवार देखभाल केंद्र",
    fam_sub: "माता-पिता की योजना चुनें और प्रतिदिन निगरानी रखें।",
    invite_lbl: "निमंत्रण कोड", copy: "कॉपी", add_parent: "+ माता-पिता जोड़ें", switch_acc: "खाता बदलें",
    manage_plans: "योजना बदलें", deep_assess: "स्वास्थ्य", view_parent: "अभिभावक व्यू",
    today_eyebrow: "आज का सारांश", namaste: (n) => `नमस्ते, ${n}`,
    green: "उत्तम", yellow: "संतुलित", red: "विश्राम",
    strain: "श्रम", recovery: "रिकवरी", sleep: "नींद",
    target: "लक्ष्य",
    hm_in_range: (a, b) => `स्वास्थ्य मॉनिटर • ${a}/${b} मानक सामान्य`,
    hm_watch: (a, b) => `स्वास्थ्य मॉनिटर • ${b - a} मानक पर ध्यान दें`,
    today_plan_eyebrow: "मेरी योजना", plan_from: (n) => `${n} द्वारा चुनी गई योजना`, listen: "सुनें",
    next_meal: "अगला भोजन", next_ex: "आज का व्यायाम",
    i_ate_this: "मैंने खाया", snap_food: "फोटो लें", start_timer: "शुरू",
    all_meals_done: "आज के सभी निर्धारित भोजन पूर्ण", all_ex_done: "आज के सभी व्यायाम पूर्ण",
    water_lbl: (c, g) => `पानी ${c}/${g}`, plus_glass: "+1 गिलास",
    meds_lbl: "दवाइयां", meds_done: "ले ली", meds_todo: "दर्ज करें", snap_cta: "थाली जांचें",
    ai_live: "जेमिनी एआई सक्रिय", ai_engine: "क्लिनिकल एआई सक्रिय",
    full_dash: "सभी आंकड़े →", coach_ph: "भोजन, बीपी, नींद या व्यायाम के बारे में पूछें...", ask: "पूछें",
    assigned_meal_eyebrow: "निर्धारित आहार योजना", done_suffix: "पूर्ण",
    log_meal_title: "AI भोजन स्कैनर", log_meal_sub: "फोटो लें, बोलकर या लिखकर बताएं, या पैकेट उत्पाद चुनें।",
    open_cam: "कैमरा खोलें", snap_photo: "फोटो खींचें", upload_photo: "अपलोड",
    type_meal_ph: "भोजन लिखें (जैसे 2 रोटी, दाल, भिंडी)", check_btn: "जांचें",
    breakfast: "नाश्ता", lunch: "दोपहर", snack: "अल्पाहार", dinner: "रात",
    popular_plates: "भारतीय थालियां", packaged_foods: "पैकेट / बारकोड",
    targets_title: "दैनिक पोषण", reset: "रीसेट", next_meal_title: "आगे क्या खाएं",
    protein: "प्रोटीन", calcium: "कैल्शियम", fiber: "फाइबर", calories: "कैलोरी", sodium: "सोडियम",
    g: "ग्राम", mg: "मि.ग्रा.", kcal: "कैलोरी",
    strain_coach: "श्रम कोच", cardio_load: "हृदय भार", muscular_load: "मांसपेशी भार",
    log_ex: "पूर्ण", timer: "टाइमर",
    assigned_tag: "योजना में", rec_tag: "अनुशंसित", general_tag: "सामान्य", precaution: "सावधानी",
    seg_overview: "सारांश", seg_sleep: "नींद", seg_monitor: "मॉनिटर", seg_journal: "डायरी", seg_profile: "प्रोफ़ाइल",
    brief_eyebrow: "सुबह की सलाह", coach_badge: "एआई कोच",
    stress_title: "तनाव स्तर", stress_sub: "0.0–3.0 पैमाना",
    eb_title: "एनर्जी बैंक", eb_sub: "दिनभर की ऊर्जा",
    timeline_title: "आज की दिनचर्या", timeline_empty: "आज अभी कोई गतिविधि दर्ज नहीं है।",
    sleep_perf_title: "नींद नियामक", sleep_need: (h) => `आवश्यकता ${h} घंटे`,
    perf: "प्रदर्शन", efficiency: "दक्षता", consistency: "नियमितता",
    sleep_planner: "सोने का सुझाया समय", peak: "सर्वोत्तम", perform: "संतुलित", get_by: "न्यूनतम",
    sleep_stages: "नींद के चरण", deep: "गहरी", rem: "स्वप्न", core: "हल्की", awake: "जागना",
    sleep_bank: "7-दिन नींद बैंक", rec_strain: "रिकवरी बनाम श्रम",
    vitality_eyebrow: "उम्र की गति", vitality_title: "स्वास्थ्य दीर्घायु दर",
    vitality_sub: "एचआरवी, नींद नियमितता व बीपी नियंत्रण पर आधारित", yrs: "वर्ष",
    health_monitor: "स्वास्थ्य मॉनिटर", sync_wearable: "सिंक", export_csv: "CSV",
    log_vitals: "मानक दर्ज करें", vit_sys: "ऊपरी बीपी", vit_dia: "निचला बीपी",
    vit_fbs: "खाली पेट शुगर", vit_ppbs: "भोजन बाद शुगर", vit_rhr: "हृदय गति", vit_spo2: "ऑक्सीजन (%)",
    save_vitals: "सुरक्षित करें",
    in_range: "सामान्य", watch: "ध्यान दें", alert: "सतर्कता",
    journal_title: "दैनिक डायरी", sleep_hrs: "नींद के घंटे", nap_min: "दोपहर का आराम",
    mood: "मन (1–5)", pain: "जोड़ों का दर्द (1–5)", habits: "दैनिक आदतें", save_checkin: "सुरक्षित करें",
    corr_title: "आदतों का प्रभाव", prof_title: "स्वास्थ्य प्रोफ़ाइल",
    p_name: "नाम", p_age: "उम्र", p_sex: "लिंग", female: "महिला", male: "पुरुष",
    p_weight: "वजन (किलो)", p_height: "ऊंचाई (सेमी)", p_sleep: "नींद लक्ष्य (घंटे)",
    p_ailments: "स्वास्थ्य स्थितियां", save_prof: "सुरक्षित करें",
    ailments: { diabetes: "मधुमेह", joint_pain: "जोड़ों का दर्द", hypertension: "उच्च रक्तचाप", cholesterol: "कोलेस्ट्रॉल", osteoporosis: "कमजोर हड्डियां", thyroid: "थायराइड", acidity: "एसिडिटी" },
    quality: "गुणवत्ता", gi_low: "कम जीआई", gi_moderate: "मध्यम जीआई", gi_high: "उच्च जीआई",
    glucose_title: "अनुमानित 2-घंटे शुगर ग्राफ", add_diary: "डायरी में जोड़ें", remove: "हटाएं",
    sheet_title: "त्वरित प्रविष्टि", qa_snap: "थाली फोटो", qa_ex: "व्यायाम", qa_water: "+1 पानी",
    qa_vitals: "मानक", qa_journal: "डायरी", qa_family: "परिवार",
    acc_title: "परिवार खाता", demo_lbl: "त्वरित डेमो प्रोफ़ाइल",
    auth_create: "परिवार बनाएं", auth_join: "कोड से जुड़ें", auth_login: "लॉग इन",
    btn_reg: "परिवार बनाएं", btn_join: "जुड़ें", btn_login: "लॉग इन",
    manage_title: "योजना प्रबंधन", meal_plan: "आहार योजना", fitness_plan: "व्यायाम योजना",
    assign_meal: "आहार योजना लागू करें", assign_fit: "व्यायाम योजना लागू करें",
    add_parent_title: "माता-पिता जोड़ें", btn_create_parent: "परिवार में जोड़ें",
    pause: "रोकें", resume: "जारी रखें", complete: "पूर्ण", close: "बंद करें",
    confirm_title: "पुष्टि करें", confirm_reset: "आज के सभी भोजन लॉग हटाएं?", cancel: "रद्द करें",
    toast_copied: "कोड कॉपी हुआ", toast_saved: "सुरक्षित हो गया", toast_meal_ok: "भोजन दर्ज हुआ",
    toast_ex_ok: "व्यायाम पूरा हुआ", toast_water: "पानी अपडेट हुआ", toast_synced: "डेटा सिंक हुआ",
    toast_cam_err: "कैमरा उपलब्ध नहीं है। फोटो अपलोड करें या थाली चुनें।",
    toast_voice_err: "इस ब्राउज़र में बोलकर लिखना उपलब्ध नहीं है",
    toast_plan_ok: "योजना अपडेट हुई", toast_meds_ok: "दवाई अपडेट हुई", toast_parent_added: "माता-पिता जुड़ गए"
  }
};

function escapeHtml(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
function sourceLabel(src) {
  const isHi = currentLang === "hi";
  if (src === "demo_simulated") return isHi ? "डेमो" : "Demo";
  if (src === "photo_ai") return isHi ? "फ़ोटो AI" : "Photo AI";
  return isHi ? "मैनुअल" : "Manual";
}
function isDemoUrl() {
  return new URLSearchParams(window.location.search).get("demo") === "1";
}
let lastGeneratedInvite = { code: "", invite_url: "" };
let landingInvitePreview = null;
let modalInvitePreview = null;

function setText(id, val) { const el = document.getElementById(id); if (el) el.innerText = val; }
function showToast(msg) {
  const w = document.getElementById("toast-wrap");
  if (!w) return;
  const text = String(msg || "");
  if ([...w.querySelectorAll(".toast-item")].some(el => el.innerText === text)) return;
  const d = document.createElement("div");
  d.className = "toast-item";
  d.innerText = text;
  w.appendChild(d);
  setTimeout(() => d.remove(), 2600);
}
function openConfirm(msg, onYes) { setText("confirm-msg", msg); document.getElementById("confirm-yes").onclick = () => { closeModal("confirm-modal"); onYes(); }; document.getElementById("confirm-modal").classList.add("active"); }
function closeModal(id, e) { if (!e || e.target.id === id) { const el = document.getElementById(id); if (el) el.classList.remove("active"); } }
function openQuickSheet() { document.getElementById("quick-sheet").classList.add("active"); }
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    document.querySelectorAll(".modal-backdrop.active").forEach(m => m.classList.remove("active"));
  }
});

document.addEventListener("DOMContentLoaded", () => {
  applyTheme(currentTheme);
  applyStaticLanguage(currentLang);
  const demoFlag = isDemoUrl();
  const ld = document.getElementById("landing-demo-section");
  const md = document.getElementById("modal-demo-section");
  if (ld) ld.style.display = demoFlag ? "block" : "none";
  if (md) md.style.display = demoFlag ? "block" : "none";
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  const invParam = new URLSearchParams(window.location.search).get("invite");
  if (invParam) {
    const inp = document.getElementById("l-join-code");
    if (inp) inp.value = invParam;
    selectOnboardingRole("parent");
  }
  bootstrapApp();
});

function showAuthLanding() {
  document.getElementById("view-auth").style.display = "block";
  document.getElementById("view-pending").style.display = "none";
  document.getElementById("main-top-bar").style.display = "none";
  document.getElementById("main-app-shell").style.display = "none";
  document.getElementById("parent-bottom-nav").style.display = "none";
  document.getElementById("demo-banner").style.display = "none";
}

function showPendingApproval() {
  document.getElementById("view-auth").style.display = "none";
  document.getElementById("view-pending").style.display = "block";
  document.getElementById("main-top-bar").style.display = "none";
  document.getElementById("main-app-shell").style.display = "none";
  document.getElementById("parent-bottom-nav").style.display = "none";
}

function showAuthenticatedShell() {
  document.getElementById("view-auth").style.display = "none";
  document.getElementById("view-pending").style.display = "none";
  document.getElementById("main-top-bar").style.display = "";
  document.getElementById("main-app-shell").style.display = "";
  const isDemo = Boolean(currentUser && currentUser.is_demo);
  document.getElementById("demo-banner").style.display = isDemo ? "block" : "none";
  const isParent = currentUser && currentUser.role === "parent";
  const modeBtn = document.getElementById("btn-mode-switch");
  if (modeBtn) modeBtn.style.display = isParent ? "none" : "";
  const qaFam = document.getElementById("qa-family-tile");
  if (qaFam) qaFam.style.display = isParent ? "none" : "";
}

async function bootstrapApp() {
  if (!authToken) {
    showAuthLanding();
    return;
  }
  try {
    const me = await apiFetch("/api/auth/me");
    currentUser = me.user;
    if (currentUser.approval_status && currentUser.approval_status !== "approved") {
      showPendingApproval();
      return;
    }
    const [tpls, prs, pkg] = await Promise.all([
      apiFetch("/api/plan-templates"),
      apiFetch("/api/presets"),
      apiFetch("/api/packaged-foods"),
    ]);
    templates = tpls;
    presets = prs;
    packagedFoods = pkg;
    if (!activeMemberId) activeMemberId = currentUser.linked_member_id || (me.members[0] && me.members[0].id);
    viewMode = currentUser.role === "child" ? "family" : "parent";
    showAuthenticatedShell();
    await refreshAll();
  } catch (err) {
    if (String(err.message || "").includes("401") || String(err.message || "").toLowerCase().includes("authentication")) {
      authToken = "";
      localStorage.removeItem("aarogya_token");
      showAuthLanding();
    } else if (String(err.message || "").toLowerCase().includes("approval")) {
      showPendingApproval();
    } else {
      showToast(err.message || "Could not load account");
      showAuthLanding();
    }
  }
}

async function refreshAll() {
  try {
    const [fam, st] = await Promise.all([
      apiFetch("/api/family/overview"),
      apiFetch(`/api/dashboard?member_id=${activeMemberId || ""}`),
    ]);
    familyOverview = fam; dash = st;
    if (st && st.profile) activeMemberId = st.profile.id;
    journalHabits = { ...(st.journal.habits || {}) };
    journalMood = st.journal.mood != null ? st.journal.mood : 4;
    journalPain = st.journal.joint_pain_level != null ? st.journal.joint_pain_level : 2;
    renderApp();
    if (currentUser && currentUser.role === "child") {
      loadPendingApprovals().catch(() => {});
    }
    loadPrivacySettings().catch(() => {});
  } catch (err) {
    if (String(err.message || "").toLowerCase().includes("authentication")) {
      logoutUser();
    } else {
      showToast(err.message || "Could not refresh data");
    }
  }
}

function toggleTheme() {
  currentTheme = currentTheme === "dark" ? "light" : "dark";
  localStorage.setItem("aarogya_theme", currentTheme);
  applyTheme(currentTheme);
}
function applyTheme(th) {
  document.documentElement.setAttribute("data-theme", th);
  setText("theme-icon", th === "dark" ? "☀️" : "🌙");
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", th === "dark" ? "#0A0B0E" : "#F3F5F8");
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
  setText("brand-title", t.brand);
  setText("nav-lbl-today", t.nav_today); setText("nav-lbl-meals", t.nav_meals);
  setText("nav-lbl-move", t.nav_move); setText("nav-lbl-insights", t.nav_insights);
  setText("fam-eyebrow", t.fam_eyebrow); setText("fam-sub", t.fam_sub);
  setText("lbl-invite-code", t.invite_lbl); setText("lbl-copy", t.copy);
  setText("btn-add-parent", t.add_parent); setText("btn-switch-account", t.switch_acc);
  setText("today-eyebrow", t.today_eyebrow);
  setText("today-plan-eyebrow", t.today_plan_eyebrow); setText("lbl-listen-plan", t.listen);
  setText("lbl-full-dash", t.full_dash);
  document.getElementById("home-coach-input").placeholder = t.coach_ph;
  setText("btn-home-ask", t.ask);
  setText("meals-plan-eyebrow", t.assigned_meal_eyebrow);
  setText("log-meal-title", t.log_meal_title); setText("log-meal-sub", t.log_meal_sub);
  setText("lbl-open-camera", t.open_cam); setText("lbl-snap-photo", t.snap_photo); setText("lbl-upload-photo", t.upload_photo);
  document.getElementById("describe-meal-input").placeholder = t.type_meal_ph;
  setText("lbl-analyze-btn", t.check_btn);
  setText("chip-breakfast", t.breakfast); setText("chip-lunch", t.lunch); setText("chip-snack", t.snack); setText("chip-dinner", t.dinner);
  setText("lbl-popular-plates", t.popular_plates); setText("lbl-packaged-foods", t.packaged_foods);
  setText("lbl-targets-title", t.targets_title); setText("lbl-reset-meals", t.reset); setText("lbl-next-meal-title", t.next_meal_title);
  setText("move-plan-eyebrow", t.strain_coach);
  setText("seg-overview", t.seg_overview); setText("seg-sleep", t.seg_sleep); setText("seg-monitor", t.seg_monitor);
  setText("seg-journal", t.seg_journal); setText("seg-profile", t.seg_profile);
  setText("ins-brief-eyebrow", t.brief_eyebrow);
  document.getElementById("coach-input").placeholder = t.coach_ph;
  setText("lbl-ask-coach", t.ask); setText("lbl-coach-badge", t.coach_badge);
  setText("lbl-stress-title", t.stress_title); setText("lbl-stress-sub", t.stress_sub);
  setText("lbl-eb-title", t.eb_title); setText("lbl-eb-sub", t.eb_sub);
  setText("lbl-timeline-title", t.timeline_title);
  setText("lbl-sleep-perf-title", t.sleep_perf_title); setText("lbl-sleep-planner", t.sleep_planner);
  setText("lbl-sleep-stages", t.sleep_stages); setText("lbl-sleep-bank", t.sleep_bank); setText("lbl-rec-strain-trend", t.rec_strain);
  setText("lbl-vitality-eyebrow", t.vitality_eyebrow); setText("lbl-vitality-title", t.vitality_title); setText("lbl-vitality-sub", t.vitality_sub);
  setText("lbl-vitals-title", t.health_monitor); setText("btn-sync-wearable", t.sync_wearable); setText("btn-export-csv", t.export_csv);
  setText("lbl-log-vitals", t.log_vitals); setText("lbl-vit-sys", t.vit_sys); setText("lbl-vit-dia", t.vit_dia);
  setText("lbl-vit-fbs", t.vit_fbs); setText("lbl-vit-ppbs", t.vit_ppbs); setText("lbl-vit-rhr", t.vit_rhr); setText("lbl-vit-spo2", t.vit_spo2);
  setText("btn-save-vitals", t.save_vitals);
  setText("lbl-journal-title", t.journal_title); setText("lbl-sleep-hrs", t.sleep_hrs); setText("lbl-nap-min", t.nap_min);
  setText("lbl-mood", t.mood); setText("lbl-pain", t.pain); setText("lbl-habits", t.habits); setText("btn-save-journal", t.save_checkin);
  setText("lbl-corr-title", t.corr_title); setText("lbl-prof-title", t.prof_title);
  setText("lbl-p-name", t.p_name); setText("lbl-p-age", t.p_age); setText("lbl-p-sex", t.p_sex);
  setText("opt-f", t.female); setText("opt-m", t.male);
  setText("lbl-p-weight", t.p_weight); setText("lbl-p-height", t.p_height); setText("lbl-p-sleep", t.p_sleep);
  setText("lbl-p-ailments", t.p_ailments); setText("btn-save-prof", t.save_prof);
  const aEn = document.getElementById("auth-lang-en"), aHi = document.getElementById("auth-lang-hi");
  if (aEn) aEn.classList.toggle("active", lang === "en");
  if (aHi) aHi.classList.toggle("active", lang === "hi");
  setText("sheet-title", t.sheet_title); setText("qa-snap", t.qa_snap); setText("qa-ex", t.qa_ex);
  setText("qa-water", t.qa_water); setText("qa-vitals", t.qa_vitals); setText("qa-journal", t.qa_journal); setText("qa-family", t.qa_family);
  setText("acc-modal-title", t.acc_title); setText("lbl-demo-switcher", t.demo_lbl);
  setText("auth-tab-create", t.auth_create); setText("auth-tab-join", t.auth_join); setText("auth-tab-login", t.auth_login);
  setText("btn-reg-submit", t.btn_reg); setText("btn-join-submit", t.btn_join); setText("btn-login-submit", t.btn_login);
  setText("plan-modal-title", t.manage_title); setText("ptab-meal", t.meal_plan); setText("ptab-fitness", t.fitness_plan);
  setText("btn-save-meal-plan", t.assign_meal); setText("btn-save-fitness-plan", t.assign_fit);
  setText("add-parent-title", t.add_parent_title); setText("btn-create-parent", t.btn_create_parent);
  setText("confirm-title", t.confirm_title); setText("confirm-yes", t.reset); setText("confirm-no", t.cancel);
  setText("btn-timer-done", t.complete); setText("btn-timer-close", t.close);
}

function toggleRoleView() {
  if (currentUser && currentUser.role === "parent") return;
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
function openInsightsSection(sub) { switchTab("insights"); setInsightsSub(sub, document.getElementById(`seg-${sub}`)); }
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
  document.querySelectorAll(".tab-pane").forEach(p => { p.style.display = isFam ? "none" : ""; });
  setText("lbl-mode-switch", isFam ? I18N[currentLang].to_parent : I18N[currentLang].to_family);
}

function recColor(zone) {
  return zone === "green" ? "var(--whoop-green)" : (zone === "yellow" ? "var(--whoop-yellow)" : "var(--whoop-red)");
}

function renderApp() {
  if (!dash || !familyOverview) return;
  const bpEl = document.getElementById("top-battery-pill");
  if (bpEl) {
    if (dash.regulator_meta && dash.regulator_meta.battery_pct != null) {
      bpEl.style.display = "";
      bpEl.innerText = `${dash.regulator_meta.battery_pct}%`;
    } else {
      bpEl.style.display = "none";
    }
  }
  setText("top-active-sub", `${familyOverview.family_name} • ${dash.profile.name}`);
  syncShellVisibility();
  renderFamilyPortal();
  renderTodayTab();
  renderMealsTab();
  renderMoveTab();
  renderInsightsTab();
  if (currentAnalysis) renderAnalysisResult(currentAnalysis);
}

// Family Care Portal
function renderFamilyPortal() {
  const t = I18N[currentLang], isHi = currentLang === "hi";
  setText("fam-heading", familyOverview.family_name);
  document.getElementById("family-parents-grid").innerHTML = (familyOverview.members || []).map(m => {
    const mp = m.assigned_meal_plan, fp = m.assigned_fitness_plan;
    const hm = m.systems.health_monitor || { in_range_count: 0, total_vitals_count: 0 };
    const z = m.systems.recovery.zone;
    const alerts = isHi ? m.alerts_hi : m.alerts_en;
    const urgentAlerts = m.care_alerts || [];
    const bpTxt = m.vitals_hidden ? (isHi ? "छिपा हुआ" : "Private") : (m.vitals && m.vitals.bp_systolic != null ? `${m.vitals.bp_systolic}/${m.vitals.bp_diastolic}` : "—");
    const fbsTxt = m.vitals_hidden ? (isHi ? "छिपा हुआ" : "Private") : (m.vitals && m.vitals.blood_sugar_fasting != null ? `${m.vitals.blood_sugar_fasting}` : "—");
    const hrvTxt = m.vitals_hidden ? "—" : (m.systems.recovery.hrv_ms ? `${m.systems.recovery.hrv_ms}ms` : "—");
    const srcTag = `<span class="source-tag">${escapeHtml(sourceLabel(m.is_demo ? "demo_simulated" : "manual"))}</span>`;
    return `
      <div class="w-card">
        <div class="row-between" style="margin-bottom:0.75rem;">
          <div>
            <h2 class="section-h2">${escapeHtml(m.profile.name)} ${srcTag}</h2>
            <p class="muted-txt">${escapeHtml(isHi ? m.profile.relation_hi : m.profile.relation_en)} • ${escapeHtml(m.profile.age)} • ${hm.hidden ? (isHi ? "निजी" : "Private") : `${hm.in_range_count}/${hm.total_vitals_count} ${t.in_range}`}</p>
          </div>
          <span class="pill-badge ${m.has_metrics_today ? z : 'blue'}">${m.has_metrics_today ? `${t.recovery} ${m.systems.recovery.score}%` : (isHi ? "कोई रीडिंग नहीं" : "No readings yet")}</span>
        </div>
        ${urgentAlerts.map(ua => `
          <div class="urgent-banner">
            <strong>⚠ ${isHi ? "तुरंत ध्यान दें" : "Urgent alert"} (${escapeHtml(ua.metric_value)})</strong>
            <div>${escapeHtml(isHi ? ua.message_hi : ua.message_en)}</div>
            <div class="row-gap" style="margin-top:0.45rem;">
              <button class="soft-btn small" onclick="resolveCareAlert(${ua.id}, 'resolve')">${isHi ? "हल करें" : "Resolve"}</button>
              <button class="soft-btn small" onclick="resolveCareAlert(${ua.id}, 'snooze')">${isHi ? "रोकें" : "Snooze"}</button>
            </div>
          </div>
        `).join("")}
        <div class="mini-rings-row">
          <div class="mini-stat"><strong style="color:var(--whoop-blue);">${m.has_metrics_today ? m.systems.strain.strain_21 : "—"}</strong><span>${t.strain}</span></div>
          <div class="mini-stat"><strong style="color:var(--whoop-sleep);">${m.has_metrics_today ? `${m.systems.sleep.score}%` : "—"}</strong><span>${t.sleep}</span></div>
          <div class="mini-stat"><strong style="color:var(--whoop-teal);">${m.has_metrics_today ? `${m.systems.energy_bank.score}%` : "—"}</strong><span>${t.eb_title}</span></div>
        </div>
        <div class="plan-pill-row">
          <div><strong>🍽 ${escapeHtml(mp ? (isHi ? mp.plan_name_hi : mp.plan_name_en) : (isHi ? "कोई योजना नहीं" : "No meal plan assigned"))}</strong> ${mp ? `— ${mp.completed_count}/${mp.total_count} ${t.done_suffix}` : ""}</div>
          <div><strong>⚡ ${escapeHtml(fp ? (isHi ? fp.plan_name_hi : fp.plan_name_en) : (isHi ? "कोई योजना नहीं" : "No fitness plan assigned"))}</strong> ${fp ? `— ${fp.completed_count}/${fp.total_count} ${t.done_suffix}` : ""}</div>
          <div class="muted-txt">BP ${escapeHtml(bpTxt)} • ${t.vit_fbs} ${escapeHtml(fbsTxt)} • HRV ${escapeHtml(hrvTxt)}</div>
        </div>
        ${alerts.map(a => `<div class="alert-chip">⚠ ${escapeHtml(a)}</div>`).join("")}
        <div class="row-gap wrap-gap" style="margin-top:0.85rem;">
          <button class="primary-btn small" onclick="openPlanModal(${m.id})">${t.manage_plans}</button>
          <button class="strain-btn small" onclick="jumpToParentInsights(${m.id})">${t.deep_assess}</button>
          <button class="soft-btn small" onclick="switchToParentMember(${m.id})">${t.view_parent}</button>
        </div>
      </div>
    `;
  }).join("");
}

async function generateInviteLink() {
  try {
    const res = await apiFetch("/api/family/invites", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role: "parent" }) });
    lastGeneratedInvite = res;
    document.getElementById("generated-invite-box").style.display = "block";
    setText("generated-invite-code", res.code);
    setText("generated-invite-exp", `Single-use code · expires ${res.expires_at} UTC`);
    showToast("Invite link created");
  } catch (err) {
    showToast(err.message);
  }
}

function copyGeneratedInvite(mode) {
  const val = mode === "link" ? `${window.location.origin}${lastGeneratedInvite.invite_url}` : lastGeneratedInvite.code;
  if (navigator.clipboard && val) navigator.clipboard.writeText(val).catch(() => {});
  showToast(mode === "link" ? "Invite link copied" : I18N[currentLang].toast_copied);
}

async function loadPendingApprovals() {
  const res = await apiFetch("/api/family/invites");
  const pending = res.pending_approvals || [];
  const card = document.getElementById("pending-approvals-card");
  if (!pending.length) {
    card.style.display = "none";
    return;
  }
  card.style.display = "block";
  document.getElementById("pending-approvals-list").innerHTML = pending.map(p => `
    <div class="access-log-row" style="align-items:center;">
      <div><strong>${escapeHtml(p.full_name)}</strong> (${escapeHtml(p.email)}) · ${escapeHtml(p.role)}</div>
      <div class="row-gap">
        <button class="primary-btn small" onclick="decideApproval(${p.id}, 'approve')">Approve</button>
        <button class="danger-btn small" onclick="decideApproval(${p.id}, 'reject')">Reject</button>
      </div>
    </div>
  `).join("");
}

async function decideApproval(uid, decision) {
  try {
    await apiFetch(`/api/family/approvals/${uid}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision }) });
    showToast(decision === "approve" ? "Member approved" : "Request rejected");
    await refreshAll();
  } catch (err) {
    showToast(err.message);
  }
}

async function resolveCareAlert(aid, action) {
  try {
    await apiFetch(`/api/alerts/${aid}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action }) });
    showToast(action === "resolve" ? "Alert resolved" : "Alert snoozed");
    await refreshAll();
  } catch (err) {
    showToast(err.message);
  }
}

async function switchToParentMember(mid) { activeMemberId = mid; viewMode = "parent"; await refreshAll(); switchTab("today"); }
async function jumpToParentInsights(mid) { activeMemberId = mid; viewMode = "parent"; await refreshAll(); openInsightsSection("overview"); }
function copyInviteCode() { copyGeneratedInvite("code"); }

// Home (WHOOP 3 Dials + Health Monitor Strip + Care Plan + AI Coach)
function renderTodayTab() {
  const t = I18N[currentLang], isHi = currentLang === "hi", sys = dash.systems;
  setText("parent-greeting", t.namaste(dash.profile.name));
  const z = sys.recovery.zone;
  const rPill = document.getElementById("today-recovery-pill");
  rPill.className = `pill-badge ${dash.has_metrics_today ? z : 'blue'}`;
  rPill.innerText = dash.has_metrics_today ? t[z] : (isHi ? "कोई रीडिंग नहीं" : "No readings yet");

  const r = 38, circ = 2 * Math.PI * r;
  const dials = [
    { name: t.sleep, val: dash.has_metrics_today ? `${sys.sleep.score}%` : "—", pct: dash.has_metrics_today ? sys.sleep.score : 0, color: "var(--whoop-sleep)", meta: dash.has_metrics_today ? `${sys.sleep.hours}h / ${sys.sleep.sleep_need_hours}h` : sourceLabel(dash.data_source) },
    { name: t.recovery, val: dash.has_metrics_today ? `${sys.recovery.score}%` : "—", pct: dash.has_metrics_today ? sys.recovery.score : 0, color: recColor(z), meta: sys.recovery.hrv_ms ? `HRV ${sys.recovery.hrv_ms}` : sourceLabel(dash.data_source) },
    { name: t.strain, val: dash.has_metrics_today ? `${sys.strain.strain_21}` : "—", pct: dash.has_metrics_today ? (sys.strain.strain_21 / 21) * 100 : 0, color: "var(--whoop-blue)", meta: dash.has_metrics_today ? `${t.target} ${sys.strain.target_min_21}–${sys.strain.target_max_21}` : sourceLabel(dash.data_source) },
  ];
  document.getElementById("today-rings-row").innerHTML = dials.map((d, i) => `
    <div class="dial-tile" onclick="handleDialTap(${i})">
      <div class="dial-svg">
        <svg viewBox="0 0 92 92">
          <circle class="dial-track" cx="46" cy="46" r="${r}" />
          <circle class="dial-arc" cx="46" cy="46" r="${r}" stroke="${d.color}" stroke-dasharray="${circ}" stroke-dashoffset="${circ * (1 - Math.max(0.05, Math.min(1, d.pct / 100)))}" />
        </svg>
        <div class="dial-center" style="color:${d.color};">${d.val}</div>
      </div>
      <div class="dial-name">${d.name}</div>
      <div class="dial-meta">${d.meta}</div>
    </div>
  `).join("");

  // Health Monitor strip
  const hm = sys.health_monitor;
  const hmOk = hm.in_range_count === hm.total_vitals_count;
  document.getElementById("hm-strip-dot").className = `hm-dot ${hmOk ? "green" : "yellow"}`;
  setText("hm-strip-text", hmOk ? t.hm_in_range(hm.in_range_count, hm.total_vitals_count) : t.hm_watch(hm.in_range_count, hm.total_vitals_count));

  // Care Plan
  const mp = dash.assigned_meal_plan, fp = dash.assigned_fitness_plan;
  setText("today-plan-title", t.plan_from((mp && mp.assigned_by_name) || (fp && fp.assigned_by_name) || "Family"));
  const noteEl = document.getElementById("today-caregiver-note");
  const noteTxt = mp ? (isHi ? mp.caregiver_note_hi : mp.caregiver_note_en) : "";
  if (noteTxt) { noteEl.style.display = "block"; noteEl.innerText = `"${noteTxt}"`; } else noteEl.style.display = "none";

  const nm = mp ? Object.values(mp.slots).find(s => !s.completed) : null;
  document.getElementById("today-next-meal-tile").innerHTML = nm ? `
    <div class="tile-media-row">
      <img class="tile-thumb" src="${nm.image || '/sample_foods/thali.jpg'}" alt="">
      <div><span class="tiny-lbl">${t.next_meal} • ${nm.time}</span><strong>${isHi ? nm.name_hi : nm.name_en}</strong></div>
    </div>
    <div class="row-gap">
      <button class="primary-btn small" style="flex:1;" onclick="completePlanMeal('${nm.slot_key}')">✓ ${t.i_ate_this}</button>
      <button class="soft-btn small" onclick="switchTab('meals')">📸</button>
    </div>
  ` : `<div class="muted-txt" style="padding:0.7rem 0;">✓ ${t.all_meals_done}</div>`;

  const ne = fp ? (fp.exercises.find(e => !e.completed) || null) : null;
  document.getElementById("today-next-ex-tile").innerHTML = ne ? `
    <div class="tile-media-row">
      <img class="tile-thumb" src="${ne.image_file}" alt="">
      <div><span class="tiny-lbl">${t.next_ex}</span><strong>${isHi ? ne.name_hi : ne.name_en}</strong><div class="tiny-lbl">${isHi ? ne.duration_hi : ne.duration_en}</div></div>
    </div>
    <div class="row-gap">
      <button class="strain-btn small" style="flex:1;" onclick="openTimer('${ne.id}')">⏱ ${t.start_timer}</button>
      <button class="soft-btn small" onclick="logWorkout('${ne.id}')">✓</button>
    </div>
  ` : `<div class="muted-txt" style="padding:0.7rem 0;">✓ ${t.all_ex_done}</div>`;

  // 1-Tap Care Strip
  const ns = sys.nutrition_score;
  setText("strip-water-lbl", t.water_lbl(ns.water_glasses, ns.water_goal));
  setText("strip-water-cta", t.plus_glass);
  const medsDone = Boolean(dash.journal.habits.medicines_on_time);
  document.getElementById("strip-meds-btn").classList.toggle("done", medsDone);
  setText("strip-meds-lbl", t.meds_lbl);
  setText("strip-meds-cta", medsDone ? `✓ ${t.meds_done}` : t.meds_todo);
  setText("strip-snap-lbl", t.snap_food); setText("strip-snap-cta", t.snap_cta);

  // AI Regulator Status
  const rm = dash.regulator_meta || {};
  setText("home-ai-mode-lbl", rm.ai_mode === "gemini_live" ? t.ai_live : t.ai_engine);
  const br = isHi ? dash.briefing_hi : dash.briefing_en;
  setText("home-ai-directive", br.headline);
}

function handleDialTap(i) { if (i === 0) openInsightsSection("sleep"); else if (i === 1) openInsightsSection("overview"); else switchTab("move"); }
async function completePlanMeal(slotKey) { await apiFetch(`/api/member/${activeMemberId}/complete-plan-meal`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ slot_key: slotKey }) }); showToast(I18N[currentLang].toast_meal_ok); await refreshAll(); }
async function logWater(delta) { await apiFetch("/api/log-water", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, delta }) }); showToast(I18N[currentLang].toast_water); await refreshAll(); }
async function toggleQuickHabit(hid) { await apiFetch("/api/journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, toggle_habit: hid }) }); showToast(I18N[currentLang].toast_meds_ok); await refreshAll(); }

// Meals
function renderMealsTab() {
  const t = I18N[currentLang], isHi = currentLang === "hi", mp = dash.assigned_meal_plan;
  setText("meals-plan-name", mp ? (isHi ? mp.plan_name_hi : mp.plan_name_en) : "-");
  setText("meals-adherence-pill", mp ? `${mp.completed_count}/${mp.total_count} ${t.done_suffix}` : "0/4");
  document.getElementById("meals-slot-list").innerHTML = mp ? Object.values(mp.slots).map(s => `
    <div class="slot-row ${s.completed ? 'done' : ''}">
      <img class="slot-thumb" src="${s.image || '/sample_foods/thali.jpg'}" alt="">
      <div class="slot-meta"><strong>${isHi ? s.name_hi : s.name_en}</strong><span>${t[s.slot_key]} • ${s.time} • ${s.cal} ${t.kcal}</span></div>
      ${s.completed ? `<span class="pill-badge green">✓</span>` : `<button class="primary-btn small" onclick="completePlanMeal('${s.slot_key}')">${t.i_ate_this}</button>`}
    </div>
  `).join("") : "";
  document.getElementById("presets-container").innerHTML = presets.map(p => `
    <div class="preset-card" onclick="analyzeFood({food_id:'${p.id}'})">
      <img src="${p.image}" alt="" loading="lazy"><div class="preset-card-body"><strong>${isHi ? p.name_hi : p.name_en}</strong><span>${(isHi ? p.tags_hi : p.tags_en).slice(0,2).join(" • ")}</span></div>
    </div>
  `).join("");
  document.getElementById("packaged-container").innerHTML = packagedFoods.map(pf => `
    <button class="packaged-item" type="button" onclick="analyzeFood({barcode:'${pf.barcode}'})">
      <div><strong>${isHi ? pf.name_hi : pf.name_en}</strong><span>${pf.brand} • ${pf.cal} ${t.kcal}</span></div><span class="pill-badge blue">${isHi ? pf.tag_hi : pf.tag_en}</span>
    </button>
  `).join("");
  const c = dash.consumed, tg = dash.targets;
  document.getElementById("meals-macro-bars").innerHTML = [
    [t.protein, c.protein, tg.protein, t.g, "var(--whoop-green)"],
    [t.calcium, c.calcium, tg.calcium, t.mg, "var(--whoop-teal)"],
    [t.fiber, c.fiber, tg.fiber, t.g, "var(--whoop-sleep)"],
    [t.calories, c.calories, tg.calories, t.kcal, "var(--whoop-blue)"],
  ].map(([l, cur, mx, u, col]) => `<div><div class="bar-label-row"><span>${l}</span><span>${Math.round(cur)}/${Math.round(mx)} ${u}</span></div><div class="bar-bg"><div class="bar-fill" style="width:${Math.min(100, Math.round(cur/(mx||1)*100))}%;background:${col};"></div></div></div>`).join("");
  document.getElementById("meals-logged-list").innerHTML = dash.meals.map(m => `<div class="logged-row"><div><strong>${isHi ? m.dish_name_hi : m.dish_name_en}</strong><div class="tiny-lbl">${Math.round(m.calories)} ${t.kcal} • ${t.quality} ${m.food_quality_score}</div></div><button class="del-btn" onclick="deleteMeal(${m.id})">${t.remove}</button></div>`).join("");
  document.getElementById("recommendations-container").innerHTML = dash.recommendations.map(rec => `
    <div class="rec-tile">
      <div class="row-between"><strong>${isHi ? rec.title_hi : rec.title_en}</strong><span class="pill-badge blue">~${rec.calories}</span></div>
      <div class="tiny-lbl" style="margin:0.25rem 0;">${isHi ? rec.portion_hi : rec.portion_en}</div>
      <div class="row-gap wrap-gap" style="margin:0.35rem 0;"><span class="pill-badge green">${isHi ? rec.protein_boost_hi : rec.protein_boost_en}</span><span class="pill-badge teal">${isHi ? rec.calcium_boost_hi : rec.calcium_boost_en}</span></div>
      <p class="muted-txt" style="margin-bottom:0.45rem;">${isHi ? rec.why_for_you_hi : rec.why_for_you_en}</p>
      <button class="primary-btn small" onclick="logRecMeal('${encodeURIComponent(JSON.stringify(rec))}')">+ ${t.add_diary}</button>
    </div>
  `).join("");
}

function setMealType(mt, btn) { currentMealType = mt; document.querySelectorAll(".meal-chips-row .chip-btn").forEach(b => b.classList.remove("active")); if (btn) btn.classList.add("active"); }
function startVoiceMealInput() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { showToast(I18N[currentLang].toast_voice_err); return; }
  const rec = new SR(); rec.lang = currentLang === "hi" ? "hi-IN" : "en-IN";
  rec.onresult = (ev) => { const txt = ev.results[0][0].transcript; document.getElementById("describe-meal-input").value = txt; analyzeFood({ dish_name: txt }); };
  rec.start();
}
async function startCamera() {
  try {
    cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    const v = document.getElementById("camera-video"); v.srcObject = cameraStream; v.style.display = "block";
    document.getElementById("preview-img").style.display = "none"; document.getElementById("camera-preview-wrap").style.display = "block";
    document.getElementById("btn-snap-photo").style.display = "inline-flex"; document.getElementById("btn-start-camera").style.display = "none";
  } catch (_) { showToast(I18N[currentLang].toast_cam_err); }
}
function stopCamera() {
  if (cameraStream) { cameraStream.getTracks().forEach(x => x.stop()); cameraStream = null; }
  document.getElementById("camera-video").style.display = "none";
  document.getElementById("btn-snap-photo").style.display = "none";
  document.getElementById("btn-start-camera").style.display = "inline-flex";
}
function snapPhoto() {
  const v = document.getElementById("camera-video"), cv = document.createElement("canvas");
  cv.width = v.videoWidth || 640; cv.height = v.videoHeight || 480;
  cv.getContext("2d").drawImage(v, 0, 0, cv.width, cv.height);
  const b64 = cv.toDataURL("image/jpeg", 0.85); stopCamera();
  const img = document.getElementById("preview-img"); img.src = b64; img.style.display = "block";
  analyzeFood({ image_base64: b64 });
}
function handleFileUpload(ev) {
  const f = ev.target.files[0]; if (!f) return;
  const rd = new FileReader();
  rd.onload = (e) => { const img = document.getElementById("preview-img"); img.src = e.target.result; img.style.display = "block"; document.getElementById("camera-preview-wrap").style.display = "block"; analyzeFood({ image_base64: e.target.result, dish_name: f.name }); };
  rd.readAsDataURL(f);
}
function analyzeDescribedMeal(e) { e.preventDefault(); const v = document.getElementById("describe-meal-input").value.trim(); if (v) analyzeFood({ dish_name: v }); }
async function analyzeFood(extra) {
  const card = document.getElementById("analysis-result-card"); card.style.display = "block";
  card.innerHTML = `<div class="muted-txt" style="text-align:center;padding:1rem;">...</div>`;
  currentAnalysis = await apiFetch("/api/analyze-food", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, meal_type: currentMealType, ...extra }) });
  renderAnalysisResult(currentAnalysis); card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}
function renderAnalysisResult(a) {
  const t = I18N[currentLang], isHi = currentLang === "hi", tot = a.totals || {};
  const giLbl = a.glycemic_impact === "low" ? t.gi_low : (a.glycemic_impact === "moderate" ? t.gi_moderate : t.gi_high);
  const disc = isHi ? (a.disclaimer_hi || "यह सामान्य स्वास्थ्य मार्गदर्शन है, चिकित्सकीय सलाह नहीं।") : (a.disclaimer_en || "General wellness guidance, not medical advice. Check with your doctor.");
  document.getElementById("analysis-result-card").innerHTML = `
    <div class="row-between wrap-gap">
      <div><div class="row-gap" style="margin-bottom:0.35rem;"><span class="pill-badge green">${t.quality} ${escapeHtml(a.food_quality_score)}/100</span><span class="pill-badge ${a.glycemic_impact === 'low' ? 'blue' : 'yellow'}">${escapeHtml(giLbl)}</span><span class="source-tag">${escapeHtml(sourceLabel(a.data_source))}</span></div><h3 class="section-h2">${escapeHtml(isHi ? a.dish_name_hi : a.dish_name_en)}</h3></div>
      <button class="soft-btn small" onclick="speakMealResult()">🔊</button>
    </div>
    <div class="macros-row">
      <div class="macro-tile"><strong style="color:var(--whoop-blue);">${escapeHtml(tot.calories)}</strong><span>${t.calories}</span></div>
      <div class="macro-tile"><strong style="color:var(--whoop-green);">${escapeHtml(tot.protein)}${t.g}</strong><span>${t.protein}</span></div>
      <div class="macro-tile"><strong style="color:var(--whoop-teal);">${escapeHtml(tot.calcium)}${t.mg}</strong><span>${t.calcium}</span></div>
      <div class="macro-tile"><strong style="color:var(--whoop-sleep);">${escapeHtml(tot.fiber)}${t.g}</strong><span>${t.fiber}</span></div>
      <div class="macro-tile"><strong>${escapeHtml(tot.sodium)}${t.mg}</strong><span>${t.sodium}</span></div>
    </div>
    <div class="tiny-lbl">${t.glucose_title}</div>
    <div class="chart-box" style="height:90px;">${buildAreaSvg(a.glucose_curve || [], "var(--whoop-blue)", "gcGrad", 220)}</div>
    <ul class="clean-list" style="margin:0.6rem 0;">${(isHi ? a.health_notes_hi : a.health_notes_en || []).map(n => `<li>${escapeHtml(n)}</li>`).join("")}</ul>
    <p class="disclaimer-bar">${escapeHtml(disc)}</p>
    <button class="primary-btn small" onclick="logCurrentAnalysis()">✓ ${t.add_diary}</button>
  `;
}
async function logCurrentAnalysis() { if (!currentAnalysis) return; await apiFetch("/api/log-meal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, ...currentAnalysis }) }); showToast(I18N[currentLang].toast_meal_ok); await refreshAll(); }
async function logRecMeal(enc) {
  const r = JSON.parse(decodeURIComponent(enc));
  await apiFetch("/api/log-meal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, meal_type: "dinner", dish_name_en: r.title_en, dish_name_hi: r.title_hi, totals: { calories: r.calories, protein: 16.5, carbs: 28, fat: 6, fiber: 6.5, calcium: 260, sodium: 180, potassium: 300 }, health_notes_en: [r.why_for_you_en], health_notes_hi: [r.why_for_you_hi], food_quality_score: 91, glycemic_impact: "low" }) });
  showToast(I18N[currentLang].toast_meal_ok); await refreshAll();
}
async function deleteMeal(id) { await apiFetch(`/api/meal/${id}`, { method: "DELETE" }); await refreshAll(); }
function confirmResetMeals() { openConfirm(I18N[currentLang].confirm_reset, async () => { await apiFetch("/api/clear-today", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) }); await refreshAll(); }); }

// Move (WHOOP 0-21 Strain Coach)
function renderMoveTab() {
  const t = I18N[currentLang], isHi = currentLang === "hi", fp = dash.assigned_fitness_plan, st = dash.systems.strain;
  setText("move-plan-name", fp ? (isHi ? fp.plan_name_hi : fp.plan_name_en) : "-");
  setText("move-strain-val", `${st.strain_21}`);
  setText("move-strain-line", `${t.target} ${st.target_min_21}–${st.target_max_21} • ${st.steps} steps`);
  setText("move-adherence-pill", fp ? `${fp.completed_count}/${fp.total_count} ${t.done_suffix}` : "0/3");
  document.getElementById("strain-target-band").style.left = `${(st.target_min_21 / 21) * 100}%`;
  document.getElementById("strain-target-band").style.width = `${((st.target_max_21 - st.target_min_21) / 21) * 100}%`;
  document.getElementById("strain-live-fill").style.width = `${Math.min(100, (st.strain_21 / 21) * 100)}%`;
  document.getElementById("move-load-bars").innerHTML = `
    <div><div class="bar-label-row"><span>${t.cardio_load}</span><span>${st.cardio_load}</span></div><div class="bar-bg"><div class="bar-fill" style="width:${Math.min(100, st.cardio_load * 2)}%;background:var(--whoop-blue);"></div></div></div>
    <div><div class="bar-label-row"><span>${t.muscular_load}</span><span>${st.muscular_load}</span></div><div class="bar-bg"><div class="bar-fill" style="width:${Math.min(100, st.muscular_load * 2)}%;background:var(--whoop-green);"></div></div></div>
  `;
  document.getElementById("exercise-cards-container").innerHTML = dash.exercises.map(ex => `
    <div class="ex-card ${ex.is_assigned ? 'assigned' : ''}">
      <div class="ex-img-box"><img src="${ex.image_file}" alt="" loading="lazy"><span class="ex-cat-badge">${isHi ? ex.category_hi : ex.category_en}</span></div>
      <div class="ex-body">
        <div>
          <span class="pill-badge ${ex.is_assigned ? 'blue' : 'sleep'}">${ex.is_assigned ? t.assigned_tag : (ex.is_recommended ? t.rec_tag : t.general_tag)}</span>
          <h3 class="section-h3" style="margin:0.35rem 0 0.2rem;">${isHi ? ex.name_hi : ex.name_en}</h3>
          <p class="muted-txt" style="margin-bottom:0.4rem;">${isHi ? ex.description_hi : ex.description_en}</p>
          <ol class="ex-steps">${(isHi ? ex.steps_hi : ex.steps_en).map(s => `<li>${s}</li>`).join("")}</ol>
          <div class="ex-prec" style="margin-top:0.45rem;"><strong>${t.precaution}:</strong> ${isHi ? ex.precautions_hi : ex.precautions_en}</div>
        </div>
        <div class="row-gap wrap-gap">
          <button class="strain-btn small" style="flex:1;" onclick="openTimer('${ex.id}')">⏱ ${t.timer}</button>
          <button class="primary-btn small" onclick="logWorkout('${ex.id}')">✓ ${t.log_ex}</button>
          <button class="soft-btn small" onclick="speakExercise('${ex.id}')">🔊</button>
        </div>
      </div>
    </div>
  `).join("");
}

async function logWorkout(exId) { await apiFetch("/api/log-workout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, exercise_id: exId }) }); showToast(I18N[currentLang].toast_ex_ok); await refreshAll(); }
function openTimer(exId) {
  const ex = dash.exercises.find(e => e.id === exId); if (!ex) return; timerEx = ex;
  const isHi = currentLang === "hi"; setText("timer-title", isHi ? ex.name_hi : ex.name_en); setText("timer-sub", isHi ? ex.duration_hi : ex.duration_en);
  timerLeft = ex.timer_seconds || 60; timerRunning = true; updateTimerDisplay();
  setText("btn-timer-toggle", I18N[currentLang].pause); document.getElementById("timer-modal").classList.add("active");
  clearInterval(timerInterval); timerInterval = setInterval(() => { if (!timerRunning) return; timerLeft--; updateTimerDisplay(); if (timerLeft <= 0) finishTimedExercise(); }, 1000);
}
function updateTimerDisplay() { setText("timer-display", `${String(Math.floor(timerLeft/60)).padStart(2,"0")}:${String(timerLeft%60).padStart(2,"0")}`); }
function toggleTimer() { timerRunning = !timerRunning; setText("btn-timer-toggle", timerRunning ? I18N[currentLang].pause : I18N[currentLang].resume); }
async function finishTimedExercise() { const ex = timerEx; closeTimer(); if (ex) await logWorkout(ex.id); }
function closeTimer() { clearInterval(timerInterval); timerRunning = false; document.getElementById("timer-modal").classList.remove("active"); }

// Health / Insights (ALL WHOOP & BEVEL REGULATORS)
function renderInsightsTab() {
  const t = I18N[currentLang], isHi = currentLang === "hi", sys = dash.systems;
  const brief = isHi ? dash.briefing_hi : dash.briefing_en;
  setText("intel-headline", brief.headline); setText("intel-summary", brief.summary);
  document.getElementById("intel-actions-list").innerHTML = brief.actions.map(a => `<li>${a}</li>`).join("");
  setText("stress-val", `${sys.stress.stress_3}`);
  setText("eb-val", `${sys.energy_bank.score}%`);
  document.getElementById("stress-chart-wrap").innerHTML = buildBarSvg(sys.stress.curve, "var(--whoop-yellow)");
  document.getElementById("eb-chart-wrap").innerHTML = buildAreaSvg(sys.energy_bank.curve, "var(--whoop-teal)", "ebGrad", 100);
  const tl = dash.timeline || [];
  document.getElementById("timeline-list").innerHTML = tl.length ? tl.map(x => `<div class="tl-row"><div class="tl-icon">${x.kind==="meal"?"🍽":(x.kind==="workout"?"⚡":"🩺")}</div><div class="tl-body"><strong>${isHi?x.title_hi:x.title_en}</strong><span>${isHi?x.meta_hi:x.meta_en}</span></div><span class="tl-time">${x.time}</span></div>`).join("") : `<p class="muted-txt">${t.timeline_empty}</p>`;

  // Sleep Regulators
  const sl = sys.sleep, totSt = Math.max(1, sl.deep_min + sl.rem_min + sl.core_min + sl.awake_min);
  setText("sleep-need-pill", t.sleep_need(sl.sleep_need_hours));
  document.getElementById("sleep-triad-grid").innerHTML = `
    <div class="triad-box"><strong>${sl.score}%</strong><span>${t.perf}</span></div>
    <div class="triad-box"><strong>${sl.sleep_efficiency}%</strong><span>${t.efficiency}</span></div>
    <div class="triad-box"><strong>${sl.sleep_consistency}%</strong><span>${t.consistency}</span></div>
  `;
  document.getElementById("sleep-planner-grid").innerHTML = `
    <div class="planner-tile"><span class="tiny-lbl">${t.peak}</span><strong style="color:var(--whoop-green);">${sl.peak_bedtime}</strong></div>
    <div class="planner-tile"><span class="tiny-lbl">${t.perform}</span><strong style="color:var(--whoop-blue);">${sl.perform_bedtime}</strong></div>
    <div class="planner-tile"><span class="tiny-lbl">${t.get_by}</span><strong style="color:var(--whoop-yellow);">${sl.get_by_bedtime}</strong></div>
  `;
  document.getElementById("sleep-stages-bar").innerHTML = `<div class="stages-bar"><div style="width:${sl.deep_min/totSt*100}%;background:var(--whoop-blue);"></div><div style="width:${sl.rem_min/totSt*100}%;background:var(--whoop-teal);"></div><div style="width:${sl.core_min/totSt*100}%;background:var(--whoop-sleep);"></div><div style="width:${sl.awake_min/totSt*100}%;background:var(--whoop-yellow);"></div></div>`;
  document.getElementById("sleep-stages-legend").innerHTML = `<span><i class="legend-dot" style="background:var(--whoop-blue);"></i>${t.deep} ${sl.deep_min}m</span><span><i class="legend-dot" style="background:var(--whoop-teal);"></i>${t.rem} ${sl.rem_min}m</span><span><i class="legend-dot" style="background:var(--whoop-sleep);"></i>${t.core} ${sl.core_min}m</span><span><i class="legend-dot" style="background:var(--whoop-yellow);"></i>${t.awake} ${sl.awake_min}m</span>`;
  setText("sleep-bank-pill", `${sl.sleep_bank_hours >= 0 ? "+" : ""}${sl.sleep_bank_hours}h`);
  document.getElementById("sleep-bank-chart").innerHTML = buildSleepBankSvg(dash.history_7d, sl.goal_hours);
  document.getElementById("rec-strain-chart").innerHTML = buildDualLineSvg(dash.history_7d);

  // Health Monitor & Pace of Aging (honest source labels, no fake watch claim)
  const vit = sys.vitality;
  setText("val-pace-aging", dash.has_metrics_today ? `${vit.pace_of_aging}x` : "—");
  setText("val-healthspan-delta", dash.has_metrics_today ? `${vit.healthspan_years_delta > 0 ? "+" : ""}${vit.healthspan_years_delta} ${t.yrs}` : "—");
  const isDemo = Boolean(dash.is_demo);
  const syncBtn = document.getElementById("btn-sync-wearable");
  if (syncBtn) syncBtn.style.display = isDemo ? "inline-flex" : "none";
  setText("wearable-status-line", isDemo ? "Demo simulated data (not a live watch)" : "Manual entry — web browsers cannot read Apple Watch directly");
  const hmVitals = (sys.health_monitor && sys.health_monitor.vitals) || [];
  document.getElementById("vitals-cards-grid").innerHTML = sys.health_monitor && sys.health_monitor.hidden
    ? `<p class="muted-txt">Vitals are private (hidden by parent sharing settings).</p>`
    : (hmVitals.length ? hmVitals.map(hv => `
    <div class="vital-tile ${escapeHtml(hv.status)}">
      <div class="row-between"><span class="tiny-lbl">${escapeHtml(isHi ? hv.label_hi : hv.label_en)}</span><span class="source-tag">${escapeHtml(sourceLabel(hv.source))}</span></div>
      <strong>${escapeHtml(hv.value)}</strong>
      <div class="row-between"><span class="tiny-lbl">${escapeHtml(hv.delta)}</span><span class="pill-badge ${hv.status === 'in_range' ? 'green' : (hv.status === 'watch' ? 'yellow' : 'red')}">${t[hv.status]}</span></div>
    </div>
  `).join("") : `<p class="muted-txt">No vitals logged yet. Enter a manual reading below.</p>`);

  // Journal
  document.getElementById("inp-sleep-hrs").value = sl.hours; setText("val-sleep-hrs", `${sl.hours}h`);
  document.getElementById("inp-nap-min").value = sl.nap_minutes; setText("val-nap-min", `${sl.nap_minutes}m`);
  document.getElementById("mood-row").innerHTML = [1,2,3,4,5].map(n => `<button type="button" class="chip-btn ${n===journalMood?'active':''}" onclick="journalMood=${n};renderInsightsTab();">${n}</button>`).join("");
  document.getElementById("pain-row").innerHTML = [1,2,3,4,5].map(n => `<button type="button" class="chip-btn ${n===journalPain?'active':''}" onclick="journalPain=${n};renderInsightsTab();">${n}</button>`).join("");
  document.getElementById("habits-grid").innerHTML = dash.journal.habit_catalog.map(h => {
    const on = Boolean(journalHabits[h.id]);
    return `<button type="button" class="habit-btn ${on ? (h.good ? 'good-on' : 'bad-on') : ''}" onclick="journalHabits['${h.id}']=!journalHabits['${h.id}'];renderInsightsTab();"><span>${h.icon} ${isHi ? h.name_hi : h.name_en}</span><span>${on ? "✓" : ""}</span></button>`;
  }).join("");
  document.getElementById("correlations-list").innerHTML = dash.journal.correlations.map(c => `<div class="corr-row"><span>${c.icon} ${isHi ? c.name_hi : c.name_en}</span><span class="pill-badge ${c.delta_recovery > 0 ? 'green' : 'red'}">${c.delta_recovery > 0 ? '+' : ''}${c.delta_recovery}%</span></div>`).join("");

  // Profile
  const p = dash.profile;
  document.getElementById("prof-name").value = p.name; document.getElementById("prof-age").value = p.age;
  document.getElementById("prof-sex").value = p.sex; document.getElementById("prof-weight").value = p.weight_kg;
  document.getElementById("prof-height").value = p.height_cm; document.getElementById("prof-sleep").value = p.sleep_goal_hours;
  const aSet = new Set(p.ailments || []);
  document.getElementById("ailments-chips").innerHTML = Object.entries(t.ailments).map(([k, lbl]) => `<label class="chip-label ${aSet.has(k)?'selected':''}" onclick="this.classList.toggle('selected')"><input type="checkbox" value="${k}" ${aSet.has(k)?'checked':''} style="display:none;"> ${lbl}</label>`).join("");
}

// SVG Helpers
function buildAreaSvg(pts, color, gradId, maxY = 100) {
  if (!pts.length) return "";
  const w = 320, h = 108, px = 8, py = 12, sx = (w - px*2)/Math.max(1, pts.length-1);
  const cs = pts.map((p, i) => [px + i*sx, h - py - (Math.min(maxY, p.value)/maxY)*(h - py*2)]);
  const lp = cs.map((c, i) => `${i?"L":"M"}${c[0].toFixed(1)},${c[1].toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><defs><linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="${color}" stop-opacity="0.32"/><stop offset="100%" stop-color="${color}" stop-opacity="0.02"/></linearGradient></defs><path d="${lp} L${cs[cs.length-1][0].toFixed(1)},${h-4} L${cs[0][0].toFixed(1)},${h-4} Z" fill="url(#${gradId})"/><path d="${lp}" fill="none" stroke="${color}" stroke-width="2.6" stroke-linecap="round"/></svg>`;
}
function buildBarSvg(pts, color) {
  if (!pts.length) return "";
  const w = 320, h = 108, px = 8, cw = (w - px*2)/pts.length;
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">${pts.map((p, i) => { const bh = Math.max(8, (p.value/100)*(h-20)); return `<rect x="${(px+i*cw+2).toFixed(1)}" y="${(h-10-bh).toFixed(1)}" width="${(cw-5).toFixed(1)}" height="${bh.toFixed(1)}" rx="3" fill="${color}" opacity="0.85"/>`; }).join("")}</svg>`;
}
function buildSleepBankSvg(hist, goal) {
  if (!hist.length) return "";
  const w = 340, h = 155, px = 14, cw = (w - px*2)/hist.length, maxH = 10, gy = h - 22 - (goal/maxH)*(h-36);
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><line x1="${px}" y1="${gy}" x2="${w-px}" y2="${gy}" stroke="var(--whoop-green)" stroke-dasharray="4 4" stroke-width="1.5"/>${hist.map((d, i) => { const bh = Math.max(8, (d.sleep_hours/maxH)*(h-36)), x = px+i*cw+5; return `<rect x="${x}" y="${h-22-bh}" width="${cw-10}" height="${bh}" rx="5" fill="${d.sleep_hours>=goal?'var(--whoop-sleep)':'var(--whoop-yellow)'}"/><text x="${x+(cw-10)/2}" y="${h-6}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${d.day}</text>`; }).join("")}</svg>`;
}
function buildDualLineSvg(hist) {
  if (!hist.length) return "";
  const w = 340, h = 155, px = 16, sx = (w - px*2)/Math.max(1, hist.length-1);
  const pf = (k) => hist.map((d, i) => `${i?"L":"M"}${(px+i*sx).toFixed(1)},${(h-22-(d[k]/100)*(h-36)).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><path d="${pf('recovery_score')}" fill="none" stroke="var(--whoop-green)" stroke-width="2.8" stroke-linecap="round"/><path d="${pf('strain_score')}" fill="none" stroke="var(--whoop-blue)" stroke-width="2.8" stroke-linecap="round"/>${hist.map((d, i) => `<text x="${px+i*sx}" y="${h-6}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${d.day}</text>`).join("")}</svg>`;
}

// Coach, Journal, Vitals, Sync, Plans, Auth
async function askHealthCoach(e, where) {
  e.preventDefault();
  const inp = document.getElementById(where === "home" ? "home-coach-input" : "coach-input");
  const q = inp.value.trim(); if (!q) return;
  const res = await apiFetch("/api/coach", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, question: q, lang: currentLang }) });
  lastCoachReply = res.reply;
  if (where === "home") { const b = document.getElementById("home-coach-reply"); b.style.display = "block"; b.innerText = lastCoachReply; }
  else { document.getElementById("coach-reply-box").style.display = "block"; setText("coach-reply-text", lastCoachReply); }
  inp.value = "";
}
function adjustSleep(d) { const inp = document.getElementById("inp-sleep-hrs"); const v = Math.max(3, Math.min(12, Math.round((parseFloat(inp.value)+d)*2)/2)); inp.value = v; setText("val-sleep-hrs", `${v}h`); }
async function saveJournal() { await apiFetch("/api/journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, sleep_hours: +document.getElementById("inp-sleep-hrs").value, nap_minutes: +document.getElementById("inp-nap-min").value, mood: journalMood, joint_pain_level: journalPain, habits: journalHabits }) }); showToast(I18N[currentLang].toast_saved); await refreshAll(); }
async function saveVitals(e) {
  e.preventDefault();
  const payload = { member_id: activeMemberId };
  const map = [
    ["vit-bp-sys", "bp_systolic"], ["vit-bp-dia", "bp_diastolic"],
    ["vit-fbs", "blood_sugar_fasting"], ["vit-ppbs", "blood_sugar_pp"],
    ["vit-rhr", "resting_hr"], ["vit-spo2", "spo2"],
  ];
  map.forEach(([id, key]) => {
    const val = document.getElementById(id).value;
    if (val !== "") payload[key] = +val;
  });
  try {
    const res = await apiFetch("/api/vitals", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    if (res.urgent_alert) {
      setText("urgent-modal-title", currentLang === "hi" ? "कृपया डॉक्टर को फ़ोन करें" : "Please call your doctor");
      setText("urgent-modal-msg", currentLang === "hi" ? res.urgent_alert.message_hi : res.urgent_alert.message_en);
      document.getElementById("urgent-alert-modal").classList.add("active");
    } else {
      showToast(I18N[currentLang].toast_saved);
    }
    await refreshAll();
  } catch (err) {
    showToast(err.message);
  }
}
async function syncWearable() {
  try {
    await apiFetch("/api/wearable-sync", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
    showToast("Demo simulated reading updated");
    await refreshAll();
  } catch (err) { showToast(err.message); }
}
function exportHealthCsv() { const rows = [["Date","SleepHrs","Recovery","Strain","Stress","EnergyBank"], ...dash.history_7d.map(d=>[d.date,d.sleep_hours,d.recovery_score,d.strain_score,d.stress_score,d.energy_bank])]; const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([rows.map(r=>r.join(",")).join("\n")],{type:"text/csv"})); a.download = `${dash.profile.name}-health.csv`; a.click(); }
async function saveProfile(e) {
  e.preventDefault();
  const ailments = [...document.querySelectorAll("#ailments-chips input:checked")].map(c=>c.value);
  await apiFetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, name: document.getElementById("prof-name").value, age: +document.getElementById("prof-age").value, sex: document.getElementById("prof-sex").value, weight_kg: +document.getElementById("prof-weight").value, height_cm: +document.getElementById("prof-height").value, sleep_goal_hours: +document.getElementById("prof-sleep").value, ailments }) });
  showToast(I18N[currentLang].toast_saved);
  await refreshAll();
}

// Privacy & Consent Controls
async function loadPrivacySettings() {
  if (!activeMemberId) return;
  const res = await apiFetch(`/api/privacy/settings?member_id=${activeMemberId}`);
  const sp = res.sharing_prefs || {};
  const setChk = (id, v) => { const el = document.getElementById(id); if (el) el.checked = Boolean(v); };
  setChk("priv-share-meds", sp.share_medicines);
  setChk("priv-share-meals", sp.share_meals);
  setChk("priv-share-vitals", sp.share_vitals);
  setChk("priv-share-mood", sp.share_mood);
  const cgEl = document.getElementById("privacy-caregivers-list");
  if (cgEl) {
    cgEl.innerHTML = (res.caregivers || []).length
      ? (res.caregivers || []).map(c => `<div class="access-log-row"><strong>${escapeHtml(c.full_name)}</strong><span>${escapeHtml(c.email)}</span></div>`).join("")
      : `<p class="muted-txt">No caregivers linked yet.</p>`;
  }
  const logEl = document.getElementById("privacy-access-log");
  if (logEl) {
    logEl.innerHTML = (res.access_logs || []).length
      ? (res.access_logs || []).slice(0, 10).map(l => `<div class="access-log-row"><span>${escapeHtml(l.viewer_name)} ${escapeHtml(l.action)}</span><span class="muted-txt">${escapeHtml(l.viewed_at)}</span></div>`).join("")
      : `<p class="muted-txt">No caregiver views logged yet.</p>`;
  }
}

async function saveSharingPrefs() {
  try {
    await apiFetch("/api/privacy/sharing", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        share_medicines: document.getElementById("priv-share-meds").checked,
        share_meals: document.getElementById("priv-share-meals").checked,
        share_vitals: document.getElementById("priv-share-vitals").checked,
        share_mood: document.getElementById("priv-share-mood").checked,
      }),
    });
    showToast("Sharing preferences saved");
    await loadPrivacySettings();
  } catch (err) { showToast(err.message); }
}

function confirmRevokeAccess() {
  openConfirm("Stop sharing all health categories with caregivers?", async () => {
    await apiFetch("/api/privacy/revoke", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
    showToast("Caregiver access revoked");
    await loadPrivacySettings();
  });
}

async function exportMyData() {
  try {
    const res = await fetch(`${API_BASE}/api/privacy/export?member_id=${activeMemberId}`, { headers: authToken ? { Authorization: `Bearer ${authToken}` } : {} });
    if (!res.ok) throw new Error("Export failed");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `aarogyamitr-data-${activeMemberId}.json`;
    a.click();
    showToast("Data exported");
  } catch (err) { showToast(err.message); }
}

function confirmDeleteMyData() {
  openConfirm("Permanently delete your account and all logged health data?", async () => {
    try {
      await apiFetch("/api/privacy/delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirm: "DELETE" }) });
      showToast("Account deleted");
      logoutUser();
    } catch (err) { showToast(err.message); }
  });
}

function openPlanModal(mid) {
  editingPlanMemberId = mid;
  const m = familyOverview.members.find(x => x.id === mid);
  selectedMealPlanId = (m && m.assigned_meal_plan && m.assigned_meal_plan.plan_id) || templates.meal_plans[0].id;
  selectedFitnessPlanId = (m && m.assigned_fitness_plan && m.assigned_fitness_plan.plan_id) || templates.fitness_plans[0].id;
  const mc = document.getElementById("meal-clinician-confirm"); if (mc) mc.checked = false;
  const fc = document.getElementById("fitness-clinician-confirm"); if (fc) fc.checked = false;
  const th = (m && m.alert_thresholds) || {};
  document.getElementById("th-bp-sys").value = th.bp_sys_urgent || 180;
  document.getElementById("th-bp-dia").value = th.bp_dia_urgent || 120;
  document.getElementById("th-sg-low").value = th.sugar_low_urgent || 70;
  document.getElementById("th-sg-high").value = th.sugar_high_urgent || 300;
  document.getElementById("th-spo2").value = th.spo2_low_urgent || 92;
  document.getElementById("th-clinician-confirm").checked = Boolean(th.clinician_confirmed);
  renderPlanTemplates();
  document.getElementById("plan-modal").classList.add("active");
}
function setPlanTab(tab, btn) {
  document.querySelectorAll("#plan-modal .seg-btn").forEach(b=>b.classList.remove("active"));
  btn.classList.add("active");
  document.getElementById("plan-meal-panel").style.display = tab==="meal"?"block":"none";
  document.getElementById("plan-fitness-panel").style.display = tab==="fitness"?"block":"none";
  document.getElementById("plan-thresholds-panel").style.display = tab==="thresholds"?"block":"none";
}
function renderPlanTemplates() {
  const isHi = currentLang === "hi";
  document.getElementById("meal-plan-templates-list").innerHTML = templates.meal_plans.map(p => `<button type="button" class="tpl-card ${p.id===selectedMealPlanId?'selected':''}" onclick="selectedMealPlanId='${p.id}';renderPlanTemplates();"><strong>${escapeHtml(isHi?p.name_hi:p.name_en)}</strong><span>${escapeHtml(isHi?p.focus_hi:p.focus_en)}</span><span class="plan-meta-line">${escapeHtml(isHi?p.author_hi:p.author_en)} · Reviewed ${escapeHtml(p.last_reviewed || "")} · ${escapeHtml(isHi?p.who_for_hi:p.who_for_en)}</span></button>`).join("");
  document.getElementById("fitness-plan-templates-list").innerHTML = templates.fitness_plans.map(p => `<button type="button" class="tpl-card ${p.id===selectedFitnessPlanId?'selected':''}" onclick="selectedFitnessPlanId='${p.id}';renderPlanTemplates();"><strong>${escapeHtml(isHi?p.name_hi:p.name_en)}</strong><span>${escapeHtml(isHi?p.focus_hi:p.focus_en)}</span><span class="plan-meta-line">${escapeHtml(isHi?p.author_hi:p.author_en)} · Reviewed ${escapeHtml(p.last_reviewed || "")} · ${escapeHtml(isHi?p.who_for_hi:p.who_for_en)}</span></button>`).join("");
}
async function saveAssignedMealPlan() {
  const n = document.getElementById("meal-caregiver-note").value.trim();
  const confirmed = document.getElementById("meal-clinician-confirm").checked;
  try {
    await apiFetch(`/api/member/${editingPlanMemberId}/meal-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan_id: selectedMealPlanId, caregiver_note_en: n, caregiver_note_hi: n, clinician_confirmed: confirmed }) });
    closeModal("plan-modal"); showToast(I18N[currentLang].toast_plan_ok); await refreshAll();
  } catch (err) { showToast(err.message); }
}
async function saveAssignedFitnessPlan() {
  const n = document.getElementById("fitness-caregiver-note").value.trim();
  const confirmed = document.getElementById("fitness-clinician-confirm").checked;
  try {
    await apiFetch(`/api/member/${editingPlanMemberId}/fitness-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan_id: selectedFitnessPlanId, caregiver_note_en: n, caregiver_note_hi: n, clinician_confirmed: confirmed }) });
    closeModal("plan-modal"); showToast(I18N[currentLang].toast_plan_ok); await refreshAll();
  } catch (err) { showToast(err.message); }
}
async function saveAlertThresholds() {
  try {
    await apiFetch(`/api/member/${editingPlanMemberId}/thresholds`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        bp_sys_urgent: +document.getElementById("th-bp-sys").value,
        bp_dia_urgent: +document.getElementById("th-bp-dia").value,
        sugar_low_urgent: +document.getElementById("th-sg-low").value,
        sugar_high_urgent: +document.getElementById("th-sg-high").value,
        spo2_low_urgent: +document.getElementById("th-spo2").value,
        clinician_confirmed: document.getElementById("th-clinician-confirm").checked,
      }),
    });
    showToast("Alert limits saved");
    await refreshAll();
  } catch (err) { showToast(err.message); }
}

function openAccountModal() { document.getElementById("account-modal").classList.add("active"); }
function openAddParentModal() { document.getElementById("add-parent-modal").classList.add("active"); }
function selectOnboardingRole(role) {
  document.getElementById("role-btn-parent").classList.toggle("active", role === "parent");
  document.getElementById("role-btn-caregiver").classList.toggle("active", role === "caregiver");
  setLandingTab(role === "parent" ? "join" : "create", document.getElementById(role === "parent" ? "ltab-join" : "ltab-create"));
}
function setLandingTab(tab, btn) {
  document.querySelectorAll("#auth-landing-tabs .seg-btn").forEach(b=>b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  ["create","join","login"].forEach(k => document.getElementById(`landing-form-${k}`).style.display = k===tab?"flex":"none");
}
function setAuthTab(tab, btn) { document.querySelectorAll("#account-modal .seg-btn").forEach(b=>b.classList.remove("active")); if (btn) btn.classList.add("active"); ["create","join","login"].forEach(k => document.getElementById(`auth-form-${k}`).style.display = k===tab?"flex":"none"); }
async function previewInviteCode(ctx) {
  const codeId = ctx === "landing" ? "l-join-code" : "join-code";
  const boxId = ctx === "landing" ? "landing-consent-box" : "modal-consent-box";
  const metaId = ctx === "landing" ? "l-consent-meta" : "m-consent-meta";
  const code = document.getElementById(codeId).value.trim();
  if (!code) { showToast("Enter your 8-character invite code"); return; }
  try {
    const res = await apiFetch("/api/invites/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ invite_code: code }) });
    if (ctx === "landing") landingInvitePreview = res; else modalInvitePreview = res;
    document.getElementById(boxId).style.display = "block";
    setText(metaId, `${res.invited_by} invited you to join ${res.family_name}. Choose what they can see before sending your request.`);
  } catch (err) {
    document.getElementById(boxId).style.display = "none";
    showToast(err.message);
  }
}
async function demoLogin(role) {
  if (!isDemoUrl()) { showToast("Demo mode is only available at ?demo=1"); return; }
  try {
    const res = await apiFetch("/api/auth/demo", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role, demo_mode: true }) });
    authToken = res.token; localStorage.setItem("aarogya_token", authToken); activeMemberId = res.user.linked_member_id || null;
    closeModal("account-modal");
    await bootstrapApp();
  } catch (err) { showToast(err.message); }
}
async function logoutUser() {
  try { if (authToken) await apiFetch("/api/auth/logout", { method: "POST" }); } catch (_) {}
  authToken = ""; currentUser = null; activeMemberId = null; familyOverview = null; dash = null;
  localStorage.removeItem("aarogya_token");
  closeModal("account-modal");
  showAuthLanding();
}
async function submitRegister(e, ctx) {
  e.preventDefault();
  const p = ctx === "landing" ? "l-" : "";
  try {
    const res = await apiFetch("/api/auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ full_name: document.getElementById(`${p}reg-fullname`).value, family_name: document.getElementById(`${p}reg-family`).value, parent_name: document.getElementById(`${p}reg-parent`).value, email: document.getElementById(`${p}reg-email`).value, password: document.getElementById(`${p}reg-pass`).value }) });
    authToken = res.token; localStorage.setItem("aarogya_token", authToken); activeMemberId = res.member_id;
    closeModal("account-modal"); await bootstrapApp();
  } catch(err){ showToast(err.message); }
}
async function submitJoin(e, ctx) {
  e.preventDefault();
  const p = ctx === "landing" ? "l-" : "";
  const consentBox = document.getElementById(ctx === "landing" ? "landing-consent-box" : "modal-consent-box");
  if (consentBox.style.display === "none") {
    await previewInviteCode(ctx);
    return;
  }
  const accepted = document.getElementById(ctx === "landing" ? "l-consent-accept" : "m-consent-accept").checked;
  if (!accepted) { showToast("Please review and check the consent box to continue"); return; }
  const sharingPrefs = ctx === "landing" ? {
    share_medicines: document.getElementById("l-share-meds").checked,
    share_meals: document.getElementById("l-share-meals").checked,
    share_vitals: document.getElementById("l-share-vitals").checked,
    share_mood: document.getElementById("l-share-mood").checked,
  } : { share_medicines: true, share_meals: true, share_vitals: true, share_mood: true };
  try {
    const res = await apiFetch("/api/auth/join", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ invite_code: document.getElementById(`${p}join-code`).value, full_name: document.getElementById(`${p}join-name`).value, email: document.getElementById(`${p}join-email`).value, password: document.getElementById(`${p}join-pass`).value, consent_accepted: true, sharing_prefs: sharingPrefs }) });
    authToken = res.token; localStorage.setItem("aarogya_token", authToken); activeMemberId = res.user.linked_member_id || null;
    closeModal("account-modal"); await bootstrapApp();
  } catch(err){ showToast(err.message); }
}
async function submitLogin(e, ctx) {
  e.preventDefault();
  const p = ctx === "landing" ? "l-" : "";
  try {
    const res = await apiFetch("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email: document.getElementById(`${p}login-email`).value, password: document.getElementById(`${p}login-pass`).value }) });
    authToken = res.token; localStorage.setItem("aarogya_token", authToken); activeMemberId = res.user.linked_member_id || null;
    closeModal("account-modal"); await bootstrapApp();
  } catch(err){ showToast(err.message); }
}
async function submitAddParent(e) { e.preventDefault(); await apiFetch("/api/family/members", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: document.getElementById("new-p-name").value, age: +document.getElementById("new-p-age").value, sex: document.getElementById("new-p-sex").value }) }); closeModal("add-parent-modal"); showToast(I18N[currentLang].toast_parent_added); await refreshAll(); }

function speakText(txt) { if (!("speechSynthesis" in window) || !txt) return; window.speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(txt); u.lang = currentLang==="hi"?"hi-IN":"en-IN"; u.rate = 0.92; window.speechSynthesis.speak(u); }
function speakTodayPlan() { const isHi = currentLang==="hi", mp = dash.assigned_meal_plan, fp = dash.assigned_fitness_plan, nm = mp?Object.values(mp.slots).find(s=>!s.completed):null, ne = fp?fp.exercises.find(e=>!e.completed):null; speakText(isHi ? `नमस्ते ${dash.profile.name}। रिकवरी ${dash.systems.recovery.score} प्रतिशत है। ${nm?nm.name_hi+'। ':''}${ne?ne.name_hi:''}` : `Namaste ${dash.profile.name}. Recovery is ${dash.systems.recovery.score} percent. ${nm?nm.name_en+'. ':''}${ne?ne.name_en:''}`); }
function speakBriefing() { const b = currentLang==="hi"?dash.briefing_hi:dash.briefing_en; speakText(`${b.headline}. ${b.summary}`); }
function speakCoachReply() { speakText(lastCoachReply); }
function speakMealResult() { if (!currentAnalysis) return; speakText(currentLang==="hi"?currentAnalysis.dish_name_hi:currentAnalysis.dish_name_en); }
function speakRecommendations() { const isHi = currentLang==="hi"; speakText(dash.recommendations.map(r=>isHi?r.title_hi:r.title_en).join(", ")); }
function speakExercise(exId) { const ex = dash.exercises.find(e=>e.id===exId); if (!ex) return; const isHi = currentLang==="hi"; speakText(`${isHi?ex.name_hi:ex.name_en}. ${(isHi?ex.steps_hi:ex.steps_en).join(". ")}`); }
