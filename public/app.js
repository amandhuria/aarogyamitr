// AarogyaMitr v3.5.0 (Spec 3 Full Parity + Warm Spec 1 Tokens + Phase 1 Safety/Privacy)
// Every pre-redesign health, meal, fitness, sleep, journal, coach & caregiver feature is present.

const API_BASE = (window.APP_CONFIG && window.APP_CONFIG.API_BASE) || "";
let authToken = localStorage.getItem("aarogya_token") || "";
let currentTheme = localStorage.getItem("aarogya_theme") || "light";
let currentTextSize = localStorage.getItem("aarogya_text_size") || "normal";
let showAdvOnHome = localStorage.getItem("aarogya_show_adv_home") === "true";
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
let timerTotal = 60;
let timerHalfSpoken = false;
let timerRunning = false;
let timerEx = null;
let checkinMood = 4;
let checkinPain = 2;
let journalHabits = {};
let selectedMealPlanId = "diabetic_low_gi";
let selectedFitnessPlanId = "joint_knee_care";
let planDraftMemberId = null;
let mealDraft = null;
let fitnessDraft = null;
let aiSuggestions = { meal: null, fitness: null };
let showExLibrary = false;
let showCustomExForm = false;
let exLibraryCategory = "all";
let exLibraryQuery = "";
let editingRoutineExId = null;
const RANDOM_BONUS_EXERCISES = [
  { name_en: "Neck Side Tilt Stretch", name_hi: "गर्दन का हल्का साइड स्ट्रेच", workout_type: "recovery", duration_en: "6 slow holds each side", duration_hi: "दोनों ओर 6 धीमे होल्ड", timer_seconds: 60, steps_en: ["Sit upright with relaxed shoulders.", "Tilt your right ear gently toward your right shoulder and hold 5 seconds.", "Return to center and switch sides slowly."], steps_hi: ["कंधे ढीले रखकर सीधे बैठें।", "दायां कान हल्के से दाएं कंधे की ओर झुकाएं और 5 सेकंड रुकें।", "मध्य में आकर दूसरी ओर धीरे दोहराएं।"], precautions_en: "Never roll the neck backward forcefully.", precautions_hi: "गर्दन को जबरदस्ती पीछे न घुमाएं।" },
  { name_en: "Seated Torso Twist", name_hi: "कुर्सी पर हल्का कमर घुमाव", workout_type: "recovery", duration_en: "5 gentle twists each side", duration_hi: "दोनों ओर 5 हल्के घुमाव", timer_seconds: 60, steps_en: ["Sit tall with feet flat on the floor.", "Place right hand on outer left knee and gently turn chest left.", "Breathe calmly for 5 seconds, then switch sides."], steps_hi: ["पैर ज़मीन पर टिकाकर सीधे बैठें।", "दायां हाथ बाएं घुटने पर रखकर सीने को हल्के से बाईं ओर मोड़ें।", "5 सेकंड सामान्य सांस लें और फिर दूसरी ओर दोहराएं।"], precautions_en: "Keep the twist gentle; stop if lower back hurts.", precautions_hi: "मोड़ बिल्कुल हल्का रखें; कमर दर्द होने पर रुकें।" },
  { name_en: "Seated Toe Taps & Heel Lifts", name_hi: "बैठकर पंजे व एड़ी टैप", workout_type: "cardio", duration_en: "90 seconds gentle rhythm", duration_hi: "90 सेकंड आरामदायक लय", timer_seconds: 90, steps_en: ["Sit tall with feet flat on the floor.", "Lift both toes up leaving heels down, then lower softly.", "Alternate lifting heels up leaving toes down in a steady rhythm."], steps_hi: ["पैर ज़मीन पर रखकर सीधे बैठें।", "एड़ियां टिकाकर दोनों पंजे ऊपर उठाएं और नीचे रखें।", "फिर पंजे टिकाकर एड़ियां उठाएं और लयबद्ध रूप से दोहराएं।"], precautions_en: "Pause if calves feel tight or cramping.", precautions_hi: "पिंडली में ऐंठन होने पर आराम करें।" },
  { name_en: "Palming Eye Relaxation", name_hi: "हथेली से आंखों को विश्राम", workout_type: "recovery", duration_en: "2 minutes calm rest", duration_hi: "2 मिनट शांत विश्राम", timer_seconds: 120, steps_en: ["Rub both palms gently together until comfortably warm.", "Close eyes and cup warm palms softly over them without pressing.", "Take slow, quiet breaths for 2 minutes."], steps_hi: ["दोनों हथेलियों को हल्के से रगड़कर गर्म करें।", "आंखें बंद करके हथेलियों को बिना दबाव दिए आंखों पर रखें।", "2 मिनट तक शांत और धीमी सांस लें।"], precautions_en: "Keep hands clean and never press on the eyelids.", precautions_hi: "हाथ साफ रखें और पलकों पर दबाव न डालें।" },
  { name_en: "Seated Cat-Cow Spine Stretch", name_hi: "कुर्सी पर हल्की रीढ़ लचीलापन मुद्रा", workout_type: "recovery", duration_en: "8 slow breath cycles", duration_hi: "8 धीमी सांस चक्र", timer_seconds: 90, steps_en: ["Sit forward on a sturdy chair with hands on your knees.", "Inhale, gently lift chest and look slightly ahead.", "Exhale, round your back comfortably and draw chin slightly down."], steps_hi: ["मजबूत कुर्सी पर बैठें और दोनों हाथ घुटनों पर रखें।", "सांस लेते हुए सीना हल्का आगे और ऊपर उठाएं।", "सांस छोड़ते हुए पीठ हल्की गोल करें और ठोड़ी नीचे लाएं।"], precautions_en: "Move smoothly with breath and stay within comfort.", precautions_hi: "सांस के साथ आरामदायक दायरे में धीरे-धीरे करें।" },
];
let lastGeneratedInvite = { code: "", invite_url: "" };
let mealEstimatingSlots = {};
let pendingAiExMeta = null;
let lastFocusedEl = null;
let lastParentTab = "today";
let currentParentTab = "today";
let currentHealthSub = "hub";
let lastCoachReply = null;

const t = (k, v) => window.AM_I18N.t(k, v);

function escapeHtml(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function hydrateStaticIcons() {
  document.querySelectorAll("[data-icon]").forEach((el) => {
    const name = el.getAttribute("data-icon");
    const size = parseInt(el.getAttribute("data-icon-size") || "20", 10);
    el.innerHTML = window.iconSvg(name, size);
  });
}

function sourceLabel(src) {
  if (src === "demo_simulated") return t("source.demo_simulated");
  if (src === "photo_ai") return t("source.photo_ai");
  return t("source.manual");
}

function isDemoUrl() {
  return new URLSearchParams(window.location.search).get("demo") === "1";
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

function showToast(msg) {
  const w = document.getElementById("toast-wrap");
  if (!w) return;
  const text = String(msg || "");
  if ([...w.querySelectorAll(".toast-item")].some((el) => el.textContent === text)) return;
  const d = document.createElement("div");
  d.className = "toast-item";
  d.textContent = text;
  w.appendChild(d);
  setTimeout(() => d.remove(), 2600);
}

function openModal(id) {
  const m = document.getElementById(id);
  if (!m) return;
  lastFocusedEl = document.activeElement;
  m.classList.add("active");
  const focusable = m.querySelector("button, a[href], input, select, textarea");
  if (focusable) focusable.focus();
}

function closeModal(id, e) {
  if (e && e.target.id !== id) return;
  const m = document.getElementById(id);
  if (m) m.classList.remove("active");
  if (lastFocusedEl && typeof lastFocusedEl.focus === "function") {
    lastFocusedEl.focus();
    lastFocusedEl = null;
  }
}

function openConfirm(msg, onYes, confirmLabel) {
  setText("confirm-msg", msg);
  const yesBtn = document.getElementById("confirm-yes");
  yesBtn.textContent = confirmLabel || t("confirm.title");
  yesBtn.onclick = () => { closeModal("confirm-modal"); onYes(); };
  openModal("confirm-modal");
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    document.querySelectorAll(".modal-backdrop.active").forEach((m) => m.classList.remove("active"));
    if (lastFocusedEl && typeof lastFocusedEl.focus === "function") {
      lastFocusedEl.focus();
      lastFocusedEl = null;
    }
  }
});

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return data;
}

// ---------- Boot & Role Shells ----------
document.addEventListener("DOMContentLoaded", async () => {
  hydrateStaticIcons();
  setTheme(currentTheme);
  setTextSize(currentTextSize);
  const advChk = document.getElementById("pref-show-adv-home");
  if (advChk) advChk.checked = showAdvOnHome;
  const savedLang = localStorage.getItem("aarogya_lang") || "en";
  await window.AM_I18N.init(savedLang);
  let demoAllowed = true;
  try {
    const pubCfg = await (await fetch(`${API_BASE}/api/public/config`)).json();
    demoAllowed = pubCfg.demo_enabled !== false;
  } catch (_) {}
  const demoFlag = isDemoUrl() && demoAllowed;
  ["landing-demo-section", "p-demo-switch-wrap", "cg-demo-switch-wrap"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.style.display = demoFlag ? "block" : "none";
  });
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  const invParam = new URLSearchParams(window.location.search).get("invite");
  if (invParam) {
    const inp = document.getElementById("l-join-code");
    if (inp) inp.value = invParam;
    selectOnboardingRole("parent");
  }
  bootstrapApp();
});

function showView(which) {
  document.getElementById("view-auth").style.display = which === "auth" ? "block" : "none";
  document.getElementById("view-pending").style.display = which === "pending" ? "block" : "none";
  document.getElementById("shell-parent").style.display = which === "parent" ? "block" : "none";
  document.getElementById("shell-caregiver").style.display = which === "caregiver" ? "block" : "none";
  const isDemo = Boolean(currentUser && currentUser.is_demo && (which === "parent" || which === "caregiver"));
  document.getElementById("demo-banner").style.display = isDemo ? "flex" : "none";
  document.body.classList.toggle("has-demo", isDemo);
}

function setTheme(th) {
  currentTheme = th === "dark" ? "dark" : "light";
  localStorage.setItem("aarogya_theme", currentTheme);
  document.documentElement.setAttribute("data-theme", currentTheme);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", currentTheme === "dark" ? "#0F1722" : "#0F766E");
  document.querySelectorAll("[data-theme-btn]").forEach((btn) => {
    const active = btn.getAttribute("data-theme-btn") === currentTheme;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function setTextSize(sz) {
  const valid = ["normal", "large", "xlarge"].includes(sz) ? sz : "normal";
  currentTextSize = valid;
  localStorage.setItem("aarogya_text_size", valid);
  document.documentElement.setAttribute("data-text-size", valid);
  document.querySelectorAll("[data-size-btn]").forEach((btn) => {
    const active = btn.getAttribute("data-size-btn") === valid;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function setShowAdvOnHome(on) {
  showAdvOnHome = Boolean(on);
  localStorage.setItem("aarogya_show_adv_home", showAdvOnHome ? "true" : "false");
  if (dash && currentUser && currentUser.role === "parent") renderParentTodayAdv();
}

async function setLanguage(lang) {
  await window.AM_I18N.setLanguage(lang);
  if (dash && familyOverview) renderApp();
}

async function bootstrapApp() {
  if (!authToken) {
    showView("auth");
    return;
  }
  try {
    const me = await apiFetch("/api/auth/me");
    currentUser = me.user;
    if (currentUser.approval_status && currentUser.approval_status !== "approved") {
      showView("pending");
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
    activeMemberId = currentUser.linked_member_id || (me.members[0] && me.members[0].id) || null;
    showView(currentUser.role === "parent" ? "parent" : "caregiver");
    await refreshAll();
    if (window.AM_NATIVE_HEALTH && typeof window.AM_NATIVE_HEALTH.setupAutoSync === "function") {
      window.AM_NATIVE_HEALTH.setupAutoSync(
        () => ({ memberId: activeMemberId, authToken }),
        () => refreshAll()
      );
    }
  } catch (err) {
    if (err.status === 401) {
      authToken = "";
      localStorage.removeItem("aarogya_token");
      showView("auth");
    } else if (err.status === 403) {
      showView("pending");
    } else {
      showToast(err.message);
      showView("auth");
    }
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
    checkinMood = st.journal && st.journal.mood != null ? st.journal.mood : 4;
    checkinPain = st.journal && st.journal.joint_pain_level != null ? st.journal.joint_pain_level : 2;
    journalHabits = { ...((st.journal && st.journal.habits) || {}) };
    renderApp();
    if (currentUser && currentUser.role === "child") {
      loadPendingApprovals().catch(() => {});
    } else {
      loadPrivacySettings().catch(() => {});
    }
  } catch (err) {
    if (err.status === 401) logoutUser();
    else showToast(err.message);
  }
}

function renderApp() {
  if (!dash || !familyOverview || !currentUser) return;
  if (currentUser.role === "parent") renderParentShell();
  else renderCaregiverShell();
  if (currentAnalysis) renderAnalysisResult(currentAnalysis);
  if (lastCoachReply) renderCoachReply(lastCoachReply);
}

// ---------- Navigation ----------
function switchParentTab(tab) {
  if (typeof stopAllSpeech === "function") stopAllSpeech();
  if (tab !== "settings") lastParentTab = tab;
  currentParentTab = tab;
  document.querySelectorAll("#shell-parent .tab-pane").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll("#parent-bottom-nav .nav-btn").forEach((b) => b.classList.remove("active"));
  const pane = document.getElementById(`p-tab-${tab}`);
  if (pane) pane.classList.add("active");
  const btn = document.getElementById(`pnav-${tab}`);
  if (btn) btn.classList.add("active");
  const gear = document.getElementById("p-btn-settings");
  if (gear) gear.classList.toggle("active", tab === "settings");
  if (tab !== "meals" && cameraStream) stopCamera();
  window.scrollTo({ top: 0 });
}

function openParentSettings() {
  if (currentParentTab !== "settings") lastParentTab = currentParentTab;
  switchParentTab("settings");
  loadPrivacySettings().catch(() => {});
}

function closeParentSettings() {
  switchParentTab(lastParentTab || "today");
}

function openHealthSub(sub) {
  currentHealthSub = sub || "hub";
  switchParentTab("health");
  document.querySelectorAll("#p-tab-health .health-subpane").forEach((el) => el.classList.remove("active"));
  const target = document.getElementById(`p-health-${currentHealthSub}`);
  if (target) target.classList.add("active");
  window.scrollTo({ top: 0 });
}

function jumpToSnapFood() {
  switchParentTab("meals");
  const card = document.getElementById("p-meal-logger-card");
  if (card) card.scrollIntoView({ behavior: "smooth", block: "start" });
}

function switchCaregiverTab(tab) {
  if (typeof stopAllSpeech === "function") stopAllSpeech();
  document.querySelectorAll("#shell-caregiver .cg-pane").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll("[data-cg-nav]").forEach((b) => b.classList.toggle("active", b.getAttribute("data-cg-nav") === tab));
  const pane = document.getElementById(`c-tab-${tab}`);
  if (pane) pane.classList.add("active");
  window.scrollTo({ top: 0 });
}

// ---------- Auth & Onboarding ----------
function selectOnboardingRole(role) {
  document.getElementById("role-btn-parent").classList.toggle("active", role === "parent");
  document.getElementById("role-btn-caregiver").classList.toggle("active", role === "caregiver");
  setLandingTab(role === "parent" ? "join" : "create", document.getElementById(role === "parent" ? "ltab-join" : "ltab-create"));
}

function setLandingTab(tab, btn) {
  document.querySelectorAll("#auth-landing-tabs .seg-btn").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  ["create", "join", "login"].forEach((k) => {
    document.getElementById(`landing-form-${k}`).style.display = k === tab ? "flex" : "none";
  });
}

async function previewInviteCode() {
  const code = document.getElementById("l-join-code").value.trim();
  if (!code) { showToast(t("auth.ph_invite")); return; }
  try {
    const res = await apiFetch("/api/invites/preview", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ invite_code: code }),
    });
    document.getElementById("landing-consent-box").style.display = "block";
    setText("l-consent-meta", t("auth.consent_meta", { name: res.invited_by, family: res.family_name }));
  } catch (err) {
    document.getElementById("landing-consent-box").style.display = "none";
    showToast(err.message);
  }
}

async function submitRegister(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/auth/register", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: document.getElementById("l-reg-fullname").value,
        family_name: document.getElementById("l-reg-family").value,
        parent_name: document.getElementById("l-reg-parent").value,
        email: document.getElementById("l-reg-email").value,
        password: document.getElementById("l-reg-pass").value,
      }),
    });
    authToken = res.token;
    localStorage.setItem("aarogya_token", authToken);
    activeMemberId = res.member_id;
    await bootstrapApp();
  } catch (err) { showToast(err.message); }
}

async function submitJoin(e) {
  e.preventDefault();
  const box = document.getElementById("landing-consent-box");
  if (box.style.display === "none") { await previewInviteCode(); return; }
  if (!document.getElementById("l-consent-accept").checked) {
    showToast(t("auth.consent_accept"));
    return;
  }
  try {
    const res = await apiFetch("/api/auth/join", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        invite_code: document.getElementById("l-join-code").value,
        full_name: document.getElementById("l-join-name").value,
        email: document.getElementById("l-join-email").value,
        password: document.getElementById("l-join-pass").value,
        consent_accepted: true,
        sharing_prefs: {
          share_medicines: document.getElementById("l-share-meds").checked,
          share_meals: document.getElementById("l-share-meals").checked,
          share_vitals: document.getElementById("l-share-vitals").checked,
          share_mood: document.getElementById("l-share-mood").checked,
        },
      }),
    });
    authToken = res.token;
    localStorage.setItem("aarogya_token", authToken);
    activeMemberId = res.user.linked_member_id || null;
    await bootstrapApp();
  } catch (err) { showToast(err.message); }
}

async function submitLogin(e) {
  e.preventDefault();
  const errBox = document.getElementById("auth-error-banner");
  if (errBox) { errBox.style.display = "none"; errBox.textContent = ""; }
  try {
    const res = await apiFetch("/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("l-login-email").value,
        password: document.getElementById("l-login-pass").value,
      }),
    });
    authToken = res.token;
    localStorage.setItem("aarogya_token", authToken);
    activeMemberId = res.user.linked_member_id || null;
    await bootstrapApp();
  } catch (err) {
    if (errBox) { errBox.textContent = err.message; errBox.style.display = "block"; }
    showToast(err.message);
  }
}

async function demoLogin(role) {
  if (!isDemoUrl()) return;
  try {
    const res = await apiFetch("/api/auth/demo", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role, demo_mode: true }),
    });
    authToken = res.token;
    localStorage.setItem("aarogya_token", authToken);
    activeMemberId = res.user.linked_member_id || null;
    lastCoachReply = null;
    currentAnalysis = null;
    await bootstrapApp();
  } catch (err) { showToast(err.message); }
}

async function logoutUser() {
  try { if (authToken) await apiFetch("/api/auth/logout", { method: "POST" }); } catch (_) {}
  authToken = ""; currentUser = null; activeMemberId = null; familyOverview = null; dash = null;
  lastCoachReply = null; currentAnalysis = null;
  localStorage.removeItem("aarogya_token");
  showView("auth");
}

// ---------- SVG Chart Helpers (warm Spec 1 tokens) ----------
function statusBadgeHtml(kind, label) {
  const icon = kind === "good" ? "check-circle" : (kind === "watch" ? "alert-triangle" : (kind === "urgent" ? "shield-alert" : "alert-circle"));
  const cls = kind === "good" ? "badge-good" : (kind === "watch" ? "badge-watch" : (kind === "urgent" ? "badge-urgent" : "badge-neutral"));
  return `<span class="badge ${cls}">${window.iconSvg(icon, 16)} ${escapeHtml(label)}</span>`;
}

