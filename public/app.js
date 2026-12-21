// AarogyaMitr Phase 2 — Foundations (Warm Tokens, SVG Icons, Externalized i18n, Separate Role Shells)
// Preserves all Phase 1 trust, auth, consent, privacy & medical-safety guarantees.

const API_BASE = (window.APP_CONFIG && window.APP_CONFIG.API_BASE) || "";
let authToken = localStorage.getItem("aarogya_token") || "";
let currentTheme = localStorage.getItem("aarogya_theme") || "light";
let currentTextSize = localStorage.getItem("aarogya_text_size") || "normal";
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
let checkinMood = 4;
let checkinPain = 2;
let selectedMealPlanId = "diabetic_low_gi";
let selectedFitnessPlanId = "joint_knee_care";
let lastGeneratedInvite = { code: "", invite_url: "" };
let lastFocusedEl = null;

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
  const savedLang = localStorage.getItem("aarogya_lang") || "en";
  await window.AM_I18N.init(savedLang);
  const demoFlag = isDemoUrl();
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
}

// ---------- Navigation ----------
function switchParentTab(tab) {
  document.querySelectorAll("#shell-parent .tab-pane").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll("#parent-bottom-nav .nav-btn").forEach((b) => b.classList.remove("active"));
  const pane = document.getElementById(`p-tab-${tab}`);
  const btn = document.getElementById(`pnav-${tab}`);
  if (pane) pane.classList.add("active");
  if (btn) btn.classList.add("active");
  if (tab !== "meals" && cameraStream) stopCamera();
  window.scrollTo({ top: 0 });
}

function switchCaregiverTab(tab) {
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
  } catch (err) { showToast(err.message); }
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
    await bootstrapApp();
  } catch (err) { showToast(err.message); }
}

async function logoutUser() {
  try { if (authToken) await apiFetch("/api/auth/logout", { method: "POST" }); } catch (_) {}
  authToken = ""; currentUser = null; activeMemberId = null; familyOverview = null; dash = null;
  localStorage.removeItem("aarogya_token");
  showView("auth");
}

// ---------- Parent Shell Rendering ----------
function statusBadgeHtml(kind, label) {
  const icon = kind === "good" ? "check-circle" : (kind === "watch" ? "alert-triangle" : "shield-alert");
  const cls = kind === "good" ? "badge-good" : (kind === "watch" ? "badge-watch" : "badge-urgent");
  return `<span class="badge ${cls}">${window.iconSvg(icon, 16)} ${escapeHtml(label)}</span>`;
}

