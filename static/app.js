/* Configurações ficam SOMENTE no navegador (localStorage). O servidor as recebe
   a cada geração de PDF, usa na memória e não grava nada. */
(function () {
  const KEY = "envelope-dl:settings:v1";
  const defaults = JSON.parse(document.getElementById("defaults").textContent);
  const REQUIRED = ["sender_name", "sender_lines", "contract", "dr"];
  let mem = null; // fallback se o localStorage estiver bloqueado

  function load() {
    let saved = mem;
    if (!saved) {
      try { saved = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { saved = {}; }
    }
    return Object.assign({}, defaults, saved);
  }
  function save(obj) {
    const clean = {};
    for (const k of Object.keys(defaults)) if (k in obj) clean[k] = obj[k];
    mem = clean;
    try { localStorage.setItem(KEY, JSON.stringify(clean)); return true; } catch (e) { return false; }
  }
  function clear() {
    mem = null;
    try { localStorage.removeItem(KEY); } catch (e) {}
  }
  function missing(s) {
    return REQUIRED.filter((k) => !String(s[k] || "").trim());
  }

  const Store = { load, save, clear, missing, defaults };
  window.EnvStore = Store;

  // ---- aviso flutuante ------------------------------------------------------
  let toastTimer = null;
  Store.toast = function (msg) {
    const b = document.getElementById("flash");
    if (!b) return;
    b.textContent = msg; b.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { b.hidden = true; }, 2800);
  };

  // ---- no celular, a pré-visualização abre o PDF em nova aba ----------------
  const mq = window.matchMedia("(max-width: 899px)");
  Store.isMobile = () => mq.matches;
  Store.mobilePreview = function (form) {
    function apply() {
      const t = mq.matches ? "_blank" : "preview";
      form.target = t;
      form.querySelectorAll("[data-view][formtarget]").forEach((b) => b.setAttribute("formtarget", t));
    }
    apply();
    (mq.addEventListener ? mq.addEventListener("change", apply) : mq.addListener(apply));
  };

  // ---- modal de primeiro uso -------------------------------------------------
  const dlg = document.getElementById("setup");
  const form = dlg && dlg.querySelector("form");

  function openSetup() {
    if (!dlg) return;
    const s = load();
    for (const el of form.elements) {
      if (!el.name) continue;
      el.value = s[el.name] || "";
    }
    if (!form.elements.contractor.value) form.elements.contractor.value = s.sender_name || "";
    if (!dlg.open) dlg.showModal();
  }
  Store.openSetup = openSetup;

  if (form) {
    form.elements.sender_name.addEventListener("input", (e) => {
      const c = form.elements.contractor;
      if (!c.dataset.touched) c.value = e.target.value;
    });
    form.elements.contractor.addEventListener("input", (e) => { e.target.dataset.touched = "1"; });
    form.elements.dr.addEventListener("input", (e) => { e.target.value = e.target.value.toUpperCase(); });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const s = load();
      for (const el of form.elements) if (el.name) s[el.name] = el.value.trim();
      const ok = save(s);
      dlg.close();
      Store.toast(ok ? "Dados salvos neste aparelho." : "Armazenamento bloqueado: os dados valem só até fechar a página.");
      document.dispatchEvent(new CustomEvent("settings-changed"));
    });
    dlg.querySelector("[data-skip]").addEventListener("click", () => dlg.close());
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); }); // toque fora fecha
  }

  document.addEventListener("DOMContentLoaded", () => {
    // teclado numérico no celular para medidas
    document.querySelectorAll("input:not([type])").forEach((el) => {
      if (typeof defaults[el.name] === "number") el.setAttribute("inputmode", "decimal");
    });
    // na tela de ajustes os campos já estão visíveis; não abre a folha
    if (missing(load()).length && !document.body.classList.contains("page-config")) openSetup();
  });
})();
