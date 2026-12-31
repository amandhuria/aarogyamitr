// AarogyaMitr Phase 2 — Externalized i18n layer.
// Loads reviewed locales (en, hi). Regional scaffolds are marked needs_review and hidden from users.
(function () {
  const REVIEWED_LANGS = ["en", "hi"];
  const FONT_STACKS = {
    en: "'Mukta', 'Noto Sans', -apple-system, BlinkMacSystemFont, sans-serif",
    hi: "'Mukta', 'Noto Sans Devanagari', 'Noto Sans', -apple-system, BlinkMacSystemFont, sans-serif",
    gu: "'Mukta Vaani', 'Noto Sans Gujarati', 'Noto Sans', sans-serif",
    pa: "'Mukta Mahee', 'Noto Sans Gurmukhi', 'Noto Sans', sans-serif",
    ta: "'Mukta Malar', 'Noto Sans Tamil', 'Noto Sans', sans-serif",
    te: "'Noto Sans Telugu', 'Noto Sans', sans-serif",
    ml: "'Noto Sans Malayalam', 'Noto Sans', sans-serif",
    bn: "'Noto Sans Bengali', 'Noto Sans', sans-serif",
    mr: "'Mukta', 'Noto Sans Devanagari', 'Noto Sans', sans-serif",
    kn: "'Noto Sans Kannada', 'Noto Sans', sans-serif"
  };

  let currentLang = "en";
  const bundles = {};

  function interpolate(str, vars) {
    if (typeof str !== "string") return "";
    if (!vars) return str;
    return str.replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : ""));
  }

  async function loadBundle(lang) {
    if (bundles[lang]) return bundles[lang];
    const res = await fetch(`/locales/${lang}.json`, { cache: "no-cache" });
    if (!res.ok) throw new Error(`Failed to load locale ${lang}`);
    const data = await res.json();
    bundles[lang] = data;
    return data;
  }

  async function init(initialLang) {
    const lang = REVIEWED_LANGS.includes(initialLang) ? initialLang : "en";
    currentLang = lang;
    await loadBundle("en");
    if (lang !== "en") await loadBundle(lang).catch(() => {});
    document.documentElement.lang = lang;
    document.documentElement.style.setProperty("--font-ui", FONT_STACKS[lang] || FONT_STACKS.en);
    applyDom();
    return lang;
  }

  async function setLanguage(lang) {
    if (!REVIEWED_LANGS.includes(lang)) return currentLang;
    currentLang = lang;
    localStorage.setItem("aarogya_lang", lang);
    await loadBundle(lang);
    document.documentElement.lang = lang;
    document.documentElement.style.setProperty("--font-ui", FONT_STACKS[lang] || FONT_STACKS.en);
    applyDom();
    return lang;
  }

  function t(key, vars) {
    const b = bundles[currentLang] || bundles.en || {};
    const fb = bundles.en || {};
    const raw = Object.prototype.hasOwnProperty.call(b, key)
      ? b[key]
      : (Object.prototype.hasOwnProperty.call(fb, key) ? fb[key] : key);
    return interpolate(raw, vars);
  }

  function applyDom() {
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k) el.textContent = t(k);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const k = el.getAttribute("data-i18n-placeholder");
      if (k) el.setAttribute("placeholder", t(k));
    });
    document.querySelectorAll("[data-i18n-aria]").forEach((el) => {
      const k = el.getAttribute("data-i18n-aria");
      if (k) el.setAttribute("aria-label", t(k));
    });
    document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
      const active = btn.getAttribute("data-lang-btn") === currentLang;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function formatTimeInZone(isoStr, timeZone) {
    if (!isoStr) return "";
    try {
      const clean = String(isoStr).includes("T") ? isoStr : String(isoStr).replace(" ", "T") + "Z";
      const d = new Date(clean);
      if (Number.isNaN(d.getTime())) return String(isoStr);
      return new Intl.DateTimeFormat(currentLang === "hi" ? "hi-IN" : "en-IN", {
        hour: "numeric",
        minute: "2-digit",
        timeZone: timeZone || undefined
      }).format(d);
    } catch (_) {
      return String(isoStr);
    }
  }

  function _parseUtcLike(val) {
    const s = String(val || "").trim();
    if (!s) return null;
    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(s)) {
      const dLocal = new Date(s);
      return Number.isNaN(dLocal.getTime()) ? null : { date: dLocal, isLocalOnly: true };
    }
    let clean = s.includes("T") ? s : s.replace(" ", "T");
    if (!/(?:Z|[+-]\d{2}:\d{2})$/i.test(clean) && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(clean)) {
      clean += "Z";
    }
    const d = new Date(clean);
    return Number.isNaN(d.getTime()) ? null : { date: d, isLocalOnly: false };
  }

  function formatDateIN(val) {
    if (!val) return "";
    const s = String(val).trim();
    const m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (m) return `${m[3]}/${m[2]}/${m[1]}`;
    const parsed = _parseUtcLike(s);
    if (!parsed) return s;
    try {
      return new Intl.DateTimeFormat("en-IN", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        timeZone: parsed.isLocalOnly ? undefined : "Asia/Kolkata"
      }).format(parsed.date);
    } catch (_) {
      return s;
    }
  }

  function formatShortDateIN(val) {
    if (!val) return "";
    const s = String(val).trim();
    const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (m) return `${m[3]}/${m[2]}`;
    return formatDateIN(s);
  }

  function formatDateTimeIN(val) {
    if (!val) return "";
    const s = String(val).trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return formatDateIN(s);
    const parsed = _parseUtcLike(s);
    if (!parsed) return s;
    try {
      const formatted = new Intl.DateTimeFormat("en-IN", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
        hour12: true,
        timeZone: parsed.isLocalOnly ? undefined : "Asia/Kolkata"
      }).format(parsed.date);
      return parsed.isLocalOnly ? formatted : `${formatted} IST`;
    } catch (_) {
      return s;
    }
  }

  window.AM_I18N = {
    init,
    setLanguage,
    t,
    applyDom,
    getLang: () => currentLang,
    availableLanguages: () => REVIEWED_LANGS.slice(),
    formatIST: (isoStr) => formatTimeInZone(isoStr, "Asia/Kolkata"),
    formatLocal: (isoStr) => formatTimeInZone(isoStr, undefined),
    formatDateIN,
    formatShortDateIN,
    formatDateTimeIN
  };
})();
