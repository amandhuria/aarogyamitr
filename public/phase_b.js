// AarogyaMitr Spec 2 Phase B — Flag-gated Parent & Caregiver UI Enhancements
// When flags (alerts_v2, programs, lab_extract, billing) are OFF, ZERO Phase B UI is shown.

let pbFlags = {};
let pbMedData = null;
let pbProgData = null;
let pbTemplates = [];
let pbBilling = null;

async function pbLoadFlags() {
  try {
    const r = await fetch(`${API_BASE}/api/public/config`);
    const d = await r.json();
    pbFlags = (d && d.feature_flags) || {};
  } catch (_) {
    pbFlags = {};
  }
}

function pbFlagOn(k) {
  return Boolean(pbFlags && pbFlags[k]);
}

// Wrap core navigation/render hooks cleanly without modifying Spec 3 code paths
const _origSetPlanSubTab = window.setPlanSubTab;
window.setPlanSubTab = function (tab, btn) {
  document.querySelectorAll("#cg-plan-subtabs .seg-btn").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  ["meal", "fitness", "thresholds", "meds", "program"].forEach((k) => {
    const el = document.getElementById(`plan-${k}-panel`);
    if (el) el.style.display = k === tab ? "flex" : "none";
  });
  if (tab === "meds") pbRenderCaregiverMeds();
  if (tab === "program") pbRenderCaregiverPrograms();
};

const _origToggleMedicine = window.toggleMedicine;
window.toggleMedicine = function () {
  if (pbFlagOn("alerts_v2") && pbMedData && (pbMedData.today_doses || []).length > 0) {
    pbOpenDosesModal();
    return;
  }
  return _origToggleMedicine();
};

const _origRenderApp = window.renderApp;
window.renderApp = function () {
  _origRenderApp();
  pbSyncAll().catch(() => {});
};

async function pbSyncAll() {
  if (!authToken || !activeMemberId || !currentUser) return;
  await pbLoadFlags();

  const medSub = document.getElementById("cg-subtab-meds");
  const progSub = document.getElementById("cg-subtab-program");
  const alertActs = document.getElementById("cg-alerts-pb-actions");
  const escBox = document.getElementById("cg-pb-escalations");
  const digBox = document.getElementById("cg-pb-digest");

  if (medSub) medSub.style.display = pbFlagOn("alerts_v2") ? "inline-flex" : "none";
  if (progSub) progSub.style.display = (pbFlagOn("programs") || pbFlagOn("billing")) ? "inline-flex" : "none";
  if (alertActs) alertActs.style.display = pbFlagOn("alerts_v2") ? "flex" : "none";
  if (escBox) escBox.style.display = pbFlagOn("alerts_v2") ? "flex" : "none";
  if (digBox) digBox.style.display = pbFlagOn("alerts_v2") ? "flex" : "none";

  if (pbFlagOn("alerts_v2")) {
    try {
      pbMedData = await apiFetch(`/api/medications?member_id=${activeMemberId}`);
      if (currentUser.role !== "parent") {
        const escs = await apiFetch(`/api/alerts/escalations?member_id=${activeMemberId}`);
        const digs = await apiFetch(`/api/digest/weekly?member_id=${activeMemberId}`);
        pbRenderEscalations(escs.escalations || []);
        pbRenderDigests(digs.digests || []);
      }
      pbRenderCaregiverMeds();
    } catch (_) {}
  }

  if (pbFlagOn("programs") || pbFlagOn("billing")) {
    try {
      const [tp, pr, bl] = await Promise.all([
        pbFlagOn("programs") ? apiFetch("/api/program-templates") : Promise.resolve({ templates: [] }),
        pbFlagOn("programs") ? apiFetch(`/api/programs?member_id=${activeMemberId}`) : Promise.resolve({ programs: [], tasks: [], calls: [] }),
        apiFetch("/api/billing/entitlements"),
      ]);
      pbTemplates = tp.templates || [];
      pbProgData = pr;
      pbBilling = bl;
      pbRenderParentProgramRow();
      pbRenderCaregiverPrograms();
    } catch (_) {}
  } else {
    const prow = document.getElementById("p-pb-program-row");
    if (prow) prow.style.display = "none";
  }
}