function buildAreaSvg(pts, colorVar, gradId, maxY = 100) {
  if (!pts || !pts.length) return `<p class="meta-txt">—</p>`;
  const w = 320, h = 112, px = 8, py = 12;
  const sx = (w - px * 2) / Math.max(1, pts.length - 1);
  const cs = pts.map((p, i) => [px + i * sx, h - py - (Math.min(maxY, Math.max(0, Number(p.value) || 0)) / maxY) * (h - py * 2)]);
  const lp = cs.map((c, i) => `${i ? "L" : "M"}${c[0].toFixed(1)},${c[1].toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Trend area chart">
    <defs><linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" style="stop-color:${colorVar};stop-opacity:0.28"/><stop offset="100%" style="stop-color:${colorVar};stop-opacity:0.02"/></linearGradient></defs>
    <path d="${lp} L${cs[cs.length - 1][0].toFixed(1)},${h - 4} L${cs[0][0].toFixed(1)},${h - 4} Z" fill="url(#${gradId})"/>
    <path d="${lp}" fill="none" style="stroke:${colorVar};" stroke-width="2.6" stroke-linecap="round"/>
  </svg>`;
}

function buildBarSvg(pts, colorVar) {
  if (!pts || !pts.length) return `<p class="meta-txt">—</p>`;
  const w = 320, h = 112, px = 8, cw = (w - px * 2) / pts.length;
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Stress bar chart">
    ${pts.map((p, i) => {
      const bh = Math.max(8, (Math.min(100, Math.max(0, Number(p.value) || 0)) / 100) * (h - 22));
      return `<rect x="${(px + i * cw + 2).toFixed(1)}" y="${(h - 10 - bh).toFixed(1)}" width="${Math.max(4, cw - 5).toFixed(1)}" height="${bh.toFixed(1)}" rx="3" style="fill:${colorVar};" opacity="0.86"/>`;
    }).join("")}
  </svg>`;
}

function buildSleepBankSvg(hist, goal) {
  if (!hist || !hist.length) return `<p class="meta-txt">${escapeHtml(t("health.no_history"))}</p>`;
  const w = 340, h = 132, px = 12, cw = (w - px * 2) / hist.length, maxH = 10;
  const g = Math.min(maxH, Math.max(4, Number(goal) || 7.5));
  const gy = h - 8 - (g / maxH) * (h - 20);
  const labels = hist.map((d) => `<span>${escapeHtml(d.day || window.AM_I18N.formatShortDateIN(d.date))}</span>`).join("");
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="7-day sleep bank">
    <line x1="${px}" y1="${gy}" x2="${w - px}" y2="${gy}" style="stroke:var(--good);" stroke-dasharray="4 4" stroke-width="1.5"/>
    ${hist.map((d, i) => {
      const hrs = Number(d.sleep_hours) || 0;
      const bh = Math.max(6, (Math.min(maxH, hrs) / maxH) * (h - 20));
      const x = px + i * cw + 5;
      const fill = hrs >= g ? "var(--neem)" : "var(--turmeric)";
      return `<rect x="${x.toFixed(1)}" y="${(h - 8 - bh).toFixed(1)}" width="${Math.max(8, cw - 10).toFixed(1)}" height="${bh.toFixed(1)}" rx="5" style="fill:${fill};"/>`;
    }).join("")}
  </svg><div class="chart-labels">${labels}</div>`;
}

function buildDualLineSvg(hist) {
  if (!hist || !hist.length) return `<p class="meta-txt">${escapeHtml(t("health.no_history"))}</p>`;
  const w = 340, h = 132, px = 12, sx = (w - px * 2) / Math.max(1, hist.length - 1);
  const pf = (k) => hist.map((d, i) => `${i ? "L" : "M"}${(px + i * sx).toFixed(1)},${(h - 10 - (Math.min(100, Math.max(0, Number(d[k]) || 0)) / 100) * (h - 22)).toFixed(1)}`).join(" ");
  const labels = hist.map((d) => `<span>${escapeHtml(d.day || window.AM_I18N.formatShortDateIN(d.date))}</span>`).join("");
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Recovery vs Strain">
    <path d="${pf("recovery_score")}" fill="none" style="stroke:var(--good);" stroke-width="2.8" stroke-linecap="round"/>
    <path d="${pf("strain_score")}" fill="none" style="stroke:var(--neem);" stroke-width="2.8" stroke-linecap="round"/>
  </svg><div class="chart-labels line-labels">${labels}</div>`;
}

function buildNutrientsBarsHtml(consumed, targets) {
  const c = consumed || {}, tg = targets || {};
  const rows = [
    { lbl: t("meals.calories"), val: Math.round(c.calories || 0), max: Math.max(1, Math.round(tg.calories || 1600)), unit: t("meals.cal"), cls: "turmeric" },
    { lbl: t("meals.protein"), val: Number((c.protein || 0).toFixed(1)), max: Math.max(1, Math.round(tg.protein || 60)), unit: t("meals.g"), cls: "good" },
    { lbl: t("meals.calcium"), val: Math.round(c.calcium || 0), max: Math.max(1, Math.round(tg.calcium || 1000)), unit: t("meals.mg"), cls: "" },
    { lbl: t("meals.fiber"), val: Number((c.fiber || 0).toFixed(1)), max: Math.max(1, Math.round(tg.fiber || 28)), unit: t("meals.g"), cls: "good" },
  ];
  return rows.map((r) => {
    const pct = Math.min(100, Math.round((r.val / r.max) * 100));
    return `<div class="progress-row">
      <div class="row-between"><strong>${escapeHtml(r.lbl)}</strong><span class="meta-txt">${r.val} / ${r.max} ${escapeHtml(r.unit)}</span></div>
      <div class="progress-track"><div class="progress-fill ${r.cls}" style="width:${pct}%"></div></div>
    </div>`;
  }).join("");
}

function buildSleepStagesHtml(sl) {
  const deep = Number(sl.deep_min) || 0, rem = Number(sl.rem_min) || 0, core = Number(sl.core_min) || 0, awake = Number(sl.awake_min) || 0;
  const tot = Math.max(1, deep + rem + core + awake);
  return `
    <div class="stages-bar" role="img" aria-label="${escapeHtml(t("health.sleep_stages"))}">
      <div class="stage-seg stage-deep" style="width:${(deep / tot) * 100}%"></div>
      <div class="stage-seg stage-rem" style="width:${(rem / tot) * 100}%"></div>
      <div class="stage-seg stage-core" style="width:${(core / tot) * 100}%"></div>
      <div class="stage-seg stage-awake" style="width:${(awake / tot) * 100}%"></div>
    </div>
    <div class="stages-legend">
      <span><i class="legend-dot stage-deep"></i>${escapeHtml(t("health.sleep_deep"))}: ${deep}m</span>
      <span><i class="legend-dot stage-rem"></i>${escapeHtml(t("health.sleep_rem"))}: ${rem}m</span>
      <span><i class="legend-dot stage-core"></i>${escapeHtml(t("health.sleep_core"))}: ${core}m</span>
      <span><i class="legend-dot stage-awake"></i>${escapeHtml(t("health.sleep_awake"))}: ${awake}m</span>
    </div>`;
}

function buildTimelineHtml(items, isHi) {
  if (!items || !items.length) return `<p class="muted-txt">${escapeHtml(t("health.no_timeline"))}</p>`;
  return items.map((it) => {
    const ic = it.kind === "meal" ? "utensils" : (it.kind === "workout" ? "footprints" : "activity");
    return `<div class="list-row">
      <div class="row-gap" style="flex:1;min-width:0;">
        <span class="task-icon" style="width:36px;height:36px;">${window.iconSvg(ic, 18)}</span>
        <div style="min-width:0;">
          <strong>${escapeHtml(isHi ? it.title_hi : it.title_en)}</strong>
          <div class="meta-txt">${escapeHtml(isHi ? it.meta_hi : it.meta_en)}</div>
        </div>
      </div>
      <span class="meta-txt" style="flex-shrink:0;">${escapeHtml(it.time || "")}</span>
    </div>`;
  }).join("");
}

function buildVitalsHistoryHtml(hist) {
  if (!hist || !hist.length) return `<p class="muted-txt">${escapeHtml(t("health.no_history"))}</p>`;
  return hist.map((v) => {
    const bp = v.bp_systolic != null ? `${v.bp_systolic}/${v.bp_diastolic || "—"} mmHg` : "—";
    const fbs = v.blood_sugar_fasting != null ? `${v.blood_sugar_fasting} mg/dL` : "—";
    const pp = v.blood_sugar_pp != null ? ` / PP ${v.blood_sugar_pp}` : "";
    const extra = [v.resting_hr != null ? `HR ${v.resting_hr}` : "", v.spo2 != null ? `SpO2 ${v.spo2}%` : ""].filter(Boolean).join(" · ");
    return `<div class="list-row">
      <div style="min-width:0;flex:1;">
        <strong>${escapeHtml(window.AM_I18N.formatDateIN(v.date))} · BP ${escapeHtml(bp)}</strong>
        <div class="meta-txt">${escapeHtml(t("vitals.fbs"))}: ${escapeHtml(fbs)}${escapeHtml(pp)}${extra ? ` · ${escapeHtml(extra)}` : ""}</div>
      </div>
      <span class="badge badge-neutral">${escapeHtml(sourceLabel(v.data_source))}</span>
    </div>`;
  }).join("");
}

function buildAdvancedCardsHtml(prefix) {
  const isHi = window.AM_I18N.getLang() === "hi";
  const sys = dash.systems || {};
  const eb = sys.energy_bank || {}, st = sys.stress || {}, vit = sys.vitality || {};
  const sl = sys.sleep || {}, ns = sys.nutrition_score || {};
  const hist = dash.history_7d || [];
  const corrs = (dash.journal && dash.journal.correlations) || [];
  return `
    <div class="card stack-sm">
      <div class="row-between wrap">
        <div>
          <h3 class="card-title">${escapeHtml(t("health.energy_bank"))}</h3>
          <p class="meta-txt">${escapeHtml(t("health.energy_bank_sub"))}</p>
        </div>
        <span class="badge badge-neem">${Math.round(eb.score || 0)}%</span>
      </div>
      <div class="chart-box">${buildAreaSvg(eb.curve || [], "var(--neem)", `${prefix}-eb`, 100)}</div>
    </div>

    <div class="card stack-sm">
      <div class="row-between wrap">
        <div>
          <h3 class="card-title">${escapeHtml(t("health.stress_monitor"))}</h3>
          <p class="meta-txt">${escapeHtml(t("health.stress_monitor_sub"))}${st.source === "health_connect" ? ` · ${escapeHtml(t("health.stress_src_hc"))}` : (st.source === "apple_health" ? ` · ${escapeHtml(t("health.stress_src_hk"))}` : (st.source === "estimated" ? ` · ${escapeHtml(t("health.stress_src_est"))}` : ""))}</p>
        </div>
        <span class="badge ${st.zone === 'elevated' ? 'badge-urgent' : (st.zone === 'moderate' ? 'badge-watch' : 'badge-good')}">${escapeHtml(String(st.stress_3 != null ? st.stress_3 : "0.0"))} / 3.0</span>
      </div>
      ${(dash.wearable_summary && dash.wearable_summary.connected_apps && dash.wearable_summary.connected_apps.length) ? `<p class="meta-txt">${escapeHtml(t("health.apps_connected", { apps: dash.wearable_summary.connected_apps.join(", ") }))}</p>` : ""}
      <div class="chart-box">${buildBarSvg(st.curve || [], st.zone === "elevated" ? "var(--urgent)" : "var(--turmeric)")}</div>
    </div>

    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.recovery_vs_strain"))}</h3>
      <p class="meta-txt">${escapeHtml(t("health.recovery_vs_strain_sub"))}</p>
      <div class="chart-box tall">${buildDualLineSvg(hist)}</div>
    </div>

    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("meals.glucose_curve"))}</h3>
      <div class="chart-box">${buildAreaSvg(ns.glucose_curve || [], "var(--watch)", `${prefix}-gc`, 220)}</div>
    </div>

    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.sleep_stages"))} &amp; ${escapeHtml(t("health.sleep_bank_7d"))}</h3>
      ${buildSleepStagesHtml(sl)}
      <div class="chart-box tall">${buildSleepBankSvg(hist, sl.goal_hours || 7.5)}</div>
    </div>

    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.habit_impact"))}</h3>
      <p class="meta-txt">${escapeHtml(t("health.habit_impact_sub"))}</p>
      <div class="list-group">
        ${corrs.length ? corrs.map((c) => `
          <div class="list-row">
            <span class="row-gap">${window.iconSvg(c.icon || "check-circle", 18)}<strong>${escapeHtml(isHi ? c.name_hi : c.name_en)}</strong></span>
            <span class="badge ${c.delta_recovery >= 0 ? 'badge-good' : 'badge-watch'}">${c.delta_recovery > 0 ? "+" : ""}${c.delta_recovery}%</span>
          </div>`).join("") : `<p class="muted-txt">${escapeHtml(t("health.no_corr"))}</p>`}
      </div>
    </div>

    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.vitality_title"))}</h3>
      <p class="meta-txt">${escapeHtml(t("health.vitality_sub"))}</p>
      <div class="grid-2">
        <div class="vital-tile"><span class="meta-txt">${escapeHtml(t("health.pace_aging"))}</span><strong>${escapeHtml(String(vit.pace_of_aging != null ? vit.pace_of_aging : "1.0"))}x</strong></div>
        <div class="vital-tile"><span class="meta-txt">${escapeHtml(t("health.healthspan_delta"))}</span><strong>${escapeHtml(String(vit.healthspan_years_delta != null ? vit.healthspan_years_delta : "0"))} yr</strong></div>
      </div>
    </div>

    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.timeline_today"))}</h3>
      <div class="list-group">${buildTimelineHtml(dash.timeline || [], isHi)}</div>
    </div>`;
}

// ---------- Parent Shell Rendering ----------
function renderParentTodayAdv() {
  const slot = document.getElementById("p-today-adv-slot");
  if (!slot) return;
  if (!showAdvOnHome || !dash) { slot.style.display = "none"; slot.innerHTML = ""; return; }
  const eb = (dash.systems && dash.systems.energy_bank) || {};
  const rec = (dash.systems && dash.systems.recovery) || {};
  const st = (dash.systems && dash.systems.strain) || {};
  slot.style.display = "flex";
  slot.innerHTML = `
    <div class="card stack-sm">
      <div class="row-between wrap">
        <strong>${window.iconSvg("sparkles", 18)} ${escapeHtml(t("today.adv_preview"))}</strong>
        <button class="btn-link" onclick="openHealthSub('advanced')" type="button">${escapeHtml(t("today.open_insights"))}</button>
      </div>
      <div class="triad-grid">
        <div class="triad-tile"><strong>${Math.round(eb.score || 0)}%</strong><span>${escapeHtml(t("health.energy_bank"))}</span></div>
        <div class="triad-tile"><strong>${Math.round(rec.score || 0)}%</strong><span>Recovery</span></div>
        <div class="triad-tile"><strong>${escapeHtml(String(st.strain_21 || 0))}</strong><span>Strain</span></div>
      </div>
    </div>`;
}

function renderHabitsGrid(targetId) {
  const el = document.getElementById(targetId);
  if (!el || !dash || !dash.journal) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  el.innerHTML = (dash.journal.habit_catalog || []).map((h) => {
    const on = Boolean(journalHabits[h.id]);
    const cls = on ? (h.good ? "good-on" : "bad-on") : "";
    return `<button type="button" class="habit-btn ${cls}" onclick="toggleLocalHabit('${escapeHtml(h.id)}')">
      <span class="row-gap">${window.iconSvg(h.icon || "check-circle", 18)}<span>${escapeHtml(isHi ? h.name_hi : h.name_en)}</span></span>
      <span>${on ? window.iconSvg("check", 18) : ""}</span>
    </button>`;
  }).join("");
}

function renderParentShell() {
  const isHi = window.AM_I18N.getLang() === "hi";
  if (window.AM_NATIVE_HEALTH) window.AM_NATIVE_HEALTH.updateWearableButtonsUI(isHi);
  const ws = dash.wearable_summary;
  if (ws && ws.connected) {
    const appsTxt = (ws.connected_apps && ws.connected_apps.length) ? ` (${ws.connected_apps.join(", ")})` : "";
    const stepTxt = ws.steps_today ? ` · ${t("health.steps_today", { n: ws.steps_today.toLocaleString("en-IN") })}` : "";
    const syncTxt = ws.last_sync_at ? ` · ${window.AM_I18N.formatDateTimeIN(ws.last_sync_at)}` : "";
    setText("p-wearable-status", `${t("health.synced_from", { src: ws.device_name || ws.platform || "Health Connect" })}${appsTxt}${stepTxt}${syncTxt}`);
  }
  const p = dash.profile;
  const mp = dash.assigned_meal_plan;
  const fp = dash.assigned_fitness_plan;
  const ns = (dash.systems && dash.systems.nutrition_score) || {};
  const sl = (dash.systems && dash.systems.sleep) || {};
  const medsDone = Boolean(dash.journal && dash.journal.habits && dash.journal.habits.medicines_on_time);
  const mealsDone = mp ? mp.completed_count > 0 : (dash.meals && dash.meals.length > 0);
  const exDone = fp ? fp.completed_count > 0 : (dash.workouts && dash.workouts.length > 0);
  const checkinDone = Boolean(dash.journal && dash.journal.mood != null && dash.has_metrics_today);

  const doneCount = [medsDone, mealsDone, exDone, checkinDone].filter(Boolean).length;
  const totalCount = 4;

  // Greeting & date
  setText("p-greeting", t("greeting", { name: p.name }));
  try {
    setText("p-today-date", new Intl.DateTimeFormat(isHi ? "hi-IN" : "en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: "Asia/Kolkata" }).format(new Date()));
  } catch (_) {
    setText("p-today-date", dash.today);
  }

  // Day Ring
  const r = 82, circ = 2 * Math.PI * r;
  const pct = doneCount / totalCount;
  document.getElementById("p-day-ring").innerHTML = `
    <svg viewBox="0 0 200 200" aria-hidden="true">
      <circle class="day-ring-track" cx="100" cy="100" r="${r}" />
      <circle class="day-ring-arc" cx="100" cy="100" r="${r}" stroke-dasharray="${circ}" stroke-dashoffset="${circ * (1 - pct)}" style="stroke:${doneCount === totalCount ? 'var(--turmeric)' : 'var(--neem)'};" />
    </svg>
    <div class="day-ring-center">
      <div class="day-ring-num">${doneCount} / ${totalCount}</div>
      <div class="day-ring-sub">${escapeHtml(t("ring.progress", { n: doneCount, total: totalCount }))}</div>
    </div>`;

  // Plain explainable status (never a percentage)
  const hasUrgent = (dash.urgent_alerts || []).length > 0;
  const statusKind = hasUrgent ? "urgent" : (dash.has_metrics_today && dash.systems.recovery.zone === "yellow" ? "watch" : "good");
  const statusTxt = hasUrgent ? t("status.urgent") : (statusKind === "watch" ? t("status.watch") : t("status.good"));
  const badgeHtml = statusBadgeHtml(statusKind, statusTxt);
  document.getElementById("p-status-badge").innerHTML = badgeHtml;
  const hBadge = document.getElementById("p-health-status-badge");
  if (hBadge) hBadge.innerHTML = badgeHtml;
  const ringMsg = doneCount === 0 ? t("ring.msg.0") : (doneCount === totalCount ? t("ring.msg.done") : t("ring.msg.partial", { left: totalCount - doneCount }));
  setText("p-ring-message", ringMsg);

  // Urgent alert banner on Today
  document.getElementById("p-urgent-banner-slot").innerHTML = (dash.urgent_alerts || []).map((u) => `
    <div class="urgent-box stack-sm" role="alert">
      <strong>${window.iconSvg("shield-alert", 18)} ${escapeHtml(t("status.urgent"))}</strong>
      <p>${escapeHtml(isHi ? u.message_hi : u.message_en)}</p>
      <a class="btn btn-emergency btn-full" href="tel:112">${window.iconSvg("phone", 20)} ${escapeHtml(t("help.call_112"))}</a>
    </div>`).join("");

  // 4 Simple Task Rows
  const mealMeta = mp ? `${mp.completed_count}/${mp.total_count} ${t("task.done")}` : (dash.meals.length ? `${dash.meals.length} ${t("task.done")}` : t("task.todo"));
  const exMeta = fp ? `${fp.completed_count}/${fp.total_count} ${t("task.done")}` : (dash.workouts.length ? `${dash.workouts.length} ${t("task.done")}` : t("task.todo"));
  const rows = [
    { icon: "pill", title: t("task.medicines"), meta: medsDone ? t("action.taken_done") : t("action.taken"), done: medsDone, action: "toggleMedicine()" },
    { icon: "utensils", title: t("task.meals"), meta: mealMeta, done: mealsDone, action: "switchParentTab('meals')" },
    { icon: "footprints", title: t("task.exercise"), meta: exMeta, done: exDone, action: "switchParentTab('move')" },
    { icon: "smile", title: t("task.checkin"), meta: checkinDone ? t("task.done") : t("task.todo"), done: checkinDone, action: "openHealthSub('checkin')" },
  ];
  document.getElementById("p-task-rows").innerHTML = rows.map((row) => `
    <button class="task-row ${row.done ? 'done' : ''}" type="button" onclick="${row.action}">
      <span class="task-icon">${window.iconSvg(row.done ? "check" : row.icon, 24)}</span>
      <span class="task-body">
        <span class="task-title">${escapeHtml(row.title)}</span>
        <span class="task-meta">${escapeHtml(row.meta)}</span>
      </span>
      <span aria-hidden="true">${window.iconSvg("chevron-right", 22)}</span>
    </button>`).join("");

  setText("p-water-label", t("today.water_label", { n: ns.water_glasses || 0, goal: ns.water_goal || 8 }));
  renderParentTodayAdv();

  const famName = (mp && mp.assigned_by_name) || (fp && fp.assigned_by_name) || familyOverview.family_name || "family";
  setText("p-call-family-lbl", t("action.call", { name: famName }));
  document.getElementById("p-call-family-btn").setAttribute("href", "tel:");

  // ---------- Meals tab (full parity) ----------
  setText("p-meals-plan-name", mp ? (isHi ? mp.plan_name_hi : mp.plan_name_en) : t("meals.assigned_plan"));
  setText("p-meals-plan-note", mp ? (isHi ? (mp.caregiver_note_hi || "") : (mp.caregiver_note_en || "")) : "");
  setText("p-meals-progress-badge", mp ? t("meals.plan_progress", { done: mp.completed_count, total: mp.total_count }) : `${dash.meals.length}`);

  document.getElementById("p-meals-plan-list").innerHTML = mp ? Object.values(mp.slots).map((s) => `
    <div class="list-row">
      <img class="slot-thumb" src="${escapeHtml(s.image || '/sample_foods/thali.jpg')}" alt="">
      <div style="flex:1;min-width:0;">
        <strong>${escapeHtml(isHi ? s.name_hi : s.name_en)}</strong>
        <div class="meta-txt">${escapeHtml(slotLabelText(s.slot_key))} · ${escapeHtml(s.time || "")} · ${escapeHtml(String(s.cal || ""))} ${escapeHtml(t("meals.cal"))}</div>
      </div>
      ${s.completed ? statusBadgeHtml("good", t("task.done")) : `<button class="btn btn-primary" onclick="completePlanMeal('${escapeHtml(s.slot_key)}')" type="button">${escapeHtml(t("meals.i_ate_this"))}</button>`}
    </div>`).join("") : `<p class="muted-txt">${escapeHtml(t("meals.none_logged"))}</p>`;

  const topRec = (dash.recommendations || [])[0];
  document.getElementById("p-next-meal-suggestion").innerHTML = topRec ? `
    <div class="card stack-sm" style="border-color:var(--neem);">
      <div class="row-between wrap">
        <span class="badge badge-neem">${window.iconSvg("utensils", 15)} ${escapeHtml(t("meals.what_to_eat_next"))}</span>
        <button class="btn btn-secondary" onclick="speakRecommendations()" type="button">${window.iconSvg("volume", 18)} ${escapeHtml(t("action.listen"))}</button>
      </div>
      <strong class="card-title">${escapeHtml(isHi ? topRec.title_hi : topRec.title_en)}</strong>
      <p class="muted-txt">${escapeHtml(isHi ? topRec.portion_hi : topRec.portion_en)} · ${escapeHtml(isHi ? topRec.why_for_you_hi : topRec.why_for_you_en)}</p>
      <button class="btn btn-soft" onclick="logRecMeal('${encodeURIComponent(JSON.stringify(topRec))}')" type="button">${window.iconSvg("check", 18)} ${escapeHtml(t("action.add_diary"))}</button>
    </div>` : "";

  document.getElementById("p-presets-grid").innerHTML = presets.map((pr) => `
    <button class="preset-card" type="button" onclick="analyzeFood({food_id:'${escapeHtml(pr.id)}'})">
      <img src="${escapeHtml(pr.image)}" alt="${escapeHtml(isHi ? pr.name_hi : pr.name_en)}" loading="lazy">
      <div class="preset-card-body"><strong>${escapeHtml(isHi ? pr.name_hi : pr.name_en)}</strong></div>
    </button>`).join("");

  document.getElementById("p-packaged-wrap").innerHTML = packagedFoods.map((pf) => `
    <button class="btn btn-secondary btn-full" style="justify-content:space-between;" type="button" onclick="analyzeFood({barcode:'${escapeHtml(pf.barcode)}'})">
      <span>${escapeHtml(isHi ? pf.name_hi : pf.name_en)}</span>
      <span class="meta-txt">${escapeHtml(pf.brand)} · ${escapeHtml(String(pf.cal || ""))} ${escapeHtml(t("meals.cal"))}</span>
    </button>`).join("");

  document.getElementById("p-nutrients-bars").innerHTML = buildNutrientsBarsHtml(dash.consumed, dash.targets);

  document.getElementById("p-meals-logged-list").innerHTML = dash.meals.length ? dash.meals.map((m) => `
    <div class="list-row">
      <div><strong>${escapeHtml(isHi ? m.dish_name_hi : m.dish_name_en)}</strong><div class="meta-txt">${Math.round(m.calories)} ${escapeHtml(t("meals.cal"))} · ${escapeHtml(sourceLabel(m.data_source))}</div></div>
      <button class="btn btn-secondary" onclick="deleteMeal(${m.id})" type="button">${escapeHtml(t("action.remove"))}</button>
    </div>`).join("") : `<p class="muted-txt">${escapeHtml(t("meals.none_logged"))}</p>`;

  // ---------- Move tab (full routine + ALL exercises) ----------
  setText("p-move-plan-name", fp ? (isHi ? fp.plan_name_hi : fp.plan_name_en) : t("move.subtitle"));
  setText("p-move-plan-note", fp ? (isHi ? (fp.caregiver_note_hi || "") : (fp.caregiver_note_en || "")) : "");
  setText("p-move-progress-badge", fp ? t("move.plan_progress", { done: fp.completed_count, total: fp.total_count }) : `${(dash.workouts || []).length}`);

  const planExMap = {};
  ((fp && fp.exercises) || []).forEach((e) => { planExMap[e.id] = e; });
  const doneIds = new Set((dash.workouts || []).map((w) => w.exercise_id));
  // Show ONLY the caregiver-assigned plan in exact order (preserving sets/reps overrides).
  // Fall back to top 6 recommended exercises only when no plan is assigned.
  const allEx = (fp && Array.isArray(fp.exercises) && fp.exercises.length > 0)
    ? fp.exercises
    : (dash.exercises || []).slice(0, 6);
  document.getElementById("p-exercise-list").innerHTML = allEx.map((ex) => {
    const inPlan = Boolean(planExMap[ex.id]);
    const isDone = doneIds.has(ex.id) || (planExMap[ex.id] && planExMap[ex.id].completed);
    return `
      <article class="ex-card">
        <img src="${escapeHtml(ex.image_file)}" alt="${escapeHtml(isHi ? ex.name_hi : ex.name_en)}">
        <div class="ex-card-body">
          <div class="row-between wrap">
            <h2 class="card-title">${escapeHtml(isHi ? ex.name_hi : ex.name_en)}</h2>
            <div class="ex-meta-row">
              ${ex.is_custom ? `<span class="badge badge-neutral">${escapeHtml(t("care.ex_custom_badge"))}</span>` : ""}
              ${inPlan ? `<span class="badge badge-neem">${escapeHtml(t("move.in_plan"))}</span>` : `<span class="badge badge-neutral">${escapeHtml(t("move.wellness"))}</span>`}
              <span class="badge ${ex.workout_type === 'cardio' ? 'badge-watch' : 'badge-good'}">${escapeHtml(ex.workout_type === "cardio" ? t("move.intensity_moderate") : t("move.intensity_gentle"))}</span>
              ${isDone ? statusBadgeHtml("good", t("task.done")) : ""}
            </div>
          </div>
          <p class="muted-txt">${escapeHtml(isHi ? ex.duration_hi : ex.duration_en)}${(ex.recommended_time_en || ex.recommended_time_hi) ? ` · ${escapeHtml(t("care.ex_best_time_prefix"))}: ${escapeHtml(isHi ? (ex.recommended_time_hi || ex.recommended_time_en) : (ex.recommended_time_en || ex.recommended_time_hi))}` : ""}</p>
          ${(ex.target_muscles_en || ex.target_muscles_hi) ? `<span class="ex-muscles-pill">${window.iconSvg("activity", 14)} ${escapeHtml(isHi ? (ex.target_muscles_hi || ex.target_muscles_en) : (ex.target_muscles_en || ex.target_muscles_hi))}</span>` : ""}
          <ol class="ex-steps">${((isHi ? ex.steps_hi : ex.steps_en) || []).map((s) => `<li>${escapeHtml(s)}</li>`).join("")}</ol>
          <div class="watch-box"><strong>${escapeHtml(t("move.precaution"))}:</strong> ${escapeHtml((isHi ? ex.precautions_hi : ex.precautions_en) || "")}</div>
          <div class="row-gap wrap">
            <button class="btn btn-primary btn-lg" style="flex:1;" onclick="openTimer('${escapeHtml(ex.id)}')" type="button">${window.iconSvg("play", 20)} ${escapeHtml(t("action.start"))}</button>
            <button class="btn btn-soft btn-lg" onclick="logWorkout('${escapeHtml(ex.id)}')" type="button">${window.iconSvg("check", 20)} ${escapeHtml(t("action.complete"))}</button>
            <button class="btn btn-secondary" onclick="speakExercise('${escapeHtml(ex.id)}')" type="button" aria-label="${escapeHtml(t("action.listen"))}">${window.iconSvg("volume", 20)}</button>
          </div>
        </div>
      </article>`;
  }).join("");

  // ---------- Health sub-screens ----------
  const vHist = (dash.vitals && dash.vitals.history) || [];
  document.getElementById("p-vitals-history-list").innerHTML = buildVitalsHistoryHtml(vHist);

  document.getElementById("p-sleep-content").innerHTML = `
    <div class="card stack-sm">
      <div class="row-between wrap">
        <h2 class="page-title">${escapeHtml(t("health.row_sleep"))}</h2>
        <span class="badge badge-neem">${escapeHtml(String(sl.hours || 0))}h / ${escapeHtml(String(sl.goal_hours || 7.5))}h</span>
      </div>
      <div class="triad-grid">
        <div class="triad-tile"><strong>${escapeHtml(String(sl.sleep_need_hours || sl.goal_hours || 7.5))}h</strong><span>${escapeHtml(t("health.sleep_need"))}</span></div>
        <div class="triad-tile"><strong>${Math.round(sl.sleep_efficiency || 0)}%</strong><span>${escapeHtml(t("health.sleep_eff"))}</span></div>
        <div class="triad-tile"><strong>${Math.round(sl.sleep_consistency || 0)}%</strong><span>${escapeHtml(t("health.sleep_cons"))}</span></div>
      </div>
      <h3 class="section-title" style="margin-top:0.4rem;">${escapeHtml(t("health.sleep_planner"))}</h3>
      <div class="triad-grid">
        <div class="triad-tile"><strong>${escapeHtml(sl.peak_bedtime || "—")}</strong><span>${escapeHtml(t("health.bed_peak"))}</span></div>
        <div class="triad-tile"><strong>${escapeHtml(sl.perform_bedtime || "—")}</strong><span>${escapeHtml(t("health.bed_perform"))}</span></div>
        <div class="triad-tile"><strong>${escapeHtml(sl.get_by_bedtime || "—")}</strong><span>${escapeHtml(t("health.bed_getby"))}</span></div>
      </div>
      <h3 class="section-title" style="margin-top:0.4rem;">${escapeHtml(t("health.sleep_stages"))}</h3>
      ${buildSleepStagesHtml(sl)}
    </div>
    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.sleep_bank_7d"))}</h3>
      <div class="chart-box tall">${buildSleepBankSvg(dash.history_7d || [], sl.goal_hours || 7.5)}</div>
    </div>
    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.timeline_today"))}</h3>
      <div class="list-group">${buildTimelineHtml(dash.timeline || [], isHi)}</div>
    </div>`;

  // Check-in sub-screen
  document.getElementById("hc-sleep").value = sl.hours || 7;
  const napVal = Number(sl.nap_minutes || 0);
  document.getElementById("hc-nap").value = napVal;
  setText("hc-nap-val", `${napVal}m`);
  setText("hc-water-val", ns.water_glasses || 0);
  renderCheckinChips();
  renderHabitsGrid("hc-habits-grid");

  // Journal sub-screen
  const jNotesEl = document.getElementById("journal-notes-input");
  if (jNotesEl && document.activeElement !== jNotesEl) jNotesEl.value = (dash.journal && dash.journal.notes) || "";
  renderHabitsGrid("hj-habits-grid");
  const rNotes = (dash.journal && dash.journal.recent_notes) || [];
  document.getElementById("hj-recent-notes").innerHTML = rNotes.length
    ? rNotes.map((rn) => `
      <div class="list-row" style="align-items:flex-start;flex-direction:column;gap:0.25rem;">
        <strong>${escapeHtml(window.AM_I18N.formatDateIN(rn.date))} · ${escapeHtml(t("care.mood_label"))} ${rn.mood != null ? rn.mood : "—"}/5 · ${escapeHtml(t("care.pain_label"))} ${rn.joint_pain_level != null ? rn.joint_pain_level : "—"}/5</strong>
        <p class="body-txt">${escapeHtml(rn.notes || "—")}</p>
      </div>`).join("")
    : `<p class="muted-txt">${escapeHtml(t("health.no_notes"))}</p>`;

  // Progress sub-screen
  document.getElementById("p-progress-content").innerHTML = `
    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.recovery_vs_strain"))}</h3>
      <div class="chart-box tall">${buildDualLineSvg(dash.history_7d || [])}</div>
    </div>
    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.sleep_bank_7d"))}</h3>
      <div class="chart-box tall">${buildSleepBankSvg(dash.history_7d || [], sl.goal_hours || 7.5)}</div>
    </div>
    <div class="card stack-sm">
      <h3 class="card-title">${escapeHtml(t("health.vitals_history"))}</h3>
      <div class="list-group">${buildVitalsHistoryHtml(vHist)}</div>
    </div>`;

  // Advanced Insights sub-screen
  document.getElementById("p-advanced-content").innerHTML = buildAdvancedCardsHtml("p-adv");

  // Settings tab profile form (NO Gemini API Key field)
  document.getElementById("prof-name").value = p.name;
  document.getElementById("prof-age").value = p.age;
  document.getElementById("prof-sex").value = p.sex;
  document.getElementById("prof-weight").value = p.weight_kg;
  document.getElementById("prof-height").value = p.height_cm;
  document.getElementById("prof-sleep").value = p.sleep_goal_hours;
  const pAct = document.getElementById("prof-activity");
  if (pAct) pAct.value = p.activity_level || "light";
  const pDiet = document.getElementById("prof-diet");
  if (pDiet) pDiet.value = p.dietary_preference || "vegetarian";
  const pGUnit = document.getElementById("prof-glucose-unit");
  if (pGUnit) pGUnit.value = p.glucose_unit || "mg_dl";
  const pCuis = document.getElementById("prof-cuisine");
  if (pCuis) pCuis.value = p.regional_cuisine || "";
  const pAlg = document.getElementById("prof-allergies");
  if (pAlg) pAlg.value = p.food_allergies || "";
  const pMob = document.getElementById("prof-mobility");
  if (pMob) pMob.value = p.mobility_limits || "";
  const advChk = document.getElementById("pref-show-adv-home");
  if (advChk) advChk.checked = showAdvOnHome;
  const aSet = new Set(p.ailments || []);
  const keys = ["diabetes", "joint_pain", "hypertension", "heart", "cholesterol", "osteoporosis", "thyroid", "acidity"];
  document.getElementById("ailments-chips").innerHTML = keys.map((k) => `
    <label class="chip-toggle ${aSet.has(k) ? 'active' : ''}" for="ail-${k}">
      <input type="checkbox" id="ail-${k}" value="${k}" ${aSet.has(k) ? "checked" : ""} class="sr-only" onchange="this.parentElement.classList.toggle('active', this.checked)">
      <span>${escapeHtml(t(`ailment.${k}`))}</span>
    </label>`).join("");
}

// ---------- Caregiver Shell Rendering (Full Parity) ----------
function renderCaregiverShell() {
  const isHi = window.AM_I18N.getLang() === "hi";
  if (window.AM_NATIVE_HEALTH) window.AM_NATIVE_HEALTH.updateWearableButtonsUI(isHi);
  setText("cg-family-heading", familyOverview.family_name);
  setText("cg-rail-family", familyOverview.family_name);

  const members = familyOverview.members || [];
  const opts = members.map((m) => `<option value="${m.id}" ${m.id === activeMemberId ? "selected" : ""}>${escapeHtml(m.profile.name)}</option>`).join("");
  const ps = document.getElementById("cg-plans-parent-select");
  const ts = document.getElementById("cg-trends-parent-select");
  if (ps) ps.innerHTML = opts;
  if (ts) ts.innerHTML = opts;

  // Family cards
  document.getElementById("cg-parents-grid").innerHTML = members.map((m) => {
    const mp = m.assigned_meal_plan, fp = m.assigned_fitness_plan;
    const hasUrg = (m.care_alerts || []).length > 0;
    const hasWatch = (m.alerts_en || []).length > 0 && !hasUrg;
    const kind = hasUrg ? "urgent" : (hasWatch ? "watch" : "good");
    const sLbl = !m.has_metrics_today && !m.has_vitals ? t("status.no_data") : (hasUrg ? t("status.urgent") : (hasWatch ? t("status.watch") : t("status.good")));
    const medsTxt = mp && m.has_metrics_today ? (m.alerts_en.some((a) => a.toLowerCase().includes("medicine")) ? t("task.todo") : t("task.done")) : "—";
    const mealsTxt = mp ? `${mp.completed_count}/${mp.total_count}` : "—";
    const exTxt = fp ? `${fp.completed_count}/${fp.total_count}` : "—";
    const r = 22, circ = 2 * Math.PI * r;
    const doneRatio = mp ? mp.completed_count / Math.max(1, mp.total_count) : 0;
    return `
      <div class="card stack-sm">
        <div class="row-between">
          <div class="row-gap">
            <div class="mini-ring" aria-hidden="true">
              <svg viewBox="0 0 56 56"><circle cx="28" cy="28" r="${r}" fill="none" stroke="var(--surface-alt)" stroke-width="6"/><circle cx="28" cy="28" r="${r}" fill="none" stroke="var(--neem)" stroke-width="6" stroke-linecap="round" stroke-dasharray="${circ}" stroke-dashoffset="${circ * (1 - doneRatio)}"/></svg>
              <div class="mini-ring-center">${Math.round(doneRatio * 100)}%</div>
            </div>
            <div>
              <h2 class="card-title">${escapeHtml(m.profile.name)}, ${escapeHtml(m.profile.age)}</h2>
              <span class="meta-txt">${escapeHtml(isHi ? m.profile.relation_hi : m.profile.relation_en)} · <span class="badge badge-neutral">${escapeHtml(sourceLabel(m.is_demo ? "demo_simulated" : "manual"))}</span></span>
            </div>
          </div>
          ${statusBadgeHtml(m.has_metrics_today || m.has_vitals ? kind : "neutral", sLbl)}
        </div>
        <p class="body-txt">${escapeHtml(t("care.summary_line", { meds: medsTxt, meals: mealsTxt, ex: exTxt }))}</p>
        <p class="meta-txt">${escapeHtml(t("care.last_active", { time: window.AM_I18N.formatIST(m.regulator_meta && m.regulator_meta.last_run_at) || "—" }))}</p>
        ${(m.care_alerts || []).map((ua) => `
          <div class="urgent-box stack-sm">
            <strong>${window.iconSvg("shield-alert", 16)} ${escapeHtml(t("care.urgent_alert"))} (${escapeHtml(ua.metric_value)})</strong>
            <div>${escapeHtml(isHi ? ua.message_hi : ua.message_en)}</div>
            <div class="row-gap wrap">
              <button class="btn btn-secondary" onclick="resolveCareAlert(${ua.id}, 'resolve')" type="button">${escapeHtml(t("care.resolve"))}</button>
              <button class="btn btn-secondary" onclick="resolveCareAlert(${ua.id}, 'snooze')" type="button">${escapeHtml(t("care.snooze"))}</button>
            </div>
          </div>`).join("")}
        <div class="row-gap wrap">
          <button class="btn btn-primary" onclick="openParentPlans(${m.id})" type="button">${escapeHtml(t("care.edit_plans"))}</button>
          <button class="btn btn-secondary" onclick="openParentTrends(${m.id})" type="button">${escapeHtml(t("care.view_trends"))}</button>
        </div>
      </div>`;
  }).join("");

  // Plans tab
  const activeCard = members.find((x) => x.id === activeMemberId) || members[0];
  if (activeCard) {
    if (planDraftMemberId !== activeCard.id || !mealDraft || !fitnessDraft) {
      initPlanDraftsFromMember(activeCard);
    }
    const th = activeCard.alert_thresholds || {};
    document.getElementById("th-bp-sys").value = th.bp_sys_urgent || 180;
    document.getElementById("th-bp-dia").value = th.bp_dia_urgent || 120;
    document.getElementById("th-sg-low").value = th.sugar_low_urgent || 70;
    document.getElementById("th-sg-high").value = th.sugar_high_urgent || 300;
    document.getElementById("th-spo2").value = th.spo2_low_urgent || 92;
    document.getElementById("th-clinician-confirm").checked = Boolean(th.clinician_confirmed);
    renderCaregiverPlansProfileBar(activeCard.profile || dash.profile);
  }
  renderPlanTemplates();
  renderMealPlanEditor();
  renderFitnessPlanEditor();
  renderAiSuggestionCard("meal");
  renderAiSuggestionCard("fitness");

  // Trends tab (FULL parity: vitals + history, sleep + 7d bank, mood/pain/habits, meals + nutrients, exercises + target strain, advanced insights)
  setText("cg-trends-source-line", dash.is_demo ? t("care.source_demo") : t("care.source_manual"));
  const hm = dash.systems && dash.systems.health_monitor;
  document.getElementById("cg-trends-vitals").innerHTML = hm && hm.hidden
    ? `<p class="muted-txt">${escapeHtml(t("care.vitals_hidden"))}</p>`
    : (hm && hm.vitals && hm.vitals.length ? hm.vitals.map((hv) => `
      <div class="vital-tile">
        <div class="row-between"><span class="meta-txt">${escapeHtml(isHi ? hv.label_hi : hv.label_en)}</span><span class="badge badge-neutral">${escapeHtml(sourceLabel(hv.source))}</span></div>
        <strong>${escapeHtml(hv.value)}</strong>
        ${statusBadgeHtml(hv.status === "in_range" ? "good" : (hv.status === "watch" ? "watch" : "urgent"), t(hv.status === "in_range" ? "status.in_range" : (hv.status === "watch" ? "status.watch_short" : "status.alert")))}
      </div>`).join("") : `<p class="muted-txt">${escapeHtml(t("care.no_vitals"))}</p>`);

  document.getElementById("cg-trends-vitals-history").innerHTML = hm && hm.hidden
    ? `<p class="muted-txt">${escapeHtml(t("care.vitals_hidden"))}</p>`
    : buildVitalsHistoryHtml((dash.vitals && dash.vitals.history) || []);

  const sl = (dash.systems && dash.systems.sleep) || {};
  document.getElementById("cg-trends-sleep-card").innerHTML = `
    <div class="row-between wrap">
      <h2 class="card-title">${escapeHtml(t("care.sleep_summary"))}</h2>
      <span class="badge badge-neem">${escapeHtml(String(sl.hours || 0))}h / ${escapeHtml(String(sl.goal_hours || 7.5))}h</span>
    </div>
    ${buildSleepStagesHtml(sl)}
    <div class="chart-box tall">${buildSleepBankSvg(dash.history_7d || [], sl.goal_hours || 7.5)}</div>`;

  const j = dash.journal || {};
  const activeHabits = (j.habit_catalog || []).filter((h) => j.habits && j.habits[h.id]);
  document.getElementById("cg-trends-mood-card").innerHTML = j.hidden
    ? `<p class="muted-txt">${escapeHtml(t("care.vitals_hidden"))}</p>`
    : `<h2 class="card-title">${escapeHtml(t("care.mood_habits"))}</h2>
      ${(j.mood != null || j.joint_pain_level != null) ? `
        <div class="triad-grid">
          <div class="triad-tile"><strong>${j.mood != null ? j.mood : "—"}/5</strong><span>${escapeHtml(t("care.mood_label"))}</span></div>
          <div class="triad-tile"><strong>${j.joint_pain_level != null ? j.joint_pain_level : "—"}/5</strong><span>${escapeHtml(t("care.pain_label"))}</span></div>
          <div class="triad-tile"><strong>${Number(sl.nap_minutes || 0)}m</strong><span>${escapeHtml(t("care.nap_short"))}</span></div>
        </div>` : `<p class="muted-txt">${escapeHtml(t("care.no_mood"))}</p>`}
      ${activeHabits.length ? `<div class="chips-wrap">${activeHabits.map((h) => `<span class="badge badge-good">${window.iconSvg(h.icon || "check", 14)} ${escapeHtml(isHi ? h.name_hi : h.name_en)}</span>`).join("")}</div>` : ""}`;

  document.getElementById("cg-trends-nutrients").innerHTML = dash.meals_hidden
    ? `<p class="muted-txt">${escapeHtml(t("care.meals_hidden"))}</p>`
    : buildNutrientsBarsHtml(dash.consumed, dash.targets);

  document.getElementById("cg-trends-meals").innerHTML = dash.meals_hidden
    ? `<p class="muted-txt">${escapeHtml(t("care.meals_hidden"))}</p>`
    : (dash.meals && dash.meals.length ? dash.meals.map((m) => `
      <div class="list-row">
        <div><strong>${escapeHtml(isHi ? m.dish_name_hi : m.dish_name_en)}</strong><div class="meta-txt">${Math.round(m.calories)} ${escapeHtml(t("meals.cal"))} · ${escapeHtml(sourceLabel(m.data_source))}</div></div>
      </div>`).join("") : `<p class="muted-txt">${escapeHtml(t("meals.none_logged"))}</p>`);

  const fp = dash.assigned_fitness_plan;
  const stSys = (dash.systems && dash.systems.strain) || {};
  const wList = dash.workouts || [];
  document.getElementById("cg-trends-exercise-card").innerHTML = `
    <div class="row-between wrap">
      <h2 class="card-title">${escapeHtml(t("care.exercise_history"))}</h2>
      <span class="badge badge-neem">${fp ? `${fp.completed_count}/${fp.total_count} ${escapeHtml(t("task.done"))}` : `${wList.length}`}</span>
    </div>
    <p class="meta-txt">${escapeHtml(t("care.target_strain_line", { min: stSys.target_min_21 != null ? stSys.target_min_21 : "—", max: stSys.target_max_21 != null ? stSys.target_max_21 : "—", cur: stSys.strain_21 != null ? stSys.strain_21 : "—" }))}${stSys.steps ? ` · ${escapeHtml(t("health.steps_today", { n: Number(stSys.steps).toLocaleString("en-IN") }))}` : ""}${stSys.active_kcal ? ` · ${Math.round(stSys.active_kcal)} kcal` : ""}</p>
    <div class="list-group">
      ${wList.length ? wList.map((w) => `
        <div class="list-row">
          <div><strong>${escapeHtml(isHi ? w.name_hi : w.name_en)}</strong><div class="meta-txt">${escapeHtml(String(w.duration_minutes || ""))} min · +${escapeHtml(String(w.strain_added || 0))} strain${(w.category_en && String(w.exercise_id || "").startsWith("watch_")) ? ` · ${escapeHtml(isHi ? (w.category_hi || w.category_en) : w.category_en)}` : ""}</div></div>
          <span class="badge badge-good">${window.iconSvg("check", 14)} ${escapeHtml(t("task.done"))}</span>
        </div>`).join("") : `<p class="muted-txt">${escapeHtml(t("care.no_exercises"))}</p>`}
    </div>`;

  document.getElementById("cg-trends-advanced").innerHTML = `
    <h2 class="card-title">${escapeHtml(t("care.advanced_section"))}</h2>
    ${buildAdvancedCardsHtml("cg-adv")}`;

  // Alerts tab
  const allUrgent = [];
  members.forEach((m) => (m.care_alerts || []).forEach((ua) => allUrgent.push({ member: m.profile.name, ...ua })));
  document.getElementById("cg-alerts-list").innerHTML = allUrgent.length ? allUrgent.map((ua) => `
    <div class="urgent-box stack-sm">
      <div class="row-between wrap"><strong>${window.iconSvg("shield-alert", 18)} ${escapeHtml(ua.member)} — ${escapeHtml(ua.metric_value)}</strong><span class="meta-txt">${escapeHtml(window.AM_I18N.formatDateTimeIN(ua.created_at))}</span></div>
      <p>${escapeHtml(isHi ? ua.message_hi : ua.message_en)}</p>
      <div class="row-gap wrap">
        <button class="btn btn-secondary" onclick="resolveCareAlert(${ua.id}, 'resolve')" type="button">${escapeHtml(t("care.resolve"))}</button>
        <button class="btn btn-secondary" onclick="resolveCareAlert(${ua.id}, 'snooze')" type="button">${escapeHtml(t("care.snooze"))}</button>
      </div>
    </div>`).join("") : `<div class="card"><p class="body-txt">${window.iconSvg("check-circle", 18)} ${escapeHtml(t("care.no_alerts"))}</p></div>`;
}

async function onCaregiverParentChange(midStr) { activeMemberId = parseInt(midStr, 10); await refreshAll(); }
async function openParentPlans(mid) { activeMemberId = mid; await refreshAll(); switchCaregiverTab("plans"); }
async function openParentTrends(mid) { activeMemberId = mid; await refreshAll(); switchCaregiverTab("trends"); }

function setPlanSubTab(tab, btn) {
  document.querySelectorAll("#cg-plan-subtabs .seg-btn").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  document.getElementById("plan-meal-panel").style.display = tab === "meal" ? "flex" : "none";
  document.getElementById("plan-fitness-panel").style.display = tab === "fitness" ? "flex" : "none";
  document.getElementById("plan-thresholds-panel").style.display = tab === "thresholds" ? "flex" : "none";
}

function initPlanDraftsFromMember(memberCard) {
  planDraftMemberId = memberCard.id;
  aiSuggestions = { meal: null, fitness: null };
  const amp = memberCard.assigned_meal_plan;
  const mealTpl = (amp && templates.meal_plans.find((p) => p.id === amp.plan_id)) || templates.meal_plans[0];
  if (amp && amp.slots && Object.keys(amp.slots).length) {
    selectedMealPlanId = amp.plan_id || (mealTpl && mealTpl.id) || "custom";
    mealDraft = {
      plan_id: selectedMealPlanId,
      plan_name_en: amp.plan_name_en || (mealTpl && mealTpl.name_en) || "Custom Meal Plan",
      plan_name_hi: amp.plan_name_hi || (mealTpl && mealTpl.name_hi) || "कस्टम आहार योजना",
      slots: JSON.parse(JSON.stringify(amp.slots)),
    };
    const mn = document.getElementById("meal-caregiver-note");
    if (mn) mn.value = amp.caregiver_note_en || amp.caregiver_note_hi || "";
  } else if (mealTpl) {
    selectedMealPlanId = mealTpl.id;
    mealDraft = {
      plan_id: mealTpl.id,
      plan_name_en: mealTpl.name_en,
      plan_name_hi: mealTpl.name_hi,
      slots: JSON.parse(JSON.stringify(mealTpl.slots)),
    };
  }
  const afp = memberCard.assigned_fitness_plan;
  const fitTpl = (afp && templates.fitness_plans.find((p) => p.id === afp.plan_id)) || templates.fitness_plans[0];
  if (afp && Array.isArray(afp.exercise_ids)) {
    selectedFitnessPlanId = afp.plan_id || (fitTpl && fitTpl.id) || "custom";
    fitnessDraft = {
      plan_id: selectedFitnessPlanId,
      plan_name_en: afp.plan_name_en || (fitTpl && fitTpl.name_en) || "Custom Exercise Routine",
      plan_name_hi: afp.plan_name_hi || (fitTpl && fitTpl.name_hi) || "कस्टम व्यायाम दिनचर्या",
      exercise_ids: [...afp.exercise_ids],
      custom_exercises: JSON.parse(JSON.stringify(afp.custom_exercises || [])),
    };
    const fn = document.getElementById("fitness-caregiver-note");
    if (fn) fn.value = afp.caregiver_note_en || afp.caregiver_note_hi || "";
  } else if (fitTpl) {
    selectedFitnessPlanId = fitTpl.id;
    fitnessDraft = {
      plan_id: fitTpl.id,
      plan_name_en: fitTpl.name_en,
      plan_name_hi: fitTpl.name_hi,
      exercise_ids: [...fitTpl.exercise_ids],
      custom_exercises: [],
    };
  }
}

function selectMealTemplate(tplId) {
  const tpl = templates.meal_plans.find((p) => p.id === tplId);
  if (!tpl) return;
  selectedMealPlanId = tpl.id;
  mealDraft = {
    plan_id: tpl.id,
    plan_name_en: tpl.name_en,
    plan_name_hi: tpl.name_hi,
    slots: JSON.parse(JSON.stringify(tpl.slots)),
  };
  renderPlanTemplates();
  renderMealPlanEditor();
}

function selectFitnessTemplate(tplId) {
  const tpl = templates.fitness_plans.find((p) => p.id === tplId);
  if (!tpl) return;
  selectedFitnessPlanId = tpl.id;
  fitnessDraft = {
    plan_id: tpl.id,
    plan_name_en: tpl.name_en,
    plan_name_hi: tpl.name_hi,
    exercise_ids: [...tpl.exercise_ids],
    custom_exercises: [],
  };
  renderPlanTemplates();
  renderFitnessPlanEditor();
}

function renderPlanTemplates() {
  const isHi = window.AM_I18N.getLang() === "hi";
  document.getElementById("meal-plan-templates-list").innerHTML = templates.meal_plans.map((p) => `
    <button type="button" class="tpl-card ${p.id === selectedMealPlanId ? 'selected' : ''}" onclick="selectMealTemplate('${escapeHtml(p.id)}')">
      <strong>${escapeHtml(isHi ? p.name_hi : p.name_en)}</strong>
      <span>${escapeHtml(isHi ? p.focus_hi : p.focus_en)}</span>
      <span>${escapeHtml(isHi ? p.author_hi : p.author_en)} · ${escapeHtml(t("care.reviewed", { date: window.AM_I18N.formatDateIN(p.last_reviewed) }))} · ${escapeHtml(isHi ? p.who_for_hi : p.who_for_en)}</span>
    </button>`).join("");
  document.getElementById("fitness-plan-templates-list").innerHTML = templates.fitness_plans.map((p) => `
    <button type="button" class="tpl-card ${p.id === selectedFitnessPlanId ? 'selected' : ''}" onclick="selectFitnessTemplate('${escapeHtml(p.id)}')">
      <strong>${escapeHtml(isHi ? p.name_hi : p.name_en)}</strong>
      <span>${escapeHtml(isHi ? p.focus_hi : p.focus_en)}</span>
      <span>${escapeHtml(isHi ? p.author_hi : p.author_en)} · ${escapeHtml(t("care.reviewed", { date: window.AM_I18N.formatDateIN(p.last_reviewed) }))} · ${escapeHtml(isHi ? p.who_for_hi : p.who_for_en)}</span>
    </button>`).join("");
}

function markMealDraftCustom() {
  if (!mealDraft) return;
  if (mealDraft.plan_id !== "ai_suggested") {
    mealDraft.plan_id = "custom";
    selectedMealPlanId = "custom";
    renderPlanTemplates();
  }
}
function onMealDraftNameChange(val) {
  if (!mealDraft) return;
  if (window.AM_I18N.getLang() === "hi") { mealDraft.plan_name_hi = val; if (!mealDraft.plan_name_en) mealDraft.plan_name_en = val; }
  else { mealDraft.plan_name_en = val; if (!mealDraft.plan_name_hi) mealDraft.plan_name_hi = val; }
  markMealDraftCustom();
}
function slotLabelText(sk) {
  if (["breakfast", "lunch", "snack", "dinner"].includes(sk)) return t(`meals.${sk}`);
  return t("care.extra_meal");
}
function addExtraMealSlot() {
  if (!mealDraft) return;
  const stdOrder = ["breakfast", "lunch", "snack", "dinner"];
  const missing = stdOrder.find((k) => !mealDraft.slots[k]);
  if (missing) { addMealSlot(missing); return; }
  const extraKeys = Object.keys(mealDraft.slots).filter((k) => !stdOrder.includes(k));
  if (extraKeys.length >= 4) { showToast("Maximum 8 meals per day"); return; }
  let n = 1;
  while (mealDraft.slots[`extra_${n}`]) n += 1;
  const sk = `extra_${n}`;
  mealDraft.slots[sk] = { preset_id: null, time: "16:00", name_en: "", name_hi: "", cal: 0, p: 0, c: 0, f: 0, fib: 0, ca: 0, na: 0, k: 0, image: "/sample_foods/thali.jpg" };
  markMealDraftCustom();
  renderMealPlanEditor();
}
function onMealSlotField(sk, field, val) {
  if (!mealDraft || !mealDraft.slots[sk]) return;
  const s = mealDraft.slots[sk];
  if (field === "name") {
    if (window.AM_I18N.getLang() === "hi") { s.name_hi = val; s.name_en = val; }
    else { s.name_en = val; s.name_hi = val; }
  } else if (field === "cal") {
    s.cal = Math.max(0, parseInt(val, 10) || 0);
    updateMealTotalsBar();
  } else {
    s[field] = val;
  }
  markMealDraftCustom();
}
async function estimateMealSlotWithAi(sk) {
  if (!mealDraft || !mealDraft.slots[sk] || !activeMemberId) return;
  const inputEl = document.getElementById(`meal-dish-inp-${sk}`);
  const typedName = ((inputEl && inputEl.value) || mealDraft.slots[sk].name_en || mealDraft.slots[sk].name_hi || "").trim();
  if (typedName.length < 2) { showToast(t("care.meal_need_name")); return; }
  mealEstimatingSlots[sk] = true;
  renderMealPlanEditor();
  try {
    const res = await apiFetch(`/api/member/${activeMemberId}/estimate-meal`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dish_name: typedName, slot_key: sk }),
    });
    if (res && res.slot) {
      mealDraft.slots[sk] = {
        ...mealDraft.slots[sk],
        ...res.slot,
        preset_id: null,
        time: mealDraft.slots[sk].time || "13:00",
      };
      markMealDraftCustom();
      const isHi = window.AM_I18N.getLang() === "hi";
      showToast(t("care.meal_estimated_ok", { dish: isHi ? res.slot.name_hi : res.slot.name_en }));
    }
  } catch (err) {
    showToast(err.message);
  } finally {
    delete mealEstimatingSlots[sk];
    renderMealPlanEditor();
  }
}
function updateMealTotalsBar() {
  const bar = document.getElementById("meal-plan-totals-bar");
  if (!bar || !mealDraft) return;
  const slots = Object.values(mealDraft.slots || {});
  const sum = (k) => Math.round(slots.reduce((a, s) => a + (Number(s[k]) || 0), 0) * 10) / 10;
  bar.innerHTML = `
    <strong style="font-size:0.9rem;">${escapeHtml(t("care.plan_daily_totals"))}</strong>
    <div class="slot-nutrients-strip">
      <span class="nut-pill">${Math.round(sum("cal"))} ${escapeHtml(t("meals.cal"))}</span>
      <span class="nut-pill">${escapeHtml(t("meals.protein"))} ${sum("p")}${escapeHtml(t("meals.g"))}</span>
      <span class="nut-pill">${escapeHtml(t("meals.carbs") || "Carbs")} ${sum("c")}${escapeHtml(t("meals.g"))}</span>
      <span class="nut-pill">${escapeHtml(t("meals.fat") || "Fat")} ${sum("f")}${escapeHtml(t("meals.g"))}</span>
      <span class="nut-pill">${escapeHtml(t("meals.fiber"))} ${sum("fib")}${escapeHtml(t("meals.g"))}</span>
      <span class="nut-pill">${escapeHtml(t("meals.calcium"))} ${Math.round(sum("ca"))}${escapeHtml(t("meals.mg"))}</span>
      <span class="nut-pill">${escapeHtml(t("meals.sodium"))} ${Math.round(sum("na"))}${escapeHtml(t("meals.mg"))}</span>
    </div>`;
}
function onMealSlotPreset(sk, presetId) {
  if (!presetId || !mealDraft || !mealDraft.slots[sk]) return;
  const pr = (presets || []).find((x) => x.id === presetId);
  if (!pr) return;
  const sum = (k) => Math.round(((pr.items || []).reduce((acc, it) => acc + (Number(it[k]) || 0), 0)) * 10) / 10;
  mealDraft.slots[sk] = {
    ...mealDraft.slots[sk],
    preset_id: pr.id,
    name_en: pr.name_en,
    name_hi: pr.name_hi,
    cal: Math.round(sum("cal")),
    p: sum("p"), c: sum("c"), f: sum("f"), fib: sum("fib"), ca: sum("ca"), na: sum("na"), k: sum("k"),
    image: pr.image || "/sample_foods/thali.jpg",
  };
  markMealDraftCustom();
  renderMealPlanEditor();
}
function removeMealSlot(sk) {
  if (!mealDraft || !mealDraft.slots[sk]) return;
  if (Object.keys(mealDraft.slots).length <= 1) return;
  delete mealDraft.slots[sk];
  markMealDraftCustom();
  renderMealPlanEditor();
}
function addMealSlot(sk) {
  if (!mealDraft) return;
  const defaults = { breakfast: "08:30", lunch: "13:00", snack: "17:00", dinner: "19:30" };
  mealDraft.slots[sk] = { preset_id: null, time: defaults[sk] || "12:00", name_en: "Home-style meal", name_hi: "घर का भोजन", cal: 280, p: 10, c: 38, f: 8, fib: 5, ca: 150, na: 300, k: 350, image: "/sample_foods/thali.jpg" };
  markMealDraftCustom();
  renderMealPlanEditor();
}
function renderMealPlanEditor() {
  const editor = document.getElementById("meal-slots-editor");
  const nameInput = document.getElementById("meal-plan-name-input");
  const missingEl = document.getElementById("meal-missing-slots");
  if (!editor || !mealDraft) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  if (nameInput && document.activeElement !== nameInput) {
    nameInput.value = isHi ? (mealDraft.plan_name_hi || mealDraft.plan_name_en) : (mealDraft.plan_name_en || mealDraft.plan_name_hi);
  }
  const stdOrder = ["breakfast", "lunch", "snack", "dinner"];
  const extraKeys = Object.keys(mealDraft.slots).filter((k) => !stdOrder.includes(k));
  const allKeys = stdOrder.filter((sk) => mealDraft.slots[sk]).concat(extraKeys);
  const missing = stdOrder.filter((sk) => !mealDraft.slots[sk]);
  if (missingEl) {
    missingEl.innerHTML = missing.map((sk) => `<button type="button" class="btn btn-secondary" style="min-height:38px;padding:0.25rem 0.6rem;font-size:0.85rem;" onclick="addMealSlot('${sk}')">${window.iconSvg("plus", 14)} ${escapeHtml(t("care.slot_add_missing", { slot: t(`meals.${sk}`) }))}</button>`).join("");
  }
  const activeCount = allKeys.length;
  const presetOpts = `<option value="">${escapeHtml(t("care.slot_preset_pick"))}</option>` + (presets || []).map((pr) => `<option value="${escapeHtml(pr.id)}">${escapeHtml(isHi ? pr.name_hi : pr.name_en)}</option>`).join("");
  editor.innerHTML = allKeys.map((sk) => {
    const s = mealDraft.slots[sk];
    const busy = Boolean(mealEstimatingSlots[sk]);
    const giBadge = s.glycemic_impact ? statusBadgeHtml(s.glycemic_impact === "low" ? "good" : (s.glycemic_impact === "moderate" ? "watch" : "urgent"), s.glycemic_impact === "low" ? t("meals.gi_low") : (s.glycemic_impact === "moderate" ? t("meals.gi_moderate") : t("meals.gi_high"))) : "";
    const hNote = isHi ? (s.health_note_hi || s.health_note_en || "") : (s.health_note_en || "");
    const swNote = isHi ? (s.swap_hi || s.swap_en || "") : (s.swap_en || "");
    const srcTag = s.ai_source === "gemini" ? `<span class="badge badge-neem">${window.iconSvg("sparkles", 12)} ${escapeHtml(t("care.ai_source_gemini"))}</span>` : (s.ai_source === "wellness_engine" ? `<span class="badge badge-neutral">${escapeHtml(t("care.ai_source_engine"))}</span>` : "");
    return `
      <div class="slot-edit-card">
        <div class="row-between wrap">
          <div class="row-gap wrap" style="gap:0.4rem;">
            <strong>${escapeHtml(slotLabelText(sk))}</strong>
            ${srcTag}
            ${giBadge}
          </div>
          <div class="row-gap wrap">
            <select class="input" style="min-height:40px;padding:0.35rem 0.6rem;width:auto;max-width:210px;font-size:0.88rem;" aria-label="${escapeHtml(t("care.slot_preset_pick"))}" onchange="onMealSlotPreset('${escapeHtml(sk)}', this.value); this.value='';">${presetOpts}</select>
            ${activeCount > 1 ? `<button type="button" class="icon-btn" style="width:40px;height:40px;" aria-label="${escapeHtml(t("care.slot_remove"))}" onclick="removeMealSlot('${escapeHtml(sk)}')">${window.iconSvg("trash", 16)}</button>` : ""}
          </div>
        </div>
        <div class="slot-edit-grid">
          <div class="field"><label class="meta-txt">${escapeHtml(t("care.slot_time"))}</label><input type="time" class="input" value="${escapeHtml(s.time || "08:30")}" onchange="onMealSlotField('${escapeHtml(sk)}', 'time', this.value)"></div>
          <div class="field">
            <label class="meta-txt">${escapeHtml(t("care.slot_dish"))}</label>
            <div class="slot-dish-row">
              <input type="text" id="meal-dish-inp-${escapeHtml(sk)}" class="input" value="${escapeHtml(isHi ? (s.name_hi || s.name_en) : (s.name_en || s.name_hi))}" placeholder="e.g., chicken burger, oats, dal roti" oninput="onMealSlotField('${escapeHtml(sk)}', 'name', this.value)" onkeydown="if(event.key==='Enter'){event.preventDefault();estimateMealSlotWithAi('${escapeHtml(sk)}');}">
              <button type="button" class="btn btn-soft" style="min-height:48px;padding:0.4rem 0.7rem;white-space:nowrap;" ${busy ? "disabled" : ""} onclick="estimateMealSlotWithAi('${escapeHtml(sk)}')">${window.iconSvg("sparkles", 15)} ${escapeHtml(busy ? t("care.ai_estimating") : t("care.ai_nutrients_btn"))}</button>
            </div>
          </div>
          <div class="field"><label class="meta-txt">${escapeHtml(t("care.slot_cal"))}</label><input type="number" class="input" min="0" max="2000" value="${escapeHtml(String(s.cal || 0))}" oninput="onMealSlotField('${escapeHtml(sk)}', 'cal', this.value)"></div>
        </div>
        <div class="slot-nutrients-strip">
          <span class="nut-pill">${escapeHtml(t("meals.protein"))} ${Number(s.p || 0)}${escapeHtml(t("meals.g"))}</span>
          <span class="nut-pill">${escapeHtml(t("meals.carbs") || "Carbs")} ${Number(s.c || 0)}${escapeHtml(t("meals.g"))}</span>
          <span class="nut-pill">${escapeHtml(t("meals.fat") || "Fat")} ${Number(s.f || 0)}${escapeHtml(t("meals.g"))}</span>
          <span class="nut-pill">${escapeHtml(t("meals.fiber"))} ${Number(s.fib || 0)}${escapeHtml(t("meals.g"))}</span>
          <span class="nut-pill">${escapeHtml(t("meals.calcium"))} ${Math.round(Number(s.ca || 0))}${escapeHtml(t("meals.mg"))}</span>
          <span class="nut-pill">${escapeHtml(t("meals.sodium"))} ${Math.round(Number(s.na || 0))}${escapeHtml(t("meals.mg"))}</span>
        </div>
        ${(hNote || swNote) ? `<div class="slot-ai-note">${hNote ? `<div>${escapeHtml(hNote)}</div>` : ""}${swNote ? `<div style="margin-top:0.2rem;"><strong>${escapeHtml(t("care.ai_swap_tip"))}:</strong> ${escapeHtml(swNote)}</div>` : ""}</div>` : ""}
      </div>`;
  }).join("");
  updateMealTotalsBar();
}

function getAllDraftExercisesMap() {
  const m = {};
  (templates.exercises || []).forEach((e) => { m[e.id] = e; });
  ((fitnessDraft && fitnessDraft.custom_exercises) || []).forEach((e) => { m[e.id] = e; });
  return m;
}
function markFitnessDraftCustom() {
  if (!fitnessDraft) return;
  if (fitnessDraft.plan_id !== "ai_suggested") {
    fitnessDraft.plan_id = "custom";
    selectedFitnessPlanId = "custom";
    renderPlanTemplates();
  }
}
function onFitnessDraftNameChange(val) {
  if (!fitnessDraft) return;
  if (window.AM_I18N.getLang() === "hi") { fitnessDraft.plan_name_hi = val; if (!fitnessDraft.plan_name_en) fitnessDraft.plan_name_en = val; }
  else { fitnessDraft.plan_name_en = val; if (!fitnessDraft.plan_name_hi) fitnessDraft.plan_name_hi = val; }
  markFitnessDraftCustom();
}
function toggleExInRoutine(exId) {
  if (!fitnessDraft) return;
  const idx = fitnessDraft.exercise_ids.indexOf(exId);
  if (idx >= 0) {
    fitnessDraft.exercise_ids.splice(idx, 1);
    if (editingRoutineExId === exId) editingRoutineExId = null;
    fitnessDraft.custom_exercises = (fitnessDraft.custom_exercises || []).filter((c) => c.id !== exId);
  } else {
    fitnessDraft.exercise_ids.push(exId);
  }
  markFitnessDraftCustom();
  renderFitnessPlanEditor();
}
function moveDraftExercise(exId, delta) {
  if (!fitnessDraft) return;
  const ids = fitnessDraft.exercise_ids;
  const i = ids.indexOf(exId);
  const j = i + delta;
  if (i < 0 || j < 0 || j >= ids.length) return;
  const tmp = ids[i]; ids[i] = ids[j]; ids[j] = tmp;
  markFitnessDraftCustom();
  renderFitnessPlanEditor();
}
function removeDraftExercise(exId) {
  if (!fitnessDraft) return;
  fitnessDraft.exercise_ids = fitnessDraft.exercise_ids.filter((id) => id !== exId);
  fitnessDraft.custom_exercises = (fitnessDraft.custom_exercises || []).filter((c) => c.id !== exId);
  markFitnessDraftCustom();
  renderFitnessPlanEditor();
}
function addRandomExercise() {
  if (!fitnessDraft) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  const inSet = new Set(fitnessDraft.exercise_ids);
  const memberObj = (familyOverview && (familyOverview.members || []).find((m) => m.id === activeMemberId)) || dash;
  const prof = (memberObj && memberObj.profile) || {};
  const memberAil = new Set((prof.ailments || []).map((a) => String(a).toLowerCase()));
  if ((prof.age || 60) >= 75) memberAil.add("frail_75plus");
  const isSafeEx = (ex) => {
    const tags = Array.isArray(ex.contraindication_tags) ? ex.contraindication_tags : [];
    return !tags.some((tg) => memberAil.has(String(tg).toLowerCase()));
  };
  const available = (templates.exercises || []).filter((e) => !inSet.has(e.id) && isSafeEx(e));
  if (available.length) {
    const pick = available[Math.floor(Math.random() * available.length)];
    fitnessDraft.exercise_ids.push(pick.id);
    markFitnessDraftCustom();
    renderFitnessPlanEditor();
    showToast(t("care.ex_added_random", { name: isHi ? pick.name_hi : pick.name_en }));
    return;
  }
  const usedNames = new Set((fitnessDraft.custom_exercises || []).map((c) => c.name_en));
  const pool = RANDOM_BONUS_EXERCISES.filter((b) => !usedNames.has(b.name_en));
  const bPick = (pool.length ? pool : RANDOM_BONUS_EXERCISES)[Math.floor(Math.random() * (pool.length || RANDOM_BONUS_EXERCISES.length))];
  const newId = `custom_${Math.random().toString(16).slice(2, 10)}`;
  const customObj = {
    id: newId, ...bPick,
    category_en: "Custom Care Routine", category_hi: "कस्टम अभ्यास",
    image_file: bPick.workout_type === "cardio" ? "/exercises/shatapawali_brisk_walk.jpg" : "/exercises/chair_surya_namaskar.jpg",
    is_custom: true,
  };
  fitnessDraft.custom_exercises.push(customObj);
  fitnessDraft.exercise_ids.push(newId);
  markFitnessDraftCustom();
  renderFitnessPlanEditor();
  showToast(t("care.ex_added_random", { name: isHi ? customObj.name_hi : customObj.name_en }));
}
function toggleExLibrary(force) {
  showExLibrary = typeof force === "boolean" ? force : !showExLibrary;
  renderFitnessPlanEditor();
}
function toggleCustomExForm(force) {
  showCustomExForm = typeof force === "boolean" ? force : !showCustomExForm;
  const box = document.getElementById("custom-ex-form-box");
  if (box) box.style.display = showCustomExForm ? "flex" : "none";
}
function fitnessLevelLabel(lvl) {
  const m = { sedentary: "care.fit_sedentary", light: "care.fit_light", moderate: "care.fit_moderate", active: "care.fit_active" };
  return t(m[String(lvl || "light").toLowerCase()] || "care.fit_light");
}
function tierBadgeLabel(tier) {
  if (tier === "athletic") return t("care.tier_athletic");
  if (tier === "moderate") return t("care.tier_moderate");
  return t("care.tier_gentle");
}
function renderCaregiverPlansProfileBar(p) {
  if (!p) return;
  const sumEl = document.getElementById("cg-plans-profile-summary");
  const condTxt = (p.ailments && p.ailments.length) ? p.ailments.map((k) => t(`ailment.${k}`)).join(", ") : t("care.profile_bar_none");
  if (sumEl) {
    sumEl.textContent = `${p.name} · ${t("me.age")} ${p.age} · ${t("care.fitness_level_lbl")}: ${fitnessLevelLabel(p.activity_level)} · ${t("care.profile_bar_conditions")}: ${condTxt}`;
  }
  const ageEl = document.getElementById("cg-qp-age");
  const actEl = document.getElementById("cg-qp-activity");
  if (ageEl && document.activeElement !== ageEl) ageEl.value = p.age;
  if (actEl && document.activeElement !== actEl) actEl.value = p.activity_level || "light";
  const aWrap = document.getElementById("cg-qp-ailments");
  if (aWrap) {
    const aSet = new Set(p.ailments || []);
    const keys = ["diabetes", "joint_pain", "hypertension", "cholesterol", "osteoporosis", "thyroid", "acidity", "heart"];
    aWrap.innerHTML = keys.map((k) => `
      <label class="chip-toggle ${aSet.has(k) ? 'active' : ''}" for="cg-ail-${k}">
        <input type="checkbox" id="cg-ail-${k}" value="${k}" ${aSet.has(k) ? "checked" : ""} class="sr-only" onchange="this.parentElement.classList.toggle('active', this.checked)">
        <span>${escapeHtml(k === "heart" ? "Heart" : t(`ailment.${k}`))}</span>
      </label>`).join("");
  }
}
function toggleQuickProfileBox(force) {
  const box = document.getElementById("cg-quick-profile-box");
  if (!box) return;
  const show = typeof force === "boolean" ? force : (box.style.display === "none" || !box.style.display);
  box.style.display = show ? "flex" : "none";
}
async function saveCaregiverQuickProfile() {
  if (!activeMemberId) return;
  try {
    const age = parseInt(document.getElementById("cg-qp-age").value, 10) || 60;
    const activity_level = document.getElementById("cg-qp-activity").value || "light";
    const ailments = [...document.querySelectorAll("#cg-qp-ailments input:checked")].map((c) => c.value);
    await apiFetch("/api/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ member_id: activeMemberId, age, activity_level, ailments }),
    });
    toggleQuickProfileBox(false);
    showToast(t("toast.saved"));
    await refreshAll();
  } catch (err) { showToast(err.message); }
}

async function generateExerciseWithAi(sourceInput) {
  if (!activeMemberId) return;
  const srcEl = document.getElementById(sourceInput === "form" ? "cx-name" : "ai-custom-ex-input");
  const exName = ((srcEl && srcEl.value) || "").trim();
  if (exName.length < 2) { showToast(t("care.ex_need_name")); return; }
  const qBtn = document.getElementById("btn-ai-gen-ex");
  const fBtn = document.getElementById("btn-cx-ai-fill");
  const suitBox = document.getElementById("cx-ai-suitability");
  if (qBtn) qBtn.disabled = true;
  if (fBtn) fBtn.disabled = true;
  toggleCustomExForm(true);
  if (suitBox) { suitBox.style.display = "block"; suitBox.textContent = t("care.ai_filling_ex"); }
  try {
    const goalNote = (document.getElementById("fit-ai-goal") && document.getElementById("fit-ai-goal").value) || "";
    const intensity_level = (document.getElementById("ai-ex-level") && document.getElementById("ai-ex-level").value) || "auto";
    const res = await apiFetch(`/api/member/${activeMemberId}/generate-exercise`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ exercise_name: exName, goal_note: goalNote, intensity_level }),
    });
    const ex = res.exercise;
    if (!ex) throw new Error("Could not generate exercise details");
    const isHi = window.AM_I18N.getLang() === "hi";
    pendingAiExMeta = ex;
    document.getElementById("cx-name").value = isHi ? (ex.name_hi || ex.name_en) : (ex.name_en || ex.name_hi);
    document.getElementById("cx-dur").value = isHi ? (ex.duration_hi || ex.duration_en) : (ex.duration_en || ex.duration_hi);
    document.getElementById("cx-secs").value = String(ex.timer_seconds || 60);
    const bt = document.getElementById("cx-best-time");
    if (bt) bt.value = isHi ? (ex.recommended_time_hi || ex.recommended_time_en || "") : (ex.recommended_time_en || "");
    document.getElementById("cx-steps").value = ((isHi ? ex.steps_hi : ex.steps_en) || []).join("\n");
    document.getElementById("cx-prec").value = isHi ? (ex.precautions_hi || ex.precautions_en || "") : (ex.precautions_en || "");
    if (suitBox) {
      const srcBadge = res.cached || res.source === "library_cache" ? t("care.ai_source_cache") : (res.source === "gemini" ? t("care.ai_source_gemini") : t("care.ai_source_engine"));
      const tierTxt = res.fitness_tier ? ` · ${tierBadgeLabel(res.fitness_tier)}` : "";
      const note = isHi ? (ex.suitability_note_hi || ex.suitability_note_en || "") : (ex.suitability_note_en || "");
      suitBox.style.display = "block";
      suitBox.title = res.model_used || res.ai_error || "";
      const previewImg = ex.image_file ? `<img class="cx-preview-img" src="${escapeHtml(ex.image_file)}" alt="${escapeHtml(isHi ? (ex.name_hi || ex.name_en) : ex.name_en)}">` : "";
      suitBox.innerHTML = `<strong>${escapeHtml(srcBadge + tierTxt)}:</strong> ${escapeHtml(note || t("care.ex_generated_ready"))}${previewImg}${res.source !== "gemini" && !res.cached && res.ai_error ? `<div class="meta-txt" style="margin-top:0.2rem;">${escapeHtml(res.ai_error)}</div>` : ""}`;
    }
    if (sourceInput === "quick" && srcEl) srcEl.value = "";
    const formBox = document.getElementById("custom-ex-form-box");
    if (formBox) formBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
    showToast(t("care.ex_generated_ready"));
  } catch (err) {
    if (suitBox) { suitBox.style.display = "block"; suitBox.textContent = err.message; }
    showToast(err.message);
  } finally {
    if (qBtn) qBtn.disabled = false;
    if (fBtn) fBtn.disabled = false;
  }
}
async function addCustomExerciseToDraft() {
  if (!fitnessDraft) return;
  const name = (document.getElementById("cx-name").value || "").trim();
  if (!name) { showToast(t("care.custom_ex_need_name")); return; }
  const dur = (document.getElementById("cx-dur").value || "10 slow reps").trim();
  const secs = Math.max(15, Math.min(3600, parseInt(document.getElementById("cx-secs").value, 10) || 60));
  const bestTime = ((document.getElementById("cx-best-time") && document.getElementById("cx-best-time").value) || "").trim();
  const stepsRaw = (document.getElementById("cx-steps").value || "").split("\n").map((s) => s.trim()).filter(Boolean);
  const prec = (document.getElementById("cx-prec").value || "Stop immediately if you feel pain or dizziness.").trim();
  const pm = pendingAiExMeta;
  const wtype = (pm && pm.workout_type) || "recovery";
  let customObj = {
    id: (pm && pm.id && String(pm.id).startsWith("saved_")) ? pm.id : `custom_${Math.random().toString(16).slice(2, 10)}`,
    name_en: (pm && pm.name_en) || name,
    name_hi: (pm && pm.name_hi) || name,
    category_en: (pm && pm.category_en) || "Custom Care Routine",
    category_hi: (pm && pm.category_hi) || "कस्टम अभ्यास",
    workout_type: wtype,
    duration_en: dur, duration_hi: dur,
    recommended_time_en: bestTime, recommended_time_hi: (pm && pm.recommended_time_hi) || bestTime,
    calories_burned: (pm && pm.calories_burned) || (wtype === "cardio" ? 55 : 30),
    strain_points: (pm && pm.strain_points) || (wtype === "cardio" ? 12 : 7),
    timer_seconds: secs,
    steps_en: stepsRaw.length ? stepsRaw : ((pm && pm.steps_en) || ["Move gently with steady support and breathe naturally."]),
    steps_hi: stepsRaw.length ? ((pm && pm.steps_hi) || stepsRaw) : ((pm && pm.steps_hi) || ["स्थिर सहारे के साथ धीरे-धीरे करें और सामान्य सांस लें।"]),
    precautions_en: prec, precautions_hi: (pm && pm.precautions_hi) || prec,
    image_file: (pm && pm.image_file) || "",
    is_custom: true,
  };
  // Persist into reusable server library so future plans reuse it with 0 AI quota!
  try {
    const savedRes = await apiFetch("/api/exercises/library", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...customObj, fitness_tier: (pm && pm.fitness_tier) || "gentle" }),
    });
    if (savedRes && savedRes.exercise) {
      customObj = savedRes.exercise;
      if (templates && Array.isArray(templates.exercises)) {
        const cKey = canonicalExerciseKey(customObj.name_en);
        const existingIdx = templates.exercises.findIndex((e) => e.id === customObj.id || canonicalExerciseKey(e.name_en) === cKey);
        if (existingIdx >= 0) templates.exercises[existingIdx] = customObj;
        else templates.exercises.push(customObj);
      }
    }
  } catch (_) {
    if (!customObj.image_file) {
      const imgMap = { recovery: "/exercises/chair_surya_namaskar.jpg", cardio: "/exercises/shatapawali_brisk_walk.jpg", strength: "/exercises/chair_knee_extension.jpg" };
      customObj.image_file = imgMap[wtype] || "/exercises/chair_surya_namaskar.jpg";
    }
  }
  fitnessDraft.custom_exercises.push(customObj);
  const newId = customObj.id;
  pendingAiExMeta = null;
  if (!fitnessDraft.exercise_ids.includes(newId)) fitnessDraft.exercise_ids.push(newId);
  ["cx-name", "cx-dur", "cx-best-time", "cx-steps", "cx-prec"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
  document.getElementById("cx-secs").value = "60";
  const suitBox = document.getElementById("cx-ai-suitability");
  if (suitBox) { suitBox.style.display = "none"; suitBox.innerHTML = ""; }
  toggleCustomExForm(false);
  markFitnessDraftCustom();
  renderFitnessPlanEditor();
  showToast(t("care.ex_added_custom", { name }));
}
function canonicalExerciseKey(name) {
  let s = String(name || "").toLowerCase();
  s = s.replace(/\s*\([^)]*\)\s*/g, " ");
  s = s.replace(/\bpush[\s-]+ups?\b/g, "pushup");
  s = s.replace(/\bsit[\s-]+to[\s-]+stands?\b/g, "sit to stand");
  s = s.replace(/[^a-z0-9\s]+/g, " ").replace(/\s+/g, " ").trim();
  s = s.replace(/^(?:(?:gentle|moderate|athletic|beginner|intermediate|advanced)\s+)+/, "").trim();
  const skipEs = new Set(["series", "moves", "glutes", "knees", "toes"]);
  const words = s.split(" ").filter(Boolean).map((w) => {
    if (w.length > 3 && w.endsWith("es") && !skipEs.has(w)) {
      const stem = w.slice(0, -2);
      if (/(sh|ch|x|z|s)$/.test(stem)) return stem;
      if (w.slice(0, -1).endsWith("e")) return w.slice(0, -1);
    } else if (w.length > 3 && w.endsWith("s") && !/(ss|us|is|series)$/.test(w)) {
      return w.slice(0, -1);
    }
    return w;
  });
  return words.join(" ") || s;
}

function dedupeExerciseList(list, activeIds) {
  const inSet = new Set(activeIds || []);
  const byKey = new Map();
  const out = [];
  (list || []).forEach((ex) => {
    if (!ex || !ex.id) return;
    const key = canonicalExerciseKey(ex.name_en || ex.name_hi || ex.id);
    if (!byKey.has(key)) {
      const idx = out.length;
      byKey.set(key, idx);
      out.push(ex);
    } else {
      const idx = byKey.get(key);
      if (inSet.has(ex.id) && !inSet.has(out[idx].id)) {
        out[idx] = ex;
      }
    }
  });
  return out;
}

function toggleEditRoutineExercise(exId) {
  editingRoutineExId = (editingRoutineExId === exId) ? null : exId;
  renderFitnessPlanEditor();
}

function ensureDraftExerciseOverride(exId) {
  if (!fitnessDraft) return null;
  if (!Array.isArray(fitnessDraft.custom_exercises)) fitnessDraft.custom_exercises = [];
  let existing = fitnessDraft.custom_exercises.find((c) => c.id === exId);
  if (existing) return existing;
  const exMap = getAllDraftExercisesMap();
  const base = exMap[exId];
  if (!base) return null;
  existing = {
    ...base,
    steps_en: Array.isArray(base.steps_en) ? [...base.steps_en] : [],
    steps_hi: Array.isArray(base.steps_hi) ? [...base.steps_hi] : [],
    is_custom: Boolean(base.is_custom),
  };
  fitnessDraft.custom_exercises.push(existing);
  return existing;
}

function onRoutineExField(exId, field, val) {
  const ov = ensureDraftExerciseOverride(exId);
  if (!ov) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  if (field === "duration") {
    if (isHi) ov.duration_hi = String(val || "").slice(0, 60);
    else { ov.duration_en = String(val || "").slice(0, 60); ov.duration_hi = ov.duration_en; }
  } else if (field === "timer_seconds") {
    ov.timer_seconds = Math.max(15, Math.min(3600, parseInt(val, 10) || 60));
  } else if (field === "recommended_time") {
    if (isHi) ov.recommended_time_hi = String(val || "").slice(0, 120);
    else { ov.recommended_time_en = String(val || "").slice(0, 120); ov.recommended_time_hi = ov.recommended_time_en; }
  }
  const sub = document.getElementById(`ex-sub-${exId}`);
  if (sub) {
    const durTxt = isHi ? (ov.duration_hi || ov.duration_en) : (ov.duration_en || ov.duration_hi);
    sub.textContent = `${durTxt} · ${Math.max(1, Math.round((ov.timer_seconds || 60) / 60))} min`;
  }
  markFitnessDraftCustom();
}

const EX_LIBRARY_CATEGORIES = [
  { key: "strength", icon: "activity", labelKey: "care.ex_lib_cat_strength" },
  { key: "cardio", icon: "footprints", labelKey: "care.ex_lib_cat_cardio" },
  { key: "mobility", icon: "sun", labelKey: "care.ex_lib_cat_mobility" },
  { key: "balance", icon: "shield", labelKey: "care.ex_lib_cat_balance" },
  { key: "breathing", icon: "wind", labelKey: "care.ex_lib_cat_breathing" },
];

function getExerciseLibraryCategory(ex) {
  const blob = `${ex.name_en || ""} ${ex.category_en || ""} ${ex.name_hi || ""}`.toLowerCase();
  if (/(pranayama|breath|breathing|calm|bhramari|anulom|box breathing|meditat|stress cool|प्राणायाम|श्वास|ध्यान)/.test(blob)) {
    return "breathing";
  }
  if (/(balance|heel-to-toe|heel to toe|single-leg|single leg|side leg lift|fall prevention|संतुलन)/.test(blob)) {
    return "balance";
  }
  const wtype = String(ex.workout_type || "").toLowerCase();
  if (wtype === "cardio" || /(cycl|bike|walk|jog|run|swim|march|stair|step|endurance|cardio|सैर|साइकिल|तैराकी)/.test(blob)) {
    return "cardio";
  }
  if (wtype === "strength" || /(squat|lunge|push-?up|plank|bridge|calf raise|row|dumbbell|arm raise|knee extension|hip clam|wall angel|toning|ताकत|स्क्वाट|लंज)/.test(blob)) {
    return "strength";
  }
  return "mobility";
}

function setExLibraryCategory(cat) {
  exLibraryCategory = cat || "all";
  const libEl = document.getElementById("ex-library-picker");
  if (!libEl || !fitnessDraft) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  const allLib = templates.exercises || [];
  const ids = fitnessDraft.exercise_ids || [];
  libEl.querySelectorAll(".ex-lib-chip").forEach((btn) => {
    const active = btn.getAttribute("data-cat") === exLibraryCategory;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
  const resultsEl = document.getElementById("ex-lib-results");
  if (resultsEl) renderExerciseLibraryBody(resultsEl, allLib, ids, isHi);
}

function onExLibrarySearchInput(val) {
  exLibraryQuery = String(val || "");
  if (!fitnessDraft) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  const allLib = templates.exercises || [];
  const ids = fitnessDraft.exercise_ids || [];
  const resultsEl = document.getElementById("ex-lib-results");
  if (resultsEl) renderExerciseLibraryBody(resultsEl, allLib, ids, isHi);
}

function clearExLibraryFilters() {
  exLibraryCategory = "all";
  exLibraryQuery = "";
  const searchEl = document.getElementById("ex-lib-search");
  if (searchEl) searchEl.value = "";
  setExLibraryCategory("all");
}

function renderExerciseLibraryCard(ex, added, isHi) {
  const posture = String(ex.posture || "").toLowerCase();
  const postureLbl = posture === "seated"
    ? t("care.ex_lib_posture_seated")
    : (posture === "standing" ? t("care.ex_lib_posture_standing") : "");
  return `
    <div class="ex-lib-item ${added ? 'in-routine' : ''}">
      <img class="slot-thumb" src="${escapeHtml(ex.image_file || '/exercises/chair_surya_namaskar.jpg')}" alt="">
      <div style="min-width:0;flex:1;">
        <strong style="display:block;font-size:0.95rem;">${escapeHtml(isHi ? (ex.name_hi || ex.name_en) : (ex.name_en || ex.name_hi))} ${ex.is_saved_library ? `<span class="badge badge-neem" style="font-size:0.72rem;padding:0.1rem 0.45rem;">${escapeHtml(t("care.ex_saved_badge"))}</span>` : ""}</strong>
        <div class="ex-lib-meta-row">
          <span class="meta-txt">${escapeHtml(isHi ? (ex.duration_hi || ex.duration_en) : (ex.duration_en || ex.duration_hi))}</span>
          ${postureLbl ? `<span class="ex-lib-tag">${escapeHtml(postureLbl)}</span>` : ""}
        </div>
      </div>
      <button type="button" class="btn ${added ? 'btn-soft' : 'btn-secondary'}" style="min-height:42px;padding:0.35rem 0.7rem;font-size:0.86rem;" onclick="toggleExInRoutine('${escapeHtml(ex.id)}')">${added ? `${window.iconSvg("check", 14)} ${escapeHtml(t("care.ex_in_routine"))}` : `${window.iconSvg("plus", 14)} ${escapeHtml(t("care.ex_add"))}`}</button>
    </div>`;
}

function renderExerciseLibraryBody(resultsEl, allLib, ids, isHi) {
  const inSet = new Set(ids);
  const q = exLibraryQuery.trim().toLowerCase();
  const matchesQuery = (ex) => {
    if (!q) return true;
    const hay = `${ex.name_en || ""} ${ex.name_hi || ""} ${ex.category_en || ""} ${ex.category_hi || ""} ${ex.target_muscles_en || ""} ${ex.posture || ""}`.toLowerCase();
    return hay.includes(q);
  };

  if (exLibraryCategory === "all" && !q) {
    const groups = [];
    const savedItems = allLib.filter((ex) => ex.is_saved_library);
    if (savedItems.length) {
      groups.push({ key: "saved", icon: "sparkles", label: t("care.ex_lib_cat_saved"), items: savedItems });
    }
    const builtIn = allLib.filter((ex) => !ex.is_saved_library);
    EX_LIBRARY_CATEGORIES.forEach((cat) => {
      const items = builtIn.filter((ex) => getExerciseLibraryCategory(ex) === cat.key);
      if (items.length) {
        groups.push({ key: cat.key, icon: cat.icon, label: t(cat.labelKey), items });
      }
    });
    resultsEl.innerHTML = `<div class="ex-lib-groups">${groups.map((g) => `
      <section class="ex-lib-group" data-group="${escapeHtml(g.key)}">
        <div class="ex-lib-group-head">
          <h4 class="ex-lib-group-title">${window.iconSvg(g.icon, 16)} <span>${escapeHtml(g.label)}</span></h4>
          <span class="ex-lib-group-count">${g.items.length}</span>
        </div>
        <div class="ex-lib-grid">${g.items.map((ex) => renderExerciseLibraryCard(ex, inSet.has(ex.id), isHi)).join("")}</div>
      </section>`).join("")}</div>`;
    return;
  }

  const filtered = allLib.filter((ex) => {
    if (exLibraryCategory === "saved") {
      if (!ex.is_saved_library) return false;
    } else if (exLibraryCategory !== "all") {
      if (getExerciseLibraryCategory(ex) !== exLibraryCategory) return false;
    }
    return matchesQuery(ex);
  });

  if (!filtered.length) {
    resultsEl.innerHTML = `
      <div class="ex-lib-empty">
        <span class="muted-txt">${escapeHtml(t("care.ex_lib_no_match"))}</span>
        <button type="button" class="btn btn-secondary" style="min-height:40px;padding:0.35rem 0.75rem;font-size:0.86rem;" onclick="clearExLibraryFilters()">${escapeHtml(t("care.ex_lib_clear_filter"))}</button>
      </div>`;
    return;
  }

  resultsEl.innerHTML = `<div class="ex-lib-grid">${filtered.map((ex) => renderExerciseLibraryCard(ex, inSet.has(ex.id), isHi)).join("")}</div>`;
}

function renderExerciseLibrary(libEl, allLib, ids, isHi) {
  libEl.style.display = showExLibrary ? "flex" : "none";
  if (!showExLibrary) return;
  const dedupedLib = dedupeExerciseList(allLib, ids);

  const counts = { all: dedupedLib.length, saved: 0 };
  EX_LIBRARY_CATEGORIES.forEach((c) => { counts[c.key] = 0; });
  dedupedLib.forEach((ex) => {
    if (ex.is_saved_library) counts.saved += 1;
    const ck = getExerciseLibraryCategory(ex);
    counts[ck] = (counts[ck] || 0) + 1;
  });
  if (exLibraryCategory === "saved" && counts.saved === 0) {
    exLibraryCategory = "all";
  }

  const chipDefs = [
    { key: "all", icon: null, label: t("care.ex_lib_cat_all"), count: counts.all },
  ];
  if (counts.saved > 0) {
    chipDefs.push({ key: "saved", icon: "sparkles", label: t("care.ex_lib_cat_saved"), count: counts.saved });
  }
  EX_LIBRARY_CATEGORIES.forEach((c) => {
    if (counts[c.key] > 0) {
      chipDefs.push({ key: c.key, icon: c.icon, label: t(c.labelKey), count: counts[c.key] });
    }
  });

  const chipsHtml = chipDefs.map((cd) => {
    const active = exLibraryCategory === cd.key;
    return `<button type="button" class="ex-lib-chip ${active ? 'active' : ''}" data-cat="${escapeHtml(cd.key)}" aria-pressed="${active ? 'true' : 'false'}" onclick="setExLibraryCategory('${escapeHtml(cd.key)}')">${cd.icon ? window.iconSvg(cd.icon, 14) : ""}<span>${escapeHtml(cd.label)}</span><span class="ex-lib-chip-count">${cd.count}</span></button>`;
  }).join("");

  let resultsEl = document.getElementById("ex-lib-results");
  let chipsEl = document.getElementById("ex-lib-chips");
  let searchEl = document.getElementById("ex-lib-search");
  if (!resultsEl || !chipsEl || !searchEl) {
    libEl.innerHTML = `
      <div class="ex-lib-toolbar">
        <div class="ex-lib-search-row">
          <input type="search" id="ex-lib-search" class="input" value="${escapeHtml(exLibraryQuery)}" placeholder="${escapeHtml(t("care.ex_lib_search_ph"))}" aria-label="${escapeHtml(t("care.ex_lib_search_ph"))}" oninput="onExLibrarySearchInput(this.value)">
        </div>
        <div id="ex-lib-chips" class="ex-lib-chips" role="group" aria-label="${escapeHtml(t("care.ex_lib_cat_all"))}">${chipsHtml}</div>
      </div>
      <div id="ex-lib-results"></div>`;
    resultsEl = document.getElementById("ex-lib-results");
  } else {
    searchEl.placeholder = t("care.ex_lib_search_ph");
    searchEl.setAttribute("aria-label", t("care.ex_lib_search_ph"));
    if (document.activeElement !== searchEl && searchEl.value !== exLibraryQuery) {
      searchEl.value = exLibraryQuery;
    }
    chipsEl.innerHTML = chipsHtml;
  }

  renderExerciseLibraryBody(resultsEl, dedupedLib, ids, isHi);
}

function renderFitnessPlanEditor() {
  const selEl = document.getElementById("fitness-selected-exercises");
  const libEl = document.getElementById("ex-library-picker");
  const nameInput = document.getElementById("fitness-plan-name-input");
  const countBadge = document.getElementById("fitness-routine-count");
  const libLbl = document.getElementById("lbl-toggle-ex-lib");
  if (!selEl || !fitnessDraft) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  const allLib = dedupeExerciseList(templates.exercises || [], fitnessDraft.exercise_ids || []);
  if (libLbl) libLbl.textContent = showExLibrary ? t("care.hide_ex_lib") : t("care.browse_ex_lib", { n: allLib.length });
  if (nameInput && document.activeElement !== nameInput) {
    nameInput.value = isHi ? (fitnessDraft.plan_name_hi || fitnessDraft.plan_name_en) : (fitnessDraft.plan_name_en || fitnessDraft.plan_name_hi);
  }
  const exMap = getAllDraftExercisesMap();
  const ids = fitnessDraft.exercise_ids || [];
  if (countBadge) countBadge.textContent = t("care.ex_count_lbl", { n: ids.length });

  selEl.innerHTML = ids.length ? ids.map((eid, idx) => {
    const ex = exMap[eid];
    if (!ex) return "";
    const intLbl = ex.workout_type === "cardio" ? t("move.intensity_moderate") : t("move.intensity_gentle");
    const bestTime = isHi ? (ex.recommended_time_hi || ex.recommended_time_en || "") : (ex.recommended_time_en || "");
    const steps = (isHi ? ex.steps_hi : ex.steps_en) || [];
    const prec = isHi ? (ex.precautions_hi || ex.precautions_en || "") : (ex.precautions_en || "");
    return `
      <div class="ex-edit-row">
        <div class="ex-edit-main">
          <img class="slot-thumb" src="${escapeHtml(ex.image_file || '/exercises/chair_yoga.png')}" alt="">
          <div style="min-width:0;">
            <div class="row-gap wrap" style="gap:0.35rem;">
              <strong>${escapeHtml(isHi ? (ex.name_hi || ex.name_en) : (ex.name_en || ex.name_hi))}</strong>
              ${ex.is_custom ? `<span class="badge badge-neutral">${escapeHtml(t("care.ex_custom_badge"))}</span>` : ""}
              <span class="badge ${ex.workout_type === 'cardio' ? 'badge-watch' : 'badge-good'}">${escapeHtml(intLbl)}</span>
            </div>
            <div id="ex-sub-${escapeHtml(eid)}" class="meta-txt">${escapeHtml(isHi ? (ex.duration_hi || ex.duration_en) : (ex.duration_en || ex.duration_hi))} · ${Math.max(1, Math.round((ex.timer_seconds || 60) / 60))} min</div>
            ${bestTime ? `<div class="meta-txt" style="color:var(--neem-ink);font-weight:600;">${escapeHtml(t("care.ex_best_time_prefix"))}: ${escapeHtml(bestTime)}</div>` : ""}
          </div>
        </div>
        <div class="ex-edit-actions">
          <button type="button" class="icon-btn" aria-label="${escapeHtml(t("care.ex_edit_sets"))}" title="${escapeHtml(t("care.ex_edit_sets"))}" onclick="toggleEditRoutineExercise('${escapeHtml(eid)}')">${window.iconSvg("edit", 16)}</button>
          <button type="button" class="icon-btn" aria-label="${escapeHtml(t("care.ex_move_up"))}" ${idx === 0 ? "disabled" : ""} onclick="moveDraftExercise('${escapeHtml(eid)}', -1)">${window.iconSvg("arrow-up", 16)}</button>
          <button type="button" class="icon-btn" aria-label="${escapeHtml(t("care.ex_move_down"))}" ${idx === ids.length - 1 ? "disabled" : ""} onclick="moveDraftExercise('${escapeHtml(eid)}', 1)">${window.iconSvg("arrow-down", 16)}</button>
          <button type="button" class="icon-btn" aria-label="${escapeHtml(t("action.remove"))}" onclick="removeDraftExercise('${escapeHtml(eid)}')">${window.iconSvg("trash", 16)}</button>
        </div>
        ${editingRoutineExId === eid ? `
          <div class="ex-inline-edit">
            <div class="ex-inline-edit-grid">
              <div class="field"><label class="meta-txt">${escapeHtml(t("care.ex_sets_reps_lbl"))}</label><input type="text" class="input" value="${escapeHtml(isHi ? (ex.duration_hi || ex.duration_en) : (ex.duration_en || ex.duration_hi))}" oninput="onRoutineExField('${escapeHtml(eid)}', 'duration', this.value)"></div>
              <div class="field"><label class="meta-txt">${escapeHtml(t("care.custom_ex_secs"))}</label><input type="number" class="input" min="15" max="3600" value="${escapeHtml(String(ex.timer_seconds || 60))}" oninput="onRoutineExField('${escapeHtml(eid)}', 'timer_seconds', this.value)"></div>
              <div class="field"><label class="meta-txt">${escapeHtml(t("care.custom_ex_best_time"))}</label><input type="text" class="input" value="${escapeHtml(bestTime)}" oninput="onRoutineExField('${escapeHtml(eid)}', 'recommended_time', this.value)"></div>
            </div>
            <button type="button" class="btn btn-soft" style="align-self:flex-start;min-height:38px;padding:0.25rem 0.8rem;font-size:0.86rem;" onclick="toggleEditRoutineExercise('${escapeHtml(eid)}')">${escapeHtml(t("care.ex_edit_done"))}</button>
          </div>` : ""}
        ${(steps.length || prec) ? `<details class="ex-directions-details"><summary>${escapeHtml(t("care.view_directions"))}</summary>${steps.length ? `<ol>${steps.map((st) => `<li>${escapeHtml(st)}</li>`).join("")}</ol>` : ""}${prec ? `<p class="meta-txt"><strong>${escapeHtml(t("move.precaution"))}:</strong> ${escapeHtml(prec)}</p>` : ""}</details>` : ""}
      </div>`;
  }).join("") : `<p class="muted-txt">${escapeHtml(t("care.ex_none_selected"))}</p>`;

  if (libEl) {
    renderExerciseLibrary(libEl, allLib, ids, isHi);
  }
}

async function requestAiPlanSuggestion(planType) {
  if (!activeMemberId) return;
  const isMeal = planType === "meal";
  const box = document.getElementById(isMeal ? "meal-ai-result" : "fit-ai-result");
  const goalInput = document.getElementById(isMeal ? "meal-ai-goal" : "fit-ai-goal");
  const btn = document.getElementById(isMeal ? "btn-ai-suggest-meal" : "btn-ai-suggest-fit");
  if (box) { box.style.display = "flex"; box.innerHTML = `<div class="ai-suggest-result"><span class="muted-txt">${escapeHtml(t("care.ai_thinking"))}</span></div>`; }
  if (btn) btn.disabled = true;
  try {
    const intensity_level = (!isMeal && document.getElementById("ai-ex-level") && document.getElementById("ai-ex-level").value) || "auto";
    const res = await apiFetch(`/api/member/${activeMemberId}/suggest-plan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan_type: planType, goal_note: (goalInput && goalInput.value) || "", intensity_level }),
    });
    aiSuggestions[planType] = res;
    renderAiSuggestionCard(planType);
  } catch (err) {
    if (box) box.innerHTML = `<div class="urgent-box"><p>${escapeHtml(err.message)}</p></div>`;
  } finally {
    if (btn) btn.disabled = false;
  }
}

