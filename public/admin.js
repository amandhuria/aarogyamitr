// AarogyaMitr Spec 2 Phase A — Admin & Ops Console
let admToken = localStorage.getItem("aarogya_admin_token") || "";
let phiTargetFamilyId = null;

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function isDemo() {
  return new URLSearchParams(window.location.search).get("demo") === "1";
}

function admToast(msg) {
  const w = document.getElementById("adm-toasts");
  const d = document.createElement("div");
  d.className = "toast-item";
  d.textContent = msg;
  w.appendChild(d);
  setTimeout(() => d.remove(), 2500);
}

async function admFetch(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (admToken) headers["Authorization"] = `Bearer ${admToken}`;
  const r = await fetch(path, { ...opts, headers });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(d.error || `HTTP ${r.status}`); e.status = r.status; throw e; }
  return d;
}

function switchAdmTab(tab) {
  document.querySelectorAll(".cg-pane").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll("[data-adm-nav]").forEach((b) => b.classList.toggle("active", b.getAttribute("data-adm-nav") === tab));
  const el = document.getElementById(`adm-tab-${tab}`);
  if (el) el.classList.add("active");
}

function showAdmShell(show, demo) {
  document.getElementById("adm-auth").style.display = show ? "none" : "block";
  document.getElementById("adm-shell").style.display = show ? "block" : "none";
  document.getElementById("adm-demo-banner").style.display = show && demo ? "flex" : "none";
  document.body.classList.toggle("has-demo", Boolean(show && demo));
}

async function admLogin(e) {
  e.preventDefault();
  const errEl = document.getElementById("adm-auth-err");
  errEl.style.display = "none";
  try {
    const res = await admFetch("/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: document.getElementById("adm-email").value, password: document.getElementById("adm-pass").value }),
    });
    admToken = res.token;
    localStorage.setItem("aarogya_admin_token", admToken);
    await loadAdminOverview();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = "block";
  }
}

async function admDemoLogin() {
  try {
    const res = await admFetch("/api/auth/demo", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: "admin", demo_mode: true }),
    });
    admToken = res.token;
    localStorage.setItem("aarogya_admin_token", admToken);
    await loadAdminOverview();
  } catch (err) {
    admToast(err.message);
  }
}

async function admLogout() {
  try { if (admToken) await admFetch("/api/auth/logout", { method: "POST" }); } catch (_) {}
  admToken = "";
  localStorage.removeItem("aarogya_admin_token");
  showAdmShell(false, false);
}

