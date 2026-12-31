// AarogyaMitr Spec 2 Phase C — Flag-gated Subscriptions, Customer Portal & Entitlements UI
// Strictly hidden when the `billing` feature flag is OFF. Never collects card numbers.

let pcSubData = null;
let pcPublicCfg = null;
let pcCurrency = localStorage.getItem("aarogya_currency") || "INR";

function pcFmtMoney(usd, currency, cfg) {
  const cur = (cfg && cfg.currencies && cfg.currencies[currency]) || { symbol: "US$", rate_from_usd: 1.0 };
  const val = Math.round(Number(usd || 0) * Number(cur.rate_from_usd || 1));
  return `${cur.symbol}${val}`;
}

async function pcSync() {
  if (!authToken || !currentUser || currentUser.role === "parent") return;
  const bannerSlot = document.getElementById("cg-billing-banner");
  const panelSlot = document.getElementById("cg-billing-panel");
  if (!panelSlot) return;
  try {
    const cfgRes = await fetch(`${API_BASE}/api/public/config`);
    pcPublicCfg = await cfgRes.json();
    const billingOn = Boolean(pcPublicCfg && pcPublicCfg.feature_flags && pcPublicCfg.feature_flags.billing);
    if (!billingOn) {
      if (bannerSlot) { bannerSlot.style.display = "none"; bannerSlot.innerHTML = ""; }
      panelSlot.style.display = "none";
      panelSlot.innerHTML = "";
      return;
    }
    pcSubData = await apiFetch("/api/billing/subscription");
    pcRenderBanner();
    pcRenderPanel();
  } catch (_) {
    if (panelSlot) panelSlot.style.display = "none";
  }
}

function pcRenderBanner() {
  const slot = document.getElementById("cg-billing-banner");
  if (!slot || !pcSubData) return;
  const sub = pcSubData.subscription;
  const msgs = [];
  if (pcSubData.dunning_banner && sub) {
    msgs.push(`<div class="urgent-box stack-sm" role="alert">
      <strong>${window.iconSvg("alert-triangle", 18)} ${escapeHtml(t(sub.status === "downgraded" ? "pc.downgraded_title" : "pc.dunning_title"))}</strong>
      <p class="body-txt" style="color:inherit;">${escapeHtml(sub.last_payment_error || t("pc.dunning_sub"))}</p>
      <button class="btn btn-secondary" onclick="switchCaregiverTab('settings')" type="button">${escapeHtml(t("pc.manage_billing"))}</button>
    </div>`);
  }
  if (pcSubData.first_call_overdue_5d) {
    msgs.push(`<div class="watch-box stack-sm" role="status">
      <strong>${window.iconSvg("phone", 18)} ${escapeHtml(t("pc.first_call_sla_title"))}</strong>
      <p class="body-txt" style="color:inherit;">${escapeHtml(t("pc.first_call_sla_sub"))}</p>
    </div>`);
  }
  slot.style.display = msgs.length ? "flex" : "none";
  slot.innerHTML = msgs.join("");
}

function pcSetCurrency(cur) {
  pcCurrency = cur;
  localStorage.setItem("aarogya_currency", cur);
  pcRenderPanel();
}

