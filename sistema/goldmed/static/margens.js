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
    document.querySelectorAll("#editor input, #editor select, #editor button.grava").forEach((x) => (x.disabled = !pode()));
  }
  document.addEventListener("perfil", bloqueio);

  // ---------- lista ----------
  function lista() {
    const q = $("#filtroSku").value.trim().toUpperCase();
    const canal = document.querySelector('[name=canalSku]:checked').value;
    const ok = (p) => canal === "obsoleto" ? p.obsoleto : canal === "sem_sku" ? p.sem_sku : canal === "sem_anvisa" ? (p.canal === "importado" && !p.anvisa) : (!canal || p.canal === canal);
    const vis = PRODUTOS.filter((p) => ok(p) && (!q || [p.codigo, p.descricao, p.grupo, p.anvisa, p.codigo_fornecedor].join(" ").toUpperCase().includes(q)));
    let h = "", g = null;
    vis.forEach((p) => {
      if (p.grupo !== g) { g = p.grupo; h += `<li class="grupo"${g ? ` data-g="${esc(g)}" title="Clique para editar as margens da linha inteira" style="cursor:pointer"` : ""}>${esc(g || "Sem linha")}</li>`; }
      const n = Object.keys(p.margens || {}).length;
      h += `<li class="sku${atual && atual.codigo === p.codigo ? " on" : ""}" data-c="${esc(p.codigo)}"><b>${esc(p.sem_sku ? "sem SKU" : p.codigo)}</b> ${esc(p.descricao)}${p.anvisa ? `<span class="chip anvisa" title="Registro ANVISA">ANVISA ${esc(p.anvisa)}</span>` : (p.canal === "importado" ? `<span class="chip alerta-chip">sem ANVISA</span>` : "")}${p.sem_sku ? `<span class="chip semsku" title="Está na tabela de importados, mas não tem SKU no Fluxis">cadastrar no Fluxis</span>` : ""}${n ? `<span class="chip ok">margem própria · ${n}</span>` : ""}${p.sem_custo ? `<span class="chip alerta-chip">sem custo</span>` : ""}${p.obsoleto ? `<span class="chip alerta-chip" title="${esc(p.obsoleto_motivo || "")}">obsoleto</span>` : ""}${p.codigo_fornecedor && p.canal === "nacional" ? `<span class="chip">${esc(p.codigo_fornecedor)}</span>` : ""}</li>`;
    });
    $("#listaSku").innerHTML = h || "<li>Nenhum SKU encontrado.</li>";
    const imp = PRODUTOS.filter((p) => p.canal === "importado");
    $("#totSku").textContent = `${vis.length} de ${PRODUTOS.length} itens · ${imp.length} importados (${imp.filter((p) => p.anvisa).length} com ANVISA) · ${PRODUTOS.filter((p) => Object.keys(p.margens || {}).length).length} com margem própria`;
  }
  $("#filtroSku").addEventListener("input", lista);
  document.querySelectorAll("[name=canalSku]").forEach((r) => r.addEventListener("change", lista));
  $("#listaSku").addEventListener("click", (e) => {
    const li = e.target.closest("li.sku"); if (li) { abrir(li.dataset.c); return; }
    const g = e.target.closest("li.grupo"); if (g && g.dataset.g) abrirLinha(g.dataset.g);
  });

  // ---------- painel inicial: editar por linha ou por SKU ----------
  function painelLinhas() {
    const grupos = {};
    PRODUTOS.filter((p) => p.grupo && !p.obsoleto).forEach((p) => {
      const g = grupos[p.grupo] || (grupos[p.grupo] = { n: 0, proprio: 0, imp: 0 });
      g.n++; if (Object.keys(p.margens || {}).length) g.proprio++; if (p.canal === "importado") g.imp++;
    });
    const ls = Object.entries(grupos).filter(([, g]) => g.n > 1).sort((a, b) => (b[1].imp > 0) - (a[1].imp > 0) || a[0].localeCompare(b[0]));
    $("#editor").innerHTML = `<h2>Como editar a margem de contribuição</h2>
      <p><b>Por SKU:</b> clique no produto na lista à esquerda. <b>Por linha:</b> clique em "Editar a linha" abaixo (ou no nome da linha, na lista): você preenche as margens uma vez e grava em todos os SKUs da linha.</p>
      ${pode() ? "" : '<p class="aviso"><b>Seu perfil não pode alterar margens.</b> Troque o perfil para <b>Diretoria</b> no alto à direita.</p>'}
      <p class="exp">As margens padrão de cada tipo de cliente (valem para todos os SKUs sem margem própria) ficam em <a href="/parametros#s5">Parâmetros › Margens por tipo de cliente</a>.</p>
      <div class="tab-rolagem"><table class="tab"><thead><tr><th>Linha de produto</th><th class="num">SKUs</th><th class="num">Com margem própria</th><th></th></tr></thead><tbody>
      ${ls.map(([g, x]) => `<tr><td>${esc(g)}${x.imp ? ' <span class="chip">importado</span>' : ""}</td><td class="num">${x.n}</td><td class="num">${x.proprio}</td><td><button type="button" class="sec ed-linha" data-g="${esc(g)}">Editar a linha</button></td></tr>`).join("")}
      </tbody></table></div>`;
    document.querySelectorAll(".ed-linha").forEach((b) => b.addEventListener("click", () => abrirLinha(b.dataset.g)));
  }
  function abrirLinha(g) {
    const p = PRODUTOS.find((x) => x.grupo === g && !x.obsoleto); if (!p) return;
    abrir(p.codigo);
    const gl = $("#gravarLinha"), n = PRODUTOS.filter((x) => x.grupo === g).length;
    const aviso = document.createElement("p"); aviso.className = "aviso";
    aviso.innerHTML = `<b>Editando a linha ${esc(g)} (${n} SKUs).</b> Preencha as margens na tabela abaixo (o preço mostrado é do SKU ${esc(p.codigo)}, como exemplo) e clique em <b>Salvar e aplicar a toda a linha</b>.`;
    $("#editor").prepend(aviso);
    if (gl) { gl.classList.add("prim"); gl.scrollIntoView({ block: "center", behavior: "smooth" }); }
  }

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
    let h = `${p.obsoleto ? `<p class="aviso"><b>Item obsoleto (inativo)</b>${p.obsoleto_motivo ? ": " + esc(p.obsoleto_motivo) : ""}. Não aparece na tabela de preços nem nas propostas. Para reativar, desmarque "Obsoleto / inativo" em Dados do cadastro do produto.</p>` : ""}<div class="sku-cab"><h2>${esc(p.sem_sku ? p.codigo_fornecedor : p.codigo)} · ${esc(p.descricao)}</h2>
      <p class="chips"><span class="chip">${esc(p.grupo || "sem linha")}</span><span class="chip">${p.canal === "importado" ? "Importado direto" : "Fornecedor nacional"}</span><span class="chip">NCM ${esc(p.ncm)}</span>
      ${p.canal === "importado" ? `<span class="chip${p.fob_estimado ? " alerta-chip" : ""}" title="${p.fob_estimado ? "FOB estimado pelo custo da planilha (÷ 7,44). Confirme na próxima fatura do fornecedor." : (p.fob_fonte === "tabela de importados" ? "FOB da tabela de preços de importados (Pharmaplast)" : "FOB da última importação")}">${p.fob_usd == null ? "sem FOB" : `FOB US$ ${p.fob_usd.toLocaleString("pt-BR", { maximumFractionDigits: 3 })}`}${p.fob_estimado ? " · estimado" : ""}${p.fob_fonte === "tabela de importados" ? " · tabela" : ""}${fobT}</span>` : `<span class="chip">NF ${fmtR(p.nf_valor)}</span>`}</p>${reg}</div>`;
    h += cadastroHtml(p);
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
    lista(); bloqueio(); previa(); historico(); cadastroLigar(p);
    $("#gravar").addEventListener("click", () => gravar([p.codigo]));
    const gl = $("#gravarLinha"); if (gl) gl.addEventListener("click", () => gravar(linha.map((x) => x.codigo)));
    $("#limpar").addEventListener("click", () => { document.querySelectorAll("#tabSku input").forEach((i) => (i.value = "")); previa(); });
    $("#tabSku").addEventListener("input", () => { clearTimeout(abrir._t); abrir._t = setTimeout(previa, 200); });
  }
  // ---------- dados do cadastro do produto (Cilmara 11/12: alteração só na Diretoria) ----------
  const ANEXOS = P.anexos.map((a) => [a.id, a.nome]);
  function cadastroHtml(p) {
    const imp = p.canal === "importado", v = (k) => p[k] == null ? "" : p[k];
    const pc = (k) => p[k] == null ? "" : +(p[k] * 100).toFixed(4);
    const sel = (id, ops, val) => `<select id="${id}">${ops.map(([k, n]) => `<option value="${esc(k)}"${String(k) === String(val) ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
    const oi = (p._editados || []).includes("origem_importada") || p.origem_importada_obs ? (p.origem_importada ? "sim" : "nao") : "auto";
    return `<details class="cad-prod" id="cadProd"><summary>Dados do cadastro do produto ${(p._editados || []).length ? `<span class="chip">alterado na tela: ${esc(p._editados.length)} campo(s)</span>` : ""}</summary>
      <p class="exp">Altere custo, NCM, ICMS, enquadramento da CBS e origem. Só o perfil <b>Diretoria</b> grava. O preço é recalculado na hora e os campos alterados aqui não voltam ao valor antigo quando a base de produtos é recarregada.</p>
      <div class="cadforn-novo">
        <label class="largo">Descrição<input id="cdDesc" value="${esc(v("descricao"))}"></label>
        <label>NCM<input id="cdNcm" value="${esc(v("ncm"))}"></label>
        <label>Unidade<input id="cdUn" value="${esc(v("un"))}"></label>
        <label class="largo">Fornecedor<input id="cdForn" list="listaFornSku" value="${esc(v("fornecedor"))}"></label>
        <label>Código no fornecedor<input id="cdCodF" value="${esc(v("codigo_fornecedor"))}"></label>
        <label>Registro ANVISA<input id="cdAnvisa" value="${esc(v("anvisa"))}"></label>
        ${imp ? `<label>FOB US$<input id="cdFob" type="number" step="any" value="${esc(v("fob_usd"))}"><small>custo = FOB × câmbio × fator</small></label>`
          : `<label>Valor na NF (R$/un)<input id="cdNf" type="number" step="any" value="${esc(v("nf_valor"))}"></label>
             <label>ICMS na compra (%)<input id="cdIcms" type="number" step="any" value="${pc("aliq_icms_compra")}"><small>4% = importado por terceiros</small></label>
             <label>IPI (R$/un)<input id="cdIpi" type="number" step="any" value="${esc(v("ipi"))}"></label>
             <label>ICMS-ST na compra (R$/un)<input id="cdSt" type="number" step="any" value="${esc(v("st"))}"></label>
             <label>Importado por terceiros${sel("cdOrig", [["auto", "automático (pelo ICMS da compra)"], ["sim", "sim: ICMS 4% fora de MG"], ["nao", "não: nacional"]], oi)}</label>`}
        <label class="largo">Enquadramento da CBS${sel("cdEnq", ANEXOS, p.enquadramento || "geral")}</label>
        <label>cClassTrib<input id="cdCcl" value="${esc(v("cclass_trib"))}"><small>da NF ou proposta do fornecedor</small></label>
        <label><span><input type="checkbox" id="cdIsento"${p.icms_isento ? " checked" : ""}> Isento de ICMS (Conv. 01/99)</span></label>
        <label><span><input type="checkbox" id="cdObs"${p.obsoleto ? " checked" : ""}> <b>Obsoleto / inativo</b></span><small>sai da tabela de preços e das propostas; fica no cadastro e no histórico (desmarque para reativar)</small></label>
        <label class="largo">Motivo da inativação<input id="cdObsMot" value="${esc(v("obsoleto_motivo"))}" placeholder="ex.: não compramos mais deste fornecedor"></label>
      </div>
      <div class="sku-botoes"><button class="prim grava" id="cdSalvar">Salvar dados do cadastro</button></div>
      <h3>Histórico do cadastro</h3><ul class="hist-cad" id="histCad"><li>…</li></ul></details>`;
  }
  function cadastroLigar(p) {
    $("#cdSalvar").addEventListener("click", async () => {
      if (!pode()) { msg("Só o perfil Diretoria pode alterar o cadastro do produto.", "erro"); return; }
      if (!$("#autor").value.trim()) { msg("Escreva seu nome no alto da tela antes de salvar.", "erro"); $("#autor").focus(); return; }
      const val = (id) => { const e = $(id); return e ? e.value.trim() : undefined; };
      const campos = { descricao: val("#cdDesc"), ncm: val("#cdNcm"), un: val("#cdUn"), fornecedor: val("#cdForn"), codigo_fornecedor: val("#cdCodF"), anvisa: val("#cdAnvisa"),
        enquadramento: val("#cdEnq"), cclass_trib: val("#cdCcl"), icms_isento: $("#cdIsento").checked, obsoleto: $("#cdObs").checked, obsoleto_motivo: val("#cdObsMot") };
      if (p.canal === "importado") campos.fob_usd = val("#cdFob");
      else { campos.nf_valor = val("#cdNf"); const ic = val("#cdIcms"); campos.aliq_icms_compra = ic === "" ? null : parseFloat(ic.replace(",", ".")) / 100; campos.ipi = val("#cdIpi"); campos.st = val("#cdSt"); campos.origem_importada = val("#cdOrig"); }
      Object.keys(campos).forEach((k) => campos[k] === undefined && delete campos[k]);
      const r = await fetch(`/api/skus/${encodeURIComponent(p.codigo)}/cadastro`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ campos, autor: $("#autor").value, nota: $("#nota").value }) });
      const d = await r.json(); if (!r.ok) { msg(d.erro || "Não foi possível salvar.", "erro"); return; }
      PRODUTOS = d.produtos; abrir(p.codigo); $("#cadProd").open = true;
      msg(d.alterados.length ? `Cadastro salvo (${d.alterados.length} campo(s)). O preço já usa os valores novos.` : "Nada mudou no cadastro.", "ok");
    });
    fetch(`/api/skus/${encodeURIComponent(p.codigo)}/cadastro`).then((r) => r.json()).then((d) => {
      const h = d.historico || [], C = d.campos || {};
      $("#histCad").innerHTML = h.length ? h.map((x) => {
        const a = x.antes || {}, b = x.depois || {};
        const mud = Object.keys(C).filter((k) => JSON.stringify(a[k] ?? null) !== JSON.stringify(b[k] ?? null)).map((k) => `${esc(C[k])}: ${esc(a[k] ?? "—")} → ${esc(b[k] ?? "—")}`).join(" · ");
        return `<li>${x.criado_em.replace("T", " ").slice(0, 16)} · ${esc(x.autor)} · ${esc(x.origem)}${x.nota ? " · " + esc(x.nota) : ""}<br><small>${mud || "cadastro criado"}</small></li>`;
      }).join("") : "<li>Sem alterações feitas na tela.</li>";
    }).catch(() => {});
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
  const qs = new URLSearchParams(location.search), prim = qs.get("sku");
  if (prim) abrir(prim); else if (qs.get("linha")) abrirLinha(qs.get("linha")); else painelLinhas();
  document.addEventListener("perfil", () => { if (!atual) painelLinhas(); });
})();
