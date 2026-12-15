(function () {
  const $ = (s) => document.querySelector(s);
  const fmtR = (v) => "R$ " + (v || 0).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const fmtP = (v, c = 2) => ((v || 0) * 100).toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c }) + "%";
  const fmtN = (v) => (v || 0).toLocaleString("pt-BR", { maximumFractionDigits: 4 });
  let canal = "importado";

  function ler(el) {
    const t = el.dataset.tipo;
    if (t === "bool") return el.checked;
    if (t === "bool_inv") return !el.checked; // caixa "excluir": marcada = fora do preço
    if (t === "txt") return el.value;
    const n = parseFloat(el.value);
    if (!isFinite(n)) return 0;
    return t === "pct" ? Math.round(n * 1e6) / 1e8 : n;
  }
  function pega(obj, path) { return path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj); }
  function poe(obj, path, v) {
    const ks = path.split("."); let o = obj;
    ks.slice(0, -1).forEach((k, i) => { if (o[k] == null) o[k] = /^\d+$/.test(ks[i + 1]) ? [] : {}; o = o[k]; });
    o[ks[ks.length - 1]] = v;
  }
  function coletar() {
    const P = JSON.parse(JSON.stringify(ATUAIS));
    // a tabela de frete por fornecedor é montada só com as linhas que estão na tela
    P.compra.fornecedores_frete = [];
    document.querySelectorAll("[data-path]").forEach((el) => {
      const v = ler(el); poe(P, el.dataset.path, v);
      const orig = pega(ATUAIS, el.dataset.path);
      if (orig === undefined) { (el.closest(".campo") || el).classList.add("mudou"); return; }
      const mudou = typeof v === "number" ? Math.abs(v - orig) > 1e-9 : v !== orig;
      (el.closest(".campo") || el).classList.toggle("mudou", mudou);
    });
    const n = document.querySelectorAll(".mudou").length;
    const el = document.getElementById("mudancas");
    if (el) el.textContent = n ? `${n} alteraç${n > 1 ? "ões" : "ão"} não salva${n > 1 ? "s" : ""}` : "";
    return P;
  }
  const num = (id) => { const v = parseFloat($(id).value); return isFinite(v) ? v : null; };

  function linha(n, v, cls = "") { return `<tr class="${cls}"><td>${n}</td><td>${v}</td></tr>`; }

  async function compor() {
    const P = coletar();
    const item = { canal, enquadramento: $("#enq").value };
    if (canal !== "importado") item.fornecedor = $("#fornecedor").value;
    if (canal === "importado") { item.fob_usd = num("#fob"); item.st_sujeito = $("#stSuj").checked; }
    else {
      item.nf_valor = num("#nf"); item.ipi = num("#ipi") || 0; item.st_guia = num("#stc") || 0;
      const a = num("#aliqc"); item.aliq_icms_compra = a == null ? null : a / 100;
      item.origem_importada = $("#origImp").checked;
    }
    const m = num("#margem");
    const venda = { uf: $("#uf").value, perfil: $("#perfil").value, cliente: $("#cliente").value, capag: $("#capag").value, vendedor: $("#vendedor").value, margem: m == null ? null : m / 100 };
    const r = await fetch("/api/compor", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dados: P, item, venda }) });
    const d = await r.json();
    if (d.erro) { $("#res").innerHTML = `<p class="erro">${d.erro}</p>`; return; }
    let h = `<h3>1. Preço de compra <small>quanto o produto custa para a GoldMed</small></h3><table class="res">`;
    d.compra.linhas.forEach(([n, v, t]) => {
      h += linha(n, t === "brl" ? fmtR(v) : t === "usd" ? "US$ " + fmtN(v) : fmtN(v), n.startsWith("Custo") ? "tot" : "");
    });
    h += `</table>`;
    if (d.compra.alternativa) { const a = d.compra.alternativa, dif = d.compra.custo - a.custo;
      h += `<p class="alt-cambio">Com o câmbio ${a.tipo === "manual" ? "manual (reserva)" : "automático"} de ${fmtR(a.cambio).replace("R$ ", "R$ ")} o custo seria <b>${fmtR(a.custo)}</b> (${dif >= 0 ? "R$ " + (dif).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " a menos" : "R$ " + (-dif).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " a mais"}).</p>`; }
    h += `<p class="nota">${d.compra.nota}</p>`;
    h += `<h3>2. Preço de venda <span class="regra" title="Regra de ICMS aplicada a esta venda">${d.regra_icms}</span></h3><table class="res">`;
    d.partes.forEach((p) => { h += `<tr><td>${p.nome}</td><td>${fmtP(p.pct)}</td><td>${fmtR(p.rs)}</td></tr>`; });
    h += `<tr class="tot"><td>Soma sobre o preço</td><td>${fmtP(d.soma_pct)}</td><td></td></tr>`;
    h += `<tr><td colspan="3" class="formula-linha">Preço sem CBS = custo ${fmtR(d.compra.custo)} ÷ (1 − ${fmtP(d.soma_pct)})${d.st_compra_repasse ? " + ST paga por guia " + fmtR(d.st_compra_repasse) + " (sem margem)" : ""} = <b>${fmtR(d.preco_sem_cbs)}</b><br><small>Cada percentual acima é uma fatia do preço sem CBS. O que sobra (${fmtP(1 - d.soma_pct)}) paga o custo.</small></td></tr>`;
    if (d.st_compra_repasse) h += `<tr><td>ST paga por guia (só vendas em MG)</td><td></td><td>${fmtR(d.st_compra_repasse)}</td></tr>`;
    h += `<tr class="dest"><td>Preço sem CBS</td><td></td><td>${fmtR(d.preco_sem_cbs)}</td></tr>`;
    h += `<tr><td>CBS por fora</td><td>${fmtP(d.cbs_pct)}</td><td>${fmtR(d.cbs_rs)}</td></tr>`;
    if (d.ibs_rs) h += `<tr><td>IBS de teste</td><td></td><td>${fmtR(d.ibs_rs)}</td></tr>`;
    if (d.st_venda) h += `<tr><td>ICMS-ST por fora</td><td></td><td>${fmtR(d.st_venda)}</td></tr>`;
    h += `<tr class="dest"><td>Total da nota (o cliente paga)</td><td></td><td>${fmtR(d.total_nota)}</td></tr></table>`;
    const tb = d.tabela, cm = d.comissao;
    h += `<h3>3. Tabela, desconto e comissão</h3><table class="res">`;
    h += `<tr><td>Preço de tabela (margem ${fmtP(tb.mc_padrao)})</td><td>${fmtR(tb.preco_tabela)}</td></tr>`;
    h += `<tr><td>Preço mínimo (margem mínima ${fmtP(tb.mc_min)})</td><td>${fmtR(tb.preco_minimo)}</td></tr>`;
    h += `<tr class="tot"><td>Desconto máximo deste produto</td><td>${fmtP(tb.desconto_max)}</td></tr>`;
    if (Math.abs(tb.desconto) > 1e-6) h += `<tr class="${tb.desconto > tb.desconto_max + 1e-9 ? "fora" : ""}"><td>Desconto desta proposta</td><td>${fmtP(tb.desconto)}</td></tr>`;
    h += `<tr><td>Comissão · ${cm.perfil}</td><td>${fmtP(cm.base)}${cm.fator < 0.9999 ? ` → <b>${fmtP(cm.aplicada)}</b>` : ""}</td></tr></table>`;
    if (cm.fator < 0.9999) h += `<p class="nota">A margem caiu para ${fmtP(tb.mc_padrao * cm.fator)} de ${fmtP(tb.mc_padrao)}, então a comissão caiu na mesma proporção (× ${fmtN(cm.fator)}).</p>`;
    h += `<div class="kpis"><div><small>Markup sobre o custo</small><b>${fmtN(d.markup)}×</b></div><div><small>Margem</small><b>${fmtR(d.margem_rs)}</b></div><div><small>ICMS destacado</small><b>${fmtP(d.icms_destacado_pct)} · ${fmtR(d.icms_destacado_rs)}</b></div>`;
    if (d.difal_pct) h += `<div><small>DIFAL na nota da GoldMed</small><b>${fmtP(d.difal_pct)} · ${fmtR(d.difal_rs)}</b></div>`;
    h += `<div><small>Base da CBS (preço − ICMS − DIFAL)</small><b>${fmtR(d.base_cbs)}</b></div><div><small>CBS na nota</small><b>${fmtR(d.cbs_rs)}</b></div>`;
    h += `<div><small>CBS a recolher</small><b>${fmtR(d.cbs_a_recolher)}</b>${d.credito_cbs_compra ? `<small>após crédito de ${fmtR(d.credito_cbs_compra)}</small>` : ""}</div></div>`;
    h += `<details><summary>Como a CBS foi calculada</summary><table class="res">${d.cbs_passos.map(([n, v]) => linha(n, fmtP(v))).join("")}${linha("Alíquota aplicada", fmtP(d.cbs_pct), "tot")}</table></details>`;
    if (d.exonerado) h += `<p class="nota">ICMS exonerado: preço com ICMS ${fmtR(d.exonerado.com_icms)}, ICMS desonerado ${fmtR(d.exonerado.desonerado)}.</p>`;
    d.avisos.forEach((a) => { h += `<p class="aviso">${a}</p>`; });
    $("#res").innerHTML = h;
  }

  let t;
  const agenda = () => { clearTimeout(t); t = setTimeout(compor, 150); };
  document.addEventListener("input", agenda);
  document.addEventListener("change", agenda);
  document.querySelectorAll("#canal button").forEach((b) => b.addEventListener("click", () => {
    canal = b.dataset.v;
    document.querySelectorAll("#canal button").forEach((x) => x.classList.toggle("on", x === b));
    $("#fImp").classList.toggle("oculto", canal !== "importado");
    $("#fNac").classList.toggle("oculto", canal === "importado");
    agenda();
  }));
  const bs = $("#usarSenado");
  if (bs) bs.addEventListener("click", () => {
    const el = document.querySelector('[data-path="federais.cbs"]');
    el.value = +(ATUAIS.federais.cbs_referencia_senado * 100).toFixed(4); agenda();
    $("#alertaCbs").classList.add("feito");
  });
  async function salvar(dados, nota) {
    const r = await fetch("/api/parametros", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ dados, autor: $("#autor").value, nota }) });
    if (r.ok) { const j = await r.json(); sessionStorage.setItem("gm_salvo", `Versão nº ${j.id} salva. Os novos valores já valem para os cálculos.`); location.reload(); }
    else msg("Não foi possível salvar. Verifique a conexão com o servidor e tente de novo.", "erro");
  }
  $("#salvar").addEventListener("click", () => {
    const n = document.querySelectorAll(".mudou").length;
    if (!$("#autor").value.trim()) { msg("Escreva seu nome antes de salvar, para o histórico mostrar quem alterou.", "erro"); $("#autor").focus(); return; }
    if (!n) { msg("Nenhum valor foi alterado. Mude algum campo antes de salvar.", "erro"); return; }
    salvar(coletar(), $("#nota").value || `${n} parâmetro(s) alterado(s)`);
  });
  function msg(t, tipo) {
    const el = document.getElementById("msg"); el.textContent = t; el.className = "msg " + tipo;
    clearTimeout(el._t); el._t = setTimeout(() => (el.className = "msg oculto"), 6000);
  }
  const ok = sessionStorage.getItem("gm_salvo"); if (ok) { sessionStorage.removeItem("gm_salvo"); msg(ok, "ok"); }
  $("#padroes").addEventListener("click", () => { if (confirm("Criar nova versão com os valores padrão?")) salvar(PADROES, "Restaurados os padrões"); });
  // abas do formulário
  function abrir(id) {
    if (!document.querySelector(`.aba-pane[data-aba="${id}"]`)) return;
    document.querySelectorAll(".aba-pane").forEach((a) => a.classList.toggle("on", a.dataset.aba === id));
    document.querySelectorAll("#abas button[data-aba]").forEach((b) => b.classList.toggle("on", b.dataset.aba === id));
  }
  document.querySelectorAll("#abas button[data-aba]").forEach((b) => b.addEventListener("click", () => { abrir(b.dataset.aba); history.replaceState(null, "", "#" + b.dataset.aba); }));
  if (location.hash) abrir(location.hash.slice(1));
  window.addEventListener("hashchange", () => abrir(location.hash.slice(1)));
  // frete por fornecedor: adicionar e remover linhas
  const tab = document.getElementById("tabFrete");
  function renumerar() {
    [...tab.querySelectorAll("tr[data-linha]")].forEach((tr, i) => {
      tr.dataset.linha = i;
      tr.querySelectorAll("[data-path]").forEach((el) => { el.dataset.path = el.dataset.path.replace(/fornecedores_frete\.\d+/, "fornecedores_frete." + i); });
    });
  }
  const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const digitos = (x) => String(x || "").replace(/\D/g, "");
  function chavesNaTabela() { return [...tab.querySelectorAll('[data-path$=".chave"]')].map((el) => el.value).filter(Boolean); }
  function acharFornecedor(txt) {
    const t = txt.trim().toUpperCase(); if (!t) return null;
    const d = digitos(t.split("—").pop());
    return FORNECEDORES.find((f) => `${f.razao_social}${f.cnpj ? " — " + f.cnpj : ""}`.toUpperCase() === t)
      || (d.length === 14 && FORNECEDORES.find((f) => f.chave === d))
      || (() => { const v = FORNECEDORES.filter((f) => f.razao_social.toUpperCase().includes(t) || (f.apelido || "").includes(t)); return v.length === 1 ? v[0] : null; })();
  }
  function msgForn(t, erro) { const m = document.getElementById("msgForn"); m.textContent = t; m.classList.toggle("erro", !!erro); }
  if (tab) {
    tab.addEventListener("click", (e) => { const b = e.target.closest(".remover"); if (!b) return; b.closest("tr").remove(); renumerar(); marcarRemocao(); listaCad(); agenda(); });
    const busca = document.getElementById("buscaForn");
    const adicionar = () => {
      const f = acharFornecedor(busca.value);
      if (!f) { msgForn("Escolha um fornecedor da lista (digite parte do nome ou do CNPJ). Se ele não existir, cadastre no quadro abaixo.", true); return; }
      if (chavesNaTabela().includes(f.chave)) { msgForn(`${f.razao_social} já está na tabela.`, true); return; }
      const tr = document.getElementById("modeloFrete").content.querySelector("tr").cloneNode(true);
      const val = { chave: f.chave, cnpj: f.cnpj, nome: f.razao_social, apelido: f.apelido || "" };
      tr.querySelectorAll("[data-path]").forEach((el) => { const k = el.dataset.path.split(".").pop(); if (k in val) el.value = val[k]; });
      tr.querySelector("td.forn b").textContent = f.razao_social;
      tr.querySelector("td.forn small").textContent = (f.cnpj ? "CNPJ " + f.cnpj : "sem CNPJ") + (f.cidade ? ` · ${f.cidade}/${f.uf}` : "");
      tab.appendChild(tr); renumerar(); marcarRemocao(); listaCad();
      busca.value = ""; msgForn(`${f.razao_social} adicionado. Escolha a regra de frete e salve a nova versão.`);
      tr.querySelector("select").focus(); agenda();
    };
    document.getElementById("addFornecedor").addEventListener("click", adicionar);
    busca.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); adicionar(); } });
  }
  // cadastro de fornecedores: lista com busca, importação do FLUXIS e cadastro manual
  const tabCad = document.getElementById("tabCadForn");
  function listaCad() {
    if (!tabCad) return;
    const q = (document.getElementById("filtroForn").value || "").trim().toUpperCase(); const qd = digitos(q);
    const naTab = new Set(chavesNaTabela());
    const vis = FORNECEDORES.filter((f) => !q || [f.razao_social, f.apelido, f.cidade, f.uf].join(" ").toUpperCase().includes(q) || (qd.length >= 3 && f.chave.includes(qd)));
    const corpo = document.getElementById("corpoCadForn"); corpo.innerHTML = "";
    vis.forEach((f) => corpo.insertAdjacentHTML("beforeend",
      `<tr><td class="nome">${esc(f.razao_social)}${f.apelido ? ` <small class="apel">${esc(f.apelido)}</small>` : ""}</td><td class="cnpj">${esc(f.cnpj || (f.origem === "exterior" ? "exterior (sem CNPJ)" : "—"))}</td><td>${esc(f.cidade)}${f.uf ? " / " + esc(f.uf) : ""}</td><td>${f.ultima_compra ? f.ultima_compra.split("-").reverse().join("/") : "—"}</td><td class="c">${naTab.has(f.chave) ? "sim" : ""}</td></tr>`));
    document.getElementById("totForn").textContent = `${vis.length} de ${FORNECEDORES.length} fornecedores.`;
    document.getElementById("nForn").textContent = FORNECEDORES.length;
    const dl = document.getElementById("listaForn");
    dl.innerHTML = FORNECEDORES.map((f) => `<option value="${esc(f.razao_social + (f.cnpj ? " — " + f.cnpj : ""))}">`).join("");
  }
  if (tabCad) {
    listaCad();
    document.getElementById("filtroForn").addEventListener("input", listaCad);
    const msgCad = (t, erro) => { const m = document.getElementById("msgCad"); m.textContent = t; m.classList.toggle("erro", !!erro); };
    document.getElementById("arqFluxis").addEventListener("change", async (e) => {
      const arq = e.target.files[0]; if (!arq) return;
      msgCad("Lendo o arquivo…");
      const r = await fetch("/api/fornecedores/importar", { method: "POST", body: arq }); const d = await r.json();
      e.target.value = "";
      if (!r.ok) { msgCad(d.erro || "Não foi possível ler o arquivo.", true); return; }
      FORNECEDORES = d.lista; listaCad();
      msgCad(`Importação concluída: ${d.novos} fornecedor(es) novo(s), ${d.atualizados} com data de última compra atualizada.`);
    });
    document.getElementById("nfSalvar").addEventListener("click", async () => {
      const corpo = { cnpj: $("#nfCnpj").value, razao_social: $("#nfRazao").value, cidade: $("#nfCidade").value, uf: $("#nfUf").value };
      const r = await fetch("/api/fornecedores", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) }); const d = await r.json();
      if (!r.ok) { msgCad(d.erro, true); return; }
      FORNECEDORES = d.lista; listaCad(); ["#nfCnpj", "#nfRazao", "#nfCidade", "#nfUf"].forEach((id) => ($(id).value = ""));
      msgCad(`${d.fornecedor.razao_social} cadastrado. Agora ele aparece na busca "Adicionar fornecedor à tabela de frete".`);
    });
  }
  function marcarRemocao() { const n = tab.querySelectorAll("tr[data-linha]").length; document.getElementById("addFornecedor").classList.toggle("mudou", n !== ATUAIS.compra.fornecedores_frete.length); }
  // atualizar a cotação do dólar
  const bc = document.getElementById("atualizarCambio");
  if (bc) bc.addEventListener("click", async () => {
    bc.disabled = true; bc.textContent = "Consultando o Banco Central…";
    const r = await fetch("/api/cambio/atualizar", { method: "POST" }); const d = await r.json();
    bc.disabled = false; bc.textContent = "Atualizar cotação agora";
    if (d.erro) { msg(d.erro, "erro"); return; }
    msg(`Cotação atualizada: média PTAX R$ ${d.ptax.media.toLocaleString("pt-BR", { minimumFractionDigits: 4 })}. Câmbio em uso: R$ ${d.cambio.toLocaleString("pt-BR", { minimumFractionDigits: 4, maximumFractionDigits: 4 })}.`, "ok");
    setTimeout(() => { location.hash = "s3"; location.reload(); }, 1200);
  });
  // clicar num quadro de câmbio troca o modo em uso (vale ao salvar)
  document.querySelectorAll(".cambio-op").forEach((q) => q.addEventListener("click", (e) => {
    if (e.target.closest("button")) return;
    const sel = document.querySelector('[data-path="compra.cambio_modo"]'); sel.value = q.dataset.modo;
    document.querySelectorAll(".cambio-op").forEach((x) => x.classList.toggle("escolhido", x === q));
    agenda();
  }));
  // fator de importação: mostra na hora a soma dos percentuais
  function fatores() {
    const v = (k) => { const el = document.querySelector(`[data-path="compra.${k}"]`); return el ? (parseFloat(el.value) || 0) / 100 : 0; };
    const fs = document.getElementById("fatorSoma"); if (!fs) return;
    const f = 1 + v("fator_cambio_logistica") + v("fator_cbs") + v("fator_operacional");
    fs.textContent = f.toLocaleString("pt-BR", { minimumFractionDigits: 4, maximumFractionDigits: 4 });
  }
  document.addEventListener("input", fatores); document.addEventListener("change", fatores);
  compor();
})();
