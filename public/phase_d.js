// AarogyaMitr Spec 2 Phase D — Flag-gated Caregiver WhatsApp Opt-in Card
// Strictly hidden when the `whatsapp` feature flag is OFF.

async function pdSync() {
  if (!authToken || !activeMemberId || !currentUser || currentUser.role === "parent") return;
  const slot = document.getElementById("cg-whatsapp-panel");
  if (!slot) return;
  try {
    const cfg = await (await fetch(`${API_BASE}/api/public/config`)).json();
    if (!(cfg && cfg.feature_flags && cfg.feature_flags.whatsapp)) {
      slot.style.display = "none"; slot.innerHTML = ""; return;
    }
    const res = await apiFetch(`/api/whatsapp/opt-in?member_id=${activeMemberId}`);
    const opt = res.opt_in;
    const isHi = window.AM_I18N.getLang() === "hi";
    slot.style.display = "flex";
    slot.innerHTML = `
      <div class="card stack-sm">
        <div class="row-between wrap">
          <h2 class="card-title">${escapeHtml(t("pd.wa_title"))}</h2>
          <span class="badge ${opt && opt.status === "opted_in" ? "badge-good" : (opt && opt.status === "opted_out" ? "badge-urgent" : "badge-neutral")}">${escapeHtml(opt ? opt.status : t("pd.not_set"))}</span>
        </div>
        <p class="muted-txt">${escapeHtml(t("pd.wa_sub"))}</p>
        <form class="stack-sm" onsubmit="pdSaveOptIn(event)">
          <div class="grid-2">
            <div class="field"><label for="pd-wa-phone">${escapeHtml(t("pd.wa_phone"))}</label><input id="pd-wa-phone" class="input" type="tel" placeholder="+919876543210" value="${escapeHtml(opt ? opt.phone_e164 : "")}" required></div>
            <div class="field"><label for="pd-wa-lang">${escapeHtml(t("me.language"))}</label><select id="pd-wa-lang" class="input"><option value="hi" ${(!opt || opt.language === "hi") ? "selected" : ""}>${isHi ? "हिन्दी" : "Hindi"}</option><option value="en" ${(opt && opt.language === "en") ? "selected" : ""}>English</option></select></div>
          </div>
          <button class="btn btn-primary" type="submit">${escapeHtml(t("pd.wa_send_optin"))}</button>
        </form>
      </div>`;
  } catch (_) {
    slot.style.display = "none";
  }
}

async function pdSaveOptIn(e) {
  e.preventDefault();
  try {
    await apiFetch("/api/whatsapp/opt-in", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        member_id: activeMemberId,
        phone_e164: document.getElementById("pd-wa-phone").value.trim(),
        language: document.getElementById("pd-wa-lang").value,
      }),
    });
    showToast(t("toast.saved"));
    await pdSync();
  } catch (err) { showToast(err.message); }
}

const _pdPrevRenderApp = window.renderApp;
window.renderApp = function () {
  _pdPrevRenderApp();
  pdSync().catch(() => {});
};
