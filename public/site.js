// AarogyaMitr Spec 2 Phase A — Public Site & Config-Driven Pilot Funnel
let pubConfig = null;
let siteLang = localStorage.getItem("aarogya_lang") || "en";

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function hydrateIcons() {
  document.querySelectorAll("[data-icon]").forEach((el) => {
    el.innerHTML = window.iconSvg(el.getAttribute("data-icon"), parseInt(el.getAttribute("data-icon-size") || "20", 10));
  });
}

function hasAnalyticsConsent() {
  return localStorage.getItem("aarogya_cookie_consent") === "accepted";
}

function setCookieConsent(accepted) {
  localStorage.setItem("aarogya_cookie_consent", accepted ? "accepted" : "declined");
  document.getElementById("cookie-banner").style.display = "none";
  if (accepted) sendEvent("landing_view", { lang: siteLang });
}

function sendEvent(name, props) {
  if (!hasAnalyticsConsent()) return;
  let anon = localStorage.getItem("aarogya_anon_id");
  if (!anon) {
    anon = "a_" + Math.random().toString(36).slice(2, 12);
    localStorage.setItem("aarogya_anon_id", anon);
  }
  fetch("/api/events", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event_name: name, anon_id: anon, props: props || {} }),
  }).catch(() => {});
}

const SITE_COPY = {
  en: {
    how: "How it works", pricing: "Pricing", partners: "For partners", safety: "Safety and privacy", faq: "FAQ",
    apply: "Apply for pilot", login: "Sign in",
    eyebrow: "Built for NRI families and parents in India",
    title: "Know your parents are OK, and get help when they're not.",
    sub: "A simple daily care screen for your parents in India, clear check-ins for you abroad, and an accountable human Care Partner who calls every week in their language.",
    cta2: "See pricing",
    disc: "General wellness guidance, not medical advice. Check with your doctor.",
    pricingTitle: "Simple per-family pricing",
    pricingSub: "One price per family, not per parent. Pay after your first Care Partner call guarantee. Cancel anytime.",
    placeholderNote: "Placeholder pricing — final amounts, tax treatment, and launch currencies are pending confirmation before billing goes live.",
    pilotTitle: "Apply for the pilot",
    pilotSub: "Takes under 2 minutes. We will contact you with onboarding availability."
  },
  hi: {
    how: "यह कैसे काम करता है", pricing: "योजनाएँ और मूल्य", partners: "साझेदारों के लिए", safety: "सुरक्षा और गोपनीयता", faq: "सवाल-जवाब",
    apply: "पायलट के लिए आवेदन करें", login: "लॉग इन",
    eyebrow: "विदेश में रहने वाले परिवारों और भारत में माता-पिता के लिए",
    title: "जानें कि आपके माता-पिता ठीक हैं, और ज़रूरत पड़ने पर मदद पाएं।",
    sub: "भारत में माता-पिता के लिए सरल दैनिक स्क्रीन, आपके लिए स्पष्ट जानकारी, और हर सप्ताह उनकी भाषा में कॉल करने वाला एक ज़िम्मेदार केयर पार्टनर।",
    cta2: "मूल्य देखें",
    disc: "यह सामान्य स्वास्थ्य मार्गदर्शन है, चिकित्सकीय सलाह नहीं। कृपया अपने डॉक्टर से परामर्श करें।",
    pricingTitle: "पूरे परिवार के लिए सरल मूल्य",
    pricingSub: "प्रति परिवार एक ही शुल्क। पहली कॉल गारंटी के बाद भुगतान। कभी भी रद्द करें।",
    placeholderNote: "यह प्रारंभिक मूल्य हैं — बिलिंग शुरू होने से पहले अंतिम राशि और कर की पुष्टि बाकी है।",
    pilotTitle: "पायलट के लिए आवेदन करें",
    pilotSub: "2 मिनट से भी कम समय लगता है। हम आपसे संपर्क करेंगे।"
  }
};

function setSiteLang(lang) {
  siteLang = lang === "hi" ? "hi" : "en";
  localStorage.setItem("aarogya_lang", siteLang);
  document.documentElement.lang = siteLang;
  document.getElementById("site-lang-en").classList.toggle("active", siteLang === "en");
  document.getElementById("site-lang-hi").classList.toggle("active", siteLang === "hi");
  const c = SITE_COPY[siteLang];
  const put = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  put("sn-how", c.how); put("sn-pricing", c.pricing); put("sn-partners", c.partners); put("sn-safety", c.safety); put("sn-faq", c.faq);
  put("sn-apply", c.apply); put("sn-login", c.login);
  put("s-eyebrow", c.eyebrow); put("s-hero-title", c.title); put("s-hero-sub", c.sub);
  put("s-hero-cta", c.apply); put("s-hero-cta2", c.cta2); put("s-hero-disclaimer", c.disc);
  put("s-pricing-title", c.pricingTitle); put("s-pricing-sub", c.pricingSub); put("s-price-placeholder-note", c.placeholderNote);
  put("s-pilot-title", c.pilotTitle); put("s-pilot-sub", c.pilotSub);
  if (pubConfig) renderPricingCards();
}