// ---------- Parent Per-Dose Modal ----------
function pbOpenDosesModal() {
  const list = document.getElementById("doses-modal-list");
  if (!list || !pbMedData) return;
  const doses = pbMedData.today_doses || [];
  list.innerHTML = doses.map((d) => {
    const stCls = d.status === "taken" ? "badge-good" : (d.status === "missed" ? "badge-urgent" : (d.status === "skipped" || d.status === "late" ? "badge-watch" : "badge-neutral"));
    const stTxt = d.status === "taken" ? t("task.done") : (d.status === "skipped" ? t("pb.skipped") : (d.status === "missed" ? t("pb.missed") : (d.status === "late" ? t("pb.late") : d.scheduled_time)));
    return `<div class="list-row" style="flex-wrap:wrap;">
      <div style="flex:1;min-width:160px;">
        <strong>${escapeHtml(d.name)} ${escapeHtml(d.strength)}</strong>
        <div class="meta-txt">${escapeHtml(d.scheduled_time)} · ${escapeHtml(d.prescribed_dose)}</div>
      </div>
      <div class="row-gap wrap">
        <span class="badge ${stCls}">${escapeHtml(stTxt)}</span>
        ${d.status !== "taken" ? `<button class="btn btn-primary" onclick="pbLogDose(${d.medication_id}, '${escapeHtml(d.scheduled_time)}', 'taken')" type="button">${escapeHtml(t("action.taken"))}</button>` : ""}
        ${d.status === "pending" || d.status === "late" ? `<button class="btn btn-secondary" onclick="pbLogDose(${d.medication_id}, '${escapeHtml(d.scheduled_time)}', 'skipped')" type="button">${escapeHtml(t("pb.skip"))}</button>` : ""}
      </div>
    </div>`;
  }).join("");
  openModal("doses-modal");
}

async function pbLogDose(medId, schedTime, status) {
  await apiFetch(`/api/medications/${medId}/dose`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scheduled_time: schedTime, status, skip_reason: status === "skipped" ? "Skipped from app" : "" }),
  });
  showToast(status === "taken" ? t("toast.med_ok") : t("pb.skipped"));
  await pbSyncAll();
  if (document.getElementById("doses-modal").classList.contains("active")) pbOpenDosesModal();
}

