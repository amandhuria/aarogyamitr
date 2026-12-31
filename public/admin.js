// AarogyaMitr Spec 2 Phase A — Admin & Ops Console
let admToken = localStorage.getItem("aarogya_admin_token") || "";
let phiTargetFamilyId = null;

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function fmtDateIN(val) {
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

function fmtDateTimeIN(val) {
  if (!val) return "";
  const s = String(val).trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return fmtDateIN(s);
  let clean = s.includes("T") ? s : s.replace(" ", "T");
  if (!/(?:Z|[+-]\d{2}:\d{2})$/i.test(clean) && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(clean)) clean += "Z";
  const d = new Date(clean);
  if (Number.isNaN(d.getTime())) return s;
  try { return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "2-digit", year: "numeric", hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" }).format(d) + " IST"; } catch (_) { return s; }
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
      <tr><td>${esc(fmtDateTimeIN(a.created_at))}</td><td>${esc(a.actor_email || a.actor_role)}</td><td><strong>${esc(a.action)}</strong></td><td>${esc(a.target_type)}:${esc(a.target_id)}</td><td>${esc(a.reason)}</td></tr>
    `).join("");
    document.getElementById("adm-consent-tbody").innerHTML = (data.consent_logs || []).map((c) => `
      <tr><td>${esc(fmtDateTimeIN(c.created_at))}</td><td>#${esc(c.member_id)}</td><td>${esc(c.actor_name)}</td><td>${esc(c.consent_type)}</td><td>${c.granted ? "Granted" : "Revoked"}</td></tr>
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

    // Launch readiness checklist (booleans only, never secret values)
    try {
      const lr = await admFetch("/api/admin/launch-readiness");
      const rBox = document.getElementById("adm-readiness-list");
      if (rBox) {
        rBox.innerHTML = (lr.checks || []).map((c) => `
          <div class="list-row">
            <div><strong>${esc(c.label)}</strong><div class="meta-txt">${esc(c.detail)}</div></div>
            <span class="badge ${c.status === "ok" ? "badge-good" : (c.status === "block" ? "badge-urgent" : "badge-watch")}">${esc(c.status)}</span>
          </div>`).join("");
      }
    } catch (_) {}

    // Staff accounts & Care Partner assignments
    try {
      const sf = await admFetch("/api/admin/staff");
      const sBox = document.getElementById("adm-staff-list");
      if (sBox) {
        sBox.innerHTML = (sf.staff || []).map((u) => `
          <div class="list-row">
            <div><strong>${esc(u.full_name)} (#${u.id})</strong><div class="meta-txt">${esc(u.email)}${u.is_demo ? " · Demo" : ""}</div></div>
            <span class="badge badge-neem">${esc(u.role)}</span>
          </div>`).join("") || `<p class="muted-txt">No staff accounts yet.</p>`;
      }
      const aBox = document.getElementById("adm-assign-list");
      if (aBox) {
        aBox.innerHTML = (sf.assignments || []).map((a) => `
          <div class="list-row"><span>${esc(a.family_name)} (#${a.family_id}) &rarr; <strong>${esc(a.care_partner_name)}</strong></span><span class="badge ${a.status === "active" ? "badge-good" : "badge-neutral"}">${esc(a.status)}</span></div>`).join("");
      }
    } catch (_) {}

    // Spec 2 Phase F Partners, Directory & Unit Economics
    try {
      const prt = await admFetch("/api/admin/partners");
      document.getElementById("adm-pf-partners-tbody").innerHTML = (prt.partners || []).map((p) => `
        <tr><td><strong>${esc(p.name)}</strong></td><td>${esc(p.partner_type)}</td><td>${p.min_cohort_size}</td><td><a href="${esc(p.landing_url)}?ff=partners" target="_blank" rel="noopener">${esc(p.landing_url)}</a></td><td><button class="btn btn-secondary" onclick="admAddCodePack(${p.id})" type="button">+ Code pack</button></td></tr>`).join("") || `<tr><td colspan="5" class="muted-txt">No partners yet.</td></tr>`;
      document.getElementById("adm-pf-codes-tbody").innerHTML = (prt.codes || []).map((c) => `
        <tr><td><strong>${esc(c.code)}</strong></td><td>#${c.partner_id}</td><td>${esc(c.plan_key)}</td><td>${c.months}</td><td>${c.seats_used} / ${c.seats_total}</td><td>${esc(c.expires_at ? fmtDateIN(c.expires_at) : "—")}</td></tr>`).join("") || `<tr><td colspan="6" class="muted-txt">No code packs yet.</td></tr>`;
    } catch (_) {}

    try {
      const pv = await admFetch("/api/admin/providers");
      document.getElementById("adm-pf-providers").innerHTML = (pv.providers || []).map((p) => `
        <div class="list-row"><div><strong>${esc(p.name)}</strong><div class="meta-txt">${esc(p.provider_type)} · ${esc(p.city)} · ${esc(p.fee_notes)}</div></div><span class="badge badge-good">${esc(p.verified_status)}</span></div>`).join("");
      document.getElementById("adm-pf-leads-tbody").innerHTML = (pv.leads || []).map((l) => `
        <tr><td>#${l.family_id}</td><td>${esc(l.provider_name)}</td><td>${esc(l.service_requested)}</td><td><span class="badge badge-watch">${esc(l.status)}</span></td><td><select class="input" style="min-height:40px;" onchange="admUpdateLead(${l.id}, this.value)">${["new","contacted","booked","closed"].map((s) => `<option value="${s}" ${s === l.status ? "selected" : ""}>${s}</option>`).join("")}</select></td></tr>`).join("") || `<tr><td colspan="5" class="muted-txt">No referral leads yet.</td></tr>`;
    } catch (_) {}

    try {
      const ec = await admFetch("/api/admin/economics");
      const k = ec.kpis || {};
      const tot = ec.totals || {};
      document.getElementById("adm-pf-kpi-grid").innerHTML = `
        <div class="vital-tile"><span class="meta-txt">Activation (families)</span><strong>${(k.activation && k.activation.families_total) || 0}</strong></div>
        <div class="vital-tile"><span class="meta-txt">Engagement (meals)</span><strong>${(k.engagement && k.engagement.meals_logged) || 0}</strong></div>
        <div class="vital-tile"><span class="meta-txt">Delivery (calls)</span><strong>${(k.delivery && k.delivery.completed_calls) || 0}</strong></div>
        <div class="vital-tile"><span class="meta-txt">Revenue (INR)</span><strong>₹${Number(tot.revenue_inr || 0).toFixed(0)}</strong></div>
        <div class="vital-tile"><span class="meta-txt">Total cost (INR)</span><strong>₹${Number(tot.total_cost_inr || 0).toFixed(0)}</strong></div>
        <div class="vital-tile"><span class="meta-txt">Gross margin (INR)</span><strong>₹${Number(tot.gross_margin_inr || 0).toFixed(0)}</strong></div>`;
      document.getElementById("adm-pf-econ-tbody").innerHTML = (ec.per_family || []).map((f) => `
        <tr><td>${esc(f.family_name)} (#${f.family_id})</td><td>${esc(f.plan_key)} / ${esc(f.channel)}</td><td>₹${Number(f.revenue_inr).toFixed(2)}</td><td>₹${Number(f.care_partner_cost_inr).toFixed(2)}</td><td>₹${Number(f.messaging_cost_inr).toFixed(2)}</td><td><strong>₹${Number(f.gross_margin_inr).toFixed(2)}</strong></td></tr>`).join("");
      document.getElementById("adm-pf-by-plan").innerHTML = (ec.by_plan || []).map((b) => `<div class="list-row"><strong>${esc(b.key)} (${b.families})</strong><span>Rev ₹${Number(b.revenue_inr).toFixed(0)} · Margin ₹${Number(b.gross_margin_inr).toFixed(0)}</span></div>`).join("");
      document.getElementById("adm-pf-by-chan").innerHTML = (ec.by_channel || []).map((b) => `<div class="list-row"><strong>${esc(b.key)} (${b.families})</strong><span>Rev ₹${Number(b.revenue_inr).toFixed(0)} · Margin ₹${Number(b.gross_margin_inr).toFixed(0)}</span></div>`).join("");
    } catch (_) {}

    // Spec 2 Phase E Fasting & Festival Calendar
    try {
      const fc = await admFetch("/api/admin/fasting-calendar");
      const box = document.getElementById("adm-pe-fasting");
      if (box) {
        box.innerHTML = (fc.calendar || []).map((c) => `
          <div class="list-row">
            <div><strong>${esc(c.name_en)} (${esc(fmtDateIN(c.event_date))})</strong><div class="meta-txt">${esc(c.region)} · ${c.clinician_approved ? `Approved by ${esc(c.approved_by)}` : "Draft — pending clinical review"}</div></div>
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
        <tr><td>${esc(fmtDateTimeIN(x.created_at))}</td><td>#${x.family_id}</td><td>${esc(x.channel)}</td><td>${esc(x.template_key || "—")}</td><td><span class="badge ${x.status === "failed" ? "badge-urgent" : "badge-watch"}">${esc(x.status)}</span></td><td>${esc(x.error_detail || "—")}</td></tr>`).join("") : `<tr><td colspan="6" class="muted-txt">No delivery failures recorded.</td></tr>`;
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

async function admCreatePartner(e) {
  e.preventDefault();
  await admFetch("/api/admin/partners", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: document.getElementById("adm-prt-name").value.trim(), partner_type: document.getElementById("adm-prt-type").value }),
  });
  document.getElementById("adm-prt-name").value = "";
  admToast("Partner created");
  loadAdminOverview();
}

async function admAddCodePack(pid) {
  const code = window.prompt("New partner code (e.g. CORP2026):", "");
  if (!code) return;
  await admFetch(`/api/admin/partners/${pid}/codes`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code: code.trim(), seats_total: 25, plan_key: "family", months: 3 }),
  });
  admToast("Code pack issued");
  loadAdminOverview();
}