async function loadAdminOverview() {
  try {
    const data = await admFetch("/api/admin/overview");
    showAdmShell(true, isDemo());

    // Pilot Pipeline
    const pilots = data.pilot_applications || [];
    document.getElementById("adm-pilot-tbody").innerHTML = pilots.length ? pilots.map((p) => `
      <tr>
        <td>PILOT-${String(p.id).padStart(4, "0")}</td>
        <td><strong>${esc(p.caregiver_name)}</strong><div class="meta-txt">${esc(p.email)}</div></td>
        <td>${esc(p.country)} / ${esc(p.parent_city)}</td>
        <td>${esc(p.parent_language)} / ${esc(p.main_concern)}</td>
        <td><span class="badge badge-neem">${esc(p.status)}</span></td>
        <td>
          <select class="input" style="min-height:40px;padding:0.25rem 0.4rem;" onchange="updatePilotStatus(${p.id}, this.value)">
            ${["new", "contacted", "scheduled", "onboarded", "archived"].map((s) => `<option value="${s}" ${s === p.status ? "selected" : ""}>${s}</option>`).join("")}
          </select>
        </td>
      </tr>
    `).join("") : `<tr><td colspan="6" class="muted-txt">No pilot applications yet.</td></tr>`;

    const evs = Object.entries(data.event_counts || {});
    document.getElementById("adm-event-counts").innerHTML = evs.length
      ? evs.map(([k, v]) => `<span class="badge badge-neutral">${esc(k)}: ${esc(v)}</span>`).join("")
      : `<span class="muted-txt">No analytics events recorded yet.</span>`;

    // Feature Flags
    document.getElementById("adm-flags-list").innerHTML = (data.feature_flags || []).map((f) => `
      <div class="list-row">
        <div><strong>${esc(f.key)}</strong><div class="meta-txt">${esc(f.description)}</div></div>
        <button class="btn ${f.enabled ? "btn-primary" : "btn-secondary"}" onclick="toggleFlag('${esc(f.key)}', ${!f.enabled})" type="button">${f.enabled ? "ON" : "OFF"}</button>
      </div>
    `).join("");

    // Plan Config
    document.getElementById("adm-plans-list").innerHTML = (data.plans || []).map((p) => `
      <div class="card stack-sm">
        <div class="row-between wrap"><strong>${esc(p.name_en)} (${esc(p.plan_key)})</strong><span class="badge badge-neutral">${esc(p.billing_mode)}</span></div>
        <div class="grid-2">
          <div class="field"><label for="pl-m-${esc(p.plan_key)}">Monthly (USD)</label><input id="pl-m-${esc(p.plan_key)}" class="input" type="number" value="${esc(p.price_usd_monthly)}"></div>
          <div class="field"><label for="pl-y-${esc(p.plan_key)}">Yearly (USD)</label><input id="pl-y-${esc(p.plan_key)}" class="input" type="number" value="${esc(p.price_usd_yearly)}"></div>
          <div class="field"><label for="pl-o-${esc(p.plan_key)}">One-off (USD)</label><input id="pl-o-${esc(p.plan_key)}" class="input" type="number" value="${esc(p.price_usd_once)}"></div>
          <div class="field"><label for="pl-t-${esc(p.plan_key)}">Rule / Guarantee</label><input id="pl-t-${esc(p.plan_key)}" class="input" type="text" value="${esc(p.trial_rule_en)}"></div>
        </div>
        <button class="btn btn-secondary" onclick="savePlanConfig('${esc(p.plan_key)}')" type="button">Save plan config</button>
      </div>
    `).join("");

    // Families metadata only
    document.getElementById("adm-families-tbody").innerHTML = (data.families || []).map((f) => `
      <tr>
        <td><strong>${esc(f.family_name)}</strong> (#${f.id})</td>
        <td><span class="badge badge-neutral">${esc(f.plan_key)}</span></td>
        <td>${esc(f.member_count)}</td>
        <td>${f.is_demo ? `<span class="badge badge-watch">Demo</span>` : `<span class="badge badge-good">Live</span>`}</td>
        <td><button class="btn btn-secondary" onclick="openPhiModal(${f.id})" type="button">Request view</button></td>
      </tr>
    `).join("");

    // Audit & Consent logs
    document.getElementById("adm-audit-tbody").innerHTML = (data.audit_logs || []).map((a) => `
      <tr><td>${esc(a.created_at)}</td><td>${esc(a.actor_email || a.actor_role)}</td><td><strong>${esc(a.action)}</strong></td><td>${esc(a.target_type)}:${esc(a.target_id)}</td><td>${esc(a.reason)}</td></tr>
    `).join("");
    document.getElementById("adm-consent-tbody").innerHTML = (data.consent_logs || []).map((c) => `
      <tr><td>${esc(c.created_at)}</td><td>#${esc(c.member_id)}</td><td>${esc(c.actor_name)}</td><td>${esc(c.consent_type)}</td><td>${c.granted ? "Granted" : "Revoked"}</td></tr>
    `).join("");

    // Spec 2 Phase B Clinical & Programs overview
    try {
      const pb = await admFetch("/api/admin/phase-b");
      document.getElementById("adm-pb-rating").textContent = `Average Care Partner rating: ${pb.avg_call_rating != null ? pb.avg_call_rating + "/5" : "—"}`;
      document.getElementById("adm-pb-templates").innerHTML = (pb.program_templates || []).map((t) => `
        <div class="list-row">
          <div><strong>${esc(t.name_en)}</strong><div class="meta-txt">${esc(t.status)}${t.reviewer_name ? ` · ${esc(t.reviewer_name)}` : ""}</div></div>
          ${t.status === "approved" ? `<span class="badge badge-good">Approved</span>` : `<button class="btn btn-primary" onclick="approveTemplate(${t.id})" type="button">Approve</button>`}
        </div>`).join("");
      document.getElementById("adm-pb-rules").innerHTML = (pb.alert_rules || []).map((r) => `
        <div class="list-row">
          <div><strong>${esc(r.metric)} ${esc(r.operator)} ${esc(r.threshold_value)}</strong><div class="meta-txt">${esc(r.severity)} · ${esc(r.status)}</div></div>
          ${r.status === "approved" ? `<span class="badge badge-good">Approved</span>` : `<button class="btn btn-primary" onclick="approveRule(${r.id})" type="button">Approve</button>`}
        </div>`).join("");
      document.getElementById("adm-pb-orders").innerHTML = (pb.billing_orders || []).length ? pb.billing_orders.map((o) => `
        <div class="list-row">
          <div><strong>Order #${o.id} — ${esc(o.plan_key)}</strong><div class="meta-txt">Family #${o.family_id} · ${esc(o.currency)} ${(o.amount_cents / 100).toFixed(2)} · ${esc(o.provider)}</div></div>
          <span class="badge ${o.status === 'paid' ? 'badge-good' : 'badge-watch'}">${esc(o.status)}</span>
        </div>`).join("") : `<p class="muted-txt">No billing orders yet.</p>`;
    } catch (_) {}

    // Spec 2 Phase C Billing & Refunds overview
    try {
      const bl = await admFetch("/api/admin/billing");
      document.getElementById("adm-pc-refund-policy").textContent = bl.refund_policy_en || "";
      const subs = bl.subscriptions || [];
      document.getElementById("adm-pc-subs-tbody").innerHTML = subs.length ? subs.map((s) => `
        <tr>
          <td>#${s.family_id}</td>
          <td>${esc(s.plan_key)} (${esc(s.interval)})</td>
          <td>${esc(s.currency)} ${(s.amount_cents / 100).toFixed(2)}</td>
          <td><span class="badge ${s.status === "active" ? "badge-good" : (s.status === "past_due" || s.status === "downgraded" ? "badge-urgent" : "badge-watch")}">${esc(s.status)}</span></td>
          <td>${s.first_call_overdue_5d ? `<span class="badge badge-urgent">Day 5+ SLA</span>` : (s.first_call_completed_at ? "First call done" : `Retries: ${s.dunning_retry_count}`)}</td>
        </tr>`).join("") : `<tr><td colspan="5" class="muted-txt">No subscriptions yet.</td></tr>`;
      const invs = bl.invoices || [];
      document.getElementById("adm-pc-invs-tbody").innerHTML = invs.length ? invs.map((i) => `
        <tr>
          <td>${esc(i.invoice_number)}</td>
          <td>${esc(i.plan_key)}</td>
          <td>${esc(i.currency)} ${(i.amount_cents / 100).toFixed(2)}</td>
          <td><span class="badge ${i.status === "paid" ? "badge-good" : (i.status === "refunded" ? "badge-urgent" : "badge-watch")}">${esc(i.status)}</span></td>
          <td>${i.status === "paid" ? `<button class="btn btn-danger" onclick="admRefundInvoice(${i.id})" type="button">Refund</button>` : "—"}</td>
        </tr>`).join("") : `<tr><td colspan="5" class="muted-txt">No invoices yet.</td></tr>`;
      document.getElementById("adm-pc-coupons").innerHTML = (bl.coupons || []).map((c) => `
        <div class="list-row"><div><strong>${esc(c.code)}</strong><div class="meta-txt">Grants ${esc(c.grants_plan_key)} · ${c.duration_months}mo · ${c.redeemed_count}/${c.max_redemptions} used</div></div><span class="badge ${c.active ? "badge-good" : "badge-neutral"}">${c.active ? "Active" : "Off"}</span></div>`).join("");
    } catch (_) {}

    // Spec 2 Phase E Fasting & Festival Calendar
    try {
      const fc = await admFetch("/api/admin/fasting-calendar");
      const box = document.getElementById("adm-pe-fasting");
      if (box) {
        box.innerHTML = (fc.calendar || []).map((c) => `
          <div class="list-row">
            <div><strong>${esc(c.name_en)} (${esc(c.event_date)})</strong><div class="meta-txt">${esc(c.region)} · ${c.clinician_approved ? `Approved by ${esc(c.approved_by)}` : "Draft — pending clinical review"}</div></div>
            ${c.clinician_approved ? `<span class="badge badge-good">Approved</span>` : `<button class="btn btn-primary" onclick="admApproveFasting(${c.id})" type="button">Approve</button>`}
          </div>`).join("") || `<p class="muted-txt">No calendar entries yet.</p>`;
      }
    } catch (_) {}

    // Spec 2 Phase D Messaging & Cost overview
    try {
      const ms = await admFetch("/api/admin/messaging");
      const st = ms.stats || {};
      document.getElementById("adm-pd-stats").innerHTML = `
        <span class="badge badge-good">Delivered: ${st.delivered || 0}</span>
        <span class="badge badge-watch">SMS fallbacks: ${st.fallback_sms || 0}</span>
        <span class="badge badge-urgent">Failed: ${st.failed || 0}</span>
        <span class="badge badge-neutral">Dead-letter: ${st.dead_letter || 0}</span>`;
      document.getElementById("adm-pd-cost-tbody").innerHTML = (ms.per_family || []).length ? ms.per_family.map((f) => `
        <tr><td>${esc(f.family_name)} (#${f.family_id})</td><td>${f.utility_templates}</td><td>${f.sms_fallbacks}</td><td>${f.inbound}</td><td><strong>₹${Number(f.estimated_cost_inr || 0).toFixed(3)}</strong></td></tr>`).join("") : `<tr><td colspan="5" class="muted-txt">No messaging activity yet.</td></tr>`;
      document.getElementById("adm-pd-fails-tbody").innerHTML = (ms.failures || []).length ? ms.failures.map((x) => `
        <tr><td>${esc(x.created_at)}</td><td>#${x.family_id}</td><td>${esc(x.channel)}</td><td>${esc(x.template_key || "—")}</td><td><span class="badge ${x.status === "failed" ? "badge-urgent" : "badge-watch"}">${esc(x.status)}</span></td><td>${esc(x.error_detail || "—")}</td></tr>`).join("") : `<tr><td colspan="6" class="muted-txt">No delivery failures recorded.</td></tr>`;
    } catch (_) {}
  } catch (err) {
    showAdmShell(false, false);
    const errEl = document.getElementById("adm-auth-err");
    errEl.textContent = err.message;
    errEl.style.display = "block";
  }
}