function renderAiSuggestionCard(planType) {
  const isMeal = planType === "meal";
  const box = document.getElementById(isMeal ? "meal-ai-result" : "fit-ai-result");
  const data = aiSuggestions[planType];
  if (!box) return;
  if (!data || !data.suggestion) { box.style.display = "none"; box.innerHTML = ""; return; }
  const isHi = window.AM_I18N.getLang() === "hi";
  const s = data.suggestion;
  const srcLbl = data.source === "gemini" ? t("care.ai_source_gemini") : t("care.ai_source_engine");
  let previewHtml = "";
  if (isMeal && s.slots) {
    previewHtml = `<ul class="ai-preview-list">${["breakfast", "lunch", "snack", "dinner"].filter((k) => s.slots[k]).map((k) => `<li><strong>${escapeHtml(t(`meals.${k}`))}:</strong> ${escapeHtml(isHi ? s.slots[k].name_hi : s.slots[k].name_en)} (${escapeHtml(String(s.slots[k].cal || 0))} ${escapeHtml(t("meals.cal"))})</li>`).join("")}</ul>`;
  } else if (!isMeal) {
    const exMap = {};
    (templates.exercises || []).forEach((e) => { exMap[e.id] = e; });
    (s.custom_exercises || []).forEach((e) => { exMap[e.id] = e; });
    previewHtml = `<ul class="ai-preview-list">${(s.exercise_ids || []).map((id) => exMap[id]).filter(Boolean).map((ex) => `<li>${escapeHtml(isHi ? ex.name_hi : ex.name_en)} — ${escapeHtml(isHi ? ex.duration_hi : ex.duration_en)}${ex.is_custom ? ` (${escapeHtml(t("care.ex_custom_badge"))})` : ""}</li>`).join("")}</ul>`;
  }
  box.style.display = "flex";
  box.innerHTML = `
    <div class="ai-suggest-result">
      <div class="row-between wrap">
        <strong>${escapeHtml(isHi ? s.plan_name_hi : s.plan_name_en)}</strong>
        <div class="row-gap wrap" style="gap:0.35rem;">
          ${!isMeal && data.fitness_tier ? `<span class="badge badge-neutral">${escapeHtml(tierBadgeLabel(data.fitness_tier))}</span>` : ""}
          <span class="badge badge-neem" title="${escapeHtml(data.model_used || data.ai_error || "")}">${window.iconSvg("sparkles", 14)} ${escapeHtml(srcLbl)}</span>
        </div>
      </div>
      <p class="body-txt" style="font-size:0.95rem;"><strong>${escapeHtml(t("care.ai_why"))}:</strong> ${escapeHtml(isHi ? s.rationale_hi : s.rationale_en)}</p>
      ${previewHtml}
      <p class="meta-txt">${escapeHtml(isHi ? (s.safety_note_hi || t("disclaimer.plans")) : (s.safety_note_en || t("disclaimer.plans")))}</p>
      ${data.source !== "gemini" && data.ai_error ? `<p class="meta-txt" style="opacity:0.85;">${escapeHtml(data.ai_error)}</p>` : ""}
      <div class="row-gap wrap">
        <button type="button" class="btn btn-primary" onclick="applyAiSuggestion('${planType}')">${window.iconSvg("check", 16)} ${escapeHtml(t("care.ai_apply"))}</button>
      </div>
    </div>`;
}