function renderParentShell() {
  const isHi = window.AM_I18N.getLang() === "hi";
  const p = dash.profile;
  const mp = dash.assigned_meal_plan;
  const fp = dash.assigned_fitness_plan;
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
    </div>
  `;

  // Plain explainable status (never a percentage)
  const hasUrgent = (dash.urgent_alerts || []).length > 0;
  const statusKind = hasUrgent ? "urgent" : (dash.has_metrics_today && dash.systems.recovery.zone === "yellow" ? "watch" : "good");
  const statusTxt = hasUrgent ? t("status.urgent") : (statusKind === "watch" ? t("status.watch") : t("status.good"));
  document.getElementById("p-status-badge").innerHTML = statusBadgeHtml(statusKind, statusTxt);
  const ringMsg = doneCount === 0 ? t("ring.msg.0") : (doneCount === totalCount ? t("ring.msg.done") : t("ring.msg.partial", { left: totalCount - doneCount }));
  setText("p-ring-message", ringMsg);

  // Urgent alert banner on Today
  document.getElementById("p-urgent-banner-slot").innerHTML = (dash.urgent_alerts || []).map((u) => `
    <div class="urgent-box stack-sm" role="alert">
      <strong>${window.iconSvg("shield-alert", 18)} ${escapeHtml(t("status.urgent"))}</strong>
      <p>${escapeHtml(isHi ? u.message_hi : u.message_en)}</p>
      <a class="btn btn-emergency btn-full" href="tel:112">${window.iconSvg("phone", 20)} ${escapeHtml(t("help.call_112"))}</a>
    </div>
  `).join("");

  // 4 Simple Task Rows (72px tall)
  const mealMeta = mp ? `${mp.completed_count}/${mp.total_count} ${t("task.done")}` : (dash.meals.length ? `${dash.meals.length} ${t("task.done")}` : t("task.todo"));
  const exMeta = fp ? `${fp.completed_count}/${fp.total_count} ${t("task.done")}` : (dash.workouts.length ? `${dash.workouts.length} ${t("task.done")}` : t("task.todo"));
  const rows = [
    { icon: "pill", title: t("task.medicines"), meta: medsDone ? t("action.taken_done") : t("action.taken"), done: medsDone, action: "toggleMedicine()" },
    { icon: "utensils", title: t("task.meals"), meta: mealMeta, done: mealsDone, action: "switchParentTab('meals')" },
    { icon: "footprints", title: t("task.exercise"), meta: exMeta, done: exDone, action: "switchParentTab('move')" },
    { icon: "smile", title: t("task.checkin"), meta: checkinDone ? t("task.done") : t("task.todo"), done: checkinDone, action: "openCheckinModal()" },
  ];
  document.getElementById("p-task-rows").innerHTML = rows.map((row) => `
    <button class="task-row ${row.done ? 'done' : ''}" type="button" onclick="${row.action}">
      <span class="task-icon">${window.iconSvg(row.done ? "check" : row.icon, 24)}</span>
      <span class="task-body">
        <span class="task-title">${escapeHtml(row.title)}</span>
        <span class="task-meta">${escapeHtml(row.meta)}</span>
      </span>
      <span aria-hidden="true">${window.iconSvg("chevron-right", 22)}</span>
    </button>
  `).join("");

  // Call Family button
  const famName = (mp && mp.assigned_by_name) || (fp && fp.assigned_by_name) || familyOverview.family_name || "family";
  setText("p-call-family-lbl", t("action.call", { name: famName }));
  document.getElementById("p-call-family-btn").setAttribute("href", "tel:");

  // Meals tab
  const topRec = (dash.recommendations || [])[0];
  document.getElementById("p-next-meal-suggestion").innerHTML = topRec ? `
    <div class="card stack-sm" style="border-color:var(--neem);">
      <span class="badge badge-neem" style="align-self:flex-start;">${window.iconSvg("utensils", 15)} ${escapeHtml(t("meals.next_suggestion"))}</span>
      <strong class="card-title">${escapeHtml(isHi ? topRec.title_hi : topRec.title_en)}</strong>
      <p class="muted-txt">${escapeHtml(isHi ? topRec.portion_hi : topRec.portion_en)} · ${escapeHtml(isHi ? topRec.why_for_you_hi : topRec.why_for_you_en)}</p>
      <button class="btn btn-soft" onclick="logRecMeal('${encodeURIComponent(JSON.stringify(topRec))}')" type="button">${window.iconSvg("check", 18)} ${escapeHtml(t("action.add_diary"))}</button>
    </div>
  ` : "";

  document.getElementById("p-meals-plan-list").innerHTML = mp ? Object.values(mp.slots).map((s) => `
    <div class="list-row">
      <div style="flex:1;min-width:0;">
        <strong>${escapeHtml(isHi ? s.name_hi : s.name_en)}</strong>
        <div class="meta-txt">${escapeHtml(t(`meals.${s.slot_key}`))} · ${escapeHtml(s.time)}</div>
      </div>
      ${s.completed ? statusBadgeHtml("good", t("task.done")) : `<button class="btn btn-primary" onclick="completePlanMeal('${escapeHtml(s.slot_key)}')" type="button">${escapeHtml(t("meals.i_ate_this"))}</button>`}
    </div>
  `).join("") : `<p class="muted-txt">${escapeHtml(t("meals.none_logged"))}</p>`;

  document.getElementById("p-presets-grid").innerHTML = presets.map((pr) => `
    <button class="preset-card" type="button" onclick="analyzeFood({food_id:'${escapeHtml(pr.id)}'})">
      <img src="${escapeHtml(pr.image)}" alt="${escapeHtml(isHi ? pr.name_hi : pr.name_en)}" loading="lazy">
      <div class="preset-card-body"><strong>${escapeHtml(isHi ? pr.name_hi : pr.name_en)}</strong></div>
    </button>
  `).join("");

  document.getElementById("p-packaged-wrap").innerHTML = packagedFoods.map((pf) => `
    <button class="btn btn-secondary btn-full" style="justify-content:space-between;" type="button" onclick="analyzeFood({barcode:'${escapeHtml(pf.barcode)}'})">
      <span>${escapeHtml(isHi ? pf.name_hi : pf.name_en)}</span>
      <span class="meta-txt">${escapeHtml(pf.brand)}</span>
    </button>
  `).join("");

  document.getElementById("p-meals-logged-list").innerHTML = dash.meals.length ? dash.meals.map((m) => `
    <div class="list-row">
      <div><strong>${escapeHtml(isHi ? m.dish_name_hi : m.dish_name_en)}</strong><div class="meta-txt">${escapeHtml(sourceLabel(m.data_source))}</div></div>
      <button class="btn btn-secondary" onclick="deleteMeal(${m.id})" type="button">${escapeHtml(t("action.remove"))}</button>
    </div>
  `).join("") : `<p class="muted-txt">${escapeHtml(t("meals.none_logged"))}</p>`;

  // Move tab (gentle intensity labels — zero athlete strain %)
  const exList = (fp && fp.exercises && fp.exercises.length) ? fp.exercises : (dash.exercises || []).slice(0, 3);
  document.getElementById("p-exercise-list").innerHTML = exList.map((ex) => `
    <article class="ex-card">
      <img src="${escapeHtml(ex.image_file)}" alt="${escapeHtml(isHi ? ex.name_hi : ex.name_en)}">
      <div class="ex-card-body">
        <div class="row-between wrap">
          <h2 class="card-title">${escapeHtml(isHi ? ex.name_hi : ex.name_en)}</h2>
          <span class="badge ${ex.workout_type === 'cardio' ? 'badge-watch' : 'badge-good'}">${escapeHtml(ex.workout_type === "cardio" ? t("move.intensity_moderate") : t("move.intensity_gentle"))}</span>
        </div>
        <p class="muted-txt">${escapeHtml(isHi ? ex.duration_hi : ex.duration_en)}</p>
        <ol class="ex-steps">${(isHi ? ex.steps_hi : ex.steps_en).map((s) => `<li>${escapeHtml(s)}</li>`).join("")}</ol>
        <div class="watch-box"><strong>${escapeHtml(t("move.precaution"))}:</strong> ${escapeHtml(isHi ? ex.precautions_hi : ex.precautions_en)}</div>
        <div class="row-gap wrap">
          <button class="btn btn-primary btn-lg" style="flex:1;" onclick="openTimer('${escapeHtml(ex.id)}')" type="button">${window.iconSvg("play", 20)} ${escapeHtml(t("action.start"))}</button>
          <button class="btn btn-soft btn-lg" onclick="logWorkout('${escapeHtml(ex.id)}')" type="button">${window.iconSvg("check", 20)} ${escapeHtml(t("action.complete"))}</button>
          <button class="btn btn-secondary" onclick="speakExercise('${escapeHtml(ex.id)}')" type="button" aria-label="${escapeHtml(t("action.listen"))}">${window.iconSvg("volume", 20)}</button>
        </div>
      </div>
    </article>
  `).join("");

  // Me tab profile form
  document.getElementById("prof-name").value = p.name;
  document.getElementById("prof-age").value = p.age;
  document.getElementById("prof-sex").value = p.sex;
  document.getElementById("prof-weight").value = p.weight_kg;
  document.getElementById("prof-height").value = p.height_cm;
  document.getElementById("prof-sleep").value = p.sleep_goal_hours;
  const aSet = new Set(p.ailments || []);
  const keys = ["diabetes", "joint_pain", "hypertension", "cholesterol", "osteoporosis", "thyroid", "acidity"];
  document.getElementById("ailments-chips").innerHTML = keys.map((k) => `
    <label class="chip-toggle ${aSet.has(k) ? 'active' : ''}" for="ail-${k}">
      <input type="checkbox" id="ail-${k}" value="${k}" ${aSet.has(k) ? "checked" : ""} class="sr-only" onchange="this.parentElement.classList.toggle('active', this.checked)">
      <span>${escapeHtml(t(`ailment.${k}`))}</span>
    </label>
  `).join("");
}

// ---------- Caregiver Shell Rendering ----------
function renderCaregiverShell() {
  const isHi = window.AM_I18N.getLang() === "hi";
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
          </div>
        `).join("")}
        <div class="row-gap wrap">
          <button class="btn btn-primary" onclick="openParentPlans(${m.id})" type="button">${escapeHtml(t("care.edit_plans"))}</button>
          <button class="btn btn-secondary" onclick="openParentTrends(${m.id})" type="button">${escapeHtml(t("care.view_trends"))}</button>
        </div>
      </div>
    `;
  }).join("");

  // Plans tab
  const activeCard = members.find((x) => x.id === activeMemberId) || members[0];
  if (activeCard) {
    selectedMealPlanId = selectedMealPlanId || (activeCard.assigned_meal_plan && activeCard.assigned_meal_plan.plan_id) || (templates.meal_plans[0] && templates.meal_plans[0].id);
    selectedFitnessPlanId = selectedFitnessPlanId || (activeCard.assigned_fitness_plan && activeCard.assigned_fitness_plan.plan_id) || (templates.fitness_plans[0] && templates.fitness_plans[0].id);
    const th = activeCard.alert_thresholds || {};
    document.getElementById("th-bp-sys").value = th.bp_sys_urgent || 180;
    document.getElementById("th-bp-dia").value = th.bp_dia_urgent || 120;
    document.getElementById("th-sg-low").value = th.sugar_low_urgent || 70;
    document.getElementById("th-sg-high").value = th.sugar_high_urgent || 300;
    document.getElementById("th-spo2").value = th.spo2_low_urgent || 92;
    document.getElementById("th-clinician-confirm").checked = Boolean(th.clinician_confirmed);
  }
  renderPlanTemplates();

  // Trends tab
  const simBtn = document.getElementById("btn-sim-demo");
  if (simBtn) simBtn.style.display = dash.is_demo ? "inline-flex" : "none";
  setText("cg-trends-source-line", dash.is_demo ? t("care.source_demo") : t("care.source_manual"));
  const hm = dash.systems && dash.systems.health_monitor;
  document.getElementById("cg-trends-vitals").innerHTML = hm && hm.hidden
    ? `<p class="muted-txt">${escapeHtml(t("care.vitals_hidden"))}</p>`
    : (hm && hm.vitals && hm.vitals.length ? hm.vitals.map((hv) => `
      <div class="vital-tile">
        <div class="row-between"><span class="meta-txt">${escapeHtml(isHi ? hv.label_hi : hv.label_en)}</span><span class="badge badge-neutral">${escapeHtml(sourceLabel(hv.source))}</span></div>
        <strong>${escapeHtml(hv.value)}</strong>
        ${statusBadgeHtml(hv.status === "in_range" ? "good" : (hv.status === "watch" ? "watch" : "urgent"), t(hv.status === "in_range" ? "status.in_range" : (hv.status === "watch" ? "status.watch_short" : "status.alert")))}
      </div>
    `).join("") : `<p class="muted-txt">${escapeHtml(t("care.no_vitals"))}</p>`);

  document.getElementById("cg-trends-meals").innerHTML = dash.meals_hidden
    ? `<p class="muted-txt">${escapeHtml(t("care.meals_hidden"))}</p>`
    : (dash.meals && dash.meals.length ? dash.meals.map((m) => `
      <div class="list-row">
        <div><strong>${escapeHtml(isHi ? m.dish_name_hi : m.dish_name_en)}</strong><div class="meta-txt">${Math.round(m.calories)} ${escapeHtml(t("meals.cal"))} · ${escapeHtml(sourceLabel(m.data_source))}</div></div>
      </div>
    `).join("") : `<p class="muted-txt">${escapeHtml(t("meals.none_logged"))}</p>`);

  // Alerts tab
  const allUrgent = [];
  members.forEach((m) => (m.care_alerts || []).forEach((ua) => allUrgent.push({ member: m.profile.name, ...ua })));
  document.getElementById("cg-alerts-list").innerHTML = allUrgent.length ? allUrgent.map((ua) => `
    <div class="urgent-box stack-sm">
      <div class="row-between wrap"><strong>${window.iconSvg("shield-alert", 18)} ${escapeHtml(ua.member)} — ${escapeHtml(ua.metric_value)}</strong><span class="meta-txt">${escapeHtml(ua.created_at || "")}</span></div>
      <p>${escapeHtml(isHi ? ua.message_hi : ua.message_en)}</p>
      <div class="row-gap wrap">
        <button class="btn btn-secondary" onclick="resolveCareAlert(${ua.id}, 'resolve')" type="button">${escapeHtml(t("care.resolve"))}</button>
        <button class="btn btn-secondary" onclick="resolveCareAlert(${ua.id}, 'snooze')" type="button">${escapeHtml(t("care.snooze"))}</button>
      </div>
    </div>
  `).join("") : `<div class="card"><p class="body-txt">${window.iconSvg("check-circle", 18)} ${escapeHtml(t("care.no_alerts"))}</p></div>`;
}

async function onCaregiverParentChange(midStr) {
  activeMemberId = parseInt(midStr, 10);
  await refreshAll();
}
async function openParentPlans(mid) { activeMemberId = mid; await refreshAll(); switchCaregiverTab("plans"); }
async function openParentTrends(mid) { activeMemberId = mid; await refreshAll(); switchCaregiverTab("trends"); }

function setPlanSubTab(tab, btn) {
  document.querySelectorAll("#cg-plan-subtabs .seg-btn").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  document.getElementById("plan-meal-panel").style.display = tab === "meal" ? "flex" : "none";
  document.getElementById("plan-fitness-panel").style.display = tab === "fitness" ? "flex" : "none";
  document.getElementById("plan-thresholds-panel").style.display = tab === "thresholds" ? "flex" : "none";
}

function renderPlanTemplates() {
  const isHi = window.AM_I18N.getLang() === "hi";
  document.getElementById("meal-plan-templates-list").innerHTML = templates.meal_plans.map((p) => `
    <button type="button" class="tpl-card ${p.id === selectedMealPlanId ? 'selected' : ''}" onclick="selectedMealPlanId='${p.id}';renderPlanTemplates();">
      <strong>${escapeHtml(isHi ? p.name_hi : p.name_en)}</strong>
      <span>${escapeHtml(isHi ? p.focus_hi : p.focus_en)}</span>
      <span>${escapeHtml(isHi ? p.author_hi : p.author_en)} · ${escapeHtml(t("care.reviewed", { date: p.last_reviewed || "" }))} · ${escapeHtml(isHi ? p.who_for_hi : p.who_for_en)}</span>
    </button>
  `).join("");
  document.getElementById("fitness-plan-templates-list").innerHTML = templates.fitness_plans.map((p) => `
    <button type="button" class="tpl-card ${p.id === selectedFitnessPlanId ? 'selected' : ''}" onclick="selectedFitnessPlanId='${p.id}';renderPlanTemplates();">
      <strong>${escapeHtml(isHi ? p.name_hi : p.name_en)}</strong>
      <span>${escapeHtml(isHi ? p.focus_hi : p.focus_en)}</span>
      <span>${escapeHtml(isHi ? p.author_hi : p.author_en)} · ${escapeHtml(t("care.reviewed", { date: p.last_reviewed || "" }))} · ${escapeHtml(isHi ? p.who_for_hi : p.who_for_en)}</span>
    </button>
  `).join("");
}

// ---------- Actions ----------
async function toggleMedicine() {
  const res = await apiFetch("/api/journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, toggle_habit: "medicines_on_time" }) });
  showToast(res.habits && res.habits.medicines_on_time ? t("toast.med_ok") : t("toast.med_undo"));
  await refreshAll();
}
async function completePlanMeal(slotKey) {
  await apiFetch(`/api/member/${activeMemberId}/complete-plan-meal`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ slot_key: slotKey }) });
  showToast(t("toast.meal_ok"));
  await refreshAll();
}
async function logWater(delta) {
  const res = await apiFetch("/api/log-water", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, delta }) });
  setText("chk-water-val", res.water_glasses);
  showToast(t("toast.water_ok"));
  await refreshAll();
}
function openCheckinModal() {
  document.getElementById("chk-sleep").value = (dash.systems && dash.systems.sleep && dash.systems.sleep.hours) || 7;
  setText("chk-water-val", (dash.systems && dash.systems.nutrition_score && dash.systems.nutrition_score.water_glasses) || 0);
  renderCheckinChips();
  openModal("checkin-modal");
}
function renderCheckinChips() {
  document.getElementById("mood-chips").innerHTML = [1, 2, 3, 4, 5].map((n) => `<button type="button" class="chip-toggle ${n === checkinMood ? 'active' : ''}" onclick="checkinMood=${n};renderCheckinChips();">${n}</button>`).join("");
  document.getElementById("pain-chips").innerHTML = [1, 2, 3, 4, 5].map((n) => `<button type="button" class="chip-toggle ${n === checkinPain ? 'active' : ''}" onclick="checkinPain=${n};renderCheckinChips();">${n}</button>`).join("");
}
async function saveCheckin() {
  await apiFetch("/api/journal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, sleep_hours: +document.getElementById("chk-sleep").value, mood: checkinMood, joint_pain_level: checkinPain }) });
  closeModal("checkin-modal");
  showToast(t("toast.saved"));
  await refreshAll();
}
function openVitalsModal() { openModal("vitals-modal"); }
function openHelpModal() { openModal("help-modal"); }
function openAddParentModal() { openModal("add-parent-modal"); }

async function saveVitals(e) {
  e.preventDefault();
  const payload = { member_id: activeMemberId };
  [["vit-bp-sys", "bp_systolic"], ["vit-bp-dia", "bp_diastolic"], ["vit-fbs", "blood_sugar_fasting"], ["vit-ppbs", "blood_sugar_pp"], ["vit-rhr", "resting_hr"], ["vit-spo2", "spo2"]].forEach(([id, k]) => {
    const v = document.getElementById(id).value;
    if (v !== "") payload[k] = +v;
  });
  try {
    const res = await apiFetch("/api/vitals", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    closeModal("vitals-modal");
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

function togglePackagedSection() {
  const el = document.getElementById("p-packaged-wrap");
  const open = el.style.display === "none";
  el.style.display = open ? "flex" : "none";
  document.getElementById("btn-packaged-more").setAttribute("aria-expanded", open ? "true" : "false");
}

// Camera, voice & food analysis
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
  const giKind = a.glycemic_impact === "low" ? "good" : (a.glycemic_impact === "moderate" ? "watch" : "urgent");
  const giLbl = a.glycemic_impact === "low" ? t("meals.gi_low") : (a.glycemic_impact === "moderate" ? t("meals.gi_moderate") : t("meals.gi_high"));
  const notes = (isHi ? a.health_notes_hi : a.health_notes_en) || [];
  document.getElementById("analysis-result-card").innerHTML = `
    ${mp ? `<span class="meta-txt">${escapeHtml(isHi ? mp.plan_name_hi : mp.plan_name_en)}</span>` : ""}
    <div class="row-between wrap">
      <h3 class="card-title">${escapeHtml(isHi ? a.dish_name_hi : a.dish_name_en)}</h3>
      <button class="btn btn-secondary" onclick="speakText('${escapeHtml(isHi ? a.dish_name_hi : a.dish_name_en)}')" type="button">${window.iconSvg("volume", 18)} ${escapeHtml(t("action.listen"))}</button>
    </div>
    <div class="row-gap wrap">${statusBadgeHtml(giKind, giLbl)} <span class="badge badge-neutral">${escapeHtml(sourceLabel(a.data_source))}</span></div>
    ${notes.length ? `<p class="body-txt">${escapeHtml(notes[0])}</p>` : ""}
    <div class="disclaimer-bar">${window.iconSvg("alert-circle", 18)}<span>${escapeHtml(isHi ? (a.disclaimer_hi || t("disclaimer")) : (a.disclaimer_en || t("disclaimer")))}</span></div>
    <button class="btn btn-primary btn-lg btn-full" onclick="logCurrentAnalysis()" type="button">${window.iconSvg("check", 20)} ${escapeHtml(t("action.add_diary"))}</button>
  `;
}
async function logCurrentAnalysis() {
  if (!currentAnalysis) return;
  await apiFetch("/api/log-meal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, ...currentAnalysis }) });
  showToast(t("toast.meal_ok"));
  await refreshAll();
}
async function logRecMeal(enc) {
  const r = JSON.parse(decodeURIComponent(enc));
  await apiFetch("/api/log-meal", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, meal_type: "dinner", dish_name_en: r.title_en, dish_name_hi: r.title_hi, totals: { calories: r.calories, protein: 16.5, carbs: 28, fat: 6, fiber: 6.5, calcium: 260, sodium: 180, potassium: 300 }, health_notes_en: [r.why_for_you_en], health_notes_hi: [r.why_for_you_hi], food_quality_score: 91, glycemic_impact: "low", data_source: "manual" }) });
  showToast(t("toast.meal_ok"));
  await refreshAll();
}
async function deleteMeal(id) { await apiFetch(`/api/meal/${id}`, { method: "DELETE" }); await refreshAll(); }

// Exercise & Timer
async function logWorkout(exId) {
  await apiFetch("/api/log-workout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, exercise_id: exId }) });
  showToast(t("toast.ex_ok"));
  await refreshAll();
}
function openTimer(exId) {
  const ex = (dash.exercises || []).find((e) => e.id === exId); if (!ex) return;
  timerEx = ex;
  const isHi = window.AM_I18N.getLang() === "hi";
  setText("timer-title", isHi ? ex.name_hi : ex.name_en);
  setText("timer-sub", isHi ? ex.duration_hi : ex.duration_en);
  timerLeft = ex.timer_seconds || 60;
  timerRunning = true;
  updateTimerDisplay();
  setText("btn-timer-toggle", t("action.pause"));
  openModal("timer-modal");
  clearInterval(timerInterval);
  timerInterval = setInterval(() => {
    if (!timerRunning) return;
    timerLeft -= 1;
    updateTimerDisplay();
    if (timerLeft === 10) speakText(isHi ? "आखिरी 10 सेकंड" : "Last 10 seconds");
    if (timerLeft <= 0) finishTimedExercise();
  }, 1000);
}
function updateTimerDisplay() { setText("timer-display", `${String(Math.floor(timerLeft / 60)).padStart(2, "0")}:${String(timerLeft % 60).padStart(2, "0")}`); }
function toggleTimer() { timerRunning = !timerRunning; setText("btn-timer-toggle", timerRunning ? t("action.pause") : t("action.resume")); }
async function finishTimedExercise() { const ex = timerEx; closeTimer(); if (ex) await logWorkout(ex.id); }
function closeTimer() { clearInterval(timerInterval); timerRunning = false; closeModal("timer-modal"); }

// Invites, Approvals, Alerts, Plans, Privacy
async function generateInviteLink() {
  try {
    const res = await apiFetch("/api/family/invites", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role: "parent" }) });
    lastGeneratedInvite = res;
    document.getElementById("generated-invite-box").style.display = "block";
    setText("generated-invite-code", res.code);
    setText("generated-invite-exp", t("care.invite_exp", { ts: res.expires_at }));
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
    </div>
  `).join("");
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
    await apiFetch(`/api/member/${activeMemberId}/meal-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan_id: selectedMealPlanId, caregiver_note_en: n, caregiver_note_hi: n, clinician_confirmed: document.getElementById("meal-clinician-confirm").checked }) });
    showToast(t("toast.plan_ok"));
    await refreshAll();
  } catch (err) { showToast(err.message); }
}
async function saveAssignedFitnessPlan() {
  try {
    const n = document.getElementById("fitness-caregiver-note").value.trim();
    await apiFetch(`/api/member/${activeMemberId}/fitness-plan`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan_id: selectedFitnessPlanId, caregiver_note_en: n, caregiver_note_hi: n, clinician_confirmed: document.getElementById("fitness-clinician-confirm").checked }) });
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
  await apiFetch("/api/family/members", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: document.getElementById("new-p-name").value, age: +document.getElementById("new-p-age").value, sex: document.getElementById("new-p-sex").value }) });
  closeModal("add-parent-modal");
  showToast(t("toast.parent_added"));
  await refreshAll();
}
async function syncWearable() {
  try { await apiFetch("/api/wearable-sync", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) }); showToast(t("toast.saved")); await refreshAll(); } catch (err) { showToast(err.message); }
}
function exportHealthCsv() {
  const rows = [["Date", "SleepHrs", "Recovery", "Strain", "Stress", "EnergyBank"], ...(dash.history_7d || []).map((d) => [d.date, d.sleep_hours, d.recovery_score, d.strain_score, d.stress_score, d.energy_bank])];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([rows.map((r) => r.join(",")).join("\n")], { type: "text/csv" }));
  a.download = `${dash.profile.name}-health.csv`;
  a.click();
}
async function saveProfile(e) {
  e.preventDefault();
  const ailments = [...document.querySelectorAll("#ailments-chips input:checked")].map((c) => c.value);
  await apiFetch("/api/profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, name: document.getElementById("prof-name").value, age: +document.getElementById("prof-age").value, sex: document.getElementById("prof-sex").value, weight_kg: +document.getElementById("prof-weight").value, height_cm: +document.getElementById("prof-height").value, sleep_goal_hours: +document.getElementById("prof-sleep").value, ailments }) });
  showToast(t("toast.saved"));
  await refreshAll();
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
    ? res.access_logs.slice(0, 10).map((l) => `<div class="list-row"><span>${escapeHtml(l.viewer_name)} ${escapeHtml(l.action)}</span><span class="meta-txt">${escapeHtml(window.AM_I18N.formatIST(l.viewed_at))} IST</span></div>`).join("")
    : `<p class="muted-txt">${escapeHtml(t("me.no_logs"))}</p>`;
}
async function saveSharingPrefs() {
  await apiFetch("/api/privacy/sharing", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId, share_medicines: document.getElementById("priv-share-meds").checked, share_meals: document.getElementById("priv-share-meals").checked, share_vitals: document.getElementById("priv-share-vitals").checked, share_mood: document.getElementById("priv-share-mood").checked }) });
  showToast(t("toast.saved"));
}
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

// Text-to-speech
function speakText(txt) {
  if (!("speechSynthesis" in window) || !txt) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(txt);
  u.lang = window.AM_I18N.getLang() === "hi" ? "hi-IN" : "en-IN";
  u.rate = 0.92;
  window.speechSynthesis.speak(u);
}
function speakTodaySummary() {
  const greeting = document.getElementById("p-greeting").textContent;
  const msg = document.getElementById("p-ring-message").textContent;
  speakText(`${greeting}. ${msg}`);
}
function speakExercise(exId) {
  const ex = (dash.exercises || []).find((e) => e.id === exId); if (!ex) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  speakText(`${isHi ? ex.name_hi : ex.name_en}. ${(isHi ? ex.steps_hi : ex.steps_en).join(". ")}`);
}
