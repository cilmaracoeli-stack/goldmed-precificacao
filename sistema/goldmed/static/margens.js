(function () {
  const $ = (s) => document.querySelector(s);
  const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const fmtP = (v) => v == null ? "—" : (v * 100).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 2 }) + "%";
  const fmtR = (v) => v == null ? "—" : "R$ " + v.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const perfil = () => document.getElementById("perfilUsuario").value;
  const pode = () => perfil() === "diretoria";
  const TIPOS = P.clientes.filter((c) => c.id !== "piso");
  const PERFIL_VENDA = { rev_var: "pj_rev", rev_atac: "pj_rev", pf: "pf", licitacao: "orgao" };
  let atual = null;

  function msg(t, tipo) {
    const el = $("#msg"); el.textContent = t; el.className = "msg " + tipo;
    clearTimeout(el._t); el._t = setTimeout(() => (el.className = "msg oculto"), 7000);
  }
  function bloqueio() {
    $("#bloqueio").classList.toggle("oculto", pode());
    document.querySelectorAll("#editor input, #editor button.grava").forEach((x) => (x.disabled = !pode()));
  }
  document.addEventListener("perfil", bloqueio);

  // ---------- lista ----------
  function lista() {
    const q = $("#filtroSku").value.trim().toUpperCase();
    const canal = document.querySelector('[name=canalSku]:checked').value;
    const ok = (p) => canal === "sem_sku" ? p.sem_sku : canal === "sem_anvisa" ? (p.canal === "importado" && !p.anvisa) : (!canal || p.canal === canal);
    const vis = PRODUTOS.filter((p) => ok(p) && (!q || [p.codigo, p.descricao, p.grupo, p.anvisa, p.codigo_fornecedor].join(" ").toUpperCase().includes(q)));
    let h = "", g = null;
    vis.forEach((p) => {
      if (p.grupo !== g) { g = p.grupo; h += `<li class="grupo">${esc(g || "Sem linha")}</li>`; }
      const n = Object.keys(p.margens || {}).length;
      h += `<li class="sku${atual && atual.codigo === p.codigo ? " on" : ""}" data-c="${esc(p.codigo)}"><b>${esc(p.sem_sku ? "sem SKU" : p.codigo)}</b> ${esc(p.descricao)}${p.anvisa ? `<span class="chip anvisa" title="Registro ANVISA">ANVISA ${esc(p.anvisa)}</span>` : (p.canal === "importado" ? `<span class="chip alerta-chip">sem ANVISA</span>` : "")}${p.sem_sku ? `<span class="chip semsku" title="Está na tabela de importados, mas não tem SKU no Fluxis">cadastrar no Fluxis</span>` : ""}${n ? `<span class="chip ok">margem própria · ${n}</span>` : ""}${p.sem_custo ? `<span class="chip alerta-chip">sem custo</span>` : ""}</li>`;
    });
    $("#listaSku").innerHTML = h || "<li>Nenhum SKU encontrado.</li>";
    const imp = PRODUTOS.filter((p) => p.canal === "importado");
    $("#totSku").textContent = `${vis.length} de ${PRODUTOS.length} itens · ${imp.length} importados (${imp.filter((p) => p.anvisa).length} com ANVISA) · ${PRODUTOS.filter((p) => Object.keys(p.margens || {}).length).length} com margem própria`;
  }
  $("#filtroSku").addEventListener("input", lista);
  document.querySelectorAll("[name=canalSku]").forEach((r) => r.addEventListener("change", lista));
  $("#listaSku").addEventListener("click", (e) => { const li = e.target.closest("li.sku"); if (li) abrir(li.dataset.c); });

  // ---------- editor ----------
  const suf = (p) => (p.canal === "importado" ? "imp" : "nac");
  function campo(cli, k, v, ph) {
    return `<input class="mini" type="number" step="any" min="0" max="89" data-cli="${cli}" data-k="${k}" value="${v == null ? "" : +(v * 100).toFixed(4)}" placeholder="${ph}">`;
  }
  function abrir(codigo) {
    atual = PRODUTOS.find((p) => p.codigo === codigo); if (!atual) return;
    const p = atual, s = suf(p), mg = p.margens || {};
    const linha = PRODUTOS.filter((x) => x.grupo && x.grupo === p.grupo);
    const fobT = p.fob_tabela != null && p.fob_usd != null && Math.abs(p.fob_tabela - p.fob_usd) > 0.0005 ? ` · tabela US$ ${p.fob_tabela.toLocaleString("pt-BR", { maximumFractionDigits: 3 })}` : "";
    const reg = p.canal !== "importado" ? "" : `<div class="anvisa-destaque">
        <span><span class="rot">Registro ANVISA</span>${p.anvisa ? `<span class="reg">${esc(p.anvisa)}</span>${p.anvisa_goldmed ? ' <span class="chip ok" title="Raiz 816060900: registro da GoldMed Import">registro GoldMed</span>' : ""}` : '<span class="chip alerta-chip">não informado na tabela</span>'}</span>
        ${p.codigo_fornecedor ? `<span><span class="rot">Cód. Pharmaplast</span><b>${esc(p.codigo_fornecedor)}</b></span>` : `<span class="chip alerta-chip">fora da tabela de importados</span>`}
        ${p.dimensao ? `<span><span class="rot">Medida</span>${esc(p.dimensao)}${p.cor ? " · " + esc(p.cor) : ""}</span>` : ""}
        <span><span class="rot">ICMS</span>${p.regime_especial || p.anvisa_goldmed ? "regime especial da importação direta" : "conforme parametrização"}</span>
      </div>${p.obs_canal ? `<p class="aviso">${esc(p.obs_canal)}</p>` : ""}${p.sem_sku ? `<p class="aviso">Este item está na tabela de preços de importados, mas <b>não tem SKU no Fluxis</b>. Cadastre no Fluxis; até lá ele aparece aqui com o código provisório ${esc(p.codigo)}. Margens gravadas no código provisório precisarão ser refeitas no SKU definitivo.</p>` : ""}`;
    let h = `<div class="sku-cab"><h2>${esc(p.sem_sku ? p.codigo_fornecedor : p.codigo)} · ${esc(p.descricao)}</h2>
      <p class="chips"><span class="chip">${esc(p.grupo || "sem linha")}</span><span class="chip">${p.canal === "importado" ? "Importado direto" : "Fornecedor nacional"}</span><span class="chip">NCM ${esc(p.ncm)}</span>
      ${p.canal === "importado" ? `<span class="chip${p.fob_estimado ? " alerta-chip" : ""}" title="${p.fob_estimado ? "FOB estimado pelo custo da planilha (÷ 7,44). Confirme na próxima fatura do fornecedor." : (p.fob_fonte === "tabela de importados" ? "FOB da tabela de preços de importados (Pharmaplast)" : "FOB da última importação")}">${p.fob_usd == null ? "sem FOB" : `FOB US$ ${p.fob_usd.toLocaleString("pt-BR", { maximumFractionDigits: 3 })}`}${p.fob_estimado ? " · estimado" : ""}${p.fob_fonte === "tabela de importados" ? " · tabela" : ""}${fobT}</span>` : `<span class="chip">NF ${fmtR(p.nf_valor)}</span>`}</p>${reg}</div>`;
    h += `<table class="tab larga" id="tabSku"><thead><tr><th>Tipo de cliente</th><th>MC mínima ${m("Limite do desconto: o vendedor não pode reduzir a margem abaixo deste valor na proposta.")}</th><th>MC da tabela ${m("Margem usada para formar o preço de tabela deste SKU.")}</th><th>MC máxima ${m("Teto da margem nas propostas deste SKU. Vazio = sem teto.")}</th><th>Preço de tabela sem CBS (MG) ${m("Simulação em MG com o destinatário típico do tipo de cliente (revenda, PJ consumidor final, órgão público ou PF), CAPAG A, perfil de comissão da tabela.")}</th><th>Preço com CBS ${m("Preço sem CBS + CBS por fora (alíquota do enquadramento do produto; zero ou reduzida para órgão público quando a regra permitir). Não inclui ICMS-ST.")}</th><th>Desconto máx.</th></tr></thead><tbody>`;
    TIPOS.forEach((t) => {
      const v = mg[t.id] || {};
      h += `<tr data-cli="${t.id}"><td class="nome">${esc(t.nome)}</td><td>${campo(t.id, "mc_min", v.mc_min, fmtN(t["mc_min_" + s]))} %</td><td>${campo(t.id, "mc", v.mc, fmtN(t["mc_" + s]))} %</td><td>${campo(t.id, "mc_max", v.mc_max, "—")} %</td><td class="preco">…</td><td class="precocbs">…</td><td class="desc">…</td></tr>`;
    });
    h += `</tbody></table>${p.sem_custo ? `<p class="aviso">Este SKU está sem custo de compra no cadastro (${p.canal === "importado" ? "FOB em dólar" : "valor da NF"}). As margens podem ser gravadas, mas o preço só aparece quando o custo for informado.</p>` : ""}<p class="exp">Em cinza: margem do tipo de cliente (vale quando o campo está vazio). Margem de contribuição = o que sobra do preço sem CBS depois do custo, impostos e despesas variáveis.</p>
      <div class="sku-botoes"><button class="prim grava" id="gravar">Salvar margens deste SKU</button>
      ${linha.length > 1 ? `<button class="sec grava" id="gravarLinha" title="${esc(linha.map((x) => x.codigo).join(", "))}">Salvar e aplicar a toda a linha (${linha.length} SKUs)</button>` : ""}
      <button class="sec grava" id="limpar">Limpar (voltar às margens do tipo)</button></div>
      <h3>Histórico deste SKU</h3><ul class="hist-sku" id="histSku"><li>…</li></ul>`;
    $("#editor").innerHTML = h;
    lista(); bloqueio(); previa(); historico();
    $("#gravar").addEventListener("click", () => gravar([p.codigo]));
    const gl = $("#gravarLinha"); if (gl) gl.addEventListener("click", () => gravar(linha.map((x) => x.codigo)));
    $("#limpar").addEventListener("click", () => { document.querySelectorAll("#tabSku input").forEach((i) => (i.value = "")); previa(); });
    $("#tabSku").addEventListener("input", () => { clearTimeout(abrir._t); abrir._t = setTimeout(previa, 200); });
  }
  const fmtN = (v) => (v * 100).toLocaleString("pt-BR", { maximumFractionDigits: 2 });
  function m(t) { return `<a class="info" href="#" role="button" aria-label="Ajuda">i</a><span class="explica" role="tooltip">${esc(t)}</span>`; }
  function lerLinhas() {
    const out = {};
    document.querySelectorAll("#tabSku input").forEach((i) => {
      const v = i.value.trim() === "" ? null : parseFloat(i.value.replace(",", ".")) / 100;
      (out[i.dataset.cli] = out[i.dataset.cli] || {})[i.dataset.k] = isFinite(v) ? v : null;
    });
    return out;
  }
  async function previa() {
    const p = atual, linhas = lerLinhas();
    if (p.sem_custo) { document.querySelectorAll("#tabSku .preco, #tabSku .precocbs, #tabSku .desc").forEach((x) => (x.textContent = "sem custo")); return; }
    const item = p.canal === "importado" ? { canal: "importado", fob_usd: p.fob_usd, enquadramento: p.enquadramento || "geral", codigo: p.codigo, icms_isento: !!p.icms_isento }
      : { canal: "nacional", nf_valor: p.nf_valor, aliq_icms_compra: p.aliq_icms_compra ?? 0.18, enquadramento: p.enquadramento || "geral", codigo: p.codigo, fornecedor: p.fornecedor, icms_isento: !!p.icms_isento, origem_importada: !!p.origem_importada };
    await Promise.all(TIPOS.map(async (t) => {
      const venda = { uf: "MG", perfil: PERFIL_VENDA[t.id] || "pj_cf", cliente: t.id, capag: "A", margem_sku: linhas[t.id] };
      const r = await fetch("/api/compor", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ item, venda }) });
      const d = await r.json(), tr = document.querySelector(`#tabSku tr[data-cli="${t.id}"]`); if (!tr) return;
      tr.querySelector(".preco").textContent = d.erro ? d.erro : fmtR(d.tabela.preco_tabela);
      tr.querySelector(".precocbs").textContent = d.erro ? "" : fmtR(d.tabela.preco_tabela * (1 + d.cbs_sobre_preco));
      tr.querySelector(".desc").textContent = d.erro ? "" : fmtP(d.tabela.desconto_max);
      tr.classList.toggle("proprio", Object.values(linhas[t.id] || {}).some((x) => x != null));
    }));
  }
  async function historico() {
    const r = await fetch(`/api/skus/${encodeURIComponent(atual.codigo)}/historico`); const h = await r.json();
    $("#histSku").innerHTML = h.length ? h.map((x) => `<li>${x.criado_em.replace("T", " ").slice(0, 16)} · ${esc(x.autor)}${x.nota ? " · " + esc(x.nota) : ""}</li>`).join("") : "<li>Nenhuma alteração ainda: valem as margens do tipo de cliente.</li>";
  }
  async function gravar(destinos) {
    if (!pode()) { msg("Só o perfil Diretoria pode alterar margens por SKU.", "erro"); return; }
    if (!$("#autor").value.trim()) { msg("Escreva seu nome antes de salvar, para o histórico mostrar quem alterou.", "erro"); $("#autor").focus(); return; }
    const corpo = { perfil: perfil(), autor: $("#autor").value, nota: $("#nota").value, senha: PEDE_SENHA ? $("#senha").value : "", linhas: lerLinhas(), aplicar_em: destinos };
    const r = await fetch(`/api/skus/${encodeURIComponent(atual.codigo)}/margens`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
    const d = await r.json();
    if (!r.ok) { msg(d.erro || "Não foi possível salvar.", "erro"); return; }
    PRODUTOS = d.produtos; const c = atual.codigo; abrir(c);
    msg(d.gravados.length > 1 ? `Margens salvas em ${d.gravados.length} SKUs da linha.` : "Margens do SKU salvas. Já valem para os cálculos.", "ok");
  }
  // importar SKUs novos e cadastro manual
  $("#arqSkus").addEventListener("change", async (e) => {
    const arq = e.target.files[0]; if (!arq) return;
    msg("Lendo o arquivo…", "ok");
    const r = await fetch("/api/skus/importar", { method: "POST", body: arq }); const d = await r.json(); e.target.value = "";
    if (!r.ok) { msg(d.erro || "Não foi possível ler o arquivo.", "erro"); return; }
    PRODUTOS = d.produtos; lista();
    msg(`Importação concluída: ${d.novos} SKU(s) novo(s)${d.fornecedores ? `, ${d.fornecedores.novos} fornecedor(es) novo(s)` : ""}. SKUs já cadastrados não foram alterados.`, "ok");
  });
  $("#nsSalvar").addEventListener("click", async () => {
    if (!pode()) { msg("Só o perfil Diretoria pode cadastrar SKUs.", "erro"); return; }
    const canal = $("#nsCanal").value, custo = $("#nsCusto").value, ic = $("#nsIcms").value;
    const corpo = { perfil: perfil(), codigo: $("#nsCod").value, descricao: $("#nsDesc").value, canal, ncm: $("#nsNcm").value, fornecedor: $("#nsForn").value };
    if (canal === "importado") corpo.fob_usd = custo; else { corpo.nf_valor = custo; corpo.aliq_icms_compra = ic === "" ? null : parseFloat(ic) / 100; }
    const r = await fetch("/api/skus", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) }); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return; }
    PRODUTOS = d.produtos; ["#nsCod", "#nsDesc", "#nsNcm", "#nsCusto", "#nsIcms", "#nsForn"].forEach((id) => ($(id).value = "")); abrir(d.produto.codigo);
    msg(`SKU ${d.produto.codigo} cadastrado.`, "ok");
  });
  lista(); bloqueio();
  const prim = new URLSearchParams(location.search).get("sku"); if (prim) abrir(prim);
})();
