(function () {
  const $ = (s) => document.querySelector(s);
  const esc = (x) => String(x ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const R = (v) => "R$ " + (v || 0).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const NOME_F = { cebas_ok: "CEBAS vigente (lista SISCEBAS)", "": "", isento: "órgãos estaduais de MG com ICMS isento", compraram: "compraram em 2026", orgao: "órgãos públicos prováveis", conferir: "órgão público a conferir", cebas: "possíveis CEBAS a conferir", simples: "Simples / MEI", sem_tipo: "sem tipo de cliente" };
  const SIMPLES = { mei: "MEI (Simples)", sim: "Simples Nacional", sim_regular: "Simples com regime regular de IBS/CBS", nao: "Regime normal (Real ou Presumido)", provavel: "Simples provável (conferir)", nao_verificado: "Não conferido" };
  let filtro = "", atual = null;
  function msg(t, tipo) { const el = $("#msg"); el.textContent = t; el.className = "msg " + tipo; clearTimeout(el._t); el._t = setTimeout(() => (el.className = "msg oculto"), 8000); }
  const tipoNome = (id) => (CL.tipos.find((t) => t.id === id) || {}).nome || "sem tipo";

  async function lista() {
    const r = await fetch(`/api/clientes?limite=200&filtro=${filtro}&q=${encodeURIComponent($("#busca").value)}`); const d = await r.json();
    $("#listaCli").innerHTML = d.itens.map((c) => `<li class="sku${atual && atual.cnpj === c.cnpj ? " on" : ""}" data-c="${c.cnpj}"><b>${esc(c.razao_social)}</b><br><small>${esc(c.cnpj_fmt)} · ${esc(c.cidade || "")} ${esc(c.uf || "")} · ${esc(tipoNome(c.tipo_cliente))}</small>
      ${c.redutor_gov ? '<span class="chip ok">redutor gov.</span>' : c.orgao_publico === "conferir" ? '<span class="chip alerta-chip">órgão?</span>' : ""}${c.cebas ? '<span class="chip ok">CEBAS</span>' : c.cebas_provavel && !c.cebas_conferido ? '<span class="chip alerta-chip">CEBAS?</span>' : ""}${c.simples === "mei" || c.simples === "sim" ? '<span class="chip">Simples</span>' : c.simples === "sim_regular" ? '<span class="chip">Simples · regime regular</span>' : ""}${c.compras_2026 ? `<span class="chip">2026: ${R(c.compras_2026)}</span>` : ""}</li>`).join("") || "<li>Nenhum cliente encontrado.</li>";
    $("#totCli").textContent = `${Math.min(200, d.total)} de ${d.total} na lista (ordem: quem mais comprou em 2026)`;
    $("#filtroAtivo").innerHTML = filtro ? `Filtro: <b>${NOME_F[filtro]}</b> · <a href="#" id="tiraFiltro">mostrar todos</a>` : "";
    const t = $("#tiraFiltro"); if (t) t.addEventListener("click", (e) => { e.preventDefault(); filtro = ""; lista(); });
  }
  document.querySelectorAll(".cli-est .est").forEach((b) => b.addEventListener("click", () => { filtro = b.dataset.f; lista(); }));
  $("#busca").addEventListener("input", () => { clearTimeout(lista._t); lista._t = setTimeout(lista, 250); });
  $("#listaCli").addEventListener("click", (e) => { const li = e.target.closest("li.sku"); if (li) abrir(li.dataset.c); });

  async function abrir(cnpj) {
    const r = await fetch("/api/clientes/" + cnpj); if (!r.ok) { msg("CNPJ não encontrado.", "erro"); return; }
    atual = await r.json(); desenhar(); lista();
  }
  const ck = (id, v, txt, ajuda) => `<div class="item"><label class="chk forte"><input type="checkbox" id="${id}" ${v ? "checked" : ""}> <span>${txt}</span></label>${ajuda ? `<small>${ajuda}</small>` : ""}</div>`;
  function desenhar() {
    const c = atual;
    const sel = (id, ops, v) => `<select id="${id}">${ops.map(([k, n]) => `<option value="${k}"${k === v ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
    $("#editor").innerHTML = `<div class="sku-cab"><h2>${esc(c.razao_social)}</h2>
      <p class="chips"><span class="chip">${esc(c.cnpj_fmt)}</span>${c.fantasia && c.fantasia !== c.razao_social ? `<span class="chip">${esc(c.fantasia)}</span>` : ""}<span class="chip">${esc(c.cidade || "")} ${esc(c.uf || "")}</span>
      ${c.ramo_fluxis ? `<span class="chip">Fluxis: ${esc(c.ramo_fluxis)}</span>` : ""}${c.compras_2026 ? `<span class="chip ok">Compras 2026: ${R(c.compras_2026)}</span>` : ""}${c.natureza_juridica ? `<span class="chip">${esc(c.natureza_juridica)}</span>` : ""}</p></div>
      <div class="cli-links">
        <a class="sec botao" href="${CL.links.simples}" target="_blank" rel="noopener">Conferir Simples Nacional (Receita) ↗</a>
        <a class="sec botao" href="${CL.links.cebas}" target="_blank" rel="noopener">Conferir CEBAS (SISCEBAS) ↗</a>
        <a class="sec botao" href="${CL.links.cnpj}" target="_blank" rel="noopener">Comprovante do CNPJ (Receita) ↗</a>
        ${c.uf === "MG" ? `<a class="sec botao" href="${CL.links.sef}" target="_blank" rel="noopener">Relação de órgãos de MG (SEF/MG) ↗</a>` : ""}
        <button type="button" class="sec" id="online" title="O servidor da GoldMed consulta os dados públicos da Receita (BrasilAPI) para este CNPJ">Buscar dados públicos do CNPJ</button>
        <button type="button" class="sec" id="copiar" title="Copia o CNPJ só com números, para colar nos sites de conferência">Copiar CNPJ</button>
      </div>
      <p class="exp">Os sites oficiais pedem o CNPJ e uma verificação ("não sou robô"); por isso a conferência é feita pelo vendedor. Use "Copiar CNPJ" e cole lá.</p>
      <div class="cli-form">
        <label>Tipo de cliente ${sel("fTipo", [["", "— escolha —"], ...CL.tipos.map((t) => [t.id, t.nome])], c.tipo_cliente || "")}<small>${c.tipo_cliente ? "Origem: " + esc(c.tipo_origem || "") : "Não classificado pela análise."}</small></label>
        <label>UF ${sel("fUf", CL.ufs.map((u) => [u, u]), c.uf || "MG")}</label>
        <label>Regime tributário ${sel("fSimples", Object.entries(SIMPLES), c.simples || "nao_verificado")}<small><b>Simples Nacional</b> ou MEI: paga IBS/CBS no DAS e não toma o crédito integral (custo dele = total com CBS). <b>Simples com regime regular de IBS/CBS</b>: na consulta da Receita aparece "Regime Regular do IBS/da CBS: Optante"; toma o crédito integral, como o regime normal (custo dele = preço sem CBS). O preço de venda da GoldMed é o mesmo nos dois casos; muda só o custo para o cliente.</small></label>
        <div class="cli-caixas">
          ${ck("fSimplesOk", c.simples_confirmado, "Regime conferido no site da Receita")}
          ${ck("fContrib", c.contribuinte, "Contribuinte do ICMS (tem IE)", "Revenda contribuinte não paga DIFAL; consumidor final fora de MG paga DIFAL na nota da GoldMed.")}
          ${ck("fRedutor", c.redutor_gov, "<b>Órgão público: aplicar redutor de compras governamentais na CBS</b>", "Administração direta, autarquia ou fundação pública. A CBS fica ajustada ao percentual do redutor, inclusive nos produtos dos anexos (e zero no Anexo IV e medicamentos, pela regra de órgão público).")}
          ${ck("fOrgaoOk", c.orgao_conferido, "Situação de órgão público conferida (natureza jurídica)")}
          ${ck("fCebas", c.cebas, "<b>Entidade CEBAS (saúde): CBS zero nos anexos</b>", "Marque só depois de conferir o certificado válido no SISCEBAS. Não muda os importados GoldMed (alíquota geral).")}
          ${ck("fCebasOk", c.cebas_conferido, "CEBAS conferido no SISCEBAS", c.cebas_situacao ? "Situação: " + esc(c.cebas_situacao) + (c.cebas_fonte ? " · " + esc(c.cebas_fonte) : "") : "Marque depois de consultar, tenha ou não certificado: tira o alerta da cotação.")}
          ${ck("fIsento", c.isento_icms, "<b>ICMS isento: órgão estadual de MG</b> (Item 114, Parte 1, Anexo X do RICMS/MG)", "Só administração estadual direta, autarquias e fundações públicas estaduais de MG (municípios não). A tabela mostra preço com ICMS, ICMS desonerado de 18%, preço sem ICMS, CBS e total." + (c.isento_origem ? " Origem: " + esc(c.isento_origem) + "." : ""))}
          ${ck("fIsentoOk", c.isento_conferido, "Isenção conferida na relação da SEF/MG")}
        </div>
        <label>Situação de órgão público ${sel("fOrgao", [["nao", "Não é órgão público"], ["provavel", "Provável (análise pelo nome)"], ["conferir", "Conferir natureza jurídica"], ["sim", "Confirmado"]], c.orgao_publico || "nao")}${c.cebas_provavel && !c.cebas ? '<small class="alerta-txt">A análise indica possível CEBAS (entidade filantrópica/associação): confira no SISCEBAS.</small>' : ""}</label>
        <label class="largo">Observação<input id="fObs" value="${esc(c.obs || "")}" placeholder="ex.: certificado CEBAS válido até 12/2028"></label>
      </div>
      <div class="sku-botoes"><button class="prim" id="salvar">Salvar cadastro</button><a class="sec botao" href="/tabela-precos?cnpj=${c.cnpj}">Ver tabela de preços deste cliente →</a></div>
      <h3>Histórico</h3><ul class="hist-sku">${(c.historico || []).map((h) => `<li>${esc(h.criado_em.replace("T", " ").slice(0, 16))} · ${esc(h.autor)} · ${esc(h.nota || "")}</li>`).join("") || `<li>Ainda não conferido. Origem: ${esc(c.fonte || "")}.</li>`}</ul>`;
    $("#salvar").addEventListener("click", salvar);
    $("#copiar").addEventListener("click", () => { navigator.clipboard.writeText(c.cnpj).then(() => msg("CNPJ copiado: cole no site de conferência.", "ok")); });
    $("#online").addEventListener("click", online);
  }
  async function salvar() {
    const autor = $("#autor").value.trim(); if (!autor) { msg("Escreva seu nome no alto da tela antes de salvar.", "erro"); $("#autor").focus(); return; }
    const corpo = { autor, tipo_cliente: $("#fTipo").value, uf: $("#fUf").value, simples: $("#fSimples").value, simples_confirmado: $("#fSimplesOk").checked, contribuinte: $("#fContrib").checked,
      redutor_gov: $("#fRedutor").checked, cebas: $("#fCebas").checked, isento_icms: $("#fIsento").checked, orgao_conferido: $("#fOrgaoOk").checked, cebas_conferido: $("#fCebasOk").checked, isento_conferido: $("#fIsentoOk").checked, orgao_publico: $("#fOrgao").value, obs: $("#fObs").value, natureza_juridica: atual.natureza_juridica || "" };
    if (corpo.redutor_gov && corpo.orgao_publico === "nao") corpo.orgao_publico = "sim";
    const r = await fetch("/api/clientes/" + atual.cnpj, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) }); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return; }
    atual = d; desenhar(); lista(); msg("Cadastro salvo. A tabela de preços deste CNPJ já usa as novas marcações.", "ok");
  }
  async function online() {
    msg("Consultando…", "ok");
    const r = await fetch(`/api/clientes/${atual.cnpj}/consulta-online`); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return; }
    if (d.simples) $("#fSimples").value = d.simples;
    if (d.uf) $("#fUf").value = d.uf;
    if (d.orgao_publico) $("#fOrgao").value = d.orgao_publico;
    if (d.redutor_gov) $("#fRedutor").checked = true;
    if (d.tipo_cliente) $("#fTipo").value = d.tipo_cliente;
    atual.natureza_juridica = d.natureza_juridica;
    msg(`Dados públicos: ${d.razao_social} · ${d.natureza_juridica || ""} · ${d.situacao || ""}. Confira e clique em Salvar.`, "ok");
  }
  $("#ncSalvar").addEventListener("click", async () => {
    const corpo = { cnpj: $("#ncCnpj").value, razao_social: $("#ncRazao").value, uf: $("#ncUf").value, tipo_cliente: $("#ncTipo").value, contribuinte: $("#ncContrib").checked, autor: $("#autor").value };
    const r = await fetch("/api/clientes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) }); const d = await r.json();
    if (!r.ok) { msg(d.erro, "erro"); return; }
    $("#novoCli").open = false; atual = d; desenhar(); lista(); msg(`CNPJ ${d.cnpj_fmt} cadastrado. Confira regime, órgão público e CEBAS com os botões acima.`, "ok");
  });
  $("#arqCebas").addEventListener("change", async (e) => {
    const arq = e.target.files[0]; if (!arq) return;
    const autor = $("#autor").value.trim(); if (!autor) { msg("Escreva seu nome no alto da tela antes de importar.", "erro"); e.target.value = ""; return; }
    msg("Lendo a lista…", "ok");
    const r = await fetch("/api/clientes/lista-cebas", { method: "POST", headers: { "x-autor": encodeURIComponent(autor) }, body: arq }); const d = await r.json(); e.target.value = "";
    if (!r.ok) { msg(d.erro, "erro"); return; }
    msg(`Lista CEBAS: ${d.entidades_na_lista} entidades · ${d.com_cebas} clientes com CEBAS vigente · ${d.sem_cebas_vigente} sem certificado vigente · ${d.provaveis_fora_da_lista} prováveis fora da lista. Recarregue a página para atualizar os números.`, "ok"); lista();
  });
  $("#arqSef").addEventListener("change", async (e) => {
    const arq = e.target.files[0]; if (!arq) return;
    const autor = $("#autor").value.trim(); if (!autor) { msg("Escreva seu nome no alto da tela antes de importar.", "erro"); e.target.value = ""; return; }
    const r = await fetch("/api/clientes/relacao-sef", { method: "POST", headers: { "x-autor": encodeURIComponent(autor) }, body: arq }); const d = await r.json(); e.target.value = "";
    if (!r.ok) { msg(d.erro, "erro"); return; }
    msg(`Relação da SEF/MG: ${d.cnpjs_na_relacao} CNPJs lidos · ${d.marcados} clientes de MG marcados com isenção · ${d.empresas_conferir} empresas estatais para conferir.`, "ok"); lista();
  });
  lista();
  const pre = new URLSearchParams(location.search).get("cnpj"); if (pre) abrir(pre.replace(/\D/g, ""));
})();