function applyAiSuggestion(planType) {
  const data = aiSuggestions[planType];
  if (!data || !data.suggestion) return;
  const s = data.suggestion;
  const isHi = window.AM_I18N.getLang() === "hi";
  if (planType === "meal") {
    selectedMealPlanId = "ai_suggested";
    mealDraft = {
      plan_id: "ai_suggested",
      plan_name_en: s.plan_name_en,
      plan_name_hi: s.plan_name_hi,
      slots: JSON.parse(JSON.stringify(s.slots || {})),
    };
    const mn = document.getElementById("meal-caregiver-note");
    if (mn) mn.value = isHi ? (s.caregiver_note_hi || s.caregiver_note_en || "") : (s.caregiver_note_en || "");
    renderPlanTemplates();
    renderMealPlanEditor();
    const box = document.getElementById("meal-plan-editor-box");
    if (box) box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } else {
    selectedFitnessPlanId = "ai_suggested";
    fitnessDraft = {
      plan_id: "ai_suggested",
      plan_name_en: s.plan_name_en,
      plan_name_hi: s.plan_name_hi,
      exercise_ids: [...(s.exercise_ids || [])],
      custom_exercises: JSON.parse(JSON.stringify(s.custom_exercises || [])),
    };
    const fn = document.getElementById("fitness-caregiver-note");
    if (fn) fn.value = isHi ? (s.caregiver_note_hi || s.caregiver_note_en || "") : (s.caregiver_note_en || "");
    renderPlanTemplates();
    renderFitnessPlanEditor();
    const box = document.getElementById("fitness-plan-editor-box");
    if (box) box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  showToast(t("care.ai_applied"));
}

// ---------- Actions ----------
async function toggleMedicine() {
  const res = await apiFetch("/api/journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, toggle_habit: "medicines_on_time" }) });
  showToast(res.habits && res.habits.medicines_on_time ? t("toast.med_ok") : t("toast.med_undo"));
  await refreshAll();
}
function toggleLocalHabit(hid) {
  journalHabits[hid] = !journalHabits[hid];
  renderHabitsGrid("hc-habits-grid");
  renderHabitsGrid("hj-habits-grid");
}
async function completePlanMeal(slotKey) {
  await apiFetch(`/api/member/${activeMemberId}/complete-plan-meal`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ slot_key: slotKey }) });
  showToast(t("toast.meal_ok"));
  await refreshAll();
}
async function logWater(delta) {
  const payload = { member_id: activeMemberId, delta };
  if (!navigator.onLine) {
    queueOfflineWrite("/api/log-water", payload);
    return;
  }
  try {
    const res = await apiFetch("/api/log-water", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    setText("hc-water-val", res.water_glasses);
    showToast(t("toast.water_ok"));
    await refreshAll();
  } catch (err) {
    if (!navigator.onLine || /Failed to fetch|NetworkError/i.test(err.message)) { queueOfflineWrite("/api/log-water", payload); return; }
    showToast(err.message);
  }
}
function renderCheckinChips() {
  const m = document.getElementById("hc-mood-chips");
  const p = document.getElementById("hc-pain-chips");
  if (m) m.innerHTML = [1, 2, 3, 4, 5].map((n) => `<button type="button" class="chip-toggle ${n === checkinMood ? 'active' : ''}" onclick="checkinMood=${n};renderCheckinChips();">${n}</button>`).join("");
  if (p) p.innerHTML = [1, 2, 3, 4, 5].map((n) => `<button type="button" class="chip-toggle ${n === checkinPain ? 'active' : ''}" onclick="checkinPain=${n};renderCheckinChips();">${n}</button>`).join("");
}
async function saveHealthCheckin() {
  const payload = {
    member_id: activeMemberId,
    sleep_hours: +document.getElementById("hc-sleep").value,
    nap_minutes: +document.getElementById("hc-nap").value,
    mood: checkinMood,
    joint_pain_level: checkinPain,
    habits: journalHabits,
  };
  if (!navigator.onLine) { queueOfflineWrite("/api/journal", payload); return; }
  try {
    await apiFetch("/api/journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    showToast(t("toast.saved"));
    await refreshAll();
  } catch (err) {
    if (!navigator.onLine || /Failed to fetch|NetworkError/i.test(err.message)) { queueOfflineWrite("/api/journal", payload); return; }
    showToast(err.message);
  }
}
async function saveJournalNotes() {
  const notes = document.getElementById("journal-notes-input").value;
  await apiFetch("/api/journal", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_id: activeMemberId, notes, habits: journalHabits, mood: checkinMood, joint_pain_level: checkinPain }),
  });
  showToast(t("toast.saved"));
  await refreshAll();
}
function openHelpModal() { openModal("help-modal"); }
function openAddParentModal() { openModal("add-parent-modal"); }