async function admUpdateLead(lid, status) {
  await admFetch(`/api/admin/providers/leads/${lid}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  admToast(`Lead #${lid} marked ${status}`);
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

async function admBackupNow() {
  try {
    const res = await admFetch("/api/admin/backup-now", { method: "POST" });
    admToast(res.ok ? `Backup created: ${res.filename}` : "Backup skipped");
    loadAdminOverview();
  } catch (err) { admToast(err.message); }
}

async function admRunSmokeTest() {
  const box = document.getElementById("adm-smoke-result");
  if (box) { box.style.display = "block"; box.innerHTML = `<div class="list-row"><span>Running live checks against Gemini 2.5, Stripe, and Meta WhatsApp...</span></div>`; }
  try {
    const res = await admFetch("/api/admin/smoke-test", { method: "POST" });
    const rows = Object.entries(res.results || {}).map(([k, v]) => `
      <div class="list-row">
        <div><strong>${esc(k)}</strong><div class="meta-txt">${esc(v.detail || "")}</div></div>
        <span class="badge ${v.ok ? "badge-good" : "badge-urgent"}">${v.ok ? "PASS" : "FAIL"}</span>
      </div>`).join("");
    if (box) box.innerHTML = rows;
    admToast("Live smoke test complete");
  } catch (err) {
    if (box) box.innerHTML = `<div class="urgent-box">${esc(err.message)}</div>`;
  }
}

async function admApplyFlagPreset(preset) {
  try {
    const res = await admFetch("/api/admin/flags/preset", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset }),
    });
    admToast(`Applied preset: ${res.preset} (${res.enabled.length} ON)`);
    loadAdminOverview();
  } catch (err) { admToast(err.message); }
}

