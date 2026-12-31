// AarogyaMitr Spec 2 Phase B — Care Partner Console
let cpToken = localStorage.getItem("aarogya_cp_token") || "";
let cpUser = null;
let cpQueue = [];
let cpActiveFamily = null;

function cpEsc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function cpFmtDateIN(val) {
  if (!val) return "";
  const s = String(val).trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (m) return `${m[3]}/${m[2]}/${m[1]}`;
  let clean = s.includes("T") ? s : s.replace(" ", "T");
  if (!/(?:Z|[+-]\d{2}:\d{2})$/i.test(clean) && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(clean)) clean += "Z";
  const d = new Date(clean);
  if (Number.isNaN(d.getTime())) return s;
  try { return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: "Asia/Kolkata" }).format(d); } catch (_) { return s; }
}

function cpFmtDateTimeIN(val) {
  if (!val) return "";
  const s = String(val).trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return cpFmtDateIN(s);
  let clean = s.includes("T") ? s : s.replace(" ", "T");
  if (!/(?:Z|[+-]\d{2}:\d{2})$/i.test(clean) && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(clean)) clean += "Z";
  const d = new Date(clean);
  if (Number.isNaN(d.getTime())) return s;
  try { return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "2-digit", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" }).format(d) + " IST"; } catch (_) { return s; }
}

function cpToast(msg) {
  const w = document.getElementById("cp-toasts");
  const d = document.createElement("div");
  d.className = "toast-item";
  d.textContent = msg;
  w.appendChild(d);
  setTimeout(() => d.remove(), 2600);
}

function cpHydrateIcons() {
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.innerHTML = window.iconSvg(el.getAttribute("data-icon"), parseInt(el.getAttribute("data-icon-size") || "20", 10));
  });
}

async function cpFetch(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (cpToken) headers["Authorization"] = `Bearer ${cpToken}`;
  const r = await fetch(path, { ...opts, headers });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(d.error || `HTTP ${r.status}`); e.status = r.status; throw e; }
  return d;
}

function switchCpTab(tab) {
  document.querySelectorAll(".cg-pane").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll("[data-cp-nav]").forEach((b) => b.classList.toggle("active", b.getAttribute("data-cp-nav") === tab));
  const el = document.getElementById(`cp-tab-${tab}`);
  if (el) el.classList.add("active");
}

function showCpShell(show, demo) {
  document.getElementById("cp-auth").style.display = show ? "none" : "block";
  document.getElementById("cp-shell").style.display = show ? "block" : "none";
  document.getElementById("cp-demo-banner").style.display = show && demo ? "flex" : "none";
  document.body.classList.toggle("has-demo", Boolean(show && demo));
}

async function cpLogin(e) {
  e.preventDefault();
  const errEl = document.getElementById("cp-auth-err");
  errEl.style.display = "none";
  try {
    const res = await cpFetch("/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: document.getElementById("cp-email").value, password: document.getElementById("cp-pass").value }),
    });
    cpToken = res.token; cpUser = res.user;
    localStorage.setItem("aarogya_cp_token", cpToken);
    await loadCpQueue();
  } catch (err) {
    errEl.textContent = err.message; errEl.style.display = "block";
  }
}

async function cpDemoLogin(role) {
  try {
    const res = await cpFetch("/api/auth/demo", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role, demo_mode: true }),
    });
    cpToken = res.token; cpUser = res.user;
    localStorage.setItem("aarogya_cp_token", cpToken);
    await loadCpQueue();
  } catch (err) { cpToast(err.message); }
}

async function cpLogout() {
  try { if (cpToken) await cpFetch("/api/auth/logout", { method: "POST" }); } catch (_) {}
  cpToken = ""; cpUser = null; cpActiveFamily = null;
  localStorage.removeItem("aarogya_cp_token");
  showCpShell(false, false);
}

