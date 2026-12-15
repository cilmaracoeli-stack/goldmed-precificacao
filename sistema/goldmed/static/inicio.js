(function () {
  const PADRAO = {
    diretoria: ["cbs", "versao", "pend", "custo", "margens", "quadro", "composicao", "proximos", "historico"],
    comercial: ["cbs", "atalhos", "proximos", "tarefas"],
    fiscal: ["cbs", "pend", "versao", "custo", "tarefas", "quadro", "historico", "atalhos"],
  };
  const cards = [...document.querySelectorAll("[data-card]")];
  const perfil = () => document.getElementById("perfilUsuario").value;
  const NOVOS = { margens: ["diretoria"] };  // cards novos aparecem uma vez mesmo para quem já personalizou
  const lerCfg = () => {
    const k = "gm_cards_" + perfil(), c = JSON.parse(localStorage.getItem(k) || "null");
    if (!c) return PADRAO[perfil()];
    Object.entries(NOVOS).forEach(([card, ps]) => { const f = "gm_card_visto_" + card + "_" + perfil();
      if (ps.includes(perfil()) && !localStorage.getItem(f)) { if (!c.includes(card)) c.push(card); localStorage.setItem(k, JSON.stringify(c)); localStorage.setItem(f, "1"); } });
    return c;
  };
  function aplicar() {
    const on = lerCfg();
    cards.forEach((c) => c.classList.toggle("oculto", !on.includes(c.dataset.card)));
    document.getElementById("listaCards").innerHTML = cards.map((c) =>
      `<label><input type="checkbox" value="${c.dataset.card}" ${on.includes(c.dataset.card) ? "checked" : ""}> ${c.dataset.nome}</label>`).join("");
  }
  document.getElementById("listaCards").addEventListener("change", () => {
    const on = [...document.querySelectorAll("#listaCards input:checked")].map((i) => i.value);
    localStorage.setItem("gm_cards_" + perfil(), JSON.stringify(on)); aplicar();
  });
  document.getElementById("personalizar").addEventListener("click", () => document.getElementById("painelCfg").classList.toggle("oculto"));
  document.addEventListener("perfil", aplicar);
  aplicar();

  // totalizador dinâmico da grade
  const brl = (v) => "R$ " + v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const grid = document.getElementById("gridRef");
  function totalizar() {
    const ls = [...grid.querySelectorAll("tbody tr")].filter((tr) => tr.querySelector("input").checked);
    ls.forEach((tr) => tr.classList.add("sel"));
    grid.querySelectorAll("tbody tr").forEach((tr) => tr.classList.toggle("sel", tr.querySelector("input").checked));
    const s = { custo: 0, preco: 0, cbs: 0, total: 0, mc: 0 };
    ls.forEach((tr) => { const d = JSON.parse(tr.dataset.v); Object.keys(s).forEach((k) => (s[k] += d[k])); });
    const q = (id, t) => (document.getElementById(id).textContent = t);
    q("totQtd", ls.length ? `Total de ${ls.length} linha${ls.length > 1 ? "s" : ""}` : "Nenhuma linha marcada");
    ["custo", "preco", "cbs", "total", "mc"].forEach((k) => q("tot" + k[0].toUpperCase() + k.slice(1), ls.length ? brl(s[k]) : ""));
  }
  grid.addEventListener("change", totalizar);

  // tarefas concluídas
  const feitas = JSON.parse(localStorage.getItem("gm_tarefas") || "[]");
  document.querySelectorAll("[data-tarefa]").forEach((i) => {
    i.checked = feitas.includes(i.dataset.tarefa);
    i.closest("li").classList.toggle("feito", i.checked);
    i.addEventListener("change", () => {
      const f = [...document.querySelectorAll("[data-tarefa]:checked")].map((x) => x.dataset.tarefa);
      localStorage.setItem("gm_tarefas", JSON.stringify(f)); i.closest("li").classList.toggle("feito", i.checked);
    });
  });
})();