// ---------- Caregiver Medicines Sub-tab ----------
function pbRenderCaregiverMeds() {
  const panel = document.getElementById("plan-meds-panel");
  if (!panel || !pbFlagOn("alerts_v2")) return;
  const meds = (pbMedData && pbMedData.medications) || [];
  const refills = (pbMedData && pbMedData.refill_alerts) || [];
  panel.innerHTML = `
    <div class="disclaimer-bar"><span data-icon="alert-circle" data-icon-size="18"></span><span>${escapeHtml(t("pb.doses_note"))}</span></div>
    ${refills.length ? `<div class="watch-box"><strong>${escapeHtml(t("pb.refill_low"))}:</strong> ${refills.map((r) => `${escapeHtml(r.name)} (${r.days_left}d left)`).join(", ")}</div>` : ""}
    <div class="list-group">
      ${meds.map((m) => `<div class="list-row"><div><strong>${escapeHtml(m.name)} ${escapeHtml(m.strength)}</strong><div class="meta-txt">${escapeHtml(m.prescribed_dose)} · ${escapeHtml((m.schedule_times || []).join(", "))} · ${m.quantity_remaining} left (${m.days_left}d)</div></div>${m.refill_needed ? `<span class="badge badge-watch">${escapeHtml(t("pb.refill_low"))}</span>` : `<span class="badge badge-good">${escapeHtml(m.priority)}</span>`}</div>`).join("")}
    </div>
    <form class="stack-sm" onsubmit="pbSaveMed(event)" style="border-top:1px solid var(--border);padding-top:0.8rem;">
      <strong class="section-title">${escapeHtml(t("pb.add_med"))}</strong>
      <div class="grid-2">
        <div class="field"><label for="pb-med-name">Medicine name</label><input id="pb-med-name" class="input" required></div>
        <div class="field"><label for="pb-med-str">Strength</label><input id="pb-med-str" class="input" placeholder="500 mg"></div>
        <div class="field"><label for="pb-med-dose">Dose as on prescription</label><input id="pb-med-dose" class="input" placeholder="1 tablet"></div>
        <div class="field"><label for="pb-med-times">Times (IST, comma-separated)</label><input id="pb-med-times" class="input" value="08:00,20:00"></div>
        <div class="field"><label for="pb-med-qty">Quantity remaining</label><input id="pb-med-qty" class="input" type="number" value="30"></div>
        <div class="field"><label for="pb-med-prio">Priority</label><select id="pb-med-prio" class="input"><option value="high">High</option><option value="normal">Normal</option></select></div>
      </div>
      <label class="check-row" for="pb-med-confirm"><input type="checkbox" id="pb-med-confirm" required><span>${escapeHtml(t("pb.prescriber_confirm"))}</span></label>
      <button type="submit" class="btn btn-primary btn-full">${escapeHtml(t("pb.add_med"))}</button>
    </form>`;
}

async function pbSaveMed(e) {
  e.preventDefault();
  try {
    await apiFetch("/api/medications", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        name: document.getElementById("pb-med-name").value,
        strength: document.getElementById("pb-med-str").value,
        prescribed_dose: document.getElementById("pb-med-dose").value,
        schedule_times: document.getElementById("pb-med-times").value,
        quantity_remaining: +document.getElementById("pb-med-qty").value,
        priority: document.getElementById("pb-med-prio").value,
        prescriber_approved: document.getElementById("pb-med-confirm").checked,
      }),
    });
    showToast(t("toast.saved"));
    await pbSyncAll();
  } catch (err) { showToast(err.message); }
}

// ---------- Escalations & Weekly Digest ----------
function pbRenderEscalations(escs) {
  const box = document.getElementById("cg-pb-escalations");
  if (!box) return;
  if (!escs.length) { box.innerHTML = ""; return; }
  // DEF-028: Show only the latest open alert's escalation ladder (max 5 unique steps), avoiding duplicates
  const latestAlertId = escs[0].alert_id;
  const seen = new Set();
  const deduped = escs.filter((e) => {
    if (e.alert_id !== latestAlertId) return false;
    if (seen.has(e.step_number)) return false;
    seen.add(e.step_number);
    return true;
  }).slice(0, 5);
  box.innerHTML = `<div class="card stack-sm"><h2 class="card-title">${escapeHtml(t("pb.escalations_title"))}</h2><div class="list-group">${deduped.map((e) => `
    <div class="list-row"><div><strong>${escapeHtml(t("pb.step_lbl", { n: e.step_number }))}: ${escapeHtml(e.recipient_label)}</strong><div class="meta-txt">${escapeHtml(e.channel)} · ${escapeHtml(e.recipient_tz)} ${e.quiet_hours_deferred ? escapeHtml(t("pb.quiet_deferred")) : ""}</div></div>
    ${e.status === "acknowledged" ? `<span class="badge badge-good">${escapeHtml(t("pb.acknowledged"))}</span>` : `<button class="btn btn-secondary" onclick="pbAckAlert(${e.alert_id})" type="button">${escapeHtml(t("pb.ack"))}</button>`}</div>`).join("")}</div></div>`;
}