async function loadCpQueue() {
  try {
    const data = await cpFetch("/api/care-partner/queue");
    cpQueue = data.queue || [];
    const demoMode = new URLSearchParams(window.location.search).get("demo") === "1" || Boolean(cpUser && cpUser.is_demo);
    showCpShell(true, demoMode);
    if (cpUser) document.getElementById("cp-user-lbl").textContent = cpUser.full_name || "Care Partner";
    document.getElementById("cp-queue-list").innerHTML = cpQueue.length ? cpQueue.map((q) => `
      <div class="card stack-sm">
        <div class="row-between wrap">
          <div>
            <h2 class="card-title">${cpEsc(q.family_name)} ${q.is_demo ? `<span class="badge badge-watch">Demo</span>` : ""}</h2>
            <div class="meta-txt">Parent local time: ${cpEsc(q.parent_local_time)} · ${cpEsc(q.language)}</div>
          </div>
          <div class="row-gap wrap">
            ${q.open_alerts ? `<span class="badge badge-urgent">${q.open_alerts} alerts</span>` : `<span class="badge badge-good">Steady</span>`}
            ${q.pending_labs ? `<span class="badge badge-watch">${q.pending_labs} pending labs</span>` : ""}
          </div>
        </div>
        <button class="btn btn-primary" onclick="openCpFamily(${q.family_id})" type="button">Open family</button>
      </div>`).join("") : `<div class="card"><p class="muted-txt">No assigned families yet.</p></div>`;
    if (cpQueue.length && !cpActiveFamily) await openCpFamily(cpQueue[0].family_id, false);
  } catch (err) {
    showCpShell(false, false);
    const errEl = document.getElementById("cp-auth-err");
    errEl.textContent = err.message; errEl.style.display = "block";
  }
}

