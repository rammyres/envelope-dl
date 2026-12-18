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
      if (!save(s)) alert("Não foi possível gravar neste navegador (armazenamento bloqueado). Os dados valerão só até fechar a página.");
      dlg.close();
      document.dispatchEvent(new CustomEvent("settings-changed"));
    });
    dlg.querySelector("[data-skip]").addEventListener("click", () => dlg.close());
  }

  document.addEventListener("DOMContentLoaded", () => {
    if (missing(load()).length) openSetup();
  });
})();
