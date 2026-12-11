(function () {
  const sel = document.getElementById("perfilUsuario");
  // o perfil vem do servidor (cookie assinado); trocar para Diretoria ou Fiscal pede a senha quando ela está configurada
  const atual = document.body.dataset.perfil || "diretoria";
  sel.value = atual; localStorage.setItem("gm_perfil", atual);
  sel.addEventListener("change", async () => {
    const p = sel.value;
    let senha = "";
    if (p !== "comercial" && document.body.dataset.senha === "1") {
      senha = window.prompt("Senha do perfil " + sel.options[sel.selectedIndex].text + ":") || "";
      if (!senha) { sel.value = atual; return; }
    }
    const r = await fetch("/api/perfil", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ perfil: p, senha }) });
    if (!r.ok) { const d = await r.json().catch(() => ({})); alert(d.erro || "Não foi possível trocar o perfil."); sel.value = atual; return; }
    localStorage.setItem("gm_perfil", p);
    // recarrega para o menu e as telas obedecerem ao novo perfil; Comercial sai de telas restritas
    location.href = p === "comercial" && /^\/(parametros|margens-sku)/.test(location.pathname) ? "/inicio" : location.href;
  });
  const busca = document.getElementById("buscaTela");
  busca.addEventListener("input", () => {
    const q = busca.value.toLowerCase().trim();
    document.querySelectorAll(".menu a").forEach((a) => { a.style.display = !q || a.textContent.toLowerCase().includes(q) ? "" : "none"; });
    document.querySelectorAll(".campo").forEach((c) => c.classList.toggle("achado", !!q && c.textContent.toLowerCase().includes(q)));
  });
  // explicações dos campos: clique no "i" para abrir ou fechar
  document.addEventListener("click", (e) => {
    const b = e.target.closest(".info");
    document.querySelectorAll(".explica.on").forEach((x) => { if (!b || x !== b.nextElementSibling) x.classList.remove("on"); });
    if (b && b.nextElementSibling) {
      e.preventDefault();
      const ex = b.nextElementSibling;
      if (ex.classList.toggle("on")) {
        // posiciona o balão junto ao ícone, sempre dentro da janela
        const r = b.getBoundingClientRect(), w = Math.min(320, window.innerWidth - 24);
        let x = Math.min(Math.max(12, r.left - 12), window.innerWidth - w - 12);
        ex.style.left = x + "px"; ex.style.top = (r.bottom + 8) + "px";
        const h = ex.getBoundingClientRect().height;
        if (r.bottom + 8 + h > window.innerHeight - 8) ex.style.top = Math.max(8, r.top - h - 8) + "px";
      }
    }
  });
  const fecha = () => document.querySelectorAll(".explica.on").forEach((x) => x.classList.remove("on"));
  window.addEventListener("scroll", fecha, true); window.addEventListener("resize", fecha);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") fecha(); });
  const g = document.getElementById("guia");
  if (g) { if (localStorage.getItem("gm_guia_" + location.pathname) === "fechado") g.open = false;
    g.addEventListener("toggle", () => localStorage.setItem("gm_guia_" + location.pathname, g.open ? "aberto" : "fechado")); }
})();
