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
})();