async function saveInlineVitals(e) {
  e.preventDefault();
  const payload = { member_id: activeMemberId };
  [["hv-bp-sys", "bp_systolic"], ["hv-bp-dia", "bp_diastolic"], ["hv-fbs", "blood_sugar_fasting"], ["hv-ppbs", "blood_sugar_pp"], ["hv-rhr", "resting_hr"], ["hv-spo2", "spo2"]].forEach(([id, k]) => {
    const v = document.getElementById(id).value;
    if (v !== "") payload[k] = +v;
  });
  try {
    const res = await apiFetch("/api/vitals", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    if (res.urgent_alert) {
      setText("urgent-modal-title", t("status.urgent"));
      setText("urgent-modal-msg", window.AM_I18N.getLang() === "hi" ? res.urgent_alert.message_hi : res.urgent_alert.message_en);
      openModal("urgent-alert-modal");
    } else {
      showToast(t("toast.saved"));
    }
    await refreshAll();
  } catch (err) { showToast(err.message); }
}

// Health Coach (with symptom red-flag emergency 112 + refusal notice)
function askCoachPreset(key) {
  const q = t(`health.coach_${key}`);
  document.getElementById("coach-q-input").value = q;
  runCoachQuery(q);
}
function submitCoachQuestion(e) {
  e.preventDefault();
  const q = document.getElementById("coach-q-input").value.trim();
  if (q) runCoachQuery(q);
}
async function runCoachQuery(q) {
  const box = document.getElementById("coach-reply-box");
  box.style.display = "block";
  box.innerHTML = `<p class="muted-txt">${escapeHtml(t("health.coach_thinking"))}</p>`;
  try {
    const res = await apiFetch("/api/coach", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ member_id: activeMemberId, question: q, lang: window.AM_I18N.getLang() }),
    });
    lastCoachReply = res;
    renderCoachReply(res);
  } catch (err) {
    box.innerHTML = `<div class="urgent-box"><p>${escapeHtml(err.message)}</p></div>`;
  }
}
function renderCoachReply(res) {
  const box = document.getElementById("coach-reply-box");
  if (!box || !res) return;
  box.style.display = "block";
  const isEm = Boolean(res.is_emergency || res.source === "emergency_guidance");
  const isRef = res.source === "safety_refusal";
  const cls = isEm ? "coach-reply emergency stack-sm" : (isRef ? "coach-reply refusal stack-sm" : "coach-reply stack-sm");
  box.innerHTML = `
    <div class="${cls}" role="${isEm ? "alert" : "status"}">
      ${isEm ? `<strong>${window.iconSvg("shield-alert", 18)} ${escapeHtml(t("health.coach_emergency_title"))}</strong>` : (isRef ? `<strong>${window.iconSvg("alert-triangle", 18)} ${escapeHtml(t("health.coach_refusal_tag"))}</strong>` : "")}
      <p class="body-txt" style="color:inherit;">${escapeHtml(res.reply || "")}</p>
      <div class="row-gap wrap">
        ${isEm ? `<a class="btn btn-emergency" href="tel:112">${window.iconSvg("phone", 20)} ${escapeHtml(t("help.call_112"))}</a>` : ""}
        <button class="btn btn-secondary" onclick="speakCoachReply()" type="button">${window.iconSvg("volume", 18)} ${escapeHtml(t("action.listen"))}</button>
      </div>
    </div>`;
}