function fmtMoney(usd, curr) {
  if (!usd) return siteLang === "hi" ? "निःशुल्क" : "Free";
  const converted = Math.round(usd * (curr.rate_from_usd || 1));
  return `${curr.symbol}${converted}`;
}

function renderPricingCards() {
  if (!pubConfig) return;
  const sel = document.getElementById("site-currency-select");
  const code = sel.value || "USD";
  const curr = (pubConfig.currencies && pubConfig.currencies[code]) || { symbol: "US$", rate_from_usd: 1 };
  const isHi = siteLang === "hi";
  document.getElementById("site-pricing-grid").innerHTML = (pubConfig.plans || []).map((p) => {
    let priceHtml = "";
    if (p.billing_mode === "free") {
      priceHtml = `<div class="price-num">${esc(fmtMoney(0, curr))}</div>`;
    } else if (p.billing_mode === "one_off") {
      priceHtml = `<div class="price-num">${esc(fmtMoney(p.price_usd_once, curr))}</div><div class="meta-txt">${isHi ? "एकमुश्त" : "one-off"}</div>`;
    } else if (p.billing_mode === "invoiced") {
      priceHtml = `<div class="price-num">${isHi ? "समूह शुल्क" : "Invoiced"}</div>`;
    } else {
      priceHtml = `<div class="price-num">${esc(fmtMoney(p.price_usd_monthly, curr))}<span class="meta-txt">/${isHi ? "माह" : "mo"}</span></div>` +
        (p.price_usd_yearly ? `<div class="meta-txt">${esc(fmtMoney(p.price_usd_yearly, curr))}/${isHi ? "वर्ष" : "yr"}</div>` : "");
    }
    const name = isHi ? p.name_hi : p.name_en;
    const aud = isHi ? p.audience_hi : p.audience_en;
    const sum = isHi ? p.summary_hi : p.summary_en;
    const rule = isHi ? p.trial_rule_hi : p.trial_rule_en;
    return `
      <div class="card stack-sm" ${p.plan_key === "care_circle" ? 'style="border:2px solid var(--neem);"' : ""}>
        <div class="row-between">
          <h3 class="card-title">${esc(name)}</h3>
          ${p.is_placeholder ? `<span class="badge badge-neutral">${isHi ? "प्रारंभिक" : "Placeholder"}</span>` : ""}
        </div>
        <div class="meta-txt">${esc(aud)}</div>
        <div>${priceHtml}</div>
        <p class="body-txt">${esc(sum)}</p>
        <div class="meta-txt" style="font-weight:700;">${esc(rule)}</div>
        <a href="#pilot" class="btn ${p.plan_key === "care_circle" ? "btn-primary" : "btn-secondary"} btn-full">${isHi ? "पायलट के लिए आवेदन करें" : "Apply for pilot"}</a>
      </div>
    `;
  }).join("");
}

async function submitPilotApplication(e) {
  e.preventDefault();
  const btn = document.getElementById("pa-submit-btn");
  const resEl = document.getElementById("pilot-result");
  btn.disabled = true;
  try {
    const resp = await fetch("/api/pilot/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        caregiver_name: document.getElementById("pa-name").value.trim(),
        email: document.getElementById("pa-email").value.trim(),
        country: document.getElementById("pa-country").value,
        parent_city: document.getElementById("pa-city").value.trim(),
        parent_language: document.getElementById("pa-lang").value,
        main_concern: document.getElementById("pa-concern").value,
        heard_about: document.getElementById("pa-heard").value.trim(),
        partner_code: document.getElementById("pa-partner").value.trim(),
        has_smartphone: document.getElementById("pa-smartphone").checked,
        has_whatsapp: document.getElementById("pa-whatsapp").checked,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "Could not submit application");
    resEl.style.display = "block";
    resEl.textContent = `Application received. Reference: ${data.ref_code}. We will contact you shortly.`;
    document.getElementById("pilot-form").reset();
    sendEvent("pilot_application_submitted", { ok: true });
  } catch (err) {
    resEl.style.display = "block";
    resEl.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  hydrateIcons();
  setSiteLang(siteLang);
  if (!localStorage.getItem("aarogya_cookie_consent")) {
    document.getElementById("cookie-banner").style.display = "flex";
  } else if (hasAnalyticsConsent()) {
    sendEvent("landing_view", { lang: siteLang });
  }
  try {
    const r = await fetch("/api/public/config");
    pubConfig = await r.json();
    const sel = document.getElementById("site-currency-select");
    const currs = pubConfig.currencies || { USD: { label: "USD (US$)", symbol: "US$", rate_from_usd: 1 } };
    sel.innerHTML = Object.entries(currs).map(([code, c]) => `<option value="${esc(code)}">${esc(c.label || code)}</option>`).join("");
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    if (tz.includes("Australia")) sel.value = "AUD";
    else if (tz.includes("London")) sel.value = "GBP";
    else if (tz.includes("Dubai")) sel.value = "AED";
    else if (tz.includes("Toronto") || tz.includes("Vancouver")) sel.value = "CAD";
    else if (tz.includes("Kolkata") || tz.includes("Calcutta")) sel.value = "INR";
    else sel.value = "USD";
    renderPricingCards();
  } catch (_) {}
});