async function updatePilotStatus(id, status) {
  await admFetch(`/api/admin/pilot/${id}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status }) });
  admToast(`Updated PILOT-${String(id).padStart(4, "0")} to ${status}`);
  loadAdminOverview();
}

async function toggleFlag(key, enabled) {
  await admFetch("/api/admin/flags", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key, enabled }) });
  admToast(`Flag ${key} set to ${enabled ? "ON" : "OFF"}`);
  loadAdminOverview();
}

async function savePlanConfig(key) {
  await admFetch("/api/admin/plans", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      plan_key: key,
      price_usd_monthly: +document.getElementById(`pl-m-${key}`).value,
      price_usd_yearly: +document.getElementById(`pl-y-${key}`).value,
      price_usd_once: +document.getElementById(`pl-o-${key}`).value,
      trial_rule_en: document.getElementById(`pl-t-${key}`).value,
    }),
  });
  admToast(`Saved ${key}`);
  loadAdminOverview();
}

function openPhiModal(famId) {
  phiTargetFamilyId = famId;
  document.getElementById("phi-reason").value = "";
  document.getElementById("phi-modal").classList.add("active");
}

async function submitPhiView(e) {
  e.preventDefault();
  const reason = document.getElementById("phi-reason").value.trim();
  const res = await admFetch("/api/admin/phi-view", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ family_id: phiTargetFamilyId, reason }),
  });
  document.getElementById("phi-modal").classList.remove("active");
  const box = document.getElementById("adm-phi-result");
  box.style.display = "block";
  box.textContent = `Logged view for family #${res.family_id}. Members: ${(res.members || []).map((m) => `${m.name} (${m.age})`).join(", ")}`;
  admToast("Reason recorded in audit log");
  loadAdminOverview();
}

async function approveTemplate(id) {
  await admFetch(`/api/program-templates/${id}/approve`, { method: "POST" });
  admToast("Program template approved");
  loadAdminOverview();
}

async function approveRule(id) {
  await admFetch(`/api/alert-rules/${id}/approve`, { method: "POST" });
  admToast("Alert rule approved");
  loadAdminOverview();
}

async function admAddFasting(e) {
  e.preventDefault();
  await admFetch("/api/admin/fasting-calendar", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event_date: document.getElementById("adm-fc-date").value, name_en: document.getElementById("adm-fc-name").value.trim() }),
  });
  document.getElementById("adm-fc-name").value = "";
  admToast("Added fasting calendar draft");
  loadAdminOverview();
}

async function admApproveFasting(id) {
  await admFetch(`/api/admin/fasting-calendar/${id}/approve`, { method: "POST" });
  admToast("Fasting calendar entry approved");
  loadAdminOverview();
}

async function admRefundInvoice(iid) {
  const reason = window.prompt("Refund reason:", "Customer requested refund");
  if (!reason) return;
  await admFetch("/api/admin/billing/refund", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ invoice_id: iid, reason }),
  });
  admToast("Refund issued & entitlements reverted");
  loadAdminOverview();
}

async function admCreateCoupon(e) {
  e.preventDefault();
  await admFetch("/api/admin/coupons", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      code: document.getElementById("adm-cp-code").value,
      grants_plan_key: document.getElementById("adm-cp-plan").value,
      duration_months: 1,
    }),
  });
  document.getElementById("adm-cp-code").value = "";
  admToast("Coupon created");
  loadAdminOverview();
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.innerHTML = window.iconSvg(el.getAttribute("data-icon"), parseInt(el.getAttribute("data-icon-size") || "20", 10));
  });
  if (isDemo()) document.getElementById("adm-demo-box").style.display = "block";
  if (admToken) loadAdminOverview();
});