// Meals, meal types, barcode, camera, voice, reset
function setMealType(mt) {
  currentMealType = mt;
  document.querySelectorAll("#p-meal-type-chips .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.getAttribute("data-meal-type") === mt);
  });
}
function analyzeBarcode(e) {
  e.preventDefault();
  const code = document.getElementById("barcode-input").value.trim();
  if (code) analyzeFood({ barcode: code });
}
function confirmResetMeals() {
  openConfirm(t("meals.reset_confirm"), async () => {
    await apiFetch("/api/clear-today", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
    showToast(t("toast.saved"));
    await refreshAll();
  }, t("action.reset"));
}
function startVoiceMealInput() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) { showToast(t("toast.voice_err")); return; }
  const rec = new SR();
  rec.lang = window.AM_I18N.getLang() === "hi" ? "hi-IN" : "en-IN";
  rec.onresult = (ev) => { const txt = ev.results[0][0].transcript; document.getElementById("describe-meal-input").value = txt; analyzeFood({ dish_name: txt }); };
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
  } catch (_) { showToast(t("toast.cam_err")); }
}
function stopCamera() {
  if (cameraStream) { cameraStream.getTracks().forEach((x) => x.stop()); cameraStream = null; }
  document.getElementById("camera-video").style.display = "none";
  document.getElementById("btn-snap-photo").style.display = "none";
  document.getElementById("btn-start-camera").style.display = "inline-flex";
}
function snapPhoto() {
  const v = document.getElementById("camera-video"), cv = document.createElement("canvas");
  cv.width = v.videoWidth || 640; cv.height = v.videoHeight || 480;
  cv.getContext("2d").drawImage(v, 0, 0, cv.width, cv.height);
  const b64 = cv.toDataURL("image/jpeg", 0.85);
  stopCamera();
  const img = document.getElementById("preview-img");
  img.src = b64; img.style.display = "block";
  analyzeFood({ image_base64: b64 });
}
function handleFileUpload(ev) {
  const f = ev.target.files[0]; if (!f) return;
  const rd = new FileReader();
  rd.onload = (e) => {
    const img = document.getElementById("preview-img");
    img.src = e.target.result; img.style.display = "block";
    document.getElementById("camera-preview-wrap").style.display = "block";
    analyzeFood({ image_base64: e.target.result, dish_name: f.name });
  };
  rd.readAsDataURL(f);
}
function analyzeDescribedMeal(e) { e.preventDefault(); const v = document.getElementById("describe-meal-input").value.trim(); if (v) analyzeFood({ dish_name: v }); }
async function analyzeFood(extra) {
  const card = document.getElementById("analysis-result-card");
  card.style.display = "flex";
  card.innerHTML = `<p class="muted-txt">...</p>`;
  currentAnalysis = await apiFetch("/api/analyze-food", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, meal_type: currentMealType, ...extra }) });
  renderAnalysisResult(currentAnalysis);
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });
}
function renderAnalysisResult(a) {
  const isHi = window.AM_I18N.getLang() === "hi";
  const mp = dash && dash.assigned_meal_plan;
  if (a.retry_required || a.not_found) {
    const msg = isHi ? (a.message_hi || (a.health_notes_hi || [])[0] || "कृपया साफ़ फ़ोटो दोबारा लें या भोजन का नाम लिखें।") : (a.message_en || (a.health_notes_en || [])[0] || "Please retake a clearer photo or type the dish name.");
    document.getElementById("analysis-result-card").innerHTML = `
      ${mp ? `<span class="meta-txt">${escapeHtml(isHi ? mp.plan_name_hi : mp.plan_name_en)}</span>` : ""}
      <div class="row-between wrap">
        <h3 class="card-title">${escapeHtml(isHi ? (a.dish_name_hi || "दोबारा प्रयास करें") : (a.dish_name_en || "Please try again"))}</h3>
      </div>
      <div class="row-gap wrap">${statusBadgeHtml("watch", isHi ? "स्पष्ट नहीं" : "Needs retry")}</div>
      <p class="body-txt">${escapeHtml(msg)}</p>
      <div class="disclaimer-bar">${window.iconSvg("alert-circle", 18)}<span>${escapeHtml(isHi ? (a.disclaimer_hi || t("disclaimer")) : (a.disclaimer_en || t("disclaimer")))}</span></div>`;
    return;
  }
  const tot = a.totals || {};
  const giKind = a.glycemic_impact === "low" ? "good" : (a.glycemic_impact === "moderate" ? "watch" : "urgent");
  const giLbl = a.glycemic_impact === "low" ? t("meals.gi_low") : (a.glycemic_impact === "moderate" ? t("meals.gi_moderate") : t("meals.gi_high"));
  const notes = (isHi ? a.health_notes_hi : a.health_notes_en) || [];
  document.getElementById("analysis-result-card").innerHTML = `
    ${mp ? `<span class="meta-txt">${escapeHtml(isHi ? mp.plan_name_hi : mp.plan_name_en)}</span>` : ""}
    <div class="row-between wrap">
      <h3 class="card-title">${escapeHtml(isHi ? a.dish_name_hi : a.dish_name_en)}</h3>
      <button class="btn btn-secondary" onclick="speakMealResult()" type="button">${window.iconSvg("volume", 18)} ${escapeHtml(t("action.listen"))}</button>
    </div>
    <div class="row-gap wrap">
      ${statusBadgeHtml(giKind, giLbl)}
      <span class="badge badge-neem">${escapeHtml(t("meals.quality_score", { score: a.food_quality_score || 0 }))}</span>
      <span class="badge badge-neutral">${escapeHtml(sourceLabel(a.data_source))}</span>
    </div>
    <div class="macro-grid">
      <div class="macro-tile"><strong>${Math.round(tot.calories || 0)}</strong><span>${escapeHtml(t("meals.calories"))}</span></div>
      <div class="macro-tile"><strong>${tot.protein || 0}${escapeHtml(t("meals.g"))}</strong><span>${escapeHtml(t("meals.protein"))}</span></div>
      <div class="macro-tile"><strong>${tot.calcium || 0}${escapeHtml(t("meals.mg"))}</strong><span>${escapeHtml(t("meals.calcium"))}</span></div>
      <div class="macro-tile"><strong>${tot.fiber || 0}${escapeHtml(t("meals.g"))}</strong><span>${escapeHtml(t("meals.fiber"))}</span></div>
      <div class="macro-tile"><strong>${tot.sodium || 0}${escapeHtml(t("meals.mg"))}</strong><span>${escapeHtml(t("meals.sodium"))}</span></div>
    </div>
    <div class="stack-sm">
      <span class="meta-txt">${escapeHtml(t("meals.glucose_curve"))}</span>
      <div class="chart-box compact">${buildAreaSvg(a.glucose_curve || [], "var(--neem)", "res-gc", 220)}</div>
    </div>
    ${notes.length ? `<p class="body-txt">${escapeHtml(notes[0])}</p>` : ""}
    <div class="disclaimer-bar">${window.iconSvg("alert-circle", 18)}<span>${escapeHtml(isHi ? (a.disclaimer_hi || t("disclaimer")) : (a.disclaimer_en || t("disclaimer")))}</span></div>
    <button class="btn btn-primary btn-lg btn-full" onclick="logCurrentAnalysis()" type="button">${window.iconSvg("check", 20)} ${escapeHtml(t("action.add_diary"))}</button>`;
}
async function logCurrentAnalysis() {
  if (!currentAnalysis) return;
  await apiFetch("/api/log-meal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, ...currentAnalysis }) });
  showToast(t("toast.meal_ok"));
  await refreshAll();
}
async function logRecMeal(enc) {
  const r = JSON.parse(decodeURIComponent(enc));
  await apiFetch("/api/log-meal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, meal_type: currentMealType || "dinner", dish_name_en: r.title_en, dish_name_hi: r.title_hi, totals: { calories: r.calories, protein: 16.5, carbs: 28, fat: 6, fiber: 6.5, calcium: 260, sodium: 180, potassium: 300 }, health_notes_en: [r.why_for_you_en], health_notes_hi: [r.why_for_you_hi], food_quality_score: 91, glycemic_impact: "low", data_source: "manual" }) });
  showToast(t("toast.meal_ok"));
  await refreshAll();
}
async function deleteMeal(id) { await apiFetch(`/api/meal/${id}`, { method: "DELETE" }); await refreshAll(); }

// Exercise & Timer (with Halfway + Last 10s spoken cues)
async function logWorkout(exId) {
  await apiFetch("/api/log-workout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, exercise_id: exId }) });
  showToast(t("toast.ex_ok"));
  await refreshAll();
}
function findParentExercise(exId) {
  const assigned = (dash && dash.assigned_fitness_plan && dash.assigned_fitness_plan.exercises) || [];
  const inPlan = assigned.find((e) => e.id === exId);
  if (inPlan) return inPlan;
  return ((dash && dash.exercises) || []).find((e) => e.id === exId) || null;
}
function openTimer(exId) {
  const ex = findParentExercise(exId); if (!ex) return;
  timerEx = ex;
  const isHi = window.AM_I18N.getLang() === "hi";
  setText("timer-title", isHi ? ex.name_hi : ex.name_en);
  setText("timer-sub", isHi ? ex.duration_hi : ex.duration_en);
  const tImg = document.getElementById("timer-img");
  if (tImg) {
    if (ex.image_file) { tImg.src = ex.image_file; tImg.alt = isHi ? (ex.name_hi || ex.name_en) : ex.name_en; tImg.style.display = "block"; }
    else { tImg.style.display = "none"; tImg.src = ""; }
  }
  const tMus = document.getElementById("timer-muscles");
  const musTxt = isHi ? (ex.target_muscles_hi || ex.target_muscles_en || "") : (ex.target_muscles_en || ex.target_muscles_hi || "");
  if (tMus) {
    if (musTxt) { tMus.textContent = musTxt; tMus.style.display = "inline-flex"; }
    else { tMus.style.display = "none"; }
  }
  timerTotal = ex.timer_seconds || 60;
  timerLeft = timerTotal;
  timerHalfSpoken = false;
  timerRunning = true;
  updateTimerDisplay();
  setText("btn-timer-toggle", t("action.pause"));
  const cap = document.getElementById("timer-caption");
  if (cap) { cap.textContent = ""; cap.style.display = "none"; }
  openModal("timer-modal");
  speakExercise(ex.id);
  clearInterval(timerInterval);
  timerInterval = setInterval(() => {
    if (!timerRunning) return;
    timerLeft -= 1;
    updateTimerDisplay();
    if (!timerHalfSpoken && timerTotal >= 20 && timerLeft === Math.floor(timerTotal / 2)) {
      timerHalfSpoken = true;
      speakText(t("move.halfway"));
    }
    if (timerLeft === 10) speakText(t("move.last_10"));
    if (timerLeft <= 0) finishTimedExercise();
  }, 1000);
}
function updateTimerDisplay() { setText("timer-display", `${String(Math.floor(timerLeft / 60)).padStart(2, "0")}:${String(timerLeft % 60).padStart(2, "0")}`); }
function toggleTimer() {
  timerRunning = !timerRunning;
  setText("btn-timer-toggle", timerRunning ? t("action.pause") : t("action.resume"));
  if (!timerRunning) stopAllSpeech();
}
async function finishTimedExercise() { const ex = timerEx; closeTimer(); if (ex) await logWorkout(ex.id); }
function closeTimer() { clearInterval(timerInterval); timerRunning = false; stopAllSpeech(); closeModal("timer-modal"); }

// Invites, Approvals, Alerts, Plans, Privacy, Wearable, CSV
async function generateInviteLink() {
  try {
    const res = await apiFetch("/api/family/invites", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role: "parent" }) });
    lastGeneratedInvite = res;
    document.getElementById("generated-invite-box").style.display = "block";
    setText("generated-invite-code", res.code);
    setText("generated-invite-exp", t("care.invite_exp", { ts: window.AM_I18N.formatDateTimeIN(res.expires_at) }));
    showToast(t("toast.invite_ok"));
  } catch (err) { showToast(err.message); }
}
function copyGeneratedInvite(mode) {
  const val = mode === "link" ? `${window.location.origin}${lastGeneratedInvite.invite_url}` : lastGeneratedInvite.code;
  if (navigator.clipboard && val) navigator.clipboard.writeText(val).catch(() => {});
  showToast(t("toast.copied"));
}
async function loadPendingApprovals() {
  const res = await apiFetch("/api/family/invites");
  const pending = res.pending_approvals || [];
  const card = document.getElementById("pending-approvals-card");
  if (!pending.length) { card.style.display = "none"; return; }
  card.style.display = "block";
  document.getElementById("pending-approvals-list").innerHTML = pending.map((p) => `
    <div class="list-row">
      <div><strong>${escapeHtml(p.full_name)}</strong><div class="meta-txt">${escapeHtml(p.email)}</div></div>
      <div class="row-gap">
        <button class="btn btn-primary" onclick="decideApproval(${p.id}, 'approve')" type="button">${escapeHtml(t("care.approve"))}</button>
        <button class="btn btn-danger" onclick="decideApproval(${p.id}, 'reject')" type="button">${escapeHtml(t("care.reject"))}</button>
      </div>
    </div>`).join("");
}
async function decideApproval(uid, decision) {
  await apiFetch(`/api/family/approvals/${uid}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision }) });
  showToast(t("toast.saved"));
  await refreshAll();
}
async function resolveCareAlert(aid, action) {
  await apiFetch(`/api/alerts/${aid}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action }) });
  showToast(t("toast.saved"));
  await refreshAll();
}
async function saveAssignedMealPlan() {
  try {
    const n = document.getElementById("meal-caregiver-note").value.trim();
    const payload = {
      plan_id: (mealDraft && mealDraft.plan_id) || selectedMealPlanId,
      plan_name_en: mealDraft ? mealDraft.plan_name_en : undefined,
      plan_name_hi: mealDraft ? mealDraft.plan_name_hi : undefined,
      slots: mealDraft ? mealDraft.slots : undefined,
      caregiver_note_en: n, caregiver_note_hi: n,
      clinician_confirmed: document.getElementById("meal-clinician-confirm").checked,
    };
    await apiFetch(`/api/member/${activeMemberId}/meal-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    planDraftMemberId = null;
    showToast(t("toast.plan_ok"));
    await refreshAll();
  } catch (err) { showToast(err.message); }
}
async function saveAssignedFitnessPlan() {
  try {
    const n = document.getElementById("fitness-caregiver-note").value.trim();
    const keepIds = new Set((fitnessDraft && fitnessDraft.exercise_ids) || []);
    const survivingCustom = fitnessDraft
      ? (fitnessDraft.custom_exercises || []).filter((c) => c && keepIds.has(c.id))
      : [];
    const payload = {
      plan_id: (fitnessDraft && fitnessDraft.plan_id) || selectedFitnessPlanId,
      plan_name_en: fitnessDraft ? fitnessDraft.plan_name_en : undefined,
      plan_name_hi: fitnessDraft ? fitnessDraft.plan_name_hi : undefined,
      exercise_ids: fitnessDraft ? fitnessDraft.exercise_ids : undefined,
      custom_exercises: survivingCustom,
      caregiver_note_en: n, caregiver_note_hi: n,
      clinician_confirmed: document.getElementById("fitness-clinician-confirm").checked,
    };
    await apiFetch(`/api/member/${activeMemberId}/fitness-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    planDraftMemberId = null;
    showToast(t("toast.plan_ok"));
    await refreshAll();
  } catch (err) { showToast(err.message); }
}
async function saveAlertThresholds() {
  try {
    await apiFetch(`/api/member/${activeMemberId}/thresholds`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ bp_sys_urgent: +document.getElementById("th-bp-sys").value, bp_dia_urgent: +document.getElementById("th-bp-dia").value, sugar_low_urgent: +document.getElementById("th-sg-low").value, sugar_high_urgent: +document.getElementById("th-sg-high").value, spo2_low_urgent: +document.getElementById("th-spo2").value, clinician_confirmed: document.getElementById("th-clinician-confirm").checked }) });
    showToast(t("toast.saved"));
    await refreshAll();
  } catch (err) { showToast(err.message); }
}
async function submitAddParent(e) {
  e.preventDefault();
  const activity_level = (document.getElementById("new-p-activity") && document.getElementById("new-p-activity").value) || "light";
  await apiFetch("/api/family/members", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: document.getElementById("new-p-name").value, age: +document.getElementById("new-p-age").value, sex: document.getElementById("new-p-sex").value, activity_level }) });
  closeModal("add-parent-modal");
  showToast(t("toast.parent_added"));
  await refreshAll();
}
async function openNativeHealthSettings() {
  try {
    if (window.AM_NATIVE_HEALTH) await window.AM_NATIVE_HEALTH.openHealthSettings();
  } catch (err) {
    showToast(err.message);
  }
}
async function syncWearable() {
  try {
    if (window.AM_NATIVE_HEALTH && window.AM_NATIVE_HEALTH.isNative()) {
      const isHi = window.AM_I18N.getLang() === "hi";
      setText("p-wearable-status", isHi ? "हेल्थ कनेक्ट से रीडिंग लाई जा रही हैं…" : "Reading data from Health Connect…");
      const res = await window.AM_NATIVE_HEALTH.connectAndSync({ memberId: activeMemberId, authToken });
      const msg = isHi ? (res.message_hi || res.message_en) : (res.message_en || res.message_hi);
      setText("p-wearable-status", msg || "");
      showToast(msg || t("toast.saved"));
      await refreshAll();
      return;
    }
    const res = await apiFetch("/api/wearable-sync", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
    const msg = window.AM_I18N.getLang() === "hi" ? (res.message_hi || res.source) : (res.message_en || res.source);
    setText("p-wearable-status", msg || "");
    showToast(msg || t("toast.saved"));
    await refreshAll();
  } catch (err) {
    setText("p-wearable-status", err.message || "");
    showToast(err.message);
  }
}
async function exportHealthCsv() {
  try {
    const res = await fetch(`${API_BASE}/api/export/health.csv?member_id=${activeMemberId || ""}`, {
      headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
    });
    if (res.ok) {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await res.blob());
      a.download = `aarogyamitr-health-${activeMemberId || "export"}.csv`;
      a.click();
      showToast(t("toast.saved"));
      return;
    }
  } catch (_) {}
  const safe = (v) => {
    const s = v == null ? "" : String(v);
    const neutralized = /^[=+\-@\t\r]/.test(s) ? "'" + s : s;
    return `"${neutralized.replace(/"/g, '""')}"`;
  };
  const rows = [["Date", "SleepHrs", "Recovery", "Strain", "Stress", "EnergyBank"], ...(dash.history_7d || []).map((d) => [window.AM_I18N.formatDateIN(d.date), d.sleep_hours, d.recovery_score, d.strain_score, d.stress_score, d.energy_bank])];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff" + rows.map((r) => r.map(safe).join(",")).join("\n")], { type: "text/csv;charset=utf-8" }));
  a.download = `${dash.profile.name}-health.csv`;
  a.click();
  showToast(t("toast.saved"));
}
async function saveProfile(e) {
  e.preventDefault();
  const ailments = [...document.querySelectorAll("#ailments-chips input:checked")].map((c) => c.value);
  const activity_level = (document.getElementById("prof-activity") && document.getElementById("prof-activity").value) || "light";
  const dietary_preference = (document.getElementById("prof-diet") && document.getElementById("prof-diet").value) || "vegetarian";
  const glucose_unit = (document.getElementById("prof-glucose-unit") && document.getElementById("prof-glucose-unit").value) || "mg_dl";
  const regional_cuisine = (document.getElementById("prof-cuisine") && document.getElementById("prof-cuisine").value.trim()) || "";
  const food_allergies = (document.getElementById("prof-allergies") && document.getElementById("prof-allergies").value.trim()) || "";
  const mobility_limits = (document.getElementById("prof-mobility") && document.getElementById("prof-mobility").value.trim()) || "";
  try {
    await apiFetch("/api/profile", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        name: document.getElementById("prof-name").value,
        age: +document.getElementById("prof-age").value,
        sex: document.getElementById("prof-sex").value,
        activity_level, dietary_preference, glucose_unit,
        regional_cuisine, food_allergies, mobility_limits,
        weight_kg: +document.getElementById("prof-weight").value,
        height_cm: +document.getElementById("prof-height").value,
        sleep_goal_hours: +document.getElementById("prof-sleep").value,
        ailments,
      }),
    });
    showToast(t("toast.saved"));
    await refreshAll();
  } catch (err) { showToast(err.message); }
}
async function loadPrivacySettings() {
  if (!activeMemberId) return;
  const res = await apiFetch(`/api/privacy/settings?member_id=${activeMemberId}`);
  const sp = res.sharing_prefs || {};
  [["priv-share-meds", sp.share_medicines], ["priv-share-meals", sp.share_meals], ["priv-share-vitals", sp.share_vitals], ["priv-share-mood", sp.share_mood]].forEach(([id, v]) => {
    const el = document.getElementById(id); if (el) el.checked = Boolean(v);
  });
  document.getElementById("privacy-caregivers-list").innerHTML = (res.caregivers || []).length
    ? res.caregivers.map((c) => `<div class="list-row"><strong>${escapeHtml(c.full_name)}</strong><span class="meta-txt">${escapeHtml(c.email)}</span></div>`).join("")
    : `<p class="muted-txt">${escapeHtml(t("me.no_caregivers"))}</p>`;
  document.getElementById("privacy-access-log").innerHTML = (res.access_logs || []).length
    ? res.access_logs.slice(0, 10).map((l) => `<div class="list-row"><span>${escapeHtml(l.viewer_name)} ${escapeHtml(l.action)}</span><span class="meta-txt">${escapeHtml(window.AM_I18N.formatDateTimeIN(l.viewed_at))}</span></div>`).join("")
    : `<p class="muted-txt">${escapeHtml(t("me.no_logs"))}</p>`;
}
async function saveSharingPrefs() {
  const rec = document.getElementById("priv-share-records");
  const cal = document.getElementById("priv-share-calls");
  await apiFetch("/api/privacy/sharing", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      member_id: activeMemberId,
      share_medicines: document.getElementById("priv-share-meds").checked,
      share_meals: document.getElementById("priv-share-meals").checked,
      share_vitals: document.getElementById("priv-share-vitals").checked,
      share_mood: document.getElementById("priv-share-mood").checked,
      share_records: rec ? rec.checked : true,
      share_call_notes: cal ? cal.checked : true,
    }),
  });
  showToast(t("toast.saved"));
}

