(function () {
  const sel = document.getElementById("perfilUsuario");
  sel.value = localStorage.getItem("gm_perfil") || "diretoria";
  sel.addEventListener("change", () => { localStorage.setItem("gm_perfil", sel.value); document.dispatchEvent(new CustomEvent("perfil", { detail: sel.value })); });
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
    if (b && b.nextElementSibling) { e.preventDefault(); b.nextElementSibling.classList.toggle("on"); }
  });
  const g = document.getElementById("guia");
  if (g) { if (localStorage.getItem("gm_guia_" + location.pathname) === "fechado") g.open = false;
    g.addEventListener("toggle", () => localStorage.setItem("gm_guia_" + location.pathname, g.open ? "aberto" : "fechado")); }
})();