function pbRenderDigests(digs) {
  const box = document.getElementById("cg-pb-digest");
  if (!box) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  box.innerHTML = digs.length ? `<div class="card stack-sm"><h2 class="card-title">${escapeHtml(t("pb.digest_title"))}</h2><p class="body-txt">${escapeHtml(isHi ? digs[0].rendered_hi : digs[0].rendered_en)}</p></div>` : "";
}

async function pbEvaluateAlerts() {
  const res = await apiFetch("/api/alerts/evaluate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
  showToast(`Opened ${(res.opened_alerts || []).length} alerts`);
  await refreshAll();
}

async function pbAckAlert(aid) {
  await apiFetch(`/api/alerts/${aid}/ack`, { method: "POST" });
  showToast(t("toast.saved"));
  await refreshAll();
}

async function pbGenerateDigest() {
  await apiFetch("/api/digest/weekly", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ member_id: activeMemberId }) });
  showToast(t("toast.saved"));
  await pbSyncAll();
}

// ---------- 90-Day Program, Billing & Labs ----------
function pbRenderParentProgramRow() {
  const slot = document.getElementById("p-pb-program-row");
  if (!slot) return;
  const progs = (pbProgData && pbProgData.programs) || [];
  if (!progs.length) { slot.style.display = "none"; return; }
  const pr = progs[0];
  slot.style.display = "block";
  slot.innerHTML = `<button class="task-row" type="button" onclick="pbOpenReport(${pr.id}, window.AM_I18N.getLang())">
    <span class="task-icon">${window.iconSvg("clipboard", 24)}</span>
    <span class="task-body"><span class="task-title">${escapeHtml(t("pb.row_program"))} (Week ${pr.current_week})</span><span class="task-meta">${escapeHtml(t("pb.row_program_sub"))}</span></span>
    <span aria-hidden="true">${window.iconSvg("chevron-right", 22)}</span>
  </button>`;
}

