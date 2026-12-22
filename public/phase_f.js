// AarogyaMitr Spec 2 Phase F — Flag-gated Partner Code Redemption, Referral Credits
// & Independent Provider Directory inside Caregiver Settings.
// Strictly hidden when `partners` / `providers` feature flags are OFF.

async function pfSync() {
  if (!authToken || !currentUser || currentUser.role === "parent" || currentUser.role === "partner_admin") return;
  const pSlot = document.getElementById("cg-pf-partner-slot");
  const dSlot = document.getElementById("cg-pf-providers-slot");
  try {
    const cfg = await (await fetch(`${API_BASE}/api/public/config`)).json();
    const flags = (cfg && cfg.feature_flags) || {};

    if (pSlot) {
      if (!flags.partners) { pSlot.style.display = "none"; pSlot.innerHTML = ""; }
      else {
        const ref = await apiFetch("/api/referrals/me");
        const prefill = new URLSearchParams(window.location.search).get("partner_code") || "";
        pSlot.style.display = "flex";
        pSlot.innerHTML = `
          <div class="card stack-sm">
            <h2 class="card-title">${escapeHtml(t("pf.partner_code_title"))}</h2>
            <p class="muted-txt">${escapeHtml(t("pf.partner_code_sub"))}</p>
            <form class="inline-form" onsubmit="pfRedeemCode(event)">
              <label for="pf-partner-code" class="sr-only">${escapeHtml(t("pf.partner_code_title"))}</label>
              <input id="pf-partner-code" class="input" value="${escapeHtml(prefill)}" placeholder="NRIBANK2026" required>
              <button class="btn btn-primary" type="submit">${escapeHtml(t("pf.redeem_btn"))}</button>
            </form>
          </div>
          <div class="card stack-sm">
            <h2 class="card-title">${escapeHtml(t("pf.ref_title"))}</h2>
            <p class="muted-txt">${escapeHtml(t("pf.ref_sub"))}</p>
            <div class="row-between wrap">
              <strong style="font-size:1.1rem;">${escapeHtml(ref.referral_code || "")}</strong>
              <button class="btn btn-secondary" onclick="pfCopyRef('${escapeHtml(ref.referral_link || "")}')" type="button">${escapeHtml(t("pf.copy_ref"))}</button>
            </div>
            <div class="list-group">
              ${(ref.referrals || []).map((r) => `
                <div class="list-row"><span>${escapeHtml(r.code)}</span><span class="badge ${r.status === "converted" ? "badge-good" : (r.status === "rejected_fraud" ? "badge-urgent" : "badge-neutral")}">${escapeHtml(r.status)}</span></div>`).join("")}
            </div>
          </div>`;
      }
    }

    if (dSlot) {
      if (!flags.providers) { dSlot.style.display = "none"; dSlot.innerHTML = ""; }
      else {
        await pfLoadProviders("");
      }
    }
  } catch (_) {}
}

async function pfRedeemCode(e) {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/partners/redeem", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: document.getElementById("pf-partner-code").value.trim() }),
    });
    showToast(`Unlocked ${res.plan_key} (${res.months} months)`);
    document.getElementById("pf-partner-code").value = "";
  } catch (err) { showToast(err.message); }
}

function pfCopyRef(link) {
  const full = `${window.location.origin}${link}`;
  if (navigator.clipboard) navigator.clipboard.writeText(full).catch(() => {});
  showToast(t("pf.copied_ref"));
}

async function pfLoadProviders(city) {
  const dSlot = document.getElementById("cg-pf-providers-slot");
  if (!dSlot) return;
  try {
    const res = await apiFetch(`/api/providers${city ? `?city=${encodeURIComponent(city)}` : ""}`);
    const list = res.providers || [];
    dSlot.style.display = "flex";
    dSlot.innerHTML = `
      <div class="card stack-sm">
        <div class="row-between wrap">
          <h2 class="card-title">${escapeHtml(t("pf.prov_title"))}</h2>
          <div class="row-gap">
            <label for="pf-prov-city" class="sr-only">Filter city</label>
            <input id="pf-prov-city" class="input" style="min-height:40px;max-width:160px;" value="${escapeHtml(city)}" placeholder="City (Delhi, Mumbai)">
            <button class="btn btn-secondary" onclick="pfLoadProviders(document.getElementById('pf-prov-city').value.trim())" type="button">Filter</button>
          </div>
        </div>
        <div class="disclaimer-bar">${escapeHtml(t("pf.prov_notice"))}</div>
        <div class="list-group">
          ${list.map((p) => `
            <div class="list-row" style="flex-direction:column;align-items:flex-start;gap:0.35rem;">
              <div class="row-between wrap" style="width:100%;">
                <strong>${escapeHtml(p.name)}</strong>
                <span class="badge badge-neutral">${escapeHtml(p.label || "Independent provider")}</span>
              </div>
              <div class="meta-txt">${escapeHtml(p.provider_type)} · ${escapeHtml(p.city)} · ${escapeHtml(p.languages)} · ${escapeHtml(p.fee_notes)}</div>
              <button class="btn btn-secondary" onclick="pfRequestProvider(${p.id}, '${escapeHtml(p.name)}')" type="button">${escapeHtml(t("pf.request_btn"))}</button>
            </div>`).join("") || `<p class="muted-txt">${escapeHtml(t("pf.prov_empty"))}</p>`}
        </div>
      </div>`;
  } catch (_) { dSlot.style.display = "none"; }
}

async function pfRequestProvider(pid, name) {
  try {
    await apiFetch("/api/providers/request", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider_id: pid, member_id: activeMemberId, service_requested: `Intro request for ${name}`, preferred_time: "Morning IST" }),
    });
    showToast(t("pf.request_sent"));
  } catch (err) { showToast(err.message); }
}

const _pfPrevRenderApp = window.renderApp;
window.renderApp = function () {
  _pfPrevRenderApp();
  pfSync().catch(() => {});
};