async function openCpFamily(fid, jump = true) {
  try {
    const fam = await cpFetch(`/api/care-partner/family/${fid}`);
    cpActiveFamily = fam;
    document.getElementById("cp-fam-title").textContent = `${fam.family_name} (${fam.parent_local_time})`;
    const memSel = document.getElementById("cp-call-member");
    memSel.innerHTML = (fam.members || []).map((m) => `<option value="${m.id}">${cpEsc(m.name)} (${m.age})</option>`).join("");

    document.getElementById("cp-family-detail").innerHTML = (fam.members || []).map((m) => {
      const meds = m.medications && !m.medications.hidden ? `${m.medications.taken_count || 0}/${m.medications.total_doses || 0} doses today` : "Hidden by parent consent";
      const vit = m.vitals && m.vitals.hidden ? "Hidden by parent consent" : (m.vitals && m.vitals.latest && m.vitals.latest.bp_systolic ? `BP ${m.vitals.latest.bp_systolic}/${m.vitals.latest.bp_diastolic}` : "No readings yet");
      return `<div class="card stack-sm">
        <div class="row-between wrap"><h2 class="card-title">${cpEsc(m.name)}, ${m.age}</h2><span class="badge badge-neem">${cpEsc(m.programs && m.programs[0] ? `${m.programs[0].template_name} · Week ${m.programs[0].current_week}` : "No active program")}</span></div>
        <p class="body-txt">Medicines: ${cpEsc(meds)} · Vitals: ${cpEsc(vit)}</p>
        <p class="meta-txt">Open alerts: ${(m.alerts || []).length} · Labs uploaded: ${(m.labs || []).length}</p>
        ${(m.programs || []).map((p) => `<button class="btn btn-secondary" onclick="cpOpenReport(${p.id})" type="button">Open Day-90 Report (${cpEsc(p.template_name)})</button>`).join("")}
      </div>`;
    }).join("");

    document.getElementById("cp-calls-list").innerHTML = (fam.calls || []).length ? fam.calls.map((c) => `
      <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.25rem;">
        <strong>${cpEsc(c.status)} · ${cpEsc(cpFmtDateTimeIN(c.completed_at || c.scheduled_at_utc))} ${c.caregiver_rating ? `· Rating ${c.caregiver_rating}/5` : ""}</strong>
        <div class="meta-txt">Mood: ${cpEsc(c.mood_note || "—")} · Actions: ${cpEsc(c.actions_agreed || "—")}</div>
      </div>`).join("") : `<p class="muted-txt">No call notes logged yet.</p>`;

    const allLabs = [];
    (fam.members || []).forEach((m) => (m.labs || []).forEach((l) => allLabs.push({ member_name: m.name, ...l })));
    document.getElementById("cp-labs-list").innerHTML = allLabs.length ? allLabs.map((l) => `
      <div class="card stack-sm">
        <div class="row-between wrap">
          <strong>${cpEsc(l.member_name)} — ${cpEsc(l.file_name)} (${cpEsc(l.phase)})</strong>
          <span class="badge ${l.verification_status === 'verified' ? 'badge-good' : 'badge-watch'}">${cpEsc(l.verification_status)}</span>
        </div>
        <div class="meta-txt">Report date: ${cpEsc(cpFmtDateIN(l.report_date))}${l.verified_by_name ? ` · Verified by ${cpEsc(l.verified_by_name)}` : ""}</div>
        <div class="list-group">
          ${(l.extracted || []).map((it, idx) => `
            <div class="list-row">
              <span>${cpEsc(it.label_en || it.metric_key)} (${cpEsc(it.original_value)} ${cpEsc(it.original_unit)})</span>
              <input class="input" style="max-width:120px;min-height:40px;" id="lv-${l.id}-${idx}" type="number" step="0.1" value="${cpEsc(it.value)}" aria-label="${cpEsc(it.metric_key)}">
            </div>`).join("")}
        </div>
        ${l.verification_status !== "verified" ? `<button class="btn btn-primary" onclick='cpVerifyLab(${l.id}, ${JSON.stringify(l.extracted || [])})' type="button">Verify and publish to trends</button>` : ""}
      </div>`).join("") : `<div class="card"><p class="muted-txt">No lab reports uploaded for this family yet.</p></div>`;

    document.getElementById("cp-tasks-list").innerHTML = (fam.tasks || []).length ? fam.tasks.map((tk) => `
      <div class="list-row">
        <div><strong>${cpEsc(tk.title)}</strong><div class="meta-txt">Due ${cpEsc(cpFmtDateIN(tk.due_date))} · ${cpEsc(tk.assignee_name)}</div></div>
        <button class="btn ${tk.status === 'done' ? 'btn-soft' : 'btn-secondary'}" onclick="cpToggleTask(${tk.id})" type="button">${tk.status === "done" ? "Done" : "Mark done"}</button>
      </div>`).join("") : `<p class="muted-txt">No tasks yet.</p>`;

    if (jump) switchCpTab("family");
    const fpBox = document.getElementById("cp-fasting-prompt");
    if (fpBox && fam.members && fam.members[0]) {
      try {
        const cfg = await (await fetch("/api/public/config")).json();
        if (cfg.feature_flags && cfg.feature_flags.fasting_aware) {
          const fp = await cpFetch(`/api/fasting/prefs?member_id=${fam.members[0].id}`);
          if (fp.upcoming && fp.upcoming.length) {
            fpBox.style.display = "flex";
            fpBox.innerHTML = `<strong>Weekly call prompt — upcoming fasting / festival day</strong><span class="body-txt">${cpEsc(fp.upcoming[0].name_en)} (${cpEsc(cpFmtDateIN(fp.upcoming[0].event_date))}): ${cpEsc(fp.prompt_en)}</span>`;
          } else { fpBox.style.display = "none"; }
        } else { fpBox.style.display = "none"; }
      } catch (_) { fpBox.style.display = "none"; }
    }
  } catch (err) { cpToast(err.message); }
}