function pbRenderCaregiverPrograms() {
  const panel = document.getElementById("plan-program-panel");
  if (!panel || (!pbFlagOn("programs") && !pbFlagOn("billing"))) return;
  const entitled = Boolean(pbBilling && pbBilling.program_access);
  const progs = (pbProgData && pbProgData.programs) || [];
  const calls = (pbProgData && pbProgData.calls) || [];
  const tasks = (pbProgData && pbProgData.tasks) || [];
  const approved = pbTemplates.filter((x) => x.status === "approved");

  panel.innerHTML = `
    ${!entitled && pbFlagOn("billing") ? `
      <div class="consent-box stack-sm">
        <strong>90-Day Outcome Program</strong>
        <p class="muted-txt">Includes baseline labs, weekly Care Partner calls, verified day-90 report, and Care Circle access for 90 days.</p>
        <button class="btn btn-primary" onclick="pbStartCheckout()" type="button">${escapeHtml(t("pb.buy_program"))}</button>
      </div>` : ""}
    ${entitled && pbFlagOn("programs") ? `
      <form class="card stack-sm" onsubmit="pbEnrol(event)">
        <strong>${escapeHtml(t("pb.enrol_program"))}</strong>
        <div class="field"><label for="pb-prog-tpl">Approved program template</label><select id="pb-prog-tpl" class="input">${approved.map((tp) => `<option value="${tp.id}">${escapeHtml(tp.name_en)} (${escapeHtml(tp.reviewer_name || "Approved")})</option>`).join("")}</select></div>
        <label class="check-row" for="pb-prog-consent"><input type="checkbox" id="pb-prog-consent" required><span>${escapeHtml(t("pb.program_consent"))}</span></label>
        <button class="btn btn-primary" type="submit">${escapeHtml(t("pb.enrol_program"))}</button>
      </form>` : ""}
    ${progs.map((p) => `
      <div class="card stack-sm">
        <div class="row-between wrap"><strong>${escapeHtml(p.template_name_en)} — Week ${p.current_week}</strong><span class="badge badge-good">${escapeHtml(p.status)}</span></div>
        <div class="row-gap wrap">
          <button class="btn btn-secondary" onclick="pbOpenReport(${p.id}, 'en')" type="button">${escapeHtml(t("pb.open_report_en"))}</button>
          <button class="btn btn-secondary" onclick="pbOpenReport(${p.id}, 'hi')" type="button">${escapeHtml(t("pb.open_report_hi"))}</button>
        </div>
        ${pbFlagOn("lab_extract") ? `<form class="stack-sm" onsubmit="pbUploadLab(event, ${p.id})">
          <div class="grid-2">
            <div class="field"><label for="pb-lab-phase-${p.id}">Lab phase</label><select id="pb-lab-phase-${p.id}" class="input"><option value="baseline">Baseline</option><option value="final">Day-90 final</option></select></div>
            <div class="field"><label for="pb-lab-txt-${p.id}">Report values text</label><input id="pb-lab-txt-${p.id}" class="input" placeholder="HbA1c 7.2%, fasting glucose 118 mg/dL" required></div>
          </div>
          <button class="btn btn-soft" type="submit">${escapeHtml(t("pb.upload_lab"))}</button>
        </form>` : ""}
      </div>`).join("")}
    ${calls.length ? `<div class="card stack-sm"><h3 class="section-title">Care Partner calls</h3>${calls.map((c) => `
      <div class="list-row"><div><strong>${escapeHtml(c.status)} · ${escapeHtml(window.AM_I18N.formatDateTimeIN(c.completed_at || c.scheduled_at_utc))}</strong><div class="meta-txt">${escapeHtml(c.summary_en || "")}</div></div>
      ${c.caregiver_rating ? `<span class="badge badge-good">${c.caregiver_rating}/5</span>` : (c.status === "completed" ? `<button class="btn btn-secondary" onclick="pbRateCall(${c.id}, 5)" type="button">${escapeHtml(t("pb.rate_call"))} 5/5</button>` : "")}</div>`).join("")}</div>` : ""}
    ${tasks.length ? `<div class="card stack-sm"><h3 class="section-title">Tasks</h3>${tasks.map((tk) => `<div class="list-row"><span>${escapeHtml(tk.title)} (${escapeHtml(window.AM_I18N.formatDateIN(tk.due_date))})</span><span class="badge badge-neutral">${escapeHtml(tk.status)}</span></div>`).join("")}</div>` : ""}`;
}

async function pbStartCheckout() {
  const res = await apiFetch("/api/billing/checkout", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ plan_key: "program_90d", currency: "USD" }) });
  if (res.checkout_url) window.location.href = res.checkout_url;
}

async function pbEnrol(e) {
  e.preventDefault();
  try {
    await apiFetch("/api/programs/enrol", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ member_id: activeMemberId, template_id: +document.getElementById("pb-prog-tpl").value, parent_consent_accepted: document.getElementById("pb-prog-consent").checked }),
    });
    showToast(t("toast.saved"));
    await pbSyncAll();
  } catch (err) { showToast(err.message); }
}

async function pbUploadLab(e, pid) {
  e.preventDefault();
  await apiFetch("/api/labs/upload", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_id: activeMemberId, program_id: pid, phase: document.getElementById(`pb-lab-phase-${pid}`).value, report_text: document.getElementById(`pb-lab-txt-${pid}`).value }),
  });
  showToast("Lab uploaded — pending Care Partner verification");
  await pbSyncAll();
}

async function pbRateCall(cid, rating) {
  await apiFetch(`/api/care-partner/calls/${cid}/rate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rating }) });
  showToast(t("toast.saved"));
  await pbSyncAll();
}

async function pbOpenReport(pid, lang) {
  const r = await fetch(`/api/programs/${pid}/report?lang=${lang || "en"}&format=html`, {
    headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
  });
  if (!r.ok) { showToast("Could not load report"); return; }
  window.open(URL.createObjectURL(await r.blob()), "_blank");
}
