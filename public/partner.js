// AarogyaMitr Spec 2 Phase F — Partner Admin Portal (zero individual PII/PHI)
let prtToken = localStorage.getItem("aarogya_partner_token") || "";

function prtEsc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function prtFmtDateIN(val) {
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

function prtDemo() {
  return new URLSearchParams(window.location.search).get("demo") === "1";
}

function prtToast(msg) {
  const w = document.getElementById("prt-toasts");
  const d = document.createElement("div");
  d.className = "toast-item";
  d.textContent = msg;
  w.appendChild(d);
  setTimeout(() => d.remove(), 2600);
}

async function prtFetch(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (prtToken) headers["Authorization"] = `Bearer ${prtToken}`;
  const r = await fetch(path, { ...opts, headers });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(d.error || `HTTP ${r.status}`); e.status = r.status; throw e; }
  return d;
}

function showPrtShell(show, demo) {
  document.getElementById("prt-auth").style.display = show ? "none" : "block";
  document.getElementById("prt-shell").style.display = show ? "flex" : "none";
  document.getElementById("prt-demo-banner").style.display = show && demo ? "flex" : "none";
  document.body.classList.toggle("has-demo", Boolean(show && demo));
}

async function prtLogin(e) {
  e.preventDefault();
  const errEl = document.getElementById("prt-auth-err");
  errEl.style.display = "none";
  try {
    const res = await prtFetch("/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: document.getElementById("prt-email").value, password: document.getElementById("prt-pass").value }),
    });
    prtToken = res.token;
    localStorage.setItem("aarogya_partner_token", prtToken);
    await loadPrtDash();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.style.display = "block";
  }
}

async function prtDemoLogin() {
  try {
    const res = await prtFetch("/api/auth/demo", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: "partner_admin", demo_mode: true }),
    });
    prtToken = res.token;
    localStorage.setItem("aarogya_partner_token", prtToken);
    await loadPrtDash();
  } catch (err) { prtToast(err.message); }
}

async function prtLogout() {
  try { if (prtToken) await prtFetch("/api/auth/logout", { method: "POST" }); } catch (_) {}
  prtToken = "";
  localStorage.removeItem("aarogya_partner_token");
  showPrtShell(false, false);
}

async function loadPrtDash() {
  try {
    const d = await prtFetch("/api/partner/dashboard");
    showPrtShell(true, prtDemo());
    const p = d.partner || {};
    document.getElementById("prt-name").textContent = p.name || "Partner portal";
    document.getElementById("prt-sub").textContent = `${p.partner_type || "partner"} · Min cohort size: ${p.min_cohort_size || 10} families`;
    document.getElementById("prt-landing-link").href = `${p.landing_url || "/p/nri-bank-demo"}?ff=partners`;

    document.getElementById("prt-kpi-row").innerHTML = `
      <div class="vital-tile"><span class="meta-txt">Activations</span><strong>${d.activations || 0}</strong></div>
      <div class="vital-tile"><span class="meta-txt">Active families</span><strong>${d.active_families || 0}</strong></div>
      <div class="vital-tile"><span class="meta-txt">Avg adherence</span><strong>${d.avg_adherence_pct == null ? "—" : `${d.avg_adherence_pct}%`}</strong></div>
      <div class="vital-tile"><span class="meta-txt">Programs done</span><strong>${d.program_completions == null ? "—" : d.program_completions}</strong></div>`;

    const notice = document.getElementById("prt-cohort-notice");
    if (d.cohort_below_threshold) {
      notice.style.display = "block";
      notice.textContent = `${d.cohort_message} — at least ${p.min_cohort_size || 10} active families are needed before aggregate adherence and completion metrics are displayed.`;
    } else {
      notice.style.display = "none";
    }

    const codes = d.code_packs || [];
    document.getElementById("prt-codes-tbody").innerHTML = codes.length ? codes.map((c) => `
      <tr>
        <td><strong>${prtEsc(c.code)}</strong></td>
        <td>${prtEsc(c.plan_key)}</td>
        <td>${c.months}</td>
        <td>${c.seats_used} / ${c.seats_total}</td>
        <td>${prtEsc(c.expires_at ? prtFmtDateIN(c.expires_at) : "—")}</td>
        <td><span class="badge ${c.status === "active" ? "badge-good" : "badge-neutral"}">${prtEsc(c.status)}</span></td>
      </tr>`).join("") : `<tr><td colspan="6" class="muted-txt">No code packs issued yet.</td></tr>`;
  } catch (err) {
    showPrtShell(false, false);
    const errEl = document.getElementById("prt-auth-err");
    errEl.textContent = err.message;
    errEl.style.display = "block";
  }
}

async function prtDownloadCsv() {
  const r = await fetch("/api/partner/reconciliation.csv", { headers: prtToken ? { Authorization: `Bearer ${prtToken}` } : {} });
  if (!r.ok) { prtToast("Export failed"); return; }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await r.blob());
  a.download = "partner-reconciliation.csv";
  a.click();
  prtToast("Reconciliation CSV downloaded");
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.innerHTML = window.iconSvg(el.getAttribute("data-icon"), parseInt(el.getAttribute("data-icon-size") || "20", 10));
  });
  if (prtDemo()) {
    try {
      const cfg = await (await fetch("/api/public/config")).json();
      if (cfg.demo_enabled !== false) document.getElementById("prt-demo-box").style.display = "block";
    } catch (_) {
      document.getElementById("prt-demo-box").style.display = "block";
    }
  }
  if (prtToken) loadPrtDash();
});