async function submitCpCall(e) {
  e.preventDefault();
  if (!cpActiveFamily) return;
  const mid = parseInt(document.getElementById("cp-call-member").value, 10);
  const mem = (cpActiveFamily.members || []).find((m) => m.id === mid);
  const pid = mem && mem.programs && mem.programs[0] ? mem.programs[0].id : null;
  await cpFetch("/api/care-partner/calls", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      family_id: cpActiveFamily.family_id, member_id: mid, program_id: pid,
      status: document.getElementById("cp-call-status").value,
      mood_note: document.getElementById("cp-call-mood").value,
      adherence_barriers: document.getElementById("cp-call-barriers").value,
      food_issues: document.getElementById("cp-call-food").value,
      symptoms_mentioned: document.getElementById("cp-call-symptoms").value,
      actions_agreed: document.getElementById("cp-call-actions").value,
      escalate_to_clinician: document.getElementById("cp-call-escalate").checked,
    }),
  });
  cpToast("Call note saved");
  await openCpFamily(cpActiveFamily.family_id, false);
}

async function cpVerifyLab(lid, origItems) {
  const verified = origItems.map((it, idx) => {
    const el = document.getElementById(`lv-${lid}-${idx}`);
    return { ...it, value: el ? parseFloat(el.value) : it.value };
  });
  await cpFetch(`/api/labs/${lid}/verify`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verified_values: verified }),
  });
  cpToast("Lab verified and published");
  if (cpActiveFamily) await openCpFamily(cpActiveFamily.family_id, false);
}

async function submitCpTask(e) {
  e.preventDefault();
  if (!cpActiveFamily) return;
  await cpFetch("/api/care-partner/tasks", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      family_id: cpActiveFamily.family_id,
      title: document.getElementById("cp-task-title").value,
      due_date: document.getElementById("cp-task-due").value,
    }),
  });
  document.getElementById("cp-task-title").value = "";
  cpToast("Task added");
  await openCpFamily(cpActiveFamily.family_id, false);
}

async function cpToggleTask(tid) {
  await cpFetch(`/api/care-partner/tasks/${tid}/toggle`, { method: "POST" });
  if (cpActiveFamily) await openCpFamily(cpActiveFamily.family_id, false);
}

async function submitCpHandover(e) {
  e.preventDefault();
  if (!cpActiveFamily) return;
  await cpFetch("/api/care-partner/handover", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ family_id: cpActiveFamily.family_id, notes: document.getElementById("cp-handover-notes").value }),
  });
  document.getElementById("cp-handover-notes").value = "";
  cpToast("Handover note saved");
}

async function cpEscalate(kind) {
  if (!cpActiveFamily) return;
  await cpFetch("/api/care-partner/escalate", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ family_id: cpActiveFamily.family_id, kind }),
  });
  cpToast(kind === "emergency_112" ? "Logged — advise family to call 112 in India" : "Escalation logged");
}

async function cpOpenReport(pid) {
  const r = await fetch(`/api/programs/${pid}/report?lang=en&format=html`, {
    headers: { Authorization: `Bearer ${cpToken}` },
  });
  if (!r.ok) { cpToast("Could not load report"); return; }
  const url = URL.createObjectURL(await r.blob());
  window.open(url, "_blank");
}

document.addEventListener("DOMContentLoaded", async () => {
  cpHydrateIcons();
  if (new URLSearchParams(window.location.search).get("demo") === "1") {
    try {
      const cfg = await (await fetch("/api/public/config")).json();
      if (cfg.demo_enabled !== false) document.getElementById("cp-demo-box").style.display = "flex";
    } catch (_) {
      document.getElementById("cp-demo-box").style.display = "flex";
    }
  }
  if (cpToken) loadCpQueue();
  else showCpShell(false, false);
});

// ---------- WhatsApp Tab (Spec 2 Phase D) ----------
let cpWaThreadId = null;