function pcRenderPanel() {
  const slot = document.getElementById("cg-billing-panel");
  if (!slot || !pcSubData || !pcPublicCfg) return;
  const isHi = window.AM_I18N.getLang() === "hi";
  const sub = pcSubData.subscription;
  const plans = (pcPublicCfg.plans || []).filter((p) => ["free", "family", "care_circle", "program_90d"].includes(p.plan_key));
  const curKeys = Object.keys(pcPublicCfg.currencies || { USD: {} });
  const used = Number(pcSubData.food_ai_used_month || 0);
  const quota = Math.max(1, Number(pcSubData.food_ai_quota || 20));
  const qPct = Math.min(100, Math.round((used / quota) * 100));
  const invs = pcSubData.invoices || [];

  slot.style.display = "flex";
  slot.innerHTML = `
    <div class="card stack-sm">
      <div class="row-between wrap">
        <div>
          <h2 class="card-title">${escapeHtml(t("pc.billing_title"))}</h2>
          <p class="meta-txt">${escapeHtml(t("pc.current_plan"))}: <strong>${escapeHtml(pcSubData.plan_key)}</strong>${sub ? ` · ${escapeHtml(sub.status)}${sub.cancel_at_period_end ? " (cancels at period end)" : ""}` : ""}</p>
        </div>
        <div class="field" style="min-width:130px;">
          <label for="pc-currency-sel" class="sr-only">${escapeHtml(t("pc.currency"))}</label>
          <select id="pc-currency-sel" class="input" style="min-height:42px;" onchange="pcSetCurrency(this.value)">
            ${curKeys.map((k) => `<option value="${k}" ${k === pcCurrency ? "selected" : ""}>${escapeHtml(k)}</option>`).join("")}
          </select>
        </div>
      </div>

      ${sub && sub.plan_key === "care_circle" && sub.status === "trialing" ? `
        <div class="consent-box"><strong>${escapeHtml(t("pc.fcg_title"))}</strong><div class="meta-txt">${escapeHtml(t("pc.fcg_sub", { date: window.AM_I18N.formatDateIN(sub.trial_end) }))}</div></div>` : ""}

      <div class="progress-row">
        <div class="row-between"><span class="meta-txt">${escapeHtml(t("pc.food_ai_usage"))}</span><strong>${used} / ${quota}</strong></div>
        <div class="progress-track"><div class="progress-fill ${qPct >= 90 ? "turmeric" : "good"}" style="width:${qPct}%"></div></div>
      </div>

      <div class="grid-2">
        ${plans.map((p) => {
          const isCur = p.plan_key === pcSubData.plan_key;
          let priceLbl = t("pc.free_lbl");
          let actionBtn = "";
          if (p.billing_mode === "one_off") {
            priceLbl = `${pcFmtMoney(p.price_usd_once, pcCurrency, pcPublicCfg)} once`;
            actionBtn = `<button class="btn btn-secondary btn-full" onclick="pcCheckout('${p.plan_key}','once')" type="button">${escapeHtml(t("pc.buy_once"))}</button>`;
          } else if (p.billing_mode === "subscription") {
            priceLbl = `${pcFmtMoney(p.price_usd_monthly, pcCurrency, pcPublicCfg)}/mo${p.price_usd_yearly > 0 ? ` · ${pcFmtMoney(p.price_usd_yearly, pcCurrency, pcPublicCfg)}/yr` : ""}`;
            actionBtn = isCur
              ? `<span class="badge badge-good" style="align-self:flex-start;">${escapeHtml(t("pc.active_badge"))}</span>`
              : `<div class="row-gap wrap"><button class="btn btn-primary" onclick="pcCheckout('${p.plan_key}','month')" type="button">${escapeHtml(t("pc.choose_monthly"))}</button>${p.price_usd_yearly > 0 ? `<button class="btn btn-secondary" onclick="pcCheckout('${p.plan_key}','year')" type="button">${escapeHtml(t("pc.choose_yearly"))}</button>` : ""}</div>`;
          } else if (!isCur) {
            actionBtn = `<button class="btn btn-secondary btn-full" onclick="pcChangePlan('free','month')" type="button">${escapeHtml(t("pc.switch_free"))}</button>`;
          }
          return `<div class="card stack-sm" style="${isCur ? "border-color:var(--neem);" : ""}">
            <div class="row-between"><strong>${escapeHtml(isHi ? p.name_hi : p.name_en)}</strong><span class="meta-txt">${escapeHtml(priceLbl)}</span></div>
            <p class="meta-txt">${escapeHtml(isHi ? p.summary_hi : p.summary_en)}</p>
            ${actionBtn}
          </div>`;
        }).join("")}
      </div>

      ${sub && sub.plan_key !== "free" && !sub.cancel_at_period_end ? `
        <div class="row-between wrap" style="border-top:1px solid var(--border);padding-top:0.75rem;">
          <span class="meta-txt">${escapeHtml(t("pc.portal_note"))}</span>
          <button class="btn btn-danger" onclick="pcCancelSub()" type="button">${escapeHtml(t("pc.cancel_sub"))}</button>
        </div>` : ""}

      <form class="inline-form" onsubmit="pcRedeemCoupon(event)" style="border-top:1px solid var(--border);padding-top:0.75rem;">
        <label for="pc-coupon-input" class="sr-only">${escapeHtml(t("pc.coupon_ph"))}</label>
        <input id="pc-coupon-input" class="input" placeholder="WELCOME30">
        <button class="btn btn-secondary" type="submit">${escapeHtml(t("pc.redeem"))}</button>
      </form>

      <div class="stack-sm" style="border-top:1px solid var(--border);padding-top:0.75rem;">
        <h3 class="section-title">${escapeHtml(t("pc.invoices_title"))}</h3>
        <div class="list-group">
          ${invs.length ? invs.map((i) => `<div class="list-row">
            <div><strong>${escapeHtml(i.invoice_number)} — ${escapeHtml(i.plan_key)}</strong><div class="meta-txt">${escapeHtml(i.currency)} ${(i.amount_cents / 100).toFixed(2)} · ${escapeHtml(i.status)}</div></div>
            <button class="btn btn-secondary" onclick="pcOpenReceipt(${i.id})" type="button">${escapeHtml(t("pc.receipt"))}</button>
          </div>`).join("") : `<p class="muted-txt">${escapeHtml(t("pc.no_invoices"))}</p>`}
        </div>
      </div>

      <p class="meta-txt">${escapeHtml(isHi ? (pcSubData.refund_policy_hi || "") : (pcSubData.refund_policy_en || ""))}</p>
    </div>`;
}