async function admCreateStaff(e) {
  e.preventDefault();
  try {
    const res = await admFetch("/api/admin/staff", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: document.getElementById("adm-st-name").value.trim(),
        email: document.getElementById("adm-st-email").value.trim(),
        role: document.getElementById("adm-st-role").value,
        password: document.getElementById("adm-st-pass").value,
      }),
    });
    document.getElementById("adm-st-name").value = "";
    document.getElementById("adm-st-email").value = "";
    document.getElementById("adm-st-pass").value = "";
    admToast(`Created ${res.role} account (#${res.id})`);
    loadAdminOverview();
  } catch (err) { admToast(err.message); }
}

async function admAssignCp(e) {
  e.preventDefault();
  try {
    await admFetch("/api/admin/assignments", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        family_id: +document.getElementById("adm-as-fam").value,
        care_partner_user_id: +document.getElementById("adm-as-cp").value,
      }),
    });
    admToast("Care Partner assigned");
    loadAdminOverview();
  } catch (err) { admToast(err.message); }
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.innerHTML = window.iconSvg(el.getAttribute("data-icon"), parseInt(el.getAttribute("data-icon-size") || "20", 10));
  });
  if (isDemo()) {
    try {
      const cfg = await (await fetch("/api/public/config")).json();
      if (cfg.demo_enabled !== false) document.getElementById("adm-demo-box").style.display = "block";
    } catch (_) {
      document.getElementById("adm-demo-box").style.display = "block";
    }
  }
  if (admToken) loadAdminOverview();
});