async function loadCpWa() {
  const bar = document.getElementById("cp-wa-status-bar");
  const sel = document.getElementById("cp-wa-tpl");
  const msgsEl = document.getElementById("cp-wa-msgs");
  try {
    const [tRes, thRes] = await Promise.all([
      cpFetch("/api/whatsapp/templates"),
      cpFetch("/api/whatsapp/threads"),
    ]);
    sel.innerHTML = (tRes.templates || []).map((t) => `<option value="${cpEsc(t.key)}">${cpEsc(t.key)}${t.urgent ? " (urgent)" : ""}</option>`).join("");
    const ths = thRes.threads || [];
    const curFamId = cpActiveFamily ? cpActiveFamily.family_id : null;
    const th = ths.find((x) => x.family_id === curFamId) || ths[0];
    if (!th) {
      cpWaThreadId = null;
      bar.innerHTML = `<p class="muted-txt">No WhatsApp thread yet. Click "Parent: YES" in the simulator below or record opt-in in Caregiver Settings.</p>`;
      msgsEl.innerHTML = "";
      return;
    }
    cpWaThreadId = th.id;
    bar.innerHTML = `<div class="row-between wrap"><strong>${cpEsc(th.member_name)} (${cpEsc(th.phone_e164)})</strong><span class="badge ${th.ai_paused ? "badge-watch" : "badge-good"}">${th.ai_paused ? "Human takeover (AI paused)" : "AI active"}</span></div>`;
    document.getElementById("cp-wa-resume-btn").style.display = th.ai_paused ? "inline-flex" : "none";
    const mRes = await cpFetch(`/api/whatsapp/threads/${th.id}/messages`);
    msgsEl.innerHTML = (mRes.messages || []).map((m) => `
      <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.2rem;">
        <div class="row-gap wrap"><span class="badge ${m.direction === "inbound" ? "badge-neutral" : (m.status === "fallback_sms" ? "badge-watch" : (m.status === "failed" ? "badge-urgent" : "badge-neem"))}">${cpEsc(m.direction)} · ${cpEsc(m.channel)} · ${cpEsc(m.status)}</span><span class="meta-txt">${m.estimated_cost_inr > 0 ? `₹${m.estimated_cost_inr}` : "₹0"}</span></div>
        <div>${cpEsc(m.body_text)}</div>
      </div>`).join("") || `<p class="muted-txt">No messages yet.</p>`;
  } catch (err) {
    bar.innerHTML = `<p class="muted-txt">${cpEsc(err.message)}</p>`;
  }
}

async function cpSendWaTemplate(e) {
  e.preventDefault();
  const mid = cpActiveFamily && cpActiveFamily.members && cpActiveFamily.members[0] ? cpActiveFamily.members[0].id : null;
  if (!mid) return;
  try {
    const res = await cpFetch("/api/whatsapp/send-template", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: mid,
        template_key: document.getElementById("cp-wa-tpl").value,
        lang: document.getElementById("cp-wa-lang").value,
        simulate_outage: document.getElementById("cp-wa-outage").checked,
        variables: { name: "Rohan", time: "5:00 PM" },
      }),
    });
    cpToast(res.status === "fallback_sms" ? "WhatsApp failed — sent via SMS fallback" : `Sent (${res.status})`);
    await loadCpWa();
  } catch (err) { cpToast(err.message); }
}

async function cpSendWaReply(e) {
  e.preventDefault();
  if (!cpWaThreadId) { cpToast("Start a thread first"); return; }
  const txt = document.getElementById("cp-wa-reply").value.trim();
  await cpFetch(`/api/whatsapp/threads/${cpWaThreadId}/reply`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: txt }),
  });
  document.getElementById("cp-wa-reply").value = "";
  cpToast("Human takeover reply sent (AI paused)");
  await loadCpWa();
}

async function cpResumeAi() {
  if (!cpWaThreadId) return;
  await cpFetch(`/api/whatsapp/threads/${cpWaThreadId}/resume-ai`, { method: "POST" });
  cpToast("AI auto-replies resumed");
  await loadCpWa();
}

async function cpWaSim(type, val) {
  const mid = cpActiveFamily && cpActiveFamily.members && cpActiveFamily.members[0] ? cpActiveFamily.members[0].id : null;
  if (!mid) return;
  const payload = { member_id: mid, phone: "+919876543210", type, lang: "en" };
  if (type === "button") payload.button = val;
  else if (type === "audio") payload.transcript = val;
  else payload.text = val;
  const res = await cpFetch("/api/whatsapp/sandbox-simulate", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
  cpToast(`Simulated: ${res.action || "ok"}`);
  await loadCpWa();
}