// ---------- Spec 1 Phase 6: Offline Banner & Queued Writes ----------
function getOfflineQueue() {
  try { return JSON.parse(localStorage.getItem("aarogya_offline_queue") || "[]"); } catch (_) { return []; }
}
function setOfflineQueue(q) {
  try { localStorage.setItem("aarogya_offline_queue", JSON.stringify(q.slice(-30))); } catch (_) {}
  updateOfflineBanner();
}
function queueOfflineWrite(path, body) {
  const q = getOfflineQueue();
  q.push({ path, body, queued_at: new Date().toISOString() });
  setOfflineQueue(q);
  showToast(t("offline.queued"));
}
function updateOfflineBanner() {
  const el = document.getElementById("offline-banner");
  const txt = document.getElementById("offline-banner-txt");
  if (!el) return;
  const qLen = getOfflineQueue().length;
  if (!navigator.onLine) {
    el.style.display = "flex";
    if (txt) txt.textContent = qLen ? `${t("offline.banner")} (${qLen} queued)` : t("offline.banner");
  } else {
    el.style.display = "none";
  }
}
async function flushOfflineQueue() {
  if (!navigator.onLine || !authToken) return;
  const q = getOfflineQueue();
  if (!q.length) return;
  const remaining = [];
  for (const item of q) {
    try {
      await apiFetch(item.path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(item.body) });
    } catch (_) {
      remaining.push(item);
    }
  }
  setOfflineQueue(remaining);
  if (remaining.length < q.length) {
    showToast(t("offline.synced"));
    await refreshAll();
  }
}
window.addEventListener("offline", updateOfflineBanner);
window.addEventListener("online", () => { updateOfflineBanner(); flushOfflineQueue().catch(() => {}); });
document.addEventListener("DOMContentLoaded", updateOfflineBanner);
function confirmRevokeAccess() {
  openConfirm(t("confirm.revoke_msg"), async () => {
    await apiFetch("/api/privacy/revoke", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
    showToast(t("toast.saved"));
    await loadPrivacySettings();
  }, t("confirm.revoke_btn"));
}
async function exportMyData() {
  const res = await fetch(`${API_BASE}/api/privacy/export?member_id=${activeMemberId || ""}`, { headers: authToken ? { Authorization: `Bearer ${authToken}` } : {} });
  if (!res.ok) { showToast("Export failed"); return; }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = `aarogyamitr-data-${activeMemberId}.json`;
  a.click();
}
function confirmDeleteMyData() {
  openConfirm(t("confirm.delete_msg"), async () => {
    try {
      await apiFetch("/api/privacy/delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirm: "DELETE" }) });
      await logoutUser();
    } catch (err) { showToast(err.message); }
  }, t("confirm.delete_btn"));
}

// Upgraded Voiceover Player (Free Neural2 MP3 when present + smart browser getVoices() fallback)
let audioMuted = localStorage.getItem("am_audio_muted") === "1";
let audioRate = parseFloat(localStorage.getItem("am_audio_rate") || "0.9") || 0.9;
let activeAudioEl = null;
let cachedVoices = [];

function _refreshVoices() {
  if (!("speechSynthesis" in window)) return [];
  cachedVoices = window.speechSynthesis.getVoices() || [];
  return cachedVoices;
}
if ("speechSynthesis" in window) {
  _refreshVoices();
  if ("onvoiceschanged" in window.speechSynthesis) {
    window.speechSynthesis.onvoiceschanged = _refreshVoices;
  }
}

function _pickBestVoice(langCode) {
  const list = cachedVoices.length ? cachedVoices : _refreshVoices();
  if (!list.length) return null;
  const target = langCode === "hi" ? "hi" : "en";
  const exact = list.filter((v) => (v.lang || "").toLowerCase().startsWith(target + "-in"));
  const natural = (arr) => arr.find((v) => /google|neural|natural|swara|madhur|neerja|heera|lekha/i.test(v.name || "")) || arr[0];
  if (exact.length) return natural(exact);
  const anyLang = list.filter((v) => (v.lang || "").toLowerCase().startsWith(target));
  return anyLang.length ? natural(anyLang) : null;
}

function stopAllSpeech() {
  if (activeAudioEl) {
    try { activeAudioEl.pause(); activeAudioEl.currentTime = 0; } catch (_) {}
    activeAudioEl = null;
  }
  if ("speechSynthesis" in window) {
    try { window.speechSynthesis.cancel(); } catch (_) {}
  }
}

function toggleAudioMute() {
  audioMuted = !audioMuted;
  localStorage.setItem("am_audio_muted", audioMuted ? "1" : "0");
  setText("btn-audio-mute", t(audioMuted ? "audio.unmute" : "audio.mute"));
  if (audioMuted) stopAllSpeech();
}

function toggleAudioSpeed() {
  audioRate = audioRate < 0.95 ? 1.0 : 0.8;
  localStorage.setItem("am_audio_rate", String(audioRate));
  setText("btn-audio-speed", `${audioRate.toFixed(1)}x`);
  if (activeAudioEl) activeAudioEl.playbackRate = audioRate;
}

function replayTimerExerciseAudio() {
  if (timerEx && timerEx.id) speakExercise(timerEx.id);
}

function _showTimerCaption(txt) {
  const cap = document.getElementById("timer-caption");
  if (!cap) return;
  if (!txt) { cap.textContent = ""; cap.style.display = "none"; return; }
  cap.textContent = txt;
  cap.style.display = "block";
}

function speakText(txt) {
  if (!txt) return;
  _showTimerCaption(txt);
  if (audioMuted || !("speechSynthesis" in window)) return;
  stopAllSpeech();
  const lang = window.AM_I18N.getLang() === "hi" ? "hi" : "en";
  const u = new SpeechSynthesisUtterance(txt);
  u.lang = lang === "hi" ? "hi-IN" : "en-IN";
  const v = _pickBestVoice(lang);
  if (v) u.voice = v;
  u.rate = audioRate;
  u.pitch = 1.0;
  window.speechSynthesis.speak(u);
}
function speakTodaySummary() {
  const greeting = document.getElementById("p-greeting").textContent;
  const msg = document.getElementById("p-ring-message").textContent;
  speakText(`${greeting}. ${msg}`);
}
function speakRecommendations() {
  if (!dash || !(dash.recommendations || []).length) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  speakText(dash.recommendations.map((r) => isHi ? r.title_hi : r.title_en).join(", "));
}
function speakMealResult() {
  if (!currentAnalysis) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  const notes = (isHi ? currentAnalysis.health_notes_hi : currentAnalysis.health_notes_en) || [];
  speakText(`${isHi ? currentAnalysis.dish_name_hi : currentAnalysis.dish_name_en}. ${notes[0] || ""}`);
}
function speakCoachReply() {
  if (lastCoachReply && lastCoachReply.reply) speakText(lastCoachReply.reply);
}
function speakExercise(exId) {
  const ex = findParentExercise(exId); if (!ex) return;
  const lang = window.AM_I18N.getLang() === "hi" ? "hi" : "en";
  const isHi = lang === "hi";
  const steps = (isHi ? ex.steps_hi : ex.steps_en) || [];
  const breath = isHi ? (ex.breathing_cue_hi || "") : (ex.breathing_cue_en || "");
  const prec = isHi ? (ex.precautions_hi || "") : (ex.precautions_en || "");
  const scriptTxt = [isHi ? ex.name_hi : ex.name_en, ...steps, breath, prec].filter(Boolean).join(". ");
  _showTimerCaption(scriptTxt);
  if (audioMuted) return;
  stopAllSpeech();
  const clipUrl = `/audio/${lang}/${encodeURIComponent(ex.voiceover_script_id || ex.id)}.mp3`;
  const a = new Audio(clipUrl);
  a.playbackRate = audioRate;
  activeAudioEl = a;
  a.play().catch(() => {
    if (activeAudioEl === a) activeAudioEl = null;
    speakText(scriptTxt);
  });
}