async function pcCheckout(planKey, interval) {
  try {
    const res = await apiFetch("/api/billing/checkout", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan_key: planKey, interval, currency: pcCurrency }),
    });
    if (res.checkout_url) window.location.href = res.checkout_url;
  } catch (err) { showToast(err.message); }
}

async function pcChangePlan(planKey, interval) {
  try {
    await apiFetch("/api/billing/subscription/change", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan_key: planKey, interval, currency: pcCurrency }),
    });
    showToast(t("toast.saved"));
    await pcSync();
  } catch (err) { showToast(err.message); }
}

async function pcCancelSub() {
  openConfirm(t("pc.cancel_confirm"), async () => {
    try {
      await apiFetch("/api/billing/subscription/cancel", { method: "POST" });
      showToast(t("toast.saved"));
      await pcSync();
    } catch (err) { showToast(err.message); }
  }, t("pc.cancel_sub"));
}

async function pcRedeemCoupon(e) {
  e.preventDefault();
  const code = document.getElementById("pc-coupon-input").value.trim();
  if (!code) return;
  try {
    const res = await apiFetch("/api/billing/redeem-coupon", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    showToast(`Applied ${res.code} (${res.granted_plan_key})`);
    document.getElementById("pc-coupon-input").value = "";
    await pcSync();
  } catch (err) { showToast(err.message); }
}

async function pcOpenReceipt(iid) {
  const r = await fetch(`/api/billing/invoices/${iid}/receipt`, {
    headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
  });
  if (!r.ok) { showToast("Could not load receipt"); return; }
  window.open(URL.createObjectURL(await r.blob()), "_blank");
}

// Hook cleanly after existing Phase B renderApp wrapper
const _pcPrevRenderApp = window.renderApp;
window.renderApp = function () {
  _pcPrevRenderApp();
  pcSync().catch(() => {});
};
